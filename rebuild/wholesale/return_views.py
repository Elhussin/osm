import uuid
from django import forms
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.shortcuts import redirect
from django.views.decorators.http import require_POST,require_GET
from access.authorization import require,allowed
from workspace.forms import StyledForm
from workspace.views import secured,page
from .returns import post_return,return_detail


class ReturnPostForm(StyledForm):
    quantity=forms.IntegerField(widget=forms.HiddenInput,min_value=1,max_value=1000000)
    expected_line_before=forms.IntegerField(widget=forms.HiddenInput,min_value=0)
    expected_delivery_before=forms.IntegerField(widget=forms.HiddenInput,min_value=0)
    operation_key=forms.UUIDField(widget=forms.HiddenInput)
    reason=forms.CharField(label='سبب المرتجع أو تصحيحه',max_length=300)


@require_POST
@secured()
def post(request,branch_id,customer_id,delivery_id):
    require(request.user.pk,'trade_return.record',[branch_id]);form=ReturnPostForm(request.POST)
    if form.is_valid():
        try:row=post_return(request.user.pk,branch_id=branch_id,customer_id=customer_id,delivery_id=delivery_id,**form.cleaned_data)
        except ValidationError as exc:form.add_error(None,'؛ '.join(exc.messages))
        except IntegrityError:form.add_error(None,'تغيرت كمية المصدر أو المخزون أو القيود؛ حدّث المراجعة.')
        else:return redirect('trade-return',branch_id=branch_id,customer_id=customer_id,return_id=row.pk)
    return page(request,'wholesale/return_error.html',title='تعذر اعتماد المرتجع',active_page='trade_customers',branch_id=branch_id,customer_id=customer_id,delivery_id=delivery_id,form=form,status=422)


@require_GET
@secured()
def detail(request,branch_id,customer_id,return_id):
    data=return_detail(request.user.pk,branch_id=branch_id,customer_id=customer_id,return_id=return_id);row=data['receipt']
    return page(request,'wholesale/return.html',title='سند مرتجع جملة',active_page='trade_customers',branch_id=branch_id,customer_id=customer_id,
        can_reverse=allowed(request.user.pk,'trade_return.reverse',[branch_id]) and allowed(request.user.pk,'stock.reverse',[branch_id]),
        form=ReturnPostForm(initial=dict(quantity=row.quantity,expected_line_before=data['prefixes'][0],expected_delivery_before=data['prefixes'][1],operation_key=uuid.uuid4())),**data)


@require_POST
@secured()
def reverse(request,branch_id,customer_id,return_id):
    require(request.user.pk,'trade_return.reverse',[branch_id]);data=return_detail(request.user.pk,branch_id=branch_id,customer_id=customer_id,return_id=return_id);row=data['receipt'];form=ReturnPostForm(request.POST)
    if form.is_valid():
        try:post_return(request.user.pk,branch_id=branch_id,customer_id=customer_id,delivery_id=row.delivery_id,correction_id=row.pk,**form.cleaned_data)
        except ValidationError as exc:form.add_error(None,'؛ '.join(exc.messages))
        except IntegrityError:form.add_error(None,'يلزم تصحيح المرتجعات الأحدث وتوفر الكمية والتكلفة الأصليتين.')
        else:return redirect('trade-return',branch_id=branch_id,customer_id=customer_id,return_id=row.pk)
    return page(request,'wholesale/return.html',title='سند مرتجع جملة',active_page='trade_customers',branch_id=branch_id,customer_id=customer_id,can_reverse=True,form=form,status=422,**data)
