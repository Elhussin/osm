"""Private typed count source and atomic writer. No public generic cutover."""
import copy
import hashlib
import uuid
from decimal import Decimal
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from access.authorization import current_company, require
from access.models import Branch
from access.services import lock_access, audit
from catalog.models import Variant
from finance import journals
from finance.models import Account, JournalOperation
from finance.setup_services import _text, account_snapshot, period_snapshot
from . import operations
from .cost_book import _uuid
from .empty_coverage import _canonical
from .models import CostCount, CostEpoch, CostPool, CostValueEvent, CostValueLine, StockBalance, StockPosition
from .tracking import operation_positions, snapshot as stock_snapshot, position_for
from .count_cost import _scope, _plan, _context


def _intent(actor, key, reason, reference, values):
    key = _uuid(key); reason = _text(reason, 300)
    if not isinstance(reference, str) or len(reference.strip()) > 100:
        raise ValidationError('مرجع الجرد نص اختياري حتى100 حرف.')
    reference = reference.strip()
    digest = hashlib.sha256(_canonical({**values, 'company_id': str(current_company().pk),
        'actor_id': str(actor), 'reason': reason, 'reference': reference}).encode()).hexdigest()
    return key, digest, reason, reference


def _history(count_obj):
    with connection.cursor() as c:
        c.execute('SELECT inventory_assert_count(%s)', [count_obj.pk])
    return count_obj.stock_operation


def _recover(actor, request, branch_id):
    count_obj = CostCount.objects.filter(operation_key=request[0], branch_id=branch_id).first()
    if count_obj:
        if count_obj.created_by_id != actor or count_obj.payload_digest != request[1]:
            raise ValidationError('مفتاح العملية مستخدم بطلب مختلف.')
        return _history(count_obj)
    if (CostCount.objects.filter(operation_key=request[0], branch_id=branch_id).exists()
        or operations.operations_for(actor).filter(operation_key=request[0], source_id=branch_id).exists()):
        raise ValidationError('المفتاح السابق بلا مصدر جرد مطابق؛ لا تعاد صناعة التكلفة.')
    return None


def _resolve_variance_account(account_id, kind):
    if kind == 'unchanged':
        if account_id is not None:
            raise ValidationError('الجرد المطابق لا يحتاج حساب فروقات.')
        return None
    if account_id is None:
        raise ValidationError('يلزم تحديد حساب فروقات الجرد المعتمد.')
    account = Account.objects.filter(pk=_uuid(account_id), active=True, is_group=False).first()
    if account is None:
        raise ValidationError('حساب فروقات الجرد غير متاح أو معطل.')
    if kind == 'loss':
        if (account.kind, account.normal_side) != ('expense', 'debit'):
            raise ValidationError('حساب عجز الجرد يلزم أن يكون حساب مصروف مدين.')
    elif kind == 'gain':
        if (account.kind, account.normal_side) != ('revenue', 'credit'):
            raise ValidationError('حساب زيادة الجرد يلزم أن يكون حساب إيراد دائن.')
    # Verify tree hierarchy depth
    node, visited = account, set()
    while node:
        if node.pk in visited or len(visited) >= 8 or not node.active:
            raise ValidationError('شجرة حساب الفروقات غير صالحة.')
        visited.add(node.pk)
        if not node.parent_id: break
        node = Account.objects.get(pk=node.parent_id)
        if not node.is_group or node.kind != account.kind:
            raise ValidationError('مجموعة حساب الفروقات لا تطابق تصنيفه.')
    return account


def _journal(actor, count_obj, original=None):
    if count_obj.value_delta == Decimal('0.00') or count_obj.kind == 'unchanged':
        return None
    amount = count_obj.value_delta
    asset_id = uuid.UUID(count_obj.snapshot['inventory_asset']['id'])
    asset_snapshot = {k: v for k, v in count_obj.snapshot['inventory_asset'].items() if k != 'id'}
    variance_acc = count_obj.variance_account
    variance_snapshot = account_snapshot(variance_acc)
    old = original.journal_entry if original and hasattr(original, 'journal_entry') else None
    if old:
        rows = [dict(account_id=line.account_id, debit=line.credit, credit=line.debit,
            description=line.description, account_snapshot=line.account_snapshot) for line in old.lines.order_by('position')]
    else:
        if count_obj.kind == 'loss':
            # Loss: Debit Loss Account, Credit Inventory Asset
            rows = [
                dict(account_id=variance_acc.pk, debit=amount, credit=Decimal(0),
                    description='عجز جرد المخزون', account_snapshot=variance_snapshot),
                dict(account_id=asset_id, debit=Decimal(0), credit=amount,
                    description='تسوية رصيد المخزون', account_snapshot=asset_snapshot),
            ]
        elif count_obj.kind == 'gain':
            # Gain: Debit Inventory Asset, Credit Gain Account
            rows = [
                dict(account_id=asset_id, debit=amount, credit=Decimal(0),
                    description='إثبات زيادة المخزون', account_snapshot=asset_snapshot),
                dict(account_id=variance_acc.pk, debit=Decimal(0), credit=amount,
                    description='أرباح زيادة الجرد', account_snapshot=variance_snapshot),
            ]
        else:
            return None
    entry = journals._publish(actor, branch_id=count_obj.branch_id, period=journals._open_period(count_obj.day),
        entry_date=count_obj.day, reference=str(count_obj.pk), description=count_obj.reason, debit=amount,
        credit=amount, rows=rows, cost_count=count_obj, reverses=old)
    JournalOperation.objects.create(entry=entry, kind='count_cost_posted', reason=count_obj.reason,
        operation_key=uuid.uuid5(count_obj.operation_key, 'count-journal'), payload_digest=count_obj.payload_digest, created_by_id=actor)
    return entry


def _persist(actor, request, plan, variance_account, original=None, count_request=None):
    key, digest, reason, reference = request
    branch_id = uuid.UUID(plan['branch_id'])
    variant_id = uuid.UUID(plan['variant_id'])
    epoch_id = uuid.UUID(plan['epoch_id'])
    position_id = uuid.UUID(plan['position']['id']) if plan['position'] else None
    kind = plan['kind']
    absolute_cents = abs(plan['pool']['value_delta_cents'])
    value_delta = Decimal(f'{absolute_cents // 100}.{absolute_cents % 100:02d}')

    # Lock state
    epoch = CostEpoch.objects.select_for_update().get(pk=epoch_id)
    balance = StockBalance.objects.select_for_update().get(branch_id=branch_id, variant_id=variant_id)
    pool = CostPool.objects.select_for_update().get(pk=uuid.UUID(plan['pool']['id']))
    if position_id:
        StockPosition.objects.select_for_update().get(pk=position_id)

    # Validate versions
    if balance.version != plan['pool']['balance_version'] or pool.version != plan['pool']['version']:
        raise ValidationError('تغير إصدار الرصيد أو وعاء التكلفة أثناء الترحيل.')
    if plan['position']:
        pos_check = StockPosition.objects.get(pk=position_id)
        if pos_check.version != plan['position']['version']:
            raise ValidationError('تغير إصدار هوية التتبع أثناء الترحيل.')

    variant = Variant.objects.select_related('product').get(pk=variant_id)
    op_id = uuid.uuid4()
    plan_copy = copy.deepcopy(plan)
    if variance_account:
        plan_copy['variance_account'] = account_snapshot(variance_account) | {'id': str(variance_account.pk)}

    count_obj = CostCount.objects.create(
        id=uuid.uuid4(),
        stock_operation_id=op_id,
        branch_id=branch_id,
        epoch_id=epoch_id,
        variant=variant,
        position_id=position_id,
        kind=kind,
        counted_quantity=plan['counted_quantity'],
        quantity_delta=plan['quantity_delta'],
        value_delta=value_delta,
        gain_reason=plan.get('gain_reason', ''),
        variance_account=variance_account,
        day=plan['day'],
        period_id=uuid.UUID(plan['period']['id']),
        reverses=original,
        snapshot=plan_copy,
        operation_key=key,
        payload_digest=digest,
        reason=reason,
        created_by_id=actor,
        request=count_request,
    )

    event = None
    line = None
    if kind in ('loss', 'gain'):
        event = CostValueEvent.objects.create(
            epoch_id=epoch_id,
            cost_count=count_obj,
            operation_key=uuid.uuid5(key, 'count-value'),
            reverses=original.events.first() if original and original.events.exists() else None,
            created_by_id=actor,
        )
        line = CostValueLine.objects.create(
            event=event,
            pool_id=pool.pk,
            cost_count=count_obj,
            reverses=original.value_lines.first() if original and original.value_lines.exists() else None,
            before_quantity=plan['pool']['quantity_before'],
            after_quantity=plan['pool']['quantity_after'],
            before_value=Decimal(plan['pool']['value_before']),
            after_value=Decimal(plan['pool']['value_after']),
            before_version=plan['pool']['version'],
            after_version=plan['pool']['version'] + 1,
        )

    # Physical stock operation
    balances = {branch_id: balance}
    positions = operation_positions(variant, branch_id, None, position_id, actor_id=actor, reverse=bool(original))
    old_op = original.stock_operation if original else None
    document = operations._write(
        actor,
        kind='reversal' if original else 'count',
        variant=variant,
        source_id=branch_id,
        destination_id=None,
        quantity=count_obj.counted_quantity,
        key=key,
        fingerprint=digest,
        reason=reason,
        reference=reference,
        deltas={branch_id: count_obj.quantity_delta},
        balances=balances,
        reverses=old_op,
        positions=positions,
        position_id=position_id,
        operation_id=op_id,
        count_request=count_request,
    )

    # Post journal if applicable
    _journal(actor, count_obj, original)

    with connection.cursor() as c:
        c.execute('SET CONSTRAINTS inventory_value_event_complete, inventory_count_deferred IMMEDIATE')
        c.execute('SET CONSTRAINTS inventory_value_event_complete, inventory_count_deferred DEFERRED')

    CostCount.objects.filter(pk=count_obj.pk).update(sealed=True)
    count_obj.refresh_from_db()

    with connection.cursor() as c:
        c.execute('SELECT inventory_assert_count(%s)', [count_obj.pk])

    audit(actor, 'inventory.count.reversed' if original else 'inventory.count.posted', count_obj.pk)
    return _history(count_obj)


def prepare_count(actor_id, *, branch_id, variant_id, counted_quantity, expected_balance_version,
                  expected_pool_version, operation_key, reason, reference='', position_id=None,
                  expected_position_version=None, gain_value=None, gain_reason='', variance_account_id=None):
    branch = _scope(actor_id, branch_id, confidential=True)
    variant_id = _uuid(variant_id)
    epoch = CostEpoch.objects.filter(opening__branch_id=branch, opening__correction__isnull=True, sealed=True).first()
    if epoch is None:
        raise PermissionDenied('لا توجد حقبة تكلفة مختومة للفرع.')
    plan = _plan(actor_id, branch, epoch_id=epoch.pk, variant_id=variant_id,
        counted_quantity=counted_quantity, expected_balance_version=expected_balance_version,
        expected_pool_version=expected_pool_version, position_id=position_id,
        expected_position_version=expected_position_version, gain_value=gain_value, gain_reason=gain_reason)
    return plan, _resolve_variance_account(variance_account_id, plan['kind'])


def prepare_count_reversal(actor_id, *, branch_id, operation_id, expected_balance_version,
                           expected_pool_version, operation_key, reason, reference='', expected_position_version=None):
    branch = _scope(actor_id, branch_id, confidential=True, action='stock.count')
    operation_id = _uuid(operation_id)
    from .transfer_preparation import _version
    _version(expected_balance_version); _version(expected_pool_version)
    original = CostCount.objects.filter(stock_operation_id=operation_id, branch_id=branch, reverses__isnull=True, sealed=True).first()
    if original is None:
        raise ValidationError('الجرد السابق بلا مصدر تكلفة جرد محفوظ؛ لا يعاد تسعيره أو استنتاج قيمة تصحيحه.')
    if CostCount.objects.filter(reverses=original).exists():
        raise ValidationError('عُكس هذا الجرد مسبقًا.')
    _, _, _, period, day = _context(branch, original.epoch_id)
    balance = StockBalance.objects.get(branch_id=branch, variant_id=original.variant_id)
    pool = CostPool.objects.get(epoch_id=original.epoch_id, variant_id=original.variant_id)
    # Even a round trip restoring the quantity invalidates a physical count.
    saved = original.stock_operation.after_values[str(branch)]
    saved_pool_version = original.snapshot['pool']['version'] + (original.kind != 'unchanged')
    if balance.version != expected_balance_version or balance.version != saved['version']:
        raise ValidationError('حدثت عمليات بعد الجرد؛ لا يمكن عكس قراءة قديمة.')
    if pool.version != expected_pool_version or pool.version != saved_pool_version:
        raise ValidationError('تغير إصدار وعاء التكلفة للجرد.')
    if original.position_id:
        position = StockPosition.objects.get(pk=original.position_id)
        if (position.version != expected_position_version or
            position.version != saved['position']['version']):
            raise ValidationError('تغير إصدار هوية التتبع بعد الجرد.')
    elif expected_position_version is not None:
        raise ValidationError('هذا الجرد بلا هوية تتبع.')
    # Reverse plan uses original saved values
    saved_snapshot = original.snapshot
    reverse_kind = 'gain' if original.kind == 'loss' else 'loss' if original.kind == 'gain' else 'unchanged'
    reverse_plan = copy.deepcopy(saved_snapshot)
    reverse_plan['kind'] = reverse_kind
    reverse_plan['quantity_delta'] = -original.quantity_delta
    reverse_plan['counted_quantity'] = original.snapshot['quantity_before']
    reverse_plan['quantity_before'] = position.on_hand if original.position_id else balance.on_hand
    reverse_plan['day'] = day.isoformat()
    reverse_plan['period'] = period_snapshot(period) | {'id': str(period.pk)}
    if original.position_id:
        reverse_plan['position']['version'] = position.version
        reverse_plan['position']['on_hand'] = position.on_hand

    # Invert pool after quantities
    reverse_plan['pool']['quantity_before'] = pool.quantity
    reverse_plan['pool']['value_before'] = str(pool.value)
    reverse_plan['pool']['quantity_after'] = pool.quantity - original.quantity_delta
    reverse_plan['pool']['balance_version'] = balance.version
    reverse_plan['pool']['version'] = pool.version
    if original.kind == 'loss':
        reverse_plan['pool']['value_after'] = str(pool.value + original.value_delta)
        reverse_plan['pool']['value_delta_cents'] = int(original.value_delta * 100)
    elif original.kind == 'gain':
        reverse_plan['pool']['value_after'] = str(pool.value - original.value_delta)
        reverse_plan['pool']['value_delta_cents'] = -int(original.value_delta * 100)
    else:
        reverse_plan['pool']['value_after'] = str(pool.value)
        reverse_plan['pool']['value_delta_cents'] = 0

    return reverse_plan, original


@transaction.atomic
def post_count_cost(actor_id, *, branch_id, variant_id, counted_quantity, expected_balance_version,
                    expected_pool_version, operation_key, reason, reference='', position_id=None,
                    expected_position_version=None, gain_value=None, gain_reason='', variance_account_id=None,
                    request_id=None):
    values = dict(locals()); values.pop('actor_id'); values.pop('request_id')
    return _approve_post(actor_id, request_id, False, values)


@transaction.atomic
def reverse_count_cost(actor_id, *, branch_id, operation_id, expected_balance_version,
                       expected_pool_version, operation_key, reason, reference='', expected_position_version=None,
                       request_id=None):
    values = dict(locals()); values.pop('actor_id'); values.pop('request_id')
    return _approve_post(actor_id, request_id, True, values)


def _approve_post(actor, request_id, reverse, values):
    lock_access()
    branch = _scope(actor, values['branch_id'], confidential=True,
                    action='stock.reverse' if reverse else 'stock.count')
    from .count_approval import authorize_request, canonical_command, reviewed_snapshot
    kind = 'reverse_count_cost' if reverse else 'count_cost'
    # Additive migration preserves old sources as history, never fabricating
    # approvals. Only an exact read-only replay may omit the new request.
    if request_id is None:
        old = CostCount.objects.filter(operation_key=_uuid(values['operation_key']), branch_id=branch,
                                       request__isnull=True, sealed=True).first()
        if old:
            if reverse:
                legacy = dict(kind=kind, branch_id=str(branch), operation_id=str(values['operation_id']),
                    balance_version=values['expected_balance_version'], pool_version=values['expected_pool_version'],
                    position_version=values['expected_position_version'])
            else:
                snap = old.snapshot
                if (values['expected_balance_version'] != snap['pool']['balance_version'] or
                    values['expected_pool_version'] != snap['pool']['version'] or
                    str(values['position_id']) != str(old.position_id) or
                    values['expected_position_version'] != (snap['position']['version'] if snap['position'] else None) or
                    values['gain_reason'] != old.gain_reason):
                    raise ValidationError('تغيرت نية استعادة الجرد السابق.')
                legacy = dict(kind=kind, branch_id=str(branch), variant_id=str(values['variant_id']),
                    counted_quantity=values['counted_quantity'], gain_value=str(values['gain_value']) if values['gain_value'] is not None else None,
                    variance_account_id=str(values['variance_account_id']) if values['variance_account_id'] else None)
            request = _intent(actor, values['operation_key'], values['reason'], values['reference'], legacy)
            return _recover(actor, request, branch)
    count_request = authorize_request(actor, branch, request_id, kind, values)
    request = _intent(actor, values['operation_key'], values['reason'], values['reference'],
        canonical_command(kind, values) | {'request_id': str(count_request.pk)})
    recovered = _recover(actor, request, branch)
    if recovered:
        return recovered
    if CostCount.objects.filter(request=count_request).exists():
        raise ValidationError('اعتمد طلب الجرد مسبقًا.')
    if reverse:
        plan, original = prepare_count_reversal(actor, **values)
        if reviewed_snapshot(plan, original.variance_account) != count_request.review_snapshot:
            raise ValidationError('تغيرت مراجعة تصحيح الجرد؛ يلزم طلب جديد.')
        return _persist(actor, request, plan, original.variance_account, original=original, count_request=count_request)
    plan, account = prepare_count(actor, **values)
    if reviewed_snapshot(plan, account) != count_request.review_snapshot:
        raise ValidationError('تغيرت مراجعة الجرد؛ يلزم طلب جديد.')
    return _persist(actor, request, plan, account, count_request=count_request)
