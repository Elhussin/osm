"""Official-checkpoint requirements and advisory outcome planning, not authority.

No wire response parser, DB writer, issuer validation or buyer-release capability.
See ADR0055 and zatca/COMPLETION_CHECKPOINTS.md for pinned sources and limits.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from .finalization_contract import CommittedArtifact, LifecycleContractError


def _kind(kind):
    if type(kind) is not str or kind not in ('standard', 'simplified'):
        raise LifecycleContractError('Unsupported completion document kind.')


@dataclass(frozen=True)
class CompletionPolicy:
    kind: str

    def __post_init__(self):
        _kind(self.kind)

    @property
    def generation_guards(self):
        common = ('approved_' + self.kind + '_completion_checkpoint',
                  'fresh_official_profile_and_trust_evidence',
                  'immutable_generation_before_network_delivery',
                  'separate_immutable_provider_responses')
        if self.kind == 'simplified':
            return common + ('onboarded_egs_stamp_and_official_qr',)
        return common + ('standard_generation_is_not_zatca_clearance',)

    @property
    def buyer_release_requirements(self):
        if self.kind == 'standard':
            return ('verified_correlated_clearance_response', 'verified_zatca_stamped_document_and_qr')
        return ('compliant_generated_document', 'onboarded_egs_stamp_and_official_qr', 'reporting_outbox_with_deadline')

    def reporting_deadline(self, generated_at):
        if self.kind != 'simplified':
            raise LifecycleContractError('Standard reporting exception needs a separately verified route.')
        if type(generated_at) is not datetime or generated_at.tzinfo is None or generated_at.utcoffset() is None:
            raise LifecycleContractError('An aware generation timestamp is required.')
        try:
            return generated_at.astimezone(timezone.utc) + timedelta(hours=24)
        except (OverflowError, ValueError):
            raise LifecycleContractError('Reporting deadline is outside the supported range.') from None


@dataclass(frozen=True)
class OutcomePlan:
    """A hypothetical saved receipt and a normalized observation, never evidence.

The future adapter must authenticate, correlate and persist observations before
using them. Raw HTTP status, SDK pass, warning or caller approval is not input.
"""
    record: CommittedArtifact
    outcome: str

    def __post_init__(self):
        if type(self.record) is not CommittedArtifact:
            raise LifecycleContractError('An explicit generation receipt projection is required.')
        kind = self.record.intent.binding.generation.kind
        _kind(kind)
        allowed = ('unknown', 'rejected', 'cleared', 'clearance_disabled') if kind == 'standard' else ('unknown', 'rejected', 'reported')
        if type(self.outcome) is not str or self.outcome not in allowed:
            raise LifecycleContractError('Outcome is not valid for the document route.')

    @property
    def next_action(self):
        return {'unknown': 'reconcile_existing_document',
                'rejected': 'review_new_fiscal_generation',
                'cleared': 'verify_and_archive_clearance_document',
                'reported': 'verify_and_archive_reporting_receipt',
                'clearance_disabled': 'verify_exception_route_before_reporting'}[self.outcome]

    @property
    def reconciliation_identity(self):
        binding = self.record.intent.binding
        return (self.record.artifact_id, binding.generation.document_uuid, binding.raw_sha256, binding.canonical_sha256)

    @property
    def replacement_requirements(self):
        if self.outcome != 'rejected':
            return ()
        date = ('preserve_transaction_date',) if self.record.intent.binding.generation.kind == 'simplified' else ('new_document_issue_date',)
        return ('new_fiscal_uuid', 'new_generation_counter_and_hash', 'current_chain_predecessor',
                'new_generation_timestamp', 'preserve_financial_source_without_duplicate_posting') + date

    @property
    def preserve_generation(self):
        return True

    @property
    def can_finalize(self):
        return False

    @property
    def can_advance_chain(self):
        return False

    @property
    def can_submit(self):
        return False

    @property
    def can_release_to_buyer(self):
        return False

    @property
    def production_ready(self):
        return False
