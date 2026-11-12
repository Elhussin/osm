import base64
from dataclasses import FrozenInstanceError
import hashlib
import json
from pathlib import Path
from unittest.mock import patch
from xml.dom import minidom
from django.test import SimpleTestCase
from cryptography.hazmat.primitives.asymmetric import ec
from sales.signed_info import DS, XADES, SignedInfoError, context_fragment
from sales.signature_policy import ExpectedSignaturePolicy, verify_signature_policy, policy_inputs
from sales.reference_verification import SHA256
from . import test_reference_verification as fixtures


POLICY_URI = "https://zatca.gov.sa/ar/E-Invoicing/SystemsDevelopers/Documents/20230519_ZATCA_Electronic_Invoice_Security_Features_Implementation_Standards_vF.pdf"
POLICY_HASH = "9049935ee34f9d491c592151506984944d036b5f946f77b443321bf580e704d4"


class SignaturePolicyTests(SimpleTestCase):
    setUp = fixtures.ReferenceVerificationTests.setUp
    certificate = fixtures.ReferenceVerificationTests.certificate
    pem = fixtures.ReferenceVerificationTests.pem
    signed = fixtures.ReferenceVerificationTests.signed
    command = fixtures.ReferenceVerificationTests.command
    process = fixtures.ReferenceVerificationTests.process
    engine = fixtures.ReferenceVerificationTests.engine
    properties_engine = fixtures.ReferenceVerificationTests.properties_engine
    invoice_engine = fixtures.ReferenceVerificationTests.invoice_engine
    node = fixtures.ReferenceVerificationTests.node
    resign = fixtures.ReferenceVerificationTests.resign
    refresh_properties = fixtures.ReferenceVerificationTests.refresh_properties
    reference_valid = fixtures.ReferenceVerificationTests.valid
    references_verify = fixtures.ReferenceVerificationTests.verify
    xmlsec = fixtures.ReferenceVerificationTests.xmlsec

    @property
    def policy(self):
        return ExpectedSignaturePolicy(POLICY_URI,bytes.fromhex(POLICY_HASH))

    def valid(self,key=None):
        key = key or self.key
        xml,cert = self.reference_valid(key)
        document = minidom.parseString(xml)
        try:
            document.getElementsByTagNameNS(DS,"Reference")[0].setAttribute("Id","invoice-data")
            props = document.getElementsByTagNameNS(XADES,"SignedProperties")[0]
            signed = document.getElementsByTagNameNS(XADES,"SignedSignatureProperties")[0]
            policy = self.node(document,XADES,"SignaturePolicyIdentifier")
            identifier = self.node(document,XADES,"SignaturePolicyId")
            object_id = self.node(document,XADES,"SigPolicyId")
            object_id.appendChild(self.node(document,XADES,"Identifier",self.policy.identifier))
            identifier.appendChild(object_id)
            digest = self.node(document,XADES,"SigPolicyHash")
            digest.appendChild(self.node(document,DS,"DigestMethod",Algorithm=SHA256))
            digest.appendChild(self.node(document,DS,"DigestValue",base64.b64encode(self.policy.sha256).decode()))
            identifier.appendChild(digest);policy.appendChild(identifier);signed.appendChild(policy)
            data = self.node(document,XADES,"SignedDataObjectProperties")
            format_ = self.node(document,XADES,"DataObjectFormat",ObjectReference="#invoice-data")
            format_.appendChild(self.node(document,XADES,"MimeType","text/xml"))
            data.appendChild(format_);props.appendChild(data)
            self.refresh_properties(document)
            return self.resign(document,cert,key),cert
        finally:document.unlink()

    def verify(self,xml,cert=None,policy=None,curve="secp256k1"):
        with patch("sales.signed_info.canonical_signed_info",side_effect=self.engine),patch("sales.reference_verification.canonical_signed_properties",side_effect=self.properties_engine),patch("sales.reference_verification.canonical_invoice_hash",side_effect=self.invoice_engine):
            return verify_signature_policy(xml,expected_policy=policy or self.policy,certificate_der=cert or self.cert,expected_signing_time=self.at,expected_curve=curve)

    def schema_check(self,xml):
        root = Path(__file__).resolve().parents[2]
        schema = root/"rebuild/.tools/zatca-reference/xades132-201601.xsd"
        dsig = root/"rebuild/.tools/zatca-reference/xmldsig-2008.xsd"
        self.assertEqual(hashlib.sha256(schema.read_bytes()).hexdigest(),"5d491d4031fc98cdc2b515810c70578e9c52dfdc132f1ffa4a267a51084fcb68")
        self.assertEqual(hashlib.sha256(dsig.read_bytes()).hexdigest(),"35cf8197da812c85e40d57891b35c94187569ed474a2dac813ce5090dafcd35c")
        doc = minidom.parseString(xml)
        try:props = context_fragment(doc.getElementsByTagNameNS(XADES,"SignedProperties")[0])
        finally:doc.unlink()
        script = '''import sys,json,base64,tempfile,subprocess,os
from pathlib import Path
data=json.loads(sys.stdin.buffer.read())
with tempfile.TemporaryDirectory(prefix="optics-policy-schema-qa-") as directory:
 work=Path(directory)
 for name in ("schema.xsd","dsig.xsd","properties.xml"):(work/name).write_bytes(base64.b64decode(data[name],validate=True))
 uri="http://www.w3.org/TR/2008/REC-xmldsig-core-20080610/xmldsig-core-schema.xsd"
 catalog='<catalog xmlns="urn:oasis:names:tc:entity:xmlns:xml:catalog"><uri name="'+uri+'" uri="'+(work/"dsig.xsd").as_uri()+'"/><system systemId="'+uri+'" uri="'+(work/"dsig.xsd").as_uri()+'"/></catalog>'
 (work/"catalog.xml").write_text(catalog,encoding="utf-8")
 result=subprocess.run(["/usr/bin/xmllint","--nonet","--noout","--schema",str(work/"schema.xsd"),str(work/"properties.xml")],capture_output=True,env=dict(os.environ,XML_CATALOG_FILES=str(work/"catalog.xml")),timeout=20,check=False)
 print(json.dumps(dict(exit_code=result.returncode,scope="SignedProperties XSD only",production_ready=False)))
'''
        payload = json.dumps({"schema.xsd":base64.b64encode(schema.read_bytes()).decode(),"dsig.xsd":base64.b64encode(dsig.read_bytes()).decode(),"properties.xml":base64.b64encode(props).decode()}).encode()
        return json.loads(self.process(payload,"pdm","run","python","-c",script))

    def test_valid_policy_both_curves_independent_xmlsec_and_etsi_properties_schema(self):
        path = Path(__file__).resolve().parents[1]/".tools/zatca-reference/security-standard-20230519.pdf"
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),POLICY_HASH)
        for key in (self.key,ec.generate_private_key(ec.SECP256R1())):
            xml,cert = self.valid(key)
            proof = self.verify(xml,cert,curve=key.curve.name)
            self.assertTrue(proof.signature_policy_verified and proof.data_object_format_verified and proof.references.reference_digests_verified)
            self.assertFalse(proof.policy_approval_verified or proof.full_xades_verified or proof.invoice_schema_verified or proof.qr_verified or proof.certificate_trust_verified or proof.can_finalize or proof.production_ready)
            self.assertEqual(proof.data_object_reference,"#invoice-data")
            with self.assertRaises(FrozenInstanceError):proof.can_finalize = True
            oracle = self.xmlsec(xml,cert)
            self.assertEqual((oracle["exit_code"],oracle["references"]),(0,[[2,2]]))
            self.assertEqual(self.schema_check(xml)["exit_code"],0,"Independent official SignedProperties XSD check failed; raw details suppressed")

    def test_resigned_policy_identifier_or_digest_substitution_rejected(self):
        xml,cert = self.valid()
        for mode in ("uri","digest"):
            doc = minidom.parseString(xml)
            try:
                if mode=="uri":doc.getElementsByTagNameNS(XADES,"Identifier")[0].firstChild.data = "https://example.invalid/substitute-policy"
                else:doc.getElementsByTagNameNS(XADES,"SigPolicyHash")[0].getElementsByTagNameNS(DS,"DigestValue")[0].firstChild.data = base64.b64encode(b"x"*32).decode()
                self.refresh_properties(doc);changed = self.resign(doc,cert)
                self.references_verify(changed,cert)  # Signature/digests can be valid while policy binding fails.
                with self.assertRaises(SignedInfoError):self.verify(changed,cert)
            finally:doc.unlink()
        for expected in (ExpectedSignaturePolicy("https://example.invalid/other",self.policy.sha256),ExpectedSignaturePolicy(self.policy.identifier,b"x"*32)):
            with self.assertRaises(SignedInfoError):self.verify(xml,cert,policy=expected)

    def test_wrong_object_reference_or_mime_rejected_even_when_resigned(self):
        xml,cert = self.valid()
        for mode in ("properties","external","mime","duplicate"):
            doc = minidom.parseString(xml)
            try:
                format_ = doc.getElementsByTagNameNS(XADES,"DataObjectFormat")[0]
                if mode=="properties":format_.setAttribute("ObjectReference","#props")
                elif mode=="external":format_.setAttribute("ObjectReference","https://external.invalid/data")
                elif mode=="mime":doc.getElementsByTagNameNS(XADES,"MimeType")[0].firstChild.data = "application/xml"
                else:format_.parentNode.appendChild(format_.cloneNode(True))
                self.refresh_properties(doc);changed = self.resign(doc,cert)
                with self.assertRaises(SignedInfoError):self.verify(changed,cert)
            finally:doc.unlink()

    def test_implied_or_transformed_policy_and_unsupported_property_structure_rejected(self):
        xml,cert = self.valid()
        for mode in ("implied","transform","missing_format","bad_id","unknown"):
            doc = minidom.parseString(xml)
            try:
                if mode=="implied":
                    policy = doc.getElementsByTagNameNS(XADES,"SignaturePolicyIdentifier")[0]
                    for child in list(policy.childNodes):policy.removeChild(child)
                    policy.appendChild(self.node(doc,XADES,"SignaturePolicyImplied"))
                elif mode=="transform":
                    policy = doc.getElementsByTagNameNS(XADES,"SignaturePolicyId")[0]
                    policy.insertBefore(self.node(doc,DS,"Transforms"),policy.lastChild)
                elif mode=="missing_format":
                    data = doc.getElementsByTagNameNS(XADES,"SignedDataObjectProperties")[0];data.parentNode.removeChild(data)
                elif mode=="bad_id":doc.getElementsByTagNameNS(DS,"Reference")[0].setAttribute("Id","bad:id")
                else:doc.getElementsByTagNameNS(XADES,"SignedProperties")[0].appendChild(self.node(doc,XADES,"Unsupported"))
                self.refresh_properties(doc);changed = self.resign(doc,cert)
                with self.assertRaises(SignedInfoError):self.verify(changed,cert)
                if mode in ("transform","unknown"):
                    self.assertNotEqual(self.schema_check(changed)["exit_code"],0)
            finally:doc.unlink()

    def test_expected_policy_context_bounds_and_no_implicit_report_context(self):
        for identifier,digest in ((None,b"x"*32),("http://example.invalid/policy",b"x"*32),("https://name:password@example.invalid/policy",b"x"*32),
            ("https://example.invalid/policy?token=value",b"x"*32),("https://example.invalid/policy#fragment",b"x"*32),
            ("https://example.invalid/white space",b"x"*32),("https://@example.invalid/policy",b"x"*32),
            ("https://example.invalid/a\x00b",b"x"*32),("https://example.invalid:bad/policy",b"x"*32),
            ("https://example.invalid/policy",b"x"*31),("https://example.invalid/policy","x"*32)):
            with self.assertRaises(SignedInfoError):ExpectedSignaturePolicy(identifier,digest)
        xml,cert = self.valid()
        with self.assertRaises(SignedInfoError):policy_inputs(xml,expected_policy={"identifier":POLICY_URI,"sha256":POLICY_HASH})
