import base64
from dataclasses import replace
from unittest.mock import patch
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django_tenants.utils import tenant_context
from access.models import AuditEvent
from access.services import assign_role, revoke_role
from sales.models import FiscalArtifactProof
from sales.protected_signing import probe_signing_material, sign_protected_digest, ProtectedSignerUnavailable
from . import test_configured_verification as fixtures
from . import test_protected_signing as material_fixtures
from . import test_verification_context as context_fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SigningProbeTests(TransactionTestCase):
    # Reuse helpers only; do not inherit and duplicate older test cases.
    setUp=fixtures.ConfiguredVerificationTests.setUp
    login=fixtures.ConfiguredVerificationTests.login
    get=fixtures.ConfiguredVerificationTests.get
    post=fixtures.ConfiguredVerificationTests.post
    profile=fixtures.ConfiguredVerificationTests.profile
    revision=fixtures.ConfiguredVerificationTests.revision
    quote=fixtures.ConfiguredVerificationTests.quote
    save=fixtures.ConfiguredVerificationTests.save
    action=fixtures.ConfiguredVerificationTests.action
    parallel=fixtures.ConfiguredVerificationTests.parallel
    setup_values=fixtures.ConfiguredVerificationTests.setup_values
    mapping=fixtures.ConfiguredVerificationTests.mapping
    confirmed=fixtures.ConfiguredVerificationTests.confirmed
    values=fixtures.ConfiguredVerificationTests.values
    prepare=fixtures.ConfiguredVerificationTests.prepare
    issue=fixtures.ConfiguredVerificationTests.issue
    make_unit=fixtures.ConfiguredVerificationTests.make_unit
    inputs=fixtures.ConfiguredVerificationTests.inputs
    effects=fixtures.ConfiguredVerificationTests.effects
    abandon=fixtures.ConfiguredVerificationTests.abandon
    source=fixtures.ConfiguredVerificationTests.source
    reservation_values=fixtures.ConfiguredVerificationTests.reservation_values
    resume=fixtures.ConfiguredVerificationTests.resume
    slot=fixtures.ConfiguredVerificationTests.slot
    allocate=fixtures.ConfiguredVerificationTests.allocate
    prepared_input=fixtures.ConfiguredVerificationTests.prepared_input
    result=fixtures.ConfiguredVerificationTests.result
    record=fixtures.ConfiguredVerificationTests.record
    hashed=fixtures.ConfiguredVerificationTests.hashed
    stage=fixtures.ConfiguredVerificationTests.stage
    candidate=fixtures.ConfiguredVerificationTests.candidate
    actual_engine=fixtures.ConfiguredVerificationTests.actual_engine
    bundle=fixtures.ConfiguredVerificationTests.bundle

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def configuration(self,reservation):
        material=material_fixtures.ProtectedSigningTests();material.setUp();self.addCleanup(material.doCleanups)
        material.at=reservation.preparation.planned_at;material.crypto.at=material.at
        material.context=material.make_context(material.key,str(self.a.pk),str(reservation.egs_preparation_id))
        material.write_material(material.context,material.key)
        public=context_fixtures.VerificationContextTests();public.setUp();self.addCleanup(public.doCleanups)
        public.row.update(company_id=material.context.company_id,egs_preparation_id=material.context.egs_preparation_id,
            certificate_base64=base64.b64encode(material.context.certificate_der).decode(),certificate_sha256=material.context.certificate_sha256)
        settings=override_settings(VERIFICATION_MANIFEST=str(public.path),VERIFICATION_MANIFEST_SHA256=public.write(),SIGNING_KEY_ROOT=str(material.keys),SIGNING_PASSWORD_ROOT=str(material.passwords))
        return settings,material

    def probe(self,reservation,claim,candidate,actor=None):
        return probe_signing_material(actor or self.owner.pk,reservation_id=reservation.pk,claim_id=claim.pk,candidate_id=candidate.pk)

    def test_actual_encrypted_material_probe_bound_to_claim_audited_without_artifact(self):
        with tenant_context(self.a):
            reservation,claim,candidate=self.candidate();config,material=self.configuration(reservation);before=self.effects()
            with config:
                def actual(digest,**kwargs):
                    self.assertFalse(connection.in_atomic_block)
                    return sign_protected_digest(digest,**kwargs)
                with patch('sales.protected_signing.sign_protected_digest',side_effect=actual):first=self.probe(reservation,claim,candidate)
                self.assertTrue(first.material_match_verified)
                self.assertFalse(first.invoice_signed or first.can_finalize or first.production_ready or first.certificate_trust_verified)
                self.assertEqual(first.source_sha256,candidate.raw_sha256)
                newer=self.resume(reservation)
                second=self.probe(reservation,newer,candidate)
                self.assertNotEqual(first.stamp.digest_base64,second.stamp.digest_base64)
                with patch('sales.protected_signing.sign_protected_digest') as signer:
                    with self.assertRaises(ValidationError):self.probe(reservation,claim,candidate)
                    signer.assert_not_called()
            events=AuditEvent.objects.filter(action='sales.signing.probe_checked')
            self.assertEqual(events.count(),2);self.assertEqual(events.first().target_id,str(candidate.pk))
            self.assertFalse(FiscalArtifactProof.objects.exists());self.assertEqual(candidate.verification_state,'unverified')
            self.assertEqual(self.effects(),before)

    def test_recovery_and_role_revocation_after_real_signing_discard_probe(self):
        with tenant_context(self.a):
            reservation,claim,candidate=self.candidate();config,_=self.configuration(reservation)
            with config:
                def recover(digest,**kwargs):
                    proof=sign_protected_digest(digest,**kwargs);self.resume(reservation);return proof
                with patch('sales.protected_signing.sign_protected_digest',side_effect=recover):
                    with self.assertRaises(ValidationError):self.probe(reservation,claim,candidate)
                claim=reservation.claims.order_by('-version').first()
                grant=assign_role(self.owner.pk,user_id=self.cashier.pk,role_code='integration_admin')
                def revoke(digest,**kwargs):
                    proof=sign_protected_digest(digest,**kwargs);revoke_role(self.owner.pk,assignment_id=grant.pk);return proof
                with patch('sales.protected_signing.sign_protected_digest',side_effect=revoke):
                    with self.assertRaises(PermissionDenied):self.probe(reservation,claim,candidate,self.cashier.pk)
            self.assertFalse(AuditEvent.objects.filter(action='sales.signing.probe_checked').exists())
        with tenant_context(self.b),patch('sales.protected_signing.sign_protected_digest') as signer:
            with self.assertRaises(PermissionDenied):self.probe(reservation,claim,candidate)
            signer.assert_not_called()

    def test_missing_secrets_bad_signer_response_and_audit_rollback_publish_nothing(self):
        with tenant_context(self.a):
            reservation,claim,candidate=self.candidate();config,_=self.configuration(reservation)
            with config:
                with override_settings(SIGNING_KEY_ROOT='',SIGNING_PASSWORD_ROOT=''):
                    with self.assertRaises(ProtectedSignerUnavailable):self.probe(reservation,claim,candidate)
                with patch('sales.protected_signing.audit',side_effect=RuntimeError('Synthetic rollback')):
                    with self.assertRaises(RuntimeError):self.probe(reservation,claim,candidate)
                def corrupt(digest,**kwargs):
                    proof=sign_protected_digest(digest,**kwargs)
                    return replace(proof,signature_base64=base64.b64encode(b'x'*64).decode())
                with patch('sales.protected_signing.sign_protected_digest',side_effect=corrupt):
                    with self.assertRaises(ProtectedSignerUnavailable):self.probe(reservation,claim,candidate)
            self.assertFalse(AuditEvent.objects.filter(action='sales.signing.probe_checked').exists())
            self.assertFalse(FiscalArtifactProof.objects.exists())
