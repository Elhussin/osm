from copy import deepcopy
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from access.authorization import require
from access.services import lock_access, audit
from finance.setup_services import _version, _date
from .billing_preview import billing_orders_for
from .fiscal_xml import document_data
from .models import InvoiceDocumentRevision, SaleOrder, Invoice
from .taxes import _request


def document_snapshot(revision):
    return dict(id=str(revision.pk), version=revision.version, **document_data(revision.kind, deepcopy(revision.buyer), revision.supply_date, revision.payment_means))


@transaction.atomic
def prepare_invoice_document(actor_id, *, order_id, expected_version, expected_order_version, kind, buyer, supply_date=None, payment_means="", operation_key, reason):
    lock_access()
    try:
        order = billing_orders_for(actor_id).get(pk=order_id)
    except (SaleOrder.DoesNotExist, ValueError, ValidationError):
        raise PermissionDenied from None
    require(actor_id, "invoice.create", [order.branch_id])
    if type(expected_version) is not int or not 0 <= expected_version < 2147483647:
        raise ValidationError("إصدار إعداد المستند غير صالح.")
    order_version = _version(expected_order_version)
    supply_date = _date(supply_date) if supply_date is not None else None
    values = document_data(kind, buyer, supply_date, payment_means)
    request = _request(actor_id, operation_key, reason, kind="invoice_document", order_id=str(order.pk), expected_version=expected_version, expected_order_version=order_version, document=values)
    prior = InvoiceDocumentRevision.objects.filter(operation_key=request[0]).first()
    if prior:
        if prior.payload_digest != request[1]:
            raise ValidationError("مفتاح العملية مستخدم بمحتوى مختلف.")
        return prior
    latest = order.document_revisions.order_by("-version").first()
    if order.version != order_version or (latest.version if latest else 0) != expected_version or Invoice.objects.filter(order=order).exists():
        raise ValidationError("تغير الطلب أو إعداد المستند أو ارتبط بفاتورة؛ حدّث الصفحة.")
    revision = InvoiceDocumentRevision.objects.create(order=order, version=expected_version+1, order_version=order_version, kind=kind, buyer=deepcopy(buyer),
        supply_date=supply_date, payment_means=payment_means, operation_key=request[0], payload_digest=request[1], reason=request[2], created_by_id=actor_id)
    audit(actor_id, "sales.invoice.document_prepared", revision.pk)
    return revision
