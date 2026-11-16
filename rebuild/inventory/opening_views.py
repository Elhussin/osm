from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import transaction,IntegrityError
from django.shortcuts import redirect
from django.utils import timezone
from django.views.decorators.http import require_GET,require_POST,require_http_methods
from access.services import lock_access
from workspace.forms import StyledForm
from workspace.views import page,secured
from .cost_setup import _branch
from .models import CostOpening
from .opening_read import opening_history,opening_detail
from .opening_review import opening_snapshot,review_opening
from .opening_posting import post_opening,reverse_opening,active_opening
from .opening_proposals import make_token,read_token,MAX_TOKEN


class ReviewForm(StyledForm):
    effective_on=forms.DateField(label='تاريخ الافتتاح',widget=forms.DateInput(attrs={'type':'date'},format='%Y-%m-%d'))
    reason=forms.CharField(label='سبب الافتتاح ومصدر القيم',max_length=300)
    proposal=forms.CharField(widget=forms.HiddenInput,max_length=MAX_TOKEN)

    def __init__(self,*args,snapshot,**kwargs):
        kwargs.setdefault('label_suffix','')
        super().__init__(*args,**kwargs)
        self.rows=[]
        for row in snapshot['lines']:
            key=row['variant_id'].replace('-','');sku=row['variant']['sku']
            self.fields['value_'+key]=forms.CharField(label='إجمالي تكلفة '+sku,max_length=19,
                widget=forms.TextInput(attrs={'class':'control','inputmode':'decimal'}))
            self.fields['zero_'+key]=forms.CharField(label='مبرر الصفر '+sku,max_length=300,required=False,
                widget=forms.TextInput(attrs={'class':'control'}))
            self.rows.append(dict(source=row,value=self['value_'+key],zero=self['zero_'+key]))

    def values(self):
        return [dict(variant_id=r['source']['variant_id'],value=self.cleaned_data[r['value'].name],
            zero_reason=self.cleaned_data[r['zero'].name]) for r in self.rows]


class ApprovalForm(StyledForm):
    proposal=forms.CharField(widget=forms.HiddenInput,max_length=MAX_TOKEN)
    confirmed=forms.BooleanField(label='أعتمد القيم وأوافق على إيقاف حركات المخزون والحجز في هذا الفرع')


class CorrectionForm(StyledForm):
    proposal=forms.CharField(widget=forms.HiddenInput,max_length=MAX_TOKEN)
    reason=forms.CharField(label='سبب تصحيح الافتتاح',max_length=300)
    confirmed=forms.BooleanField(label='أؤكد عكس قيمة الافتتاح وقيده واستئناف المخزون غير المقيم')


def _error(request,branch,message):
    return page(request,'inventory/opening_error.html',title='تعذّر إكمال افتتاح التكلفة',active_page='cost_setup',
        branch_id=branch,message=message,status=422)


def _attempt(form,fn):
    try:return fn()
    except ValidationError as error:form.add_error(None,' '.join(error.messages))
    except IntegrityError:form.add_error(None,'تعذّر إكمال العملية؛ حدّث المراجعة وافحص الفترة والكميات.')


@require_GET
@secured()
def history(request,branch_id):
    data=opening_history(request.user.pk,branch_id=branch_id,page=request.GET.get('page'))
    return page(request,'inventory/openings.html',title='افتتاح التكلفة ومطابقته',active_page='cost_setup',**data)


@require_http_methods(['GET','POST'])
@secured()
def review(request,branch_id):
    with transaction.atomic():
        lock_access();branch=_branch(request.user.pk,branch_id,writing=True)
        try:
            if request.method=='POST':
                envelope=read_token(request.user.pk,branch.pk,'snapshot',request.POST.get('proposal'))
                if envelope['expired']:raise ValidationError('انتهت مدة المراجعة؛ افتح لقطة جديدة.')
                snapshot=envelope['data']
            else:
                if active_opening(branch.pk):raise ValidationError('يوجد افتتاح نافذ؛ افتح سجله ومطابقته أولًا.')
                snapshot=opening_snapshot(request.user.pk,branch_id=branch.pk,effective_on=timezone.localdate())
                envelope=dict(key=None)
            token=request.POST.get('proposal') if request.method=='POST' else make_token(request.user.pk,branch.pk,'snapshot',snapshot)
        except ValidationError as error:return _error(request,branch.pk,' '.join(error.messages))
        form=ReviewForm(request.POST if request.method=='POST' else None,snapshot=snapshot,
            initial=dict(proposal=token,effective_on=timezone.localdate()))
        if request.method=='POST' and form.is_valid():
            result=_attempt(form,lambda:review_opening(request.user.pk,branch_id=branch.pk,
                effective_on=form.cleaned_data['effective_on'],snapshot=snapshot,values=form.values(),reason=form.cleaned_data['reason']))
            if result:
                proposal=result['proposal']
                try:token=make_token(request.user.pk,branch.pk,'post',proposal,key=envelope['key'])
                except ValidationError as error:form.add_error(None,' '.join(error.messages))
                else:return _preview(request,branch,proposal,ApprovalForm(initial=dict(proposal=token)))
    return page(request,'inventory/opening_review.html',title='مراجعة افتتاح التكلفة',active_page='cost_setup',
        branch_id=branch.pk,branch_name=branch.name,form=form,status=422 if form.errors else 200)


def _preview(request,branch,proposal,form):
    values={r['variant_id']:r for r in proposal['values']}
    rows=[dict(source=r,value=values[r['variant_id']]) for r in proposal['snapshot']['lines']]
    return page(request,'inventory/opening_preview.html',title='تأكيد افتتاح التكلفة',active_page='cost_setup',
        branch_id=branch.pk,branch_name=branch.name,data=proposal,rows=rows,form=form,status=422 if form.errors else 200)


@require_POST
@secured()
def approve(request,branch_id):
    with transaction.atomic():
        lock_access();branch=_branch(request.user.pk,branch_id,writing=True)
        try:envelope=read_token(request.user.pk,branch.pk,'post',request.POST.get('proposal'))
        except ValidationError as error:return _error(request,branch.pk,' '.join(error.messages))
        data=envelope['data'];form=ApprovalForm(request.POST)
        if form.is_valid():
            def perform():
                previous=CostOpening.objects.filter(branch=branch,operation_key=envelope['key']).exists()
                if envelope['expired'] and not previous:raise ValidationError('انتهت مدة التأكيد؛ أعد المراجعة.')
                return post_opening(request.user.pk,branch_id=branch.pk,effective_on=data['snapshot']['effective_on'],
                    snapshot=data['snapshot'],values=data['values'],reason=data['reason'],operation_key=envelope['key'])
            row=_attempt(form,perform)
            if row:
                messages.success(request,'طلب الافتتاح محفوظ؛ راجع حالته الحالية والمطابقة أدناه.')
                return redirect('cost-opening-detail',branch_id=branch.pk,opening_id=row.pk)
    return _preview(request,branch,data,form)


@require_GET
@secured()
def detail(request,branch_id,opening_id):
    with transaction.atomic():
        data=opening_detail(request.user.pk,branch_id=branch_id,opening_id=opening_id)
        form=None
        if data['can_correct']:
            token=make_token(request.user.pk,branch_id,'reverse',dict(opening_id=str(opening_id),day=timezone.localdate().isoformat()))
            form=CorrectionForm(initial=dict(proposal=token))
    return page(request,'inventory/opening_detail.html',title='مطابقة افتتاح التكلفة',active_page='cost_setup',form=form,**data)


@require_POST
@secured()
def correct(request,branch_id,opening_id):
    with transaction.atomic():
        lock_access();branch=_branch(request.user.pk,branch_id,writing=True)
        # Source read remains possible after correction for exact authorized request recovery.
        data=opening_detail(request.user.pk,branch_id=branch.pk,opening_id=opening_id,writing=True)
        try:
            envelope=read_token(request.user.pk,branch.pk,'reverse',request.POST.get('proposal'))
            if envelope['data']['opening_id']!=str(opening_id):raise ValidationError('المراجعة تخص افتتاحًا آخر.')
        except ValidationError as error:return _error(request,branch.pk,' '.join(error.messages))
        form=CorrectionForm(request.POST)
        if form.is_valid():
            def perform():
                previous=CostOpening.objects.filter(branch=branch,operation_key=envelope['key']).exists()
                if envelope['expired'] and not previous:raise ValidationError('انتهت مدة التصحيح؛ أعد فتح المصدر.')
                return reverse_opening(request.user.pk,branch_id=branch.pk,opening_id=opening_id,
                    effective_on=envelope['data']['day'],operation_key=envelope['key'],reason=form.cleaned_data['reason'])
            row=_attempt(form,perform)
            if row:
                messages.success(request,'طلب التصحيح محفوظ؛ حالة المصدر والمطابقة أدناه.')
                return redirect('cost-opening-detail',branch_id=branch.pk,opening_id=opening_id)
    return page(request,'inventory/opening_detail.html',title='مطابقة افتتاح التكلفة',active_page='cost_setup',
        form=form,status=422,**data)
