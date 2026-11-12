"""Narrow XMLDSig SignedInfo proof; NOT reference validation or complete XAdES."""
import base64
import binascii
from dataclasses import dataclass, field
import hashlib
import re
from xml.dom import Node
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from .canonical_hash import _parse, canonical_signed_info, C14N11
from .stamp_crypto import verify_digest


DS = "http://www.w3.org/2000/09/xmldsig#"
XADES = "http://uri.etsi.org/01903/v1.3.2#"
XML = "http://www.w3.org/XML/1998/namespace"
XMLNS = "http://www.w3.org/2000/xmlns/"
ECDSA_SHA256 = "http://www.w3.org/2001/04/xmldsig-more#ecdsa-sha256"
SIGNED_PROPERTIES = "http://uri.etsi.org/01903#SignedProperties"


class SignedInfoError(ValueError):
    pass


@dataclass(frozen=True)
class SignedInfoProof:
    source_sha256: str
    signed_info_sha256: str
    certificate_sha256: str
    curve: str
    engine_version: str
    engine_sha256: str
    signed_info_signature_verified: bool = field(default=True, init=False)
    reference_digests_verified: bool = field(default=False, init=False)
    certificate_trust_verified: bool = field(default=False, init=False)
    can_finalize: bool = field(default=False, init=False)
    production_ready: bool = field(default=False, init=False)


def _children(node, namespace, name):
    return [child for child in node.childNodes if child.nodeType == Node.ELEMENT_NODE and (child.namespaceURI, child.localName) == (namespace, name)]


def _one(node, namespace, name):
    children = _children(node, namespace, name)
    if len(children) != 1:
        raise SignedInfoError("Signature cardinality or profile rejected.")
    return children[0]


def _base64(node, *, size=None):
    if any(child.nodeType not in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE) for child in node.childNodes):
        raise SignedInfoError("Signature text must not contain nested markup.")
    text = re.sub(r"[ \t\r\n]+", "", "".join(child.data for child in node.childNodes))
    try:
        value = base64.b64decode(text, validate=True)
    except (ValueError, binascii.Error):
        raise SignedInfoError("Signature base64 rejected; raw data suppressed.") from None
    if base64.b64encode(value).decode("ascii") != text or (size is not None and len(value) != size):
        raise SignedInfoError("Signature encoding or length rejected.")
    return value


def signed_info_inputs(xml, *, certificate_der):
    """Extract an unambiguous, namespace-context-bound restricted signature subtree."""
    document = _parse(xml)
    try:
        signatures = document.getElementsByTagNameNS(DS, "Signature")
        if len(signatures) != 1:
            raise SignedInfoError("Exactly one XML signature is supported.")
        ids = {}
        for element in document.getElementsByTagName("*"):
            for attr in ("Id", "ID", "id", "xml:id"):
                if element.hasAttribute(attr):
                    value = element.getAttribute(attr)
                    if not value or value in ids:
                        raise SignedInfoError("Duplicate or empty identifier rejected.")
                    ids[value] = element
        signature = signatures[0]
        # The supported application envelope puts ds:Signature inside UBL extensions.
        parent = signature.parentNode
        extension = False
        while parent and parent.nodeType == Node.ELEMENT_NODE:
            extension |= (parent.namespaceURI, parent.localName) == ("urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2", "UBLExtensions") and parent.parentNode is document.documentElement
            parent = parent.parentNode
        if not extension or not signature.getAttribute("Id"):
            raise SignedInfoError("Unsupported signature envelope.")
        info = _one(signature, DS, "SignedInfo")
        elements = [(c.namespaceURI, c.localName) for c in info.childNodes if c.nodeType == Node.ELEMENT_NODE]
        if elements != [(DS, name) for name in ("CanonicalizationMethod", "SignatureMethod", "Reference", "Reference")]:
            raise SignedInfoError("Unsupported SignedInfo content or order.")
        for name, algorithm in (("CanonicalizationMethod", C14N11), ("SignatureMethod", ECDSA_SHA256)):
            method = _one(info, DS, name)
            if method.getAttribute("Algorithm") != algorithm or any(c.nodeType == Node.ELEMENT_NODE for c in method.childNodes):
                raise SignedInfoError("Unsupported signature algorithm or parameters.")
        references = _children(info, DS, "Reference")
        if len(references) != 2 or not references[0].hasAttribute("URI") or references[0].getAttribute("URI") != "":
            raise SignedInfoError("Only the explicit local two-reference profile is supported.")
        target = references[1].getAttribute("URI")
        if not target.startswith("#") or len(target) <= 1 or references[1].getAttribute("Type") != SIGNED_PROPERTIES:
            raise SignedInfoError("SignedProperties reference profile rejected.")
        properties = ids.get(target[1:])
        if properties is None or (properties.namespaceURI, properties.localName) != (XADES, "SignedProperties"):
            raise SignedInfoError("SignedProperties target missing or ambiguous.")
        qualifying = properties.parentNode
        obj = qualifying.parentNode
        if (qualifying.namespaceURI, qualifying.localName) != (XADES, "QualifyingProperties") or qualifying.getAttribute("Target") != "#"+signature.getAttribute("Id") or (obj.namespaceURI, obj.localName) != (DS, "Object") or obj.parentNode is not signature:
            raise SignedInfoError("SignedProperties must belong to this signature object.")
        key_info = _one(signature, DS, "KeyInfo")
        certificate = _one(_one(key_info, DS, "X509Data"), DS, "X509Certificate")
        if _base64(certificate) != certificate_der:
            raise SignedInfoError("Embedded certificate differs from the expected certificate.")
        raw_signature = _base64(_one(signature, DS, "SignatureValue"), size=64)
        # XMLDSig ECDSA uses fixed-width r||s, not an ASN.1 DER signature blob.
        signature_der = encode_dss_signature(int.from_bytes(raw_signature[:32], "big"), int.from_bytes(raw_signature[32:], "big"))
        return context_fragment(info), signature_der
    finally:
        document.unlink()


def context_fragment(node):
    context = node.cloneNode(True)
    try:
        ancestor = node
        while ancestor and ancestor.nodeType == Node.ELEMENT_NODE:
            for index in range(ancestor.attributes.length):
                attr = ancestor.attributes.item(index)
                if attr.namespaceURI == XML:
                    raise SignedInfoError("Inherited xml attributes require an unsupported canonicalization context.")
                if attr.namespaceURI == XMLNS and not context.hasAttribute(attr.name):
                    context.setAttributeNS(XMLNS, attr.name, attr.value)
            ancestor = ancestor.parentNode
        return context.toxml(encoding="utf-8")
    finally:
        context.unlink()


def verify_signed_info(xml, *, certificate_der, at, expected_curve, executable="/usr/bin/xmllint"):
    fragment, signature = signed_info_inputs(xml, certificate_der=certificate_der)
    canonical, version, engine_hash = canonical_signed_info(fragment, executable=executable)
    digest = hashlib.sha256(canonical).digest()
    proof = verify_digest(digest, signature, certificate_der=certificate_der, at=at, expected_curve=expected_curve)
    return SignedInfoProof(hashlib.sha256(xml).hexdigest(), digest.hex(), proof.certificate_sha256, expected_curve, version, engine_hash)
