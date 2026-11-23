"""Readonly count valuation. No count source, approval or posting authority."""
import hashlib
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum
from access.authorization import current_company, require
from access.models import Branch
from access.services import lock_access
from catalog.models import Variant
from finance.setup_services import account_snapshot, period_snapshot
from .cost_book import _uuid, _epoch_detail
from .cost_transitions import count
from .costing import Pool, cents, CostError
from django.utils import timezone
from finance.models import AccountingPeriod
from finance.journals import _accounts
from .empty_coverage import _canonical
from .models import CostEpoch, CostPool, StockOperation, CostSetupRevision, StockPosition
from .tracking import check_stockable, position_for, MAX_BALANCE
from .transfer_preparation import _version


def _scope(actor, branch_id, *, confidential=False, action='stock.count'):
    branch = _uuid(branch_id)
    for permission in ('catalog.read', 'stock.read', action): require(actor, permission, [branch] if permission != 'catalog.read' else [])
    if confidential:
        for permission in ('cost.read', 'ledger.read'): require(actor, permission, [branch])
    if not Branch.objects.filter(pk=branch, active=True).exists(): raise PermissionDenied
    return branch


def _context(branch, epoch_id):
    epoch = CostEpoch.objects.filter(pk=_uuid(epoch_id), opening__branch_id=branch,
        opening__correction__isnull=True, sealed=True).first()
    if epoch is None: raise PermissionDenied
    book = _epoch_detail(branch, epoch.pk)
    if not all(book[k] for k in ('source_match','pool_match','ledger_match')):
        raise ValidationError('دفتر القيمة لا يطابق مصادره.')
    day = timezone.localdate()
    setup = CostSetupRevision.objects.filter(branch_id=branch).select_related('inventory_asset').order_by('-version').first()
    if not setup or setup.pk != epoch.opening.setup_id or setup.state != 'configured' or setup.method != 'moving_average' or setup.effective_on > day:
        raise ValidationError('يلزم إعداد تكلفة نافذ مطابق للحقبة.')
    asset = _accounts([{'account_code':setup.inventory_asset.code}])[setup.inventory_asset.code]
    if (asset.kind, asset.normal_side) != ('asset','debit'): raise ValidationError('حساب المخزون غير صالح.')
    period = AccountingPeriod.objects.filter(starts_on__lte=day, ends_on__gte=day).exclude(state='void').first()
    if period is None or period.state != 'open': raise ValidationError('يلزم تاريخ في فترة مالية مفتوحة.')
    return epoch, setup, asset, period, day


def _plan(actor, branch, *, epoch_id, variant_id, counted_quantity, expected_balance_version,
          expected_pool_version, position_id=None, expected_position_version=None, gain_value=None, gain_reason='', physical_only=False):
    if type(counted_quantity) is not int or not 0 <= counted_quantity <= 1000000:
        raise ValidationError('العدّ عدد صحيح من صفر إلى مليون.')
    _version(expected_balance_version); _version(expected_pool_version)
    if expected_position_version is not None: _version(expected_position_version)
    if not isinstance(gain_reason, str) or len(gain_reason.strip()) > 300: raise ValidationError('شرح الزيادة نص حتى300 حرف.')
    gain_reason = gain_reason.strip()
    variant = Variant.objects.select_related('product').defer('base_price').filter(pk=_uuid(variant_id)).first()
    if variant is None: raise ValidationError('الصنف غير متاح للجرد.')
    check_stockable(variant)
    epoch, setup, asset, period, day = _context(branch, epoch_id)
    pool = CostPool.objects.select_related('balance').filter(epoch=epoch, variant=variant).first()
    if pool is None: raise ValidationError('يلزم رصيد تكلفة معلوم؛ لا يُفترض صفرًا.')
    balance = pool.balance
    if (pool.quantity, pool.reserved, pool.balance_version) != (balance.on_hand, balance.reserved, balance.version):
        raise ValidationError('الرصيد لا يطابق دفتر القيمة.')
    if balance.version != expected_balance_version or pool.version != expected_pool_version:
        raise ValidationError('تغير إصدار المخزون أو القيمة؛ أعد المراجعة.')
    physical = position_for(variant, branch, _uuid(position_id) if position_id is not None else None, lock=False)
    if physical:
        totals = StockPosition.objects.filter(branch_id=branch, variant=variant).aggregate(quantity=Sum('on_hand'), reserved=Sum('reserved'))
        if (totals['quantity'] or 0, totals['reserved'] or 0) != (balance.on_hand, balance.reserved):
            raise ValidationError('أرصدة هويات التتبع لا تطابق رصيد الفرع.')
        if expected_position_version is None or physical.version != expected_position_version:
            raise ValidationError('تغير إصدار هوية التتبع.')
        if counted_quantity < physical.reserved or (physical.serial and counted_quantity > 1):
            raise ValidationError('العدّ أقل من المحجوز أو غير صالح للوحدة التسلسلية.')
    elif expected_position_version is not None: raise ValidationError('هذا الجرد بلا هوية تتبع.')
    before_physical = physical.on_hand if physical else balance.on_hand
    delta = counted_quantity - before_physical
    after_quantity = pool.quantity + delta
    if not pool.reserved <= after_quantity <= MAX_BALANCE: raise ValidationError('العدّ أقل من المحجوز أو يتجاوز السعة.')
    if max(balance.version, pool.version, physical.version if physical else 1) >= 2147483647:
        raise ValidationError('لا توجد سعة لإصدار جديد.')
    if physical_only:
        # A manager's physical readiness must not become an oracle for hidden
        # pool value through user-chosen acquisition totals/capacity errors.
        return dict(branch_id=str(branch), variant_id=str(variant.pk), counted_quantity=counted_quantity,
            quantity_before=before_physical, quantity_delta=delta, balance_version=balance.version,
            position_version=physical.version if physical else None, valuation_required=delta > 0,
            can_count=False, can_post=False, stock_effects=False, journal_effects=False, approval_ready=False)
    if delta > 0:
        if not gain_reason: raise ValidationError('يلزم شرح لقيمة اقتناء الزيادة، حتى للقيمة الصفرية.')
    elif gain_reason: raise ValidationError('شرح قيمة الزيادة خاص بالزيادة فقط.')
    try:
        transition = count(Pool(pool.quantity, cents(format(pool.value, '.2f'))), after_quantity, gain_value=gain_value)
    except CostError as error:
        raise ValidationError('قيمة الاقتناء الصريحة أو عدّ المخزون غير صالحين.') from error
    return dict(company_id=str(current_company().pk), actor_id=str(actor), branch_id=str(branch),
        epoch_id=str(epoch.pk), opening_id=str(epoch.opening_id), setup_id=str(setup.pk), setup_version=setup.version,
        variant_id=str(variant.pk), variant_version=variant.version, product_version=variant.product.version,
        sku=variant.sku, unit=variant.unit, day=day.isoformat(), period=period_snapshot(period)|{'id':str(period.pk)},
        inventory_asset=account_snapshot(asset)|{'id':str(asset.pk)},
        counted_quantity=counted_quantity, quantity_before=before_physical, quantity_delta=delta,
        pool=dict(id=str(pool.pk), version=pool.version, balance_id=balance.pk, balance_version=balance.version,
            quantity_before=pool.quantity, quantity_after=transition.after.quantity, value_before=transition.before.value,
            value_after=transition.after.value, value_delta_cents=transition.value_delta, reserved=pool.reserved),
        position=None if physical is None else dict(id=str(physical.pk), version=physical.version,
            on_hand=physical.on_hand, reserved=physical.reserved, lot_id=str(physical.lot_id) if physical.lot_id else None,
            expires_on=physical.lot.expires_on.isoformat() if physical.lot_id else None),
        gain_value=gain_value if delta > 0 else None,
        gain_reason=gain_reason, kind='gain' if delta > 0 else 'loss' if delta < 0 else 'unchanged',
        accounting_policy='gain_loss_policy_required', correction_policy='saved_typed_count_and_unchanged_versions_required')


def _result(plan):
    return dict(snapshot=plan, fingerprint=hashlib.sha256(_canonical(plan).encode()).hexdigest(),
        can_post=False, can_count=False, can_reverse=False, stock_effects=False, journal_effects=False,
        approval_ready=False, journal_policy_ready=False)


@transaction.atomic
def review_count_cost(actor_id, *, branch_id, expected_snapshot=None, **values):
    lock_access(); branch = _scope(actor_id, branch_id, confidential=True)
    if 'physical_only' in values: raise ValidationError('مدخل مراجعة غير صالح.')
    plan = _plan(actor_id, branch, **values)
    if expected_snapshot is not None and (type(expected_snapshot) is not dict or _canonical(expected_snapshot) != _canonical(plan)):
        raise ValidationError('تغيرت مصادر الجرد أو قيم الاقتناء؛ أعد المراجعة.')
    return _result(plan)


@transaction.atomic
def count_cost_readiness(actor_id, *, branch_id, variant_id, counted_quantity, expected_balance_version,
                         position_id=None, expected_position_version=None):
    lock_access(); branch = _scope(actor_id, branch_id)
    epoch = CostEpoch.objects.filter(opening__branch_id=branch, opening__correction__isnull=True, sealed=True).first()
    try:
        if epoch is None: raise ValidationError('Unknown cost coverage')
        pool = CostPool.objects.filter(epoch=epoch, variant_id=_uuid(variant_id)).first()
        if pool is None: raise ValidationError('Unknown cost coverage')
        plan = _plan(actor_id, branch, epoch_id=epoch.pk, variant_id=variant_id, counted_quantity=counted_quantity,
            expected_balance_version=expected_balance_version, expected_pool_version=pool.version, position_id=position_id,
            expected_position_version=expected_position_version, physical_only=True)
    except (ValidationError, PermissionDenied):
        raise ValidationError('مراجعة الجرد غير متاحة؛ يلزم مراجعة الإصدارات والإعدادات.') from None
    return plan


@transaction.atomic
def review_count_correction(actor_id, *, branch_id, operation_id):
    lock_access(); branch = _scope(actor_id, branch_id, confidential=True, action='stock.reverse')
    operation = StockOperation.objects.filter(pk=_uuid(operation_id), source_id=branch, kind='count').first()
    if operation is None: raise PermissionDenied
    count_obj = getattr(operation, 'cost_count', None)
    if count_obj is None or not count_obj.sealed:
        raise ValidationError('الجرد السابق بلا مصدر تكلفة جرد محفوظ؛ لا يعاد تسعيره أو استنتاج قيمة تصحيحه.')
    return dict(
        original_count_id=str(count_obj.pk),
        kind=count_obj.kind,
        counted_quantity=count_obj.counted_quantity,
        quantity_delta=count_obj.quantity_delta,
        value_delta=str(count_obj.value_delta),
        snapshot=count_obj.snapshot,
        can_reverse=True,
    )
