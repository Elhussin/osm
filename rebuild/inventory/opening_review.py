"""Current opening proposal review; never a posting or approval authority.

The future writer must rebuild this review inside its own atomic source fence.
"""
import hashlib
import json
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from access.authorization import current_company
from access.services import lock_access
from finance.journals import _open_period
from finance.setup_services import _date, _text, period_snapshot
from .cost_setup import _branch, _validate_accounts, ROLES
from .costing import cents, money, CostError
from .models import CostSetupRevision, StockBalance, StockPosition
from .tracking import check_stockable, TRACKED_KINDS, snapshot as variant_snapshot

MAX_LINES = 500
MAX_POSITIONS = 2000


def _snapshot(actor_id, branch_id, effective_on):
    # Scope precedes all configuration, stock and position lookups/counts.
    branch = _branch(actor_id, branch_id, writing=True)
    day = _date(effective_on)
    if day != timezone.localdate():
        raise ValidationError('افتتاح الرصيد الحالي يحتاج تاريخ اليوم؛ لا يُعاد تأريخ الكميات الحالية.')
    setup = CostSetupRevision.objects.select_related('period', *ROLES).filter(branch=branch).order_by('-version').first()
    if not setup or setup.state != 'configured' or setup.effective_on > day:
        raise ValidationError('يلزم أحدث إعداد حسابات صالح ونافذ؛ لا رجوع لإصدار أقدم.')
    if not setup.period or setup.period.state != 'open' or not setup.period.starts_on <= setup.effective_on <= setup.period.ends_on:
        raise ValidationError('فترة إعداد التكلفة لم تعد صالحة؛ راجع الإعداد أولًا.')
    _validate_accounts({role: getattr(setup, role).code if getattr(setup, role) else None for role in ROLES})
    # Review today's period independently of the historical setup date.
    period = _open_period(day)
    balances = list(StockBalance.objects.filter(branch=branch, on_hand__gt=0)
                    .select_related('variant__product').order_by('variant_id')[:MAX_LINES + 1])
    positions = list(StockPosition.objects.filter(branch=branch)
                     .select_related('lot').order_by('variant_id', 'id')[:MAX_POSITIONS + 1])
    if len(balances) > MAX_LINES or len(positions) > MAX_POSITIONS:
        raise ValidationError('تجاوز الرصيد حد مراجعة الافتتاح؛ يلزم مسار دفعات معتمد قبل المتابعة.')
    ids = {b.variant_id for b in balances}
    if any(p.on_hand and p.variant_id not in ids for p in positions):
        raise ValidationError('هوية تتبع بلا رصيد كمي مطابق؛ أصلح المطابقة أولًا.')
    rows = []
    for balance in balances:
        variant = balance.variant
        check_stockable(variant, active=False)
        tracked = [p for p in positions if p.variant_id == variant.pk]
        if variant.product.kind in TRACKED_KINDS:
            if (sum(p.on_hand for p in tracked), sum(p.reserved for p in tracked)) != (balance.on_hand, balance.reserved):
                raise ValidationError('إجمالي هويات التتبع لا يطابق الرصيد والحجز.')
            if any((variant.product.kind == 'contact_lens') != bool(p.lot_id)
                   or p.lot_id and p.lot.variant_id != variant.pk for p in tracked):
                raise ValidationError('هوية التتبع لا تطابق الصنف.')
        elif tracked:
            raise ValidationError('صنف غير متتبع يحمل هوية تتبع غير متوقعة.')
        rows.append(dict(variant_id=str(variant.pk), balance_id=balance.pk,
            on_hand=balance.on_hand, reserved=balance.reserved, version=balance.version,
            variant=variant_snapshot(variant), positions=[dict(id=str(p.pk), version=p.version,
                on_hand=p.on_hand, reserved=p.reserved, lot_id=str(p.lot_id) if p.lot_id else None,
                serial=p.serial, expires_on=p.lot.expires_on.isoformat() if p.lot_id else None) for p in tracked]))
    return dict(schema=1, company_id=str(current_company().pk), actor_id=str(actor_id),
        branch_id=str(branch.pk), effective_on=day.isoformat(), setup_id=str(setup.pk),
        setup_version=setup.version, accounts=setup.snapshot['accounts'],
        period=period_snapshot(period) | {'id': str(period.pk)}, lines=rows)


@transaction.atomic
def opening_snapshot(actor_id, *, branch_id, effective_on):
    lock_access()
    return _snapshot(actor_id, branch_id, effective_on)


@transaction.atomic
def review_opening(actor_id, *, branch_id, effective_on, snapshot, values, reason):
    lock_access()
    current = _snapshot(actor_id, branch_id, effective_on)
    # Canonical bytes avoid Python's True == 1 accepting a malformed version.
    try:
        same = json.dumps(snapshot, sort_keys=True, separators=(',', ':'), allow_nan=False) == json.dumps(current, sort_keys=True, separators=(',', ':'))
    except (TypeError, ValueError):
        same = False
    if not same:
        raise ValidationError('تغيرت لقطة الافتتاح أو إعدادها؛ أعد المراجعة من الرصيد الحالي.')
    reason = _text(reason, 300)
    if not isinstance(values, list) or not 1 <= len(values) <= MAX_LINES:
        raise ValidationError('يلزم رصيد موجب وقيمة صريحة لكل صنف ضمن حد المراجعة.')
    supplied = {}
    for row in values:
        if not isinstance(row, dict) or set(row) != {'variant_id', 'value', 'zero_reason'}:
            raise ValidationError('حدد الصنف والقيمة ومبرر القيمة الصفرية فقط.')
        key = row['variant_id']
        if not isinstance(key, str) or key in supplied:
            raise ValidationError('هوية صنف غير صالحة أو مكررة.')
        try:
            value = cents(row['value'])
        except CostError:
            raise ValidationError('القيمة الإجمالية بالريال مطلوبة بصيغة صريحة ذات منزلتين.') from None
        zero_reason = _text(row['zero_reason'], 300) if value == 0 else ''
        if value and row['zero_reason'] != '':
            raise ValidationError('مبرر الصفر يخص القيمة الصفرية فقط.')
        supplied[key] = dict(variant_id=key, value=money(value), zero_reason=zero_reason)
    if set(supplied) != {row['variant_id'] for row in current['lines']}:
        raise ValidationError('يجب تغطية جميع الأرصدة الموجبة للفرع دون أصناف إضافية أو مفقودة.')
    ordered = [supplied[row['variant_id']] for row in current['lines']]
    try:
        total = money(sum(cents(row['value']) for row in ordered))
    except CostError:
        raise ValidationError('إجمالي الافتتاح يتجاوز سعة القيد المالي.') from None
    proposal = dict(snapshot=current, values=ordered, reason=reason, total=total)
    digest = hashlib.sha256(json.dumps(proposal, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()
    return dict(proposal=proposal, digest=digest, can_post=False, can_value=False,
                approval_required=True, source_persisted=False)
