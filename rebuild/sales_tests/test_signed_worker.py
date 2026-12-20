from dataclasses import replace
import hashlib
import json
from pathlib import Path
from threading import Barrier
import uuid
from unittest.mock import patch
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django_tenants.utils import tenant_context
from access.services import assign_role, revoke_role
from sales.models import FiscalArtifactCandidate, FiscalArtifactProof
from sales.signed_worker import stage_protected_signed_candidate
from sales.signed_candidate import SignedCandidate
from . import test_signing_probe as fixtures
from . import test_signed_candidate as composer_fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ProtectedSignedWorkerTests(TransactionTestCase):
    # Fixture helpers only; no duplicate inherited test collection.
    setUp=fixtures.SigningProbeTests.setUp
    login=fixtures.SigningProbeTests.login
    get=fixtures.SigningProbeTests.get
    post=fixtures.SigningProbeTests.post
    profile=fixtures.SigningProbeTests.profile
    revision=fixtures.SigningProbeTests.revision
    quote=fixtures.SigningProbeTests.quote
    save=fixtures.SigningProbeTests.save
    action=fixtures.SigningProbeTests.action
    parallel=fixtures.SigningProbeTests.parallel
    setup_values=fixtures.SigningProbeTests.setup_values
    mapping=fixtures.SigningProbeTests.mapping
    confirmed=fixtures.SigningProbeTests.confirmed
    values=fixtures.SigningProbeTests.values
    prepare=fixtures.SigningProbeTests.prepare
    issue=fixtures.SigningProbeTests.issue
    make_unit=fixtures.SigningProbeTests.make_unit
    inputs=fixtures.SigningProbeTests.inputs
    effects=fixtures.SigningProbeTests.effects
    abandon=fixtures.SigningProbeTests.abandon
    source=fixtures.SigningProbeTests.source
    reservation_values=fixtures.SigningProbeTests.reservation_values
    resume=fixtures.SigningProbeTests.resume
    slot=fixtures.SigningProbeTests.slot
    allocate=fixtures.SigningProbeTests.allocate
    prepared_input=fixtures.SigningProbeTests.prepared_input
    result=fixtures.SigningProbeTests.result
    record=fixtures.SigningProbeTests.record
    hashed=fixtures.SigningProbeTests.hashed
    stage=fixtures.SigningProbeTests.stage
    candidate=fixtures.SigningProbeTests.candidate
    actual_engine=fixtures.SigningProbeTests.actual_engine
    bundle=fixtures.SigningProbeTests.bundle
    configuration=fixtures.SigningProbeTests.configuration

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def worker(self,reservation,claim,candidate,key=None,actor=None):
        return stage_protected_signed_candidate(actor or self.owner.pk,reservation_id=reservation.pk,claim_id=claim.pk,
            source_candidate_id=candidate.pk,operation_key=key or uuid.uuid4(),reason='Synthetic protected signed worker')

    def fake_composition(self,unsigned,**kwargs):
        self.assertFalse(connection.in_atomic_block)
        context=kwargs['verification_context']
        # Storage-boundary stub, NOT an actual cryptographic output.
        xml=unsigned+b'<!--'+uuid.uuid4().hex.encode()+b'-->'
        canonical=replace(self.result(xml),engine_sha256=context.engine_sha256)
        bundle=self.bundle(xml,snapshot=kwargs['snapshot'],context=kwargs['fiscal_context'],certificate_der=context.certificate_der,
            expected_policy=context.expected_policy,schema_profile=context.schema_profile,schema_tree_sha256=context.schema_tree_sha256)
        bundle=replace(bundle,schema=replace(bundle.schema,engine_sha256=context.engine_sha256))
        return SignedCandidate(xml,canonical,bundle)

    def test_signed_worker_actual_full_pipeline_atomically_pairs_candidate_proof_and_replay(self):
        with tenant_context(self.a):
            reservation,claim,source=self.prepared_input()
            with patch('sales.generation_hashes.canonical_invoice_hash',side_effect=self.actual_engine):self.record(reservation,claim)
            with patch('sales.artifact_candidates.canonical_invoice_hash',side_effect=self.actual_engine):baseline=self.stage(reservation,claim,bytes(source.unsigned_xml))
            config,material=self.configuration(reservation)
            composer=composer_fixtures.SignedCandidateTests();composer.setUp();self.addCleanup(composer.doCleanups)
            path=Path(config.options['VERIFICATION_MANIFEST']);manifest=json.loads(path.read_text());row=manifest['entries'][0]
            # Same pinned public Linux engine bytes transported to host fixture.
            import base64
            binary=base64.b64decode(composer.qa.fixture.process(b'', 'pdm','run','python','-c',"import base64;from pathlib import Path;print(base64.b64encode(Path('/usr/bin/xmllint').read_bytes()).decode())"))
            Path(row['executable']).write_bytes(binary);row['engine_sha256']=hashlib.sha256(binary).hexdigest()
            _,row['schema_tree_sha256']=composer.qa.schema_fixture.schemas(True)
            row.update(schema_profile='qa-ubl21-etsi201601-local-import',signature_information_id=composer_fixtures.engine_fixtures.schema_fixtures.INFO_ID,
                business_signature_id=composer_fixtures.engine_fixtures.schema_fixtures.BUSINESS_ID,policy_identifier=composer.qa.fixture.policy.identifier,policy_sha256=composer.qa.fixture.policy.sha256.hex())
            path.write_text(json.dumps(manifest),encoding='utf-8');config.options['VERIFICATION_MANIFEST_SHA256']=hashlib.sha256(path.read_bytes()).hexdigest()
            key=uuid.uuid4();before=self.effects()
            from sales.signed_candidate import compose_signed_candidate
            def actual(unsigned,**kwargs):
                self.assertFalse(connection.in_atomic_block)
                self.assertEqual(unsigned,bytes(source.unsigned_xml))
                return compose_signed_candidate(unsigned,**kwargs)
            with config,composer.transports(),patch('sales.signed_worker.compose_signed_candidate',side_effect=actual) as signing:
                candidate=self.worker(reservation,claim,baseline,key)
                self.assertEqual(self.worker(reservation,claim,baseline,key).pk,candidate.pk);self.assertEqual(signing.call_count,1)
            proof=FiscalArtifactProof.objects.get(candidate=candidate)
            self.assertEqual(proof.report['xml_sha256'],candidate.raw_sha256)
            self.assertEqual(proof.report['unsigned_sha256'],source.source_sha256)
            self.assertEqual(candidate.verification_state,'unverified')
            self.assertFalse(proof.report['can_finalize'] or proof.report['provider_profile_approved'])
            self.assertEqual(composer.qa.fixture.xmlsec(bytes(candidate.xml),material.context.certificate_der)['references'],[[2,2]])
            self.assertEqual(self.effects(),before)

    def test_signed_worker_audit_rollback_and_concurrent_random_outputs_share_one_pair(self):
        with tenant_context(self.a):
            reservation,claim,baseline=self.candidate();config,_=self.configuration(reservation);key=uuid.uuid4()
            with config,patch('sales.signed_worker.compose_signed_candidate',side_effect=self.fake_composition),patch('sales.signed_worker.audit',side_effect=RuntimeError('rollback')):
                with self.assertRaises(RuntimeError):self.worker(reservation,claim,baseline,key)
            self.assertEqual(FiscalArtifactCandidate.objects.count(),1);self.assertFalse(FiscalArtifactProof.objects.exists())
        gate=Barrier(2)
        def parallel_compose(unsigned,**kwargs):
            result=self.fake_composition(unsigned,**kwargs);gate.wait(timeout=20);return result
        with config,patch('sales.signed_worker.compose_signed_candidate',side_effect=parallel_compose) as signing:
            results=self.parallel([lambda:self.worker(reservation,claim,baseline,key)]*2)
        self.assertIsNotNone(results[0]);self.assertEqual(results[0],results[1]);self.assertEqual(signing.call_count,2)
        with tenant_context(self.a):
            self.assertEqual(FiscalArtifactCandidate.objects.count(),2);self.assertEqual(FiscalArtifactProof.objects.count(),1)

    def test_signed_worker_recovery_and_role_revocation_before_publish_reject_all_new_rows(self):
        with tenant_context(self.a):
            reservation,claim,baseline=self.candidate();config,_=self.configuration(reservation)
            def recover(unsigned,**kwargs):
                result=self.fake_composition(unsigned,**kwargs);self.resume(reservation);return result
            with config,patch('sales.signed_worker.compose_signed_candidate',side_effect=recover):
                with self.assertRaises(ValidationError):self.worker(reservation,claim,baseline)
            claim=reservation.claims.order_by('-version').first()
            grant=assign_role(self.owner.pk,user_id=self.cashier.pk,role_code='integration_admin')
            def revoke(unsigned,**kwargs):
                result=self.fake_composition(unsigned,**kwargs);revoke_role(self.owner.pk,assignment_id=grant.pk);return result
            with config,patch('sales.signed_worker.compose_signed_candidate',side_effect=revoke):
                with self.assertRaises(PermissionDenied):self.worker(reservation,claim,baseline,actor=self.cashier.pk)
            self.assertEqual(FiscalArtifactCandidate.objects.count(),1);self.assertFalse(FiscalArtifactProof.objects.exists())
        with tenant_context(self.b),patch('sales.signed_worker.compose_signed_candidate') as signing:
            with self.assertRaises(PermissionDenied):self.worker(reservation,claim,baseline)
            signing.assert_not_called()
