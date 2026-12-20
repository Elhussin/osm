"""Invoice-linked same-branch bank/treasury receipts; no external bank calls."""
import uuid
from decimal import Decimal
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,transaction
from django.db.models import Sum
from django.utils import timezone
from access.authorization import require
from access.services import lock_access,audit
from finance import journals
from finance.models import JournalOperation,JournalLine
from finance.journal_money import amount
from finance.setup_services import _text,account_snapshot
from sales.taxes import _request
from purchasing.models import SupplierPaymentSourceRevision
from purchasing.payment_sources import validate_account
from purchasing.posting import _normalize_ref
from .models import TradeInvoice,TradeCollection
from .positions import invoice_position
from .services import customer_detail


def net_collected(invoice_id):
    return TradeCollection.objects.filter(invoice_id=invoice_id,reverses__isnull=True,correction__isnull=True).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')


def _access(actor,branch,customer,action):
    lock_access()
    for permission in ('trade_collection.read','trade_invoice.review','trade_order.read','ledger.read'):require(actor,permission,[branch])
    if action!='trade_collection.read':require(actor,action,[branch]);require(actor,'ledger.post',[branch])
    customer_detail(actor,branch_id=branch,customer_id=customer)


def _invoice(branch,customer,invoice_id):
    try:return TradeInvoice.objects.select_related('mapping','posted_entry').get(pk=invoice_id,branch_id=branch,commitment__order__customer_id=customer,reverses__isnull=True)
    except (TradeInvoice.DoesNotExist,ValueError,ValidationError):raise PermissionDenied from None


def _source(branch,kind):
    if kind not in ('bank','treasury'):raise ValidationError('اختر البنك أو الخزينة المستقلة.')
    source=SupplierPaymentSourceRevision.objects.filter(branch_id=branch,source_kind=kind).select_related('account').order_by('-version').first()
    if source is None or source.state!='configured':raise ValidationError('مصدر التحصيل غير مهيأ أو محظور؛ راجع إعداد البنك والخزينة.')
    bank=validate_account(source.account.code,branch,kind)
    if source.snapshot.get('account')!=account_snapshot(bank)|{'id':str(bank.pk)}:raise ValidationError('تغير حساب المصدر؛ راجع إعداده قبل التحصيل.')
    return source,bank


def _funds(account,branch,day):
    rows=JournalLine.objects.filter(account_id=account,entry__branch_id=branch,entry__entry_date__lte=day)
    total=rows.aggregate(debit=Sum('debit'),credit=Sum('credit'))
    return (total['debit'] or Decimal('0'))-(total['credit'] or Decimal('0'))


@transaction.atomic
def review_collection(actor,*,branch_id,customer_id,invoice_id,source_kind):
    _access(actor,branch_id,customer_id,'trade_collection.record')
    invoice=_invoice(branch_id,customer_id,invoice_id)
    if TradeInvoice.objects.filter(reverses=invoice).exists():raise ValidationError('الفاتورة مصححة؛ لا تحصيل جديد.')
    remaining=invoice_position(invoice)['outstanding']
    if remaining<=0:raise ValidationError('الفاتورة مسددة بالكامل.')
    source,bank=_source(branch_id,source_kind);day=timezone.localdate();period=journals._open_period(day)
    receivable=invoice.posted_entry.lines.get(account_id=invoice.mapping.receivable_id)
    return dict(invoice=invoice,source=source,bank=bank,receivable=receivable,open_amount=remaining,day=day,period=period)


def _flush():
    journals._check_balance()
    with connection.cursor() as c:c.execute('SET CONSTRAINTS trade_collection_complete IMMEDIATE');c.execute('SET CONSTRAINTS trade_collection_complete DEFERRED')
    from .positions import check_credit_fence
    check_credit_fence()


def _publish(actor,receipt,period,original=None):
    bank=receipt.snapshot['bank'];ar=receipt.snapshot['receivable'];value=receipt.amount
    rows=[dict(account_id=receipt.bank_account_id,debit=Decimal('0') if original else value,credit=value if original else Decimal('0'),description='',account_snapshot={k:v for k,v in bank.items() if k!='id'}),
          dict(account_id=receipt.receivable_account_id,debit=value if original else Decimal('0'),credit=Decimal('0') if original else value,description='',account_snapshot={k:v for k,v in ar.items() if k!='id'})]
    entry=journals._publish(actor,branch_id=receipt.branch_id,period=period,entry_date=receipt.collected_on,reference=receipt.reference,description=receipt.reason,
        debit=value,credit=value,rows=rows,trade_collection=receipt,reverses=original.posted_entry if original else None)
    JournalOperation.objects.create(entry=entry,kind='trade_collect_rev' if original else 'trade_collected',operation_key=uuid.uuid5(receipt.operation_key,'trade-collection-journal'),
        payload_digest=receipt.payload_digest,reason=receipt.reason,created_by_id=actor)
    audit(actor,'trade_collection.reversed' if original else 'trade_collection.recorded',receipt.pk)
    _flush();receipt.refresh_from_db();return receipt


@transaction.atomic
def record_collection(actor,*,branch_id,customer_id,invoice_id,source_kind,proposed_amount,expected_open,expected_source_version,reference,reason,operation_key):
    _access(actor,branch_id,customer_id,'trade_collection.record');invoice=_invoice(branch_id,customer_id,invoice_id)
    value=amount(proposed_amount);expected=amount(expected_open);reference=_text(reference,100);normalized=_normalize_ref(reference)
    if value<=0 or type(expected_source_version) is not int or expected_source_version<1:raise ValidationError('مبلغ التحصيل أو إصدار المصدر غير صالح.')
    key,digest,reason=_request(actor,operation_key,reason,kind='trade_collection.record',invoice=str(invoice.pk),branch=str(branch_id),customer=str(customer_id),source_kind=source_kind,
        value=format(value,'.2f'),expected_open=format(expected,'.2f'),source_version=expected_source_version,reference=reference)
    if not key.int:raise ValidationError('مفتاح العملية غير صالح.')
    prior=TradeCollection.objects.filter(operation_key=key).first()
    if prior:
        if prior.payload_digest!=digest:raise ValidationError('مفتاح العملية مستخدم بمحتوى مختلف.')
        return prior
    plan=review_collection(actor,branch_id=branch_id,customer_id=customer_id,invoice_id=invoice.pk,source_kind=source_kind)
    if plan['open_amount']!=expected or plan['source'].version!=expected_source_version:raise ValidationError('تغير المتبقي أو إعداد المصدر؛ حدّث الصفحة.')
    if value>plan['open_amount']:raise ValidationError('التحصيل يتجاوز المتبقي على الفاتورة.')
    if TradeCollection.objects.filter(branch_id=branch_id,source_kind=source_kind,normalized_reference=normalized,reverses__isnull=True).exists():raise ValidationError('مرجع التحصيل مستخدم سابقًا لهذا المصدر.')
    snapshot=dict(bank=account_snapshot(plan['bank'])|{'id':str(plan['bank'].pk)},receivable=plan['receivable'].account_snapshot|{'id':str(plan['receivable'].account_id)})
    receipt=TradeCollection.objects.create(invoice=invoice,branch_id=branch_id,source=plan['source'],source_kind=source_kind,bank_account=plan['bank'],receivable_account_id=plan['receivable'].account_id,
        collected_on=plan['day'],amount=value,outstanding_before=expected,reference=reference,normalized_reference=normalized,snapshot=snapshot,operation_key=key,payload_digest=digest,reason=reason,created_by_id=actor)
    return _publish(actor,receipt,plan['period'])


@transaction.atomic
def reverse_collection(actor,*,branch_id,customer_id,receipt_id,operation_key,reason):
    _access(actor,branch_id,customer_id,'trade_collection.reverse')
    try:original=TradeCollection.objects.select_related('posted_entry','invoice').get(pk=receipt_id,branch_id=branch_id,invoice__commitment__order__customer_id=customer_id,reverses__isnull=True)
    except (TradeCollection.DoesNotExist,ValidationError,ValueError):raise PermissionDenied from None
    key,digest,reason=_request(actor,operation_key,reason,kind='trade_collection.reverse',receipt=str(original.pk),branch=str(branch_id),customer=str(customer_id))
    if not key.int:raise ValidationError('مفتاح العملية غير صالح.')
    prior=TradeCollection.objects.filter(operation_key=key).first()
    if prior:
        if prior.payload_digest!=digest:raise ValidationError('مفتاح العملية مستخدم بمحتوى مختلف.')
        return prior
    if TradeCollection.objects.filter(reverses=original).exists():raise ValidationError('صحح سند التحصيل سابقًا.')
    position=invoice_position(original.invoice)
    if position['refunded']>0 and position['customer_credit']<original.amount:raise ValidationError('صحح سندات رد رصيد العميل قبل تصحيح التحصيل الذي يغطيها.')
    day=timezone.localdate();period=journals._open_period(day)
    if _funds(original.bank_account_id,branch_id,day)<original.amount:raise ValidationError('الرصيد الدفتري للمصدر لا يكفي لتصحيح التحصيل.')
    receipt=TradeCollection.objects.create(invoice=original.invoice,branch=original.branch,source=original.source,source_kind=original.source_kind,
        bank_account=original.bank_account,receivable_account=original.receivable_account,reverses=original,collected_on=day,amount=original.amount,
        outstanding_before=invoice_position(original.invoice)['outstanding'],reference=original.reference,normalized_reference=original.normalized_reference,
        snapshot=original.snapshot,operation_key=key,payload_digest=digest,reason=reason,created_by_id=actor)
    return _publish(actor,receipt,period,original)


@transaction.atomic
def collection_detail(actor,*,branch_id,customer_id,receipt_id):
    _access(actor,branch_id,customer_id,'trade_collection.read')
    try:receipt=TradeCollection.objects.select_related('posted_entry','invoice').get(pk=receipt_id,branch_id=branch_id,invoice__commitment__order__customer_id=customer_id,reverses__isnull=True)
    except (TradeCollection.DoesNotExist,ValueError,ValidationError):raise PermissionDenied from None
    return dict(receipt=receipt,correction=TradeCollection.objects.filter(reverses=receipt).select_related('posted_entry').first(),
        remaining=invoice_position(receipt.invoice)['outstanding'])
