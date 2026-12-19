import uuid
from django import forms
from django.core.exceptions import ValidationError,PermissionDenied
from django.db import IntegrityError
from django.shortcuts import redirect
from django.views.decorators.http import require_http_methods
from workspace.forms import StyledForm
from workspace.views import secured,page
from access.authorization import require
from .orders import order_detail
from .credit import review_credit,reserve_credit,release_credit


class CreditForm(StyledForm):
    action=forms.ChoiceField(choices=[('reserve','reserve'),('release','release')],widget=forms.HiddenInput)
    reason=forms.CharField(label='سبب الإجراء الائتماني',max_length=300)
    expected_version=forms.IntegerField(widget=forms.HiddenInput,min_value=1)
    operation_key=forms.UUIDField(widget=forms.HiddenInput)


@require_http_methods(['GET','POST'])
@secured()
def review(request,branch_id,customer_id,order_id):
    data=order_detail(request.user.pk,branch_id=branch_id,customer_id=customer_id,order_id=order_id)
    action=request.POST.get('action') if request.method=='POST' else ('release' if data['state']=='credit_reserved' else 'reserve')
    if action not in ('reserve','release'):raise PermissionDenied
    releasing=action=='release'
    require(request.user.pk,'trade_credit.release' if releasing else 'trade_credit.reserve',[branch_id])
    error='';eligible=False
    if releasing:eligible=True
    else:
        try:review_credit(request.user.pk,branch_id=branch_id,customer_id=customer_id,order_id=order_id);eligible=True
        except ValidationError as exc:error='؛ '.join(exc.messages)
    form=CreditForm(request.POST if request.method=='POST' else None,initial=dict(action=action,expected_version=data['version'],operation_key=uuid.uuid4()))
    if request.method=='POST' and form.is_valid():
        try:
            if releasing:
                release_credit(request.user.pk,branch_id=branch_id,customer_id=customer_id,order_id=order_id,
                    operation_key=form.cleaned_data['operation_key'],reason=form.cleaned_data['reason'])
            else:reserve_credit(request.user.pk,branch_id=branch_id,customer_id=customer_id,order_id=order_id,
                **{k:form.cleaned_data[k] for k in ('expected_version','operation_key','reason')})
        except ValidationError as exc:form.add_error(None,'؛ '.join(exc.messages))
        except IntegrityError:form.add_error(None,'تغيرت حالة الائتمان أو الطلب؛ حدّث الصفحة وراجع البيانات.')
        else:return redirect('trade-order',branch_id=branch_id,customer_id=customer_id,order_id=order_id)
    return page(request,'wholesale/credit.html',title='مراجعة حجز الائتمان',active_page='trade_customers',
        branch_id=branch_id,customer_id=customer_id,order_id=order_id,order=data,form=form,releasing=releasing,
        eligible=eligible,error=error,status=422 if form.errors else 200)
