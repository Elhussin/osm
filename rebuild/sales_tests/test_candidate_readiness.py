from dataclasses import asdict
from unittest.mock import patch
import uuid
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.test import TransactionTestCase, SimpleTestCase, override_settings
from django_tenants.utils import tenant_context
from access.models import AuditEvent
from access.services import assign_role, revoke_role, revoke_branch_access
from sales.candidate_readiness import candidate_readiness_for
from sales.artifact_validation import record_artifact_validation
from sales.models import FiscalArtifactCandidate, FiscalArtifactProof, FiscalArtifactValidation
from sales.sdk_validation import SDKResult, SDKUnavailable
from . import test_artifact_proofs as fixtures
from . import test_artifact_validation as sdk_fixtures


class CandidateReadinessBoundaryTests(SimpleTestCase):
    def test_malformed_binding_and_authority_rejected_without_raw_values(self):
        from types import SimpleNamespace
        from sales.candidate_readiness import _bound
        candidate=SimpleNamespace(pk=uuid.uuid4(),raw_sha256='a'*64)
        valid=dict(candidate_id=str(candidate.pk),xml_sha256='a'*64,can_finalize=False,certificate_trust_verified=False,production_ready=False)
        _bound(valid,candidate)
        for bad in (None,[],valid|dict(xml_sha256='SENSITIVE-RAW'),valid|dict(candidate_id=str(uuid.uuid4())),valid|dict(can_finalize=True),valid|dict(certificate_trust_verified=True),valid|dict(production_ready='false')):
            with self.assertRaises(ValidationError) as caught:_bound(bad,candidate)
            self.assertNotIn('SENSITIVE',str(caught.exception))


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CandidateReadinessTests(TransactionTestCase):
    # Existing fixture helpers only; no duplicate inherited tests.
    setUp=fixtures.ArtifactProofTests.setUp
    login=fixtures.ArtifactProofTests.login
    get=fixtures.ArtifactProofTests.get
    post=fixtures.ArtifactProofTests.post
    profile=fixtures.ArtifactProofTests.profile
    revision=fixtures.ArtifactProofTests.revision
    quote=fixtures.ArtifactProofTests.quote
    save=fixtures.ArtifactProofTests.save
    action=fixtures.ArtifactProofTests.action
    parallel=fixtures.ArtifactProofTests.parallel
    setup_values=fixtures.ArtifactProofTests.setup_values
    mapping=fixtures.ArtifactProofTests.mapping
    confirmed=fixtures.ArtifactProofTests.confirmed
    values=fixtures.ArtifactProofTests.values
    prepare=fixtures.ArtifactProofTests.prepare
    issue=fixtures.ArtifactProofTests.issue
    make_unit=fixtures.ArtifactProofTests.make_unit
    inputs=fixtures.ArtifactProofTests.inputs
    effects=fixtures.ArtifactProofTests.effects
    abandon=fixtures.ArtifactProofTests.abandon
    source=fixtures.ArtifactProofTests.source
    reservation_values=fixtures.ArtifactProofTests.reservation_values
    resume=fixtures.ArtifactProofTests.resume
    slot=fixtures.ArtifactProofTests.slot
    allocate=fixtures.ArtifactProofTests.allocate
    prepared_input=fixtures.ArtifactProofTests.prepared_input
    result=fixtures.ArtifactProofTests.result
    record=fixtures.ArtifactProofTests.record
    hashed=fixtures.ArtifactProofTests.hashed
    stage=fixtures.ArtifactProofTests.stage
    candidate=fixtures.ArtifactProofTests.candidate
    actual_engine=fixtures.ArtifactProofTests.actual_engine
    bundle=fixtures.ArtifactProofTests.bundle
    verify=fixtures.ArtifactProofTests.verify
    valid_sdk=sdk_fixtures.ArtifactValidationTests.valid_sdk

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def read(self,reservation,claim,candidate,actor=None):
        return candidate_readiness_for(actor or self.owner.pk,reservation_id=reservation.pk,claim_id=claim.pk,candidate_id=candidate.pk)

    def record_sdk(self,reservation,claim,candidate,status):
        result,metadata=self.valid_sdk(bytes(candidate.xml))
        if status=='failed':result=SDKResult(1,'FAILED',dict(result.stages,QR='FAILED'),('Synthetic_failure',),True)
        with patch('sales.artifact_validation.validate_xml',return_value=(result,metadata),side_effect=SDKUnavailable('blocked') if status=='blocked' else None):
            return record_artifact_validation(self.owner.pk,reservation_id=reservation.pk,claim_id=claim.pk,candidate_id=candidate.pk,
                sdk_root='synthetic-sdk',java='synthetic-java',operation_key=uuid.uuid4(),reason='Synthetic saved diagnostic')

    def test_saved_evidence_statuses_recovery_and_closed_gates_without_tools_or_writes(self):
        with tenant_context(self.a):
            reservation,claim,candidate=self.candidate()
            result=self.read(reservation,claim,candidate)
            self.assertEqual((result.local_evidence_state,result.sdk_diagnostic_status,result.next_action),('missing','not_run','record_local_evidence'))
            with patch('sales.artifact_proofs.verify_proof_bundle',side_effect=self.bundle):self.verify(reservation,claim,candidate)
            self.assertEqual(self.read(reservation,claim,candidate).next_action,'run_sdk_diagnostic')
            for status,action in (('failed','review_sdk_failure'),('blocked','restore_sdk_verifier'),('passed','review_external_gates')):
                self.record_sdk(reservation,claim,candidate,status)
                before=(self.effects(),AuditEvent.objects.count(),FiscalArtifactCandidate.objects.count(),FiscalArtifactProof.objects.count(),FiscalArtifactValidation.objects.count())
                with patch('sales.sdk_validation.validate_xml') as sdk,patch('sales.protected_signing.sign_protected_digest') as signer,patch('sales.proof_bundle.verify_proof_bundle') as engine:
                    result=self.read(reservation,claim,candidate)
                    sdk.assert_not_called();signer.assert_not_called();engine.assert_not_called()
                self.assertEqual((result.local_evidence_state,result.sdk_diagnostic_status,result.next_action),('current',status,action))
                self.assertEqual(before,(self.effects(),AuditEvent.objects.count(),FiscalArtifactCandidate.objects.count(),FiscalArtifactProof.objects.count(),FiscalArtifactValidation.objects.count()))
                self.assertEqual(result.readiness_state,'blocked')
                self.assertFalse(result.can_finalize or result.can_advance_chain or result.can_issue_invoice or result.can_submit_to_zatca or result.production_ready)
                serialized=str(asdict(result))
                for forbidden in ('Synthetic saved diagnostic','sdk_hashes','certificate_sha256','operation_key','<Invoice','reason','stages'):
                    self.assertNotIn(forbidden,serialized)
            newer=self.resume(reservation)
            recovered=self.read(reservation,newer,candidate)
            self.assertEqual((recovered.local_evidence_state,recovered.sdk_diagnostic_claim_current,recovered.next_action),('historical',False,'record_local_evidence'))
            with self.assertRaises(ValidationError):self.read(reservation,claim,candidate)
            with patch('sales.artifact_proofs.verify_proof_bundle',side_effect=self.bundle):self.verify(reservation,newer,candidate)
            self.assertEqual(self.read(reservation,newer,candidate).next_action,'run_sdk_diagnostic')

    def test_scope_superuser_role_and_branch_revocation_before_counts(self):
        with tenant_context(self.a):
            reservation,claim,candidate=self.candidate()
            self.cashier.is_superuser=True;self.cashier.save(update_fields=['is_superuser'])
            with patch('sales.candidate_readiness.FiscalArtifactProof.objects.filter') as query:
                with self.assertRaises(PermissionDenied):self.read(reservation,claim,candidate,self.cashier.pk)
                query.assert_not_called()
            grant=assign_role(self.owner.pk,user_id=self.cashier.pk,role_code='integration_admin')
            self.assertEqual(self.read(reservation,claim,candidate,self.cashier.pk).local_evidence_count,0)
            revoke_role(self.owner.pk,assignment_id=grant.pk)
            with self.assertRaises(PermissionDenied):self.read(reservation,claim,candidate,self.cashier.pk)
            assign_role(self.owner.pk,user_id=self.cashier.pk,role_code='integration_admin')
            revoke_branch_access(self.owner.pk,user_id=self.cashier.pk,branch_id=self.branch.pk)
            with self.assertRaises(PermissionDenied):self.read(reservation,claim,candidate,self.cashier.pk)
        with tenant_context(self.b),patch('sales.candidate_readiness.FiscalArtifactProof.objects.filter') as query:
            with self.assertRaises(PermissionDenied):self.read(reservation,claim,candidate)
            query.assert_not_called()

    def test_independent_candidate_evidence_counts_and_missing_ids_do_not_leak(self):
        with tenant_context(self.a):
            reservation,claim,candidate=self.candidate()
            with patch('sales.artifact_candidates.canonical_invoice_hash',side_effect=self.result):other=self.stage(reservation,claim,bytes(candidate.xml)+b'\n')
            with patch('sales.artifact_proofs.verify_proof_bundle',side_effect=self.bundle):self.verify(reservation,claim,candidate)
            self.record_sdk(reservation,claim,candidate,'passed')
            report=self.read(reservation,claim,other)
            self.assertEqual((report.local_evidence_count,report.sdk_diagnostic_count,report.local_evidence_state),(0,0,'missing'))
            with self.assertRaises(PermissionDenied):candidate_readiness_for(self.owner.pk,reservation_id=reservation.pk,claim_id=claim.pk,candidate_id=uuid.uuid4())
