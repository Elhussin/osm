"""Strict QR transport binding, not cryptographic or provider approval."""
import base64
import binascii
from dataclasses import dataclass, field
import hashlib
from xml.dom import Node

from .canonical_hash import _parse
from .fiscal_xml import NS


class QrBindingError(ValueError):
    pass


def _tags(kind):
    if kind not in ("standard", "simplified"):
        raise QrBindingError("Explicit document kind required.")
    return tuple(range(1, 10 if kind == "simplified" else 9))


def decode_tlv(encoded, *, kind):
    """Ordered, nonempty one-byte TLV fields; binary fields remain opaque."""
    tags = _tags(kind)
    if not isinstance(encoded, str) or not 1 <= len(encoded) <= 700:
        raise QrBindingError("Bounded QR Base64 text required.")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise QrBindingError("QR Base64 rejected; raw data suppressed.") from None
    if base64.b64encode(raw).decode("ascii") != encoded:
        raise QrBindingError("Canonical QR Base64 required.")
    values = []
    offset = 0
    for tag in tags:
        if offset + 2 > len(raw) or raw[offset] != tag:
            raise QrBindingError("QR field order or cardinality rejected.")
        length = raw[offset + 1]
        offset += 2
        if not length or offset + length > len(raw):
            raise QrBindingError("QR field length rejected.")
        value = raw[offset:offset + length]
        if tag <= 5:
            try:
                text = value.decode("utf-8", errors="strict")
            except UnicodeError:
                raise QrBindingError("QR text encoding rejected.") from None
            if any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in text):
                raise QrBindingError("QR text control characters rejected.")
        values.append(value)
        offset += length
    if offset != len(raw):
        raise QrBindingError("QR trailing fields or data rejected.")
    return tuple(values)


def _elements(node):
    return [c for c in node.childNodes if c.nodeType == Node.ELEMENT_NODE]


def _text(node):
    if any(c.nodeType not in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE) for c in node.childNodes):
        raise QrBindingError("QR simple text required.")
    return "".join(c.data for c in node.childNodes)


def _named(node, namespace, name):
    return [c for c in _elements(node) if (c.namespaceURI, c.localName) == (namespace, name)]


def _payload(xml):
    document = _parse(xml)
    try:
        candidates = []
        for reference in document.getElementsByTagNameNS(NS["cac"], "AdditionalDocumentReference"):
            ids = _named(reference, NS["cbc"], "ID")
            if any(_text(node) == "QR" for node in ids):
                candidates.append(reference)
        if len(candidates) != 1 or candidates[0].parentNode is not document.documentElement:
            raise QrBindingError("Exactly one root QR reference required.")
        reference = candidates[0]
        if [(c.namespaceURI, c.localName) for c in _elements(reference)] != [(NS["cbc"], "ID"), (NS["cac"], "Attachment")]:
            raise QrBindingError("Unsupported QR reference shape.")
        attachment = _elements(reference)[1]
        children = _elements(attachment)
        if len(children) != 1 or (children[0].namespaceURI, children[0].localName) != (NS["cbc"], "EmbeddedDocumentBinaryObject"):
            raise QrBindingError("One embedded QR payload required.")
        payload = children[0]
        if payload.getAttribute("mimeCode") != "text/plain":
            raise QrBindingError("Explicit QR text/plain MIME required.")
        return _text(payload)
    finally:
        document.unlink()


@dataclass(frozen=True)
class QrTransportProof:
    source_sha256: str
    payload_sha256: str
    kind: str
    field_count: int
    expected_bytes_matched: bool = field(default=True, init=False)
    qr_verified: bool = field(default=False, init=False)
    cryptographic_signature_verified: bool = field(default=False, init=False)
    certificate_trust_verified: bool = field(default=False, init=False)
    provider_profile_approved: bool = field(default=False, init=False)
    can_finalize: bool = field(default=False, init=False)
    production_ready: bool = field(default=False, init=False)


def bind_qr_transport(xml, *, kind, expected_fields):
    """Expected bytes must come from trusted source/proofs, never client XML.

    Does not decide raw-vs-Base64 hash, signature or key representation. It
    deliberately cannot assert QR semantics or certificate-chain validity.
    """
    tags = _tags(kind)
    if type(expected_fields) is not dict or any(type(k) is not int for k in expected_fields) or set(expected_fields) != set(tags):
        raise QrBindingError("Exact trusted expected QR fields required.")
    expected = tuple(expected_fields[tag] for tag in tags)
    if any(type(value) is not bytes or not 1 <= len(value) <= 255 for value in expected):
        raise QrBindingError("Bounded expected field bytes required.")
    encoded = _payload(xml)
    values = decode_tlv(encoded, kind=kind)
    if values != expected:
        raise QrBindingError("QR differs from expected source bytes; raw data suppressed.")
    return QrTransportProof(hashlib.sha256(xml).hexdigest(), hashlib.sha256(encoded.encode("ascii")).hexdigest(), kind, len(values))
