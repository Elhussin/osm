import uuid
from django import forms
from django.forms import formset_factory
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import transaction,IntegrityError
from django.shortcuts import redirect
from django.views.decorators.http import require_GET,require_http_methods,require_POST
from access.authorization import require,allowed
from access.services import lock_access
from workspace.forms import StyledForm
from workspace.views import secured,page
from .services import customer_detail
from .orders import orders_list,order_detail,save_order,cancel_order


class LineForm(StyledForm):
    sku=forms.CharField(label='رمز المتغير SKU',max_length=60)
    quantity=forms.IntegerField(label='الكمية',min_value=1,max_value=1000000,initial=1)
    discount_kind=forms.ChoiceField(label='نوع خصم البند',choices=[('amount','مبلغ شامل الضريبة'),('percent','نسبة')])
    discount_value=forms.DecimalField(label='خصم البند',min_value=0,max_digits=18,decimal_places=2,initial=0)


class DraftForm(StyledForm):
    document_discount_kind=forms.ChoiceField(label='نوع خصم الإجمالي',choices=[('amount','مبلغ شامل الضريبة'),('percent','نسبة')])
    document_discount_value=forms.DecimalField(label='خصم الإجمالي',min_value=0,max_digits=18,decimal_places=2,initial=0)
    reason=forms.CharField(label='سبب حفظ المسودة',max_length=300)
    expected_version=forms.IntegerField(widget=forms.HiddenInput,min_value=0)
    operation_key=forms.UUIDField(widget=forms.HiddenInput)


Lines=formset_factory(LineForm,extra=0,min_num=1,max_num=40,validate_min=True,validate_max=True)


@require_GET
@secured()
def index(request,branch_id,customer_id):
    data=orders_list(request.user.pk,branch_id=branch_id,customer_id=customer_id,page=request.GET.get('page',1))
    return page(request,'wholesale/orders.html',title='طلبات الجملة الآجلة',active_page='trade_customers',branch_id=branch_id,customer_id=customer_id,**data)


@require_GET
@secured()
def detail(request,branch_id,customer_id,order_id):
    data=order_detail(request.user.pk,branch_id=branch_id,customer_id=customer_id,order_id=order_id)
    return page(request,'wholesale/order.html',title='مسودة طلب جملة',active_page='trade_customers',branch_id=branch_id,customer_id=customer_id,key=uuid.uuid4(),**data)


@require_http_methods(['GET','POST'])
@secured()
def edit(request,branch_id,customer_id,order_id=None):
    with transaction.atomic():
        lock_access();require(request.user.pk,'trade_order.prepare',[branch_id]);require(request.user.pk,'catalog.read')
        profile=customer_detail(request.user.pk,branch_id=branch_id,customer_id=customer_id)
        old=order_detail(request.user.pk,branch_id=branch_id,customer_id=customer_id,order_id=order_id) if order_id else None
        if old and old['state']!='draft':raise PermissionDenied
        initial=dict(expected_version=old['version'] if old else 0,operation_key=uuid.uuid4())
        if old:initial.update(document_discount_kind=old['snapshot']['document_discount_input']['kind'],document_discount_value=old['snapshot']['document_discount_input']['value'])
        data=request.POST.copy() if request.method=='POST' else None
        adding=data is not None and data.get('action')=='add'
        if adding:
            try:total=int(data.get('lines-TOTAL_FORMS',''))
            except ValueError:raise PermissionDenied from None
            if not 1<=total<40:raise PermissionDenied
            data['lines-TOTAL_FORMS']=str(total+1)
        form=DraftForm(data,initial=initial)
        lines=Lines(data,prefix='lines',initial=old['snapshot']['inputs'] if old else None)
        if request.method=='POST' and not adding and form.is_valid() and lines.is_valid():
            rows=[row.cleaned_data for row in lines if row.cleaned_data]
            try:result=save_order(request.user.pk,branch_id=branch_id,customer_id=customer_id,order_id=order_id,lines=rows,**form.cleaned_data)
            except ValidationError as exc:form.add_error(None,'؛ '.join(exc.messages))
            except IntegrityError:form.add_error(None,'تعذر حفظ المسودة؛ حدّث الصفحة وراجع البيانات.')
            else:return redirect('trade-order',branch_id=branch_id,customer_id=customer_id,order_id=result.order_id)
    return page(request,'wholesale/order_form.html',title='إعداد مسودة جملة',active_page='trade_customers',branch_id=branch_id,customer_id=customer_id,
        profile=profile,form=form,lines=lines,status=422 if not adding and (form.errors or lines.errors or lines.non_form_errors()) else 200)


@require_POST
@secured()
def cancel(request,branch_id,customer_id,order_id):
    try:version=int(request.POST.get('expected_version',''))
    except ValueError:raise PermissionDenied from None
    try:cancel_order(request.user.pk,branch_id=branch_id,customer_id=customer_id,order_id=order_id,expected_version=version,
        operation_key=request.POST.get('operation_key'),reason=request.POST.get('reason',''))
    except ValidationError as exc:
        data=order_detail(request.user.pk,branch_id=branch_id,customer_id=customer_id,order_id=order_id)
        return page(request,'wholesale/order.html',title='مسودة طلب جملة',active_page='trade_customers',branch_id=branch_id,customer_id=customer_id,
            key=uuid.uuid4(),error='؛ '.join(exc.messages),status=422,**data)
    return redirect('trade-order',branch_id=branch_id,customer_id=customer_id,order_id=order_id)
