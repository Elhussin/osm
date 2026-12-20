from django.core.exceptions import ValidationError
from django.views.decorators.http import require_GET
from workspace.views import secured,page
from .invoice_review import preview_invoice
from .invoice_views import InvoiceActionForm
from access.authorization import allowed
import uuid


@require_GET
@secured()
def review(request,branch_id,customer_id,order_id):
    try:proposal=preview_invoice(request.user.pk,branch_id=branch_id,customer_id=customer_id,order_id=order_id)
    except ValidationError as exc:
        return page(request,'wholesale/invoice_review.html',title='مراجعة فاتورة الجملة الآجلة',active_page='trade_customers',
            branch_id=branch_id,customer_id=customer_id,order_id=order_id,error='؛ '.join(exc.messages),status=422)
    return page(request,'wholesale/invoice_review.html',title='مراجعة فاتورة الجملة الآجلة',active_page='trade_customers',proposal=proposal,
        branch_id=branch_id,customer_id=customer_id,order_id=order_id,form=InvoiceActionForm(initial=dict(operation_key=uuid.uuid4())),
        can_post_accounting=allowed(request.user.pk,'trade_invoice.post',[branch_id]) and allowed(request.user.pk,'ledger.post',[branch_id]))
