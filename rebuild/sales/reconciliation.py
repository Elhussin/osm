"""Scoped shift cash/linked-ledger projections; never posts an adjustment."""
from decimal import Decimal, localcontext
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Sum, F, Q, Value, CharField, Exists, OuterRef, Subquery, IntegerField
from django.utils import timezone
from access.authorization import allowed, require
from access.services import lock_access
from finance.models import JournalEntry, JournalLine
from .models import CashShift, ShiftEvent, CashPayment, CashPaymentReversal, SaleReturn
from .shifts import shifts_for

ZERO = Decimal('0.00')


def _totals(rows, field):
    result = rows.aggregate(count=Count('pk'), total=Sum(field))
    return result['count'], result['total'] or ZERO


def _page(rows, number, project=lambda row: row):
    page = Paginator(rows, 20).get_page(number)
    page.object_list = [project(row) for row in page]
    return page


def _valid_sources(rows, shift, refund=False):
    entry = 'entry' if refund else 'posted_entry'
    amount = 'payment__amount' if refund else 'amount'
    cash = 'payment__cash_account_id' if refund else 'cash_account_id'
    receivable = 'payment__receivable_account_id' if refund else 'receivable_account_id'
    lines = JournalLine.objects.filter(entry_id=OuterRef(entry+'__pk'))
    cash_line = lines.filter(account_id=OuterRef(cash), debit=0 if refund else OuterRef(amount),
                             credit=OuterRef(amount) if refund else 0)
    receivable_line = lines.filter(account_id=OuterRef(receivable), debit=OuterRef(amount) if refund else 0,
                                   credit=0 if refund else OuterRef(amount))
    count = lines.order_by().values('entry_id').annotate(n=Count('pk')).values('n')
    good = rows.annotate(cash_ok=Exists(cash_line), receivable_ok=Exists(receivable_line),
        line_count=Subquery(count, output_field=IntegerField())).filter(cash_ok=True, receivable_ok=True, line_count=2,
            **{entry+'__branch_id':shift.branch_id, entry+'__currency':'SAR', entry+'__total_debit':F(amount),
               entry+'__total_credit':F(amount), entry+'__created_by_id':F('created_by_id'),
               cash:shift.register_snapshot['cash_account_id']})
    if refund:
        good = good.filter(entry__reverses__payment_id=F('payment_id'), entry__entry_date__gte=F('payment__received_on'))
    else:
        good = good.filter(posted_entry__period_id=F('period_id'), posted_entry__entry_date=F('received_on'))
    return good.count()


def _ledger(shift, receipts, refunds, received, returned, receipt_count, refund_count, cutoff, other_page):
    cash_account = shift.register_snapshot['cash_account_id']
    linked = JournalEntry.objects.filter(branch_id=shift.branch_id).filter(
        Q(payment__shift=shift) | Q(cash_payment_reversal__shift=shift) | Q(sale_return__shift=shift))
    lines = JournalLine.objects.filter(entry__in=linked, account_id=cash_account)
    sums = lines.aggregate(debit=Sum('debit'), credit=Sum('credit'))
    debit, credit = sums['debit'] or ZERO, sums['credit'] or ZERO
    invalid = receipts.count() - _valid_sources(receipts, shift) + refunds.count() - _valid_sources(refunds, shift, True)
    invalid += SaleReturn.objects.filter(shift=shift,sealed=False).count()
    other = JournalLine.objects.filter(account_id=cash_account, entry__branch_id=shift.branch_id,
        entry__created_at__gte=shift.opened_at, entry__created_at__lte=cutoff).exclude(entry__in=linked)
    other_sums = other.aggregate(debit=Sum('debit'), credit=Sum('credit'))
    grouped = other.values('entry_id','entry__number','entry__entry_date','entry__created_at').annotate(
        debit=Sum('debit'), credit=Sum('credit')).order_by('-entry__created_at','entry_id')
    with localcontext() as ctx:
        ctx.prec = 50
        return dict(debit=debit, credit=credit, net=debit-credit, difference=(debit-credit)-(received-returned),
            matched=debit==received and credit==returned and invalid==0, invalid_sources=invalid,
            other_debit=other_sums['debit'] or ZERO, other_credit=other_sums['credit'] or ZERO,
            other_entries=_page(grouped, other_page, lambda row: dict(id=row['entry_id'],number=f"JE-{row['entry__number']:08d}",
                day=row['entry__entry_date'],at=row['entry__created_at'],debit=row['debit'],credit=row['credit'])))


def _event(row):
    before, after = row.before or {}, row.after or {}
    return dict(version=row.version, label=dict(ShiftEvent.KINDS).get(row.kind,'حدث عهدة'), at=row.created_at,
        previous=before.get('custodian'), current=after.get('custodian'), recipient=after.get('pending_to'),
        handover_cash=after.get('pending_cash') if after.get('pending_cash') is not None else before.get('pending_cash'),
        expected=after.get('expected_cash'), counted=after.get('counted_cash'), difference=after.get('difference'))


@transaction.atomic
def shift_reconciliation(actor_id, *, shift_id, page=1, events_page=1, other_page=1):
    lock_access()
    try:
        shift = shifts_for(actor_id).select_related('branch','custodian').get(pk=shift_id)
    except (CashShift.DoesNotExist, ValueError, ValidationError):
        raise PermissionDenied from None
    require(actor_id, 'invoice.read', [shift.branch_id])
    receipts = CashPayment.objects.filter(shift=shift)
    refunds = CashPaymentReversal.objects.filter(shift=shift)
    if receipts.exclude(invoice__branch_id=shift.branch_id).exists() or refunds.exclude(payment__invoice__branch_id=shift.branch_id).exists():
        raise ValidationError('تعذّر التحقق من روابط حركات الوردية.')
    count = shift.events.filter(kind='count_submitted').order_by('-version').first()
    if shift.state != 'open' and count is None:
        raise ValidationError('تعذّر التحقق من جرد الوردية المحفوظ.')
    cutoff = count.created_at if count else timezone.now()
    receipt_count, received = _totals(receipts,'amount')
    refund_count, returned = _totals(refunds,'payment__amount')
    return_receipts=SaleReturn.objects.filter(shift=shift,reverses__isnull=False)
    return_payouts=SaleReturn.objects.filter(shift=shift,reverses__isnull=True)
    n,incoming_returns=_totals(return_receipts,'credit'); receipt_count+=n
    m,outgoing_returns=_totals(return_payouts,'credit'); refund_count+=m
    with localcontext() as ctx:
        ctx.prec=50
        received+=incoming_returns
        returned+=outgoing_returns
        net = received-returned
        expected = shift.opening_cash+net
    columns = ('id','at','kind','amount_value','invoice_number','payment_ref')
    incoming = receipts.annotate(at=F('created_at'),kind=Value('receipt',output_field=CharField()),
        amount_value=F('amount'),invoice_number=F('invoice__number'),payment_ref=F('pk')).values(*columns)
    outgoing = refunds.annotate(at=F('created_at'),kind=Value('refund',output_field=CharField()),
        amount_value=F('payment__amount'),invoice_number=F('payment__invoice__number'),payment_ref=F('payment_id')).values(*columns)
    extra=[]
    for records,kind in ((return_receipts,'return_correction'),(return_payouts,'sale_return')):
        extra.append(records.annotate(at=F('created_at'),kind=Value(kind,output_field=CharField()),amount_value=F('credit'),
            invoice_number=F('invoice__number'),payment_ref=F('pk')).values(*columns))
    movements = incoming.union(outgoing,*extra,all=True).order_by('-at','id','kind')
    ledger = _ledger(shift, receipts, refunds, received, returned, receipt_count, refund_count, cutoff, other_page) if allowed(actor_id,'ledger.read',[shift.branch_id]) else None
    return dict(shift_id=shift.pk, code=shift.display_code, branch=shift.branch.name,
        register=shift.register_snapshot['code'], state=shift.state, state_label=shift.get_state_display(),
        custodian=shift.custodian.username, opened_at=shift.opened_at, cutoff=cutoff, opening=shift.opening_cash,
        received=received, returned=returned, receipt_count=receipt_count, refund_count=refund_count, net=net, expected=expected,
        saved_expected=shift.expected_cash, counted=shift.counted_cash, difference=shift.difference,
        count_matches=None if count is None else expected==shift.expected_cash,
        ledger=ledger, movements=_page(movements,page),
        history=_page(shift.events.order_by('-version'),events_page,_event))
