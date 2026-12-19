"""Source-aware transfers and independently approved counts; typed kernels own financial posting."""
import uuid
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from access.authorization import require, visible_branches
from access.services import lock_access, audit
from .matrix import digest
from .models import StockBalance, StockOperation, StockMovement, CostTransfer, CostCount
from .tracking import check_stockable, operation_positions, position_state, apply_operation_positions, snapshot as variant_snapshot

MAX_BALANCE = 9223372036854775807


def operations_for(actor_id):
    branches = visible_branches(actor_id, "stock.read")
    return StockOperation.objects.filter(source__in=branches).filter(Q(destination__isnull=True) | Q(destination__in=branches))


def _authorize(actor_id, action, branches):
    require(actor_id, "catalog.read")
    require(actor_id, "stock.read", branches)
    require(actor_id, action, branches)


def _number(value, *, minimum=0, maximum=1000000):
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValidationError("الكمية والإصدار أعداد صحيحة ضمن الحدود.")
    try:
        result = int(value)
    except (ValueError, TypeError):
        raise ValidationError("الكمية والإصدار أعداد صحيحة ضمن الحدود.") from None
    if str(result) != str(value) or not minimum <= result <= maximum:
        raise ValidationError("الكمية والإصدار أعداد صحيحة ضمن الحدود.")
    return result


def _request(actor_id, operation_key, reason, reference="", **values):
    try:
        key = uuid.UUID(str(operation_key))
    except (ValueError, TypeError, AttributeError):
        raise ValidationError("مفتاح العملية غير صالح.") from None
    if not isinstance(reason, str) or not reason.strip() or len(reason.strip()) > 300 or not isinstance(reference, str) or len(reference.strip()) > 100:
        raise ValidationError("السبب مطلوب حتى300 حرف والمرجع اختياري حتى100 حرف.")
    fingerprint = digest({"actor": str(actor_id), "reason": reason.strip(), "reference": reference.strip(), **{k: str(v) for k, v in values.items()}})
    previous = StockOperation.objects.filter(operation_key=key).first()
    if previous and previous.payload_digest != fingerprint:
        raise ValidationError("مفتاح العملية مستخدم بطلب مختلف.")
    return key, fingerprint, reason.strip(), reference.strip(), previous


def _state(balance):
    return {"on_hand": balance.on_hand, "reserved": balance.reserved, "version": balance.version}


def _write(actor_id, *, kind, variant, source_id, destination_id, quantity, key, fingerprint, reason, reference, deltas, balances, reverses=None, positions=None, position_id=None, operation_id=None, count_request=None):
    positions = positions or {}
    before = {str(b.branch_id): _state(b) for b in balances.values()}
    for branch_id, position in positions.items():
        before[str(branch_id)]["position"] = position_state(position, branch_id)
    entries = []
    snapshot = reverses.variant_snapshot if reverses else variant_snapshot(variant, positions.get(source_id))
    for branch_id, delta in deltas.items():
        balance = balances[branch_id]
        after = balance.on_hand + delta
        if after < balance.reserved:
            raise ValidationError("الكمية المتاحة لا تكفي؛ لا يمكن استهلاك المحجوز أو إنشاء رصيد سالب.")
        if after > MAX_BALANCE:
            raise ValidationError("الرصيد يتجاوز سعة التخزين.")
        if delta:
            entries.append(StockMovement(branch_id=branch_id, variant=variant, position=positions.get(branch_id), before=balance.on_hand, delta=delta, after=after,
                reserved_after=balance.reserved, variant_snapshot=snapshot))
        balance.on_hand = after
        balance.version += 1
    apply_operation_positions(positions, deltas)
    after = {str(b.branch_id): _state(b) for b in balances.values()}
    for branch_id, position in positions.items():
        after[str(branch_id)]["position"] = position_state(position, branch_id)
    document = StockOperation.objects.create(id=operation_id or uuid.uuid4(), kind=kind, source_id=source_id, destination_id=destination_id, variant=variant, quantity=quantity,
        operation_key=key, payload_digest=fingerprint, reference=reference, reason=reason, before_values=before,
        after_values=after, position_id=position_id, variant_snapshot=snapshot, created_by_id=actor_id, reverses=reverses, count_request=count_request)
    StockBalance.objects.bulk_update(list(balances.values()), ["on_hand", "version"])
    for entry in entries:
        entry.operation = document
    StockMovement.objects.bulk_create(entries)
    audit(actor_id, "stock.operation_reversed" if reverses else "stock." + kind + "_posted", document.pk)
    return document


@transaction.atomic
def post_operation(actor_id, *, source_balance_id, kind, quantity, expected_version, operation_key, reason, reference="", destination_id=None, position_id=None, expected_position_version=None,
                   expected_destination_version=None, expected_destination_position_version=None,
                   expected_pool_version=None, variance_account_id=None, gain_value=None, gain_reason='', request_id=None):
    lock_access()
    if kind not in {"transfer", "count"}:
        raise ValidationError("إجراء غير معروف.")
    require(actor_id, 'catalog.read')
    source = StockBalance.objects.filter(branch__in=visible_branches(actor_id, "stock.read")).only('branch_id', 'variant_id').filter(pk=source_balance_id).first()
    if source is None:
        raise PermissionDenied
    try:
        destination_id = uuid.UUID(str(destination_id)) if destination_id else None
    except (ValueError, TypeError, AttributeError):
        raise ValidationError("معرف الفرع غير صالح.") from None
    branches = [source.branch_id] + ([destination_id] if destination_id else [])
    _authorize(actor_id, "stock.transfer" if kind == "transfer" else "stock.count", branches)
    if (kind == "count" and destination_id is not None) or (kind == "transfer" and (destination_id is None or destination_id == source.branch_id)):
        raise ValidationError("التحويل يحتاج فرعين مختلفين؛ الجرد لفرع واحد.")
    quantity = _number(quantity, minimum=1 if kind == "transfer" else 0)
    version = _number(expected_version, minimum=1, maximum=2147483647)
    identity = {"position": str(position_id), "position_version": _number(expected_position_version, minimum=1, maximum=2147483647)} if position_id else {}
    # Select the typed source owner before comparing its digest. History keeps
    # its source family even after the active epoch has been retired.
    from .valued_adapters import is_branch_valued, transfer_valued_stock, count_valued_stock
    typed_transfer = CostTransfer.objects.filter(operation_key=operation_key,
        source_id=source.branch_id, destination_id=destination_id).exists() if kind == 'transfer' else False
    typed_count = CostCount.objects.filter(operation_key=operation_key, branch_id=source.branch_id).exists() if kind == 'count' else False
    previous_unvalued = operations_for(actor_id).filter(operation_key=operation_key,
        cost_transfer__isnull=True, cost_count__isnull=True).exists()
    valued = not previous_unvalued and (typed_transfer or typed_count or
        is_branch_valued(source.branch_id) or (destination_id and is_branch_valued(destination_id)))
    if valued and kind == 'transfer':
        return transfer_valued_stock(actor_id, source_branch_id=source.branch_id,
            destination_branch_id=destination_id, variant_id=source.variant_id,
            quantity=quantity, expected_source_version=version,
            expected_destination_version=expected_destination_version,
            operation_key=operation_key, reason=reason, reference=reference,
            position_id=position_id, expected_position_version=expected_position_version,
            expected_destination_position_version=expected_destination_position_version)
    if valued and kind == 'count':
        return count_valued_stock(actor_id, branch_id=source.branch_id,
            variant_id=source.variant_id, counted_quantity=quantity,
            expected_balance_version=version, expected_pool_version=expected_pool_version,
            operation_key=operation_key, reason=reason, reference=reference,
            position_id=position_id, expected_position_version=expected_position_version,
            variance_account_id=variance_account_id, gain_value=gain_value, gain_reason=gain_reason,
            request_id=request_id)
    key, fingerprint, reason, reference, previous = _request(actor_id, operation_key, reason, reference, kind=kind,
        balance=source.pk, destination=destination_id, quantity=quantity, version=version, **identity)
    if previous:
        return previous
    count_request = None
    if kind == 'count':
        from .physical_count_approval import authorize_physical_request, physical_intent
        count_request = authorize_physical_request(actor_id, source.branch_id, request_id,
            physical_intent(source.pk, quantity, version, operation_key, reason, reference, position_id, expected_position_version))
    variant = source.variant
    check_stockable(variant)
    balances = {b.branch_id: b for b in StockBalance.objects.select_for_update().filter(variant=variant, branch_id__in=branches).order_by("branch_id")}
    source = balances[source.branch_id]
    if source.version != version:
        raise ValidationError("تغير الرصيد منذ فتح العملية. حدّث الصفحة وأعد العدّ أو مراجعة التحويل.")
    positions = operation_positions(variant, source.branch_id, destination_id, position_id, actor_id=actor_id)
    position = positions.get(source.branch_id)
    if position and position.version != identity["position_version"]:
        raise ValidationError("تغير رصيد الدفعة أو الوحدة. أعد فتح العملية.")
    available = position.available if position else source.available
    if kind == "transfer":
        if available < quantity:
            raise ValidationError("الكمية المطلوبة تتجاوز المتاح للتحويل.")
        if destination_id not in balances:
            balances[destination_id] = StockBalance.objects.create(variant=variant, branch_id=destination_id)
        deltas = {source.branch_id: -quantity, destination_id: quantity}
    else:
        deltas = {source.branch_id: quantity - (position.on_hand if position else source.on_hand)}
    return _write(actor_id, kind=kind, variant=variant, source_id=source.branch_id, destination_id=destination_id, quantity=quantity,
        key=key, fingerprint=fingerprint, reason=reason, reference=reference, deltas=deltas, balances=balances, positions=positions, position_id=position_id, count_request=count_request)


@transaction.atomic
def reverse_operation(actor_id, *, operation_id, operation_key, reason,
                      expected_source_version=None, expected_destination_version=None,
                      expected_position_version=None, expected_destination_position_version=None,
                      expected_pool_version=None, request_id=None):
    lock_access()
    require(actor_id, 'catalog.read')
    original = operations_for(actor_id).filter(pk=operation_id).first()
    if original is None:
        raise PermissionDenied
    branches = [original.source_id] + ([original.destination_id] if original.destination_id else [])
    _authorize(actor_id, "stock.reverse", branches)
    if original.kind == "reversal":
        raise ValidationError("لا يمكن عكس مستند عكس؛ أنشئ عملية جديدة مصرحًا بها.")
    from .valued_adapters import reverse_valued_transfer, reverse_valued_count
    if CostTransfer.objects.filter(stock_operation=original).exists():
        return reverse_valued_transfer(actor_id, operation_id=operation_id,
            source_branch_id=original.destination_id, destination_branch_id=original.source_id,
            expected_source_version=expected_destination_version,
            expected_destination_version=expected_source_version,
            expected_position_version=expected_destination_position_version,
            expected_destination_position_version=expected_position_version,
            operation_key=operation_key, reason=reason)
    if CostCount.objects.filter(stock_operation=original).exists():
        return reverse_valued_count(actor_id, branch_id=original.source_id, operation_id=operation_id,
            expected_balance_version=expected_source_version, expected_pool_version=expected_pool_version,
            expected_position_version=expected_position_version, request_id=request_id,
            operation_key=operation_key, reason=reason)
    key, fingerprint, reason, reference, previous = _request(actor_id, operation_key, reason, kind="reversal", original=original.pk)
    if previous:
        return previous
    from .valued_adapters import is_branch_valued
    if any(is_branch_valued(branch) for branch in branches):
        raise ValidationError('الحركة السابقة غير مقيمة؛ لا يمكن عكسها داخل حقبة تكلفة مقيمة أو اختراع تكلفة تاريخية لها.')
    if StockOperation.objects.filter(reverses=original).exists():
        raise ValidationError("عُكست هذه العملية مسبقًا.")
    count_request = None
    if original.kind == 'count':
        from .physical_count_approval import authorize_physical_request, reversal_intent
        count_request = authorize_physical_request(actor_id, original.source_id, request_id,
            reversal_intent(operation_id, expected_source_version, operation_key, reason, expected_position_version))
    balances = {b.branch_id: b for b in StockBalance.objects.select_for_update().filter(variant_id=original.variant_id, branch_id__in=branches).order_by("branch_id")}
    if original.kind == "count" and balances[original.source_id].version != original.after_values[str(original.source_id)]["version"]:
        raise ValidationError("حدثت عمليات بعد الجرد. نفّذ جردًا جديدًا بدل عكس قراءة قديمة.")
    deltas = {branch: 0 for branch in branches}
    for entry in original.movements.all():
        deltas[entry.branch_id] = -entry.delta
    positions = operation_positions(original.variant, original.source_id, original.destination_id, original.position_id, actor_id=actor_id, reverse=True)
    return _write(actor_id, kind="reversal", variant=original.variant, source_id=original.source_id, destination_id=original.destination_id,
        quantity=original.quantity, key=key, fingerprint=fingerprint, reason=reason, reference=reference, deltas=deltas, balances=balances, reverses=original, positions=positions, position_id=original.position_id, count_request=count_request)
