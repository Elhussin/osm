"""Explicit bank/treasury designation; no funds or payment posting."""
import hashlib
import json
import uuid

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import connection, transaction
from django.db.models import Q
from access.authorization import require, current_company
from access.models import Branch
from access.services import lock_access, audit
from finance.journals import _accounts
from finance.setup_services import _text, account_snapshot
from inventory.models import CostSetupRevision, TransferAccountingRevision
from sales.models import CashRegister, PostingProfileRevision
from .models import SupplierPaymentSourceRevision as Revision
from .money import uuid_value


def _access(actor,branch_id,writing=False):
    lock_access()
    try:branch_id=uuid_value(branch_id)
    except ValidationError:raise PermissionDenied from None
    require(actor,'supplier_payment.read',[branch_id]);require(actor,'ledger.read',[branch_id])
    if writing:
        require(actor,'supplier_payment.configure');require(actor,'ledger.post',[branch_id])
    try:return Branch.objects.get(pk=branch_id,active=True)
    except Branch.DoesNotExist:raise PermissionDenied from None


def _kind(value):
    if value not in ('bank','treasury'):raise ValidationError('نوع المصدر غير صالح.')
    return value


def validate_account(code,branch_id,source_kind):
    code=_text(code,30,code=True);account=_accounts([{'account_code':code}])[code]
    if (account.kind,account.normal_side)!=('asset','debit'):
        raise ValidationError('اختر حساب أصل تفصيليًا نشطًا بطبيعة مدينة.')
    roles=('inventory_asset','supplier_payable','cogs','opening_offset','rounding','input_vat')
    occupied=Q()
    for role in roles:occupied|=Q(**{role+'_id':account.pk})
    if (CashRegister.objects.filter(cash_account=account).exists()
        or TransferAccountingRevision.objects.filter(clearing=account).exists()
        or PostingProfileRevision.objects.filter(Q(receivable=account)|Q(revenue=account)|Q(vat_payable=account)|Q(rounding=account)).exists()
        or CostSetupRevision.objects.filter(occupied).exists()
        or Revision.objects.filter(account=account).exclude(branch_id=branch_id,source_kind=source_kind).exists()):
        raise ValidationError('الحساب مخصص لصندوق بيع أو دور محاسبي أو مصدر آخر؛ اختر حسابًا مستقلًا.')
    return account


@transaction.atomic
def revise_payment_source(actor,*,branch_id,source_kind,expected_version,state,account_code,operation_key,reason):
    branch=_access(actor,branch_id,True);source_kind=_kind(source_kind)
    if type(expected_version) is not int or not 0<=expected_version<2147483647:raise ValidationError('الإصدار غير صالح.')
    if state not in ('configured','blocked') or (state=='blocked' and account_code is not None):
        raise ValidationError('المصدر المحظور لا يحمل حسابًا.')
    code=_text(account_code,30,code=True) if state=='configured' else None
    reason=_text(reason,300)
    try:
        key=uuid.UUID(str(operation_key))
        if not key.int:raise ValueError
    except (ValueError,TypeError,AttributeError):raise ValidationError('مفتاح العملية غير صالح.') from None
    company=current_company()
    intent=dict(company_id=str(company.pk),actor_id=str(actor),branch_id=str(branch.pk),source_kind=source_kind,
        version=expected_version,state=state,account_code=code,reason=reason)
    digest=hashlib.sha256(json.dumps(intent,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    previous=Revision.objects.filter(operation_key=key).first()
    if previous:
        if previous.payload_digest!=digest:raise ValidationError('مفتاح العملية مستخدم بمحتوى مختلف.')
        return previous
    latest=Revision.objects.filter(branch=branch,source_kind=source_kind).order_by('-version').first()
    if expected_version!=(latest.version if latest else 0):raise ValidationError('تغير إعداد المصدر؛ أعد تحميل الصفحة.')
    account=validate_account(code,branch.pk,source_kind) if state=='configured' else None
    snapshot=dict(schema=1,company_id=str(company.pk),branch_id=str(branch.pk),source_kind=source_kind,
        currency='SAR',version=expected_version+1,state=state,
        account=account_snapshot(account)|{'id':str(account.pk)} if account else None)
    row=Revision.objects.create(branch=branch,source_kind=source_kind,version=expected_version+1,state=state,
        account=account,snapshot=snapshot,operation_key=key,payload_digest=digest,reason=reason,created_by_id=actor)
    audit(actor,'supplier_payment.source.revised',row.pk)
    with connection.cursor() as c:
        c.execute('SET CONSTRAINTS purchasing_source_setup_complete IMMEDIATE')
        c.execute('SET CONSTRAINTS purchasing_source_setup_complete DEFERRED')
    return row


@transaction.atomic
def payment_source_status(actor,*,branch_id,source_kind,page=1):
    branch=_access(actor,branch_id);source_kind=_kind(source_kind)
    rows=Revision.objects.filter(branch=branch,source_kind=source_kind).order_by('-version')
    latest=rows.select_related('account').first();state=latest.state if latest else 'missing'
    if state=='configured':
        try:
            account=validate_account(latest.account.code,branch.pk,source_kind)
            if latest.snapshot['account']!=account_snapshot(account)|{'id':str(account.pk)}:state='needs_review'
        except ValidationError:state='needs_review'
    history=Paginator(rows.values('version','state','snapshot','created_at'),20).get_page(page)
    history.object_list=list(history)
    return dict(branch=branch,source_kind=source_kind,state=state,version=latest.version if latest else 0,
        configuration=latest.snapshot if latest else None,configuration_id=latest.pk if latest else None,history=history,can_pay=False)
