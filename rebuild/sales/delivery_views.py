import re
import uuid
from django import forms
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction, IntegrityError
from django.shortcuts import redirect
from django.views.decorators.http import require_GET, require_http_methods
from workspace.forms import StyledForm
from workspace.views import secured, page
from .deliveries import deliver_sale, reverse_delivery
from .delivery_read import delivery_workspace, delivery_detail
from .reconciliation_views import _links


class QuantityField(forms.IntegerField):
    def to_python(self,value):
        if value not in self.empty_values and not re.fullmatch(r'0|[1-9][0-9]*',str(value)):
            raise ValidationError('أدخل عددًا صحيحًا دون كسور أو إشارة.')
        return super().to_python(value)


class DeliveryForm(StyledForm):
    reason=forms.CharField(label='سبب التسليم',max_length=300)
    operation_key=forms.UUIDField(widget=forms.HiddenInput)

    def __init__(self,*args,rows,**kwargs):
        super().__init__(*args,**kwargs)
        self.positions=[r['position'] for r in rows]
        for row in rows:
            name=f"quantity_{row['position']}"
            label=f"كمية تسليم {row['sku']} (البند {row['position']})"
            field=QuantityField(label=label,min_value=0,max_value=row['sold'],required=False,
                help_text=f"المتبقي غير المسلّم: {row['remaining']} {row['unit']}. اتركه فارغًا أو صفرًا لاستبعاده.",
                widget=forms.NumberInput(attrs={'class':'control','aria-label':label,'inputmode':'numeric','step':1}))
            if not self.is_bound:
                field.widget.attrs['max']=row['remaining']
            self.fields[name]=field
        self.order_fields([f'quantity_{p}' for p in self.positions]+['reason','operation_key'])

    def clean(self):
        values=super().clean()
        if not self.errors and not any(values.get(f'quantity_{p}') for p in self.positions):
            raise ValidationError('أدخل كمية موجبة لبند واحد على الأقل.')
        return values

    def lines(self):
        return [dict(position=p,quantity=self.cleaned_data[f'quantity_{p}']) for p in self.positions if self.cleaned_data.get(f'quantity_{p}')]


class CorrectionForm(StyledForm):
    confirmed=forms.BooleanField(label='أؤكد إعادة الأصناف وتصحيح التسليم كاملًا دون رد مالي')
    reason=forms.CharField(label='سبب تصحيح التسليم',max_length=300)
    operation_key=forms.UUIDField(widget=forms.HiddenInput)


def _attempt(form,operation):
    try: return operation()
    except ValidationError as error: form.add_error(None,' '.join(error.messages))
    except IntegrityError: form.add_error(None,'تعذّر إكمال التسليم. حدّث الصفحة وراجع الكمية وهوية المخزون.')


@require_http_methods(['GET','POST'])
@secured()
def deliveries(request,invoice_id):
    with transaction.atomic():
        data=delivery_workspace(request.user.pk,invoice_id=invoice_id,page=request.GET.get('page'))
        header=data['invoice']; form=None
        if request.method=='POST' and not header['can_record']: raise PermissionDenied
        if header['can_record']:
            form=DeliveryForm(request.POST if request.method=='POST' else None,rows=data['rows'],initial={'operation_key':uuid.uuid4()})
        if request.method=='POST' and form.is_valid():
            result=_attempt(form,lambda:deliver_sale(request.user.pk,invoice_id=invoice_id,lines=form.lines(),
                operation_key=form.cleaned_data['operation_key'],reason=form.cleaned_data['reason']))
            if result: return redirect('sales-delivery',delivery_id=result.pk)
        paging=_links(request,data['history'],'page')
    return page(request,'sales/deliveries.html',title='تسليم الطلب',active_page='billing',data=data,form=form,paging=paging,
        status=422 if form and form.errors else 200)


@require_GET
@secured()
def detail(request,delivery_id):
    data=delivery_detail(request.user.pk,delivery_id=delivery_id)
    return page(request,'sales/delivery.html',title='تفاصيل تصحيح التسليم' if data['document']['correction'] else 'تفاصيل التسليم',active_page='billing',**data)


@require_http_methods(['GET','POST'])
@secured()
def correct(request,delivery_id):
    with transaction.atomic():
        data=delivery_detail(request.user.pk,delivery_id=delivery_id)
        if not data['invoice']['can_correct']: raise PermissionDenied
        if data['document']['correction']: raise PermissionDenied
        form=CorrectionForm(request.POST if request.method=='POST' else None,initial={'operation_key':uuid.uuid4()})
        if request.method=='POST' and form.is_valid():
            result=_attempt(form,lambda:reverse_delivery(request.user.pk,delivery_id=delivery_id,
                operation_key=form.cleaned_data['operation_key'],reason=form.cleaned_data['reason']))
            if result: return redirect('sales-delivery',delivery_id=result.pk)
    return page(request,'sales/delivery_correct.html',title='تصحيح التسليم الكامل',active_page='billing',form=form,
        status=422 if form.errors else 200,**data)
