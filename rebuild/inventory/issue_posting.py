"""Private actual standalone issue/correction kernel; no public cutover."""
import copy
import uuid
from decimal import Decimal, localcontext
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from access.services import lock_access
from finance import journals
from finance.setup_services import account_snapshot, period_snapshot
from . import reservations
from .issue_cost import _source, _plan
from .cost_book import _uuid
from .delivery_cost import _context
from .costing import Pool, cents, receive, CostError
from .models import CostValueEvent, CostValueLine, CostPool, ReservationEvent
from .tracking import position_for


def _receipt(event):
    source = CostValueEvent.objects.filter(reservation_event=event, sealed=True,
        reservation_snapshot__kind__in=['issue', 'reverse_issue']).first()
    if source is None:
        raise ValidationError('الصرف السابق بلا مصدر تكلفة محفوظ؛ لا يعاد بناء تاريخه.')
    with connection.cursor() as cursor:
        cursor.execute('SELECT inventory_assert_issue_history(%s)', [source.pk])
    return event


def _journal(actor, event):
    snap = event.reservation_snapshot; amount = Decimal(snap['total_cost'])
    if not amount:
        return
    original = event.reverses.issue_posted_entry if event.reverses_id else None
    rows = [dict(account_id=r.account_id, debit=r.credit, credit=r.debit,
        description=r.description, account_snapshot=r.account_snapshot) for r in original.lines.order_by('position')] if original else [
        dict(account_id=snap['accounts'][role]['id'], debit=amount if side=='debit' else Decimal(0),
            credit=amount if side=='credit' else Decimal(0),
            account_snapshot={k:v for k,v in snap['accounts'][role].items() if k!='id'})
        for role,side in (('cogs','debit'),('inventory_asset','credit'))]
    entry = journals._publish(actor, branch_id=snap['branch_id'], period=journals._open_period(snap['day']),
        entry_date=snap['day'], reference=snap['event_id'], description=snap['reason'], debit=amount,
        credit=amount, rows=rows, cost_issue=event, reverses=original)
    request = journals._request(actor, 'issue_cost_posted', uuid.uuid5(event.operation_key, 'journal'), snap['reason'], event=event.pk)
    journals._record(actor, 'issue_cost_posted', request, entry=entry)


def _persist(actor, reservation, request, plan, original=None):
    pool = plan['pool']; amount = plan['quantity']; event_id = uuid.uuid4()
    reverse = original is not None
    snap = dict(company_id=plan['company_id'], actor_id=str(actor), branch_id=str(reservation.branch_id),
        epoch_id=plan['epoch_id'], reservation_id=str(reservation.pk), event_id=str(event_id),
        kind='reverse_issue' if reverse else 'issue', amount=amount,
        pool_id=pool['id'], pool_version=pool['version'], quantity=pool['quantity_before'], value=pool['value_before'],
        quantity_after=pool['quantity_after'], value_after=pool['value_after'], total_cost=plan['total_cost'],
        balance_id=pool['balance_id'], balance_version=pool['balance_version'], reserved=pool['reserved_before'],
        reserved_after=pool['reserved_after'], variant_id=str(reservation.variant_id), position=plan['position'],
        reservation_before=dict(version=reservation.version, held=reservation.held, issued=reservation.issued, released=reservation.released),
        held_after=reservation.held if reverse else reservation.held-amount,
        issued_after=reservation.issued-amount if reverse else reservation.issued+amount,
        released_after=reservation.released+amount if reverse else reservation.released,
        reservation_version_after=reservation.version+1, variant_snapshot=copy.deepcopy(reservation.variant_snapshot),
        setup_id=plan['setup_id'], setup_version=plan['setup_version'], day=plan['day'], period=plan['period'], accounts=plan['accounts'],
        operation_key=str(request[0]), payload_digest=request[1], reason=request[2],
        original_event_id=str(original.pk) if reverse else None,
        original_source_id=str(original.cost_event.pk) if reverse else None)
    source = CostValueEvent.objects.create(epoch_id=plan['epoch_id'], reservation_event_id=event_id,
        reservation_snapshot=snap, reverses=original.cost_event if reverse else None,
        created_by_id=actor, operation_key=uuid.uuid5(request[0], 'issue-cost'))
    CostValueLine.objects.create(event=source, pool_id=pool['id'], reservation_event_id=event_id,
        reverses=original.cost_line if reverse else None, before_quantity=pool['quantity_before'], after_quantity=pool['quantity_after'],
        before_value=pool['value_before'], after_value=pool['value_after'], before_version=pool['version'], after_version=pool['version']+1)
    event = reservations._change_reservation(actor, reservation_id=reservation.pk, kind=snap['kind'],
        expected_version=reservation.version, operation_key=request[0], reason=request[2], quantity=None if reverse else amount,
        issue_id=original.pk if reverse else None, event_id=event_id)
    _journal(actor, source)
    _complete()
    return _receipt(event)


def _complete():
    with connection.cursor() as cursor:
        cursor.execute('SET CONSTRAINTS inventory_value_event_complete IMMEDIATE')
        cursor.execute('SET CONSTRAINTS inventory_value_event_complete DEFERRED')


@transaction.atomic
def _issue_valued_stock(actor_id, *, branch_id, reservation_id, quantity, expected_version, operation_key, reason):
    lock_access(); reservation = _source(actor_id, branch_id, reservation_id)
    quantity = reservations._integer(quantity, 'كمية الصرف غير صالحة.')
    version = reservations._integer(expected_version, 'إصدار الحجز غير صالح.', maximum=2147483647)
    request = reservations._request(actor_id, operation_key, reason, kind='issue', reservation=reservation.pk,
        version=version, quantity=quantity, issue_id=None)
    if not request[0].int:
        raise ValidationError('مفتاح الطلب غير صالح.')
    if request[3]:
        return _receipt(request[3])
    with localcontext() as context:
        context.prec = 50
        plan = _plan(actor_id, reservation, CostPool.objects.filter(balance__branch_id=branch_id,
            variant_id=reservation.variant_id, epoch__opening__correction__isnull=True, epoch__sealed=True).values_list('epoch_id',flat=True).first(), quantity, version)
        return _persist(actor_id, reservation, request, plan)


@transaction.atomic
def _reverse_valued_issue(actor_id, *, branch_id, reservation_id, issue_id, expected_version, operation_key, reason):
    lock_access(); reservation = _source(actor_id, branch_id, reservation_id, 'stock.reverse')
    version = reservations._integer(expected_version, 'إصدار الحجز غير صالح.', maximum=2147483647)
    issue_id = _uuid(issue_id)
    request = reservations._request(actor_id, operation_key, reason, kind='reverse_issue', reservation=reservation.pk,
        version=version, quantity=None, issue_id=issue_id)
    if not request[0].int:
        raise ValidationError('مفتاح الطلب غير صالح.')
    if request[3]:
        return _receipt(request[3])
    if reservation.version != version:
        raise ValidationError('تغير إصدار الحجز.')
    original = reservation.events.filter(pk=issue_id, kind='issue').first()
    if original is None:
        raise ValidationError('مصدر الصرف غير متاح.')
    _receipt(original)
    if ReservationEvent.objects.filter(reverses=original).exists():
        raise ValidationError('عكس الصرف مسجل مسبقًا.')
    saved = original.cost_event.reservation_snapshot
    epoch, setup, mapped, period, day = _context(branch_id, original.cost_event.epoch_id)
    pool = CostPool.objects.select_related('balance').get(pk=saved['pool_id']); balance = pool.balance
    if (pool.quantity,pool.reserved,pool.balance_version) != (balance.on_hand,balance.reserved,balance.version):
        raise ValidationError('الرصيد لا يطابق مصدر التكلفة.')
    physical = position_for(reservation.variant, branch_id, reservation.position_id, lock=False)
    with localcontext() as context:
        context.prec = 50
        try:
            after = receive(Pool(pool.quantity,cents(format(pool.value,'.2f'))), original.quantity, saved['total_cost'])
        except CostError as error:
            raise ValidationError('تعذرت استعادة التكلفة الأصلية.') from error
        plan = dict(company_id=saved['company_id'], epoch_id=str(epoch.pk), quantity=original.quantity, total_cost=saved['total_cost'],
            pool=dict(id=str(pool.pk),version=pool.version,quantity_before=pool.quantity,value_before=format(pool.value,'.2f'),
                quantity_after=after.quantity,value_after=after.value,reserved_before=pool.reserved,reserved_after=pool.reserved,
                balance_id=balance.pk,balance_version=balance.version),
            position=None if physical is None else dict(id=str(physical.pk),version=physical.version,on_hand=physical.on_hand,reserved=physical.reserved),
            setup_id=str(setup.pk),setup_version=setup.version,day=day.isoformat(),period=period_snapshot(period)|{'id':str(period.pk)},
            accounts={role:account_snapshot(account)|{'id':str(account.pk)} for role,account in mapped.items()})
        return _persist(actor_id,reservation,request,plan,original)
