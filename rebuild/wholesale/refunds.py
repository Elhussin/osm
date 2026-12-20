"""Invoice-linked commercial credit refunds; accounting vouchers, no bank API calls."""
import uuid
from decimal import Decimal
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,transaction
from django.utils import timezone
from access.authorization import require
from access.services import audit
from finance import journals
from finance.journal_money import amount
from finance.models import JournalOperation
from finance.setup_services import _text,account_snapshot
from purchasing.posting import _normalize_ref
from .collections import _access as financial_access,_invoice,_source
from .models import TradeRefund,TradeInvoice
from .positions import invoice_position,check_credit_fence
from sales.taxes import _request


def _access(actor,branch,customer,action):
    financial_access(actor,branch,customer,'trade_collection.read')
    require(actor,'trade_refund.read',[branch]);require(actor,action,[branch])
    if action!='trade_refund.read':require(actor,'ledger.post',[branch])


def _funds(account,branch,day):
    with connection.cursor() as cursor:
        cursor.execute('SELECT trade_collection_funds(%s,%s,%s)',[account,branch,day]);return cursor.fetchone()[0]


def _expected(value):
    if isinstance(value,bool) or not isinstance(value,(str,int,Decimal)) or len(str(value))>42:raise ValidationError('رصيد المراجعة غير صالح.')
    try:result=Decimal(str(value))
    except Exception:raise ValidationError('رصيد المراجعة غير صالح.') from None
    if not result.is_finite() or result.as_tuple().exponent < -2 or result.adjusted()>35:raise ValidationError('رصيد المراجعة غير صالح.')
    return result


@transaction.atomic
def review_refund(actor,*,branch_id,customer_id,invoice_id,source_kind):
    _access(actor,branch_id,customer_id,'trade_refund.record');invoice=_invoice(branch_id,customer_id,invoice_id)
    if TradeInvoice.objects.filter(reverses=invoice).exists():raise ValidationError('الفاتورة مصححة.')
    position=invoice_position(invoice)
    if position['customer_credit']<=0:raise ValidationError('لا رصيد مستحق للعميل على هذه الفاتورة.')
    source,bank=_source(branch_id,source_kind);day=timezone.localdate();period=journals._open_period(day)
    receivable=invoice.posted_entry.lines.get(account_id=invoice.mapping.receivable_id)
    journals._accounts([dict(account_code=receivable.account_snapshot['code'])])
    return dict(invoice=invoice,position=position,source=source,bank=bank,receivable=receivable,day=day,period=period,funds=_funds(bank.pk,branch_id,day))


def _flush():
    journals._check_balance()
    with connection.cursor() as cursor:
        cursor.execute('SET CONSTRAINTS trade_refund_complete IMMEDIATE');cursor.execute('SET CONSTRAINTS trade_refund_complete DEFERRED')
    check_credit_fence()


def _publish(actor,row,period,original=None):
    value=row.amount;zero=Decimal('0.00')
    rows=[dict(account_id=row.bank_account_id,debit=value if original else zero,credit=zero if original else value,description='',account_snapshot={k:v for k,v in row.snapshot['bank'].items() if k!='id'}),
          dict(account_id=row.receivable_account_id,debit=zero if original else value,credit=value if original else zero,description='',account_snapshot={k:v for k,v in row.snapshot['receivable'].items() if k!='id'})]
    entry=journals._publish(actor,branch_id=row.branch_id,period=period,entry_date=row.refunded_on,reference=row.reference,description=row.reason,
        debit=value,credit=value,rows=rows,trade_refund=row,reverses=original.posted_entry if original else None)
    JournalOperation.objects.create(entry=entry,kind='trade_refund_rev' if original else 'trade_refunded',operation_key=uuid.uuid5(row.operation_key,'trade-refund-journal'),payload_digest=row.payload_digest,reason=row.reason,created_by_id=actor)
    audit(actor,'trade_refund.reversed' if original else 'trade_refund.recorded',row.pk);_flush();return row


@transaction.atomic
def record_refund(actor,*,branch_id,customer_id,invoice_id,source_kind,proposed_amount,expected_credit,expected_funds,expected_source_version,reference,reason,operation_key):
    _access(actor,branch_id,customer_id,'trade_refund.record');invoice=_invoice(branch_id,customer_id,invoice_id)
    value=amount(proposed_amount);credit=amount(expected_credit);funds=_expected(expected_funds);reference=_text(reference,100);normalized=_normalize_ref(reference)
    if value<=0 or type(expected_source_version) is not int or expected_source_version<1:raise ValidationError('المبلغ أو إصدار المصدر غير صالح.')
    key,digest,reason=_request(actor,operation_key,reason,kind='trade_refund.record',invoice=str(invoice.pk),branch=str(branch_id),customer=str(customer_id),source_kind=source_kind,
        value=format(value,'.2f'),expected_credit=format(credit,'.2f'),expected_funds=format(funds,'.2f'),source_version=expected_source_version,reference=reference)
    if not key.int:raise ValidationError('مفتاح العملية غير صالح.')
    prior=TradeRefund.objects.filter(operation_key=key).first()
    if prior:
        if prior.payload_digest!=digest:raise ValidationError('مفتاح العملية مستخدم بمحتوى مختلف.')
        return prior
    review=review_refund(actor,branch_id=branch_id,customer_id=customer_id,invoice_id=invoice.pk,source_kind=source_kind)
    if review['position']['customer_credit']!=credit or review['source'].version!=expected_source_version or review['funds']!=funds:raise ValidationError('تغير رصيد العميل أو البنك أو إعداد المصدر؛ حدّث المراجعة.')
    if value>credit or value>funds:raise ValidationError('مبلغ الرد يتجاوز رصيد العميل أو الرصيد الدفتري للبنك أو الخزينة.')
    if TradeRefund.objects.filter(branch_id=branch_id,source_kind=source_kind,normalized_reference=normalized,reverses__isnull=True).exists():raise ValidationError('مرجع الرد مستخدم سابقًا لهذا المصدر.')
    row=TradeRefund.objects.create(invoice=invoice,branch_id=branch_id,source=review['source'],source_kind=source_kind,bank_account=review['bank'],receivable_account_id=review['receivable'].account_id,
        refunded_on=review['day'],amount=value,credit_before=credit,funds_before=funds,reference=reference,normalized_reference=normalized,
        snapshot=dict(bank=account_snapshot(review['bank'])|{'id':str(review['bank'].pk)},receivable=review['receivable'].account_snapshot|{'id':str(review['receivable'].account_id)}),
        operation_key=key,payload_digest=digest,reason=reason,created_by_id=actor)
    return _publish(actor,row,review['period'])


@transaction.atomic
def reverse_refund(actor,*,branch_id,customer_id,refund_id,operation_key,reason):
    _access(actor,branch_id,customer_id,'trade_refund.reverse')
    try:original=TradeRefund.objects.select_related('posted_entry','invoice').get(pk=refund_id,branch_id=branch_id,invoice__commitment__order__customer_id=customer_id,reverses__isnull=True)
    except (TradeRefund.DoesNotExist,ValueError,ValidationError):raise PermissionDenied from None
    key,digest,reason=_request(actor,operation_key,reason,kind='trade_refund.reverse',branch=str(branch_id),customer=str(customer_id),refund=str(original.pk))
    if not key.int:raise ValidationError('مفتاح العملية غير صالح.')
    prior=TradeRefund.objects.filter(operation_key=key).first()
    if prior:
        if prior.payload_digest!=digest:raise ValidationError('مفتاح العملية مستخدم بمحتوى مختلف.')
        return prior
    if TradeRefund.objects.filter(reverses=original).exists():raise ValidationError('صحح السند سابقًا.')
    accounts=journals._accounts([dict(account_code=original.snapshot[k]['code']) for k in ('bank','receivable')])
    if {a.pk for a in accounts.values()}!={original.bank_account_id,original.receivable_account_id}:raise ValidationError('حسابات السند الأصلي غير متاحة.')
    day=timezone.localdate();period=journals._open_period(day)
    row=TradeRefund.objects.create(invoice=original.invoice,branch_id=branch_id,source=original.source,source_kind=original.source_kind,bank_account_id=original.bank_account_id,receivable_account_id=original.receivable_account_id,
        reverses=original,refunded_on=day,amount=original.amount,credit_before=invoice_position(original.invoice)['customer_credit'],funds_before=_funds(original.bank_account_id,branch_id,day),reference=original.reference,
        normalized_reference=original.normalized_reference,snapshot=original.snapshot,operation_key=key,payload_digest=digest,reason=reason,created_by_id=actor)
    return _publish(actor,row,period,original)


@transaction.atomic
def refund_detail(actor,*,branch_id,customer_id,refund_id):
    _access(actor,branch_id,customer_id,'trade_refund.read')
    try:row=TradeRefund.objects.select_related('posted_entry','invoice').get(pk=refund_id,branch_id=branch_id,invoice__commitment__order__customer_id=customer_id,reverses__isnull=True)
    except (TradeRefund.DoesNotExist,ValueError,ValidationError):raise PermissionDenied from None
    return dict(receipt=row,correction=TradeRefund.objects.filter(reverses=row).select_related('posted_entry').first(),position=invoice_position(row.invoice))
