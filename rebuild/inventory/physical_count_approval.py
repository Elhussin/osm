"""Independent count approval also applies before a valuation epoch exists."""
import hashlib
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from access.services import lock_access, audit
from .cost_book import _uuid
from .count_cost import _scope
from .empty_coverage import _canonical
from .models import CountRequest, StockBalance
from .tracking import position_for, check_stockable


def physical_intent(balance, quantity, version, key, reason, reference='', position=None, position_version=None):
    return dict(kind='physical_count', source_balance_id=int(balance), quantity=quantity,
        expected_version=version, operation_key=str(_uuid(key)), reason=reason.strip(), reference=reference.strip(),
        position_id=str(_uuid(position)) if position else None, expected_position_version=position_version)


def reversal_intent(operation, version, key, reason, position_version=None):
    return dict(kind='reverse_physical_count', operation_id=str(_uuid(operation)),
        expected_source_version=version, operation_key=str(_uuid(key)), reason=reason.strip(), expected_position_version=position_version)


def authorize_physical_request(actor, branch, request_id, intent):
    if request_id is None:
        raise ValidationError('يلزم طلب جرد محفوظ واعتماد موظف مخوّل آخر قبل الترحيل.')
    row = CountRequest.objects.filter(pk=_uuid(request_id), branch_id=branch).first()
    if row is None or (row.created_by_id == actor and row.review_snapshot['quantity_delta'] != 0):
        raise PermissionDenied('يلزم اعتماد موظف مخوّل آخر.')
    _scope(row.created_by_id, branch)
    if row.intent != intent | {'branch_id': str(branch)}:
        raise ValidationError('تغير طلب العدّ أو إصداراته؛ يلزم طلب جديد.')
    return row


@transaction.atomic
def request_physical_count(actor_id, *, source_balance_id=None, quantity=None, expected_version=None,
                           operation_key, reason, reference='', position_id=None, expected_position_version=None,
                           operation_id=None, expected_source_version=None):
    lock_access()
    from .operations import operations_for, _number
    from .count_posting import _intent
    from access.authorization import visible_branches
    key, _, reason, reference = _intent(actor_id, operation_key, reason, reference, {})
    if operation_id is not None:
        original = operations_for(actor_id).filter(pk=_uuid(operation_id), kind='count', cost_count__isnull=True).first()
        if original is None:
            raise PermissionDenied
        branch = _scope(actor_id, original.source_id)
        balance = StockBalance.objects.get(branch_id=branch, variant_id=original.variant_id)
        expected_source_version = _number(expected_source_version, minimum=1, maximum=2147483647)
        intent = reversal_intent(operation_id, expected_source_version, key, reason, expected_position_version)
    else:
        balance = StockBalance.objects.filter(branch__in=visible_branches(actor_id, 'stock.read')).filter(pk=source_balance_id).first()
        if balance is None:
            raise PermissionDenied
        branch = _scope(actor_id, balance.branch_id)
        quantity = _number(quantity)
        version = _number(expected_version, minimum=1, maximum=2147483647)
        intent = physical_intent(balance.pk, quantity, version, key, reason, reference, position_id, expected_position_version)
    intent['branch_id'] = str(branch)
    digest = hashlib.sha256(_canonical(intent).encode()).hexdigest()
    old = CountRequest.objects.filter(operation_key=key, branch_id=branch).first()
    if old:
        if old.created_by_id != actor_id or old.payload_digest != digest:
            raise ValidationError('تغير طلب العدّ السابق.')
        return old
    from .valued_adapters import is_branch_valued
    if is_branch_valued(branch):
        raise ValidationError('يلزم طلب الجرد المقيم بمدخلات التكلفة الصريحة.')
    if operation_id is not None:
        if original.__class__.objects.filter(reverses=original).exists():
            raise ValidationError('عُكس هذا الجرد مسبقًا.')
        if balance.version != expected_source_version or balance.version != original.after_values[str(branch)]['version']:
            raise ValidationError('تغير الرصيد بعد الجرد؛ أعد العدّ.')
        if original.position_id:
            from .models import StockPosition
            position = StockPosition.objects.get(pk=original.position_id)
            if position.version != expected_position_version or position.version != original.after_values[str(branch)]['position']['version']:
                raise ValidationError('تغير إصدار هوية التتبع؛ أعد العدّ.')
        elif expected_position_version is not None:
            raise ValidationError('هذا الجرد بلا هوية تتبع.')
        before_quantity = position.on_hand if original.position_id else balance.on_hand
        counted = original.before_values[str(branch)]['position']['on_hand'] if original.position_id else original.before_values[str(branch)]['on_hand']
    else:
        if balance.version != version:
            raise ValidationError('تغير إصدار الرصيد؛ أعد العدّ.')
        check_stockable(balance.variant)
        position = position_for(balance.variant, branch, position_id, lock=False)
        if position and position.version != expected_position_version:
            raise ValidationError('تغير إصدار هوية التتبع.')
        if (position and position.serial and quantity > 1) or (position is None and expected_position_version is not None):
            raise ValidationError('العدد أو إصدار هوية التتبع غير صالح.')
        if quantity < (position.reserved if position else balance.reserved):
            raise ValidationError('العدّ أقل من المحجوز.')
        before_quantity = position.on_hand if position else balance.on_hand
        counted = quantity
    row = CountRequest.objects.create(branch_id=branch, intent=intent, operation_key=key, payload_digest=digest,
        created_by_id=actor_id, review_snapshot=dict(sku=balance.variant.sku, quantity_before=before_quantity,
            counted_quantity=counted, quantity_delta=counted-before_quantity, balance_version=balance.version))
    audit(actor_id, 'inventory.count.requested', row.pk)
    return row
