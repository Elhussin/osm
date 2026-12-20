"""Test-only exclusive work reservations; no fiscal counter, stamp or artifact release."""
import uuid
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction, connection
from access.authorization import require
from access.services import lock_access, audit
from finance.services import latest_profile
from .fiscal_preparations import fiscal_preparations_for, _prior
from .fiscal_xml import snapshot_digest
from .models import FiscalDocumentPreparation, FiscalPreparationAbandonment, InvoiceReversal, FiscalGenerationReservation, FiscalGenerationClaim
from .taxes import _request


def _preparation(actor_id, preparation_id, *, writing=False):
    try:
        row = fiscal_preparations_for(actor_id).select_related("invoice", "egs_preparation").get(pk=preparation_id)
    except (FiscalDocumentPreparation.DoesNotExist, ValueError, ValidationError):
        raise PermissionDenied from None
    if writing:
        require(actor_id, "invoice.confirm", [row.invoice.branch_id])
    return row


def _current_source(row):
    profile = latest_profile()
    if row.egs_preparation.deployment_scope != "test" or profile is None or profile.pk != row.egs_preparation.fiscal_profile_id:
        raise ValidationError("Only a current test-scope preparation may reserve work; production remains closed.")
    if FiscalPreparationAbandonment.objects.filter(preparation=row).exists() or InvoiceReversal.objects.filter(invoice_id=row.invoice_id).exists():
        raise ValidationError("Abandoned or reversed source cannot start/resume work.")
    if row.source_digest != row.invoice.snapshot_digest or snapshot_digest(row.invoice.snapshot) != row.source_digest:
        raise ValidationError("Preparation source digest mismatch.")


def generation_reservations_for(actor_id):
    return FiscalGenerationReservation.objects.filter(preparation__in=fiscal_preparations_for(actor_id)).order_by("created_at", "id")


def _reservation(actor_id, reservation_id, *, writing=False):
    try:
        row = generation_reservations_for(actor_id).select_related("preparation__invoice", "preparation__egs_preparation").get(pk=reservation_id)
    except (FiscalGenerationReservation.DoesNotExist, ValueError, ValidationError):
        raise PermissionDenied from None
    if writing:
        require(actor_id, "invoice.confirm", [row.preparation.invoice.branch_id])
    return row


@transaction.atomic
def reserve_generation_work(actor_id, *, preparation_id, operation_key, reason):
    lock_access()
    preparation = _preparation(actor_id, preparation_id, writing=True)
    request = _request(actor_id, operation_key, reason, kind="generation_reservation", preparation_id=str(preparation.pk))
    prior = _prior(FiscalGenerationReservation, request)
    if prior:
        return prior
    _current_source(preparation)
    if FiscalGenerationReservation.objects.filter(egs_preparation_id=preparation.egs_preparation_id).exists():
        raise ValidationError("This unit already has reserved work; resume it rather than allocating another slot.")
    child_key = uuid.uuid5(request[0], "generation-initial-claim")
    if FiscalGenerationClaim.objects.filter(operation_key=child_key).exists():
        raise ValidationError("Initial claim operation key is already used.")
    row = FiscalGenerationReservation.objects.create(preparation=preparation, egs_preparation_id=preparation.egs_preparation_id,
        operation_key=request[0], payload_digest=request[1], reason=request[2], created_by_id=actor_id)
    claim_request = _request(actor_id, child_key, reason, kind="generation_initial_claim", reservation_id=str(row.pk))
    FiscalGenerationClaim.objects.create(reservation=row, version=1, operation_key=child_key, payload_digest=claim_request[1], reason=request[2], created_by_id=actor_id)
    audit(actor_id, "sales.generation.reserved", row.pk)
    return row


@transaction.atomic
def resume_generation_work(actor_id, *, reservation_id, expected_version, operation_key, reason):
    lock_access()
    row = _reservation(actor_id, reservation_id, writing=True)
    if type(expected_version) is not int or not 1 <= expected_version < 2147483647:
        raise ValidationError("An explicit current recovery claim version is required.")
    request = _request(actor_id, operation_key, reason, kind="generation_resume", reservation_id=str(row.pk), expected_version=expected_version)
    prior = _prior(FiscalGenerationClaim, request)
    if prior:
        return prior  # A historical event, not authority to publish: the DB fence must still pass.
    _current_source(row.preparation)
    latest = row.claims.order_by("-version").first()
    if latest is None or latest.version != expected_version:
        raise ValidationError("Recovery claim changed; inspect the current reservation.")
    claim = FiscalGenerationClaim.objects.create(reservation=row, version=latest.version+1, previous_claim=latest,
        operation_key=request[0], payload_digest=request[1], reason=request[2], created_by_id=actor_id)
    audit(actor_id, "sales.generation.resumed", claim.pk)
    return claim


@transaction.atomic
def check_generation_claim(actor_id, *, reservation_id, claim_id):
    """Preflight only. Future artifact writes MUST invoke the DB fence in their own transaction."""
    lock_access()
    row = _reservation(actor_id, reservation_id, writing=True)
    _current_source(row.preparation)
    try:
        claim_id = uuid.UUID(str(claim_id))
    except (ValueError, TypeError, AttributeError):
        raise ValidationError("Invalid recovery claim UUID.") from None
    latest = row.claims.order_by("-version").first()
    if latest is None or latest.pk != claim_id:
        raise ValidationError("Recovery claim has been superseded.")
    with connection.cursor() as cursor:
        cursor.execute("SELECT sales_assert_generation_claim(%s,%s)", [row.pk, claim_id])
    return latest
