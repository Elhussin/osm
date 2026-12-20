import uuid
from django import forms
from django.core import signing
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import transaction,IntegrityError
from django.shortcuts import redirect
from django.views.decorators.http import require_GET,require_POST
from access.authorization import allowed,current_company
from workspace.forms import StyledForm
from workspace.views import secured,page
from .payments import _start,record_supplier_payment,reverse_supplier_payment,payment_detail

SALT='purchasing.supplier-payment.confirm.v1'

def confirmation_token(actor,branch,invoice,review,reference,reason):
    return signing.dumps(dict(actor=str(actor),company=str(current_company().pk),branch=str(branch),invoice=str(invoice),
        source_kind=review['source_kind'],proposed_amount=format(review['proposed_amount'],'.2f'),reference=reference,reason=reason,
        expected_source_version=review['configuration_version'],expected_outstanding=format(review['outstanding'],'.2f'),
        expected_funds=format(review['book_balance'],'.2f'),operation_key=str(uuid.uuid4())),salt=SALT)


class ConfirmForm(StyledForm):
    review_token=forms.CharField(widget=forms.HiddenInput,max_length=8000)
    confirmed=forms.BooleanField(label='راجعت الفاتورة والمصدر والمبلغ وأعتمد تسجيل سند السداد')


class CorrectForm(StyledForm):
    reference=forms.CharField(label='مرجع إلغاء أو استرداد الدفعة',max_length=100)
    reason=forms.CharField(label='سبب تصحيح السند',max_length=300)
    operation_key=forms.UUIDField(widget=forms.HiddenInput)
    confirmed=forms.BooleanField(label='أؤكد أن تصحيح السند يطابق الإلغاء أو الاسترداد الفعلي')


@require_POST
@secured()
def confirm(request,branch_id,purchase_id):
    form=ConfirmForm(request.POST)
    error='راجع بيانات التأكيد.'
    try:
        with transaction.atomic():
            _start(request.user.pk,branch_id,'supplier_payment.record')
            if not form.is_valid():raise ValidationError(error)
            try:data=signing.loads(form.cleaned_data['review_token'],salt=SALT,max_age=900)
            except signing.BadSignature:raise ValidationError('انتهت المراجعة أو تغيرت؛ أعد المراجعة.') from None
            if not isinstance(data,dict) or data.get('actor')!=str(request.user.pk) or data.get('company')!=str(current_company().pk) or data.get('branch')!=str(branch_id) or data.get('invoice')!=str(purchase_id):
                raise PermissionDenied
            values={k:data[k] for k in ('source_kind','proposed_amount','reference','reason','expected_source_version','expected_outstanding','expected_funds','operation_key')}
            payment=record_supplier_payment(request.user.pk,branch_id=branch_id,purchase_id=purchase_id,**values)
        return redirect('supplier-payment-receipt',branch_id=branch_id,payment_id=payment.pk)
    except ValidationError as exc:error=' '.join(exc.messages)
    except (IntegrityError,KeyError):error='تعذر تسجيل السند؛ حدّث المراجعة وتحقق من الرصيد والمرجع.'
    return page(request,'suppliers/payment_error.html',title='تعذر تسجيل السداد',active_page='suppliers',
        branch_id=branch_id,purchase_id=purchase_id,error=error,status=422)


def _receipt(request,branch_id,payment_id,form=None,status=200):
    with transaction.atomic():
        data=payment_detail(request.user.pk,branch_id=branch_id,payment_id=payment_id)
        can_correct=(not data['payment'].reverses_id and not data['inverse']
            and allowed(request.user.pk,'supplier_payment.reverse',[branch_id]) and allowed(request.user.pk,'ledger.post',[branch_id]))
        if form is None and can_correct:form=CorrectForm(initial=dict(operation_key=uuid.uuid4()))
    return page(request,'suppliers/payment_receipt.html',title='سند سداد المورد',active_page='suppliers',
        branch_id=branch_id,correction_form=form if can_correct else None,status=status,**data)


@require_GET
@secured()
def receipt(request,branch_id,payment_id):return _receipt(request,branch_id,payment_id)


@require_POST
@secured()
def correct(request,branch_id,payment_id):
    form=CorrectForm(request.POST)
    with transaction.atomic():
        _start(request.user.pk,branch_id,'supplier_payment.reverse')
        if form.is_valid():
            try:
                row=reverse_supplier_payment(request.user.pk,branch_id=branch_id,payment_id=payment_id,
                    **{k:form.cleaned_data[k] for k in ('reference','reason','operation_key')})
            except ValidationError as exc:form.add_error(None,exc)
            except IntegrityError:form.add_error(None,'تعذر تصحيح السند؛ حدّث الصفحة وراجع الحسابات والفترة.')
            else:return redirect('supplier-payment-receipt',branch_id=branch_id,payment_id=row.pk)
    return _receipt(request,branch_id,payment_id,form,status=422)
