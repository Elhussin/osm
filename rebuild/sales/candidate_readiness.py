"""Authorized saved-evidence projection; never executes tools or grants readiness."""
from dataclasses import dataclass, field
import uuid
from django.core.exceptions import ValidationError
from django.db import transaction
from access.services import lock_access
from .artifact_candidates import load_artifact_candidate
from .artifact_proofs import _source
from .models import FiscalArtifactProof, FiscalArtifactValidation


@dataclass(frozen=True)
class CandidateReadiness:
    candidate_id: str
    current_claim_id: str
    source_sha256: str
    local_evidence_count: int
    latest_local_evidence_id: str | None
    local_evidence_state: str
    sdk_diagnostic_count: int
    latest_sdk_diagnostic_id: str | None
    sdk_diagnostic_status: str
    sdk_diagnostic_claim_current: bool | None
    next_action: str
    unverified_gates: tuple = field(default=('official_profile_acceptance','issuer_trust','final_artifact_lifecycle','chain_completion'),init=False)
    candidate_state: str = field(default='unverified',init=False)
    readiness_state: str = field(default='blocked',init=False)
    can_finalize: bool = field(default=False,init=False)
    can_advance_chain: bool = field(default=False,init=False)
    can_issue_invoice: bool = field(default=False,init=False)
    can_submit_to_zatca: bool = field(default=False,init=False)
    production_ready: bool = field(default=False,init=False)


def _bound(report,candidate):
    if not isinstance(report,dict) or report.get('candidate_id')!=str(candidate.pk) or report.get('xml_sha256')!=candidate.raw_sha256:
        raise ValidationError('Saved diagnostic evidence source binding invalid.')
    for key in ('can_finalize','certificate_trust_verified','production_ready'):
        if report.get(key) is not False:raise ValidationError('Saved diagnostic evidence contains unsupported authority.')


@transaction.atomic
def candidate_readiness_for(actor_id, *, reservation_id, claim_id, candidate_id):
    # Shared fence serializes this projection with role/claim/evidence writers.
    lock_access()
    candidate=load_artifact_candidate(actor_id,reservation_id=reservation_id,claim_id=claim_id,candidate_id=candidate_id)
    source,_,_=_source(candidate)
    live=uuid.UUID(str(claim_id))
    proofs=FiscalArtifactProof.objects.filter(candidate=candidate)
    diagnostics=FiscalArtifactValidation.objects.filter(candidate=candidate)
    count,sdk_count=proofs.count(),diagnostics.count()
    proof=proofs.order_by('-created_at','-id').first()
    sdk=diagnostics.order_by('-created_at','-id').first()
    state='missing'
    if proof is not None:
        report=proof.report
        _bound(report,candidate)
        if report.get('local_checks_passed') is not True or report.get('unsigned_sha256')!=source.source_sha256 or report.get('canonical_sha256')!=candidate.canonical_sha256 or any(report.get(key) is not False for key in ('qr_verified','full_xades_verified','provider_profile_approved')):
            raise ValidationError('Saved local evidence content binding invalid.')
        state='current' if proof.recorded_claim_id==live else 'historical'
    sdk_status='not_run'
    if sdk is not None:
        _bound(sdk.report,candidate)
        sdk_status=sdk.report.get('status')
        if sdk_status not in ('passed','failed','blocked') or any(sdk.report.get(key) is not False for key in ('can_issue_invoice','can_submit_to_zatca')):
            raise ValidationError('Saved SDK diagnostic status invalid.')
    if state!='current':action='record_local_evidence'
    elif sdk is None or sdk.recorded_claim_id!=live:action='run_sdk_diagnostic'
    elif sdk_status=='failed':action='review_sdk_failure'
    elif sdk_status=='blocked':action='restore_sdk_verifier'
    else:action='review_external_gates'
    return CandidateReadiness(str(candidate.pk),str(live),candidate.raw_sha256,count,str(proof.pk) if proof else None,state,
        sdk_count,str(sdk.pk) if sdk else None,sdk_status,sdk.recorded_claim_id==live if sdk else None,action)
