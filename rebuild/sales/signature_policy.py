"""Explicit expected-policy/data-format binding, not policy approval or full XAdES."""
from dataclasses import dataclass, field
import re
from urllib.parse import urlsplit
from .canonical_hash import _parse
from .reference_verification import ReferenceProof, verify_references, _elements, _text, _digest
from .signed_info import DS, XADES, SignedInfoError, _one, _children


@dataclass(frozen=True)
class ExpectedSignaturePolicy:
    identifier: str
    sha256: bytes

    def __post_init__(self):
        if not isinstance(self.identifier, str) or len(self.identifier)>2048:
            raise SignedInfoError("A bounded expected policy identifier is required.")
        try:
            uri = urlsplit(self.identifier)
            if uri.scheme!="https" or not uri.hostname or uri.username is not None or uri.password is not None or uri.query or uri.fragment or any(not 33<=ord(c)<=126 for c in self.identifier):
                raise ValueError
            uri.port  # Validate authority syntax without resolving or fetching it.
        except ValueError:
            raise SignedInfoError("An explicit HTTPS policy identifier without credentials or query is required.") from None
        if not isinstance(self.sha256,bytes) or len(self.sha256)!=32:
            raise SignedInfoError("An exact expected SHA256 policy digest is required.")


@dataclass(frozen=True)
class PolicyProof:
    references: ReferenceProof
    policy_identifier: str
    policy_sha256: str
    data_object_reference: str
    mime_type: str
    signature_policy_verified: bool = field(default=True,init=False)
    data_object_format_verified: bool = field(default=True,init=False)
    policy_approval_verified: bool = field(default=False,init=False)
    full_xades_verified: bool = field(default=False,init=False)
    invoice_schema_verified: bool = field(default=False,init=False)
    qr_verified: bool = field(default=False,init=False)
    certificate_trust_verified: bool = field(default=False,init=False)
    can_finalize: bool = field(default=False,init=False)
    production_ready: bool = field(default=False,init=False)


def _shape(node, expected):
    if [(c.namespaceURI,c.localName) for c in _elements(node)]!=expected:
        raise SignedInfoError("Unsupported signed-property structure or order.")


def policy_inputs(xml, *, expected_policy):
    if not isinstance(expected_policy,ExpectedSignaturePolicy):
        raise SignedInfoError("Explicit trusted-caller policy context required; no imported report.")
    document = _parse(xml)
    try:
        signatures = document.getElementsByTagNameNS(DS,"Signature")
        if len(signatures)!=1:
            raise SignedInfoError("Exactly one signature required.")
        info = _one(signatures[0],DS,"SignedInfo")
        refs = _children(info,DS,"Reference")
        if len(refs)!=2:
            raise SignedInfoError("Exactly two local references required.")
        invoice_id = refs[0].getAttribute("Id")
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,127}",invoice_id):
            raise SignedInfoError("A bounded explicit invoice Reference Id is required.")
        target = refs[1].getAttribute("URI").removeprefix("#")
        props = [n for n in document.getElementsByTagNameNS(XADES,"SignedProperties") if n.getAttribute("Id")==target]
        if len(props)!=1:
            raise SignedInfoError("Property reference ambiguous or missing.")
        _shape(props[0],[(XADES,"SignedSignatureProperties"),(XADES,"SignedDataObjectProperties")])
        signed = _one(props[0],XADES,"SignedSignatureProperties")
        _shape(signed,[(XADES,n) for n in ("SigningTime","SigningCertificateV2","SignaturePolicyIdentifier")])
        policy = _one(signed,XADES,"SignaturePolicyIdentifier")
        _shape(policy,[(XADES,"SignaturePolicyId")])
        policy_id = _one(policy,XADES,"SignaturePolicyId")
        _shape(policy_id,[(XADES,"SigPolicyId"),(XADES,"SigPolicyHash")])
        identifier = _one(policy_id,XADES,"SigPolicyId")
        _shape(identifier,[(XADES,"Identifier")])
        value = _one(identifier,XADES,"Identifier")
        if value.attributes.length or _text(value)!=expected_policy.identifier:
            raise SignedInfoError("Signed policy identifier differs from expected context.")
        if _digest(_one(policy_id,XADES,"SigPolicyHash"))!=expected_policy.sha256:
            raise SignedInfoError("Signed policy digest differs from expected context.")
        data = _one(props[0],XADES,"SignedDataObjectProperties")
        _shape(data,[(XADES,"DataObjectFormat")])
        format_ = _one(data,XADES,"DataObjectFormat")
        if format_.getAttribute("ObjectReference")!="#"+invoice_id or format_.attributes.length!=1:
            raise SignedInfoError("DataObjectFormat must point to the invoice Reference.")
        _shape(format_,[(XADES,"MimeType")])
        mime = _one(format_,XADES,"MimeType")
        if mime.attributes.length or _text(mime)!="text/xml":
            raise SignedInfoError("Only explicit text/xml invoice data format supported.")
        return "#"+invoice_id
    finally:
        document.unlink()


def verify_signature_policy(xml, *, expected_policy, certificate_der, expected_signing_time, expected_curve, executable="/usr/bin/xmllint"):
    target = policy_inputs(xml,expected_policy=expected_policy)
    reference = verify_references(xml,certificate_der=certificate_der,expected_signing_time=expected_signing_time,
        expected_curve=expected_curve,executable=executable)
    return PolicyProof(reference,expected_policy.identifier,expected_policy.sha256.hex(),target,"text/xml")
