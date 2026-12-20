from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo
from django.test import SimpleTestCase
from sales.completion_policy import CompletionPolicy, OutcomePlan
from sales.finalization_contract import (
    ChainKey, ChainHead, GenerationBinding, CandidateBinding, WorkClaim,
    FinalizationIntent, CommittedArtifact, LifecycleContractError, propose_finalization,
)
from sales.fiscal_constants import FIRST_PIH


class CompletionPolicyTests(SimpleTestCase):
    """Requirements/projections only: no persisted receipt or provider proof."""
    def receipt(self, kind='standard'):
        chain = ChainKey(uuid4(), uuid4(), uuid4())
        generation = GenerationBinding(chain, uuid4(), uuid4(), uuid4(), uuid4(), kind,
                                       'a'*64, 'b'*64, 1, FIRST_PIH)
        binding = CandidateBinding(generation, uuid4(), 'c'*64, 'd'*64, 'e'*64)
        claim = WorkClaim(generation.reservation_id, uuid4(), 1)
        return CommittedArtifact(FinalizationIntent(binding, claim), uuid4())

    def test_generation_and_buyer_checkpoints_are_distinct_for_both_kinds(self):
        standard = CompletionPolicy('standard'); simplified = CompletionPolicy('simplified')
        self.assertIn('standard_generation_is_not_zatca_clearance', standard.generation_guards)
        self.assertIn('verified_zatca_stamped_document_and_qr', standard.buyer_release_requirements)
        self.assertNotIn('verified_correlated_clearance_response', simplified.buyer_release_requirements)
        self.assertIn('onboarded_egs_stamp_and_official_qr', simplified.generation_guards)
        for policy in (standard, simplified):
            self.assertIn('immutable_generation_before_network_delivery', policy.generation_guards)
            self.assertIn('fresh_official_profile_and_trust_evidence', policy.generation_guards)

    def test_finalization_proposal_exposes_the_kind_specific_requirements(self):
        for kind in ('standard', 'simplified'):
            record = self.receipt(kind); intent = record.intent
            plan = propose_finalization(ChainHead(intent.binding.generation.key, 0), intent.binding,
                                        attempt_claim=intent.claim, current_claim=intent.claim,
                                        unfinished_reservation_id=intent.claim.reservation_id)
            self.assertTrue(set(CompletionPolicy(kind).generation_guards).issubset(plan.required_guards))
            self.assertIn('atomic_archive_head_completion_audit', plan.required_guards)
            self.assertFalse(plan.can_finalize or plan.can_advance_chain)

    def test_reporting_deadline_is_elapsed_24_hours_in_utc_and_keeps_subseconds(self):
        policy = CompletionPolicy('simplified')
        at = datetime(2026, 11, 14, 23, 59, 59, 123456, tzinfo=timezone(timedelta(hours=3)))
        self.assertEqual(policy.reporting_deadline(at), datetime(2026, 11, 15, 20, 59, 59, 123456, tzinfo=timezone.utc))
        # Elapsed hours must not become 23/25 hours at a daylight-saving boundary.
        dst = datetime(2026, 3, 7, 12, tzinfo=ZoneInfo('America/New_York'))
        self.assertEqual(policy.reporting_deadline(dst) - dst.astimezone(timezone.utc), timedelta(hours=24))

    def test_deadline_rejects_missing_naive_overflow_and_standard_exception(self):
        for at in (None, '2026-11-14T12:00:00Z', True, datetime(2026, 11, 14), datetime.max.replace(tzinfo=timezone.utc)):
            with self.subTest(at=at), self.assertRaises(LifecycleContractError):
                CompletionPolicy('simplified').reporting_deadline(at)
        with self.assertRaises(LifecycleContractError):
            CompletionPolicy('standard').reporting_deadline(datetime.now(timezone.utc))

    def test_unknown_delivery_preserves_same_receipt_identity_without_regeneration(self):
        for kind in ('standard', 'simplified'):
            record = self.receipt(kind); before = record.intent.digest
            plan = OutcomePlan(record, 'unknown')
            self.assertEqual(plan.next_action, 'reconcile_existing_document')
            self.assertEqual(plan.reconciliation_identity, (record.artifact_id, record.intent.binding.generation.document_uuid, 'c'*64, 'd'*64))
            self.assertEqual(plan.replacement_requirements, ())
            self.assertEqual(record.intent.digest, before)

    def test_rejection_keeps_original_and_requires_new_identity_current_predecessor(self):
        for kind in ('standard', 'simplified'):
            record = self.receipt(kind); before = record.projected_head
            plan = OutcomePlan(record, 'rejected')
            self.assertTrue(plan.preserve_generation)
            self.assertEqual(plan.next_action, 'review_new_fiscal_generation')
            for guard in ('new_fiscal_uuid', 'new_generation_counter_and_hash', 'current_chain_predecessor',
                          'new_generation_timestamp', 'preserve_financial_source_without_duplicate_posting'):
                self.assertIn(guard, plan.replacement_requirements)
            date = 'preserve_transaction_date' if kind == 'simplified' else 'new_document_issue_date'
            self.assertIn(date, plan.replacement_requirements)
            self.assertEqual(record.projected_head, before)

    def test_success_observations_require_verification_and_never_grant_release(self):
        for kind, outcome, action in (('standard', 'cleared', 'verify_and_archive_clearance_document'),
                                      ('simplified', 'reported', 'verify_and_archive_reporting_receipt')):
            plan = OutcomePlan(self.receipt(kind), outcome)
            self.assertEqual(plan.next_action, action)
            self.assertFalse(plan.can_release_to_buyer or plan.can_finalize or plan.can_submit or plan.production_ready)

    def test_clearance_disabled_is_an_explicit_unverified_exception_not_fallback(self):
        plan = OutcomePlan(self.receipt(), 'clearance_disabled')
        self.assertEqual(plan.next_action, 'verify_exception_route_before_reporting')
        self.assertFalse(plan.can_submit or plan.can_release_to_buyer)
        self.assertEqual(plan.replacement_requirements, ())
        with self.assertRaises(LifecycleContractError): OutcomePlan(self.receipt('simplified'), 'clearance_disabled')

    def test_wire_codes_booleans_generic_success_and_cross_route_outcomes_rejected(self):
        for kind in ('standard', 'simplified'):
            for outcome in (True, False, 200, 202, 303, 400, None, 'passed', 'accepted', 'accepted_with_warnings', {}, ''):
                with self.subTest(kind=kind, outcome=outcome), self.assertRaises(LifecycleContractError):
                    OutcomePlan(self.receipt(kind), outcome)
        with self.assertRaises(LifecycleContractError): OutcomePlan(self.receipt(), 'reported')
        with self.assertRaises(LifecycleContractError): OutcomePlan(self.receipt('simplified'), 'cleared')
        with self.assertRaises(LifecycleContractError): OutcomePlan(None, 'cleared')
        for kind in ('STANDARD', '', None, True, []):
            with self.assertRaises(LifecycleContractError): CompletionPolicy(kind)

    def test_immutable_closed_plans_and_no_file_process_or_db_dependency(self):
        record = self.receipt()
        with patch('builtins.open', side_effect=AssertionError('No file IO')), patch('subprocess.run', side_effect=AssertionError('No process IO')):
            for outcome in ('unknown', 'rejected', 'cleared', 'clearance_disabled'):
                plan = OutcomePlan(record, outcome)
                self.assertTrue(plan.preserve_generation)
                self.assertFalse(plan.can_finalize or plan.can_advance_chain or plan.can_submit or plan.can_release_to_buyer or plan.production_ready)
                with self.assertRaises(FrozenInstanceError): plan.outcome = 'cleared'
                with self.assertRaises(TypeError): replace(plan, can_finalize=True)
                with self.assertRaises(FrozenInstanceError): plan.production_ready = True
