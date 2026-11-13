from dataclasses import fields, asdict
import hashlib
from types import SimpleNamespace
from unittest.mock import patch
from xml.dom import minidom
from django.test import SimpleTestCase
from sales.proof_bundle import verify_proof_bundle, ProofBundleError
from sales.signature_policy import ExpectedSignaturePolicy
from sales.signed_info import SignedInfoError
from sales.qr_tlv import QrBindingError
from sales.qr_source import QA_PROFILE
from sales.ubl_schema import UblSchemaResult, SchemaUnavailable
from sales.fiscal_xml import NS
from .fiscal_fixtures import financial_snapshot, fiscal_context
from . import test_qr_source as fixtures
from . import test_ubl_schema as schema_fixtures


class ProofBundleTests(SimpleTestCase):
    def setUp(self):
        self.fixture=fixtures.QrSourceTests();self.fixture.setUp()
        self.schema_fixture=schema_fixtures.UblSchemaTests()

    def candidate(self):
        xml,cert,fields=self.fixture.candidate()
        doc=minidom.parseString(xml)
        try:
            # UBL order: all AdditionalDocumentReference before cac:Signature.
            qr=next(n for n in doc.getElementsByTagNameNS(NS['cac'],'AdditionalDocumentReference') if n.getElementsByTagNameNS(NS['cbc'],'ID')[0].firstChild.data=='QR')
            doc.documentElement.insertBefore(qr,doc.getElementsByTagNameNS(NS['cac'],'Signature')[0])
            return doc.toxml(encoding='utf-8'),cert,fields
        finally:doc.unlink()

    def schema(self,xml,**kwargs):
        self.assertEqual(kwargs['signature_information_id'],schema_fixtures.INFO_ID)
        self.assertEqual(kwargs['business_signature_id'],schema_fixtures.BUSINESS_ID)
        current=kwargs['profile']=='qa-ubl21-etsi201601-local-import'
        report=self.schema_fixture.validate(xml,updated=current)
        report.pop('ubl_schema_verified')
        return UblSchemaResult(**{f.name:report[f.name] for f in fields(UblSchemaResult) if f.init})

    def verify(self,xml,cert,**changes):
        _,digest=self.schema_fixture.schemas(True)
        kwargs=dict(snapshot=financial_snapshot(),context=fiscal_context(issued_at=self.fixture.at),certificate_der=cert,
            expected_curve='secp256k1',expected_policy=self.fixture.policy,qr_profile=QA_PROFILE,schema_root='explicit-test-transport',
            schema_tree_sha256=digest,schema_profile='qa-ubl21-etsi201601-local-import',signature_information_id=schema_fixtures.INFO_ID,business_signature_id=schema_fixtures.BUSINESS_ID)
        kwargs.update(changes)
        # These adapters run real Docker engines on exact supplied bytes.
        with patch('sales.proof_bundle.validate_ubl_schema',side_effect=self.schema),patch('sales.qr_source.canonical_invoice_hash',side_effect=self.fixture.invoice_engine),patch('sales.reference_verification.canonical_invoice_hash',side_effect=self.fixture.invoice_engine),patch('sales.reference_verification.canonical_signed_properties',side_effect=self.fixture.properties_engine),patch('sales.signed_info.canonical_signed_info',side_effect=self.fixture.engine):
            return verify_proof_bundle(xml,**kwargs)

    def test_complete_signed_invoice_all_actual_checks_bind_same_bytes(self):
        xml,cert,_=self.candidate()
        proof=self.verify(xml,cert)
        self.assertTrue(proof.local_checks_passed and proof.schema.ubl_schema_verified)
        self.assertEqual(proof.source_sha256,hashlib.sha256(xml).hexdigest())
        self.assertEqual(proof.policy.references,proof.qr_source.references)
        self.assertFalse(proof.full_xades_verified or proof.qr_verified or proof.certificate_trust_verified or proof.provider_profile_approved or proof.can_finalize or proof.production_ready)
        self.assertEqual(self.fixture.xmlsec(xml,cert)['references'],[[2,2]])
        self.assertNotIn('Synthetic optical seller',str(asdict(proof)))

    def test_actual_schema_policy_and_excluded_qr_failures_produce_no_bundle(self):
        xml,cert,fields=self.candidate()
        with self.assertRaises(ProofBundleError):self.verify(xml,cert,schema_profile='original-sdk308-ubl21',schema_tree_sha256=schema_fixtures.BASE_HASH)
        with self.assertRaises(SignedInfoError):self.verify(xml,cert,expected_policy=ExpectedSignaturePolicy('https://example.invalid/other',self.fixture.policy.sha256))
        with self.assertRaises(QrBindingError):self.verify(self.fixture.mutate(xml,fields,8,b'WRONG-KEY'),cert)

    def test_component_source_reference_and_profile_mismatches_fail_closed(self):
        # Boundary stubs isolate orchestration defenses, not cryptographic proof.
        xml=b'synthetic-boundary';digest=hashlib.sha256(xml).hexdigest()
        reference=SimpleNamespace(source_sha256=digest)
        schema=SimpleNamespace(ubl_schema_verified=True,source_sha256=digest,profile='qa',schema_tree_sha256='a'*64)
        policy=SimpleNamespace(references=reference)
        qr=SimpleNamespace(transport=SimpleNamespace(source_sha256=digest),references=reference,profile=QA_PROFILE)
        kwargs=dict(snapshot={},context=SimpleNamespace(issued_at=self.fixture.at),certificate_der=b'QA',expected_curve='secp256k1',expected_policy=self.fixture.policy,
            qr_profile=QA_PROFILE,schema_root='QA',schema_tree_sha256='a'*64,schema_profile='qa',signature_information_id='qa',business_signature_id='qa')
        for mode in ('source','reference','profile','blocked'):
            altered_schema=SimpleNamespace(**vars(schema));altered_qr=SimpleNamespace(**vars(qr))
            if mode=='source':altered_schema.source_sha256='b'*64
            elif mode=='reference':altered_qr.references=SimpleNamespace(source_sha256=digest,invoice_sha256='other')
            elif mode=='profile':altered_qr.profile='other'
            with patch('sales.proof_bundle.validate_ubl_schema',return_value=altered_schema,side_effect=SchemaUnavailable('blocked') if mode=='blocked' else None),patch('sales.proof_bundle.verify_signature_policy',return_value=policy),patch('sales.proof_bundle.verify_qr_source',return_value=altered_qr):
                with self.assertRaises(SchemaUnavailable if mode=='blocked' else ProofBundleError):verify_proof_bundle(xml,**kwargs)

    def test_mutable_source_and_atomic_execution_rejected_before_engines(self):
        with patch('sales.proof_bundle.validate_ubl_schema') as engine:
            kwargs=dict(snapshot={},context=None,certificate_der=b'',expected_curve='secp256k1',expected_policy=None,qr_profile=QA_PROFILE,
                schema_root='qa',schema_tree_sha256='a'*64,schema_profile='qa',signature_information_id='qa',business_signature_id='qa')
            for bad in (bytearray(b'x'),memoryview(b'x'),'',b''):
                with self.assertRaises(ProofBundleError):verify_proof_bundle(bad,**kwargs)
            with patch('sales.proof_bundle.connection',SimpleNamespace(in_atomic_block=True)):
                with self.assertRaises(ProofBundleError):verify_proof_bundle(b'x',**kwargs)
            engine.assert_not_called()
