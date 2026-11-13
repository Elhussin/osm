import base64
from dataclasses import replace
import hashlib
import uuid
from unittest.mock import patch
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.test import override_settings, TransactionTestCase
from django_tenants.utils import tenant_context
from cryptography.hazmat.primitives.asymmetric import ec
from sales.models import FiscalArtifactProof
from sales.proof_bundle import ProofBundleError
from sales.verification_context import record_configured_artifact_proof, verification_context_for, load_verification_context, VerificationContextUnavailable
from . import test_artifact_proofs as fixtures
from . import test_verification_context as context_fixtures
from . import test_stamp_crypto as crypto_fixtures


@override_settings(ALLOWED_HOSTS=["a.r05.test", "b.r05.test"], SECURE_SSL_REDIRECT=False, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ConfiguredVerificationTests(TransactionTestCase):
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

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()
    def configured(self,reservation):
        fixture=context_fixtures.VerificationContextTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        crypto=crypto_fixtures.StampCryptoTests();crypto.at=reservation.preparation.planned_at
        certificate=crypto.certificate(ec.generate_private_key(ec.SECP256K1()))
        fixture.row.update(company_id=str(self.a.pk),egs_preparation_id=str(reservation.egs_preparation_id),certificate_base64=base64.b64encode(certificate).decode(),certificate_sha256=hashlib.sha256(certificate).hexdigest())
        return fixture

    def configured_record(self,reservation,claim,candidate,key=None):
        return record_configured_artifact_proof(self.owner.pk,reservation_id=reservation.pk,claim_id=claim.pk,candidate_id=candidate.pk,operation_key=key or uuid.uuid4(),reason='Configured synthetic worker')

    def configured_bundle(self,xml,**kwargs):
        proof=self.bundle(xml,**kwargs)
        from pathlib import Path
        return replace(proof,schema=replace(proof.schema,engine_sha256=hashlib.sha256(Path(kwargs['executable']).read_bytes()).hexdigest()))

    def test_configured_context_records_selected_pins_and_replay_rotation_conflict(self):
        with tenant_context(self.a):
            reservation,claim,candidate=self.candidate();fixture=self.configured(reservation);pin=fixture.write();key=uuid.uuid4()
            with override_settings(VERIFICATION_MANIFEST=str(fixture.path),VERIFICATION_MANIFEST_SHA256=pin),patch('sales.artifact_proofs.verify_proof_bundle',side_effect=self.configured_bundle) as engine:
                saved=self.configured_record(reservation,claim,candidate,key)
                self.assertEqual(saved.report['certificate_sha256'],fixture.row['certificate_sha256'])
                self.assertEqual(saved.report['engine_sha256'],fixture.row['engine_sha256'])
                count=engine.call_count;self.assertEqual(self.configured_record(reservation,claim,candidate,key).pk,saved.pk);self.assertEqual(count,engine.call_count)
                # Changing manifest bytes/pin changes operation identity even if effective selected values are the same.
                fixture.path.write_bytes(fixture.path.read_bytes()+b'\n');rotated=hashlib.sha256(fixture.path.read_bytes()).hexdigest()
                with override_settings(VERIFICATION_MANIFEST_SHA256=rotated):
                    with self.assertRaises(ValidationError):self.configured_record(reservation,claim,candidate,key)
            self.assertEqual(FiscalArtifactProof.objects.count(),1)
            self.assertFalse(saved.report['can_finalize'] or saved.report['certificate_trust_verified'])

    def test_configured_context_missing_wrong_unit_and_stale_claim_reject_before_engine(self):
        with tenant_context(self.a):
            reservation,claim,candidate=self.candidate();fixture=self.configured(reservation)
            with override_settings(VERIFICATION_MANIFEST='',VERIFICATION_MANIFEST_SHA256=''),patch('sales.artifact_proofs.verify_proof_bundle') as engine:
                with self.assertRaises(VerificationContextUnavailable):self.configured_record(reservation,claim,candidate)
                engine.assert_not_called()
            fixture.row['egs_preparation_id']=str(uuid.uuid4());pin=fixture.write()
            with override_settings(VERIFICATION_MANIFEST=str(fixture.path),VERIFICATION_MANIFEST_SHA256=pin):
                with self.assertRaises(VerificationContextUnavailable):self.configured_record(reservation,claim,candidate)
            fixture.row['egs_preparation_id']=str(reservation.egs_preparation_id);pin=fixture.write()
            def recover(**kwargs):
                self.assertFalse(connection.in_atomic_block)
                context=load_verification_context(**kwargs);self.resume(reservation);return context
            with override_settings(VERIFICATION_MANIFEST=str(fixture.path),VERIFICATION_MANIFEST_SHA256=pin),patch('sales.verification_context.load_verification_context',side_effect=recover),patch('sales.artifact_proofs.verify_proof_bundle') as engine:
                with self.assertRaises(ValidationError):self.configured_record(reservation,claim,candidate)
                engine.assert_not_called()
            self.assertFalse(FiscalArtifactProof.objects.exists())
        with tenant_context(self.b),patch('sales.verification_context.load_verification_context') as loader:
            with self.assertRaises(PermissionDenied):verification_context_for(self.owner.pk,reservation_id=reservation.pk,claim_id=claim.pk,candidate_id=candidate.pk)
            loader.assert_not_called()

    def test_configured_context_engine_result_mismatch_cannot_persist(self):
        with tenant_context(self.a):
            reservation,claim,candidate=self.candidate();fixture=self.configured(reservation);pin=fixture.write()
            with override_settings(VERIFICATION_MANIFEST=str(fixture.path),VERIFICATION_MANIFEST_SHA256=pin),patch('sales.artifact_proofs.verify_proof_bundle',side_effect=self.bundle):
                with self.assertRaises(ProofBundleError):self.configured_record(reservation,claim,candidate)
            self.assertFalse(FiscalArtifactProof.objects.exists())
