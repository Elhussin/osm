import base64
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
from scripts.verification_resources import sdk_root, reference_root
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from xml.dom import minidom
from django.test import SimpleTestCase
from sales.canonical_hash import EXT
from sales.fiscal_xml import build_invoice_xml, NS
from sales.signed_info import DS, XADES, XMLNS, SignedInfoError
from sales.ubl_schema import envelope_inputs, validate_ubl_schema, _schemas, SchemaUnavailable, SIG, SAC, SBC, XADES_METHOD, INVOICE_XSD
from .fiscal_fixtures import financial_snapshot, fiscal_context
from . import test_signature_policy as fixtures


BASE_HASH = "105440b9be6e3d817dfe8ba1bfba3fc968064c1c6cbb8841209b13dc1244db02"
INFO_ID = "urn:oasis:names:specification:ubl:signature:1"
BUSINESS_ID = "urn:oasis:names:specification:ubl:signature:Invoice"
ROOT = Path(__file__).resolve().parents[2]


def tree_hash(data):
    manifest = [(name,hashlib.sha256(value).hexdigest()) for name,value in sorted(data.items())]
    return hashlib.sha256(json.dumps(manifest,separators=(",",":")).encode()).hexdigest()


class UblSchemaTests(SimpleTestCase):
    setUp = fixtures.SignaturePolicyTests.setUp
    certificate = fixtures.SignaturePolicyTests.certificate
    pem = fixtures.SignaturePolicyTests.pem
    signed = fixtures.SignaturePolicyTests.signed
    command = fixtures.SignaturePolicyTests.command
    process = fixtures.SignaturePolicyTests.process
    engine = fixtures.SignaturePolicyTests.engine
    properties_engine = fixtures.SignaturePolicyTests.properties_engine
    invoice_engine = fixtures.SignaturePolicyTests.invoice_engine
    node = fixtures.SignaturePolicyTests.node
    resign = fixtures.SignaturePolicyTests.resign
    refresh_properties = fixtures.SignaturePolicyTests.refresh_properties
    reference_valid = fixtures.SignaturePolicyTests.reference_valid
    policy_valid = fixtures.SignaturePolicyTests.valid
    policy_verify = fixtures.SignaturePolicyTests.verify
    policy = fixtures.SignaturePolicyTests.policy
    xmlsec = fixtures.SignaturePolicyTests.xmlsec

    def schemas(self, updated):
        root = sdk_root()/"Data/Schemas"
        data = {p.relative_to(root).as_posix():p.read_bytes() for p in sorted(root.rglob("*.xsd"))}
        self.assertEqual(tree_hash(data),BASE_HASH,"Original public SDK schema tree changed")
        if updated:
            source = (reference_root()/"xades132-201601.xsd").read_bytes()
            self.assertEqual(hashlib.sha256(source).hexdigest(),"5d491d4031fc98cdc2b515810c70578e9c52dfdc132f1ffa4a267a51084fcb68")
            remote = b"http://www.w3.org/TR/2008/REC-xmldsig-core-20080610/xmldsig-core-schema.xsd"
            self.assertEqual(source.count(remote),1)
            # Separate named QA profile. Original SDK tree is NEVER modified.
            data["xsds/UBL2.1/xsd/common/UBL-XAdESv132-2.1.xsd"] = source.replace(remote,b"UBL-xmldsig-core-schema-2.1.xsd")
        return data,tree_hash(data)

    def complete(self):
        signature_xml,cert = self.policy_valid()
        source = build_invoice_xml(financial_snapshot(),fiscal_context(issued_at=self.at))
        original_digest = self.invoice_engine(source).canonical_sha256
        template = minidom.parseString(signature_xml);document = minidom.parseString(source)
        try:
            def element(namespace,name,prefix):return document.createElementNS(namespace,prefix+":"+name)
            root = document.documentElement
            extensions = element(EXT,"UBLExtensions","ext");extension = element(EXT,"UBLExtension","ext")
            uri = element(EXT,"ExtensionURI","ext");uri.appendChild(document.createTextNode(XADES_METHOD))
            content = element(EXT,"ExtensionContent","ext");apex = element(SIG,"UBLDocumentSignatures","sig")
            for prefix,namespace in (("sig",SIG),("sac",SAC),("sbc",SBC),("ds",DS),("xades",XADES)):
                apex.setAttributeNS(XMLNS,"xmlns:"+prefix,namespace)
            info = element(SAC,"SignatureInformation","sac")
            for namespace,name,prefix,value in ((NS["cbc"],"ID","cbc",INFO_ID),(SBC,"ReferencedSignatureID","sbc",BUSINESS_ID)):
                node = element(namespace,name,prefix);node.appendChild(document.createTextNode(value));info.appendChild(node)
            info.appendChild(document.importNode(template.getElementsByTagNameNS(DS,"Signature")[0],True))
            apex.appendChild(info);content.appendChild(apex);extension.appendChild(uri);extension.appendChild(content);extensions.appendChild(extension)
            root.insertBefore(extensions,root.firstChild)
            business = element(NS["cac"],"Signature","cac")
            for name,value in (("ID",BUSINESS_ID),("SignatureMethod",XADES_METHOD)):
                node = element(NS["cbc"],name,"cbc");node.appendChild(document.createTextNode(value));business.appendChild(node)
            root.insertBefore(business,document.getElementsByTagNameNS(NS["cac"],"AccountingSupplierParty")[0])
            self.refresh_properties(document)
            invoice = self.invoice_engine(document.toxml(encoding="utf-8"))
            self.assertEqual(invoice.canonical_sha256,original_digest,"Envelope must not alter immutable invoice digest")
            document.getElementsByTagNameNS(DS,"Reference")[0].getElementsByTagNameNS(DS,"DigestValue")[0].firstChild.data = invoice.invoice_hash
            xml = self.resign(document,cert)
            self.assertIn(b"12:00:00Z",xml)
            return xml,cert,original_digest
        finally:template.unlink();document.unlink()

    def validate(self, xml, updated=True):
        data,digest = self.schemas(updated)
        script = '''import os,sys,json,base64,tempfile
from pathlib import Path,PurePosixPath
os.environ.setdefault("DJANGO_SETTINGS_MODULE","config.settings")
import django;django.setup()
from dataclasses import asdict
from sales.ubl_schema import validate_ubl_schema,SchemaUnavailable
data=json.loads(sys.stdin.buffer.read())
with tempfile.TemporaryDirectory(prefix="optics-schema-control-") as directory:
 root=Path(directory)
 for name,value in data["files"].items():
  rel=PurePosixPath(name)
  assert not rel.is_absolute() and ".." not in rel.parts
  path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(base64.b64decode(value,validate=True))
 try:
  result=validate_ubl_schema(base64.b64decode(data["xml"],validate=True),schema_root=root,expected_tree_sha256=data["tree"],profile=data["profile"],signature_information_id=data["info"],business_signature_id=data["business"])
  print(json.dumps(dict(asdict(result),ubl_schema_verified=result.ubl_schema_verified)))
 except (ValueError,SchemaUnavailable) as error:
  print(json.dumps(dict(status="blocked" if isinstance(error,SchemaUnavailable) else "failed",ubl_schema_verified=False,can_finalize=False,production_ready=False)))
'''
        payload = dict(files={k:base64.b64encode(v).decode() for k,v in data.items()},xml=base64.b64encode(xml).decode(),tree=digest,
            profile="qa-ubl21-etsi201601-local-import" if updated else "original-sdk308-ubl21",info=INFO_ID,business=BUSINESS_ID)
        return json.loads(self.process(json.dumps(payload).encode(),"pdm","run","python","-c",script))

    def test_complete_invoice_current_policy_signature_envelope_and_explicit_schema_profiles(self):
        xml,cert,digest = self.complete()
        self.assertEqual(envelope_inputs(xml,signature_information_id=INFO_ID,business_signature_id=BUSINESS_ID),"sig")
        policy = self.policy_verify(xml,cert)
        self.assertEqual(policy.references.invoice_sha256,digest)
        self.assertEqual(self.xmlsec(xml,cert)["references"],[[2,2]])
        original = self.validate(xml,updated=False)
        current = self.validate(xml,updated=True)
        self.assertEqual(original["status"],"failed","Original schema compatibility changed; review explicitly")
        self.assertEqual(current["status"],"passed","Separate updated QA schema failed; raw details suppressed")
        self.assertTrue(current["ubl_schema_verified"])
        self.assertEqual(current["source_sha256"],policy.references.source_sha256)
        self.assertNotEqual(original["schema_tree_sha256"],current["schema_tree_sha256"])
        self.assertFalse(current["cryptographic_signature_verified"] or current["full_xades_verified"] or current["provider_profile_approved"] or current["certificate_trust_verified"] or current["can_finalize"] or current["production_ready"])

    def test_whole_invoice_field_type_order_and_missing_business_content_rejected(self):
        xml,cert,_ = self.complete()
        document = minidom.parseString(xml)
        try:
            document.getElementsByTagNameNS(NS["cbc"],"IssueDate")[0].firstChild.data = "not-a-date"
            self.assertEqual(self.validate(document.toxml(encoding="utf-8"))["status"],"failed")
        finally:document.unlink()
        document = minidom.parseString(xml)
        try:
            node = document.getElementsByTagNameNS(NS["cac"],"AccountingSupplierParty")[0];node.parentNode.removeChild(node)
            self.assertEqual(self.validate(document.toxml(encoding="utf-8"))["status"],"failed")
        finally:document.unlink()

    def test_envelope_substitution_lax_extension_or_external_hints_rejected(self):
        xml,cert,_ = self.complete()
        for changed in (xml.replace(INFO_ID.encode(),b"other-info"),xml.replace(BUSINESS_ID.encode(),b"other-business"),
            xml.replace(XADES_METHOD.encode(),b"urn:wrong-method"),xml.replace(b'<sig:UBLDocumentSignatures',b'<sig:OtherApex').replace(b'</sig:UBLDocumentSignatures>',b'</sig:OtherApex>'),
            xml.replace(b'<Invoice ',b'<Invoice xml:base="https://external.invalid/" '),
            xml.replace(b'<Invoice ',b'<Invoice xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:schemaLocation="urn:x https://external.invalid/x.xsd" ')):
            with self.assertRaises(ValueError):envelope_inputs(changed,signature_information_id=INFO_ID,business_signature_id=BUSINESS_ID)
        for bad in (b"<!DOCTYPE Invoice><Invoice/>",b"<Invoice/>"):
            with self.assertRaises(ValueError):envelope_inputs(bad,signature_information_id=INFO_ID,business_signature_id=BUSINESS_ID)

    def test_schema_cache_tampering_paths_and_runtime_failures_are_blocked(self):
        data,digest = self.schemas(True)
        with TemporaryDirectory(prefix="optics-host-schema-qa-") as directory:
            root = Path(directory)
            for name,value in data.items():
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(value)
            self.assertEqual(_schemas(root,digest)[1],digest)
            with self.assertRaises(SchemaUnavailable):_schemas(root,"a"*64)
            target = root/INVOICE_XSD
            original = target.read_bytes();target.write_bytes(original+b"\n")
            with self.assertRaises(SchemaUnavailable):_schemas(root,digest)
            target.write_bytes(original.replace(b"../common/UBL-CommonAggregateComponents-2.1.xsd",b"../../../../outside.xsd"))
            altered = {p.relative_to(root).as_posix():p.read_bytes() for p in sorted(root.rglob("*.xsd"))}
            self.assertNotEqual(target.read_bytes(),original)
            with self.assertRaises(SchemaUnavailable):_schemas(root,tree_hash(altered))
        with patch("sales.ubl_schema.connection",SimpleNamespace(in_atomic_block=True)):
            with self.assertRaises(SchemaUnavailable):validate_ubl_schema(b"",schema_root="missing",expected_tree_sha256=digest,profile="qa",signature_information_id=INFO_ID,business_signature_id=BUSINESS_ID)

    def test_engine_missing_timeout_or_compile_errors_never_pass(self):
        xml,cert,_ = self.complete()
        data,digest = self.schemas(True)
        kwargs = dict(schema_root="synthetic",expected_tree_sha256=digest,profile="qa",signature_information_id=INFO_ID,business_signature_id=BUSINESS_ID)
        for error in (FileNotFoundError("synthetic"),subprocess.TimeoutExpired("synthetic",1)):
            with patch("sales.ubl_schema._schemas",return_value=(data,digest)),patch("sales.ubl_schema.subprocess.run",side_effect=error):
                with self.assertRaises(SchemaUnavailable):validate_ubl_schema(xml,**kwargs)
        version = SimpleNamespace(returncode=0,stdout=b"",stderr=b"xmllint: using libxml version 20914")
        with patch("sales.ubl_schema._schemas",return_value=(data,digest)),patch("sales.ubl_schema.subprocess.run",side_effect=[version,SimpleNamespace(returncode=5)]):
            with self.assertRaises(SchemaUnavailable):validate_ubl_schema(xml,**kwargs)
