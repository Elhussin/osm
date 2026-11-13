import base64
from dataclasses import asdict
from datetime import date
import hashlib
from unittest.mock import patch
from xml.dom import minidom
from django.test import SimpleTestCase
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from sales.fiscal_xml import NS, build_invoice_xml
from sales.canonical_hash import EXT
from sales.qr_source import QA_PROFILE, verify_qr_source
from sales.qr_tlv import QrBindingError
from sales.signed_info import DS, SignedInfoError
from .fiscal_fixtures import financial_snapshot, fiscal_context, commercial_buyer
from . import test_ubl_schema as fixtures
from .test_qr_tlv import encode


class QrSourceTests(SimpleTestCase):
    setUp = fixtures.UblSchemaTests.setUp
    certificate = fixtures.UblSchemaTests.certificate
    pem = fixtures.UblSchemaTests.pem
    signed = fixtures.UblSchemaTests.signed
    command = fixtures.UblSchemaTests.command
    process = fixtures.UblSchemaTests.process
    engine = fixtures.UblSchemaTests.engine
    properties_engine = fixtures.UblSchemaTests.properties_engine
    invoice_engine = fixtures.UblSchemaTests.invoice_engine
    node = fixtures.UblSchemaTests.node
    resign = fixtures.UblSchemaTests.resign
    refresh_properties = fixtures.UblSchemaTests.refresh_properties
    reference_valid = fixtures.UblSchemaTests.reference_valid
    policy_valid = fixtures.UblSchemaTests.policy_valid
    policy = fixtures.UblSchemaTests.policy
    complete = fixtures.UblSchemaTests.complete
    xmlsec = fixtures.UblSchemaTests.xmlsec

    def candidate(self, context=None):
        xml, cert, digest = self.complete()
        if context is not None:
            template=minidom.parseString(xml)
            target=minidom.parseString(build_invoice_xml(financial_snapshot(),context))
            try:
                target.documentElement.insertBefore(target.importNode(template.getElementsByTagNameNS(EXT,'UBLExtensions')[0],True),target.documentElement.firstChild)
                target.documentElement.insertBefore(target.importNode(template.getElementsByTagNameNS(NS['cac'],'Signature')[0],True),target.getElementsByTagNameNS(NS['cac'],'AccountingSupplierParty')[0])
                self.refresh_properties(target)
                digest=self.invoice_engine(target.toxml(encoding='utf-8')).canonical_sha256
                target.getElementsByTagNameNS(DS,'Reference')[0].getElementsByTagNameNS(DS,'DigestValue')[0].firstChild.data=base64.b64encode(bytes.fromhex(digest)).decode()
                xml=self.resign(target,cert)
            finally:template.unlink();target.unlink()
        doc = minidom.parseString(xml)
        try:
            # Independent fixture construction from known source constants.
            certificate = x509.load_der_x509_certificate(cert)
            fields = {1:b"Synthetic optical seller",2:b"300000000000003",3:b"2026-11-12T12:00:00Z",4:b"115.00",5:b"15.00",
                6:bytes.fromhex(digest),7:base64.b64decode(doc.getElementsByTagNameNS(DS,"SignatureValue")[0].firstChild.data),
                8:certificate.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo),9:certificate.signature}
            if context is not None and context.kind=='standard':del fields[9]
            root = doc.documentElement
            ref = doc.createElementNS(NS['cac'],'cac:AdditionalDocumentReference')
            id_ = doc.createElementNS(NS['cbc'],'cbc:ID');id_.appendChild(doc.createTextNode('QR'));ref.appendChild(id_)
            attachment = doc.createElementNS(NS['cac'],'cac:Attachment')
            payload = doc.createElementNS(NS['cbc'],'cbc:EmbeddedDocumentBinaryObject');payload.setAttribute('mimeCode','text/plain');payload.appendChild(doc.createTextNode(encode(fields)))
            attachment.appendChild(payload);ref.appendChild(attachment)
            root.insertBefore(ref,doc.getElementsByTagNameNS(NS['cac'],'AccountingSupplierParty')[0])
            return doc.toxml(encoding='utf-8'),cert,fields
        finally:doc.unlink()

    def verify(self, xml, cert, **changes):
        kwargs=dict(snapshot=financial_snapshot(),context=fiscal_context(issued_at=self.at),certificate_der=cert,expected_curve='secp256k1',profile=QA_PROFILE)
        kwargs.update(changes)
        # Transports the exact bytes to real Docker xmllint, not canned results.
        with patch('sales.qr_source.canonical_invoice_hash',side_effect=self.invoice_engine),patch('sales.reference_verification.canonical_invoice_hash',side_effect=self.invoice_engine),patch('sales.reference_verification.canonical_signed_properties',side_effect=self.properties_engine),patch('sales.signed_info.canonical_signed_info',side_effect=self.engine):
            return verify_qr_source(xml,**kwargs)

    def mutate(self, xml, fields, tag, value):
        changed=dict(fields);changed[tag]=value
        return xml.replace(encode(fields).encode(),encode(changed).encode())

    def test_real_signature_reference_source_and_qr_association(self):
        xml,cert,fields=self.candidate()
        proof=self.verify(xml,cert)
        self.assertEqual(proof.transport.source_sha256,hashlib.sha256(xml).hexdigest())
        self.assertEqual(proof.transport.source_sha256,proof.references.source_sha256)
        self.assertEqual(proof.references.invoice_sha256,fields[6].hex())
        self.assertTrue(proof.financial_source_binding_verified and proof.signature_key_bytes_bound)
        self.assertFalse(proof.qr_verified or proof.certificate_trust_verified or proof.provider_profile_approved or proof.full_xades_verified or proof.can_finalize or proof.production_ready)
        self.assertEqual(self.xmlsec(xml,cert)['references'],[[2,2]])
        self.assertNotIn('Synthetic optical seller',str(asdict(proof)))

    def test_qr_mutations_preserve_math_but_fail_source_association(self):
        xml,cert,fields=self.candidate()
        # QR is excluded: math must still pass, but each binding must fail.
        for tag in (1,4,6,7,8,9):
            changed=self.mutate(xml,fields,tag,b'SUBSTITUTED')
            with self.assertRaises(QrBindingError):self.verify(changed,cert)

    def test_changed_trusted_source_and_candidate_financial_tamper_rejected(self):
        xml,cert,fields=self.candidate()
        with self.assertRaises(QrBindingError):self.verify(xml,cert,snapshot=financial_snapshot(prices=('230',)))
        with self.assertRaises(SignedInfoError):self.verify(xml.replace(b'115.00',b'116.00'),cert)

    def test_wrong_certificate_profile_and_nonindependent_context_rejected(self):
        xml,cert,fields=self.candidate()
        for profile in ('',None,'automatic','sdk308'):
            with self.assertRaises(QrBindingError):self.verify(xml,cert,profile=profile)
        with self.assertRaises(QrBindingError):self.verify(xml,cert,context=fiscal_context(issued_at=self.at,qr=encode(fields)))
        from cryptography.hazmat.primitives.asymmetric import ec
        other=self.certificate(ec.generate_private_key(ec.SECP256K1()))
        with self.assertRaises(SignedInfoError):self.verify(xml,other)

    def test_representation_never_autodetects_base64_hash_or_signature(self):
        xml,cert,fields=self.candidate()
        for tag in (6,7):
            with self.assertRaises(QrBindingError):self.verify(self.mutate(xml,fields,tag,base64.b64encode(fields[tag])),cert)

    def test_standard_invoice_other_supported_curve_has_no_tag_nine(self):
        from cryptography.hazmat.primitives.asymmetric import ec
        self.key=ec.generate_private_key(ec.SECP256R1())
        self.cert=self.certificate(self.key)
        context=fiscal_context(issued_at=self.at,kind='standard',buyer=commercial_buyer(),supply_date=date(2026,11,12),payment_means='10')
        xml,cert,fields=self.candidate(context)
        proof=self.verify(xml,cert,context=context,expected_curve='secp256r1')
        self.assertEqual(proof.transport.field_count,8)
        self.assertEqual(proof.references.curve,'secp256r1')
        self.assertFalse(proof.qr_verified or proof.can_finalize)
