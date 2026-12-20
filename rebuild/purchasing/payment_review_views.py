from decimal import Decimal
from django import forms
from django.core.exceptions import ValidationError
from django.http import HttpResponseBadRequest
from django.views.decorators.http import require_http_methods
from access.authorization import allowed
from workspace.forms import StyledForm
from workspace.views import secured,page
from .payment_review import payment_entry,review_supplier_payment
from .payment_views import ConfirmForm,confirmation_token


class PaymentReviewForm(StyledForm):
    source_kind=forms.ChoiceField(label='مصدر الدفعة المقترحة',choices=[('bank','البنك'),('treasury','الخزينة المستقلة')])
    proposed_amount=forms.DecimalField(label='مبلغ الدفعة المقترحة',max_digits=18,decimal_places=2,min_value=Decimal('0.01'))
    reference=forms.CharField(label='مرجع الدفعة المقترحة',max_length=100)
    reason=forms.CharField(label='سبب الدفعة المقترحة',max_length=300)


@require_http_methods(['GET','POST'])
@secured()
def prepare(request,branch_id,purchase_id):
    try:data=payment_entry(request.user.pk,branch_id=branch_id,purchase_id=purchase_id)
    except ValidationError as error:return HttpResponseBadRequest(' '.join(error.messages))
    form=PaymentReviewForm(request.POST if request.method=='POST' else None,
        initial=dict(source_kind='bank',proposed_amount=data['invoice']['outstanding'])) if data['invoice']['outstanding']>0 else None
    review=None;confirm_form=None;insufficient_funds=False
    if request.method=='POST' and form is not None and form.is_valid():
        try:review=review_supplier_payment(request.user.pk,branch_id=branch_id,purchase_id=purchase_id,**form.cleaned_data)
        except ValidationError as error:form.add_error(None,error)
        if review:
            insufficient_funds=review['book_balance']<review['proposed_amount']
            if not insufficient_funds and allowed(request.user.pk,'supplier_payment.record',[branch_id]) and allowed(request.user.pk,'ledger.post',[branch_id]):
                confirm_form=ConfirmForm(initial=dict(review_token=confirmation_token(request.user.pk,branch_id,purchase_id,
                    review,review['reference'],review['reason'])))
    return page(request,'suppliers/payment_review.html',title='تجهيز سداد المورد',active_page='suppliers',
        form=form,review=review,confirm_form=confirm_form,insufficient_funds=insufficient_funds,status=422 if form and form.errors else 200,**data)
