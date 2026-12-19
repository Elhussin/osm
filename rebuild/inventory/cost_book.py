"""Opening-derived cost book and saved-source reconciliation."""
import hashlib
import json
import uuid
from decimal import Decimal
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from access.authorization import current_company
from access.services import lock_access, audit
from finance.setup_services import _text
from .cost_setup import _branch
from .models import CostEpoch, CostPool, CostOpening, StockBalance
from .opening_read import _stock_matches, _journal


def _uuid(value):
    try:
        result = uuid.UUID(str(value))
        if not result.int: raise ValueError
        return result
    except (ValueError, TypeError, AttributeError):
        raise ValidationError('معرف مصدر أو طلب دفتر القيمة غير صالح.') from None


def _complete():
    with connection.cursor() as cursor:
        cursor.execute('SET CONSTRAINTS inventory_epoch_seed_complete IMMEDIATE')
        cursor.execute('SET CONSTRAINTS inventory_epoch_seed_complete DEFERRED')


@transaction.atomic
def seed_epoch(actor_id, *, branch_id, opening_id, operation_key, reason):
    lock_access(); branch = _branch(actor_id, branch_id, writing=True)
    target, key = _uuid(opening_id), _uuid(operation_key)
    reason = _text(reason, 300)
    intent = dict(company=str(current_company().pk), actor=str(actor_id), branch=str(branch.pk),
        opening=str(target), reason=reason)
    digest = hashlib.sha256(json.dumps(intent, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    previous = CostEpoch.objects.filter(operation_key=key).first()
    if previous:
        if previous.payload_digest != digest: raise ValidationError('مفتاح الطلب مستخدم بمحتوى مختلف.')
        return previous
    opening = CostOpening.objects.select_for_update(of=('self',)).filter(pk=target, branch=branch,
        reverses__isnull=True, correction__isnull=True, sealed=True).first()
    if opening is None: raise PermissionDenied
    if CostEpoch.objects.filter(opening=opening).exists(): raise ValidationError('لهذا الافتتاح حقبة تكلفة محفوظة بالفعل.')
    if not _stock_matches(branch, opening.snapshot['snapshot']):
        raise ValidationError('تغيرت مطابقة الرصيد أو هويات التتبع؛ لا يمكن تأسيس الحقبة.')
    lines = list(opening.lines.order_by('variant_id'))
    balances = {row.variant_id: row for row in StockBalance.objects.select_for_update().filter(
        branch=branch, variant_id__in=[line.variant_id for line in lines]).order_by('variant_id')}
    epoch = CostEpoch.objects.create(opening=opening, operation_key=key, payload_digest=digest,
        reason=reason, created_by_id=actor_id)
    CostPool.objects.bulk_create([CostPool(epoch=epoch, opening_line=line, variant_id=line.variant_id, balance=balances[line.variant_id],
        quantity=line.quantity, value=line.value, reserved=balances[line.variant_id].reserved,
        balance_version=balances[line.variant_id].version) for line in lines])
    audit(actor_id, 'inventory.cost_epoch.seeded', epoch.pk)
    _complete(); epoch.refresh_from_db()
    from .value_events import _record
    _record(epoch, opening)
    return epoch


@transaction.atomic
def epoch_detail(actor_id, *, branch_id, epoch_id, page=1):
    lock_access(); branch = _branch(actor_id, branch_id)
    return _epoch_detail(branch.pk, _uuid(epoch_id), page=page)


def _epoch_detail(branch_id, target, *, page=1):
    """Private reconciliation; caller authorizes its workflow under AccessLock.

    Never expose this cost-bearing result as a business delivery response.
    """
    from django.core.paginator import Paginator
    from django.utils import timezone
    from .models import CostValueLine
    if not connection.in_atomic_block:
        raise RuntimeError('Cost reconciliation requires the caller transaction and access fence.')
    row = CostEpoch.objects.filter(pk=target, opening__branch_id=branch_id).select_related('opening__correction').first()
    if row is None: raise PermissionDenied
    active = not hasattr(row.opening, 'correction')
    pools = list(row.pools.order_by('variant_id').values('id','variant_id','opening_line_id','empty_source_id',
        'quantity','value','version','balance_version','reserved')[:501])
    from django.db.models import Prefetch
    from sales.models import SaleDeliveryLine
    from django.db import DatabaseError
    events = list(row.events.select_related('source','empty_source','delivery','reservation_event','order_event','order_hold','sale_return','transfer','cost_count','purchase','purchase_return','trade_return').prefetch_related(
        Prefetch('delivery__lines',queryset=SaleDeliveryLine.objects.select_related('cost_allocation__value_line','stock_event__movement'))).all()[:2001])
    events_by_id={event.pk:event for event in events}
    daily_ledger_good=True
    if any(event.delivery_id for event in events):
        try:
            with transaction.atomic(),connection.cursor() as cursor:
                cursor.execute('SELECT inventory_assert_delivery_journal(id) FROM inventory_costvalueevent WHERE epoch_id=%s AND delivery_id IS NOT NULL',[row.pk])
                cursor.fetchall()
        except DatabaseError:daily_ledger_good=False
    if any(event.reservation_event_id for event in events):
        try:
            with transaction.atomic(),connection.cursor() as cursor:
                cursor.execute('SELECT inventory_assert_reservation_history(id) FROM inventory_costvalueevent WHERE epoch_id=%s AND reservation_event_id IS NOT NULL',[row.pk])
                cursor.fetchall()
        except DatabaseError:daily_ledger_good=False
    if any(event.transfer_id for event in events):
        try:
            with transaction.atomic(),connection.cursor() as cursor:
                cursor.execute('SELECT inventory_assert_transfer(transfer_id) FROM inventory_costvalueevent WHERE epoch_id=%s AND transfer_id IS NOT NULL',[row.pk])
                cursor.fetchall()
        except DatabaseError:daily_ledger_good=False
    return_sources_good=True
    if any(event.sale_return_id for event in events):
        try:
            with transaction.atomic(),connection.cursor() as cursor:
                cursor.execute('SELECT inventory_assert_return_history(id) FROM inventory_costvalueevent WHERE epoch_id=%s AND sale_return_id IS NOT NULL',[row.pk])
                cursor.fetchall()
        except DatabaseError:return_sources_good=False;daily_ledger_good=False
    if any(getattr(event, 'cost_count_id', None) for event in events):
        try:
            with transaction.atomic(),connection.cursor() as cursor:
                cursor.execute('SELECT inventory_assert_count(cost_count_id) FROM inventory_costvalueevent WHERE epoch_id=%s AND cost_count_id IS NOT NULL',[row.pk])
                cursor.fetchall()
        except DatabaseError:daily_ledger_good=False
    purchase_returns_good=True
    if any(event.purchase_return_id for event in events):
        try:
            with transaction.atomic(),connection.cursor() as cursor:
                cursor.execute('SELECT purchasing_assert_return_source(purchase_return_id,false) FROM inventory_costvalueevent WHERE epoch_id=%s AND purchase_return_id IS NOT NULL',[row.pk])
                cursor.fetchall()
        except DatabaseError:purchase_returns_good=False;daily_ledger_good=False
    trade_returns_good=True
    if any(e.trade_return_id for e in events):
        try:
            with transaction.atomic(),connection.cursor() as cursor:
                cursor.execute('SELECT trade_assert_return_source(trade_return_id,false) FROM inventory_costvalueevent WHERE epoch_id=%s AND trade_return_id IS NOT NULL',[row.pk]);cursor.fetchall()
        except DatabaseError:trade_returns_good=False;daily_ledger_good=False
    events.sort(key=lambda e:(2 if e.reverses_id else 1 if e.empty_source_id else 0,e.created_at,str(e.pk)))
    all_lines = list(CostValueLine.objects.filter(event__epoch=row).order_by('pool_id').values('id','event_id','pool_id',
        'empty_source_id','reverses_id','before_quantity','after_quantity','before_value','after_value','before_version','after_version',
        'delivery_id','reservation_event_id','sale_return_id','transfer_id','cost_count_id','purchase_id','purchase_return_id','trade_return_id','source_line__opening_id','source_line__variant_id','source_line__quantity','source_line__value')[:80001])
    by_event = {}
    for line in all_lines:by_event.setdefault(line['event_id'],[]).append(line)
    by_pool = {p['id']:p for p in pools}
    opening_pools = [p for p in pools if p['opening_line_id']]
    empty_pools = [p for p in pools if p['empty_source_id']]
    chain = {}; initial = {}; history = []
    root = next((e for e in events if e.source_id==row.opening_id),None)
    source_good = len(pools)<=500 and len(events)<=2000 and len(all_lines)<=80000 and root is not None
    source_good = source_good and len(events)==1+len(empty_pools)+(not active)+sum(bool(e.delivery_id or e.reservation_event_id or e.sale_return_id or e.transfer_id or getattr(e, 'cost_count_id', None) or getattr(e, 'purchase_id', None) or e.purchase_return_id or e.trade_return_id) for e in events)
    for event in events:
        lines = by_event.get(event.pk,[])
        if event.transfer_id:
            good=daily_ledger_good and event.transfer.sealed and len(lines)==1 and lines[0]['transfer_id']==event.transfer_id
            kind='transfer_correction' if event.reverses_id else 'transfer';day=event.transfer.day
        elif event.reservation_event_id:
            from .reservation_history import matches
            good=matches(event,lines);kind='reservation_'+event.reservation_event.kind;day=timezone.localtime(event.reservation_event.created_at).date()
            if event.reservation_event.kind in ('issue','reverse_issue'):
                good=daily_ledger_good and len(lines)==1 and event.reservation_snapshot.get('kind')==event.reservation_event.kind
        elif event.delivery_id:
            from .delivery_history import matches
            good=matches(event,lines,events_by_id,by_event);kind='delivery_correction' if event.reverses_id else 'delivery';day=event.delivery_snapshot.get('day') if isinstance(event.delivery_snapshot,dict) else None
        elif event.sale_return_id:
            origin=event.sale_return
            good=return_sources_good and origin.sealed and origin.created_by_id==event.created_by_id
            kind='return_correction' if event.reverses_id else 'return';day=origin.day
        elif event.empty_source_id:
            origin = event.empty_source
            good = origin.sealed and origin.epoch_id==row.pk and event.reverses_id is None and len(lines)==1
            kind = 'empty'; day=timezone.localtime(origin.created_at).date()
        elif getattr(event, 'cost_count_id', None):
            origin = event.cost_count
            good = origin is not None and origin.sealed
            kind = 'count_correction' if event.reverses_id else 'count'; day=origin.day
        elif event.trade_return_id:
            origin=event.trade_return
            good=trade_returns_good and len(lines)==1 and lines[0]['trade_return_id']==origin.pk
            kind='trade_return_correction' if event.reverses_id else 'trade_return';day=origin.entry_date
        elif event.purchase_return_id:
            origin=event.purchase_return
            good=purchase_returns_good and len(lines)==1 and lines[0]['purchase_return_id']==origin.pk
            kind='purchase_return_correction' if event.reverses_id else 'purchase_return';day=origin.entry_date
        elif getattr(event, 'purchase_id', None):
            origin = event.purchase
            good = origin is not None
            kind = 'purchase_correction' if event.reverses_id else 'purchase'; day=origin.invoice_date
        else:
            origin = event.source
            good = origin is not None and origin.sealed
            kind = 'correction' if event.reverses_id else 'opening'; day=origin.day if origin else None
            if event.reverses_id:
                good = good and origin.reverses_id==row.opening_id and root is not None and event.reverses_id==root.pk and len(lines)==len(pools)
            else:good = good and event.source_id==row.opening_id and len(lines)==len(opening_pools)
        source_good = source_good and event.sealed and good
        for line in lines:
            pool = by_pool.get(line['pool_id'])
            if pool is None:source_good=False;continue
            before=(line['before_quantity'],line['before_value'],line['before_version'])
            after=(line['after_quantity'],line['after_value'],line['after_version'])
            if event.delivery_id or event.reservation_event_id or event.sale_return_id or event.transfer_id or getattr(event, 'cost_count_id', None) or getattr(event, 'purchase_id', None) or event.purchase_return_id or event.trade_return_id:
                continue
            if pool['empty_source_id']:
                good = line['empty_source_id']==pool['empty_source_id'] and line['source_line__opening_id'] is None
                good = good and before[:2]==(0,0) and after[:2]==(0,0)
                if event.empty_source_id:good = good and event.empty_source_id==pool['empty_source_id'] and origin.variant_id==pool['variant_id']
                else:good = good and event.reverses_id is not None
            else:
                side='before' if event.reverses_id else 'after'
                good = event.empty_source_id is None and line['empty_source_id'] is None and line['source_line__opening_id']==event.source_id
                good = good and line['source_line__variant_id']==pool['variant_id'] and (line['source_line__quantity'],line['source_line__value'])==(line[side+'_quantity'],line[side+'_value'])
            if event.reverses_id:good = good and line['reverses_id']==initial.get(pool['id'])
            else:
                good = good and line['reverses_id'] is None and before==(0,0,0) and after[2]==1
                initial[pool['id']]=line['id']
            source_good = source_good and good
        history.append(dict(id=event.pk,source_id=event.source_id,empty_source_id=event.empty_source_id,delivery_id=event.delivery_id,sale_return_id=event.sale_return_id,reservation_event_id=event.reservation_event_id,order_event_id=event.order_event_id,order_hold_id=event.order_hold_id,cost_count_id=getattr(event, 'cost_count_id', None),
            purchase_id=getattr(event, 'purchase_id', None),purchase_return_id=event.purchase_return_id,
            kind=kind,transfer_id=event.transfer_id,transfer_side=event.transfer_side,reverses_id=event.reverses_id,day=day,
            value_delta=sum((line['after_value']-line['before_value'] for line in lines),Decimal(0)),lines=lines))
    for line in sorted(all_lines,key=lambda l:(str(l['pool_id']),l['before_version'])):
        before=(line['before_quantity'],line['before_value'],line['before_version']);after=(line['after_quantity'],line['after_value'],line['after_version'])
        source_good=source_good and before==chain.get(line['pool_id'],(0,Decimal(0),0))
        chain[line['pool_id']]=after
    pool_good = len(chain)==len(pools) and all(chain.get(p['id'])==(p['quantity'],p['value'],p['version']) for p in pools)
    original_journal,ledger_good,ledger_net=_journal(row.opening)
    if not active:
        correction_journal,correction_good,delta=_journal(row.opening.correction)
        ledger_good=ledger_good and correction_good
        if correction_journal:
            from finance.models import JournalEntry
            ledger_good=ledger_good and original_journal is not None and JournalEntry.objects.get(pk=correction_journal['id']).reverses_id==original_journal['id']
        ledger_net+=delta
    ledger_net+=sum((e['value_delta'] for e in history if e['kind'] in ('delivery','delivery_correction','return','return_correction','reservation_issue','reservation_reverse_issue','transfer','transfer_correction','count','count_correction','purchase','purchase_correction','purchase_return','purchase_return_correction','trade_return','trade_return_correction')),Decimal(0))
    ledger_good=ledger_good and all(e.sealed for e in events if e.delivery_id or e.sale_return_id or getattr(e, 'cost_count_id', None) or getattr(e, 'purchase_id', None) or e.purchase_return_id or e.trade_return_id)
    total=sum((p['value'] for p in pools),Decimal(0));value_net=sum((e['value_delta'] for e in history),Decimal(0))
    event_history=Paginator(history,20).get_page(page)
    return dict(id=row.pk,opening_id=row.opening_id,branch_id=branch_id,sealed=row.sealed,active=active,can_operate=False,
        total=total,original_total=row.opening.total,pools=pools,events=list(event_history.object_list),history=event_history,
        event_count=len(events),source_match=source_good,pool_match=pool_good,ledger_match=ledger_good and daily_ledger_good and ledger_net==value_net==total)
