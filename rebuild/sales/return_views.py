import uuid
from django import forms
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import transaction,IntegrityError
from django.shortcuts import redirect
from django.views.decorators.http import require_http_methods,require_GET,require_POST
from access.services import lock_access
from workspace.forms import StyledForm
from workspace.views import page,secured
from .delivery_views import QuantityField
from .payment_views import ShiftChoice
from .return_review import review_return
from .return_read import shift_choices,return_history,return_detail
from .return_proposals import make_proposal,read_proposal,value_hash
from .returns import post_sale_return,reverse_sale_return,_source
from .reconciliation_views import _links


class ReturnReviewForm(StyledForm):
    def __init__(self,*args,rows,**kwargs):
        super().__init__(*args,**kwargs)
        self.positions=[r['position'] for r in rows]
        for row in rows:
            label=f"كمية إرجاع {row['sku']} (البند {row['position']})"
            self.fields[f"quantity_{row['position']}"]=QuantityField(label=label,min_value=0,max_value=row['delivered'],required=False,
                help_text=f"المتبقي القابل للإرجاع في هذه العملية: {row['delivered']} {row['unit']}.",
                widget=forms.NumberInput(attrs={'class':'control','aria-label':label,'step':1,'inputmode':'numeric'}))
    def clean(self):
        data=super().clean()
        if not self.errors and not any(data.get(f'quantity_{p}') for p in self.positions):raise ValidationError('اختر كمية موجبة لبند واحد على الأقل.')
        return data
    def selections(self):return [dict(position=p,quantity=self.cleaned_data[f'quantity_{p}']) for p in self.positions if self.cleaned_data.get(f'quantity_{p}')]


class ApprovalForm(StyledForm):
    shift_id=ShiftChoice(label='وردية رد النقد',queryset=None)
    confirmed=forms.BooleanField(label='أؤكد صلاحية الأصناف للبيع وإعادتها ورد المبلغ المعروض معًا')
    reason=forms.CharField(label='سبب المرتجع ورد النقد',max_length=300)
    proposal=forms.CharField(widget=forms.HiddenInput,max_length=12000)
    def __init__(self,*args,shifts,**kwargs):
        super().__init__(*args,**kwargs)
        field=self.fields['shift_id'];field.queryset=shifts
        field.choices=[('',field.empty_label)]+[(str(row.pk),field.label_from_instance(row)) for row in shifts.only('id','register_snapshot','opened_at')]


class CorrectionForm(StyledForm):
    shift_id=ShiftChoice(label='وردية استلام النقد',queryset=None)
    confirmed=forms.BooleanField(label='أؤكد استلام النقد وسحب الأصناف لتصحيح المرتجع كاملًا')
    reason=forms.CharField(label='سبب تصحيح المرتجع',max_length=300)
    operation_key=forms.UUIDField(widget=forms.HiddenInput)
    def __init__(self,*args,shifts,**kwargs):
        super().__init__(*args,**kwargs)
        field=self.fields['shift_id'];field.queryset=shifts
        field.choices=[('',field.empty_label)]+[(str(row.pk),field.label_from_instance(row)) for row in shifts.only('id','register_snapshot','opened_at')]


def _attempt(form,operation):
    try:return operation()
    except ValidationError as error:form.add_error(None,' '.join(error.messages))
    except IntegrityError:form.add_error(None,'تعذّر إكمال المرتجع. حدّث الصفحة وراجع الكمية والنقد وحالة المستند.')


def _approval_context(request,data,token,bound=None):
    choices=shift_choices(request.user.pk,delivery_id=data['delivery_id'])
    form=ApprovalForm(bound,shifts=choices['shifts'],initial={'proposal':token})
    return dict(data=data,approval_form=form,can_approve=choices['register_ok'] and choices['shifts'].exists())


@require_http_methods(['GET','POST'])
@secured()
def return_review(request,delivery_id):
    context={}
    with transaction.atomic():
        try:data=review_return(request.user.pk,delivery_id=delivery_id)
        except ValidationError:return page(request,'sales/return_review.html',title='مراجعة المرتجع',active_page='billing',data=None,status=409)
        form=ReturnReviewForm(request.POST if request.method=='POST' else None,rows=data['rows'])
        if request.method=='POST' and form.is_valid():
            try:
                data=review_return(request.user.pk,delivery_id=delivery_id,selections=form.selections())
                token=make_proposal(request.user.pk,data,form.selections())
                # Review readers without payment.record retain read-only preview.
                try:context=_approval_context(request,data,token)
                except PermissionDenied:context={}
            except ValidationError as error:form.add_error(None,' '.join(error.messages))
    context.update(data=data,form=form)
    return page(request,'sales/return_review.html',title='مراجعة المرتجع',active_page='billing',status=422 if form.errors else 200,**context)


@require_POST
@secured()
def approve(request,delivery_id):
    with transaction.atomic():
        lock_access();_source(request.user.pk,delivery_id)
        try:proposal=read_proposal(request.user.pk,delivery_id,request.POST.get('proposal'))
        except ValidationError:
            return page(request,'sales/return_approval_error.html',title='تعذّر اعتماد المرتجع',active_page='billing',delivery_id=delivery_id,status=422)
        choices=shift_choices(request.user.pk,delivery_id=delivery_id,operation_key=proposal['key'])
        form=ApprovalForm(request.POST,shifts=choices['shifts'])
        data=None
        if form.is_valid():
            def perform():
                nonlocal data
                if not choices['previous']:
                    if proposal['expired']:raise ValidationError('انتهت مدة المراجعة؛ أعد معاينة المرتجع.')
                    data=review_return(request.user.pk,delivery_id=delivery_id,selections=proposal['lines'])
                    if data['return_version']!=proposal['version'] or value_hash(data)!=proposal['value']:
                        raise ValidationError('تغيرت المرتجعات أو القيمة منذ المراجعة؛ أعد المعاينة.')
                return post_sale_return(request.user.pk,delivery_id=delivery_id,shift_id=form.cleaned_data['shift_id'].pk,
                    lines=proposal['lines'],operation_key=proposal['key'],reason=form.cleaned_data['reason'],expected_version=proposal['version'])
            result=_attempt(form,perform)
            if result:return redirect('sales-return',return_id=result.pk)
    refresh_required=not choices['previous'] and (proposal['expired'] or data is not None and
        (data['return_version']!=proposal['version'] or value_hash(data)!=proposal['value']))
    return page(request,'sales/return_approval_error.html',title='تعذّر اعتماد المرتجع',active_page='billing',delivery_id=delivery_id,
        approval_form=form,data=data,refresh_required=refresh_required,status=422)


@require_GET
@secured()
def history(request,invoice_id):
    data=return_history(request.user.pk,invoice_id=invoice_id,page=request.GET.get('page'))
    return page(request,'sales/returns.html',title='سجل المرتجعات',active_page='billing',paging=_links(request,data['history'],'page'),**data)


@require_GET
@secured()
def detail(request,return_id):
    return page(request,'sales/return.html',title='تفاصيل المرتجع',active_page='billing',**return_detail(request.user.pk,return_id=return_id))


@require_http_methods(['GET','POST'])
@secured()
def correct(request,return_id):
    with transaction.atomic():
        data=return_detail(request.user.pk,return_id=return_id,writing=True)
        document=data['document']
        if document['original_id']:raise PermissionDenied
        try:key=uuid.UUID(request.POST.get('operation_key','')) if request.method=='POST' else None
        except (ValueError,TypeError):key=None
        choices=shift_choices(request.user.pk,delivery_id=document['delivery_id'],operation_key=key,correction_id=return_id)
        form=CorrectionForm(request.POST if request.method=='POST' else None,shifts=choices['shifts'],initial={'operation_key':uuid.uuid4()})
        if request.method=='POST' and form.is_valid():
            result=_attempt(form,lambda:reverse_sale_return(request.user.pk,return_id=return_id,shift_id=form.cleaned_data['shift_id'].pk,
                operation_key=form.cleaned_data['operation_key'],reason=form.cleaned_data['reason']))
            if result:return redirect('sales-return',return_id=result.pk)
    return page(request,'sales/return_correct.html',title='تصحيح المرتجع ورد النقد',active_page='billing',form=form,
        has_shifts=choices['shifts'].exists(),status=422 if form.errors else 200,**data)
