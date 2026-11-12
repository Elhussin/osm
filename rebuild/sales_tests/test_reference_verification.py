import base64
from datetime import timedelta
import hashlib
import json
from pathlib import Path
import subprocess
from unittest.mock import patch
from xml.dom import minidom
from django.test import SimpleTestCase
from cryptography.hazmat.primitives.asymmetric import ec, utils
from sales.canonical_hash import InvoiceHash, C14N11
from sales.fiscal_xml import NS
from sales.reference_verification import verify_references, reference_inputs, EXCLUSIONS, XPATH, SHA256
from sales.signed_info import DS, XADES, XMLNS, SignedInfoError, signed_info_inputs, context_fragment
from sales.stamp_crypto import sign_digest
from . import test_signed_info as fixtures


class ReferenceVerificationTests(SimpleTestCase):
    setUp = fixtures.SignedInfoTests.setUp
    certificate = fixtures.SignedInfoTests.certificate
    pem = fixtures.SignedInfoTests.pem
    signed = fixtures.SignedInfoTests.signed

    def command(self, *args):
        root = Path(__file__).resolve().parents[2]
        return ["docker","compose","--env-file",str(root/"rebuild/.env"),"-f",str(root/"rebuild/compose.yaml"),"exec","-T","web",*args]

    def process(self, xml, *args):
        result = subprocess.run(self.command(*args),input=xml,capture_output=True,timeout=30,check=False)
        self.assertEqual(result.returncode,0,"Actual XML control unavailable/failed; raw data suppressed")
        return result.stdout

    def engine(self, xml, **kwargs):
        report = json.loads(self.process(xml,"pdm","run","python","manage.py","canonical_signed_info"))
        return base64.b64decode(report["canonical_base64"]),report["engine_version"],report["engine_sha256"]

    def properties_engine(self, xml, **kwargs):
        report = json.loads(self.process(xml,"pdm","run","python","manage.py","canonical_signed_info","--kind","properties"))
        return base64.b64decode(report["canonical_base64"]),report["engine_version"],report["engine_sha256"]

    def invoice_engine(self, xml, **kwargs):
        report = json.loads(self.process(xml,"pdm","run","python","manage.py","canonical_invoice_hash","--stdin"))
        return InvoiceHash(**{k:report[k] for k in ("source_sha256","canonical_sha256","invoice_hash","canonical_size","engine_version","engine_sha256")})

    def node(self, document, namespace, name, text=None, **attrs):
        prefix = "ds" if namespace==DS else "xades"
        node = document.createElementNS(namespace,prefix+":"+name)
        for key,value in attrs.items():node.setAttribute(key,value)
        if text is not None:node.appendChild(document.createTextNode(text))
        return node

    def resign(self, document, cert, key=None):
        key = key or self.key
        xml = document.toxml(encoding="utf-8")
        fragment,_ = signed_info_inputs(xml,certificate_der=cert)
        canonical,_,_ = self.engine(fragment)
        proof = sign_digest(hashlib.sha256(canonical).digest(),private_key_pem=self.pem(key),certificate_der=cert,at=self.at,expected_curve=key.curve.name)
        r,s = utils.decode_dss_signature(base64.b64decode(proof.signature_base64))
        document.getElementsByTagNameNS(DS,"SignatureValue")[0].firstChild.data = base64.b64encode(r.to_bytes(32,"big")+s.to_bytes(32,"big")).decode()
        return document.toxml(encoding="utf-8")

    def refresh_properties(self, document):
        props = document.getElementsByTagNameNS(XADES,"SignedProperties")[0]
        canonical,_,_ = self.properties_engine(context_fragment(props))
        document.getElementsByTagNameNS(DS,"Reference")[1].getElementsByTagNameNS(DS,"DigestValue")[0].firstChild.data = base64.b64encode(hashlib.sha256(canonical).digest()).decode()

    def valid(self, key=None):
        key = key or self.key
        xml,cert,_ = self.signed(key)
        document = minidom.parseString(xml)
        try:
            document.documentElement.setAttributeNS(XMLNS,"xmlns:cac",NS["cac"])
            refs = document.getElementsByTagNameNS(DS,"Reference")
            for index,reference in enumerate(refs):
                transforms = self.node(document,DS,"Transforms")
                if index==0:
                    for expression in EXCLUSIONS:
                        transform = self.node(document,DS,"Transform",Algorithm=XPATH)
                        transform.appendChild(self.node(document,DS,"XPath",expression))
                        transforms.appendChild(transform)
                transforms.appendChild(self.node(document,DS,"Transform",Algorithm=C14N11))
                reference.insertBefore(transforms,reference.firstChild)
            signed = document.getElementsByTagNameNS(XADES,"SignedSignatureProperties")[0]
            certs = self.node(document,XADES,"SigningCertificateV2")
            certificate = self.node(document,XADES,"Cert");digest = self.node(document,XADES,"CertDigest")
            digest.appendChild(self.node(document,DS,"DigestMethod",Algorithm=SHA256))
            digest.appendChild(self.node(document,DS,"DigestValue",base64.b64encode(hashlib.sha256(cert).digest()).decode()))
            certificate.appendChild(digest);certs.appendChild(certificate);signed.appendChild(certs)
            self.refresh_properties(document)
            invoice = self.invoice_engine(document.toxml(encoding="utf-8"))
            refs[0].getElementsByTagNameNS(DS,"DigestValue")[0].firstChild.data = invoice.invoice_hash
            return self.resign(document,cert,key),cert
        finally:document.unlink()

    def verify(self, xml, cert=None, **changes):
        with patch("sales.signed_info.canonical_signed_info",side_effect=self.engine), patch("sales.reference_verification.canonical_signed_properties",side_effect=self.properties_engine),patch("sales.reference_verification.canonical_invoice_hash",side_effect=self.invoice_engine):
            return verify_references(xml,**(dict(certificate_der=cert or self.cert,expected_signing_time=self.at,expected_curve="secp256k1") | changes))

    def test_actual_valid_references_both_curves_but_no_policy_qr_trust_or_finalization(self):
        for key in (self.key,ec.generate_private_key(ec.SECP256R1())):
            xml,cert = self.valid(key)
            proof = self.verify(xml,cert,expected_curve=key.curve.name)
            self.assertTrue(proof.reference_digests_verified and proof.signed_info_signature_verified and proof.leaf_certificate_binding_verified and proof.signing_time_binding_verified)
            self.assertFalse(proof.signature_policy_verified or proof.full_xades_verified or proof.qr_verified or proof.certificate_trust_verified or proof.can_finalize or proof.production_ready)
            self.assertEqual(proof.source_sha256,hashlib.sha256(xml).hexdigest())

    def test_changed_invoice_or_property_digest_rejected(self):
        xml,cert = self.valid()
        for changed in (xml.replace(b"Synthetic invoice data",b"Changed invoice content"),xml.replace(b"2026-11-12T12:00:00Z",b"2026-11-12T12:00:01Z")):
            with self.assertRaises(SignedInfoError):self.verify(changed,cert)
        document = minidom.parseString(xml)
        try:
            document.getElementsByTagNameNS(DS,"Reference")[0].getElementsByTagNameNS(DS,"DigestValue")[0].firstChild.data = base64.b64encode(b"x"*32).decode()
            changed = self.resign(document,cert)
            with self.assertRaises(SignedInfoError):self.verify(changed,cert)
        finally:document.unlink()

    def test_resigned_properties_cannot_override_expected_time_or_leaf_certificate(self):
        xml,cert = self.valid()
        for mode in ("time","certificate"):
            document = minidom.parseString(xml)
            try:
                if mode=="time":document.getElementsByTagNameNS(XADES,"SigningTime")[0].firstChild.data = "2026-11-12T12:00:01Z"
                else:document.getElementsByTagNameNS(XADES,"CertDigest")[0].getElementsByTagNameNS(DS,"DigestValue")[0].firstChild.data = base64.b64encode(b"x"*32).decode()
                self.refresh_properties(document)
                changed = self.resign(document,cert)
                with self.assertRaises(SignedInfoError):self.verify(changed,cert)
            finally:document.unlink()
        for at in (None,self.at.replace(tzinfo=None),self.at+timedelta(microseconds=1),self.at+timedelta(seconds=1)):
            with self.assertRaises(ValueError):self.verify(xml,cert,expected_signing_time=at)

    def test_resigned_unsupported_transforms_namespace_or_algorithm_rejected(self):
        xml,cert = self.valid()
        for mode in ("global_xpath","namespace","xslt","hash","properties_c14n"):
            document = minidom.parseString(xml)
            try:
                if mode=="global_xpath":
                    node = document.getElementsByTagNameNS(DS,"XPath")[0];node.firstChild.data = node.firstChild.data.replace("not(","not(//")
                elif mode=="namespace":document.getElementsByTagNameNS(DS,"XPath")[0].setAttributeNS(XMLNS,"xmlns:ext","urn:wrong")
                elif mode=="xslt":document.getElementsByTagNameNS(DS,"Transform")[0].setAttribute("Algorithm","http://www.w3.org/TR/1999/REC-xslt-19991116")
                elif mode=="hash":document.getElementsByTagNameNS(DS,"DigestMethod")[0].setAttribute("Algorithm","urn:unsupported-hash")
                else:document.getElementsByTagNameNS(DS,"Reference")[1].getElementsByTagNameNS(DS,"Transform")[0].setAttribute("Algorithm","urn:unsupported-c14n")
                changed = self.resign(document,cert)
                with self.assertRaises(SignedInfoError):self.verify(changed,cert)
            finally:document.unlink()

    def test_excluded_qr_can_change_but_remains_unverified(self):
        xml,cert = self.valid()
        qr = b'<cac:AdditionalDocumentReference><cbc:ID>QR</cbc:ID><cbc:DocumentDescription>Invalid synthetic QR</cbc:DocumentDescription></cac:AdditionalDocumentReference>'
        changed = xml.replace(b'</Invoice>',qr+b'</Invoice>')
        self.assertNotEqual(changed,xml)
        proof = self.verify(changed,cert)
        self.assertTrue(proof.reference_digests_verified)
        self.assertFalse(proof.qr_verified or proof.full_xades_verified or proof.can_finalize)

    def test_real_xpath_global_and_relative_expressions_are_not_equivalent(self):
        xml,cert = self.valid()
        predicate = "*[local-name()='UBLExtensions' and namespace-uri()='urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2']"
        global_ = self.process(xml,"/usr/bin/xmllint","--nonet","--xpath","not(//ancestor-or-self::"+predicate+")","-").strip()
        relative = self.process(xml,"/usr/bin/xmllint","--nonet","--xpath","not(ancestor-or-self::"+predicate+")","-").strip()
        self.assertEqual((global_,relative),(b"false",b"true"))

    def xmlsec(self, xml, cert):
        script = '''import sys,json,base64,re,subprocess,tempfile
from pathlib import Path
data=json.loads(sys.stdin.buffer.read())
with tempfile.TemporaryDirectory(prefix="optics-xmlsec-qa-") as directory:
 work=Path(directory)
 (work/"source.xml").write_bytes(base64.b64decode(data["xml"],validate=True))
 (work/"certificate.der").write_bytes(base64.b64decode(data["certificate"],validate=True))
 result=subprocess.run(["/usr/bin/xmlsec1","--verify","--insecure","--enabled-reference-uris","empty,same-doc","--id-attr:Id","http://uri.etsi.org/01903/v1.3.2#:SignedProperties","--pubkey-cert-der",str(work/"certificate.der"),str(work/"source.xml")],capture_output=True,timeout=20,check=False)
 counts=re.findall(rb"SignedInfo References \\(ok/all\\): ([0-9]+)/([0-9]+)",result.stderr)
 print(json.dumps(dict(exit_code=result.returncode,references=[list(map(int,pair)) for pair in counts],certificate_trust_verified=False)))
'''
        payload = json.dumps(dict(xml=base64.b64encode(xml).decode(),certificate=base64.b64encode(cert).decode())).encode()
        return json.loads(self.process(payload,"pdm","run","python","-c",script))

    def test_independent_xmlsec_core_verification_and_empty_coverage_attack_rejection(self):
        for key in (self.key,ec.generate_private_key(ec.SECP256R1())):
            xml,cert = self.valid(key)
            report = self.xmlsec(xml,cert)
            self.assertEqual(report["exit_code"],0,"Independent XMLDSig verification failed; raw details suppressed")
            self.assertEqual(report["references"],[[2,2]])
            self.assertFalse(report["certificate_trust_verified"])
            changed = xml.replace(b"Synthetic invoice data",b"Tampered invoice data")
            self.assertNotEqual(self.xmlsec(changed,cert)["exit_code"],0)
        # A mathematically valid signature can cover an empty invoice node-set.
        xml,cert = self.valid()
        document = minidom.parseString(xml)
        try:
            xpath = document.getElementsByTagNameNS(DS,"XPath")[0]
            xpath.firstChild.data = xpath.firstChild.data.replace("not(","not(//")
            document.getElementsByTagNameNS(DS,"Reference")[0].getElementsByTagNameNS(DS,"DigestValue")[0].firstChild.data = base64.b64encode(hashlib.sha256(b"").digest()).decode()
            empty_coverage = self.resign(document,cert)
        finally:document.unlink()
        report = self.xmlsec(empty_coverage,cert)
        self.assertEqual((report["exit_code"],report["references"]),(0,[[2,2]]))
        with self.assertRaises(SignedInfoError):self.verify(empty_coverage,cert)
