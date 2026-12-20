import uuid
from django import forms
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction, IntegrityError
from django.shortcuts import redirect
from django.views.decorators.http import require_GET, require_http_methods
from access.authorization import allowed, visible_branches, require
from access.services import lock_access
from workspace.forms import StyledForm
from workspace.views import page, secured
from .payment_sources import payment_source_status, revise_payment_source


class SourceForm(StyledForm):
    state=forms.ChoiceField(label='حالة المصدر',choices=[('configured','تعيين حساب'),('blocked','حظر المصدر')])
    account_code=forms.CharField(label='رمز حساب المصدر',max_length=30,required=False,
        help_text='حساب أصل تفصيلي مستقل بطبيعة مدينة. اتركه فارغًا عند الحظر.')
    reason=forms.CharField(label='سبب حفظ الإعداد',max_length=300)
    expected_version=forms.IntegerField(widget=forms.HiddenInput,min_value=0)
    operation_key=forms.UUIDField(widget=forms.HiddenInput)
    def clean(self):
        values=super().clean()
        if values.get('state')=='configured' and not values.get('account_code'):
            self.add_error('account_code','حدد رمز الحساب.')
        if values.get('state')=='blocked' and values.get('account_code'):
            self.add_error('account_code','امسح رمز الحساب لحظر المصدر.')
        return values


@require_GET
@secured()
def index(request):
    with transaction.atomic():
        lock_access();branches=visible_branches(request.user.pk,'supplier_payment.read')
        branches=branches.filter(pk__in=visible_branches(request.user.pk,'ledger.read').values('pk'))
        branch=branches.first()
        if branch is None:raise PermissionDenied
    return redirect('supplier-payment-source',branch_id=branch.pk,source_kind='bank')


@require_http_methods(['GET','POST'])
@secured()
def setup(request,branch_id,source_kind):
    with transaction.atomic():
        lock_access()
        if request.method=='POST':
            require(request.user.pk,'supplier_payment.configure')
            require(request.user.pk,'supplier_payment.read',[branch_id])
            require(request.user.pk,'ledger.read',[branch_id]);require(request.user.pk,'ledger.post',[branch_id])
        try:data=payment_source_status(request.user.pk,branch_id=branch_id,source_kind=source_kind,page=request.GET.get('page',1))
        except ValidationError:raise PermissionDenied from None
        can_configure=allowed(request.user.pk,'supplier_payment.configure') and allowed(request.user.pk,'ledger.post',[branch_id])
        if request.method=='POST' and not can_configure:raise PermissionDenied
        initial=dict(state=data['configuration']['state'] if data['configuration'] else 'configured',
            account_code=(data['configuration'].get('account') or {}).get('code','') if data['configuration'] else '',
            expected_version=data['version'],operation_key=uuid.uuid4())
        form=SourceForm(request.POST if request.method=='POST' else None,initial=initial) if can_configure else None
        if request.method=='POST' and form.is_valid():
            try:
                revise_payment_source(request.user.pk,branch_id=branch_id,source_kind=source_kind,
                    **(form.cleaned_data|{'account_code':form.cleaned_data['account_code'] or None}))
            except ValidationError as error:form.add_error(None,error)
            except IntegrityError:form.add_error(None,'تعذر حفظ الإعداد؛ حدّث الصفحة وراجع صلاحية الحساب واستقلاله.')
            else:return redirect('supplier-payment-source',branch_id=branch_id,source_kind=source_kind)
        options=list(visible_branches(request.user.pk,'supplier_payment.read').filter(
            pk__in=visible_branches(request.user.pk,'ledger.read').values('pk')).values('id','code','name')[:100])
    return page(request,'suppliers/payment_source.html',title='مصادر سداد الموردين',active_page='suppliers',
        form=form,can_configure=can_configure,branches=options,status=422 if form and form.errors else 200,**data)
