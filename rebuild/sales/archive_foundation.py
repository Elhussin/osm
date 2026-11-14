"""Audited genesis and server-selected proposals. Archive writes stay SQL-closed."""
from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from access.authorization import current_company, require
from access.services import lock_access, audit
from .artifact_candidates import load_artifact_candidate
from .artifact_proofs import _source
from .egs_registry import egs_preparations_for
from .finalization_contract import ChainKey, ChainHead, GenerationBinding, CandidateBinding, WorkClaim, propose_finalization
from .generation_reservations import check_generation_claim
from .models import EgsUnitPreparation, FiscalArchiveHead
from .taxes import _request
from .verification_context import verification_context_for, VerificationContextUnavailable


def _unit(actor_id, unit_id):
    try:
        unit = egs_preparations_for(actor_id).get(pk=unit_id, deployment_scope='test')
    except (EgsUnitPreparation.DoesNotExist, ValueError, ValidationError):
        raise PermissionDenied from None
    require(actor_id, 'invoice.confirm', [unit.branch_id])
    return unit


@transaction.atomic
def initialize_archive_head(actor_id, *, unit_id, operation_key, reason):
    lock_access()
    unit = _unit(actor_id, unit_id)
    require(actor_id, 'company.manage')
    key, fingerprint, reason = _request(actor_id, operation_key, reason, kind='archive_genesis', unit_id=str(unit.pk))
    if key.int == 0:
        raise ValidationError('An explicit non-nil operation key is required.')
    prior = FiscalArchiveHead.objects.filter(operation_key=key).first()
    if prior:
        if prior.payload_digest != fingerprint:
            raise ValidationError('Operation key has different archive genesis content.')
        return prior
    if FiscalArchiveHead.objects.filter(pk=unit.pk).exists():
        raise ValidationError('Archive head already initialized; no counter reset is permitted.')
    row = FiscalArchiveHead.objects.create(egs_preparation=unit, operation_key=key, payload_digest=fingerprint,
                                          reason=reason, created_by_id=actor_id)
    audit(actor_id, 'sales.archive.genesis_initialized', row.pk)
    return row


def archive_proposal_for(actor_id, *, reservation_id, claim_id, candidate_id):
    """Read-only planning; no caller hashes/head/context/approval accepted."""
    if connection.in_atomic_block:
        raise ValidationError('Archive context selection must start outside a database transaction.')
    context = verification_context_for(actor_id, reservation_id=reservation_id, claim_id=claim_id, candidate_id=candidate_id)
    with transaction.atomic():
        lock_access()
        candidate = load_artifact_candidate(actor_id, reservation_id=reservation_id, claim_id=claim_id, candidate_id=candidate_id)
        claim = check_generation_claim(actor_id, reservation_id=reservation_id, claim_id=claim_id)
        source, _, _ = _source(candidate)
        reservation = source.reservation
        preparation = reservation.preparation
        unit = preparation.egs_preparation
        if (context.company_id != str(current_company().pk) or context.egs_preparation_id != str(unit.pk)
                or context.manifest_sha256 != settings.VERIFICATION_MANIFEST_SHA256):
            raise VerificationContextUnavailable('Archive context changed before binding.')
        try:
            head = FiscalArchiveHead.objects.select_for_update().get(pk=unit.pk)
        except FiscalArchiveHead.DoesNotExist:
            raise ValidationError('Initialize the test archive head before planning completion.') from None
        key = ChainKey(unit.company_id, unit.branch_id, unit.pk)
        value = GenerationBinding(key, reservation.pk, source.pk, preparation.pk, preparation.invoice_id, preparation.kind,
                                  preparation.source_digest, source.source_sha256, source.counter, source.previous_hash)
        binding = CandidateBinding(value, candidate.pk, candidate.raw_sha256, candidate.canonical_sha256, context.manifest_sha256)
        current = WorkClaim(reservation.pk, claim.pk, claim.version)
        return propose_finalization(ChainHead(key, head.counter, head.last_archive_id, head.canonical_sha256), binding,
                                    attempt_claim=current, current_claim=current, unfinished_reservation_id=reservation.pk)
