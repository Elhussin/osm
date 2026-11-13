import hashlib
import uuid
from unittest.mock import patch
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction, IntegrityError, ProgrammingError
from django.db.migrations.executor import MigrationExecutor
from django_tenants.utils import tenant_context
from psycopg import sql
from access.services import assign_role, revoke_role
from directory.db_roles import grant_tenant_runtime
from sales.artifact_proofs import record_artifact_proof, artifact_proofs_for
from sales.models import FiscalArtifactProof
from sales.proof_bundle import ProofBundle, ProofBundleError
from sales.signature_policy import ExpectedSignaturePolicy, PolicyProof
from sales.reference_verification import ReferenceProof
from sales.qr_source import QrSourceProof, QA_PROFILE
from sales.qr_tlv import QrTransportProof
from sales.ubl_schema import UblSchemaResult, SchemaUnavailable
from sales.fiscal_xml import build_invoice_xml
from . import test_artifact_validation as fixtures
from . import test_generation_reservations as base


class ArtifactProofTests(base.GenerationReservationTests):
    slot=fixtures.ArtifactValidationTests.slot
    allocate=fixtures.ArtifactValidationTests.allocate
    prepared_input=fixtures.ArtifactValidationTests.prepared_input
    result=fixtures.ArtifactValidationTests.result
    record=fixtures.ArtifactValidationTests.record
    hashed=fixtures.ArtifactValidationTests.hashed
    stage=fixtures.ArtifactValidationTests.stage
    candidate=fixtures.ArtifactValidationTests.candidate
    actual_engine=fixtures.ArtifactValidationTests.actual_engine

    def verify(self,reservation,claim,candidate,**changes):
        values=dict(reservation_id=reservation.pk,claim_id=claim.pk,candidate_id=candidate.pk,certificate_der=b'synthetic-public-cert',expected_curve='secp256k1',
            expected_policy=ExpectedSignaturePolicy('https://example.invalid/policy',b'p'*32),qr_profile=QA_PROFILE,schema_root='synthetic-cache',schema_tree_sha256='a'*64,
            schema_profile='qa',signature_information_id='qa-info',business_signature_id='qa-business',operation_key=uuid.uuid4(),reason='Synthetic local evidence')
        values.update(changes)
        return record_artifact_proof(self.owner.pk,**values)

    def bundle(self,xml,**kwargs):
        self.assertFalse(connection.in_atomic_block)
        # Storage boundary stub only, NOT cryptographic or schema evidence.
        raw=hashlib.sha256(xml).hexdigest();canonical=self.result(xml).canonical_sha256
        cert=hashlib.sha256(kwargs['certificate_der']).hexdigest()
        reference=ReferenceProof(raw,'b'*64,canonical,'c'*64,cert,kwargs['context'].issued_at.isoformat(),'secp256k1')
        policy=PolicyProof(reference,kwargs['expected_policy'].identifier,kwargs['expected_policy'].sha256.hex(),'#invoice','text/xml')
        qr=QrSourceProof(QrTransportProof(raw,'d'*64,kwargs['context'].kind,9),reference,hashlib.sha256(build_invoice_xml(kwargs['snapshot'],kwargs['context'])).hexdigest(),QA_PROFILE)
        schema=UblSchemaResult(raw,kwargs['schema_profile'],kwargs['schema_tree_sha256'],'20914','a'*64,'passed')
        return ProofBundle(raw,policy,qr,schema)

    def test_evidence_exact_source_replay_rollback_and_failed_or_blocked_no_row(self):
        with tenant_context(self.a):
            reservation,claim,candidate=self.candidate();key=uuid.uuid4();before=self.effects()
            with self.assertRaises(ProofBundleError),transaction.atomic():self.verify(reservation,claim,candidate)
            with patch('sales.artifact_proofs.verify_proof_bundle',side_effect=self.bundle) as engine:
                with patch('sales.artifact_proofs.audit',side_effect=RuntimeError('rollback')):
                    with self.assertRaises(RuntimeError):self.verify(reservation,claim,candidate,operation_key=key)
                self.assertFalse(FiscalArtifactProof.objects.exists())
                row=self.verify(reservation,claim,candidate,operation_key=key);calls=engine.call_count
                self.assertEqual(self.verify(reservation,claim,candidate,operation_key=key).pk,row.pk)
                self.assertEqual(calls,engine.call_count)
                self.assertEqual(engine.call_args.args[0],bytes(candidate.xml))
                self.assertIsNone(engine.call_args.kwargs['context'].qr)
                with self.assertRaises(ValidationError):self.verify(reservation,claim,candidate,operation_key=key,schema_profile='other')
            for error in (ProofBundleError('failed'),SchemaUnavailable('blocked')):
                with patch('sales.artifact_proofs.verify_proof_bundle',side_effect=error):
                    with self.assertRaises(type(error)):self.verify(reservation,claim,candidate)
            self.assertEqual(FiscalArtifactProof.objects.count(),1)
            self.assertFalse(row.report['can_finalize'] or row.report['certificate_trust_verified'])
            self.assertEqual(self.effects(),before);self.assertEqual(candidate.verification_state,'unverified')

    def test_claim_recovery_revoked_role_tenant_scope_and_replay_reauthorization(self):
        with tenant_context(self.a):
            reservation,claim,candidate=self.candidate()
            def recover(xml,**kwargs):
                proof=self.bundle(xml,**kwargs);self.resume(reservation);return proof
            with patch('sales.artifact_proofs.verify_proof_bundle',side_effect=recover):
                with self.assertRaises(ValidationError):self.verify(reservation,claim,candidate)
            claim=reservation.claims.order_by('-version').first()
            grant=assign_role(self.owner.pk,user_id=self.cashier.pk,role_code='integration_admin')
            actor=self.owner;self.owner=self.cashier
            def revoke(xml,**kwargs):
                proof=self.bundle(xml,**kwargs);revoke_role(actor.pk,assignment_id=grant.pk);return proof
            try:
                with patch('sales.artifact_proofs.verify_proof_bundle',side_effect=revoke):
                    with self.assertRaises(PermissionDenied):self.verify(reservation,claim,candidate)
                with patch('sales.artifact_proofs.verify_proof_bundle') as engine:
                    with self.assertRaises(PermissionDenied):self.verify(reservation,claim,candidate)
                    engine.assert_not_called()
            finally:self.owner=actor
            self.assertFalse(FiscalArtifactProof.objects.exists())
            key=uuid.uuid4()
            with patch('sales.artifact_proofs.verify_proof_bundle',side_effect=self.bundle):row=self.verify(reservation,claim,candidate,operation_key=key)
            newer=self.resume(reservation,version=2)
            with self.assertRaises(ValidationError):self.verify(reservation,claim,candidate,operation_key=key)
            self.assertEqual(artifact_proofs_for(self.owner.pk,reservation_id=reservation.pk,claim_id=newer.pk,candidate_id=candidate.pk).get().pk,row.pk)
        with tenant_context(self.b):
            with self.assertRaises(PermissionDenied):artifact_proofs_for(self.owner.pk,reservation_id=reservation.pk,claim_id=newer.pk,candidate_id=candidate.pk)

    def test_same_key_concurrency_and_new_attempt(self):
        with tenant_context(self.a):reservation,claim,candidate=self.candidate()
        key=uuid.uuid4()
        with patch('sales.artifact_proofs.verify_proof_bundle',side_effect=self.bundle):results=self.parallel([lambda:self.verify(reservation,claim,candidate,operation_key=key)]*2)
        self.assertIsNotNone(results[0]);self.assertEqual(results[0],results[1])
        with tenant_context(self.a),patch('sales.artifact_proofs.verify_proof_bundle',side_effect=self.bundle):
            self.verify(reservation,claim,candidate);self.assertEqual(FiscalArtifactProof.objects.count(),2)

    def test_postgresql_guard_runtime_grants_and_additive_migration(self):
        with tenant_context(self.a):
            reservation,claim,candidate=self.candidate()
            executor=MigrationExecutor(connection);leaves=executor.loader.graph.leaf_nodes()
            try:executor.migrate([('sales','0026_artifact_validation_guards')])
            finally:MigrationExecutor(connection).migrate(leaves)
            with patch('sales.artifact_proofs.verify_proof_bundle',side_effect=self.bundle):row=self.verify(reservation,claim,candidate)
            for changes in (dict(can_finalize=True),dict(local_checks_passed=False),dict(qr_verified=True),dict(xml_sha256='b'*64),dict(unsigned_sha256='b'*64),dict(extra_raw='forbidden'),dict(schema_profile=None)):
                with self.assertRaises(IntegrityError),transaction.atomic():FiscalArtifactProof.objects.create(candidate=candidate,recorded_claim=claim,report=row.report|changes,operation_key=uuid.uuid4(),payload_digest='a'*64,reason='invalid',created_by=self.owner)
            newer=self.resume(reservation)
            with self.assertRaises(IntegrityError),transaction.atomic():FiscalArtifactProof.objects.create(candidate=candidate,recorded_claim=claim,report=row.report,operation_key=uuid.uuid4(),payload_digest='a'*64,reason='stale',created_by=self.owner)
            role='qa_artifact_proof_'+uuid.uuid4().hex[:8]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)));grant_tenant_runtime(cursor,self.a.schema_name,role)
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with connection.cursor() as cursor:cursor.execute(sql.SQL('SET ROLE {}').format(sql.Identifier(role)))
                try:
                    with patch('sales.artifact_proofs.verify_proof_bundle',side_effect=self.bundle):self.verify(reservation,newer,candidate)
                    with self.assertRaises(ProgrammingError),transaction.atomic(),connection.cursor() as cursor:cursor.execute('DELETE FROM sales_fiscalartifactproof WHERE false')
                finally:
                    with connection.cursor() as cursor:cursor.execute('RESET ROLE')
                for statement in ("UPDATE sales_fiscalartifactproof SET reason='changed'",'DELETE FROM sales_fiscalartifactproof'):
                    with self.assertRaises(IntegrityError),transaction.atomic(),connection.cursor() as cursor:cursor.execute(statement)
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)));cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))
        with connection.cursor() as cursor:cursor.execute("SELECT to_regclass('public.sales_fiscalartifactproof')");self.assertIsNone(cursor.fetchone()[0])

    def test_source_profile_change_during_verification_prevents_evidence(self):
        from finance.services import save_fiscal_profile
        from finance_tests.test_fiscal import data
        with tenant_context(self.a):
            reservation,claim,candidate=self.candidate()
            def changed(xml,**kwargs):
                proof=self.bundle(xml,**kwargs)
                save_fiscal_profile(self.owner.pk,data=data(commercial_registration='1010101010'),expected_version=2,operation_key=uuid.uuid4(),reason='Changed during proof')
                return proof
            with patch('sales.artifact_proofs.verify_proof_bundle',side_effect=changed):
                with self.assertRaises(ValidationError):self.verify(reservation,claim,candidate)
            self.assertFalse(FiscalArtifactProof.objects.exists())

    def test_actual_signed_saved_candidate_bundle_is_persisted_without_approval(self):
        import base64
        from xml.dom import minidom
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization
        from sales.canonical_hash import EXT
        from sales.signed_info import DS, XADES
        from sales.fiscal_xml import NS
        from sales.proof_bundle import verify_proof_bundle
        from . import test_proof_bundle as actual_fixtures
        from .test_qr_tlv import encode
        with tenant_context(self.a):
            reservation,claim,row=self.prepared_input()
            with patch('sales.generation_hashes.canonical_invoice_hash',side_effect=self.actual_engine):saved_hash=self.record(reservation,claim)
            qa=actual_fixtures.ProofBundleTests();qa.setUp()
            qa.fixture.at=reservation.preparation.planned_at
            qa.fixture.cert=qa.fixture.certificate(qa.fixture.key)
            template,cert,_=qa.fixture.complete()
            template_doc=minidom.parseString(template);doc=minidom.parseString(bytes(row.unsigned_xml))
            try:
                doc.documentElement.insertBefore(doc.importNode(template_doc.getElementsByTagNameNS(EXT,'UBLExtensions')[0],True),doc.documentElement.firstChild)
                business=doc.importNode(template_doc.getElementsByTagNameNS(NS['cac'],'Signature')[0],True)
                doc.documentElement.insertBefore(business,doc.getElementsByTagNameNS(NS['cac'],'AccountingSupplierParty')[0])
                doc.getElementsByTagNameNS(XADES,'SigningTime')[0].firstChild.data=qa.fixture.at.strftime('%Y-%m-%dT%H:%M:%SZ')
                qa.fixture.refresh_properties(doc)
                doc.getElementsByTagNameNS(DS,'Reference')[0].getElementsByTagNameNS(DS,'DigestValue')[0].firstChild.data=saved_hash.invoice_hash
                signed=qa.fixture.resign(doc,cert)
            finally:template_doc.unlink();doc.unlink()
            snapshot=reservation.preparation.invoice.snapshot;totals=snapshot['quote']['totals'];certificate=x509.load_der_x509_certificate(cert)
            doc=minidom.parseString(signed)
            try:
                fields={1:snapshot['seller']['legal_name'].encode(),2:snapshot['seller']['vat_number'].encode(),3:qa.fixture.at.strftime('%Y-%m-%dT%H:%M:%SZ').encode(),
                    4:totals['tax_inclusive'].encode(),5:totals['vat'].encode(),6:bytes.fromhex(saved_hash.canonical_sha256),
                    7:base64.b64decode(doc.getElementsByTagNameNS(DS,'SignatureValue')[0].firstChild.data),
                    8:certificate.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo),9:certificate.signature}
                ref=doc.createElementNS(NS['cac'],'cac:AdditionalDocumentReference');id_=doc.createElementNS(NS['cbc'],'cbc:ID');id_.appendChild(doc.createTextNode('QR'));ref.appendChild(id_)
                attachment=doc.createElementNS(NS['cac'],'cac:Attachment');payload=doc.createElementNS(NS['cbc'],'cbc:EmbeddedDocumentBinaryObject');payload.setAttribute('mimeCode','text/plain');payload.appendChild(doc.createTextNode(encode(fields)));attachment.appendChild(payload);ref.appendChild(attachment)
                doc.documentElement.insertBefore(ref,doc.getElementsByTagNameNS(NS['cac'],'Signature')[0]);xml=doc.toxml(encoding='utf-8')
            finally:doc.unlink()
            with patch('sales.artifact_candidates.canonical_invoice_hash',side_effect=self.actual_engine):candidate=self.stage(reservation,claim,xml)
            _,tree=qa.schema_fixture.schemas(True)
            def actual(xml,**kwargs):
                self.assertFalse(connection.in_atomic_block);self.assertEqual(xml,bytes(candidate.xml))
                return verify_proof_bundle(xml,**kwargs)
            with patch('sales.artifact_proofs.verify_proof_bundle',side_effect=actual),patch('sales.proof_bundle.validate_ubl_schema',side_effect=qa.schema),patch('sales.qr_source.canonical_invoice_hash',side_effect=qa.fixture.invoice_engine),patch('sales.reference_verification.canonical_invoice_hash',side_effect=qa.fixture.invoice_engine),patch('sales.reference_verification.canonical_signed_properties',side_effect=qa.fixture.properties_engine),patch('sales.signed_info.canonical_signed_info',side_effect=qa.fixture.engine):
                saved=self.verify(reservation,claim,candidate,certificate_der=cert,expected_policy=qa.fixture.policy,schema_tree_sha256=tree,schema_profile='qa-ubl21-etsi201601-local-import',signature_information_id=actual_fixtures.schema_fixtures.INFO_ID,business_signature_id=actual_fixtures.schema_fixtures.BUSINESS_ID)
            self.assertEqual(saved.report['xml_sha256'],candidate.raw_sha256)
            self.assertEqual(saved.report['unsigned_sha256'],row.source_sha256)
            self.assertFalse(saved.report['can_finalize'] or saved.report['provider_profile_approved'])
