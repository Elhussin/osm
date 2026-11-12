"""Preserve exact candidate bytes, never confer cryptographic or issuance approval."""
import hashlib
from types import SimpleNamespace
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from access.services import lock_access, audit
from .canonical_hash import canonical_invoice_hash, CanonicalizerUnavailable, MAX_XML
from .generation_hashes import load_generation_hash, _checked_result
from .fiscal_preparations import _prior
from .models import FiscalArtifactCandidate
from .taxes import _request


@transaction.atomic
def load_artifact_candidate(actor_id, *, reservation_id, claim_id, candidate_id):
    source = load_generation_hash(actor_id, reservation_id=reservation_id, claim_id=claim_id)
    try:
        return FiscalArtifactCandidate.objects.get(pk=candidate_id, generation_hash=source)
    except (FiscalArtifactCandidate.DoesNotExist, ValueError, ValidationError):
        raise PermissionDenied from None


def stage_artifact_candidate(actor_id, *, reservation_id, claim_id, xml, operation_key, reason, executable="/usr/bin/xmllint"):
    if connection.in_atomic_block:
        raise CanonicalizerUnavailable("Artifact candidate hashing must start outside a database transaction.")
    if not isinstance(xml, bytes) or not 1 <= len(xml) <= MAX_XML:
        raise ValidationError("Bounded XML bytes are required; no imported hash report accepted.")
    raw_hash = hashlib.sha256(xml).hexdigest()
    with transaction.atomic():
        source = load_generation_hash(actor_id, reservation_id=reservation_id, claim_id=claim_id)
        request = _request(actor_id, operation_key, reason, kind="artifact_candidate", generation_hash_id=str(source.pk),
            claim_id=str(claim_id), raw_sha256=raw_hash)
        prior = _prior(FiscalArtifactCandidate, request)
        if prior:
            return prior
    result = canonical_invoice_hash(xml, executable=executable)
    # Validate engine metadata/raw binding without substituting the source bytes.
    _checked_result(result, SimpleNamespace(source_sha256=raw_hash, unsigned_xml=xml))
    if result.canonical_sha256 != source.canonical_sha256 or result.invoice_hash != source.invoice_hash:
        raise ValidationError("Candidate canonical content differs from the immutable generation input.")
    with transaction.atomic():
        lock_access()
        current = load_generation_hash(actor_id, reservation_id=reservation_id, claim_id=claim_id)
        if current.pk != source.pk or current.canonical_sha256 != result.canonical_sha256:
            raise ValidationError("Generation hash changed during candidate processing.")
        prior = _prior(FiscalArtifactCandidate, request)
        if prior:
            return prior
        row = FiscalArtifactCandidate.objects.create(generation_hash=current, recorded_claim_id=claim_id, xml=xml,
            raw_sha256=raw_hash, canonical_sha256=result.canonical_sha256, engine_version=result.engine_version,
            engine_sha256=result.engine_sha256, operation_key=request[0], payload_digest=request[1], reason=request[2], created_by_id=actor_id)
        audit(actor_id, "sales.artifact.candidate_staged", row.pk)
        return row
