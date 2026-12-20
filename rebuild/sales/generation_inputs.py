"""Durable first test-document inputs, never a signed/final fiscal artifact."""
from datetime import date
import hashlib
from django.core.exceptions import ValidationError
from django.db import transaction
from access.services import lock_access, audit
from .fiscal_preparations import _prior
from .fiscal_xml import FiscalContext, FIRST_PIH, build_invoice_xml
from .generation_reservations import _reservation, check_generation_claim
from .models import FiscalGenerationInput
from .taxes import _request


@transaction.atomic
def allocate_generation_input(actor_id, *, reservation_id, claim_id, operation_key, reason):
    lock_access()
    reservation = _reservation(actor_id, reservation_id, writing=True)
    claim = check_generation_claim(actor_id, reservation_id=reservation.pk, claim_id=claim_id)
    request = _request(actor_id, operation_key, reason, kind="generation_input", reservation_id=str(reservation.pk), claim_id=str(claim_id))
    prior = _prior(FiscalGenerationInput, request)
    if prior:
        return prior
    if FiscalGenerationInput.objects.filter(reservation=reservation).exists():
        raise ValidationError("Input already allocated; recover the existing immutable input.")
    preparation = reservation.preparation
    invoice = preparation.invoice
    doc = invoice.snapshot["document"]
    context = FiscalContext(document_id=invoice.display_number, document_uuid=str(preparation.pk), issued_at=preparation.planned_at,
        kind=preparation.kind, buyer=doc["buyer"] or None,
        supply_date=date.fromisoformat(doc["supply_date"]) if doc["supply_date"] else None,
        payment_means=doc["payment_means"] or None, counter=1, previous_hash=FIRST_PIH)
    xml = build_invoice_xml(invoice.snapshot, context)
    row = FiscalGenerationInput.objects.create(reservation=reservation, allocated_claim=claim, counter=1, previous_hash=FIRST_PIH,
        unsigned_xml=xml, source_sha256=hashlib.sha256(xml).hexdigest(), operation_key=request[0], payload_digest=request[1],
        reason=request[2], created_by_id=actor_id)
    audit(actor_id, "sales.generation.input_allocated", row.pk)
    return row


@transaction.atomic
def load_generation_input(actor_id, *, reservation_id, claim_id):
    """Use after recovery; rechecks authorization/source/live claim, allocates nothing."""
    check_generation_claim(actor_id, reservation_id=reservation_id, claim_id=claim_id)
    try:
        return FiscalGenerationInput.objects.get(reservation_id=reservation_id)
    except FiscalGenerationInput.DoesNotExist:
        raise ValidationError("Generation input has not been allocated.") from None
