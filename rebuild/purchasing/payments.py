"""Single-invoice supplier disbursement and exact saved correction."""
import hashlib
import json
import uuid
from decimal import Decimal, localcontext
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.db.models import Sum
from django.utils import timezone
from access.authorization import require,current_company
from access.services import lock_access,audit
from finance import journals
from finance.journal_money import amount
from finance.models import Account,JournalOperation
from finance.setup_services import _text
from .models import SupplierPayment,PurchaseInvoice,SupplierPaymentSourceRevision
from .returns import settlement
from .money import optional,uuid_value


def effective_payments(invoice_id):
    return SupplierPayment.objects.filter(purpose='payment',invoice_id=invoice_id,reverses__isnull=True,reversal__isnull=True)


def effective_refunds(invoice_id):
    return SupplierPayment.objects.filter(purpose='refund',invoice_id=invoice_id,reverses__isnull=True,reversal__isnull=True)


def refunded_amount(invoice_id):
    return effective_refunds(invoice_id).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')


def paid_amount(invoice_id):
    return effective_payments(invoice_id).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')


def _start(actor,branch_id,action):
    lock_access()
    try:branch_id=uuid_value(branch_id)
    except ValidationError:raise PermissionDenied from None
    require(actor,'supplier.read')
    for name in ('purchase.read','supplier_payment.read','ledger.read',action):require(actor,name,[branch_id])
    if action!='supplier_payment.read':require(actor,'ledger.post',[branch_id])
    return branch_id


def _request(actor,branch,kind,key,reference,reason,**values):
    from .posting import _normalize_ref
    reference=_text(optional(reference,100),100);reason=_text(optional(reason,300),300)
    normalized=_normalize_ref(reference)
    if len(normalized)>100:raise ValidationError('مرجع الدفعة يتجاوز الحد بعد توحيده.')
    try:
        key=uuid.UUID(str(key))
        if not key.int:raise ValueError
    except (ValueError,TypeError,AttributeError):raise ValidationError('مفتاح السداد غير صالح.') from None
    intent=dict(company=str(current_company().pk),actor=str(actor),branch=str(branch),kind=kind,
        reference=reference,reason=reason,**values)
    digest=hashlib.sha256(json.dumps(intent,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    previous=SupplierPayment.objects.filter(operation_key=key,branch_id=branch).first()
    if previous and previous.payload_digest!=digest:raise ValidationError('مفتاح السداد مستخدم بطلب مختلف.')
    return key,reference,normalized,reason,digest,previous


def _flush():
    journals._check_balance()
    with connection.cursor() as c:
        c.execute('SET CONSTRAINTS purchasing_payment_complete IMMEDIATE')
        c.execute('SET CONSTRAINTS purchasing_payment_complete DEFERRED')


@transaction.atomic
def record_supplier_payment(actor,*,branch_id,purchase_id,source_kind,proposed_amount,reference,reason,
                            expected_source_version,expected_outstanding,expected_funds,operation_key):
    branch=_start(actor,branch_id,'supplier_payment.record')
    value=amount(proposed_amount);remaining=amount(expected_outstanding)
    if isinstance(expected_funds,bool) or not isinstance(expected_funds,(str,int,Decimal)) or len(str(expected_funds))>42:
        raise ValidationError('رصيد المراجعة غير صالح.')
    try:funds=Decimal(str(expected_funds))
    except Exception:raise ValidationError('رصيد المراجعة غير صالح.') from None
    if not funds.is_finite() or funds.as_tuple().exponent < -2 or funds.adjusted()>35:raise ValidationError('رصيد المراجعة غير صالح.')
    if type(expected_source_version) is not int or expected_source_version<1:raise ValidationError('إصدار المصدر غير صالح.')
    purchase_id=uuid_value(purchase_id)
    key,reference,normalized,reason,digest,previous=_request(actor,branch,'pay',operation_key,reference,reason,
        invoice=purchase_id,source_kind=source_kind,amount=format(value,'.2f'),source_version=expected_source_version,
        outstanding=format(remaining,'.2f'),funds=format(funds,'.2f'))
    if previous:return previous
    from .payment_review import review_supplier_payment
    review=review_supplier_payment(actor,branch_id=branch,purchase_id=purchase_id,source_kind=source_kind,
        proposed_amount=value,reference=reference,reason=reason)
    if review['configuration_version']!=expected_source_version or review['outstanding']!=remaining or review['book_balance']!=funds:
        raise ValidationError('تغير رصيد المصدر أو المتبقي أو إعداد الحساب؛ أعد المراجعة.')
    if funds<value:raise ValidationError('الرصيد الدفتري للمصدر لا يكفي للسداد.')
    if SupplierPayment.objects.filter(source_account_id=review['source_account']['id'],normalized_reference=normalized,reverses__isnull=True).exists():
        raise ValidationError('مرجع الدفعة مسجل لهذا المصدر؛ راجع السند السابق.')
    period=journals._open_period(review['today'])
    row=SupplierPayment.objects.create(invoice_id=purchase_id,branch_id=branch,source_id=review['source_revision_id'],
        source_account_id=review['source_account']['id'],payable_account_id=review['payable_account']['id'],period=period,
        entry_date=review['today'],amount=value,funds_before=funds,outstanding_before=remaining,reference=reference,
        normalized_reference=normalized,reason=reason,snapshot=dict(schema=1,company_id=str(current_company().pk),
            source=review['source_snapshot'],payable=review['payable_account'],invoice_reference=review['invoice']['reference'],
            supplier_name=review['invoice']['supplier_name']),operation_key=key,payload_digest=digest,created_by_id=actor)
    entry=journals._publish(actor,branch_id=branch,period=period,entry_date=row.entry_date,reference=reference,description=reason,
        debit=value,credit=value,supplier_payment=row,rows=[
            dict(account_id=row.payable_account_id,debit=value,credit=Decimal('0.00'),description='سداد ذمة المورد',account_snapshot=row.snapshot['payable']),
            dict(account_id=row.source_account_id,debit=Decimal('0.00'),credit=value,description='صرف مصدر سداد الموردين',account_snapshot=row.snapshot['source']['account'])])
    JournalOperation.objects.create(entry=entry,kind='supplier_paid',operation_key=uuid.uuid5(key,'supplier-payment-journal'),
        payload_digest=digest,reason=reason,created_by_id=actor)
    audit(actor,'supplier_payment.posted',row.pk);_flush()
    return row


@transaction.atomic
def reverse_supplier_payment(actor,*,branch_id,payment_id,reference,reason,operation_key):
    branch=_start(actor,branch_id,'supplier_payment.reverse');payment_id=uuid_value(payment_id)
    key,reference,normalized,reason,digest,previous=_request(actor,branch,'reverse',operation_key,reference,reason,payment=payment_id)
    if previous:return previous
    try:original=SupplierPayment.objects.select_related('posted_entry','invoice').get(pk=payment_id,branch_id=branch,purpose='payment')
    except SupplierPayment.DoesNotExist:raise PermissionDenied from None
    if original.reverses_id or SupplierPayment.objects.filter(reverses=original).exists():raise ValidationError('السند عكسي أو مصحح بالفعل.')
    from .returns import ensure_unrefunded
    ensure_unrefunded(original.invoice,original.amount)
    accounts=journals._accounts([dict(account_code=original.snapshot['source']['account']['code']),dict(account_code=original.snapshot['payable']['code'])])
    if {a.pk for a in accounts.values()}!={original.source_account_id,original.payable_account_id}:raise ValidationError('حسابات السند الأصلية غير متاحة.')
    today=timezone.localdate();period=journals._open_period(today)
    ledger=original.source_account.journalline_set.filter(entry__branch_id=branch,entry__entry_date__lte=today).aggregate(debit=Sum('debit'),credit=Sum('credit'))
    with localcontext() as ctx:
        ctx.prec=60;funds=(ledger['debit'] or Decimal('0.00'))-(ledger['credit'] or Decimal('0.00'));remaining=settlement(original.invoice)['outstanding']
    row=SupplierPayment.objects.create(invoice=original.invoice,branch_id=branch,source=original.source,
        source_account_id=original.source_account_id,payable_account_id=original.payable_account_id,period=period,entry_date=today,
        amount=original.amount,funds_before=funds,outstanding_before=remaining,reference=reference,normalized_reference=normalized,
        reason=reason,snapshot=original.snapshot,operation_key=key,payload_digest=digest,reverses=original,created_by_id=actor)
    entry=journals._publish(actor,branch_id=branch,period=period,entry_date=today,reference=reference,description=reason,
        debit=row.amount,credit=row.amount,reverses=original.posted_entry,supplier_payment=row,rows=[dict(account_id=l.account_id,
            debit=l.credit,credit=l.debit,description='تصحيح سند سداد المورد',account_snapshot=l.account_snapshot)
            for l in original.posted_entry.lines.order_by('position')])
    JournalOperation.objects.create(entry=entry,kind='supplier_pay_rev',operation_key=uuid.uuid5(key,'supplier-payment-reversal-journal'),
        payload_digest=digest,reason=reason,created_by_id=actor)
    audit(actor,'supplier_payment.reversed',row.pk);_flush()
    return row


@transaction.atomic
def payment_detail(actor,*,branch_id,payment_id):
    branch=_start(actor,branch_id,'supplier_payment.read')
    try:row=SupplierPayment.objects.select_related('posted_entry','branch').get(pk=payment_id,branch_id=branch,purpose='payment')
    except (SupplierPayment.DoesNotExist,ValueError,ValidationError):raise PermissionDenied from None
    inverse=SupplierPayment.objects.filter(reverses=row).first()
    return dict(payment=row,journal_number=row.posted_entry.display_number,inverse=inverse)
