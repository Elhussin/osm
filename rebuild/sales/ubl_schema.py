"""Pinned, offline UBL schema diagnostics and restricted signature scaffolding."""
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import subprocess
from tempfile import TemporaryDirectory
from xml.dom import Node
from django.db import connection
from .canonical_hash import _parse, EXT
from .fiscal_xml import NS
from .signed_info import DS, SignedInfoError, _children, _one
from .reference_verification import _elements, _text


SIG = "urn:oasis:names:specification:ubl:schema:xsd:CommonSignatureComponents-2"
SAC = "urn:oasis:names:specification:ubl:schema:xsd:SignatureAggregateComponents-2"
SBC = "urn:oasis:names:specification:ubl:schema:xsd:SignatureBasicComponents-2"
XADES_METHOD = "urn:oasis:names:specification:ubl:dsig:enveloped:xades"
INVOICE_XSD = "xsds/UBL2.1/xsd/maindoc/UBL-Invoice-2.1.xsd"


class SchemaUnavailable(RuntimeError):
    pass


def envelope_inputs(xml, *, signature_information_id, business_signature_id):
    if any(not isinstance(v,str) or not 1<=len(v)<=200 or any(ord(c)<33 or ord(c)>126 for c in v) for v in (signature_information_id,business_signature_id)):
        raise SignedInfoError("Explicit bounded envelope identifier context required.")
    document = _parse(xml)
    try:
        for node in document.getElementsByTagName("*"):
            if node.hasAttributeNS("http://www.w3.org/2001/XMLSchema-instance","schemaLocation") or node.hasAttributeNS("http://www.w3.org/2001/XMLSchema-instance","noNamespaceSchemaLocation") or node.hasAttributeNS("http://www.w3.org/XML/1998/namespace","base") or node.namespaceURI=="http://www.w3.org/2001/XInclude":
                raise SignedInfoError("External schema hints, XInclude and xml:base are unsupported.")
        root = document.documentElement
        extensions = _one(root,EXT,"UBLExtensions")
        if _elements(root)[0] is not extensions:
            raise SignedInfoError("Signature extension must be the first invoice element.")
        extension = _one(extensions,EXT,"UBLExtension")
        if len(_elements(extensions))!=1 or [(c.namespaceURI,c.localName) for c in _elements(extension)]!=[(EXT,"ExtensionURI"),(EXT,"ExtensionContent")]:
            raise SignedInfoError("Only the explicit single signature-extension profile is supported.")
        if _text(_one(extension,EXT,"ExtensionURI"))!=XADES_METHOD:
            raise SignedInfoError("Unsupported signature extension method.")
        content = _one(extension,EXT,"ExtensionContent")
        apex = _one(content,SIG,"UBLDocumentSignatures")
        info = _one(apex,SAC,"SignatureInformation")
        if len(_elements(content))!=1 or len(_elements(apex))!=1 or [(c.namespaceURI,c.localName) for c in _elements(info)]!=[(NS["cbc"],"ID"),(SBC,"ReferencedSignatureID"),(DS,"Signature")]:
            raise SignedInfoError("Unsupported UBL signature scaffold.")
        if _text(_one(info,NS["cbc"],"ID"))!=signature_information_id or _text(_one(info,SBC,"ReferencedSignatureID"))!=business_signature_id:
            raise SignedInfoError("Envelope identifiers differ from expected context.")
        business = _one(root,NS["cac"],"Signature")
        if [(c.namespaceURI,c.localName) for c in _elements(business)]!=[(NS["cbc"],"ID"),(NS["cbc"],"SignatureMethod")]:
            raise SignedInfoError("Unsupported business-signature scaffold.")
        if _text(_one(business,NS["cbc"],"ID"))!=business_signature_id or _text(_one(business,NS["cbc"],"SignatureMethod"))!=XADES_METHOD:
            raise SignedInfoError("Business signature reference or method mismatch.")
        signatures = document.getElementsByTagNameNS(DS,"Signature")
        if len(signatures)!=1 or signatures[0] is not _one(info,DS,"Signature") or not signatures[0].getAttribute("Id"):
            raise SignedInfoError("Signature must occur once in the expected UBL scaffold.")
        return signatures[0].getAttribute("Id")
    finally:document.unlink()


def _schemas(root, expected):
    if not isinstance(expected,str) or not re.fullmatch(r"[a-f0-9]{64}",expected):
        raise SchemaUnavailable("An explicit pinned schema-tree digest is required.")
    try:
        root = Path(root).resolve(strict=True)
        files = sorted(root.rglob("*.xsd"))
        if not 1<=len(files)<=256:raise ValueError
        data = {}
        total = 0
        for path in files:
            if path.is_symlink() or not path.resolve().is_relative_to(root) or not 1<=path.stat().st_size<=4_000_000:raise ValueError
            value = path.read_bytes();total += len(value)
            if total>20_000_000:raise ValueError
            data[path.relative_to(root).as_posix()] = value
        manifest = [(name,hashlib.sha256(value).hexdigest()) for name,value in data.items()]
        digest = hashlib.sha256(json.dumps(manifest,separators=(",",":")).encode()).hexdigest()
        if digest!=expected or INVOICE_XSD not in data:raise ValueError
        # Only declared relative dependencies already inside this pinned snapshot.
        for name,value in data.items():
            for raw in re.findall(rb'\bschemaLocation\s*=\s*["\x27]([^"\x27]+)',value):
                location = raw.decode("ascii")
                if not re.fullmatch(r"[A-Za-z0-9_./-]+",location) or location.startswith("/") or posixpath.normpath(str(PurePosixPath(name).parent/location)) not in data:raise ValueError
        return data,digest
    except (OSError,ValueError,TypeError,UnicodeError):
        raise SchemaUnavailable("Schema bundle missing, changed or not self-contained; raw paths suppressed.") from None


@dataclass(frozen=True)
class UblSchemaResult:
    source_sha256: str
    profile: str
    schema_tree_sha256: str
    engine_version: str
    engine_sha256: str
    status: str
    envelope_structure_verified: bool = field(default=True,init=False)
    cryptographic_signature_verified: bool = field(default=False,init=False)
    full_xades_verified: bool = field(default=False,init=False)
    certificate_trust_verified: bool = field(default=False,init=False)
    provider_profile_approved: bool = field(default=False,init=False)
    can_finalize: bool = field(default=False,init=False)
    production_ready: bool = field(default=False,init=False)

    @property
    def ubl_schema_verified(self):
        return self.status=="passed"


def validate_ubl_schema(xml, *, schema_root, expected_tree_sha256, profile, signature_information_id, business_signature_id, executable="/usr/bin/xmllint", timeout=20):
    if connection.in_atomic_block:
        raise SchemaUnavailable("Schema process must run outside a database transaction.")
    if type(timeout) is not int or not 1<=timeout<=30 or not isinstance(profile,str) or not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,79}",profile):
        raise ValueError("A bounded timeout and explicit schema profile are required.")
    envelope_inputs(xml,signature_information_id=signature_information_id,business_signature_id=business_signature_id)
    data,digest = _schemas(schema_root,expected_tree_sha256)
    try:
        engine = Path(executable)
        version = subprocess.run([str(engine),"--version"],capture_output=True,timeout=timeout,check=False)
        match = re.search(rb"using libxml version ([0-9]{3,8})\b",version.stdout+version.stderr)
        if version.returncode or not match:raise SchemaUnavailable("XML schema engine unavailable.")
        with TemporaryDirectory(prefix="optics-ubl-schema-") as directory:
            work = Path(directory)
            for name,value in data.items():
                path = work/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(value)
            result = subprocess.run([str(engine),"--nonet","--nocatalogs","--noout","--schema",str(work/INVOICE_XSD),"-"],input=xml,
                capture_output=True,timeout=timeout,check=False,env=dict(os.environ,XML_CATALOG_FILES="",SGML_CATALOG_FILES=""))
        if result.returncode not in (0,3):raise SchemaUnavailable("Schema compilation or process failed; raw details suppressed.")
        return UblSchemaResult(hashlib.sha256(xml).hexdigest(),profile,digest,match[1].decode("ascii"),hashlib.sha256(engine.read_bytes()).hexdigest(),"passed" if result.returncode==0 else "failed")
    except (OSError,subprocess.TimeoutExpired):
        raise SchemaUnavailable("Schema execution unavailable or timed out; raw details suppressed.") from None
