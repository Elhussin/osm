import uuid
from django import forms
from django.core.exceptions import PermissionDenied, ValidationError
from django.core import signing
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_http_methods
from access.models import Branch
from access.authorization import allowed, visible_branches, authorization_state
from access.policy import permits, ResourceScope
from workspace.forms import StyledForm
from workspace.views import secured, page, listing
from .models import StockBalance, StockPosition, StockOperation, CostPool, CostCount, CostEpoch, CountRequest
from .valued_adapters import is_branch_valued
from .count_approval import request_count, approve_count, requests_for, _request_scope
from .physical_count_approval import request_physical_count
from finance.models import Account
from .tracking import PLAIN_KINDS
from .operations import post_operation, reverse_operation, operations_for
from .reservation_views import attempt


class OperationForm(StyledForm):
    quantity = forms.IntegerField(label="الكمية", min_value=0, max_value=1000000)
    destination_id = forms.ModelChoiceField(label="الفرع الوجهة", queryset=Branch.objects.none(), required=False)
    reference = forms.CharField(label="المرجع (اختياري)", max_length=100, required=False)
    reason = forms.CharField(label="سبب العملية", max_length=300)
    expected_version = forms.IntegerField(widget=forms.HiddenInput, min_value=1)
    operation_key = forms.UUIDField(widget=forms.HiddenInput)
    expected_destination_version = forms.IntegerField(widget=forms.HiddenInput, min_value=1, required=False)
    expected_destination_position_version = forms.IntegerField(widget=forms.HiddenInput, min_value=1, required=False)
    expected_position_version = forms.IntegerField(widget=forms.HiddenInput, min_value=1, required=False)
    transfer_review = forms.CharField(widget=forms.HiddenInput, required=False)
    expected_pool_version = forms.IntegerField(widget=forms.HiddenInput, min_value=1, required=False)
    variance_account_id = forms.ModelChoiceField(label='حساب فروقات الجرد', queryset=Account.objects.none(), required=False)
    gain_value = forms.CharField(label='قيمة اقتناء الزيادة الإجمالية (ريال)', max_length=24, required=False)
    gain_reason = forms.CharField(label='شرح قيمة اقتناء الزيادة، حتى إذا كانت صفرًا', max_length=300, required=False)

    def __init__(self, *args, actor_id, balance, kind, position=None, **kwargs):
        super().__init__(*args, **kwargs)
        if position:
            self.fields['expected_position_version'].required = True
            if position.serial:
                self.fields['quantity'].validators.append(MaxValueValidator(1))
                self.fields['quantity'].widget.attrs['max'] = 1
        else:
            del self.fields['expected_position_version']
        valued_count = kind == 'count' and is_branch_valued(balance.branch_id)
        if valued_count:
            for permission in ('cost.read', 'ledger.read'):
                if not allowed(actor_id, permission, [balance.branch_id]):
                    raise PermissionDenied
            self.fields['variance_account_id'].queryset = Account.objects.filter(active=True, is_group=False, kind__in=['expense', 'revenue']).order_by('code')
            self.fields['variance_account_id'].label_from_instance = lambda account: f'{account.code} — {account.name}'
        else:
            for field in ('expected_pool_version', 'variance_account_id', 'gain_value', 'gain_reason'):
                del self.fields[field]
        if kind == "transfer":
            self.fields["quantity"].min_value = 1
            self.fields["quantity"].validators.append(MinValueValidator(1))
            self.fields["quantity"].widget.attrs["min"] = 1
            self.fields["quantity"].label = "الكمية المحولة"
            self.fields["destination_id"].required = True
            self.fields["destination_id"].queryset = visible_branches(actor_id, "stock.transfer").exclude(pk=balance.branch_id)
            self.fields['destination_id'].label_from_instance = lambda branch: f'{branch.code} — {branch.name}'
        else:
            self.fields["quantity"].label = "الكمية الفعلية المعدودة"
            del self.fields["destination_id"]
            del self.fields['expected_destination_version']
            del self.fields['expected_destination_position_version']
            del self.fields['transfer_review']
        self.fields["quantity"].widget.attrs["aria-label"] = self.fields["quantity"].label


class ReversalForm(StyledForm):
    reason = forms.CharField(label="سبب العكس", max_length=300)
    operation_key = forms.UUIDField(widget=forms.HiddenInput)
    expected_source_version = forms.IntegerField(widget=forms.HiddenInput, min_value=1, required=False)
    expected_destination_version = forms.IntegerField(widget=forms.HiddenInput, min_value=1, required=False)
    expected_pool_version = forms.IntegerField(widget=forms.HiddenInput, min_value=1, required=False)
    expected_position_version = forms.IntegerField(widget=forms.HiddenInput, min_value=1, required=False)
    expected_destination_position_version = forms.IntegerField(widget=forms.HiddenInput, min_value=1, required=False)


class ApprovalForm(StyledForm):
    confirm = forms.BooleanField(label='راجعت العدّ والقيمة والإصدارات وأعتمد هذا الطلب')


def balances_for(actor_id):
    return StockBalance.objects.filter(branch__in=visible_branches(actor_id, "stock.read"), variant__product__kind__in=PLAIN_KINDS).select_related("branch", "variant__product")


@require_http_methods(["GET"])
@secured("catalog.read")
def operation_list(request):
    state = authorization_state(request.user.pk)
    if state is None:
        raise PermissionDenied
    principal, context, grants = state
    request_access = _request_scope(state)
    readable = [branch for branch in context.active_branches if permits(principal, context, 'stock.read',
        ResourceScope(context.company_id, frozenset([branch])), grants)]
    if not readable:
        raise PermissionDenied
    rows = StockBalance.objects.filter(branch_id__in=readable, variant__product__kind__in=PLAIN_KINDS).select_related('branch', 'variant__product').order_by("branch__name", "variant__sku")
    search = request.GET.get("q", "")[:100].strip()
    if search:
        rows = rows.filter(Q(variant__sku__icontains=search) | Q(variant__barcode__icontains=search) | Q(variant__product__name__icontains=search))
    result = listing(request, rows)
    page_balances = list(result['page_obj'])
    valued_branches = set(CostEpoch.objects.filter(opening__branch_id__in={b.branch_id for b in page_balances},
        opening__correction__isnull=True, sealed=True).values_list('opening__branch_id', flat=True))
    for balance in page_balances:
        resource = ResourceScope(context.company_id, frozenset([str(balance.branch_id)]))
        balance.can_transfer = permits(principal, context, "stock.transfer", resource, grants)
        balance.can_count = permits(principal, context, "stock.count", resource, grants)
        if balance.branch_id in valued_branches:
            balance.can_count = balance.can_count and all(permits(principal, context, permission, resource, grants)
                for permission in ('cost.read', 'ledger.read'))
    documents = StockOperation.objects.filter(source_id__in=readable).filter(Q(destination__isnull=True) | Q(destination_id__in=readable)).select_related("source", "destination").order_by("-created_at", "id")[:20]
    count_requests = CountRequest.objects.filter(request_access).select_related('branch').order_by('-created_at')[:20]
    return page(request, "inventory/operations.html", title="التحويل والجرد", active_page="inventory", documents=documents, count_requests=count_requests, **result)


@require_http_methods(["GET", "POST"])
@secured("catalog.read")
def operation_new(request, balance_id, kind, position=None):
    if kind not in {"transfer", "count"}:
        from django.http import Http404
        raise Http404
    rows = balances_for(request.user.pk) if position is None else StockBalance.objects.filter(
        branch__in=visible_branches(request.user.pk, 'stock.read'), branch_id=position.branch_id, variant_id=position.variant_id).select_related('branch', 'variant__product')
    balance = get_object_or_404(rows, pk=balance_id)
    if not allowed(request.user.pk, "stock.transfer" if kind == "transfer" else "stock.count", [balance.branch_id]):
        raise PermissionDenied
    pool = CostPool.objects.only('version').filter(balance=balance, epoch__opening__correction__isnull=True, epoch__sealed=True).first() if kind == 'count' else None
    form = OperationForm(request.POST if request.method == "POST" else None, actor_id=request.user.pk, balance=balance, kind=kind, position=position,
        initial={"expected_version": balance.version, "expected_position_version": position.version if position else None, "expected_pool_version": pool.version if pool else None, "operation_key": uuid.uuid4()})
    transfer_review = None
    valued_count = kind == 'count' and is_branch_valued(balance.branch_id)
    if request.method == "POST" and form.is_valid():
        values = dict(form.cleaned_data)
        if position:
            values['position_id'] = position.pk
        destination = values.pop("destination_id", None)
        token = values.pop('transfer_review', '')
        if valued_count:
            account = values.pop('variance_account_id', None)
            values['variance_account_id'] = account.pk if account else None
            values['gain_value'] = values['gain_value'] or None
            values['expected_balance_version'] = values.pop('expected_version')
            values['counted_quantity'] = values.pop('quantity')
            count_request = attempt(form, lambda: request_count(request.user.pk, branch_id=balance.branch_id,
                variant_id=balance.variant_id, **values))
            if count_request:
                return redirect('stock-count-request', request_id=count_request.pk)
            document = None
        elif kind == 'transfer' and destination and (is_branch_valued(balance.branch_id) or is_branch_valued(destination.pk)):
            # A separate confirmation POST carries the version actually shown
            # during review. Never fill it from the current balance at posting.
            if not allowed(request.user.pk, 'stock.read', [destination.pk]):
                raise PermissionDenied
            review_values = {k: str(v) for k, v in values.items() if k not in ('expected_destination_version', 'expected_destination_position_version')}
            review_values.update(actor=str(request.user.pk), balance=str(balance.pk), destination=str(destination.pk))
            if not token:
                target = StockBalance.objects.filter(branch=destination, variant_id=balance.variant_id).first()
                if target is None:
                    form.add_error(None, 'يلزم تأسيس تغطية تكلفة معلومة ورصيد للوجهة قبل التحويل.')
                else:
                    target_position = StockPosition.objects.filter(branch=destination, variant_id=balance.variant_id, lot_id=position.lot_id).only('version').first() if position and position.lot_id else None
                    target_position_version = target_position.version if target_position else None
                    transfer_review = dict(source_version=values['expected_version'], destination_version=target.version,
                                           quantity=values['quantity'], destination=destination.name)
                    signed = signing.dumps(review_values | {'destination_version': target.version, 'destination_position_version': target_position_version}, salt='stock-transfer-review')
                    data = request.POST.copy()
                    data['expected_destination_version'] = str(target.version)
                    data['expected_destination_position_version'] = str(target_position_version) if target_position_version else ''
                    data['transfer_review'] = signed
                    form = OperationForm(data, actor_id=request.user.pk, balance=balance, kind=kind, position=position)
                document = None
            else:
                def post_reviewed():
                    try:
                        reviewed = signing.loads(token, salt='stock-transfer-review', max_age=900)
                    except signing.BadSignature:
                        raise ValidationError('انتهت مراجعة التحويل أو تغيرت؛ أعد فتح العملية.') from None
                    if reviewed != review_values | {'destination_version': values['expected_destination_version'], 'destination_position_version': values['expected_destination_position_version']}:
                        raise ValidationError('تغيرت مدخلات التحويل بعد المراجعة؛ أعد فتح العملية.')
                    return post_operation(request.user.pk, source_balance_id=balance.pk, kind=kind,
                        destination_id=destination.pk, **values)
                document = attempt(form, post_reviewed)
        elif kind == 'count':
            row = attempt(form, lambda: request_physical_count(request.user.pk, source_balance_id=balance.pk, **values))
            if row:
                return redirect('stock-count-request', request_id=row.pk)
            document = None
        else:
            document = attempt(form, lambda: post_operation(request.user.pk, source_balance_id=balance.pk, kind=kind,
                destination_id=destination.pk if destination else None, **values))
        if document:
            return redirect("stock-operation", operation_id=document.pk)
    return page(request, "inventory/operation_form.html", title="تحويل مخزون" if kind == "transfer" else "جرد مخزون",
        active_page="inventory", balance=balance, kind=kind, form=form, position=position, valued_count=valued_count, transfer_review=transfer_review,
        status=422 if form.errors else 200)


@require_http_methods(['GET', 'POST'])
@secured('catalog.read')
def count_request_detail(request, request_id):
    row = get_object_or_404(requests_for(request.user.pk), pk=request_id)
    permissions = ('stock.count', 'cost.read', 'ledger.read') if row.intent['kind'] in ('count_cost', 'reverse_count_cost') else ('stock.count',)
    for permission in permissions:
        if not allowed(request.user.pk, permission, [row.branch_id]):
            raise PermissionDenied
    form = ApprovalForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        document = attempt(form, lambda: approve_count(request.user.pk, request_id=row.pk))
        if document:
            return redirect('stock-operation', operation_id=document.pk)
    posted = row.stock_posting if hasattr(row, 'stock_posting') else None
    tracking = posted.variant_snapshot.get('tracking', {}) if posted else {}
    identity_id = row.intent.get('position_id') or (row.review_snapshot.get('position') or {}).get('id')
    if not posted and identity_id:
        identity = StockPosition.objects.filter(pk=identity_id, branch_id=row.branch_id).select_related('lot').first()
        if identity:
            tracking = {'lot': identity.lot.code, 'expires_on': identity.lot.expires_on.isoformat()} if identity.lot_id else {'serial': identity.serial}
    if not posted and row.intent['kind'] == 'reverse_physical_count':
        original = operations_for(request.user.pk).filter(pk=row.intent['operation_id'], source_id=row.branch_id, kind='count').first()
        if original:
            tracking = original.variant_snapshot.get('tracking', {})
    return page(request, 'inventory/count_request.html', title='مراجعة طلب الجرد', active_page='inventory',
        count_request=row, review=row.review_snapshot, posted=posted, form=form, tracking=tracking,
        can_approve=(row.created_by_id != request.user.pk or row.review_snapshot['quantity_delta'] == 0) and
            allowed(request.user.pk, 'stock.reverse' if row.intent['kind'].startswith('reverse_') else 'stock.count', [row.branch_id]),
        status=422 if form.errors else 200)


@require_http_methods(["GET", "POST"])
@secured("catalog.read")
def operation_detail(request, operation_id):
    document = get_object_or_404(operations_for(request.user.pk).select_related("source", "destination", "reversal", "reverses"), pk=operation_id)
    branches = [document.source_id] + ([document.destination_id] if document.destination_id else [])
    valued_count = CostCount.objects.filter(stock_operation=document).exists()
    can_reverse = document.kind != "reversal" and not hasattr(document, "reversal") and allowed(request.user.pk, 'stock.count' if document.kind == 'count' else 'stock.reverse', branches)
    balances = {str(b.branch_id): b for b in StockBalance.objects.filter(branch_id__in=branches, variant_id=document.variant_id).select_related('branch')}
    pool = CostPool.objects.only('version').filter(balance=balances.get(str(document.source_id)), epoch__opening__correction__isnull=True).first() if valued_count else None
    source_position = destination_position = None
    if document.position_id:
        identity = StockPosition.objects.filter(pk=document.position_id, branch_id__in=branches).only('lot_id').first()
        if identity:
            positions = StockPosition.objects.filter(variant_id=document.variant_id, branch_id__in=branches)
            positions = positions.filter(lot_id=identity.lot_id) if identity.lot_id else positions.filter(pk=identity.pk)
            by_branch = {row.branch_id: row for row in positions.only('version', 'branch_id')}
            source_position = by_branch.get(document.source_id)
            destination_position = by_branch.get(document.destination_id)
    form = ReversalForm(request.POST if request.method == "POST" else None, initial={"operation_key": uuid.uuid4(),
        'expected_source_version': balances[str(document.source_id)].version,
        'expected_destination_version': balances[str(document.destination_id)].version if document.destination_id else None,
        'expected_pool_version': pool.version if pool else None,
        'expected_position_version': source_position.version if source_position else None,
        'expected_destination_position_version': destination_position.version if destination_position else None})
    if request.method == "POST" and form.is_valid():
        if valued_count:
            values = dict(form.cleaned_data)
            values['expected_balance_version'] = values.pop('expected_source_version')
            values.pop('expected_destination_version')
            values.pop('expected_destination_position_version')
            row = attempt(form, lambda: request_count(request.user.pk, reverse=True, branch_id=document.source_id,
                operation_id=document.pk, **values))
            if row:
                return redirect('stock-count-request', request_id=row.pk)
            reversal = None
        elif document.kind == 'count':
            values = dict(form.cleaned_data)
            values.pop('expected_destination_version')
            values.pop('expected_destination_position_version')
            values.pop('expected_pool_version')
            row = attempt(form, lambda: request_physical_count(request.user.pk, operation_id=document.pk, **values))
            if row:
                return redirect('stock-count-request', request_id=row.pk)
            reversal = None
        else:
            reversal = attempt(form, lambda: reverse_operation(request.user.pk, operation_id=document.pk, **form.cleaned_data))
        if reversal:
            return redirect("stock-operation", operation_id=reversal.pk)
    return page(request, "inventory/operation.html", title=document.get_kind_display(), active_page="inventory", document=document,
        movements=document.movements.select_related("branch").order_by("branch__name"), can_reverse=can_reverse, form=form,
        reversal_balances=balances.values(), status=422 if form.errors else 200)
