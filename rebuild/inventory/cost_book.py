"""Opening-derived immutable epoch seeds; not an operating movement writer."""
import hashlib
import json
import uuid
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from access.authorization import current_company
from access.services import lock_access, audit
from finance.setup_services import _text
from .cost_setup import _branch
from .models import CostEpoch, CostPool, CostOpening, StockBalance
from .opening_read import _stock_matches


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
    CostPool.objects.bulk_create([CostPool(epoch=epoch, opening_line=line, balance=balances[line.variant_id],
        quantity=line.quantity, value=line.value, reserved=balances[line.variant_id].reserved,
        balance_version=balances[line.variant_id].version) for line in lines])
    audit(actor_id, 'inventory.cost_epoch.seeded', epoch.pk)
    _complete(); epoch.refresh_from_db()
    return epoch


@transaction.atomic
def epoch_detail(actor_id, *, branch_id, epoch_id):
    lock_access(); branch = _branch(actor_id, branch_id)
    target = _uuid(epoch_id)
    row = CostEpoch.objects.filter(pk=target, opening__branch=branch).select_related('opening__correction').first()
    if row is None: raise PermissionDenied
    active = not hasattr(row.opening, 'correction')
    # Saved financial facts only: no current stock/catalog authority or SQL here.
    pools = list(row.pools.order_by('opening_line__variant_id').values('id', 'opening_line__variant_id',
        'quantity', 'value', 'version', 'balance_version', 'reserved'))
    return dict(id=row.pk, opening_id=row.opening_id, branch_id=branch.pk, sealed=row.sealed,
        active=active, can_operate=False, total=row.opening.total, pools=pools)
