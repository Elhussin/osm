"""Authorized preparation only: no value pool, stock, payable or JE posting."""
import hashlib,json,uuid
from django.core.exceptions import PermissionDenied,ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.utils import timezone
from access.authorization import require,current_company
from access.models import Branch
from access.services import lock_access,audit
from finance.journals import _accounts,_open_period
from finance.setup_services import _text,_date,account_snapshot,period_snapshot
from sales.models import CashRegister
from .models import CostSetupRevision,CostOpening

ROLES={
    'inventory_asset':('asset','debit'),
    'supplier_payable':('liability','credit'),
    'cogs':('expense','debit'),
    'opening_offset':('equity','credit'),
    'rounding':('expense','debit'),
    'input_vat':('asset','debit'),
}


def _branch(actor_id,branch_id,*,writing=False):
    try:branch_id=uuid.UUID(str(branch_id))
    except (ValueError,TypeError,AttributeError):raise PermissionDenied from None
    for action in ('cost.read','ledger.read'):require(actor_id,action,[branch_id])
    if writing:
        require(actor_id,'cost.configure')
        for action in ('ledger.post','stock.read'):require(actor_id,action,[branch_id])
    try:return Branch.objects.get(pk=branch_id,active=True)
    except Branch.DoesNotExist:raise PermissionDenied from None


def _codes(values):
    if not isinstance(values,dict) or set(values)!=set(ROLES):
        raise ValidationError('حدد أدوار حسابات التكلفة المعروفة فقط.')
    result={}
    for role,value in values.items():
        if value is None:result[role]=None
        elif isinstance(value,str):result[role]=_text(value,30,code=True) if value.strip() else None
        else:raise ValidationError('رمز الحساب نص صريح أو فارغ.')
    return result


def _validate_accounts(codes):
    from .models import TransferAccountingRevision
    required=set(ROLES)-{'input_vat'}
    if any(codes[role] is None for role in required):
        raise ValidationError('حسابات المخزون والموردين والتكلفة والافتتاح والتقريب مطلوبة.')
    values=[value for value in codes.values() if value]
    if len(values)!=len(set(values)):raise ValidationError('لكل دور حساب مستقل.')
    accounts=_accounts([{'account_code':code} for code in values])
    if TransferAccountingRevision.objects.filter(clearing_id__in=[a.pk for a in accounts.values()]).exists():
        raise ValidationError('حساب جاري الفروع المحفوظ مستقل عن أدوار التكلفة.')
    result={role:accounts[code] if code else None for role,code in codes.items()}
    if any(account and (account.kind,account.normal_side)!=ROLES[role] for role,account in result.items()):
        raise ValidationError('تصنيف الحساب وطبيعته لا يطابقان دور التكلفة.')
    if CashRegister.objects.filter(cash_account_id__in=[a.pk for a in result.values() if a]).exists():
        raise ValidationError('حساب صندوق البيع مستقل عن إعداد التكلفة.')
    return result


@transaction.atomic
def revise_cost_setup(actor_id,*,branch_id,expected_version,effective_on,state,account_codes,operation_key,reason,method='moving_average'):
    lock_access();branch=_branch(actor_id,branch_id,writing=True)
    if type(expected_version) is not int or not 0<=expected_version<2147483647:
        raise ValidationError('إصدار الإعداد غير صالح.')
    day=_date(effective_on);codes=_codes(account_codes);reason=_text(reason,300)
    if method!='moving_average' or state not in ('configured','blocked'):
        raise ValidationError('طريقة التكلفة أو حالة الإعداد غير صالحة.')
    if state=='blocked' and any(codes.values()):raise ValidationError('الحظر لا يحمل تعيين حسابات.')
    try:key=uuid.UUID(str(operation_key))
    except (ValueError,TypeError,AttributeError):raise ValidationError('مفتاح الطلب غير صالح.') from None
    if not key.int:raise ValidationError('مفتاح الطلب غير صالح.')
    intent=dict(company=str(current_company().pk),actor=str(actor_id),branch=str(branch.pk),version=expected_version,
                effective_on=day.isoformat(),method=method,state=state,codes=codes,reason=reason)
    digest=hashlib.sha256(json.dumps(intent,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    previous=CostSetupRevision.objects.filter(operation_key=key).first()
    if previous:
        if previous.payload_digest!=digest:raise ValidationError('مفتاح الطلب مستخدم بمحتوى مختلف.')
        return previous
    latest=CostSetupRevision.objects.filter(branch=branch).order_by('-version').first()
    if expected_version!=(latest.version if latest else 0):raise ValidationError('تغير إعداد التكلفة؛ حدّث الصفحة.')
    accounts=_validate_accounts(codes) if state=='configured' else dict.fromkeys(ROLES)
    period=_open_period(day) if state=='configured' else None
    snapshot=dict(schema=1,branch_id=str(branch.pk),branch_code=branch.code,branch_name=branch.name,
                  version=expected_version+1,method=method,effective_on=day.isoformat(),state=state,
                  period=period_snapshot(period)|{'id':str(period.pk)} if period else None,
                  accounts={role:account_snapshot(a)|{'id':str(a.pk)} if a else None for role,a in accounts.items()})
    row=CostSetupRevision.objects.create(branch=branch,version=expected_version+1,method=method,effective_on=day,state=state,
        period=period,**accounts,snapshot=snapshot,operation_key=key,payload_digest=digest,reason=reason,created_by_id=actor_id)
    audit(actor_id,'inventory.cost_setup.revised',row.pk)
    return row


@transaction.atomic
def cost_setup_status(actor_id,*,branch_id,as_of=None,page=1):
    lock_access();branch=_branch(actor_id,branch_id)
    day=timezone.localdate() if as_of is None else _date(as_of)
    rows=CostSetupRevision.objects.filter(branch=branch)
    latest=rows.select_related('period',*ROLES).order_by('-version').first()
    history=Paginator(rows.order_by('-version').values('id','version','state','effective_on'),20).get_page(page)
    history.object_list=list(history)
    state='missing';review_code=None
    if latest:
        if latest.state=='blocked':state='blocked'
        elif latest.effective_on>day:state='scheduled'
        else:
            state='configured_unposted'
            try:_validate_accounts({role:getattr(latest,role).code if getattr(latest,role) else None for role in ROLES})
            except ValidationError:state='needs_review';review_code='accounts_unavailable'
            if not latest.period or latest.period.state!='open' or not latest.period.starts_on<=latest.effective_on<=latest.period.ends_on:
                state='needs_review';review_code='period_unavailable'
    configuration=None
    if latest:
        configuration=dict(id=latest.pk,version=latest.version,method=latest.method,effective_on=latest.effective_on,
            accounts=latest.snapshot['accounts'],period=latest.snapshot['period'])
    opening=CostOpening.objects.filter(branch=branch,reverses__isnull=True,correction__isnull=True).values('id','total','day').first()
    if opening:state='opening_frozen'
    return dict(branch_id=branch.pk,branch_code=branch.code,branch_name=branch.name,state=state,review_code=review_code,
        configuration=configuration,history=history,can_post=False,can_value=False,opening_required=not bool(opening),opening=opening)
