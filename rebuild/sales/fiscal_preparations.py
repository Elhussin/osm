"""Independent electronic preparation lifecycle; never fiscal generation or reporting."""
from datetime import date
from decimal import Decimal
import uuid
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from access.authorization import require
from access.services import lock_access, audit
from finance.services import latest_profile
from .egs_registry import egs_preparations_for
from .egs_contract import EgsIdentity, FiscalGenerationPlan, _uuid
from .fiscal_xml import checked_quote, snapshot_digest, FiscalContext, build_invoice_xml
from .invoices import invoices_for
from .models import Invoice, EgsUnitPreparation, FiscalDocumentPreparation, FiscalPreparationAbandonment, InvoiceReversal, FiscalGenerationReservation
from .taxes import _request


def fiscal_preparations_for(actor_id):
    require(actor_id, "provider.configure")
    return FiscalDocumentPreparation.objects.filter(invoice__in=invoices_for(actor_id)).order_by("-created_at", "-id")


def _source(actor_id, invoice_id):
    require(actor_id, "provider.configure")
    try:
        return invoices_for(actor_id).get(pk=invoice_id)
    except (Invoice.DoesNotExist, ValueError, ValidationError):
        raise PermissionDenied from None


def _prior(model, request):
    row = model.objects.filter(operation_key=request[0]).first()
    if row and row.payload_digest != request[1]:
        raise ValidationError("Operation key already used with different preparation data.")
    return row


@transaction.atomic
def prepare_fiscal_document(actor_id, *, invoice_id, egs_preparation_id, expected_source_digest, operation_key, reason, previous_preparation_id=None):
    lock_access()
    invoice = _source(actor_id, invoice_id)
    require(actor_id, "invoice.create", [invoice.branch_id])
    try:
        unit = egs_preparations_for(actor_id).get(pk=egs_preparation_id)
    except (EgsUnitPreparation.DoesNotExist, ValueError, ValidationError):
        raise PermissionDenied from None
    previous_preparation_id = _uuid(previous_preparation_id) if previous_preparation_id is not None else None
    request = _request(actor_id, operation_key, reason, kind="fiscal_document_preparation", invoice_id=str(invoice.pk),
        unit_id=str(unit.pk), expected_source_digest=expected_source_digest, previous_preparation_id=str(previous_preparation_id) if previous_preparation_id is not None else None)
    prior = _prior(FiscalDocumentPreparation, request)
    if prior:
        return prior
    profile = latest_profile()
    if unit.branch_id != invoice.branch_id or unit.fiscal_profile_id != invoice.fiscal_profile_id or profile is None or profile.pk != unit.fiscal_profile_id:
        raise ValidationError("Preparation unit and invoice must share the current branch/fiscal profile.")
    if InvoiceReversal.objects.filter(invoice=invoice).exists():
        raise ValidationError("A reversed accounting invoice cannot start a new electronic preparation.")
    if expected_source_digest != invoice.snapshot_digest or snapshot_digest(invoice.snapshot) != invoice.snapshot_digest:
        raise ValidationError("Source snapshot changed or is inconsistent.")
    quote = checked_quote(invoice.snapshot)
    if any(Decimal(quote["totals"][name]) != getattr(invoice, name) for name in ("net", "vat", "tax_inclusive", "payable_rounding", "payable")):
        raise ValidationError("Source financial headers do not match the immutable snapshot.")
    document = invoice.snapshot.get("document")
    if not document or document.get("id") != str(invoice.document_revision_id):
        raise ValidationError("An explicit fixed invoice document definition is required.")
    previous = None
    if previous_preparation_id is not None:
        try:
            previous = fiscal_preparations_for(actor_id).get(pk=previous_preparation_id, invoice=invoice)
        except (FiscalDocumentPreparation.DoesNotExist, ValueError, ValidationError):
            raise PermissionDenied from None
        if not FiscalPreparationAbandonment.objects.filter(preparation=previous).exists() or FiscalDocumentPreparation.objects.filter(previous_preparation=previous).exists():
            raise ValidationError("Only an abandoned preparation without a successor may be replaced.")
    elif FiscalDocumentPreparation.objects.filter(invoice=invoice).exists():
        raise ValidationError("The invoice already has a preparation history; select its abandoned predecessor.")
    identity = EgsIdentity(unit.company_id, unit.branch_id, unit.pk, unit.manufacturer, unit.model, unit.serial_id, unit.vat_number, unit.deployment_scope)
    plan = FiscalGenerationPlan(identity, invoice.pk, uuid.uuid4(), document["kind"], timezone.now().replace(microsecond=0))
    row = FiscalDocumentPreparation.objects.create(id=plan.document_uuid, invoice=invoice, egs_preparation=unit, previous_preparation=previous,
        kind=plan.kind, source_digest=invoice.snapshot_digest, planned_at=plan.issued_at,
        operation_key=request[0], payload_digest=request[1], reason=request[2], created_by_id=actor_id)
    audit(actor_id, "sales.fiscal.prepared", row.pk)
    return row


@transaction.atomic
def abandon_fiscal_preparation(actor_id, *, preparation_id, operation_key, reason):
    lock_access()
    try:
        preparation = fiscal_preparations_for(actor_id).select_related("invoice").get(pk=preparation_id)
    except (FiscalDocumentPreparation.DoesNotExist, ValueError, ValidationError):
        raise PermissionDenied from None
    require(actor_id, "invoice.confirm", [preparation.invoice.branch_id])
    request = _request(actor_id, operation_key, reason, kind="fiscal_preparation_abandonment", preparation_id=str(preparation.pk))
    prior = _prior(FiscalPreparationAbandonment, request)
    if prior:
        return prior
    if FiscalGenerationReservation.objects.filter(preparation=preparation).exists():
        raise ValidationError("Reserved preparation cannot be abandoned; recover its existing work instead.")
    if FiscalPreparationAbandonment.objects.filter(preparation=preparation).exists():
        raise ValidationError("Preparation has already been abandoned.")
    row = FiscalPreparationAbandonment.objects.create(preparation=preparation, operation_key=request[0], payload_digest=request[1], reason=request[2], created_by_id=actor_id)
    audit(actor_id, "sales.fiscal.preparation_abandoned", row.pk)
    return row


def fiscal_preparation_xml_candidate(actor_id, *, preparation_id, counter, previous_hash):
    try:
        row = fiscal_preparations_for(actor_id).select_related("invoice").get(pk=preparation_id)
    except (FiscalDocumentPreparation.DoesNotExist, ValueError, ValidationError):
        raise PermissionDenied from None
    if FiscalPreparationAbandonment.objects.filter(preparation=row).exists():
        raise ValidationError("Abandoned preparation cannot produce a candidate.")
    if FiscalGenerationReservation.objects.filter(preparation=row).exists():
        raise ValidationError("Reserved preparation cannot use caller-supplied diagnostic sequence values.")
    invoice = row.invoice
    if snapshot_digest(invoice.snapshot) != row.source_digest or row.source_digest != invoice.snapshot_digest:
        raise ValidationError("Preparation source digest mismatch.")
    doc = invoice.snapshot["document"]
    context = FiscalContext(document_id=invoice.display_number, document_uuid=str(row.pk), issued_at=row.planned_at, kind=row.kind,
        buyer=doc["buyer"] or None, supply_date=date.fromisoformat(doc["supply_date"]) if doc["supply_date"] else None,
        payment_means=doc["payment_means"] or None, counter=counter, previous_hash=previous_hash)
    return build_invoice_xml(invoice.snapshot, context)
