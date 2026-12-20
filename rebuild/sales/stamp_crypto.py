"""Bounded detached ECDSA primitive; not XAdES, certificate trust, or ERP authority."""
import base64
from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import re
from cryptography import x509
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils


class StampCryptoError(ValueError):
    pass


@dataclass(frozen=True)
class DetachedStamp:
    digest_base64: str
    signature_base64: str
    certificate_sha256: str
    public_key_sha256: str
    curve: str
    certificate_trust_verified: bool = field(default=False, init=False)
    can_finalize: bool = field(default=False, init=False)
    production_ready: bool = field(default=False, init=False)


def _certificate(digest, certificate_der, at, expected_curve):
    if not isinstance(digest, bytes) or len(digest) != 32:
        raise StampCryptoError("An exact SHA256 digest is required.")
    if not isinstance(certificate_der, bytes) or not 1 <= len(certificate_der) <= 100_000:
        raise StampCryptoError("A bounded single DER certificate is required.")
    if not isinstance(at, datetime) or at.tzinfo is None or at.utcoffset() is None:
        raise StampCryptoError("An explicit timezone-aware verification time is required.")
    if expected_curve not in ("secp256r1", "secp256k1"):
        raise StampCryptoError("An explicit supported 256-bit EC curve is required.")
    try:
        certificate = x509.load_der_x509_certificate(certificate_der)
        public = certificate.public_key()
        if certificate.public_bytes(serialization.Encoding.DER) != certificate_der:
            raise ValueError
        if not isinstance(public, ec.EllipticCurvePublicKey) or public.curve.name != expected_curve:
            raise ValueError
        if not certificate.not_valid_before_utc <= at <= certificate.not_valid_after_utc:
            raise ValueError
        if certificate.extensions.get_extension_for_class(x509.BasicConstraints).value.ca:
            raise ValueError
        if not certificate.extensions.get_extension_for_class(x509.KeyUsage).value.digital_signature:
            raise ValueError
        spki = public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        return public, hashlib.sha256(certificate_der).hexdigest(), hashlib.sha256(spki).hexdigest()
    except (ValueError, TypeError, UnsupportedAlgorithm, x509.ExtensionNotFound, x509.DuplicateExtension):
        raise StampCryptoError("Certificate preflight rejected; raw certificate details suppressed.") from None


def verify_digest(digest, signature_der, *, certificate_der, at, expected_curve):
    public, certificate_hash, public_hash = _certificate(digest, certificate_der, at, expected_curve)
    if not isinstance(signature_der, bytes) or not 8 <= len(signature_der) <= 80:
        raise StampCryptoError("A bounded DER ECDSA signature is required.")
    try:
        r, s = utils.decode_dss_signature(signature_der)
        if r <= 0 or s <= 0 or utils.encode_dss_signature(r, s) != signature_der:
            raise ValueError
        public.verify(signature_der, digest, ec.ECDSA(utils.Prehashed(hashes.SHA256())))
    except (InvalidSignature, ValueError, TypeError, UnsupportedAlgorithm):
        raise StampCryptoError("Digest signature verification failed; raw details suppressed.") from None
    return DetachedStamp(base64.b64encode(digest).decode("ascii"), base64.b64encode(signature_der).decode("ascii"),
        certificate_hash, public_hash, expected_curve)


def sign_digest(digest, *, private_key_pem, certificate_der, at, expected_curve, password=None):
    public, _, _ = _certificate(digest, certificate_der, at, expected_curve)
    if not isinstance(private_key_pem, bytes) or not 1 <= len(private_key_pem) <= 20_000:
        raise StampCryptoError("Bounded in-memory PKCS8 signing material is required.")
    if password is not None and (not isinstance(password, bytes) or not 1 <= len(password) <= 4096):
        raise StampCryptoError("A bounded byte password is required.")
    if not re.fullmatch(rb"-----BEGIN (ENCRYPTED PRIVATE KEY|PRIVATE KEY)-----\r?\n[A-Za-z0-9+/=\r\n]+-----END \1-----\r?\n?", private_key_pem):
        raise StampCryptoError("A single PKCS8 PEM block is required; raw material suppressed.")
    try:
        private = serialization.load_pem_private_key(private_key_pem, password=password)
        if not isinstance(private, ec.EllipticCurvePrivateKey) or private.curve.name != expected_curve or private.public_key().public_numbers() != public.public_numbers():
            raise ValueError
        signature = private.sign(digest, ec.ECDSA(utils.Prehashed(hashes.SHA256())))
    except (ValueError, TypeError, UnsupportedAlgorithm):
        raise StampCryptoError("Signing material rejected; raw key and password details suppressed.") from None
    return verify_digest(digest, signature, certificate_der=certificate_der, at=at, expected_curve=expected_curve)
