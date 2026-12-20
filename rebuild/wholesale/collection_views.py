import uuid
from decimal import Decimal
from django import forms
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.shortcuts import redirect
from django.views.decorators.http import require_GET,require_POST,require_http_methods
from access.authorization import require,allowed
from workspace.forms import StyledForm
from workspace.views import secured,page
from .collections import review_collection,record_collection,reverse_collection,collection_detail
from .invoice_views import InvoiceActionForm


class CollectionForm(StyledForm):
    proposed_amount=forms.DecimalField(label='مبلغ التحصيل SAR',min_value=Decimal('.01'),max_digits=18,decimal_places=2)
    reference=forms.CharField(label='مرجع التحصيل',max_length=100)
    reason=forms.CharField(label='سبب تسجيل التحصيل',max_length=300)
    expected_open=forms.DecimalField(widget=forms.HiddenInput,max_digits=18,decimal_places=2,min_value=0)
    expected_source_version=forms.IntegerField(widget=forms.HiddenInput,min_value=1)
    operation_key=forms.UUIDField(widget=forms.HiddenInput)


@require_http_methods(['GET','POST'])
@secured()
def collect(request,branch_id,customer_id,invoice_id,source_kind):
    require(request.user.pk,'trade_collection.record',[branch_id])
    proposal=None;error=''
    form=CollectionForm(request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        try:result=record_collection(request.user.pk,branch_id=branch_id,customer_id=customer_id,invoice_id=invoice_id,source_kind=source_kind,**form.cleaned_data)
        except ValidationError as exc:form.add_error(None,'؛ '.join(exc.messages))
        except IntegrityError:form.add_error(None,'تغير المصدر أو المتبقي أو استخدم المرجع؛ راجع البيانات وحدّث الصفحة.')
        else:return redirect('trade-collection',branch_id=branch_id,customer_id=customer_id,receipt_id=result.pk)
    try:proposal=review_collection(request.user.pk,branch_id=branch_id,customer_id=customer_id,invoice_id=invoice_id,source_kind=source_kind)
    except ValidationError as exc:error='؛ '.join(exc.messages)
    else:
        if request.method=='GET':form=CollectionForm(initial=dict(proposed_amount=proposal['open_amount'],expected_open=proposal['open_amount'],expected_source_version=proposal['source'].version,operation_key=uuid.uuid4()))
    return page(request,'wholesale/collection_form.html',title='تحصيل فاتورة جملة',active_page='trade_customers',branch_id=branch_id,customer_id=customer_id,invoice_id=invoice_id,
        source_kind=source_kind,proposal=proposal,form=form,error=error,status=422 if error or form.errors else 200)


@require_GET
@secured()
def detail(request,branch_id,customer_id,receipt_id):
    data=collection_detail(request.user.pk,branch_id=branch_id,customer_id=customer_id,receipt_id=receipt_id)
    return page(request,'wholesale/collection.html',title='سند تحصيل جملة',active_page='trade_customers',branch_id=branch_id,customer_id=customer_id,
        can_reverse=allowed(request.user.pk,'trade_collection.reverse',[branch_id]) and allowed(request.user.pk,'ledger.post',[branch_id]),
        form=InvoiceActionForm(initial=dict(operation_key=uuid.uuid4())),**data)


@require_POST
@secured()
def reverse(request,branch_id,customer_id,receipt_id):
    require(request.user.pk,'trade_collection.reverse',[branch_id])
    data=collection_detail(request.user.pk,branch_id=branch_id,customer_id=customer_id,receipt_id=receipt_id)
    form=InvoiceActionForm(request.POST)
    if form.is_valid():
        try:reverse_collection(request.user.pk,branch_id=branch_id,customer_id=customer_id,receipt_id=receipt_id,**form.cleaned_data)
        except ValidationError as exc:form.add_error(None,'؛ '.join(exc.messages))
        except IntegrityError:form.add_error(None,'تغير رصيد المصدر أو حالة السند؛ حدّث الصفحة.')
        else:return redirect('trade-collection',branch_id=branch_id,customer_id=customer_id,receipt_id=receipt_id)
    return page(request,'wholesale/collection.html',title='سند تحصيل جملة',active_page='trade_customers',branch_id=branch_id,customer_id=customer_id,can_reverse=True,
        form=form,status=422,**data)
