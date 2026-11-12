"""Local diagnostic attempts for exact staged bytes; never finalization approval."""
from datetime import datetime, timezone
import hashlib
import re
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from access.services import lock_access, audit
from .artifact_candidates import load_artifact_candidate
from .fiscal_preparations import _prior
from .models import FiscalArtifactValidation
from .sdk_validation import SDKUnavailable, SDKResult, validate_xml
from .taxes import _request


def _diagnostic(xml, *, candidate, previous_hash, kind, sdk_root, java, certificate):
    required = ["XSD", "EN", "KSA", "PIH"] + (["QR", "SIGNATURE"] if kind == "simplified" else [])
    report = dict(candidate_id=str(candidate.pk), xml_sha256=candidate.raw_sha256, xml_bytes=len(xml),
        checked_at=datetime.now(timezone.utc).isoformat(), status="blocked", sdk_version=None, sdk_hashes={}, exit_code=None,
        global_result=None, stages={}, codes=[], protocol_valid=False, required_stages=required,
        certificate_sha256=hashlib.sha256(certificate.encode("ascii")).hexdigest() if certificate else None,
        certificate_trust_verified=False, can_finalize=False, can_issue_invoice=False, can_submit_to_zatca=False, production_ready=False)
    try:
        result, metadata = validate_xml(xml, sdk_root=sdk_root, java=java, previous_hash=previous_hash, certificate=certificate)
        if not isinstance(result, SDKResult) or not isinstance(metadata, dict) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", str(metadata.get("version", ""))):
            raise SDKUnavailable("SDK metadata unavailable.")
        if type(result.exit_code) is not int or type(result.protocol_valid) is not bool or result.global_result not in (None, "PASSED", "FAILED") or not isinstance(result.stages, dict) or any(k not in {"XSD", "EN", "KSA", "PIH", "QR", "SIGNATURE"} or v not in {"PASSED", "FAILED"} for k, v in result.stages.items()):
            raise SDKUnavailable("SDK diagnostic protocol unsupported.")
        if not isinstance(result.codes, tuple) or len(result.codes) > 128 or any(not isinstance(code, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,79}", code) for code in result.codes):
            raise SDKUnavailable("SDK diagnostic codes unsupported.")
        hashes = metadata.get("sha256")
        if not isinstance(hashes, dict) or set(hashes) != {"cli", "xsd", "en", "ksa", "usage", "xsd_tree"} or any(not isinstance(v, str) or not re.fullmatch(r"[a-f0-9]{64}", v) for v in hashes.values()):
            raise SDKUnavailable("SDK bundle fingerprints unavailable.")
        passed = result.passed and all(result.stages.get(stage) == "PASSED" for stage in required)
        report.update(status="passed" if passed else "failed", sdk_version=metadata["version"], sdk_hashes=hashes,
            exit_code=result.exit_code, global_result=result.global_result, stages=dict(result.stages), codes=list(result.codes), protocol_valid=result.protocol_valid)
    except SDKUnavailable:
        pass  # Blocked is persisted as bounded diagnostic evidence, never success.
    return report


def record_artifact_validation(actor_id, *, reservation_id, claim_id, candidate_id, sdk_root, java, operation_key, reason, certificate=None):
    if connection.in_atomic_block:
        raise SDKUnavailable("Artifact validation must start outside a database transaction.")
    if certificate is not None and (not isinstance(certificate, str) or not 1 <= len(certificate) <= 100_000 or not re.fullmatch(r"[A-Za-z0-9+/=\r\n]+", certificate)):
        raise ValidationError("A bounded base64 public certificate is required.")
    with transaction.atomic():
        candidate = load_artifact_candidate(actor_id, reservation_id=reservation_id, claim_id=claim_id, candidate_id=candidate_id)
        xml = bytes(candidate.xml)
        if hashlib.sha256(xml).hexdigest() != candidate.raw_sha256:
            raise ValidationError("Stored candidate checksum mismatch.")
        source = candidate.generation_hash.generation_input
        previous_hash, kind = source.previous_hash, source.reservation.preparation.kind
        digest = lambda value: hashlib.sha256(str(value).encode("utf-8")).hexdigest()
        request = _request(actor_id, operation_key, reason, kind="artifact_validation", candidate_id=str(candidate.pk),
            claim_id=str(claim_id), raw_sha256=candidate.raw_sha256, sdk_location_digest=digest(sdk_root), java_location_digest=digest(java),
            certificate_digest=digest(certificate) if certificate is not None else None)
        prior = _prior(FiscalArtifactValidation, request)
        if prior:
            return prior
    report = _diagnostic(xml, candidate=candidate, previous_hash=previous_hash, kind=kind, sdk_root=sdk_root, java=java, certificate=certificate)
    with transaction.atomic():
        lock_access()
        current = load_artifact_candidate(actor_id, reservation_id=reservation_id, claim_id=claim_id, candidate_id=candidate_id)
        if current.raw_sha256 != report["xml_sha256"]:
            raise ValidationError("Candidate changed during validation.")
        prior = _prior(FiscalArtifactValidation, request)
        if prior:
            return prior
        saved = FiscalArtifactValidation.objects.create(candidate=current, recorded_claim_id=claim_id, report=report,
            operation_key=request[0], payload_digest=request[1], reason=request[2], created_by_id=actor_id)
        audit(actor_id, "sales.artifact.validation_recorded", saved.pk)
        return saved


@transaction.atomic
def artifact_validations_for(actor_id, *, reservation_id, claim_id, candidate_id):
    candidate = load_artifact_candidate(actor_id, reservation_id=reservation_id, claim_id=claim_id, candidate_id=candidate_id)
    return FiscalArtifactValidation.objects.filter(candidate=candidate).order_by("-created_at", "id")
