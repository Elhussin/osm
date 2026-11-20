"""Readonly two-branch value conservation; never a transfer/source receipt."""
import hashlib
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from access.authorization import current_company, require
from access.models import Branch
from access.services import lock_access
from finance.setup_services import account_snapshot, period_snapshot
from .cost_book import _uuid
from .cost_transitions import transfer
from .costing import Pool, cents, CostError, receive, reverse_restoration
from .delivery_cost import _context
from .empty_coverage import _canonical
from .models import CostEpoch, CostPool, StockPosition
from .operations import _number
from .tracking import check_stockable, position_for
from catalog.models import Variant


def _scope(actor, source_branch_id, destination_branch_id, *, confidential=False, stock_action='stock.transfer'):
    branches = [_uuid(source_branch_id), _uuid(destination_branch_id)]
    if branches[0] == branches[1]:
        raise ValidationError('التحويل يحتاج فرعين مختلفين.')
    if confidential:
        for action in ('cost.read', 'ledger.read'):
            require(actor, action, branches)
    require(actor, 'catalog.read')
    for action in ('stock.read', stock_action):
        require(actor, action, branches)
    if Branch.objects.filter(pk__in=branches, active=True).count() != 2:
        raise PermissionDenied
    return branches


def _position(position):
    return dict(present=True, id=str(position.pk), version=position.version, on_hand=position.on_hand,
        reserved=position.reserved, lot_id=str(position.lot_id) if position.lot_id else None,
        expires_on=position.lot.expires_on.isoformat() if position.lot_id else None) if position else dict(
            present=False, id=None, version=None, on_hand=0, reserved=0, lot_id=None, expires_on=None)


def _plan(actor, branches, variant_id, quantity, source_epoch_id, destination_epoch_id, position_id, *, saved_value=None, active=True):
    quantity = _number(quantity, minimum=1)
    contexts = {}
    for branch, epoch_id in sorted(zip(branches, [source_epoch_id, destination_epoch_id]), key=lambda row: str(row[0])):
        contexts[branch] = _context(branch, _uuid(epoch_id))
    if contexts[branches[0]][4] != contexts[branches[1]][4]:
        raise ValidationError('تغير تاريخ المراجعة؛ أعد المحاولة.')
    try:
        variant = Variant.objects.select_related('product').defer('base_price').get(pk=_uuid(variant_id))
    except Variant.DoesNotExist:
        raise ValidationError('الصنف غير متاح للمراجعة.') from None
    check_stockable(variant, active=active)
    sides = []
    for branch in branches:
        epoch, setup, mapped, period, day = contexts[branch]
        pool = CostPool.objects.filter(epoch=epoch, variant=variant).select_related('balance').first()
        if pool is None:
            raise ValidationError('يلزم رصيد تكلفة معلوم للصنف في كلا الفرعين؛ لا تفترض صفرًا.')
        balance = pool.balance
        if balance.branch_id != branch or (pool.quantity, pool.reserved, pool.balance_version) != (balance.on_hand, balance.reserved, balance.version):
            raise ValidationError('رصيد الفرع لا يطابق تغطية القيمة الحالية.')
        if max(pool.version, balance.version) >= 2147483647:
            raise ValidationError('إصدار الرصيد لا يتسع لانتقال جديد.')
        sides.append(dict(branch_id=str(branch), epoch_id=str(epoch.pk), opening_id=str(epoch.opening_id),
            pool_id=str(pool.pk), pool_version=pool.version, balance_id=balance.pk, balance_version=balance.version,
            quantity_before=pool.quantity, value_before=format(pool.value, '.2f'), reserved=pool.reserved,
            setup_id=str(setup.pk), setup_version=setup.version, day=day.isoformat(),
            period=period_snapshot(period)|{'id':str(period.pk)},
            inventory_asset=account_snapshot(mapped['inventory_asset'])|{'id':str(mapped['inventory_asset'].pk)}))
    source, destination = sides
    if quantity > source['quantity_before'] - source['reserved']:
        raise ValidationError('لا يمكن استهلاك المحجوز أو تجاوز المتاح للتحويل.')
    physical = position_for(variant, branches[0], position_id, for_use=False, lock=False)
    target = None
    if physical:
        if quantity > physical.available or (physical.serial and quantity != 1):
            raise ValidationError('هوية التتبع لا تكفي للتحويل.')
        if physical.lot_id:
            target = StockPosition.objects.select_related('lot').filter(branch_id=branches[1], variant=variant, lot_id=physical.lot_id).first()
        if max([physical.version]+([target.version] if target else [])) >= 2147483647:
            raise ValidationError('إصدار التتبع لا يتسع لانتقال جديد.')
        if target and target.on_hand + quantity > 9223372036854775807:
            raise ValidationError('كمية الوجهة تتجاوز السعة.')
    try:
        origin = Pool(source['quantity_before'], cents(source['value_before']))
        target_pool = Pool(destination['quantity_before'], cents(destination['value_before']))
        if saved_value is None:
            result = transfer(origin, target_pool, quantity)
            source_after, destination_after, transferred_cost = result.issued.after, result.destination_after, result.issued.value
        else:
            source_after = reverse_restoration(origin, quantity=quantity, value=saved_value)
            destination_after = receive(target_pool, quantity, saved_value)
            transferred_cost = saved_value
    except CostError as error:
        raise ValidationError('تعذرت مراجعة التحويل بتكلفة محفوظة ومتسقة.') from error
    for side, after in zip(sides, [source_after, destination_after]):
        side.update(quantity_after=after.quantity, value_after=after.value,
            pool_version_after=side['pool_version']+1, balance_version_after=side['balance_version']+1)
    positions = dict(kind='serial' if physical and physical.serial else 'lot' if physical else 'plain',
        source=_position(physical), destination=_position(target),
        move_identity_id=str(physical.pk) if physical and physical.serial else None,
        destination_birth_required=bool(physical and physical.lot_id and target is None))
    if physical:
        positions['source'].update(on_hand_after=physical.on_hand-quantity, version_after=physical.version+1)
        positions['destination'].update(on_hand_after=(target.on_hand if target else 0)+quantity,
            version_after=target.version+1 if target else None)
    return dict(company_id=str(current_company().pk), actor_id=str(actor), variant_id=str(variant.pk),
        variant_version=variant.version, product_version=variant.product.version, sku=variant.sku, unit=variant.unit,
        quantity=quantity, source=source, destination=destination, positions=positions,
        transferred_cost=transferred_cost, value_conserved=True,
        accounting_policy='branch_attribution_contract_required', correction_policy='saved_typed_transfer_only')


@transaction.atomic
def review_transfer_cost(actor_id, *, source_branch_id, destination_branch_id, variant_id, quantity,
                         source_epoch_id, destination_epoch_id, position_id=None, expected_snapshot=None):
    lock_access()
    branches = _scope(actor_id, source_branch_id, destination_branch_id, confidential=True)
    snapshot = _plan(actor_id, branches, variant_id, quantity, source_epoch_id, destination_epoch_id, position_id)
    raw = _canonical(snapshot)
    if expected_snapshot is not None and (type(expected_snapshot) is not dict or _canonical(expected_snapshot) != raw):
        raise ValidationError('تغيرت مصادر أو إصدارات التحويل؛ أعد المراجعة.')
    return dict(snapshot=snapshot, fingerprint=hashlib.sha256(raw.encode()).hexdigest(), can_transfer=False,
        can_reverse=False, can_post=False, stock_effects=False, journal_effects=False, journal_policy_ready=False)


@transaction.atomic
def transfer_cost_readiness(actor_id, *, source_branch_id, destination_branch_id, variant_id, quantity, position_id=None):
    lock_access()
    branches = _scope(actor_id, source_branch_id, destination_branch_id)
    try:
        epochs = []
        for branch in branches:
            epoch = CostEpoch.objects.filter(opening__branch_id=branch, opening__correction__isnull=True, sealed=True).first()
            if epoch is None:
                raise ValidationError('Missing current cost coverage')
            epochs.append(epoch.pk)
        plan = _plan(actor_id, branches, variant_id, quantity, *epochs, position_id)
    except (ValidationError, PermissionDenied):
        raise ValidationError('مراجعة التحويل غير متاحة؛ راجع الأرصدة والتغطية والإعدادات في الفرعين.') from None
    return dict(source_branch_id=plan['source']['branch_id'], destination_branch_id=plan['destination']['branch_id'],
        variant_id=plan['variant_id'], quantity=plan['quantity'], can_transfer=False, can_reverse=False,
        can_post=False, stock_effects=False, journal_effects=False, journal_policy_ready=False)
