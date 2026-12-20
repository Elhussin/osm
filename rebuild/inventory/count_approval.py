"""Two-person, immutable count requests. Approval and posting commit together.

The command is stored, including reviewed versions and acquisition inputs. No
caller may nominate an approver: the authenticated posting actor is the approver.
"""
import json
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from access.authorization import authorization_state
from access.policy import permits, ResourceScope
from access.services import lock_access, audit
from .cost_book import _uuid
from .count_cost import _scope
from .empty_coverage import _canonical
from .models import CountRequest


def canonical_command(kind, values):
    # This is storage canonicalization, not input validation. The kernels retain
    # their strict validation of quantities, money and versions.
    import inspect
    from .count_posting import prepare_count, prepare_count_reversal
    prepare = prepare_count_reversal if kind == 'reverse_count_cost' else prepare_count
    bound = inspect.signature(prepare).bind(None, **values)
    bound.apply_defaults()
    normalized = dict(bound.arguments)
    normalized.pop('actor_id')
    for field in ('reason', 'reference', 'gain_reason'):
        if isinstance(normalized.get(field), str):
            normalized[field] = normalized[field].strip()
    return json.loads(json.dumps(dict(kind=kind, **normalized), default=str))


def reviewed_snapshot(plan, account):
    from finance.setup_services import account_snapshot
    result = json.loads(json.dumps(plan, default=str))
    result.pop('actor_id', None)
    if account:
        result['variance_account'] = account_snapshot(account) | {'id': str(account.pk)}
    return result


def _request_scope(state, *, approval=False):
    """Pure queryset predicate from a freshly resolved server-side policy state."""
    if state is None:
        raise PermissionDenied
    principal, context, grants = state
    if not permits(principal, context, 'catalog.read', ResourceScope(context.company_id, frozenset()), grants):
        raise PermissionDenied
    physical, financial, reverse_physical, reverse_financial = [], [], [], []
    for branch in sorted(context.active_branches):
        scope = ResourceScope(context.company_id, frozenset([branch]))
        if not all(permits(principal, context, action, scope, grants) for action in ('stock.read', 'stock.count')):
            continue
        physical.append(branch)
        has_cost = all(permits(principal, context, action, scope, grants) for action in ('cost.read', 'ledger.read'))
        if has_cost:
            financial.append(branch)
        if not approval or permits(principal, context, 'stock.reverse', scope, grants):
            reverse_physical.append(branch)
            if has_cost:
                reverse_financial.append(branch)
    return (
        Q(intent__kind='physical_count', branch__in=physical) |
        Q(intent__kind='reverse_physical_count', branch__in=reverse_physical) |
        Q(intent__kind='count_cost', branch__in=financial) |
        Q(intent__kind='reverse_count_cost', branch__in=reverse_financial))


def requests_for(actor, *, approval=False):
    """Apply all applicable permissions before selecting private snapshots."""
    return CountRequest.objects.filter(_request_scope(authorization_state(actor), approval=approval))


@transaction.atomic
def request_count(actor_id, *, reverse=False, **values):
    lock_access()
    branch = _scope(actor_id, values.get('branch_id'), confidential=True,
                    action='stock.count')
    from .count_posting import _intent
    key = _uuid(values.get('operation_key'))
    kind = 'reverse_count_cost' if reverse else 'count_cost'
    intent = canonical_command(kind, values)
    request = _intent(actor_id, key, values.get('reason'), values.get('reference', ''), intent)
    old = CountRequest.objects.filter(operation_key=key, branch_id=branch).first()
    if old:
        if old.created_by_id != actor_id or old.payload_digest != request[1]:
            raise ValidationError('مفتاح طلب الجرد مستخدم بنية مختلفة.')
        return old
    # Validate the complete command without changing stock. Revalidated under
    # the access fence at approval; a changed balance never gets a fresh version.
    if not reverse:
        from .count_posting import prepare_count
        plan, account = prepare_count(actor_id, **values)
    else:
        from .count_posting import prepare_count_reversal
        plan, original = prepare_count_reversal(actor_id, **values)
        account = original.variance_account
    result = CountRequest.objects.create(branch_id=branch, intent=intent,
        operation_key=key, payload_digest=request[1], created_by_id=actor_id,
        review_snapshot=reviewed_snapshot(plan, account))
    audit(actor_id, 'inventory.count.requested', result.pk)
    return result


def authorize_request(actor, branch, request_id, kind, values):
    """Called after current posting authority, before any posting or replay."""
    if request_id is None:
        raise ValidationError('يلزم طلب جرد محفوظ واعتماد موظف مخوّل آخر قبل الترحيل.')
    request = CountRequest.objects.filter(pk=_uuid(request_id), branch_id=branch).first()
    if request is None:
        raise PermissionDenied
    variance = request.review_snapshot['quantity_delta'] != 0 or request.review_snapshot['pool']['value_delta_cents'] != 0
    if request.created_by_id == actor and variance:
        raise PermissionDenied('لا يمكن اعتماد الجرد الذي سجلته؛ يلزم موظف آخر مخوّل.')
    _scope(request.created_by_id, branch, confidential=True,
           action='stock.count')
    if request.intent != canonical_command(kind, values):
        raise ValidationError('تغير طلب الجرد أو إصداراته أو مدخلات التكلفة؛ يلزم طلب جديد.')
    return request


@transaction.atomic
def approve_count(actor_id, *, request_id):
    lock_access()
    request = requests_for(actor_id, approval=True).filter(pk=_uuid(request_id)).first()
    if request is None:
        raise PermissionDenied
    values = dict(request.intent)
    kind = values.pop('kind')
    if kind in ('physical_count', 'reverse_physical_count'):
        from .operations import post_operation, reverse_operation
        values.pop('branch_id')
        if kind == 'physical_count':
            return post_operation(actor_id, kind='count', request_id=request.pk, **values)
        return reverse_operation(actor_id, request_id=request.pk, **values)
    from .count_posting import post_count_cost, reverse_count_cost
    post = reverse_count_cost if kind == 'reverse_count_cost' else post_count_cost
    return post(actor_id, request_id=request.pk, **values)
