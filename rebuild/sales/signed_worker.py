"""Atomically stage a protected test-signed candidate/local evidence, not issuance."""
import hashlib
from types import SimpleNamespace
import uuid
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from access.services import lock_access, audit
from .artifact_candidates import load_artifact_candidate
from .artifact_proofs import _source, _report
from .fiscal_preparations import _prior
from .generation_hashes import _checked_result
from .models import FiscalArtifactCandidate, FiscalArtifactProof
from .proof_bundle import ProofBundleError
from .signed_candidate import compose_signed_candidate, SignedCandidate
from .taxes import _request
from .verification_context import verification_context_for


def _replay(request,proof_key):
    candidate=_prior(FiscalArtifactCandidate,request)
    if candidate is not None and not FiscalArtifactProof.objects.filter(candidate=candidate,operation_key=proof_key,recorded_claim=candidate.recorded_claim).exists():
        raise ValidationError('Signed operation lacks its paired local evidence.')
    return candidate


def stage_protected_signed_candidate(actor_id, *, reservation_id, claim_id, source_candidate_id, operation_key, reason):
    if connection.in_atomic_block:raise ProofBundleError('Signed worker must start outside a database transaction.')
    context=verification_context_for(actor_id,reservation_id=reservation_id,claim_id=claim_id,candidate_id=source_candidate_id)
    with transaction.atomic():
        baseline=load_artifact_candidate(actor_id,reservation_id=reservation_id,claim_id=claim_id,candidate_id=source_candidate_id)
        source,snapshot,fiscal_context=_source(baseline)
        request=_request(actor_id,operation_key,reason,kind='protected_signed_candidate',source_candidate_id=str(baseline.pk),
            input_id=str(source.pk),source_sha256=source.source_sha256,canonical_sha256=baseline.canonical_sha256,
            claim_id=str(claim_id),manifest_sha256=context.manifest_sha256,certificate_sha256=context.certificate_sha256,engine_sha256=context.engine_sha256)
        proof_key=uuid.uuid5(request[0],'protected-signed-local-proof')
        prior=_replay(request,proof_key)
        if prior is not None:return prior
        if FiscalArtifactProof.objects.filter(operation_key=proof_key).exists():raise ValidationError('Child evidence operation key is reserved.')
        unsigned=bytes(source.unsigned_xml)
    result=compose_signed_candidate(unsigned,snapshot=snapshot,fiscal_context=fiscal_context,verification_context=context,
        expected_canonical_sha256=baseline.canonical_sha256,key_root=settings.SIGNING_KEY_ROOT,password_root=settings.SIGNING_PASSWORD_ROOT)
    if not isinstance(result,SignedCandidate) or result.can_finalize or result.production_ready:
        raise ProofBundleError('Unsupported signed candidate result.')
    raw=hashlib.sha256(result.xml).hexdigest()
    _checked_result(result.canonical,SimpleNamespace(source_sha256=raw,unsigned_xml=result.xml))
    if result.canonical.canonical_sha256!=baseline.canonical_sha256 or result.canonical.engine_sha256!=context.engine_sha256:
        raise ProofBundleError('Signed candidate source or engine changed.')
    with transaction.atomic():
        lock_access()
        current=load_artifact_candidate(actor_id,reservation_id=reservation_id,claim_id=claim_id,candidate_id=source_candidate_id)
        current_source,_,_=_source(current)
        if current_source.pk!=source.pk or current_source.source_sha256!=source.source_sha256 or current.canonical_sha256!=result.canonical.canonical_sha256:
            raise ValidationError('Signing source changed before staging.')
        prior=_replay(request,proof_key)
        if prior is not None:return prior
        if FiscalArtifactProof.objects.filter(operation_key=proof_key).exists():raise ValidationError('Child evidence operation key is reserved.')
        candidate=FiscalArtifactCandidate.objects.create(generation_hash=current.generation_hash,recorded_claim_id=claim_id,xml=result.xml,
            raw_sha256=raw,canonical_sha256=result.canonical.canonical_sha256,engine_version=result.canonical.engine_version,
            engine_sha256=result.canonical.engine_sha256,operation_key=request[0],payload_digest=request[1],reason=request[2],created_by_id=actor_id)
        report=_report(result.bundle,candidate,current_source)
        if report['certificate_sha256']!=context.certificate_sha256 or report['policy_sha256']!=context.expected_policy.sha256.hex() or report['schema_tree_sha256']!=context.schema_tree_sha256 or report['schema_profile']!=context.schema_profile or report['qr_profile']!=context.qr_profile or report['engine_sha256']!=context.engine_sha256:
            raise ProofBundleError('Signed evidence differs from deployment context.')
        child=_request(actor_id,proof_key,reason,kind='protected_signed_local_proof',candidate_id=str(candidate.pk),claim_id=str(claim_id),manifest_sha256=context.manifest_sha256)
        proof=FiscalArtifactProof.objects.create(candidate=candidate,recorded_claim_id=claim_id,report=report,operation_key=child[0],payload_digest=child[1],reason=child[2],created_by_id=actor_id)
        audit(actor_id,'sales.artifact.protected_signed_staged',candidate.pk)
        audit(actor_id,'sales.artifact.proof_recorded',proof.pk)
        return candidate
