"""Atomic internal cash collection/refund. No fiscal activation or HTTP bypass."""
import uuid
from decimal import Decimal, localcontext
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.db.models import Sum
from django.utils import timezone
from access.authorization import require, visible_branches
from access.services import lock_access, audit
from finance import journals
from finance.journal_money import amount, MAX_MONEY
from finance.models import JournalOperation
from finance.setup_services import account_snapshot
from .invoices import invoices_for
from .models import Invoice, InvoiceReversal, CashPayment, CashPaymentReversal
from .orders import _shift
from .taxes import _request


def payments_for(actor_id):
    branches = visible_branches(actor_id, 'payment.read').filter(
        pk__in=visible_branches(actor_id, 'invoice.read').values('pk'))
    if not branches.exists():
        raise PermissionDenied
    return CashPayment.objects.filter(invoice__branch__in=branches)


def outstanding(invoice):
    paid = CashPayment.objects.filter(invoice=invoice, reversal__isnull=True).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    with localcontext() as ctx:
        ctx.prec = 50
        return invoice.payable - paid


def _authorize(actor_id, branch_id, *, reversing=False):
    for action in ('invoice.read', 'payment.read', 'payment.record') + (('payment.reverse',) if reversing else ()):
        require(actor_id, action, [branch_id])


def _prior(model, request):
    if request[0].int == 0:
        raise ValidationError('يلزم مفتاح عملية UUID غير صفري.')
    prior = model.objects.filter(operation_key=request[0]).first()
    if prior and prior.payload_digest != request[1]:
        raise ValidationError('مفتاح العملية مستخدم بمحتوى مختلف.')
    return prior


def _complete():
    journals._check_balance()
    with connection.cursor() as cursor:
        cursor.execute('SET CONSTRAINTS sales_cash_payment_complete, sales_cash_refund_complete IMMEDIATE')
        cursor.execute('SET CONSTRAINTS sales_cash_payment_complete, sales_cash_refund_complete DEFERRED')


@transaction.atomic
def collect_cash(actor_id, *, invoice_id, shift_id, value, operation_key, reason):
    lock_access()
    try:
        invoice = invoices_for(actor_id).select_related('posting_profile__receivable').get(pk=invoice_id)
    except (Invoice.DoesNotExist, ValueError, ValidationError):
        raise PermissionDenied from None
    _authorize(actor_id, invoice.branch_id)
    cash = amount(value)
    if cash <= 0:
        raise ValidationError('التحصيل يحتاج مبلغًا موجبًا.')
    request = _request(actor_id, operation_key, reason, kind='cash_payment', invoice_id=str(invoice.pk),
                       shift_id=str(shift_id), amount=format(cash, '.2f'))
    prior = _prior(CashPayment, request)
    if prior:
        return prior
    shift = _shift(actor_id, shift_id, invoice.branch_id)
    from .shifts import expected_cash
    with localcontext() as ctx:
        ctx.prec = 50
        if expected_cash(shift) + cash > MAX_MONEY:
            raise ValidationError('يتجاوز التحصيل سعة جرد الوردية؛ أغلقها وافتح وردية جديدة.')
    day = timezone.localdate()
    if InvoiceReversal.objects.filter(invoice=invoice).exists() or day < invoice.issued_on or cash > outstanding(invoice):
        raise ValidationError('الفاتورة معكوسة أو المبلغ يتجاوز الرصيد المتبقي أو يسبق تاريخها.')
    period = journals._open_period(day)
    codes = (shift.register.cash_account.code, invoice.posting_profile.receivable.code)
    if codes[0] == codes[1]:
        raise ValidationError('حساب النقدية مستقل عن حساب الذمم.')
    accounts = journals._accounts([{'account_code': code} for code in codes])
    child_key = uuid.uuid5(request[0], 'cash-payment-journal')
    if JournalOperation.objects.filter(operation_key=child_key).exists():
        raise ValidationError('مفتاح القيد التابع مستخدم؛ لا تبني لعملية قديمة.')
    payment = CashPayment.objects.create(invoice=invoice, shift=shift, amount=cash, received_on=day, period=period,
        cash_account=accounts[codes[0]], receivable_account=accounts[codes[1]], operation_key=request[0],
        payload_digest=request[1], reason=request[2], created_by_id=actor_id)
    rows = [dict(account_id=accounts[code].pk, debit=cash if index == 0 else Decimal('0.00'),
                 credit=cash if index == 1 else Decimal('0.00'), description='', account_snapshot=account_snapshot(accounts[code]))
            for index, code in enumerate(codes)]
    entry = journals._publish(actor_id, branch_id=invoice.branch_id, period=period, entry_date=day,
        reference=str(payment.pk), description=request[2], debit=cash, credit=cash, rows=rows, payment=payment)
    journal_request = journals._request(actor_id, 'cash_payment_posted', child_key, request[2], payment=payment.pk)
    journals._record(actor_id, 'cash_payment_posted', journal_request, entry=entry)
    audit(actor_id, 'sales.cash.collected', payment.pk)
    _complete()
    return payment


@transaction.atomic
def reverse_cash(actor_id, *, payment_id, shift_id, operation_key, reason):
    lock_access()
    try:
        payment = payments_for(actor_id).select_related('invoice', 'posted_entry', 'shift').get(pk=payment_id)
    except (CashPayment.DoesNotExist, ValueError, ValidationError):
        raise PermissionDenied from None
    _authorize(actor_id, payment.invoice.branch_id, reversing=True)
    request = _request(actor_id, operation_key, reason, kind='cash_payment_reversal', payment_id=str(payment.pk), shift_id=str(shift_id))
    prior = _prior(CashPaymentReversal, request)
    if prior:
        return prior
    from .returns import active_returns
    if active_returns(payment.invoice_id).exists():raise ValidationError('صحح المرتجعات النافذة قبل عكس التحصيل.')
    shift = _shift(actor_id, shift_id, payment.invoice.branch_id)
    from .shifts import expected_cash
    if shift.register_id != payment.shift.register_id or expected_cash(shift) < payment.amount:
        raise ValidationError('العكس يحتاج الصندوق الأصلي وعهدة نقدية كافية في وردية مفتوحة.')
    if CashPaymentReversal.objects.filter(payment=payment).exists():
        raise ValidationError('سبق عكس هذه الدفعة.')
    day = timezone.localdate()
    if day < payment.received_on:
        raise ValidationError('تاريخ العكس لا يسبق التحصيل.')
    period = journals._open_period(day)
    child_key = uuid.uuid5(request[0], 'cash-refund-journal')
    if JournalOperation.objects.filter(operation_key=child_key).exists():
        raise ValidationError('مفتاح القيد التابع مستخدم.')
    original = payment.posted_entry
    rows = [dict(account_id=row.account_id, debit=row.credit, credit=row.debit,
                 description=row.description, account_snapshot=row.account_snapshot) for row in original.lines.order_by('position')]
    entry = journals._publish(actor_id, branch_id=payment.invoice.branch_id, period=period, entry_date=day,
        reference=str(payment.pk), description=request[2], debit=payment.amount, credit=payment.amount, rows=rows, reverses=original)
    journal_request = journals._request(actor_id, 'journal_reversed', child_key, request[2], payment=payment.pk, entry_date=day)
    journals._record(actor_id, 'journal_reversed', journal_request, entry=entry)
    reversal = CashPaymentReversal.objects.create(payment=payment, shift=shift, entry=entry, operation_key=request[0],
        payload_digest=request[1], reason=request[2], created_by_id=actor_id)
    audit(actor_id, 'sales.cash.reversed', reversal.pk)
    _complete()
    return reversal
