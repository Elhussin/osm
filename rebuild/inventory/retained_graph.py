"""Readonly diagnostics only: never publishes sequence, progress or authority."""
from collections import Counter, defaultdict
from decimal import localcontext
import hashlib
import json
import re

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction, DatabaseError
from access.authorization import current_company, require
from access.services import lock_access
from .cost_book import _epoch_detail, _uuid
from .cost_setup import _branch
from .models import CostEpoch, CostOpening, CostPool, CostValueEvent, CostValueLine

SOURCE_FIELDS = ('source_id', 'empty_source_id', 'delivery_id', 'reservation_event_id',
                 'sale_return_id', 'transfer_id', 'cost_count_id', 'purchase_id')
SUPPORTED = {'source', 'reservation_event', 'purchase'}


def _family(event):
    fields = [name[:-3] for name in SOURCE_FIELDS if event.get(name) is not None]
    if len(fields) != 1:
        return 'invalid'
    if event.get('order_event_id') is not None or event.get('order_hold_id') is not None:
        return 'order_reservation'
    return fields[0]


def dependency_graph(events, lines, pools, opening_id):
    """Validate a partial order. Never infer or return a total historical sequence."""
    nodes = {row['id']: row for row in events}
    pool_map = {row['id']: row for row in pools}
    line_map = {row['id']: row for row in lines}
    roots = [row['id'] for row in events if row.get('source_id') == opening_id and row.get('reverses_id') is None]
    if len(nodes) != len(events) or len(line_map) != len(lines) or len(roots) != 1:
        return None
    root = roots[0]
    parents = {node: set() for node in nodes}
    counts = Counter()
    by_pool = defaultdict(list)
    for row in events:
        if not row['sealed'] or _family(row) == 'invalid':
            return None
        if row['id'] != root:
            parents[row['id']].add(root)
        if row.get('reverses_id') is not None:
            parents[row['id']].add(row['reverses_id'])
    for row in lines:
        if row['pool_id'] not in pool_map or row['event_id'] not in nodes:
            return None
        counts[row['event_id']] += 1
        by_pool[row['pool_id']].append(row)
        if row.get('reverses_id') is not None:
            original = line_map.get(row['reverses_id'])
            if original is None or original['pool_id'] != row['pool_id']:
                return None
            parents[row['event_id']].add(original['event_id'])
    if any(not counts[node] for node in nodes) or set(by_pool) != set(pool_map):
        return None
    for pool_id, rows in by_pool.items():
        state, previous = (0, 0, 0), None
        for row in sorted(rows, key=lambda item: item['before_version']):
            before = (row['before_quantity'], row['before_value'], row['before_version'])
            after = (row['after_quantity'], row['after_value'], row['after_version'])
            if before != state or after[2] != before[2] + 1 or min(after[:2]) < 0 or (after[0] == 0 and after[1] != 0):
                return None
            if previous is not None:
                parents[row['event_id']].add(previous)
            state, previous = after, row['event_id']
        pool = pool_map[pool_id]
        if state != (pool['quantity'], pool['value'], pool['version']) or not 0 <= pool['reserved'] <= pool['quantity']:
            return None
    children = defaultdict(set)
    for node, dependencies in parents.items():
        if node in dependencies or not dependencies <= nodes.keys():
            return None
        for parent in dependencies:
            children[parent].add(node)
    degree = {node: len(dependencies) for node, dependencies in parents.items()}
    ready = {node for node, value in degree.items() if value == 0}
    visited, independent = 0, 0
    while ready:
        independent += int(len(ready) > 1)
        next_ready = set()
        for node in ready:
            visited += 1
            for child in children[node]:
                degree[child] -= 1
                if degree[child] == 0:
                    next_ready.add(child)
        ready = next_ready
    if visited != len(nodes):
        return None
    return dict(event_nodes=visited, dependency_edges=sum(map(len, parents.values())), independent_frontiers=independent)


@transaction.atomic
def inspect_retained_cost_graph(actor_id, *, branch_id, epoch_id, expected_fingerprint=None, event_budget=2000):
    lock_access()
    branch = _branch(actor_id, branch_id)
    if type(event_budget) is not int or not 1 <= event_budget <= 2000:
        raise ValidationError('ميزانية القراءة عدد صحيح بين1 و2000، ولا ترفع حدود الدفتر.')
    if expected_fingerprint is not None and (not isinstance(expected_fingerprint, str) or
                                            re.fullmatch('[0-9a-f]{64}', expected_fingerprint) is None):
        raise ValidationError('بصمة المراجعة غير صالحة.')
    epoch = CostEpoch.objects.filter(pk=_uuid(epoch_id), opening__branch_id=branch.pk).select_related('opening__correction').first()
    if epoch is None:
        raise PermissionDenied
    query_events = CostValueEvent.objects.filter(epoch=epoch)
    query_lines = CostValueLine.objects.filter(event__epoch=epoch)
    query_pools = CostPool.objects.filter(epoch=epoch)
    sizes = dict(events=query_events.count(), lines=query_lines.count(), pools=query_pools.count())
    result = dict(status='incomplete', reason=None, counts=sizes, fingerprint=None,
                  can_publish=False, global_order_assigned=False, source_families={})
    if sizes['events'] > event_budget or sizes['lines'] > 80000 or sizes['pools'] > 500:
        return result | dict(reason='read_budget_exceeded')
    events = list(query_events.order_by('pk').values())
    lines = list(query_lines.order_by('pk').values())
    pools = list(query_pools.order_by('pk').values())
    source_ids = {row['source_id'] for row in events if row['source_id'] is not None}
    openings = list(CostOpening.objects.filter(pk__in=source_ids).order_by('pk').values('id', 'sealed'))
    # inventory_assert_opening can seal an unfinished header. Never invoke it
    # (directly or through current-book validation) for an unsealed source.
    if {row['id'] for row in openings} != source_ids or not all(row['sealed'] for row in openings):
        return result | dict(status='invalid', reason='opening_source_missing_or_unsealed')
    active = not hasattr(epoch.opening, 'correction')
    manifest = dict(company=str(current_company().pk), actor=str(actor_id), branch=str(branch.pk), epoch=str(epoch.pk),
                    opening=str(epoch.opening_id), sealed=epoch.sealed, active=active, openings=openings,
                    events=events, lines=lines, pools=pools)
    purchase_ids = {row['purchase_id'] for row in events if row['purchase_id'] is not None}
    purchase_status, purchase_reason = None, None
    if purchase_ids:
        require(actor_id, 'purchase.read', [branch.pk])
        require(actor_id, 'supplier.read')
        from purchasing.history import collect_purchase_evidence
        packet, purchase_status, purchase_reason = collect_purchase_evidence(epoch, purchase_ids)
        manifest['purchase_history'] = packet
    result['fingerprint'] = hashlib.sha256(json.dumps(manifest, cls=DjangoJSONEncoder, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    if expected_fingerprint is not None and expected_fingerprint != result['fingerprint']:
        raise ValidationError('تغيرت لقطة المصادر؛ أعد المراجعة دون استخدام بصمة قديمة.')
    graph = dependency_graph(events, lines, pools, epoch.opening_id)
    if graph is None or not epoch.sealed:
        return result | dict(status='invalid', reason='source_dependency_graph_invalid')
    result.update(graph=graph, active=active, source_families=dict(Counter(_family(row) for row in events)))
    if purchase_status is not None:
        result['purchase_history'] = purchase_status
        if purchase_status != 'consistent_readonly':
            return result | dict(status=purchase_status, reason=purchase_reason)
    if set(result['source_families']) - SUPPORTED:
        return result | dict(reason='source_family_not_yet_verified')
    try:
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute('SELECT inventory_assert_opening(source_id) FROM inventory_costvalueevent '
                           'WHERE epoch_id=%s AND source_id IS NOT NULL', [epoch.pk])
            cursor.fetchall()
            if purchase_ids:
                cursor.execute('SELECT purchasing_assert_posted_source(purchase_id,false) FROM inventory_costvalueevent '
                               'WHERE epoch_id=%s AND purchase_id IS NOT NULL', [epoch.pk])
                cursor.fetchall()
                cursor.execute('SELECT purchasing_assert_purchase(purchase_id) FROM inventory_costvalueevent '
                               'WHERE epoch_id=%s AND purchase_id IS NOT NULL', [epoch.pk])
                cursor.fetchall()
                cursor.execute('SELECT purchasing_assert_purchase_journal(id) FROM finance_journalentry '
                               'WHERE purchase_id IN (SELECT purchase_id FROM inventory_costvalueevent '
                               'WHERE epoch_id=%s AND purchase_id IS NOT NULL)', [epoch.pk])
                cursor.fetchall()
            cursor.execute('SELECT inventory_assert_reservation_history(id) FROM inventory_costvalueevent '
                           'WHERE epoch_id=%s AND reservation_event_id IS NOT NULL', [epoch.pk])
            cursor.fetchall()
            if active:
                cursor.execute('SELECT inventory_assert_current_book(%s,NULL,NULL)', [epoch.pk])
                cursor.fetchall()
            with localcontext() as context:
                context.prec = 40
                book = _epoch_detail(branch.pk, epoch.pk)
    except DatabaseError as exc:
        code = getattr(exc.__cause__, 'sqlstate', None)
        if code in {'42501', '42883'}:
            return result | dict(reason='native_verification_unavailable')
        if code == '23514':
            return result | dict(status='invalid', reason='native_source_rejected')
        raise
    if not all(book[key] for key in ('source_match', 'pool_match', 'ledger_match')):
        return result | dict(status='invalid', reason='source_reconciliation_mismatch')
    return result | dict(status='consistent_readonly', reason=None)
