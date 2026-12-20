from contextlib import ExitStack
from dataclasses import replace
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch
from xml.dom import minidom
from django.test import SimpleTestCase
from cryptography.hazmat.primitives.asymmetric import ec
from sales.signed_candidate import compose_signed_candidate
from sales.fiscal_xml import build_invoice_xml, NS
from sales.proof_bundle import ProofBundleError
from sales.qr_tlv import decode_tlv
from sales.signed_info import DS
from .fiscal_fixtures import financial_snapshot, fiscal_context, commercial_buyer
from . import test_proof_bundle as engine_fixtures
from . import test_protected_signing as material_fixtures


class SignedCandidateTests(SimpleTestCase):
    def setUp(self):
        self.qa=engine_fixtures.ProofBundleTests();self.qa.setUp()
        self.material=material_fixtures.ProtectedSigningTests();self.material.setUp();self.addCleanup(self.material.doCleanups)

    def transports(self):
        stack=ExitStack()
        for name,engine in (
            ('sales.signed_candidate.canonical_invoice_hash',self.qa.fixture.invoice_engine),
            ('sales.signed_candidate.canonical_signed_info',self.qa.fixture.engine),
            ('sales.signed_candidate.canonical_signed_properties',self.qa.fixture.properties_engine),
            ('sales.qr_source.canonical_invoice_hash',self.qa.fixture.invoice_engine),
            ('sales.reference_verification.canonical_invoice_hash',self.qa.fixture.invoice_engine),
            ('sales.reference_verification.canonical_signed_properties',self.qa.fixture.properties_engine),
            ('sales.signed_info.canonical_signed_info',self.qa.fixture.engine),
            ('sales.proof_bundle.validate_ubl_schema',self.qa.schema)):
            stack.enter_context(patch(name,side_effect=engine))
        return stack

    def inputs(self,kind='simplified',key=None):
        key=key or self.material.key
        context=self.material.make_context(key);self.material.write_material(context,key)
        snapshot=financial_snapshot()
        fiscal=fiscal_context(issued_at=self.material.at)
        if kind=='standard':fiscal=replace(fiscal,kind=kind,buyer=commercial_buyer(),supply_date=date(2026,11,14),payment_means='10')
        unsigned=build_invoice_xml(snapshot,fiscal)
        hashed=self.qa.fixture.invoice_engine(unsigned)
        _,tree=self.qa.schema_fixture.schemas(True)
        context=replace(context,engine_sha256=hashed.engine_sha256,schema_profile='qa-ubl21-etsi201601-local-import',schema_tree_sha256=tree,
            expected_policy=self.qa.fixture.policy,signature_information_id=engine_fixtures.schema_fixtures.INFO_ID,business_signature_id=engine_fixtures.schema_fixtures.BUSINESS_ID)
        return unsigned,dict(snapshot=snapshot,fiscal_context=fiscal,verification_context=context,expected_canonical_sha256=hashed.canonical_sha256,key_root=str(self.material.keys),password_root=str(self.material.passwords))

    def test_actual_composition_protected_signature_full_bundle_and_independent_xmlsec_both_kinds_curves(self):
        for kind,key in (('simplified',self.material.key),('standard',ec.generate_private_key(ec.SECP256R1()))):
            unsigned,kwargs=self.inputs(kind,key)
            with self.transports():result=compose_signed_candidate(unsigned,**kwargs)
            self.assertEqual(result.canonical.canonical_sha256,kwargs['expected_canonical_sha256'])
            self.assertTrue(result.bundle.local_checks_passed)
            self.assertFalse(result.can_finalize or result.production_ready or result.bundle.certificate_trust_verified)
            self.assertEqual(self.qa.fixture.xmlsec(result.xml,kwargs['verification_context'].certificate_der)['references'],[[2,2]])
            doc=minidom.parseString(result.xml)
            try:
                qr=next(n for n in doc.getElementsByTagNameNS(NS['cac'],'AdditionalDocumentReference') if n.getElementsByTagNameNS(NS['cbc'],'ID')[0].firstChild.data=='QR')
                fields=decode_tlv(qr.getElementsByTagNameNS(NS['cbc'],'EmbeddedDocumentBinaryObject')[0].firstChild.data,kind=kind)
                self.assertEqual(fields[:5],(b'Synthetic optical seller',b'300000000000003',b'2026-11-14T12:00:00Z',b'115.00',b'15.00'))
                self.assertEqual(len(fields[6]),64)
                self.assertEqual(doc.getElementsByTagNameNS(DS,'Signature')[0].getAttribute('Id'),'signature')
            finally:doc.unlink()

    def test_exact_source_hash_and_atomic_reject_before_private_signing(self):
        unsigned,kwargs=self.inputs()
        with patch('sales.signed_candidate.sign_protected_digest') as signer:
            with self.assertRaises(ProofBundleError):compose_signed_candidate(unsigned+b'\n',**kwargs)
            with patch('sales.signed_candidate.connection',SimpleNamespace(in_atomic_block=True)):
                with self.assertRaises(ProofBundleError):compose_signed_candidate(unsigned,**kwargs)
            with self.transports():
                with self.assertRaises(ProofBundleError):compose_signed_candidate(unsigned,**(kwargs|dict(expected_canonical_sha256='a'*64)))
            signer.assert_not_called()
