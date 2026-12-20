"""Order credit capacity only; no invoice, debt, stock, payment or journal writer."""
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,transaction
from django.db.models import Sum
from access.authorization import require
from access.services import lock_access,audit
from sales.taxes import _request
from .services import customer_detail
from .orders import _row,_calculate,cancel_order
from .models import CreditCommitment,CreditRelease,CustomerRevision


def _scope(actor,branch,customer,action):
    lock_access();require(actor,action,[branch])
    return customer_detail(actor,branch_id=branch,customer_id=customer)


def _current(actor,branch,customer,order,profile):
    row=_row(branch,customer,order)
    if row.state!='draft' or CreditCommitment.objects.filter(order_id=order).exists():raise ValidationError('الطلب ليس مسودة متاحة للاعتماد.')
    if not profile['credit_enabled'] or not profile['data']['active']:raise ValidationError('شروط الآجل غير نشطة لهذا العميل.')
    source=row.snapshot
    result,fiscal=_calculate(actor,branch,customer,profile,source['inputs'],source['document_discount_input']['kind'],source['document_discount_input']['value'])
    if result!=source:raise ValidationError('تغيرت الأسعار أو الضريبة أو الشروط أو التاريخ؛ أعد حفظ المسودة ومراجعتها.')
    if row.payable<=0:raise ValidationError('الطلب الصفري لا يحتاج حجز ائتمان في هذا المسار.')
    terms=CustomerRevision.objects.get(customer_id=customer,version=profile['version'])
    from .invoices import credit_status
    from django.utils import timezone
    from decimal import Decimal
    state=credit_status(customer,timezone.localdate())
    if state['overdue']:raise ValidationError('توجد فاتورة آجلة متأخرة؛ لا يسمح بحجز ائتمان جديد.')
    used=Decimal(str(state['used']))
    if used+row.payable>terms.credit_limit:raise ValidationError('الحد الائتماني الموحد لا يسمح باعتماد هذا الطلب.')
    return row,terms


@transaction.atomic
def review_credit(actor,*,branch_id,customer_id,order_id):
    profile=_scope(actor,branch_id,customer_id,'trade_credit.reserve')
    row,terms=_current(actor,branch_id,customer_id,order_id,profile)
    return dict(order_id=row.order_id,version=row.version,amount=row.payable,payment_days=terms.payment_days)


def _flush():
    with connection.cursor() as c:
        for name in ('trade_credit_commit_complete','trade_credit_release_complete'):
            c.execute(f'SET CONSTRAINTS {name} IMMEDIATE');c.execute(f'SET CONSTRAINTS {name} DEFERRED')


@transaction.atomic
def reserve_credit(actor,*,branch_id,customer_id,order_id,expected_version,operation_key,reason):
    profile=_scope(actor,branch_id,customer_id,'trade_credit.reserve');row=_row(branch_id,customer_id,order_id)
    if type(expected_version) is not int or expected_version<1:raise ValidationError('إصدار الطلب غير صالح.')
    key,digest,reason=_request(actor,operation_key,reason,kind='trade_credit.reserve',branch=str(branch_id),customer=str(customer_id),order=str(order_id),version=expected_version)
    if not key.int:raise ValidationError('مفتاح العملية غير صالح.')
    prior=CreditCommitment.objects.filter(operation_key=key).first()
    if prior:
        if prior.payload_digest!=digest:raise ValidationError('مفتاح العملية مستخدم بمحتوى مختلف.')
        return prior
    if row.version!=expected_version:raise ValidationError('تغير الطلب؛ حدّث الصفحة.')
    row,terms=_current(actor,branch_id,customer_id,order_id,profile)
    result=CreditCommitment.objects.create(order=row.order,revision=row,customer_revision=terms,amount=row.payable,
        operation_key=key,payload_digest=digest,reason=reason,created_by_id=actor)
    audit(actor,'trade_credit.reserved',result.pk);_flush();return result


@transaction.atomic
def release_credit(actor,*,branch_id,customer_id,order_id,operation_key,reason):
    _scope(actor,branch_id,customer_id,'trade_credit.release');row=_row(branch_id,customer_id,order_id)
    try:commit=CreditCommitment.objects.get(order_id=order_id)
    except CreditCommitment.DoesNotExist:raise ValidationError('لا يوجد حجز ائتمان لهذا الطلب.') from None
    key,digest,reason=_request(actor,operation_key,reason,kind='trade_credit.release',branch=str(branch_id),customer=str(customer_id),order=str(order_id),commitment=str(commit.pk))
    if not key.int:raise ValidationError('مفتاح العملية غير صالح.')
    prior=CreditRelease.objects.filter(operation_key=key).first()
    if prior:
        if prior.payload_digest!=digest:raise ValidationError('مفتاح العملية مستخدم بمحتوى مختلف.')
        return prior
    if CreditRelease.objects.filter(commitment=commit).exists():raise ValidationError('حرر الحجز سابقًا.')
    from .models import TradeInvoice
    if TradeInvoice.objects.filter(commitment=commit,reverses__isnull=True,correction__isnull=True).exists():raise ValidationError('صحح الفاتورة المرتبطة قبل تحرير الحجز.')
    result=CreditRelease.objects.create(commitment=commit,operation_key=key,payload_digest=digest,reason=reason,created_by_id=actor)
    cancel_order(actor,branch_id=branch_id,customer_id=customer_id,order_id=order_id,expected_version=row.version,operation_key=key,reason=reason)
    audit(actor,'trade_credit.released',result.pk);_flush();return result
