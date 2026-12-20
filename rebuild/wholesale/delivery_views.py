import uuid
from django import forms
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.db.models import F
from django.shortcuts import redirect
from django.views.decorators.http import require_GET,require_POST,require_http_methods
from access.authorization import require,allowed
from workspace.forms import StyledForm
from workspace.views import secured,page
from inventory.models import StockPosition
from .deliveries import review_delivery,deliver,reverse_delivery,delivery_detail,_line
from .invoice_views import InvoiceActionForm


class DeliveryForm(StyledForm):
    quantity=forms.IntegerField(label='كمية التسليم',min_value=1,max_value=1000000)
    position_id=forms.UUIDField(label='الدفعة أو الرقم التسلسلي',required=False,widget=forms.Select)
    expected_remaining=forms.IntegerField(widget=forms.HiddenInput,min_value=0)
    operation_key=forms.UUIDField(widget=forms.HiddenInput)
    reason=forms.CharField(label='سبب التسليم',max_length=300)

    def __init__(self,*args,positions,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['position_id'].widget.choices=[('','بدون تتبع للصنف غير المتتبع')]+[(str(r.pk),(r.serial or r.lot.code)+' · المتاح '+str(r.available)) for r in positions]


@require_http_methods(['GET','POST'])
@secured()
def create(request,branch_id,customer_id,invoice_id,line_position):
    require(request.user.pk,'trade_delivery.record',[branch_id]);error='';plan=None;selected=None;positions=[]
    try:
        plan=review_delivery(request.user.pk,branch_id=branch_id,customer_id=customer_id,invoice_id=invoice_id)
        if not 1<=line_position<=len(plan['lines']):raise ValidationError('بند الفاتورة غير صالح.')
        selected=plan['lines'][line_position-1];_,catalog=_line(plan['invoice'],line_position)
        positions=list(StockPosition.objects.filter(branch_id=branch_id,variant_id=catalog['variant_id'],on_hand__gt=F('reserved')).select_related('lot').order_by('id')[:1000])
    except ValidationError as exc:error='؛ '.join(exc.messages)
    form=DeliveryForm(request.POST if request.method=='POST' else None,positions=positions,initial=dict(quantity=selected['remaining'] if selected else 1,expected_remaining=selected['remaining'] if selected else 0,operation_key=uuid.uuid4()))
    if request.method=='POST' and form.is_valid():
        try:row=deliver(request.user.pk,branch_id=branch_id,customer_id=customer_id,invoice_id=invoice_id,line_position=line_position,**(form.cleaned_data|dict(position_id=form.cleaned_data['position_id'] or None)))
        except ValidationError as exc:form.add_error(None,'؛ '.join(exc.messages))
        except IntegrityError:form.add_error(None,'تغير المخزون أو مصدر التكلفة أو حالة الفاتورة؛ حدّث الصفحة.')
        else:return redirect('trade-delivery',branch_id=branch_id,customer_id=customer_id,delivery_id=row.pk)
    return page(request,'wholesale/delivery_form.html',title='تسليم بند جملة',active_page='trade_customers',branch_id=branch_id,customer_id=customer_id,invoice_id=invoice_id,
        selected=selected,form=form,error=error,status=422 if error or form.errors else 200)


@require_GET
@secured()
def detail(request,branch_id,customer_id,delivery_id):
    data=delivery_detail(request.user.pk,branch_id=branch_id,customer_id=customer_id,delivery_id=delivery_id)
    return page(request,'wholesale/delivery.html',title='سند تسليم جملة',active_page='trade_customers',branch_id=branch_id,customer_id=customer_id,
        can_review_return=allowed(request.user.pk,'trade_return.review',[branch_id]) and not data['correction'] and data['returned_quantity']<data['delivery'].quantity,
        can_reverse=allowed(request.user.pk,'trade_delivery.reverse',[branch_id]) and allowed(request.user.pk,'stock.reverse',[branch_id]) and not data['has_returns'],form=InvoiceActionForm(initial=dict(operation_key=uuid.uuid4())),**data)


@require_POST
@secured()
def reverse(request,branch_id,customer_id,delivery_id):
    require(request.user.pk,'trade_delivery.reverse',[branch_id]);data=delivery_detail(request.user.pk,branch_id=branch_id,customer_id=customer_id,delivery_id=delivery_id);form=InvoiceActionForm(request.POST)
    if form.is_valid():
        try:reverse_delivery(request.user.pk,branch_id=branch_id,customer_id=customer_id,delivery_id=delivery_id,**form.cleaned_data)
        except ValidationError as exc:form.add_error(None,'؛ '.join(exc.messages))
        except IntegrityError:form.add_error(None,'تغير المصدر أو رصيد التكلفة؛ حدّث الصفحة.')
        else:return redirect('trade-delivery',branch_id=branch_id,customer_id=customer_id,delivery_id=delivery_id)
    return page(request,'wholesale/delivery.html',title='سند تسليم جملة',active_page='trade_customers',branch_id=branch_id,customer_id=customer_id,can_reverse=True,form=form,status=422,**data)
