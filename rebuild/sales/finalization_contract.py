"""Pure generation-archive proposals, not authorization or a fiscal writer.

The database must supply/fence these facts again at commit. A locally supplied
value, proof, SDK pass or hypothetical successor never grants write authority.
"""
import base64
from dataclasses import asdict, dataclass, field
import hashlib
import json
import re
from uuid import UUID
from .fiscal_constants import FIRST_PIH

MAX_COUNTER = 9223372036854775807
MAX_CLAIM_VERSION = 2147483647


class LifecycleContractError(ValueError):
    pass


def _id(value):
    try:
        if not isinstance(value, (UUID, str)):
            raise ValueError
        parsed = UUID(str(value))
        if not parsed.int:
            raise ValueError
        return parsed
    except (TypeError, ValueError, AttributeError):
        raise LifecycleContractError('Invalid lifecycle identity.') from None


def _sha(value):
    if type(value) is not str or not re.fullmatch('[a-f0-9]{64}', value):
        raise LifecycleContractError('Invalid lifecycle digest.')


def _number(value, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise LifecycleContractError('Invalid lifecycle ordinal.')


def _slot(counter, previous_hash):
    _number(counter, 1, MAX_COUNTER)
    if type(previous_hash) is not str:
        raise LifecycleContractError('Invalid previous hash.')
    if counter == 1:
        if previous_hash != FIRST_PIH:
            raise LifecycleContractError('Genesis requires the explicit initial hash.')
    else:
        try:
            if len(previous_hash) != 44:
                raise ValueError
            raw = base64.b64decode(previous_hash, validate=True)
            if len(raw) != 32 or base64.b64encode(raw).decode('ascii') != previous_hash:
                raise ValueError
        except (TypeError, ValueError):
            raise LifecycleContractError('A successor requires raw-digest Base64.') from None


def _type(value, expected):
    if type(value) is not expected:
        raise LifecycleContractError('Explicit lifecycle values are required.')


@dataclass(frozen=True)
class ProposalOnly:
    can_finalize: bool = field(default=False, init=False)
    can_advance_chain: bool = field(default=False, init=False)
    can_issue_invoice: bool = field(default=False, init=False)
    can_submit_to_zatca: bool = field(default=False, init=False)
    production_ready: bool = field(default=False, init=False)


@dataclass(frozen=True)
class ChainKey:
    company_id: UUID
    branch_id: UUID
    unit_id: UUID
    scope: str = 'test'

    def __post_init__(self):
        for name in ('company_id', 'branch_id', 'unit_id'):
            object.__setattr__(self, name, _id(getattr(self, name)))
        if type(self.scope) is not str or self.scope != 'test':
            raise LifecycleContractError('Only an internal test-chain proposal is supported.')


@dataclass(frozen=True)
class ChainHead:
    key: ChainKey
    counter: int
    artifact_id: UUID | None = None
    canonical_sha256: str | None = None

    def __post_init__(self):
        _type(self.key, ChainKey)
        _number(self.counter, 0, MAX_COUNTER)
        if self.counter == 0:
            if self.artifact_id is not None or self.canonical_sha256 is not None:
                raise LifecycleContractError('Genesis cannot contain committed history.')
        else:
            object.__setattr__(self, 'artifact_id', _id(self.artifact_id))
            _sha(self.canonical_sha256)


@dataclass(frozen=True)
class NextInputSlot(ProposalOnly):
    counter: int
    previous_hash: str

    def __post_init__(self):
        _slot(self.counter, self.previous_hash)


def _next(head):
    _type(head, ChainHead)
    if head.counter == MAX_COUNTER:
        raise LifecycleContractError('The chain counter is exhausted.')
    previous = FIRST_PIH if head.counter == 0 else base64.b64encode(bytes.fromhex(head.canonical_sha256)).decode('ascii')
    return NextInputSlot(head.counter + 1, previous)


def plan_next_input(head, *, unfinished_reservation_id):
    """Structural proposal only; never allocates a slot or expires a reservation."""
    _type(head, ChainHead)
    if unfinished_reservation_id is not None:
        _id(unfinished_reservation_id)
        raise LifecycleContractError('Resume unfinished work before another input.')
    return _next(head)


@dataclass(frozen=True)
class GenerationBinding:
    key: ChainKey
    reservation_id: UUID
    input_id: UUID
    document_uuid: UUID
    invoice_id: UUID
    kind: str
    financial_sha256: str
    unsigned_sha256: str
    counter: int
    previous_hash: str

    def __post_init__(self):
        _type(self.key, ChainKey)
        for name in ('reservation_id', 'input_id', 'document_uuid', 'invoice_id'):
            object.__setattr__(self, name, _id(getattr(self, name)))
        if self.document_uuid == self.invoice_id or type(self.kind) is not str or self.kind not in ('simplified', 'standard'):
            raise LifecycleContractError('Invalid independent fiscal source binding.')
        _sha(self.financial_sha256)
        _sha(self.unsigned_sha256)
        _slot(self.counter, self.previous_hash)


@dataclass(frozen=True)
class CandidateBinding:
    generation: GenerationBinding
    candidate_id: UUID
    raw_sha256: str
    canonical_sha256: str
    verification_context_sha256: str

    def __post_init__(self):
        _type(self.generation, GenerationBinding)
        object.__setattr__(self, 'candidate_id', _id(self.candidate_id))
        for name in ('raw_sha256', 'canonical_sha256', 'verification_context_sha256'):
            _sha(getattr(self, name))


@dataclass(frozen=True)
class WorkClaim:
    reservation_id: UUID
    claim_id: UUID
    version: int

    def __post_init__(self):
        object.__setattr__(self, 'reservation_id', _id(self.reservation_id))
        object.__setattr__(self, 'claim_id', _id(self.claim_id))
        _number(self.version, 1, MAX_CLAIM_VERSION)


@dataclass(frozen=True)
class FinalizationIntent:
    binding: CandidateBinding
    claim: WorkClaim

    def __post_init__(self):
        _type(self.binding, CandidateBinding)
        _type(self.claim, WorkClaim)
        if self.claim.reservation_id != self.binding.generation.reservation_id:
            raise LifecycleContractError('Claim belongs to different work.')

    @property
    def digest(self):
        # Excludes the moving head: idempotency identity is not a CAS snapshot.
        payload = {'domain': 'fiscal-generation-archive-intent-v1', 'binding': asdict(self.binding), 'claim': asdict(self.claim)}
        return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':'), default=str).encode()).hexdigest()


@dataclass(frozen=True)
class FinalizationProposal(ProposalOnly):
    intent: FinalizationIntent
    expected_head: ChainHead

    def __post_init__(self):
        _type(self.intent, FinalizationIntent)
        _type(self.expected_head, ChainHead)
        source = self.intent.binding.generation
        slot = _next(self.expected_head)
        if source.key != self.expected_head.key or (source.counter, source.previous_hash) != (slot.counter, slot.previous_hash):
            raise LifecycleContractError('Proposal does not extend its expected head.')

    @property
    def required_guards(self):
        return ('tenant_branch_authorization', 'live_claim_sql_fence', 'immutable_source_and_exact_bytes',
                'receipt_membership_and_uniqueness', 'chain_head_compare_and_swap',
                'approved_' + self.intent.binding.generation.kind + '_completion_checkpoint',
                'fresh_official_profile_and_trust_evidence', 'atomic_archive_head_completion_audit')


@dataclass(frozen=True)
class CommittedArtifact:
    """Projection of a future DB record, not evidence that a commit occurred."""
    intent: FinalizationIntent
    artifact_id: UUID

    def __post_init__(self):
        _type(self.intent, FinalizationIntent)
        object.__setattr__(self, 'artifact_id', _id(self.artifact_id))

    @property
    def projected_head(self):
        binding = self.intent.binding
        return ChainHead(binding.generation.key, binding.generation.counter, self.artifact_id, binding.canonical_sha256)


@dataclass(frozen=True)
class CompletionReplay(ProposalOnly):
    record: CommittedArtifact

    def __post_init__(self):
        _type(self.record, CommittedArtifact)

    @property
    def required_guards(self):
        return ('tenant_branch_authorization', 'committed_claim_identity_and_receipt_check', 'immutable_receipt_membership')


def propose_finalization(head, binding, *, attempt_claim, current_claim, unfinished_reservation_id, committed=None):
    """Plan a CAS or recover a receipt; no SQL, crypto, approval or mutation."""
    _type(head, ChainHead)
    _type(binding, CandidateBinding)
    _type(attempt_claim, WorkClaim)
    _type(current_claim, WorkClaim)
    if attempt_claim != current_claim:
        raise LifecycleContractError('The working claim has been superseded.')
    intent = FinalizationIntent(binding, current_claim)
    if head.key != binding.generation.key:
        raise LifecycleContractError('Chain belongs to a different scope.')
    active = None if unfinished_reservation_id is None else _id(unfinished_reservation_id)
    if committed is not None:
        _type(committed, CommittedArtifact)
        if committed.intent != intent:
            raise LifecycleContractError('Committed work has different immutable content.')
        projected = committed.projected_head
        if active == current_claim.reservation_id or head.counter < projected.counter or (
            head.counter == projected.counter and head != projected
        ) or (
            head.counter > projected.counter and head.artifact_id == committed.artifact_id
        ):
            raise LifecycleContractError('Committed receipt conflicts with chain state.')
        # Later heads must not cause a new slot, signature, or request fingerprint.
        return CompletionReplay(committed)
    if active != current_claim.reservation_id:
        raise LifecycleContractError('Completion requires the unfinished reservation.')
    expected = _next(head)
    source = binding.generation
    if (source.counter, source.previous_hash) != (expected.counter, expected.previous_hash):
        raise LifecycleContractError('Allocated input does not extend the current head.')
    return FinalizationProposal(intent, head)
