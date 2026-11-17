"""Opening-derived immutable epoch seeds; not an operating movement writer."""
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
    CostPool.objects.bulk_create([CostPool(epoch=epoch, opening_line=line, balance=balances[line.variant_id],
        quantity=line.quantity, value=line.value, reserved=balances[line.variant_id].reserved,
        balance_version=balances[line.variant_id].version) for line in lines])
    audit(actor_id, 'inventory.cost_epoch.seeded', epoch.pk)
    _complete(); epoch.refresh_from_db()
    from .value_events import _record
    _record(epoch, opening)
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
    events = sorted(row.events.select_related('source').all(), key=lambda e:bool(e.reverses_id))
    chain = {}; history = []; source_good = len(events)==(1 if active else 2)
    variants = {p['id']:p['opening_line__variant_id'] for p in pools}
    for event in events:
        lines = list(event.lines.order_by('pool_id').values('pool_id','before_quantity','after_quantity',
            'before_value','after_value','before_version','after_version','source_line__opening_id',
            'source_line__variant_id','source_line__quantity','source_line__value'))
        source_good = source_good and event.sealed and event.source.sealed and len(lines)==len(pools)
        if event.reverses_id:
            source_good = source_good and event.source.reverses_id==row.opening_id and event.reverses_id==events[0].pk
        else:
            source_good = source_good and event.source_id==row.opening_id
        for line in lines:
            side = 'before' if event.reverses_id else 'after'
            source_good = source_good and line['source_line__opening_id']==event.source_id \
                and line['source_line__variant_id']==variants.get(line['pool_id']) \
                and (line['source_line__quantity'],line['source_line__value'])==(line[side+'_quantity'],line[side+'_value'])
            before = (line['before_quantity'],line['before_value'],line['before_version'])
            source_good = source_good and before==chain.get(line['pool_id'],(0,Decimal(0),0))
            chain[line['pool_id']] = (line['after_quantity'],line['after_value'],line['after_version'])
        history.append(dict(id=event.pk,source_id=event.source_id,reverses_id=event.reverses_id,day=event.source.day,
            value_delta=sum((line['after_value']-line['before_value'] for line in lines),Decimal(0)),lines=lines))
    pool_good = len(chain)==len(pools) and all(chain.get(p['id'])==(p['quantity'],p['value'],p['version']) for p in pools)
    _, ledger_good, ledger_net = _journal(row.opening)
    if not active:
        _, correction_good, delta = _journal(row.opening.correction)
        ledger_good = ledger_good and correction_good; ledger_net += delta
    total = sum((p['value'] for p in pools),Decimal(0))
    value_net = sum((e['value_delta'] for e in history),Decimal(0))
    return dict(id=row.pk, opening_id=row.opening_id, branch_id=branch.pk, sealed=row.sealed,
        active=active, can_operate=False, total=total, original_total=row.opening.total, pools=pools, events=history,
        source_match=source_good, pool_match=pool_good, ledger_match=ledger_good and ledger_net==value_net==total)
