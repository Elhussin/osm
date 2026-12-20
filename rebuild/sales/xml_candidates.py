from decimal import Decimal
from django.core.exceptions import ValidationError, PermissionDenied
from .invoices import invoices_for
from .models import Invoice
from .fiscal_xml import FiscalContext, build_invoice_xml, snapshot_digest


def invoice_xml_candidate(actor_id, *, invoice_id, counter, previous_hash, qr=None):
    """Internal read-only serialization boundary; EGS state is not accepted over HTTP."""
    try:
        invoice = invoices_for(actor_id).get(pk=invoice_id)
    except (Invoice.DoesNotExist, ValueError, ValidationError):
        raise PermissionDenied from None
    snapshot = invoice.snapshot
    if snapshot_digest(snapshot) != invoice.snapshot_digest:
        raise ValidationError("بصمة لقطة المستند لا تطابق محتواه.")
    document = snapshot.get("document")
    if not document or not invoice.document_revision_id or document.get("id") != str(invoice.document_revision_id):
        raise ValidationError("المستند التاريخي بلا تعريف ضريبي صريح؛ لا يصنف تلقائيًا أو يعاد كتابة تاريخه.")
    totals = snapshot["quote"]["totals"]
    if any(Decimal(totals[field]) != getattr(invoice, field) for field in ("net", "vat", "tax_inclusive", "payable_rounding", "payable")):
        raise ValidationError("رؤوس المستند لا تطابق لقطة XML.")
    from datetime import date
    context = FiscalContext(document_id=invoice.display_number, document_uuid=str(invoice.pk), issued_at=invoice.created_at.replace(microsecond=0),
        kind=document["kind"], buyer=document["buyer"] if document["kind"] == "standard" else None,
        supply_date=date.fromisoformat(document["supply_date"]) if document["supply_date"] else None, payment_means=document["payment_means"] or None,
        counter=counter, previous_hash=previous_hash, qr=qr)
    return build_invoice_xml(snapshot, context)
