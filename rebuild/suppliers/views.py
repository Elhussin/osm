import uuid
from django import forms
from django.db import transaction
from django.db.models import Q
from django.core.paginator import Paginator
from django.shortcuts import redirect
from django.http import HttpResponseBadRequest
from django.core.exceptions import ValidationError
from urllib.parse import urlencode
from django.views.decorators.http import require_GET,require_http_methods
from access.authorization import require,allowed
from access.services import lock_access
from workspace.forms import StyledForm
from workspace.views import secured,page,apply
from .services import save_supplier,lookup
from .models import Supplier
from purchasing.statements import invoice_branches,supplier_invoice_statement

class SupplierForm(StyledForm):
    code=forms.CharField(label='رمز المورد الثابت',max_length=30)
    name=forms.CharField(label='اسم المورد',max_length=150)
    phone=forms.CharField(label='الهاتف',max_length=30,required=False)
    email=forms.EmailField(label='البريد الإلكتروني',required=False)
    address=forms.CharField(label='العنوان',max_length=300,required=False)
    tax_reference=forms.CharField(label='المرجع الضريبي المسجل',max_length=30,required=False,help_text='توثيق نصي؛ لا يحدد التسجيل أو استرداد الضريبة.')
    active=forms.BooleanField(label='المورد نشط',required=False,initial=True)
    reason=forms.CharField(label='سبب الحفظ',max_length=300)
    expected_version=forms.IntegerField(widget=forms.HiddenInput,min_value=0,initial=0)
    operation_key=forms.UUIDField(widget=forms.HiddenInput)
    def __init__(self,*args,editing=False,**kwargs):
        super().__init__(*args,**kwargs)
        if editing:self.fields.pop('code')
    def payload(self):
        return {k:self.cleaned_data[k] for k in ('name','phone','email','address','tax_reference','active')}

@require_GET
@secured()
def index(request):
    with transaction.atomic():
        lock_access();require(request.user.pk,'supplier.read')
        q=request.GET.get('q','')[:100].strip()
        rows=Supplier.objects.all()
        if q:rows=rows.filter(Q(code__icontains=q)|Q(data__name__icontains=q))
        paging=Paginator(rows.order_by('code'),20).get_page(request.GET.get('page'))
        paging.object_list=list(paging)
        can_manage=allowed(request.user.pk,'supplier.manage')
    return page(request,'suppliers/index.html',title='الموردون',active_page='suppliers',paging=paging,q=q,can_manage=can_manage)

@require_GET
@secured()
def detail(request,supplier_id):
    with transaction.atomic():
        lock_access();require(request.user.pk,'supplier.read');row=lookup(supplier_id)
        history=Paginator(row.revisions.order_by('-version').values('version','created_at'),20).get_page(request.GET.get('page'))
        history.object_list=list(history)
        can_manage=allowed(request.user.pk,'supplier.manage')
        can_view_invoices=invoice_branches(request.user.pk).exists()
    return page(request,'suppliers/detail.html',title='ملف المورد',active_page='suppliers',supplier=row,history=history,
                can_manage=can_manage,can_view_invoices=can_view_invoices)


@require_GET
@secured()
def invoices(request,supplier_id):
    try:
        context=supplier_invoice_statement(request.user.pk,supplier_id=supplier_id,
            branch_id=request.GET.get('branch'),state=request.GET.get('state','active'),
            due=request.GET.get('due',''),page=request.GET.get('page',1))
    except ValidationError:
        return HttpResponseBadRequest('اختيار حالة الفاتورة أو استحقاقها غير صالح.')
    context['filter_query']=urlencode(dict(branch=context['branch'].pk,state=context['state'],due=context['due']))
    context['can_view_payment_sources']=allowed(request.user.pk,'supplier_payment.read',[context['branch'].pk])
    return page(request,'suppliers/invoices.html',title='فواتير المورد واستحقاقاتها',active_page='suppliers',**context)

def form_page(request,supplier_id=None):
    with transaction.atomic():
        lock_access();require(request.user.pk,'supplier.read');require(request.user.pk,'supplier.manage')
        row=lookup(supplier_id) if supplier_id else None
        initial=dict(expected_version=row.version if row else 0,operation_key=uuid.uuid4())
        if row:initial.update(row.data)
        form=SupplierForm(request.POST if request.method=='POST' else None,initial=initial,editing=bool(row))
        if request.method=='POST' and form.is_valid():
            ok,result=apply(form,lambda:save_supplier(request.user.pk,supplier_id=row.pk if row else None,
                code=form.cleaned_data.get('code'),data=form.payload(),expected_version=form.cleaned_data['expected_version'],
                operation_key=form.cleaned_data['operation_key'],reason=form.cleaned_data['reason']))
            if ok:return redirect('supplier',supplier_id=result.supplier_id)
    return page(request,'suppliers/form.html',title='تعديل المورد' if row else 'إضافة مورد',active_page='suppliers',
                form=form,supplier=row,status=422 if form.errors else 200)

@require_http_methods(['GET','POST'])
@secured()
def create(request):return form_page(request)

@require_http_methods(['GET','POST'])
@secured()
def edit(request,supplier_id):return form_page(request,supplier_id)
