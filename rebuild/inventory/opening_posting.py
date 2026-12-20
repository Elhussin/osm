"""Atomic cost opening and correction. Active opening freezes branch stock.

No public endpoint or operational cost movement adapter is provided here.
"""
import hashlib
import json
import uuid
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.utils import timezone
from access.authorization import current_company
from access.services import lock_access, audit
from finance import journals
from finance.models import JournalOperation, JournalEntry
from finance.setup_services import _text, _date
from .cost_setup import _branch
from .models import CostOpening, CostOpeningLine
from .opening_review import review_opening


def _intent(actor, branch, key, reason, **content):
    try:
        key = uuid.UUID(str(key))
        if not key.int: raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise ValidationError('مفتاح طلب الافتتاح غير صالح.') from None
    reason = _text(reason, 300)
    try:
        raw = json.dumps(dict(company=str(current_company().pk), actor=str(actor), branch=str(branch),
                             reason=reason, **content), sort_keys=True, ensure_ascii=False, allow_nan=False)
    except (ValueError, TypeError):
        raise ValidationError('محتوى طلب الافتتاح غير صالح.') from None
    digest = hashlib.sha256(raw.encode()).hexdigest()
    previous = CostOpening.objects.filter(operation_key=key).first()
    if previous and previous.payload_digest != digest:
        raise ValidationError('مفتاح الطلب مستخدم بمحتوى مختلف.')
    return key, digest, reason, previous


def active_opening(branch_id):
    return CostOpening.objects.filter(branch_id=branch_id, reverses__isnull=True,
        correction__isnull=True).first()


def _journal(actor, row, period, original=None):
    if not row.total: return
    key = uuid.uuid5(row.operation_key, 'cost-opening-journal')
    if JournalOperation.objects.filter(operation_key=key).exists():
        raise ValidationError('مفتاح القيد التابع مستخدم.')
    if original:
        rows = [dict(account_id=line.account_id, debit=line.credit, credit=line.debit,
            description=line.description, account_snapshot=line.account_snapshot)
            for line in original.lines.order_by('position')]
    else:
        mapping = row.snapshot['snapshot']['accounts']
        rows = [dict(account_id=mapping[role]['id'], debit=row.total if side == 'debit' else Decimal(0),
            credit=row.total if side == 'credit' else Decimal(0), description='',
            account_snapshot={k: v for k, v in mapping[role].items() if k != 'id'})
            for role, side in (('inventory_asset', 'debit'), ('opening_offset', 'credit'))]
    entry = journals._publish(actor, branch_id=row.branch_id, period=period, entry_date=row.day,
        reference=str(row.pk), description=row.reason, debit=row.total, credit=row.total,
        rows=rows, cost_opening=row, reverses=original)
    request = journals._request(actor, 'cost_opening_posted', key, row.reason, cost_opening=row.pk)
    journals._record(actor, 'cost_opening_posted', request, entry=entry)


def _complete():
    journals._check_balance()
    with connection.cursor() as cursor:
        cursor.execute('SET CONSTRAINTS inventory_opening_complete IMMEDIATE')
        cursor.execute('SET CONSTRAINTS inventory_opening_complete DEFERRED')


@transaction.atomic
def post_opening(actor_id, *, branch_id, effective_on, snapshot, values, operation_key, reason):
    lock_access(); branch = _branch(actor_id, branch_id, writing=True)
    day = _date(effective_on)
    # Replays authorize before lookup but recover without revalidating obsolete source health.
    key, digest, reason, previous = _intent(actor_id, branch.pk, operation_key, reason,
        kind='opening', day=day.isoformat(), snapshot=snapshot, values=values)
    if previous: return previous
    if active_opening(branch.pk): raise ValidationError('الفرع يحمل افتتاح تكلفة نافذًا؛ صححه من مصدره أولًا.')
    result = review_opening(actor_id, branch_id=branch.pk, effective_on=day,
        snapshot=snapshot, values=values, reason=reason)['proposal']
    period = journals._open_period(day)
    row = CostOpening.objects.create(branch=branch, setup_id=snapshot['setup_id'], day=day,
        period=period, total=Decimal(result['total']), snapshot=result, operation_key=key,
        payload_digest=digest, reason=reason, created_by_id=actor_id)
    quantities = {line['variant_id']: line['on_hand'] for line in result['snapshot']['lines']}
    CostOpeningLine.objects.bulk_create([CostOpeningLine(opening=row, variant_id=line['variant_id'],
        quantity=quantities[line['variant_id']], value=Decimal(line['value']), zero_reason=line['zero_reason'])
        for line in result['values']])
    _journal(actor_id, row, period)
    audit(actor_id, 'inventory.cost_opening.posted', row.pk)
    _complete(); row.refresh_from_db()
    return row


@transaction.atomic
def reverse_opening(actor_id, *, branch_id, opening_id, effective_on, operation_key, reason):
    lock_access(); branch = _branch(actor_id, branch_id, writing=True)
    day = _date(effective_on)
    try: target = uuid.UUID(str(opening_id))
    except (ValueError, TypeError, AttributeError): raise ValidationError('مصدر الافتتاح غير صالح.') from None
    key, digest, reason, previous = _intent(actor_id, branch.pk, operation_key, reason,
        kind='correction', original=str(target), day=day.isoformat())
    if previous: return previous
    original = CostOpening.objects.filter(pk=target, branch=branch, reverses__isnull=True, correction__isnull=True).first()
    if original is None: raise ValidationError('افتتاح غير متاح أو سبق تصحيحه.')
    if day != timezone.localdate() or day < original.day:
        raise ValidationError('التصحيح بتاريخ اليوم ولا يسبق المصدر.')
    period = journals._open_period(day)
    row = CostOpening.objects.create(branch=branch, setup=original.setup, day=day, period=period,
        reverses=original, total=original.total, snapshot=original.snapshot, operation_key=key,
        payload_digest=digest, reason=reason, created_by_id=actor_id)
    CostOpeningLine.objects.bulk_create([CostOpeningLine(opening=row, variant_id=line.variant_id,
        quantity=line.quantity, value=line.value, zero_reason=line.zero_reason) for line in original.lines.all()])
    _journal(actor_id, row, period, JournalEntry.objects.get(cost_opening=original) if row.total else None)
    audit(actor_id, 'inventory.cost_opening.reversed', row.pk)
    _complete(); row.refresh_from_db()
    from .value_events import _retire
    _retire(row)
    return row
