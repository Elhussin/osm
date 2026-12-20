"""Actual invoice-linked supplier refund receipts, never automatic bank transfers."""
import uuid
from decimal import Decimal, localcontext
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from access.authorization import current_company
from access.services import audit
from finance import journals
from finance.journal_money import amount
from finance.models import JournalOperation
from finance.setup_services import account_snapshot
from .models import SupplierPayment
from .payments import _start, _request, _flush, effective_refunds
from .payment_review import _invoice
from .payment_sources import payment_source_status
from .money import uuid_value
from .returns import settlement


def _funds(account_id, branch, day):
    from finance.models import JournalLine
    rows=JournalLine.objects.filter(account_id=account_id,entry__branch_id=branch,entry__entry_date__lte=day).aggregate(d=Sum('debit'),c=Sum('credit'))
    with localcontext() as context:
        context.prec=60
        return (rows['d'] or Decimal('0.00'))-(rows['c'] or Decimal('0.00'))


def _expected_funds(value):
    if isinstance(value,bool) or not isinstance(value,(str,int,Decimal)) or len(str(value))>42:
        raise ValidationError('رصيد المراجعة غير صالح.')
    try: result=Decimal(str(value))
    except Exception: raise ValidationError('رصيد المراجعة غير صالح.') from None
    if not result.is_finite() or result.as_tuple().exponent < -2 or result.adjusted()>35:
        raise ValidationError('رصيد المراجعة غير صالح.')
    return result


@transaction.atomic
def refund_entry(actor, *, branch_id, purchase_id):
    branch=_start(actor,branch_id,'supplier_payment.read')
    invoice=_invoice(actor,branch,purchase_id)
    return dict(invoice=invoice,position=settlement(invoice),refunds=list(SupplierPayment.objects.filter(
        purpose='refund',invoice=invoice,branch_id=branch).order_by('created_at','pk')))


@transaction.atomic
def review_supplier_refund(actor, *, branch_id, purchase_id, source_kind, proposed_amount):
    branch=_start(actor,branch_id,'supplier_refund.record')
    invoice=_invoice(actor,branch,purchase_id)
    position=settlement(invoice);value=amount(proposed_amount)
    if not 0<value<=position['supplier_receivable']:
        raise ValidationError('مبلغ الاسترداد موجب ولا يتجاوز الرصيد المستحق على المورد.')
    source=payment_source_status(actor,branch_id=branch,source_kind=source_kind)
    if source['state']!='configured':raise ValidationError('أعد إعداد وجهة البنك أو الخزينة قبل تسجيل الاسترداد.')
    account=source['configuration']['account']
    creditors=list(invoice.posted_entry.lines.filter(credit__gt=0).select_related('account'))
    if len(creditors)!=1 or creditors[0].credit!=invoice.total:
        raise ValidationError('حساب الذمة الأصلي غير متاح.')
    payable=creditors[0].account
    journals._accounts([dict(account_code=payable.code),dict(account_code=account['code'])])
    if str(payable.pk)==account['id']:raise ValidationError('وجهة الاسترداد لا تكون حساب الذمة.')
    today=timezone.localdate();journals._open_period(today)
    funds=_funds(account['id'],branch,today)
    with localcontext() as context:
        context.prec=60;after_credit=position['supplier_receivable']-value;after_funds=funds+value
    return dict(invoice=invoice,position=position,proposed_amount=value,credit_after=after_credit,
        funds=funds,funds_after=after_funds,source=source,payable=account_snapshot(payable)|{'id':str(payable.pk)},today=today)


@transaction.atomic
def record_supplier_refund(actor, *, branch_id, purchase_id, source_kind, proposed_amount, reference, reason,
                           expected_source_version,expected_credit,expected_funds,operation_key):
    branch=_start(actor,branch_id,'supplier_refund.record')
    value=amount(proposed_amount);credit=amount(expected_credit);funds=_expected_funds(expected_funds)
    if type(expected_source_version) is not int or expected_source_version<1:raise ValidationError('إصدار الوجهة غير صالح.')
    purchase_id=uuid_value(purchase_id)
    key,reference,normalized,reason,digest,previous=_request(actor,branch,'supplier_refund',operation_key,reference,reason,
        invoice=purchase_id,source_kind=source_kind,amount=format(value,'.2f'),source_version=expected_source_version,
        credit=format(credit,'.2f'),funds=format(funds,'.2f'))
    if previous:return previous
    review=review_supplier_refund(actor,branch_id=branch,purchase_id=purchase_id,source_kind=source_kind,proposed_amount=value)
    source=review['source']
    if source['version']!=expected_source_version or review['position']['supplier_receivable']!=credit or review['funds']!=funds:
        raise ValidationError('تغير الرصيد المستحق أو رصيد الوجهة أو إعدادها؛ أعد المراجعة.')
    if SupplierPayment.objects.filter(source_account_id=source['configuration']['account']['id'],
        normalized_reference=normalized,reverses__isnull=True).exists():
        raise ValidationError('مرجع الحركة مسجل لهذه الوجهة؛ راجع السند السابق.')
    row=SupplierPayment.objects.create(purpose='refund',invoice=review['invoice'],branch_id=branch,
        source_id=source['configuration_id'],source_account_id=source['configuration']['account']['id'],
        payable_account_id=review['payable']['id'],period=journals._open_period(review['today']),entry_date=review['today'],
        amount=value,funds_before=funds,outstanding_before=review['position']['outstanding'],reference=reference,
        normalized_reference=normalized,reason=reason,operation_key=key,payload_digest=digest,created_by_id=actor,
        snapshot=dict(schema=1,purpose='refund',company_id=str(current_company().pk),source=source['configuration'],
            payable=review['payable'],invoice_reference=review['invoice'].reference,supplier_name=review['invoice'].data['supplier']['name']))
    entry=journals._publish(actor,branch_id=branch,period=row.period,entry_date=row.entry_date,reference=reference,
        description=reason,debit=value,credit=value,supplier_payment=row,rows=[
            dict(account_id=row.source_account_id,debit=value,credit=Decimal('0.00'),description=reason,account_snapshot=row.snapshot['source']['account']),
            dict(account_id=row.payable_account_id,debit=Decimal('0.00'),credit=value,description=reason,account_snapshot=row.snapshot['payable'])])
    JournalOperation.objects.create(entry=entry,kind='supplier_refunded',operation_key=uuid.uuid5(key,'supplier-refund-journal'),
        payload_digest=digest,reason=reason,created_by_id=actor)
    audit(actor,'supplier_refund.posted',row.pk);_flush();row.refresh_from_db()
    return row


@transaction.atomic
def reverse_supplier_refund(actor, *, branch_id, refund_id, reference, reason, operation_key):
    branch=_start(actor,branch_id,'supplier_refund.reverse');refund_id=uuid_value(refund_id)
    key,reference,normalized,reason,digest,previous=_request(actor,branch,'supplier_refund_reverse',operation_key,reference,reason,refund=refund_id)
    if previous:return previous
    try:original=SupplierPayment.objects.select_related('invoice','posted_entry').get(pk=refund_id,branch_id=branch,purpose='refund')
    except SupplierPayment.DoesNotExist:raise PermissionDenied from None
    if original.reverses_id or SupplierPayment.objects.filter(reverses=original).exists():raise ValidationError('سند الاسترداد عكسي أو مصحح بالفعل.')
    accounts=journals._accounts([dict(account_code=original.snapshot['source']['account']['code']),dict(account_code=original.snapshot['payable']['code'])])
    if {a.pk for a in accounts.values()}!={original.source_account_id,original.payable_account_id}:
        raise ValidationError('حسابات السند الأصلية غير متاحة.')
    today=timezone.localdate();period=journals._open_period(today);funds=_funds(original.source_account_id,branch,today)
    if funds<original.amount:raise ValidationError('رصيد البنك أو الخزينة لا يكفي لتصحيح الاسترداد دون تجاوز الرصيد.')
    position=settlement(original.invoice)
    row=SupplierPayment.objects.create(purpose='refund',invoice=original.invoice,branch_id=branch,source=original.source,
        source_account_id=original.source_account_id,payable_account_id=original.payable_account_id,period=period,
        entry_date=today,amount=original.amount,funds_before=funds,outstanding_before=position['outstanding'],
        reference=reference,normalized_reference=normalized,reason=reason,snapshot=original.snapshot,
        operation_key=key,payload_digest=digest,reverses=original,created_by_id=actor)
    entry=journals._publish(actor,branch_id=branch,period=period,entry_date=today,reference=reference,description=reason,
        debit=row.amount,credit=row.amount,reverses=original.posted_entry,supplier_payment=row,rows=[dict(
            account_id=l.account_id,debit=l.credit,credit=l.debit,description=reason,account_snapshot=l.account_snapshot)
            for l in original.posted_entry.lines.order_by('position')])
    JournalOperation.objects.create(entry=entry,kind='supplier_refund_rev',operation_key=uuid.uuid5(key,'supplier-refund-reversal'),
        payload_digest=digest,reason=reason,created_by_id=actor)
    audit(actor,'supplier_refund.reversed',row.pk);_flush();row.refresh_from_db()
    return row


@transaction.atomic
def refund_detail(actor, *, branch_id, refund_id):
    branch=_start(actor,branch_id,'supplier_payment.read')
    try:row=SupplierPayment.objects.select_related('invoice','branch','posted_entry').get(pk=uuid_value(refund_id),branch_id=branch,purpose='refund')
    except (SupplierPayment.DoesNotExist,ValidationError):raise PermissionDenied from None
    return dict(receipt=row,invoice=row.invoice,position=settlement(row.invoice),inverse=SupplierPayment.objects.filter(reverses=row).first())
