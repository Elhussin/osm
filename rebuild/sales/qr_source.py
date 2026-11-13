"""Diagnostic QR/source association under an explicit, unapproved QA profile."""
from dataclasses import dataclass, field
from datetime import timezone
import hashlib
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

from .canonical_hash import canonical_invoice_hash
from .fiscal_xml import FiscalContext, build_invoice_xml, checked_quote
from .qr_tlv import QrBindingError, QrTransportProof, bind_qr_transport
from .reference_verification import ReferenceProof, verify_references
from .signed_info import signed_info_inputs


# No default, auto-detection or fallback. Not an official/provider profile.
QA_PROFILE = "qa-rawhash-raw64-spki-certsig-v1"


@dataclass(frozen=True)
class QrSourceProof:
    transport: QrTransportProof
    references: ReferenceProof
    unsigned_source_sha256: str
    profile: str
    financial_source_binding_verified: bool = field(default=True, init=False)
    signature_key_bytes_bound: bool = field(default=True, init=False)
    qr_verified: bool = field(default=False, init=False)
    certificate_trust_verified: bool = field(default=False, init=False)
    provider_profile_approved: bool = field(default=False, init=False)
    full_xades_verified: bool = field(default=False, init=False)
    can_finalize: bool = field(default=False, init=False)
    production_ready: bool = field(default=False, init=False)


def verify_qr_source(xml, *, snapshot, context, certificate_der, expected_curve, profile, executable="/usr/bin/xmllint"):
    """Recompute proofs; do not accept serialized proof objects or expected tags.

    snapshot/context/certificate selection are trusted-caller inputs. The
    caller must eventually load them through an authorized live-claim service.
    QA tags: 6 raw SHA256, 7 XMLDSig raw64 SignatureValue, 8 DER SPKI,
    9 certificate.signature bytes (binding only, never issuer verification).
    SignatureValue signs SignedInfo; no claim it independently signs tag6.
    """
    if profile != QA_PROFILE:
        raise QrBindingError("Explicit supported QA representation required; no fallback.")
    if not isinstance(context, FiscalContext) or context.qr is not None:
        raise QrBindingError("Independent unsigned source context required.")
    unsigned = build_invoice_xml(snapshot, context)
    source = canonical_invoice_hash(unsigned, executable=executable)
    references = verify_references(xml, certificate_der=certificate_der,
        expected_signing_time=context.issued_at, expected_curve=expected_curve, executable=executable)
    if references.invoice_sha256 != source.canonical_sha256:
        raise QrBindingError("Candidate differs from independently reconstructed financial source.")
    # The same immutable bytes were verified immediately above, including the
    # embedded expected certificate and raw64 signature; no imported proof.
    _, signature_der = signed_info_inputs(xml, certificate_der=certificate_der)
    r, s = decode_dss_signature(signature_der)
    signature = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    certificate = x509.load_der_x509_certificate(certificate_der)
    public = certificate.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    quote = checked_quote(snapshot)
    expected = {
        1: snapshot["seller"]["legal_name"].encode("utf-8"),
        2: snapshot["seller"]["vat_number"].encode("ascii"),
        3: context.issued_at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ").encode("ascii"),
        4: quote["totals"]["tax_inclusive"].encode("ascii"),
        5: quote["totals"]["vat"].encode("ascii"),
        6: bytes.fromhex(source.canonical_sha256),
        7: signature,
        8: public,
    }
    if context.kind == "simplified":
        expected[9] = certificate.signature
    transport = bind_qr_transport(xml, kind=context.kind, expected_fields=expected)
    if transport.source_sha256 != references.source_sha256:
        raise QrBindingError("Proof source binding differs.")
    return QrSourceProof(transport, references, hashlib.sha256(unsigned).hexdigest(), profile)
