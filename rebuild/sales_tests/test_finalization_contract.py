import base64
from dataclasses import FrozenInstanceError, asdict, replace
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4
from xml.etree import ElementTree as ET
from django.test import SimpleTestCase
from sales.fiscal_xml import FIRST_PIH, NS, build_invoice_xml
from .fiscal_fixtures import fiscal_context, financial_snapshot
from sales.finalization_contract import (
    ChainKey, ChainHead, GenerationBinding, CandidateBinding, WorkClaim,
    FinalizationIntent, FinalizationProposal, CommittedArtifact, CompletionReplay,
    LifecycleContractError, MAX_COUNTER, MAX_CLAIM_VERSION,
    plan_next_input, propose_finalization,
)


class FinalArtifactLifecycleTests(SimpleTestCase):
    """Structural planning only; no DB/permissions/SDK or finalization evidence."""
    def setUp(self):
        self.key = ChainKey(uuid4(), uuid4(), uuid4())
        self.head = ChainHead(self.key, 0)
        self.source = GenerationBinding(self.key, uuid4(), uuid4(), uuid4(), uuid4(),
                                        'simplified', 'a'*64, 'b'*64, 1, FIRST_PIH)
        self.binding = CandidateBinding(self.source, uuid4(), 'c'*64, 'd'*64, 'e'*64)
        self.claim = WorkClaim(self.source.reservation_id, uuid4(), 1)

    def propose(self, *, head=None, binding=None, attempt=None, current=None, active='default', committed=None):
        return propose_finalization(head or self.head, binding or self.binding,
                                    attempt_claim=attempt or self.claim, current_claim=current or self.claim,
                                    unfinished_reservation_id=self.source.reservation_id if active == 'default' else active,
                                    committed=committed)

    def closed(self, result):
        for name in ('can_finalize', 'can_advance_chain', 'can_issue_invoice', 'can_submit_to_zatca', 'production_ready'):
            self.assertIs(getattr(result, name), False)

    def test_genesis_successor_and_raw_canonical_pih_are_distinct_from_raw_xml(self):
        first = plan_next_input(self.head, unfinished_reservation_id=None)
        self.assertEqual((first.counter, first.previous_hash), (1, FIRST_PIH))
        self.closed(first)
        proposal = self.propose(); record = CommittedArtifact(proposal.intent, uuid4())
        next_slot = plan_next_input(record.projected_head, unfinished_reservation_id=None)
        self.assertEqual(next_slot.counter, 2)
        self.assertEqual(base64.b64decode(next_slot.previous_hash), bytes.fromhex(self.binding.canonical_sha256))
        self.assertNotEqual(base64.b64decode(next_slot.previous_hash), bytes.fromhex(self.binding.raw_sha256))
        self.assertEqual(len(base64.b64decode(FIRST_PIH)), 64)
        self.assertEqual(len(base64.b64decode(next_slot.previous_hash)), 32)
        self.assertEqual(self.head.counter, 0)  # No state was persisted or advanced.

    def test_unfinished_reservation_has_no_expiry_or_automatic_skip(self):
        for head in (self.head, ChainHead(self.key, 4, uuid4(), 'f'*64)):
            with self.assertRaisesMessage(LifecycleContractError, 'Resume unfinished'):
                plan_next_input(head, unfinished_reservation_id=self.source.reservation_id)
        with self.assertRaises(TypeError): plan_next_input(self.head)
        with self.assertRaises(TypeError): plan_next_input(self.head, unfinished_reservation_id=None, expired=True)

    def test_hypothetical_successor_slot_is_accepted_by_existing_xml_serializer(self):
        record = CommittedArtifact(self.propose().intent, uuid4())
        slot = plan_next_input(record.projected_head, unfinished_reservation_id=None)
        xml = build_invoice_xml(financial_snapshot(), fiscal_context(counter=slot.counter, previous_hash=slot.previous_hash))
        root = ET.fromstring(xml)
        refs = {node.find('cbc:ID', NS).text: node for node in root.findall('cac:AdditionalDocumentReference', NS)}
        self.assertEqual(refs['ICV'].find('cbc:UUID', NS).text, '2')
        self.assertEqual(refs['PIH'].find('cac:Attachment/cbc:EmbeddedDocumentBinaryObject', NS).text, slot.previous_hash)

    def test_head_genesis_ordinals_uuid_and_digest_shape_reject_coercion(self):
        for number in (True, False, -1, 1.0, '1', MAX_COUNTER+1):
            with self.subTest(number=number), self.assertRaises(LifecycleContractError): ChainHead(self.key, number)
        for artifact, digest in ((uuid4(), None), (None, 'a'*64), (uuid4(), 'a'*64)):
            with self.assertRaises(LifecycleContractError): ChainHead(self.key, 0, artifact, digest)
        for artifact, digest in ((None, 'a'*64), (UUID(int=0), 'a'*64), (uuid4(), 'A'*64), (uuid4(), 'missing')):
            with self.assertRaises(LifecycleContractError): ChainHead(self.key, 1, artifact, digest)
        for invalid in (None, UUID(int=0), '', True, 'not-a-uuid'):
            with self.assertRaises(LifecycleContractError): replace(self.key, company_id=invalid)
        with self.assertRaises(LifecycleContractError): replace(self.key, scope='production')
        with self.assertRaises(LifecycleContractError): replace(self.key, scope=['test'])

    def test_source_identity_kind_and_pih_must_be_explicit_and_canonical(self):
        with self.assertRaises(LifecycleContractError): replace(self.source, document_uuid=self.source.invoice_id)
        for kind in ('unknown', None, True):
            with self.assertRaises(LifecycleContractError): replace(self.source, kind=kind)
        with self.assertRaises(LifecycleContractError): replace(self.source, unsigned_sha256='bad')
        for value in (FIRST_PIH, base64.b64encode(b'a'*64).decode(), 'A'*42+'B=', 'bad', 'x'*10000):
            with self.subTest(pih=value[:10]), self.assertRaises(LifecycleContractError):
                replace(self.source, counter=2, previous_hash=value)
        with self.assertRaises(LifecycleContractError): replace(self.source, previous_hash=base64.b64encode(b'x'*32).decode())

    def test_proposal_checks_scope_active_work_counter_and_predecessor(self):
        self.closed(self.propose())
        for active in (None, uuid4()):
            with self.assertRaises(LifecycleContractError): self.propose(active=active)
        for field in ('company_id', 'branch_id', 'unit_id'):
            other = replace(self.key, **{field: uuid4()})
            with self.assertRaises(LifecycleContractError): self.propose(head=ChainHead(other, 0))
        ahead = ChainHead(self.key, 1, uuid4(), 'f'*64)
        with self.assertRaises(LifecycleContractError): self.propose(head=ahead)
        wrong = replace(self.source, counter=2, previous_hash=base64.b64encode(b'x'*32).decode())
        with self.assertRaises(LifecycleContractError): self.propose(head=ahead, binding=replace(self.binding, generation=wrong))
        with self.assertRaises(LifecycleContractError): FinalizationProposal(self.propose().intent, ahead)

    def test_live_claim_required_before_commit_or_receipt_replay(self):
        record = CommittedArtifact(self.propose().intent, uuid4())
        recovered = WorkClaim(self.claim.reservation_id, uuid4(), 2)
        for existing in (None, record):
            with self.assertRaisesMessage(LifecycleContractError, 'superseded'):
                self.propose(attempt=self.claim, current=recovered, committed=existing)
        wrong_reservation = replace(self.claim, reservation_id=uuid4())
        with self.assertRaises(LifecycleContractError): self.propose(attempt=wrong_reservation, current=wrong_reservation)
        for value in (True, 0, -1, '2', MAX_CLAIM_VERSION+1):
            with self.assertRaises(LifecycleContractError): replace(self.claim, version=value)

    def test_recovery_before_commit_reuses_input_and_requires_new_intent_for_new_claim(self):
        first = self.propose()
        recovered = WorkClaim(self.claim.reservation_id, uuid4(), 2)
        retry = self.propose(attempt=recovered, current=recovered)
        self.assertEqual(first.intent.binding, retry.intent.binding)
        self.assertEqual(retry.intent.binding.generation.input_id, self.source.input_id)
        self.assertEqual(retry.expected_head, self.head)
        self.assertNotEqual(first.intent.digest, retry.intent.digest)
        self.closed(retry)

    def test_lost_reply_returns_same_receipt_even_after_later_head_and_other_work(self):
        proposal = self.propose(); record = CommittedArtifact(proposal.intent, uuid4())
        for head, active in ((record.projected_head, None), (ChainHead(self.key, 3, uuid4(), 'f'*64), uuid4())):
            replay = self.propose(head=head, active=active, committed=record)
            self.assertIsInstance(replay, CompletionReplay)
            self.assertIs(replay.record, record)
            self.assertEqual(replay.record.intent.digest, proposal.intent.digest)
            self.assertIn('immutable_receipt_membership', replay.required_guards)
            self.assertIn('committed_claim_identity_and_receipt_check', replay.required_guards)
            self.assertNotIn('fresh_official_profile_and_trust_evidence', replay.required_guards)
            self.closed(replay)

    def test_partial_or_conflicting_committed_state_is_not_silently_repaired(self):
        record = CommittedArtifact(self.propose().intent, uuid4())
        for head, active in ((self.head, None), (ChainHead(self.key, 1, uuid4(), 'd'*64), None),
                             (ChainHead(self.key, 1, record.artifact_id, 'a'*64), None),
                             (ChainHead(self.key, 2, record.artifact_id, 'f'*64), None),
                             (record.projected_head, self.source.reservation_id)):
            with self.assertRaises(LifecycleContractError): self.propose(head=head, active=active, committed=record)
        with self.assertRaises(LifecycleContractError): self.propose(committed={})

    def test_stable_intent_covers_exact_source_candidate_context_and_claim(self):
        original = self.propose().intent
        record = CommittedArtifact(original, uuid4())
        for field in ('raw_sha256', 'canonical_sha256', 'verification_context_sha256', 'candidate_id'):
            binding = replace(self.binding, **{field: uuid4() if field == 'candidate_id' else 'f'*64})
            self.assertNotEqual(original.digest, FinalizationIntent(binding, self.claim).digest)
            with self.assertRaises(LifecycleContractError):
                self.propose(head=record.projected_head, active=None, committed=record, binding=binding)
        for field in ('financial_sha256', 'unsigned_sha256', 'document_uuid', 'invoice_id', 'input_id', 'kind'):
            value = 'f'*64 if field.endswith('sha256') else ('standard' if field == 'kind' else uuid4())
            binding = replace(self.binding, generation=replace(self.source, **{field: value}))
            self.assertNotEqual(original.digest, FinalizationIntent(binding, self.claim).digest)
        normalized = replace(self.claim, reservation_id=str(self.claim.reservation_id), claim_id=str(self.claim.claim_id))
        self.assertEqual(original.digest, FinalizationIntent(self.binding, normalized).digest)

    def test_counter_exhaustion_still_allows_read_only_lost_reply_recovery(self):
        prior = ChainHead(self.key, MAX_COUNTER-1, uuid4(), 'f'*64)
        slot = plan_next_input(prior, unfinished_reservation_id=None)
        binding = replace(self.binding, generation=replace(self.source, counter=slot.counter, previous_hash=slot.previous_hash))
        record = CommittedArtifact(self.propose(head=prior, binding=binding).intent, uuid4())
        with self.assertRaises(LifecycleContractError): plan_next_input(record.projected_head, unfinished_reservation_id=None)
        replay = self.propose(head=record.projected_head, binding=binding, active=None, committed=record)
        self.assertEqual(replay.record.artifact_id, record.artifact_id)

    def test_context_rotation_does_not_reset_unit_chain_or_approve_either_kind(self):
        record = CommittedArtifact(self.propose().intent, uuid4())
        slot = plan_next_input(record.projected_head, unfinished_reservation_id=None)
        next_source = replace(self.source, reservation_id=uuid4(), input_id=uuid4(), document_uuid=uuid4(), invoice_id=uuid4(), counter=slot.counter, previous_hash=slot.previous_hash)
        next_claim = WorkClaim(next_source.reservation_id, uuid4(), 1)
        for kind in ('standard', 'simplified'):
            binding = replace(self.binding, generation=replace(next_source, kind=kind), candidate_id=uuid4(), verification_context_sha256='f'*64)
            proposal = propose_finalization(record.projected_head, binding, attempt_claim=next_claim, current_claim=next_claim, unfinished_reservation_id=next_source.reservation_id)
            self.assertEqual(proposal.intent.binding.generation.counter, 2)
            self.assertEqual(proposal.intent.binding.generation.key, self.key)
            self.assertIn('approved_'+kind+'_completion_checkpoint', proposal.required_guards)
            self.closed(proposal)

    def test_pure_values_are_immutable_not_approval_or_authorization_inputs(self):
        with patch.object(Path, 'open', side_effect=AssertionError('No file I/O')), patch('subprocess.run', side_effect=AssertionError('No process')):
            proposal = self.propose()
            self.assertEqual(len(proposal.intent.digest), 64)
        with self.assertRaises(FrozenInstanceError): proposal.can_finalize = True
        with self.assertRaises(ValueError): replace(proposal, can_finalize=True)
        with self.assertRaises(TypeError): FinalizationIntent(self.binding, self.claim, sdk_passed=True)
        with self.assertRaises(TypeError):
            propose_finalization(self.head, self.binding, attempt_claim=self.claim, current_claim=self.claim,
                                 unfinished_reservation_id=self.source.reservation_id, authorized=True)
        self.assertIn('live_claim_sql_fence', proposal.required_guards)
        self.assertIn('fresh_official_profile_and_trust_evidence', proposal.required_guards)
        self.assertIs(asdict(proposal)['can_issue_invoice'], False)
