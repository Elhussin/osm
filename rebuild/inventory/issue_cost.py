"""Readonly standalone issue projection; no source receipt or posting authority."""
import hashlib
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from access.authorization import current_company
from access.models import Branch
from access.services import lock_access
from finance.setup_services import account_snapshot, period_snapshot
from . import reservations
from .cost_book import _uuid
from .cost_setup import _branch
from .costing import Pool, cents, issue, CostError
from .delivery_cost import _context
from .empty_coverage import _canonical
from .models import CostEpoch, CostPool, StockReservation
from .tracking import check_stockable, position_for


def _source(actor_id, branch_id, reservation_id, action='stock.issue'):
    # All business permissions precede reservation, catalog and cost lookups.
    reservations._authorize(actor_id, branch_id, action)
    if not Branch.objects.filter(pk=branch_id, active=True).exists():
        raise PermissionDenied
    reservation = StockReservation.objects.filter(pk=_uuid(reservation_id), branch_id=branch_id).select_related(
        'variant__product').defer('variant__base_price').first()
    if reservation is None:
        raise PermissionDenied
    from sales.models import OrderHold
    if OrderHold.objects.filter(reservation=reservation).exists():
        raise ValidationError('الحجز مرتبط بطلب بيع؛ استخدم مسار التسليم.')
    return reservation


def _plan(actor_id, reservation, epoch_id, quantity, expected_version):
    quantity = reservations._integer(quantity, 'كمية الصرف غير صالحة.')
    version = reservations._integer(expected_version, 'إصدار الحجز غير صالح.', maximum=2147483647)
    if reservation.version != version or reservation.cancelled or quantity > reservation.held:
        raise ValidationError('تغير الحجز أو الكمية تتجاوز المتبقي المحجوز.')
    variant = reservation.variant
    check_stockable(variant)
    if reservation.variant_snapshot.get('unit') != variant.unit:
        raise ValidationError('وحدة الحجز لا تطابق الصنف الحالي.')
    epoch, setup, mapped, period, day = _context(reservation.branch_id, _uuid(epoch_id))
    pool = CostPool.objects.filter(epoch=epoch, variant_id=reservation.variant_id).select_related('balance').first()
    if pool is None:
        raise ValidationError('يلزم رصيد تكلفة معلوم؛ لا تستخدم سعر البيع أو صفرًا بديلًا.')
    balance = pool.balance
    if (pool.quantity, pool.reserved, pool.balance_version) != (balance.on_hand, balance.reserved, balance.version):
        raise ValidationError('الرصيد لا يطابق مصدر التكلفة الحالي.')
    physical = position_for(variant, reservation.branch_id, reservation.position_id, for_use=True, lock=False)
    if quantity > min(balance.on_hand, balance.reserved) or (
        physical and quantity > min(physical.on_hand, physical.reserved)
    ):
        raise ValidationError('كمية المخزون أو هوية التتبع لا تكفي للصرف المحجوز.')
    if any(v >= 2147483647 for v in (version, balance.version, pool.version, *([physical.version] if physical else []))):
        raise ValidationError('لا توجد سعة لإصدار جديد؛ يلزم مراجعة المصدر.')
    try:
        result = issue(Pool(pool.quantity, cents(format(pool.value, '.2f'))), quantity)
    except CostError as error:
        raise ValidationError('تعذرت مراجعة تكلفة الصرف.') from error
    journal = [] if result.cents == 0 else [dict(account_id=str(mapped[role].pk),
        debit=result.value if side == 'debit' else '0.00', credit=result.value if side == 'credit' else '0.00')
        for role, side in (('cogs', 'debit'), ('inventory_asset', 'credit'))]
    return dict(company_id=str(current_company().pk), actor_id=str(actor_id), branch_id=str(reservation.branch_id),
        reservation_id=str(reservation.pk), reservation_version=version, quantity=quantity,
        reservation_quantity=reservation.quantity, held=reservation.held, issued=reservation.issued,
        released=reservation.released, held_after=reservation.held-quantity, issued_after=reservation.issued+quantity,
        variant_id=str(variant.pk), sku=variant.sku, unit=variant.unit,
        variant_version=variant.version, product_version=variant.product.version,
        epoch_id=str(epoch.pk), opening_id=str(epoch.opening_id), setup_id=str(setup.pk), setup_version=setup.version,
        day=day.isoformat(), period=period_snapshot(period) | {'id': str(period.pk)},
        accounts={role: account_snapshot(account) | {'id': str(account.pk)} for role, account in mapped.items()},
        pool=dict(id=str(pool.pk), version=pool.version, quantity_before=pool.quantity, value_before=result.before.value,
            quantity_after=result.after.quantity, value_after=result.after.value, reserved_before=pool.reserved,
            reserved_after=pool.reserved-quantity, balance_id=balance.pk, balance_version=balance.version),
        position=None if physical is None else dict(id=str(physical.pk), version=physical.version,
            on_hand=physical.on_hand, reserved=physical.reserved, on_hand_after=physical.on_hand-quantity,
            reserved_after=physical.reserved-quantity,
            expires_on=physical.lot.expires_on.isoformat() if physical.lot_id else None),
        total_cost=result.value, journal=journal)


@transaction.atomic
def review_standalone_issue_cost(actor_id, *, branch_id, epoch_id, reservation_id, quantity,
                                 expected_version, expected_snapshot=None):
    lock_access()
    branch = _branch(actor_id, branch_id)
    reservation = _source(actor_id, branch.pk, reservation_id)
    snapshot = _plan(actor_id, reservation, epoch_id, quantity, expected_version)
    raw = _canonical(snapshot)
    if expected_snapshot is not None and (type(expected_snapshot) is not dict or _canonical(expected_snapshot) != raw):
        raise ValidationError('تغيرت مصادر مراجعة الصرف؛ أعد المراجعة.')
    return dict(snapshot=snapshot, fingerprint=hashlib.sha256(raw.encode()).hexdigest(),
        can_issue=False, can_post=False, stock_effects=False, journal_effects=False)


@transaction.atomic
def standalone_issue_readiness(actor_id, *, branch_id, reservation_id, quantity, expected_version):
    """Clerk-safe facts only; errors do not disclose confidential cost failures."""
    lock_access()
    reservation = _source(actor_id, branch_id, reservation_id)
    try:
        epoch = CostEpoch.objects.filter(opening__branch_id=branch_id, opening__correction__isnull=True, sealed=True).first()
        if epoch is None:
            raise ValidationError('Missing known cost book')
        plan = _plan(actor_id, reservation, epoch.pk, quantity, expected_version)
    except ValidationError:
        raise ValidationError('مراجعة الصرف غير متاحة؛ يلزم مراجعة الحجز والإعدادات.') from None
    return dict(reservation_id=plan['reservation_id'], branch_id=plan['branch_id'], quantity=plan['quantity'],
        reservation_version=plan['reservation_version'], can_issue=False, can_post=False,
        stock_effects=False, journal_effects=False)
