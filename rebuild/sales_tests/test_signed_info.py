import base64
from dataclasses import FrozenInstanceError
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch
from xml.dom import minidom
from django.test import SimpleTestCase
from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils
from sales.canonical_hash import canonical_signed_info, CanonicalizerUnavailable, C14N11
from sales.signed_info import signed_info_inputs, verify_signed_info, SignedInfoError, DS, XADES, ECDSA_SHA256, SIGNED_PROPERTIES
from sales.stamp_crypto import sign_digest, StampCryptoError
from sales.sdk_qa import sign_synthetic_control
from sales.sdk_validation import validate_xml
from sales.fiscal_xml import build_invoice_xml, FIRST_PIH
from .fiscal_fixtures import financial_snapshot, fiscal_context
from . import test_stamp_crypto as crypto_fixtures


class SignedInfoTests(SimpleTestCase):
    certificate = crypto_fixtures.StampCryptoTests.certificate
    pem = crypto_fixtures.StampCryptoTests.pem

    def setUp(self):
        self.at = datetime(2026,11,12,12,tzinfo=timezone.utc)
        self.key = ec.generate_private_key(ec.SECP256K1())
        self.cert = self.certificate(self.key)

    def engine(self, xml, **kwargs):
        root = Path(__file__).resolve().parents[2]
        process = subprocess.run(["docker", "compose", "--env-file", str(root/"rebuild/.env"), "-f", str(root/"rebuild/compose.yaml"),
            "exec", "-T", "web", "pdm", "run", "python", "manage.py", "canonical_signed_info"], input=xml, capture_output=True, timeout=30, check=False)
        self.assertEqual(process.returncode, 0, "Actual SignedInfo engine unavailable/failed; raw fragment/process details suppressed")
        report = json.loads(process.stdout)
        canonical = base64.b64decode(report["canonical_base64"], validate=True)
        self.assertEqual(hashlib.sha256(canonical).hexdigest(), report["sha256"])
        return canonical, report["engine_version"], report["engine_sha256"]

    def signed(self, key=None):
        key = key or self.key
        cert = self.certificate(key) if key is not self.key else self.cert
        value = base64.b64encode(b"\0"*64).decode()
        digest = base64.b64encode(hashlib.sha256(b"Unverified synthetic reference").digest()).decode()
        xml = f'''<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2" xmlns:ext="urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2" xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2" xmlns:ds="{DS}" xmlns:xades="{XADES}"><ext:UBLExtensions><ext:UBLExtension><ext:ExtensionContent><ds:Signature Id="sig"><ds:SignedInfo><ds:CanonicalizationMethod Algorithm="{C14N11}"/><ds:SignatureMethod Algorithm="{ECDSA_SHA256}"/><ds:Reference URI=""><ds:DigestMethod Algorithm="http://www.w3.org/2001/04/xmlenc#sha256"/><ds:DigestValue>{digest}</ds:DigestValue></ds:Reference><ds:Reference URI="#props" Type="{SIGNED_PROPERTIES}"><ds:DigestMethod Algorithm="http://www.w3.org/2001/04/xmlenc#sha256"/><ds:DigestValue>{digest}</ds:DigestValue></ds:Reference></ds:SignedInfo><ds:SignatureValue>{value}</ds:SignatureValue><ds:KeyInfo><ds:X509Data><ds:X509Certificate>{base64.b64encode(cert).decode()}</ds:X509Certificate></ds:X509Data></ds:KeyInfo><ds:Object><xades:QualifyingProperties Target="#sig"><xades:SignedProperties Id="props"><xades:SignedSignatureProperties><xades:SigningTime>2026-11-12T12:00:00Z</xades:SigningTime></xades:SignedSignatureProperties></xades:SignedProperties></xades:QualifyingProperties></ds:Object></ds:Signature></ext:ExtensionContent></ext:UBLExtension></ext:UBLExtensions><cbc:ID>Synthetic invoice data</cbc:ID></Invoice>'''.encode()
        fragment, _ = signed_info_inputs(xml, certificate_der=cert)
        canonical, _, _ = self.engine(fragment)
        digest = hashlib.sha256(canonical).digest()
        stamp = sign_digest(digest, private_key_pem=self.pem(key), certificate_der=cert, at=self.at, expected_curve=key.curve.name)
        r, s = utils.decode_dss_signature(base64.b64decode(stamp.signature_base64))
        encoded = base64.b64encode(r.to_bytes(32,"big")+s.to_bytes(32,"big"))
        return xml.replace(value.encode(), encoded), cert, canonical

    def verify(self, xml, cert=None, curve="secp256k1"):
        with patch("sales.signed_info.canonical_signed_info", side_effect=self.engine):
            return verify_signed_info(xml, certificate_der=cert or self.cert, at=self.at, expected_curve=curve)

    def test_actual_c14n11_exact_vector_comments_attributes_and_namespace_context(self):
        fragment = f'<ds:SignedInfo xmlns:ds="{DS}" xmlns="urn:unused" b="2" a="1"><!--removed--><ds:X/></ds:SignedInfo>'.encode()
        expected = f'<ds:SignedInfo xmlns="urn:unused" xmlns:ds="{DS}" a="1" b="2"><ds:X></ds:X></ds:SignedInfo>'.encode()
        canonical, _, _ = self.engine(fragment)
        self.assertEqual(canonical, expected)
        for invalid in (b"<Invoice/>", b"<!DOCTYPE x><x/>", b"<broken>", b"x"*2_000_001):
            with self.assertRaises(ValueError): canonical_signed_info(invalid, executable="missing")
        with self.assertRaises(CanonicalizerUnavailable): canonical_signed_info(f'<ds:SignedInfo xmlns:ds="{DS}"/>'.encode(), executable="missing")

    def test_mathematical_signed_info_both_curves_open_ssl_and_proof_limits(self):
        openssl = Path("C:/Program Files/Git/usr/bin/openssl.exe")
        self.assertTrue(openssl.is_file(), "OpenSSL unavailable; verification blocked, not skipped")
        for key in (self.key, ec.generate_private_key(ec.SECP256R1())):
            xml, cert, canonical = self.signed(key)
            proof = self.verify(xml, cert, key.curve.name)
            self.assertTrue(proof.signed_info_signature_verified)
            self.assertFalse(proof.reference_digests_verified or proof.certificate_trust_verified or proof.can_finalize or proof.production_ready)
            self.assertEqual(proof.source_sha256, hashlib.sha256(xml).hexdigest())
            with self.assertRaises(FrozenInstanceError): proof.can_finalize = True
            _, signature = signed_info_inputs(xml, certificate_der=cert)
            with TemporaryDirectory(prefix="optics-signed-info-qa-") as directory:
                work = Path(directory)
                (work/"info.xml").write_bytes(canonical)
                (work/"signature.der").write_bytes(signature)
                from cryptography.hazmat.primitives import serialization
                (work/"public.pem").write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
                result = subprocess.run([str(openssl), "dgst", "-sha256", "-verify", str(work/"public.pem"), "-signature", str(work/"signature.der"), str(work/"info.xml")], capture_output=True, timeout=20, check=False)
                self.assertEqual(result.returncode, 0, "Independent SignedInfo verification failed; raw data suppressed")
            # Deliberately invalid reference digests in this fixture are NOT validated.
            changed = xml.replace(b"Synthetic invoice data", b"Tampered outside SignedInfo")
            partial = self.verify(changed, cert, key.curve.name)
            self.assertTrue(partial.signed_info_signature_verified)
            self.assertFalse(partial.reference_digests_verified or partial.can_finalize)
            self.assertNotEqual(partial.source_sha256, proof.source_sha256)

    def test_signed_info_or_namespace_tampering_rejected_no_fallback(self):
        xml, cert, _ = self.signed()
        for changed in (xml.replace(b'<ds:Reference URI="">', b'<ds:Reference Id="changed" URI="">'),
            xml.replace(b'<Invoice xmlns=', b'<Invoice xmlns:unused="urn:new-binding" xmlns='),
            xml.replace(b'<ds:SignedInfo>', b'<ds:SignedInfo>\n')):
            with self.assertRaises(StampCryptoError): self.verify(changed, cert)
        # Comments are intentionally excluded by the canonicalization URI.
        proof = self.verify(xml.replace(b'<ds:SignedInfo>', b'<ds:SignedInfo><!--ignored-->'), cert)
        self.assertTrue(proof.signed_info_signature_verified)

    def test_wrapping_duplicate_ids_unsupported_methods_external_references_and_context_rejected(self):
        xml, cert, _ = self.signed()
        cases = [xml.replace(b'<cbc:ID>', b'<cbc:ID Id="props">'), xml.replace(b'Id="sig"', b'Id=""'),
            xml.replace(C14N11.encode(), b"urn:unsupported-c14n"), xml.replace(ECDSA_SHA256.encode(), b"urn:unsupported-signature"),
            xml.replace(b'URI=""', b'URI="https://external.invalid/object"'), xml.replace(b'URI="#props"', b'URI="file:///secret"'),
            xml.replace(SIGNED_PROPERTIES.encode(), b"http://www.w3.org/2000/09/xmldsig#SignatureProperties"),
            xml.replace(b'Target="#sig"', b'Target="#other"'), xml.replace(b'<Invoice xmlns=', b'<Invoice xml:base="https://external.invalid/" xmlns='),
            xml.replace(b'<ds:SignatureValue>', b'<ds:SignatureValue><ds:X/>'),
            xml.replace(b'<ds:SignatureValue>', '<ds:SignatureValue>\u00a0'.encode()),
            xml.replace(b'</ds:SignedInfo>', b'<ds:Unexpected/></ds:SignedInfo>')]
        for changed in cases:
            with self.assertRaises(SignedInfoError): signed_info_inputs(changed, certificate_der=cert)
        with self.assertRaises(SignedInfoError): signed_info_inputs(xml, certificate_der=self.certificate(ec.generate_private_key(ec.SECP256K1())))

    def test_der_signature_is_not_xmlsig_raw_r_s_encoding(self):
        xml, cert, _ = self.signed()
        doc = minidom.parseString(xml)
        value = doc.getElementsByTagNameNS(DS, "SignatureValue")[0]
        raw = base64.b64decode(value.firstChild.data)
        der = utils.encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
        value.firstChild.data = base64.b64encode(der).decode()
        try:
            with self.assertRaises(SignedInfoError): signed_info_inputs(doc.toxml(encoding="utf-8"), certificate_der=cert)
        finally: doc.unlink()

    def test_actual_local_sdk_legacy_specimen_can_pass_sdk_but_not_strict_profile(self):
        root = Path(__file__).resolve().parents[2]
        sdk = root/"zatca-envoice-sdk-203/zatca-envoice-sdk-203"
        java = next((root/"rebuild/.tools/java11").glob("*/bin/java.exe"))
        xml, cert, _ = sign_synthetic_control(build_invoice_xml(financial_snapshot(), fiscal_context()), sdk_root=sdk, java=java,
            openssl="C:/Program Files/Git/usr/bin/openssl.exe", legacy_time_control=True)
        result, metadata = validate_xml(xml, sdk_root=sdk, java=java, previous_hash=FIRST_PIH, certificate=cert)
        self.assertTrue(result.passed, "Legacy QA SDK control unexpectedly failed; no approval inferred")
        self.assertEqual(metadata["version"], "3.0.8")
        with self.assertRaises(SignedInfoError): signed_info_inputs(xml, certificate_der=base64.b64decode(cert))
        # Isolate mathematical coverage from the unsupported SDK Type/DER profile.
        document = minidom.parseString(xml)  # Only fresh SDK-produced synthetic QA data.
        try:
            nodes = lambda name: document.getElementsByTagNameNS(DS, name)
            text = lambda node: "".join(c.data for c in node.childNodes if c.nodeType == c.TEXT_NODE)
            signature = base64.b64decode(text(nodes("SignatureValue")[0]))
            self.assertNotEqual(len(signature), 64)
            utils.decode_dss_signature(signature)  # Actual SDK representation is DER.
            public = x509.load_der_x509_certificate(base64.b64decode(cert)).public_key()
            invoice_digest = base64.b64decode(text(nodes("DigestValue")[0]))
            public.verify(signature, invoice_digest, ec.ECDSA(hashes.SHA256()))
            info = nodes("SignedInfo")[0].cloneNode(True)
            ancestor = nodes("SignedInfo")[0]
            while ancestor and ancestor.nodeType == ancestor.ELEMENT_NODE:
                for index in range(ancestor.attributes.length):
                    attr = ancestor.attributes.item(index)
                    if attr.name.startswith("xmlns") and not info.hasAttribute(attr.name):
                        info.setAttributeNS("http://www.w3.org/2000/xmlns/", attr.name, attr.value)
                ancestor = ancestor.parentNode
            try:
                canonical, _, _ = self.engine(info.toxml(encoding="utf-8"))
            finally:
                info.unlink()
            with self.assertRaises(InvalidSignature):
                public.verify(signature, canonical, ec.ECDSA(hashes.SHA256()))
        finally:
            document.unlink()
