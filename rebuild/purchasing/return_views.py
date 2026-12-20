import uuid
from decimal import Decimal, localcontext
from django import forms
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction, IntegrityError
from django.shortcuts import redirect
from django.views.decorators.http import require_http_methods, require_GET, require_POST
from access.authorization import allowed, current_company
from inventory.costing import CostError
from workspace.forms import StyledForm
from workspace.views import secured, page
from .return_amounts import allocate_purchase_return
from .returns import return_entry, record_purchase_return, return_detail, _access

SALT = 'purchasing.return-confirm.v1'


class ReturnForm(StyledForm):
    quantity = forms.IntegerField(label='الكمية المعادة بوحدة الاستلام', min_value=1, max_value=1000000)
    reference = forms.CharField(label='مرجع إشعار مرتجع المورد', max_length=100)
    reason = forms.CharField(label='سبب المرتجع', max_length=300)


class ConfirmForm(StyledForm):
    token = forms.CharField(widget=forms.HiddenInput, max_length=8000)
    confirmed = forms.BooleanField(label='راجعت الكمية والقيم وأعتمد المرتجع والرصيد المستحق')


class CorrectForm(StyledForm):
    reference = forms.CharField(label='مرجع تصحيح المرتجع', max_length=100)
    reason = forms.CharField(label='سبب التصحيح', max_length=300)
    operation_key = forms.UUIDField(widget=forms.HiddenInput)
    confirmed = forms.BooleanField(label='أعتمد إعادة كمية المرتجع وعكس أثره المالي بالقيم المحفوظة')


@require_http_methods(['GET', 'POST'])
@secured()
def prepare(request, branch_id, line_id):
    form = ReturnForm(request.POST if request.method == 'POST' else None)
    review = None; confirmation = None
    with transaction.atomic():
        data = return_entry(request.user.pk, branch_id=branch_id, line_id=line_id)
        if request.method == 'POST' and form.is_valid():
            try:
                line = data['line']; quantity = form.cleaned_data['quantity']
                previous = line.quantity-data['remaining_quantity']
                values = allocate_purchase_return(source_quantity=line.quantity, quantity=quantity,
                    previously_returned=previous, vat_basis=line.vat_basis, original_amounts={
                        k: format(getattr(line, k), '.2f') for k in ('subtotal', 'tax_amount', 'payable', 'acquisition', 'recoverable_vat')})
                with localcontext() as context:
                    context.prec = 60
                    net = line.invoice.total-data['settlement']['paid']-data['settlement']['returned']+data['settlement']['refunded']-Decimal(values['payable'])
                review = values | dict(outstanding=max(net, Decimal('0.00')), supplier_receivable=max(net.copy_negate(), Decimal('0.00')))
                state = dict(quantity=previous, paid=format(data['settlement']['paid'], '.2f'), returned=format(data['settlement']['returned'], '.2f'),refunded=format(data['settlement']['refunded'],'.2f'))
                token = signing.dumps(dict(actor=str(request.user.pk), company=str(current_company().pk), branch=str(branch_id),
                    line=str(line_id), expected_state=state, operation_key=str(uuid.uuid4()), **form.cleaned_data), salt=SALT)
                confirmation = ConfirmForm(initial=dict(token=token))
            except CostError:
                form.add_error('quantity', 'الكمية تتجاوز المتبقي من بند الاستلام.')
    return page(request, 'purchasing/return_form.html', title='مرتجع شراء', active_page='purchases',
        branch_id=branch_id, form=form, review=review, confirmation=confirmation, **data,
        status=422 if form.errors else 200)


@require_POST
@secured()
def confirm(request, branch_id, line_id):
    form = ConfirmForm(request.POST)
    try:
        with transaction.atomic():
            _access(request.user.pk, branch_id)
            if not form.is_valid(): raise ValidationError('تأكيد المراجعة مطلوب.')
            try: data = signing.loads(form.cleaned_data['token'], salt=SALT, max_age=900)
            except signing.BadSignature: raise ValidationError('انتهت المراجعة؛ أعد مراجعة المرتجع.') from None
            if not isinstance(data, dict) or any(data.get(k) != v for k,v in dict(actor=str(request.user.pk),
                company=str(current_company().pk), branch=str(branch_id), line=str(line_id)).items()):
                raise PermissionDenied
            row = record_purchase_return(request.user.pk, branch_id=branch_id, line_id=line_id,
                **{k:data[k] for k in ('quantity', 'reference', 'reason', 'operation_key', 'expected_state')})
        return redirect('purchase-return-receipt', branch_id=branch_id, return_id=row.pk)
    except ValidationError as exc: error = ' '.join(exc.messages)
    except (IntegrityError, KeyError): error = 'تعذر اعتماد المرتجع؛ راجع الكمية المتاحة والتكلفة الأصلية والفترة والمرجع.'
    return page(request, 'purchasing/return_error.html', title='تعذر اعتماد المرتجع', active_page='purchases',
        branch_id=branch_id, line_id=line_id, error=error, status=422)


def _receipt(request, branch_id, return_id, form=None, status=200):
    data = return_detail(request.user.pk, branch_id=branch_id, return_id=return_id)
    row = data['receipt']
    can_correct = not row.reverses_id and not data['corrected'] and all(allowed(request.user.pk, name, [branch_id])
        for name in ('supplier_return.reverse', 'stock.reverse', 'ledger.post'))
    if form is None and can_correct: form = CorrectForm(initial=dict(operation_key=uuid.uuid4()))
    return page(request, 'purchasing/return_receipt.html', title='سند مرتجع شراء', active_page='purchases',
        branch_id=branch_id, correction_form=form if can_correct else None, **data, status=status)


@require_GET
@secured()
def receipt(request, branch_id, return_id):
    return _receipt(request, branch_id, return_id)


@require_POST
@secured()
def correct(request, branch_id, return_id):
    with transaction.atomic():
        _access(request.user.pk, branch_id, correction=True)
        data = return_detail(request.user.pk, branch_id=branch_id, return_id=return_id)
        row = data['receipt']; form = CorrectForm(request.POST)
        if form.is_valid():
            try:
                result = record_purchase_return(request.user.pk, branch_id=branch_id, line_id=row.original_line_id,
                    quantity=row.quantity, correction_id=row.pk,
                    **{k:form.cleaned_data[k] for k in ('reference', 'reason', 'operation_key')})
            except ValidationError as exc: form.add_error(None, exc)
            except IntegrityError: form.add_error(None, 'تعذر التصحيح؛ راجع الفترة والحسابات وصحح المرتجعات الأحدث للبند أولًا.')
            else: return redirect('purchase-return-receipt', branch_id=branch_id, return_id=result.pk)
    return _receipt(request, branch_id, return_id, form=form, status=422)
