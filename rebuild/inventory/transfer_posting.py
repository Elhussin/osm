"""Private paired stock/value/journal kernel. No public generic cutover."""
import copy
import hashlib
import uuid
from decimal import Decimal
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.db.models import Q
from access.authorization import current_company, visible_branches
from access.services import lock_access, audit
from finance import journals
from finance.models import JournalCounter, JournalOperation
from finance.setup_services import _text
from . import operations
from .cost_book import _uuid
from .empty_coverage import _canonical
from .models import CostTransfer, CostTransferLeg, CostValueEvent, CostValueLine, CostPool, StockBalance, StockPosition, CostEpoch
from .tracking import operation_positions, snapshot as stock_snapshot
from .transfer_cost import _scope, _plan
from .transfer_preparation import _prepare_valued_transfer, _physical_changes, _version


def _intent(actor, key, reason, reference, values):
    key = _uuid(key); reason = _text(reason, 300)
    if not isinstance(reference, str) or len(reference.strip()) > 100:
        raise ValidationError('مرجع التحويل نص اختياري حتى100 حرف.')
    reference = reference.strip()
    digest = hashlib.sha256(_canonical(dict(company_id=str(current_company().pk), actor_id=str(actor),
        reason=reason, reference=reference, **values)).encode()).hexdigest()
    return key, digest, reason, reference


def _history(group):
    with connection.cursor() as c: c.execute('SELECT inventory_assert_transfer(%s)', [group.pk])
    return group.stock_operation


def _recover(actor, request, branches, stock_action='stock.transfer'):
    group = CostTransfer.objects.filter(operation_key=request[0], source_id=branches[0], destination_id=branches[1]).first()
    if group:
        if group.created_by_id != actor or group.payload_digest != request[1]:
            raise ValidationError('مفتاح التحويل مستخدم بطلب مختلف.')
        return _history(group)
    visible = visible_branches(actor, 'stock.read').filter(pk__in=visible_branches(actor, stock_action))
    if (CostTransfer.objects.filter(operation_key=request[0], source__in=visible, destination__in=visible).exists()
        or operations.StockOperation.objects.filter(operation_key=request[0], source__in=visible).filter(Q(destination__isnull=True)|Q(destination__in=visible)).exists()):
        raise ValidationError('المفتاح السابق بلا مصدر تحويل مطابق؛ لا تعاد صناعة التكلفة.')
    return None


def _journal(actor, group, side, original=None):
    if not group.total_cost: return None
    info = group.snapshot['transfer'][side]
    old = original.legs.get(branch_id=info['branch_id']).journal_entry if original else None
    if old:
        rows = [dict(account_id=line.account_id, debit=line.credit, credit=line.debit,
            description=line.description, account_snapshot=line.account_snapshot) for line in old.lines.order_by('position')]
    else:
        proposal = next(j for j in group.snapshot['journals'] if j['side'] == side)
        rows = [dict(account_id=line['account']['id'], debit=Decimal(line['debit']), credit=Decimal(line['credit']),
            account_snapshot={k: v for k, v in line['account'].items() if k != 'id'}) for line in proposal['lines']]
    entry = journals._publish(actor, branch_id=info['branch_id'], period=journals._open_period(group.day), entry_date=group.day,
        reference=str(group.pk), description=group.reason, debit=group.total_cost, credit=group.total_cost,
        rows=rows, cost_transfer=group, transfer_side=side, reverses=old)
    JournalOperation.objects.create(entry=entry, kind='transfer_cost_posted', reason=group.reason,
        operation_key=uuid.uuid5(group.operation_key, 'transfer-journal-'+side), payload_digest=group.payload_digest, created_by_id=actor)
    return entry


def _persist(actor, request, plan, original=None):
    key, digest, reason, reference = request; transfer = plan['transfer']; op_id = uuid.uuid4()
    source_id = uuid.UUID(transfer['source']['branch_id']); destination_id = uuid.UUID(transfer['destination']['branch_id'])
    position_id = original.stock_operation.position_id if original else transfer['positions']['source']['id']
    plan = copy.deepcopy(plan)
    for change in plan['physical_changes']:
        if change['birth_required']:
            change.update(id=str(uuid.uuid4()), version_before=1, version_after=2)
    variant = operations.StockOperation._meta.get_field('variant').remote_field.model.objects.select_related('product').get(pk=transfer['variant_id'])
    source_position = StockPosition.objects.select_related('lot').filter(pk=transfer['positions']['source']['id']).first() if transfer['positions']['source']['id'] else None
    plan['command'] = dict(position_id=str(position_id) if position_id else None, reference=reference,
        variant_snapshot=copy.deepcopy(original.stock_operation.variant_snapshot) if original else stock_snapshot(variant, source_position))
    group = CostTransfer.objects.create(stock_operation_id=op_id, configuration_id=plan['configuration_id'],
        source_id=source_id, destination_id=destination_id, source_epoch_id=transfer['source']['epoch_id'],
        destination_epoch_id=transfer['destination']['epoch_id'], variant=variant, quantity=transfer['quantity'],
        total_cost=transfer['transferred_cost'], day=transfer['source']['day'], period_id=transfer['source']['period']['id'],
        reverses=original, snapshot=plan, operation_key=key, payload_digest=digest, reason=reason, created_by_id=actor)
    group.refresh_from_db()
    events = {}; lines = {}
    for side in ('source', 'destination'):
        info = transfer[side]; old = original.legs.get(branch_id=info['branch_id']) if original else None
        event = CostValueEvent.objects.create(transfer=group, transfer_side=side, epoch_id=info['epoch_id'],
            reverses=old.event if old else None, operation_key=uuid.uuid5(key, 'transfer-value-'+side), created_by_id=actor)
        line = CostValueLine.objects.create(event=event, transfer=group, pool_id=info['pool_id'],
            reverses=old.value_line if old else None, before_quantity=info['quantity_before'], after_quantity=info['quantity_after'],
            before_value=info['value_before'], after_value=info['value_after'], before_version=info['pool_version'], after_version=info['pool_version_after'])
        events[side] = event; lines[side] = line
    for change in plan['physical_changes']:
        if change['birth_required']:
            StockPosition.objects.create(id=change['id'], branch_id=destination_id, variant=variant,
                lot_id=change['lot_id'], created_by_id=actor)
    old_operation = original.stock_operation if original else None
    header_source = old_operation.source_id if old_operation else source_id
    header_destination = old_operation.destination_id if old_operation else destination_id
    positions = operation_positions(variant, header_source, header_destination, position_id, actor_id=actor, reverse=bool(original))
    balances = {b.branch_id: b for b in StockBalance.objects.select_for_update().filter(branch_id__in=[source_id, destination_id], variant=variant).order_by('branch_id')}
    document = operations._write(actor, kind='reversal' if original else 'transfer', variant=variant,
        source_id=header_source, destination_id=header_destination, quantity=group.quantity,
        key=key, fingerprint=digest, reason=reason, reference=reference, deltas={source_id: -group.quantity, destination_id: group.quantity},
        balances=balances, reverses=old_operation, positions=positions, position_id=position_id, operation_id=op_id)
    for side in ('source', 'destination'):
        entry = _journal(actor, group, side, original)
        branch_id = transfer[side]['branch_id']
        CostTransferLeg.objects.create(transfer=group, side=side, branch_id=branch_id,
            movement=document.movements.get(branch_id=branch_id), event=events[side], value_line=lines[side], journal_entry=entry)
    audit(actor, 'inventory.transfer.reversed' if original else 'inventory.transfer.posted', group.pk)
    with connection.cursor() as c:
        c.execute('SET CONSTRAINTS inventory_value_event_complete IMMEDIATE')
        c.execute('SET CONSTRAINTS inventory_value_event_complete DEFERRED')
    CostTransfer.objects.filter(pk=group.pk).update(sealed=True)
    group.refresh_from_db()
    with connection.cursor() as c:
        for side in ('source', 'destination'):
            c.execute('SELECT inventory_assert_current_book(%s,NULL,NULL)', [transfer[side]['epoch_id']])
    return _history(group)


@transaction.atomic
def _post_valued_transfer(actor_id, *, source_branch_id, destination_branch_id, variant_id, quantity,
                         expected_source_version, expected_destination_version, operation_key, reason, reference='',
                         position_id=None, expected_position_version=None, expected_destination_position_version=None):
    lock_access(); branches = _scope(actor_id, source_branch_id, destination_branch_id)
    variant_id = _uuid(variant_id); quantity = operations._number(quantity, minimum=1)
    expected_source_version = _version(expected_source_version); expected_destination_version = _version(expected_destination_version)
    position_id = _uuid(position_id) if position_id is not None else None
    for value in (expected_position_version, expected_destination_position_version):
        if value is not None: _version(value)
    values = dict(kind='transfer', source=str(branches[0]), destination=str(branches[1]), variant=str(variant_id), quantity=quantity,
        source_version=expected_source_version, destination_version=expected_destination_version,
        position=str(position_id) if position_id else None, position_version=expected_position_version,
        destination_position_version=expected_destination_position_version)
    request = _intent(actor_id, operation_key, reason, reference, values)
    recovered = _recover(actor_id, request, branches)
    if recovered: return recovered
    plan = _prepare_valued_transfer(actor_id, source_branch_id=branches[0], destination_branch_id=branches[1], variant_id=variant_id,
        quantity=quantity, expected_source_version=expected_source_version, expected_destination_version=expected_destination_version,
        position_id=position_id, expected_position_version=expected_position_version,
        expected_destination_position_version=expected_destination_position_version)
    return _persist(actor_id, request, plan)


@transaction.atomic
def _reverse_valued_transfer(actor_id, *, source_branch_id, destination_branch_id, operation_id,
                            expected_source_version, expected_destination_version, operation_key, reason, reference='',
                            expected_position_version=None, expected_destination_position_version=None):
    lock_access(); branches = _scope(actor_id, source_branch_id, destination_branch_id, stock_action='stock.reverse')
    operation_id = _uuid(operation_id)
    _version(expected_source_version); _version(expected_destination_version)
    for value in (expected_position_version, expected_destination_position_version):
        if value is not None: _version(value)
    request = _intent(actor_id, operation_key, reason, reference, dict(kind='reverse_transfer', source=str(branches[0]),
        destination=str(branches[1]), operation=str(operation_id), source_version=expected_source_version,
        destination_version=expected_destination_version, position_version=expected_position_version,
        destination_position_version=expected_destination_position_version))
    recovered = _recover(actor_id, request, branches, 'stock.reverse')
    if recovered: return recovered
    original = CostTransfer.objects.filter(stock_operation_id=operation_id, source_id=branches[1], destination_id=branches[0],
        reverses__isnull=True, sealed=True).select_related('configuration', 'stock_operation').first()
    if original is None: raise ValidationError('التحويل السابق بلا مصدر قيمة محفوظ ومطابق؛ لا يُعاد تسعيره.')
    _history(original)
    if CostTransfer.objects.filter(reverses=original).exists(): raise ValidationError('صُحح التحويل مسبقًا.')
    list(CostEpoch.objects.select_for_update().filter(pk__in=[original.source_epoch_id, original.destination_epoch_id]).order_by('pk'))
    balances = list(StockBalance.objects.select_for_update().filter(branch_id__in=branches, variant_id=original.variant_id).order_by('branch_id'))
    by_branch = {row.branch_id: row for row in balances}
    if len(balances) != 2 or by_branch[branches[0]].version != expected_source_version or by_branch[branches[1]].version != expected_destination_version:
        raise ValidationError('تغير إصدار أحد رصيدي التصحيح.')
    list(CostPool.objects.select_for_update().filter(epoch_id__in=[original.source_epoch_id, original.destination_epoch_id], variant_id=original.variant_id).order_by('epoch_id'))
    outbound = original.legs.get(branch_id=branches[0]).movement.position_id
    transfer = _plan(actor_id, branches, original.variant_id, original.quantity, original.destination_epoch_id,
        original.source_epoch_id, outbound, saved_value=format(original.total_cost, '.2f'), active=False)
    for side, value in [('source', expected_position_version), ('destination', expected_destination_position_version)]:
        pos = transfer['positions'][side]
        if pos['present']:
            if _version(value) != pos['version']: raise ValidationError('تغير إصدار تتبع التصحيح.')
        elif value is not None: raise ValidationError('لا إصدار لهوية غير موجودة.')
    ids = [transfer['positions'][side]['id'] for side in ('source','destination') if transfer['positions'][side]['present']]
    list(StockPosition.objects.select_for_update().filter(pk__in=ids).order_by('pk'))
    for side, old_side in [('source','destination'),('destination','source')]:
        transfer[side]['inventory_asset'] = copy.deepcopy(original.snapshot['transfer'][old_side]['inventory_asset'])
    codes = [{'account_code': original.configuration.clearing.code}]
    codes += [{'account_code': transfer[side]['inventory_asset']['code']} for side in ('source','destination')]
    journals._accounts(codes)
    counter = None
    if original.total_cost:
        row = JournalCounter.objects.select_for_update().get(pk=1)
        if row.next_number > 9223372036854775807-2: raise ValidationError('عداد القيود لا يتسع للتصحيح.')
        counter = dict(next_number=row.next_number, forward_entries=2, correction_entries=0)
    plan = dict(transfer=transfer, configuration_id=str(original.configuration_id), configuration_version=original.configuration.version,
        clearing=copy.deepcopy(original.snapshot['clearing']), physical_changes=_physical_changes(transfer), journal_counter=counter, journals=[])
    return _persist(actor_id, request, plan, original)
