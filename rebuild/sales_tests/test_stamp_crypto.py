import base64
from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone
import hashlib
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from django.test import SimpleTestCase
from scripts.verification_resources import tool
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import NameOID
from sales.stamp_crypto import sign_digest, verify_digest, StampCryptoError


class StampCryptoTests(SimpleTestCase):
    def setUp(self):
        self.at = datetime(2026, 11, 12, 12, tzinfo=timezone.utc)
        self.digest = hashlib.sha256(b"Original synthetic digest input").digest()
        self.key = ec.generate_private_key(ec.SECP256K1())
        self.cert = self.certificate(self.key)

    def certificate(self, key, *, ca=False, signing=True, extensions=True, start=None, end=None):
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Synthetic detached primitive test")])
        builder = x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(start or self.at-timedelta(days=1)).not_valid_after(end or self.at+timedelta(days=1))
        if extensions:
            builder = builder.add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True).add_extension(
                x509.KeyUsage(digital_signature=signing, content_commitment=False, key_encipherment=False, data_encipherment=False,
                    key_agreement=False, key_cert_sign=ca, crl_sign=ca, encipher_only=False, decipher_only=False), critical=True)
        return builder.sign(key, hashes.SHA256()).public_bytes(serialization.Encoding.DER)

    def pem(self, key=None, password=None):
        return (key or self.key).private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.BestAvailableEncryption(password) if password else serialization.NoEncryption())

    def sign(self, **changes):
        return sign_digest(self.digest, **(dict(private_key_pem=self.pem(), certificate_der=self.cert,
            at=self.at, expected_curve="secp256k1") | changes))

    def verify(self, signature, digest=None, **changes):
        return verify_digest(self.digest if digest is None else digest, signature,
            **(dict(certificate_der=self.cert, at=self.at, expected_curve="secp256k1") | changes))

    def test_roundtrip_both_explicit_curves_public_only_immutable_and_not_trusted(self):
        for curve in (ec.SECP256K1(), ec.SECP256R1()):
            key = ec.generate_private_key(curve)
            cert = self.certificate(key)
            stamp = self.sign(private_key_pem=self.pem(key), certificate_der=cert, expected_curve=curve.name)
            proof = self.verify(base64.b64decode(stamp.signature_base64), certificate_der=cert, expected_curve=curve.name)
            self.assertEqual(stamp, proof)
            self.assertEqual(stamp.digest_base64, base64.b64encode(self.digest).decode())
            self.assertEqual(stamp.certificate_sha256, hashlib.sha256(cert).hexdigest())
            self.assertFalse(stamp.certificate_trust_verified or stamp.can_finalize or stamp.production_ready)
            self.assertNotIn("PRIVATE", repr(stamp))
            with self.assertRaises(FrozenInstanceError): stamp.production_ready = True

    def test_digest_is_prehashed_not_rehashed_and_tampering_is_rejected(self):
        stamp = self.sign()
        signature = base64.b64decode(stamp.signature_base64)
        for invalid in (signature[:-1], signature+b"x", b"x"*64, signature[:-1]+bytes([signature[-1]^1])):
            with self.assertRaises(StampCryptoError): self.verify(invalid)
        with self.assertRaises(StampCryptoError): self.verify(signature, digest=hashlib.sha256(self.digest).digest())
        double_hash_signature = self.key.sign(self.digest, ec.ECDSA(hashes.SHA256()))
        with self.assertRaises(StampCryptoError): self.verify(double_hash_signature)
        other = ec.generate_private_key(ec.SECP256K1())
        with self.assertRaises(StampCryptoError): self.verify(signature, certificate_der=self.certificate(other))

    def test_private_key_mismatch_encryption_and_password_fail_closed(self):
        password = b"Synthetic ephemeral passphrase only"
        stamp = self.sign(private_key_pem=self.pem(password=password), password=password)
        self.verify(base64.b64decode(stamp.signature_base64))
        for changes in (dict(private_key_pem=self.pem(ec.generate_private_key(ec.SECP256K1()))),
            dict(private_key_pem=self.pem(password=password)), dict(private_key_pem=self.pem(password=password), password=b"wrong"),
            dict(password=password), dict(password="text"), dict(password=b""), dict(password=b"x"*4097)):
            with self.assertRaises(StampCryptoError) as caught: self.sign(**changes)
            self.assertNotIn(password.decode(), str(caught.exception))

    def test_strict_single_pkcs8_pem_and_material_bounds(self):
        for value in (None, "secret", b"", b"private synthetic marker", b"x"*20001, self.pem()+self.pem(), self.pem()+b"trailing", self.pem().replace(b"PRIVATE KEY", b"EC PRIVATE KEY")):
            with self.assertRaises(StampCryptoError) as caught: self.sign(private_key_pem=value)
            self.assertNotIn("private synthetic marker", str(caught.exception))

    def test_digest_certificate_signature_and_curve_bounds(self):
        for value in (None, "x"*32, b"", b"x"*31, b"x"*33, self.digest.hex().encode()):
            with self.assertRaises(StampCryptoError): sign_digest(value, private_key_pem=self.pem(), certificate_der=self.cert, at=self.at, expected_curve="secp256k1")
        for value in (None, b"", "certificate", b"x"*100001, self.cert+b"trailing", b"not DER"):
            with self.assertRaises(StampCryptoError): self.sign(certificate_der=value)
        for curve in (None, "", "secp384r1", "secp256r1"):
            with self.assertRaises(StampCryptoError): self.sign(expected_curve=curve)
        for signature in (None, "text", b"", b"x"*81):
            with self.assertRaises(StampCryptoError): self.verify(signature)

    def test_certificate_time_must_be_aware_valid_and_offset_equivalent(self):
        stamp = self.sign(at=self.at.astimezone(timezone(timedelta(hours=3))))
        self.verify(base64.b64decode(stamp.signature_base64))
        for at in (None, self.at.replace(tzinfo=None), self.at-timedelta(days=2), self.at+timedelta(days=2)):
            with self.assertRaises(StampCryptoError): self.sign(at=at)
        self.sign(at=self.at-timedelta(days=1))
        self.sign(at=self.at+timedelta(days=1))

    def test_non_signing_ca_missing_extensions_and_rsa_certificates_rejected(self):
        for cert in (self.certificate(self.key, signing=False), self.certificate(self.key, ca=True), self.certificate(self.key, extensions=False),
            self.certificate(rsa.generate_private_key(public_exponent=65537, key_size=2048))):
            with self.assertRaises(StampCryptoError): self.sign(certificate_der=cert)

    def test_real_openssl_cli_bidirectional_signatures_for_both_curves(self):
        openssl = tool("openssl")
        self.assertTrue(openssl.is_file(), "OpenSSL unavailable; independent verification blocked, not skipped")
        def run(*args):
            result = subprocess.run([str(openssl), *map(str, args)], capture_output=True, timeout=20, check=False)
            self.assertEqual(result.returncode, 0, "OpenSSL independent primitive control failed; raw output suppressed")
        for curve in (ec.SECP256K1(), ec.SECP256R1()):
            key = ec.generate_private_key(curve); cert = self.certificate(key)
            stamp = self.sign(private_key_pem=self.pem(key), certificate_der=cert, expected_curve=curve.name)
            # Only fresh synthetic keys enter this temporary directory; no supplied keys or SDK samples.
            with TemporaryDirectory(prefix="optics-detached-qa-") as directory:
                work = Path(directory)
                (work/"digest.bin").write_bytes(self.digest)
                (work/"key.pem").write_bytes(self.pem(key))
                (work/"public.pem").write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
                (work/"signature.der").write_bytes(base64.b64decode(stamp.signature_base64))
                run("pkeyutl", "-verify", "-pubin", "-inkey", work/"public.pem", "-in", work/"digest.bin", "-sigfile", work/"signature.der", "-pkeyopt", "digest:sha256")
                run("pkeyutl", "-sign", "-inkey", work/"key.pem", "-in", work/"digest.bin", "-out", work/"external.der", "-pkeyopt", "digest:sha256")
                self.verify((work/"external.der").read_bytes(), certificate_der=cert, expected_curve=curve.name)
