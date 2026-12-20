import uuid
from django import forms
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import transaction,IntegrityError
from django.shortcuts import redirect
from django.views.decorators.http import require_GET,require_http_methods
from access.authorization import require,allowed
from access.services import lock_access
from workspace.forms import StyledForm
from workspace.views import secured,page
from .services import branches_for,customer_list,customer_detail,edit_customer,save_customer


class CustomerForm(StyledForm):
    code=forms.CharField(label='رمز العميل التجاري الثابت',max_length=30)
    name=forms.CharField(label='الاسم التجاري',max_length=150)
    phone=forms.CharField(label='هاتف التواصل',max_length=30,required=False)
    email=forms.EmailField(label='البريد الإلكتروني',required=False)
    address=forms.CharField(label='العنوان التجاري',max_length=300,required=False)
    tax_reference=forms.CharField(label='المرجع الضريبي المسجل',max_length=30,required=False,help_text='مرجع تجاري؛ تُراجع بيانات الفاتورة الضريبية بصورة مستقلة.')
    active=forms.BooleanField(label='العميل نشط',required=False,initial=True)
    branches=forms.MultipleChoiceField(label='فروع التعامل المصرح بها',choices=[],widget=forms.SelectMultiple)
    credit_enabled=forms.BooleanField(label='تفعيل شروط الآجل',required=False)
    credit_limit=forms.DecimalField(label='حد الائتمان الموحد SAR',max_digits=18,decimal_places=2,min_value=0,initial=0)
    payment_days=forms.IntegerField(label='أيام الاستحقاق',min_value=0,max_value=3650,initial=0)
    reason=forms.CharField(label='سبب الحفظ أو تعديل الشروط',max_length=300)
    expected_version=forms.IntegerField(widget=forms.HiddenInput,min_value=0,initial=0)
    operation_key=forms.UUIDField(widget=forms.HiddenInput)

    def __init__(self,*args,branches,editing=False,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['branches'].choices=[(str(b.pk),b.code+' · '+b.name) for b in branches]
        if editing:self.fields.pop('code')


def _choose(actor,value):
    branches=list(branches_for(actor))
    if not branches:raise PermissionDenied
    if value is None:return branches[0]
    branch=next((b for b in branches if str(b.pk)==str(value)),None)
    if branch is None:raise PermissionDenied
    return branch


@require_GET
@secured()
def index(request):
    with transaction.atomic():
        lock_access();branch=_choose(request.user.pk,request.GET.get('branch'))
        data=customer_list(request.user.pk,branch_id=branch.pk,q=request.GET.get('q','')[:100],page=request.GET.get('page',1))
    return page(request,'wholesale/customers.html',title='عملاء الجملة',active_page='trade_customers',**data)


@require_GET
@secured()
def detail(request,branch_id,customer_id):
    data=customer_detail(request.user.pk,branch_id=branch_id,customer_id=customer_id)
    return page(request,'wholesale/customer.html',title='ملف العميل التجاري',active_page='trade_customers',branch_id=branch_id,
        can_orders=allowed(request.user.pk,'trade_order.read',[branch_id]),
        can_statement=all(allowed(request.user.pk,action,[branch_id]) for action in ('trade_invoice.review','trade_collection.read','trade_order.read','ledger.read')),
        can_price=allowed(request.user.pk,'catalog.read') and allowed(request.user.pk,'invoice.read',[branch_id]),**data)


@require_http_methods(['GET','POST'])
@secured()
def edit(request,customer_id=None):
    with transaction.atomic():
        lock_access();require(request.user.pk,'trade_customer.manage')
        row=edit_customer(request.user.pk,customer_id=customer_id)
        branches=list(branches_for(request.user.pk))
        initial=dict(expected_version=row.version if row else 0,operation_key=uuid.uuid4())
        if row:initial.update(row.data|dict(branches=row.branch_ids,credit_enabled=row.credit_enabled,credit_limit=row.credit_limit,payment_days=row.payment_days))
        elif branches:initial['branches']=[str(branches[0].pk)]
        form=CustomerForm(request.POST if request.method=='POST' else None,initial=initial,branches=branches,editing=row is not None)
        if request.method=='POST' and form.is_valid():
            values=form.cleaned_data
            try:
                result=save_customer(request.user.pk,customer_id=customer_id,code=values.get('code'),
                    data={k:values[k] for k in ('name','phone','email','address','tax_reference','active')},branch_ids=values['branches'],
                    **{k:values[k] for k in ('credit_enabled','credit_limit','payment_days','expected_version','operation_key','reason')})
            except ValidationError as exc:form.add_error(None,exc)
            except IntegrityError:form.add_error(None,'تعذر حفظ الملف؛ راجع الرمز والإصدار والفروع والصلاحيات.')
            else:return redirect('trade-customer',branch_id=result.branch_ids[0],customer_id=result.customer_id)
    return page(request,'wholesale/customer_form.html',title='تعديل العميل التجاري' if row else 'إضافة عميل جملة',active_page='trade_customers',
        form=form,status=422 if form.errors else 200)


class TradePriceForm(StyledForm):
    sku=forms.CharField(label='رمز المتغير SKU',max_length=60)
    min_quantity=forms.IntegerField(label='الحد الأدنى للكمية',min_value=1,max_value=1000000,initial=1)
    unit_price=forms.DecimalField(label='سعر الوحدة قبل الضريبة SAR',max_digits=12,decimal_places=2,min_value=0)
    valid_from=forms.DateField(label='ساري من',widget=forms.DateInput(attrs={'type':'date'}))
    valid_until=forms.DateField(label='ساري حتى شاملًا',required=False,widget=forms.DateInput(attrs={'type':'date'}))


class TradeQuoteForm(StyledForm):
    sku=forms.CharField(label='رمز المتغير للمعاينة SKU',max_length=60)
    count=forms.IntegerField(label='كمية المعاينة',min_value=1,max_value=1000000,initial=1)
    as_of=forms.DateField(label='تاريخ المعاينة',widget=forms.DateInput(attrs={'type':'date'}))


@require_http_methods(['GET','POST'])
@secured()
def prices(request,branch_id,customer_id):
    from django.utils import timezone
    from catalog.models import Variant
    from catalog.services import create_price_rule
    from .pricing import price_workspace,quote_trade_price,disable_trade_rule
    with transaction.atomic():
        lock_access()
        data=price_workspace(request.user.pk,branch_id=branch_id,customer_id=customer_id)
        action=request.POST.get('action') if request.method=='POST' else None
        if request.method=='POST' and action not in ('create','preview','disable'):raise PermissionDenied
        if action in ('create','disable'):require(request.user.pk,'catalog.manage',[branch_id])
        create=TradePriceForm(request.POST if action=='create' else None,initial={'valid_from':timezone.localdate()})
        preview=TradeQuoteForm(request.POST if action=='preview' else None,initial={'as_of':timezone.localdate()})
        quote=None
        if action=='disable':
            try:rule_id=uuid.UUID(request.POST.get('rule_id',''))
            except ValueError:raise PermissionDenied from None
            disable_trade_rule(request.user.pk,branch_id=branch_id,customer_id=customer_id,rule_id=rule_id)
            return redirect('trade-prices',branch_id=branch_id,customer_id=customer_id)
        form=create if action=='create' else preview
        if action in ('create','preview') and form.is_valid():
            values=form.cleaned_data.copy()
            try:
                variant=Variant.objects.get(sku=values.pop('sku').upper(),active=True,product__active=True)
                if action=='create':
                    create_price_rule(request.user.pk,variant_id=variant.pk,branch_id=branch_id,
                        trade_customer_id=customer_id,channel='wholesale',**values)
                else:quote=quote_trade_price(request.user.pk,variant_id=variant.pk,branch_id=branch_id,customer_id=customer_id,**values)
            except Variant.DoesNotExist:form.add_error('sku','متغير نشط غير موجود.')
            except ValidationError as exc:form.add_error(None,exc)
            except IntegrityError:form.add_error(None,'تعارضت قاعدة السعر؛ حدّث الصفحة وراجع القواعد.')
            else:
                if action=='create':return redirect('trade-prices',branch_id=branch_id,customer_id=customer_id)
    return page(request,'wholesale/prices.html',title='أسعار عميل الجملة',active_page='trade_customers',
        branch_id=branch_id,customer_id=customer_id,create_form=create,quote_form=preview,quote=quote,
        status=422 if create.errors or preview.errors else 200,**data)
