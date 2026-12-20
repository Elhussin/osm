import uuid
from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import transaction,IntegrityError
from django.shortcuts import redirect
from django.utils import timezone
from django.views.decorators.http import require_GET,require_http_methods
from access.authorization import visible_branches,allowed
from access.services import lock_access
from finance.models import Account
from sales.models import CashRegister
from workspace.forms import StyledForm
from workspace.views import secured,page
from .cost_setup import ROLES,revise_cost_setup,cost_setup_status,_branch

LABELS={
    'inventory_asset':'حساب المخزون',
    'supplier_payable':'حساب ذمة الموردين',
    'cogs':'حساب تكلفة المبيعات',
    'opening_offset':'حساب مقابل الافتتاح',
    'rounding':'حساب فروق التقريب',
    'input_vat':'حساب ضريبة المدخلات الاختياري',
}
STATES={'opening_frozen':'افتتاح مرحّل؛ حركات مخزون الفرع متوقفة مؤقتًا','missing':'لم يُحفظ إعداد بعد','blocked':'الإعداد محظور','scheduled':'إعداد بتاريخ لاحق',
        'needs_review':'الإعداد يحتاج مراجعة','configured_unposted':'إعداد محفوظ؛ الافتتاح غير معتمد'}


def branches_for(actor):
    return visible_branches(actor,'cost.read').filter(pk__in=visible_branches(actor,'ledger.read')).order_by('code','id')


class IntentForm(StyledForm):
    effective_on=forms.DateField(label='تاريخ الإعداد',widget=forms.DateInput(attrs={'type':'date'},format='%Y-%m-%d'))
    reason=forms.CharField(label='سبب الإعداد',max_length=300)
    expected_version=forms.IntegerField(min_value=0,max_value=2147483646,widget=forms.HiddenInput)
    operation_key=forms.UUIDField(widget=forms.HiddenInput)


class SetupForm(IntentForm):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        for role,label in LABELS.items():
            self.fields[role]=forms.CharField(label=label,max_length=30,required=role!='input_vat',
                widget=forms.TextInput(attrs={'class':'control','list':'cost-suggest-'+role,'autocomplete':'off'}))
        self.fields['input_vat'].help_text='ربط حساب فقط؛ أهلية استرداد الضريبة تُراجع بصورة مستقلة.'
        self.order_fields(['effective_on',*LABELS,'reason','expected_version','operation_key'])


class BlockForm(IntentForm):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['effective_on'].label='تاريخ تسجيل الحظر'
        self.fields['reason'].label='سبب الحظر'
        for name in ('effective_on','reason'):
            self.fields[name].widget.attrs['aria-label']=self.fields[name].label


def suggestions():
    rows=list(Account.objects.filter(active=True,is_group=False)
        .exclude(pk__in=CashRegister.objects.values('cash_account_id'))
        .order_by('code').values('code','name','kind','normal_side')[:500])
    return [dict(role=role,rows=[r for r in rows if (r['kind'],r['normal_side'])==kind][:100]) for role,kind in ROLES.items()]


@require_GET
@secured()
def index(request):
    with transaction.atomic():
        lock_access();branches=branches_for(request.user.pk)
        requested=request.GET.get('branch')
        if requested:
            selected=_branch(request.user.pk,requested)
        else:
            try:selected=branches.filter(pk=request.session.get('selected_branch')).first() if request.session.get('selected_branch') else None
            except (ValidationError,ValueError):selected=None
            selected=selected or branches.first()
            if selected is None:raise PermissionDenied
    return redirect('cost-setup-branch',branch_id=selected.pk)


@require_http_methods(['GET','POST'])
@secured()
def workspace(request,branch_id):
    with transaction.atomic():
        lock_access();selected=_branch(request.user.pk,branch_id,writing=request.method=='POST')
        data=cost_setup_status(request.user.pk,branch_id=selected.pk,page=request.GET.get('page'))
        branch_options=list(branches_for(request.user.pk).values('id','code','name')[:100])
        if selected.pk not in {r['id'] for r in branch_options}:
            branch_options.append(dict(id=selected.pk,code=selected.code,name=selected.name))
        editable=not data['opening'] and allowed(request.user.pk,'cost.configure') and all(
            allowed(request.user.pk,action,[selected.pk]) for action in ('ledger.post','stock.read'))
        config=data['configuration'];version=config['version'] if config else 0
        day=config['effective_on'] if config else timezone.localdate()
        initial=dict(effective_on=day,expected_version=version,operation_key=uuid.uuid4())
        if config:initial.update({role:config['accounts'][role]['code'] if config['accounts'][role] else '' for role in ROLES})
        action=request.POST.get('action') if request.method=='POST' else None
        setup=SetupForm(request.POST if action=='configure' else None,prefix='setup',initial=initial) if editable else None
        block=BlockForm(request.POST if action=='block' else None,prefix='block',
            initial=dict(effective_on=timezone.localdate(),expected_version=version,operation_key=uuid.uuid4())) if editable else None
        action_error=None
        if request.method=='POST':
            form=setup if action=='configure' else block if action=='block' else None
            if form is None:action_error='اختر إجراء إعداد معروفًا.'
            elif form.is_valid():
                values=form.cleaned_data
                codes={role:values[role] for role in ROLES} if action=='configure' else dict.fromkeys(ROLES)
                try:
                    result=revise_cost_setup(request.user.pk,branch_id=selected.pk,expected_version=values['expected_version'],
                        effective_on=values['effective_on'],state='configured' if action=='configure' else 'blocked',
                        account_codes=codes,operation_key=values['operation_key'],reason=values['reason'])
                except ValidationError as error:form.add_error(None,' '.join(error.messages))
                except IntegrityError:form.add_error(None,'تعذّر الحفظ. حدّث الصفحة وراجع الحسابات والفترة.')
                else:
                    messages.success(request,f'الطلب محفوظ بالإصدار {result.version}. الحالة الحالية معروضة أدناه؛ لم يُفعّل التقييم أو الترحيل.')
                    return redirect('cost-setup-branch',branch_id=selected.pk)
        account_rows=[dict(label=label,account=config['accounts'][role]) for role,label in LABELS.items()] if config else []
        history=data['history']
        history.object_list=[record|{'label':'إعداد محفوظ' if record['state']=='configured' else 'حظر محفوظ'} for record in history]
        invalid=bool(action_error or setup and setup.errors or block and block.errors)
        context=dict(data=data,selected=selected.pk,branches=branch_options,setup_form=setup,block_form=block,
            suggestions=suggestions() if editable else [],account_rows=account_rows,state_label=STATES[data['state']],
            action_error=action_error,editable=editable)
    return page(request,'inventory/cost_setup.html',title='إعداد حسابات التكلفة',active_page='cost_setup',
                status=422 if invalid else 200,**context)
