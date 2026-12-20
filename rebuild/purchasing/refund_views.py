import uuid
from decimal import Decimal
from django import forms
from django.core import signing
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import transaction,IntegrityError
from django.shortcuts import redirect
from django.views.decorators.http import require_http_methods,require_POST,require_GET
from access.authorization import allowed,current_company
from workspace.forms import StyledForm
from workspace.views import secured,page
from .payments import _start
from .refunds import refund_entry,review_supplier_refund,record_supplier_refund,reverse_supplier_refund,refund_detail

SALT='purchasing.supplier-refund.confirm.v1'


class RefundForm(StyledForm):
    source_kind=forms.ChoiceField(label='وجهة المبلغ المسترد',choices=[('bank','البنك'),('treasury','الخزينة المستقلة')])
    proposed_amount=forms.DecimalField(label='المبلغ المستلم من المورد',max_digits=18,decimal_places=2,min_value=Decimal('0.01'))
    reference=forms.CharField(label='مرجع استلام المبلغ',max_length=100)
    reason=forms.CharField(label='بيان الاسترداد',max_length=300)


class ConfirmForm(StyledForm):
    token=forms.CharField(widget=forms.HiddenInput,max_length=8000)
    confirmed=forms.BooleanField(label='أؤكد استلام المبلغ فعليًا في الوجهة المحددة وأعتمد سند الاسترداد')


class CorrectForm(StyledForm):
    reference=forms.CharField(label='مرجع تصحيح الاسترداد',max_length=100)
    reason=forms.CharField(label='سبب تصحيح الاسترداد',max_length=300)
    operation_key=forms.UUIDField(widget=forms.HiddenInput)
    confirmed=forms.BooleanField(label='أؤكد إلغاء الاسترداد أو إعادة المبلغ فعليًا وأعتمد التصحيح')


@require_http_methods(['GET','POST'])
@secured()
def prepare(request,branch_id,purchase_id):
    with transaction.atomic():
        try:data=refund_entry(request.user.pk,branch_id=branch_id,purchase_id=purchase_id)
        except ValidationError as exc:
            return page(request,'suppliers/refund_error.html',title='تعذر تجهيز الاسترداد',active_page='suppliers',
                branch_id=branch_id,purchase_id=purchase_id,error=' '.join(exc.messages),status=422)
        can_record=allowed(request.user.pk,'supplier_refund.record',[branch_id]) and allowed(request.user.pk,'ledger.post',[branch_id])
        form=RefundForm(request.POST if request.method=='POST' else None,initial=dict(source_kind='bank',
            proposed_amount=data['position']['supplier_receivable'])) if can_record and data['position']['supplier_receivable']>0 else None
        review=None;confirmation=None
        if request.method=='POST':
            _start(request.user.pk,branch_id,'supplier_refund.record')
            if form is not None and form.is_valid():
                try:
                    review=review_supplier_refund(request.user.pk,branch_id=branch_id,purchase_id=purchase_id,
                        **{k:form.cleaned_data[k] for k in ('source_kind','proposed_amount')})
                    values=dict(source_kind=form.cleaned_data['source_kind'],proposed_amount=format(review['proposed_amount'],'.2f'),
                        reference=form.cleaned_data['reference'],reason=form.cleaned_data['reason'],expected_source_version=review['source']['version'],
                        expected_credit=format(review['position']['supplier_receivable'],'.2f'),expected_funds=format(review['funds'],'.2f'),operation_key=str(uuid.uuid4()))
                    token=signing.dumps(dict(actor=str(request.user.pk),company=str(current_company().pk),branch=str(branch_id),
                        invoice=str(purchase_id),**values),salt=SALT)
                    confirmation=ConfirmForm(initial=dict(token=token))
                except ValidationError as exc:form.add_error(None,exc)
    return page(request,'suppliers/refund_form.html',title='استرداد رصيد المورد',active_page='suppliers',
        branch_id=branch_id,form=form,review=review,confirmation=confirmation,**data,status=422 if form and form.errors else 200)


@require_POST
@secured()
def confirm(request,branch_id,purchase_id):
    form=ConfirmForm(request.POST)
    try:
        with transaction.atomic():
            _start(request.user.pk,branch_id,'supplier_refund.record')
            if not form.is_valid():raise ValidationError('تأكيد استلام المبلغ مطلوب.')
            try:data=signing.loads(form.cleaned_data['token'],salt=SALT,max_age=900)
            except signing.BadSignature:raise ValidationError('انتهت المراجعة؛ أعد تجهيز سند الاسترداد.') from None
            if not isinstance(data,dict) or any(data.get(k)!=v for k,v in dict(actor=str(request.user.pk),company=str(current_company().pk),
                branch=str(branch_id),invoice=str(purchase_id)).items()):raise PermissionDenied
            row=record_supplier_refund(request.user.pk,branch_id=branch_id,purchase_id=purchase_id,
                **{k:data[k] for k in ('source_kind','proposed_amount','reference','reason','expected_source_version','expected_credit','expected_funds','operation_key')})
        return redirect('supplier-refund-receipt',branch_id=branch_id,refund_id=row.pk)
    except ValidationError as exc:error=' '.join(exc.messages)
    except (IntegrityError,KeyError):error='تعذر تسجيل الاسترداد؛ راجع الرصيد المستحق والوجهة والمرجع والفترة.'
    return page(request,'suppliers/refund_error.html',title='تعذر تسجيل الاسترداد',active_page='suppliers',branch_id=branch_id,
        purchase_id=purchase_id,error=error,status=422)


def _receipt(request,branch_id,refund_id,form=None,status=200):
    data=refund_detail(request.user.pk,branch_id=branch_id,refund_id=refund_id)
    can_correct=not data['receipt'].reverses_id and not data['inverse'] and allowed(request.user.pk,'supplier_refund.reverse',[branch_id]) and allowed(request.user.pk,'ledger.post',[branch_id])
    if form is None and can_correct:form=CorrectForm(initial=dict(operation_key=uuid.uuid4()))
    return page(request,'suppliers/refund_receipt.html',title='سند استرداد من المورد',active_page='suppliers',
        branch_id=branch_id,correction_form=form if can_correct else None,**data,status=status)


@require_GET
@secured()
def receipt(request,branch_id,refund_id):return _receipt(request,branch_id,refund_id)


@require_POST
@secured()
def correct(request,branch_id,refund_id):
    with transaction.atomic():
        _start(request.user.pk,branch_id,'supplier_refund.reverse')
        form=CorrectForm(request.POST)
        if form.is_valid():
            try:row=reverse_supplier_refund(request.user.pk,branch_id=branch_id,refund_id=refund_id,
                **{k:form.cleaned_data[k] for k in ('reference','reason','operation_key')})
            except ValidationError as exc:form.add_error(None,exc)
            except IntegrityError:form.add_error(None,'تعذر التصحيح؛ راجع الفترة والحسابات والرصيد الدفتري للوجهة.')
            else:return redirect('supplier-refund-receipt',branch_id=branch_id,refund_id=row.pk)
    return _receipt(request,branch_id,refund_id,form,status=422)
