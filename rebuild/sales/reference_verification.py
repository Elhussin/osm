"""Restricted explicit XMLDSig reference profile, not complete XAdES/provider approval."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
from xml.dom import Node
from .canonical_hash import _parse, canonical_invoice_hash, canonical_signed_properties, C14N11, EXT
from .fiscal_xml import NS
from .signed_info import DS, XADES, XMLNS, SignedInfoError, _children, _one, _base64, context_fragment, verify_signed_info


SHA256 = "http://www.w3.org/2001/04/xmlenc#sha256"
XPATH = "http://www.w3.org/TR/1999/REC-xpath-19991116"
EXCLUSIONS = ("not(ancestor-or-self::ext:UBLExtensions)", "not(ancestor-or-self::cac:Signature)",
    "not(ancestor-or-self::cac:AdditionalDocumentReference[cbc:ID='QR'])")


@dataclass(frozen=True)
class ReferenceProof:
    source_sha256: str
    signed_info_sha256: str
    invoice_sha256: str
    signed_properties_sha256: str
    certificate_sha256: str
    signing_time: str
    curve: str
    signed_info_signature_verified: bool = field(default=True, init=False)
    reference_digests_verified: bool = field(default=True, init=False)
    leaf_certificate_binding_verified: bool = field(default=True, init=False)
    signing_time_binding_verified: bool = field(default=True, init=False)
    signature_policy_verified: bool = field(default=False, init=False)
    full_xades_verified: bool = field(default=False, init=False)
    qr_verified: bool = field(default=False, init=False)
    certificate_trust_verified: bool = field(default=False, init=False)
    can_finalize: bool = field(default=False, init=False)
    production_ready: bool = field(default=False, init=False)


def _elements(node):
    return [c for c in node.childNodes if c.nodeType == Node.ELEMENT_NODE]


def _text(node):
    if any(c.nodeType not in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE) for c in node.childNodes):
        raise SignedInfoError("Reference profile requires simple text content.")
    return "".join(c.data for c in node.childNodes)


def _binding(node, prefix):
    while node and node.nodeType == Node.ELEMENT_NODE:
        if node.hasAttributeNS(XMLNS, prefix):
            return node.getAttributeNS(XMLNS, prefix)
        node = node.parentNode
    return None


def _digest(reference):
    method = _one(reference, DS, "DigestMethod")
    if method.getAttribute("Algorithm") != SHA256 or _elements(method):
        raise SignedInfoError("Only explicit SHA256 digests are supported.")
    return _base64(_one(reference, DS, "DigestValue"), size=32)


def reference_inputs(xml, *, certificate_der, expected_signing_time):
    if not isinstance(expected_signing_time, datetime) or expected_signing_time.tzinfo is None or expected_signing_time.utcoffset() is None or expected_signing_time.microsecond:
        raise SignedInfoError("An explicit aware whole-second source signing time is required.")
    expected_time = expected_signing_time.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    document = _parse(xml)
    try:
        signatures = document.getElementsByTagNameNS(DS, "Signature")
        if len(signatures) != 1:
            raise SignedInfoError("Exactly one signature source required.")
        signature = signatures[0]
        references = _children(_one(signature, DS, "SignedInfo"), DS, "Reference")
        if len(references) != 2:
            raise SignedInfoError("Exactly two explicit references required.")
        first, second = references
        if [(c.namespaceURI,c.localName) for c in _elements(first)] != [(DS,n) for n in ("Transforms","DigestMethod","DigestValue")]:
            raise SignedInfoError("Unsupported invoice reference shape.")
        transforms = _children(_one(first, DS, "Transforms"), DS, "Transform")
        if len(transforms) != 4 or len(_elements(_one(first, DS, "Transforms"))) != 4:
            raise SignedInfoError("Explicit fixed invoice transformations required.")
        for transform, expression in zip(transforms[:3], EXCLUSIONS):
            xpath = _one(transform, DS, "XPath")
            if transform.getAttribute("Algorithm") != XPATH or len(_elements(transform)) != 1 or _text(xpath) != expression:
                raise SignedInfoError("Unsupported XPath profile; expressions are never guessed or executed.")
            if any(_binding(xpath,prefix) != uri for prefix,uri in (("ext",EXT),("cac",NS["cac"]),("cbc",NS["cbc"]))):
                raise SignedInfoError("XPath namespace bindings differ from the supported profile.")
        if transforms[3].getAttribute("Algorithm") != C14N11 or _elements(transforms[3]):
            raise SignedInfoError("Invoice reference requires explicit C14N1.1.")
        if [(c.namespaceURI,c.localName) for c in _elements(second)] != [(DS,n) for n in ("Transforms","DigestMethod","DigestValue")]:
            raise SignedInfoError("Explicit property reference shape required.")
        properties_transforms = _elements(_one(second, DS, "Transforms"))
        if len(properties_transforms) != 1 or (properties_transforms[0].namespaceURI,properties_transforms[0].localName) != (DS,"Transform") or properties_transforms[0].getAttribute("Algorithm") != C14N11 or _elements(properties_transforms[0]):
            raise SignedInfoError("Property reference requires explicit C14N1.1 only.")
        target = second.getAttribute("URI").removeprefix("#")
        properties = [p for p in document.getElementsByTagNameNS(XADES,"SignedProperties") if p.getAttribute("Id")==target]
        if len(properties) != 1:
            raise SignedInfoError("Property reference target ambiguous or missing.")
        props = properties[0]
        signed = _one(props,XADES,"SignedSignatureProperties")
        if _text(_one(signed,XADES,"SigningTime")) != expected_time:
            raise SignedInfoError("Signing time differs from the expected immutable source context.")
        certs = _one(signed,XADES,"SigningCertificateV2")
        cert = _one(certs,XADES,"Cert")
        if len(_elements(certs)) != 1:
            raise SignedInfoError("Only explicit leaf certificate binding supported, not a verified chain.")
        cert_digest = _digest(_one(cert,XADES,"CertDigest"))
        if cert_digest != hashlib.sha256(certificate_der).digest():
            raise SignedInfoError("SigningCertificateV2 differs from the expected certificate.")
        return _digest(first), _digest(second), context_fragment(props), expected_time
    finally:
        document.unlink()


def verify_references(xml, *, certificate_der, expected_signing_time, expected_curve, executable="/usr/bin/xmllint"):
    signature = verify_signed_info(xml,certificate_der=certificate_der,at=expected_signing_time,expected_curve=expected_curve,executable=executable)
    invoice_digest, properties_digest, fragment, time = reference_inputs(xml,certificate_der=certificate_der,expected_signing_time=expected_signing_time)
    invoice = canonical_invoice_hash(xml,executable=executable)
    properties, _, _ = canonical_signed_properties(fragment,executable=executable)
    digest = hashlib.sha256(properties).digest()
    if invoice_digest != bytes.fromhex(invoice.canonical_sha256) or properties_digest != digest:
        raise SignedInfoError("Reference digest mismatch; candidate content is not authenticated.")
    return ReferenceProof(signature.source_sha256,signature.signed_info_sha256,invoice.canonical_sha256,digest.hex(),signature.certificate_sha256,time,expected_curve)
