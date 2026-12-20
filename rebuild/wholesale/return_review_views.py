from django import forms
from django.core.exceptions import ValidationError
from django.views.decorators.http import require_GET
from workspace.forms import StyledForm
from workspace.views import secured,page
from .return_review import review_return
from access.authorization import allowed
from .return_views import ReturnPostForm
import uuid


class ReturnReviewForm(StyledForm):
    quantity=forms.IntegerField(label='كمية المرتجع المقترحة',min_value=1,max_value=1000000,initial=1)


@require_GET
@secured()
def review(request,branch_id,customer_id,delivery_id):
    error='';proposal=None
    form=ReturnReviewForm(request.GET or None)
    try:proposal=review_return(request.user.pk,branch_id=branch_id,customer_id=customer_id,delivery_id=delivery_id,quantity=request.GET.get('quantity','1'))
    except ValidationError as exc:error='؛ '.join(exc.messages)
    return page(request,'wholesale/return_review.html',title='مراجعة مرتجع الجملة',active_page='trade_customers',branch_id=branch_id,customer_id=customer_id,delivery_id=delivery_id,
        form=form,review=proposal,error=error,status=422 if error else 200,
        can_record=proposal is not None and all(allowed(request.user.pk,a,[branch_id]) for a in ('trade_return.record','stock.receive','ledger.post')),
        post_form=ReturnPostForm(initial=dict(quantity=proposal['quantity'],expected_line_before=proposal['line_before'],expected_delivery_before=proposal['delivery_before'],operation_key=uuid.uuid4())) if proposal else None)
