import base64
from dataclasses import replace, asdict
from datetime import datetime, timezone
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import uuid
from django.test import SimpleTestCase
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sales.protected_signing import sign_protected_digest, ProtectedSignerUnavailable
from sales.verification_context import VerificationContext
from sales.signature_policy import ExpectedSignaturePolicy
from sales.qr_source import QA_PROFILE
from sales.stamp_crypto import verify_digest
from . import test_stamp_crypto as fixtures


class ProtectedSigningTests(SimpleTestCase):
    def setUp(self):
        self.temp=TemporaryDirectory(prefix='.optics-signer-qa-',dir=Path.home());self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.keys=self.root/'keys';self.passwords=self.root/'passwords'
        self.keys.mkdir();self.passwords.mkdir()
        self.at=datetime(2026,11,14,12,tzinfo=timezone.utc);self.crypto=fixtures.StampCryptoTests();self.crypto.at=self.at
        self.password=b'synthetic-only-probe-password';self.digest=hashlib.sha256(b'Synthetic material boundary').digest()
        self.key=ec.generate_private_key(ec.SECP256K1());self.context=self.make_context(self.key)
        self.write_material(self.context,self.key)

    def make_context(self,key,company=None,unit=None):
        cert=self.crypto.certificate(key)
        return VerificationContext(company or str(uuid.uuid4()),unit or str(uuid.uuid4()),'a'*64,hashlib.sha256(cert).hexdigest(),cert,key.curve.name,
            ExpectedSignaturePolicy('https://example.invalid/policy',b'p'*32),QA_PROFILE,str(self.root),'b'*64,'qa','qa-info','qa-business',str(self.root/'engine'),'c'*64)

    def paths(self,context):
        relative=Path(uuid.UUID(context.company_id).hex)/uuid.UUID(context.egs_preparation_id).hex/context.certificate_sha256
        return self.keys/relative.with_suffix('.pk8.pem'),self.passwords/relative.with_suffix('.password')

    def write_material(self,context,key,encrypted=True):
        pem,password=self.paths(context)
        pem.parent.mkdir(parents=True,exist_ok=True);password.parent.mkdir(parents=True,exist_ok=True)
        pem.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.BestAvailableEncryption(self.password) if encrypted else serialization.NoEncryption()))
        password.write_bytes(self.password);pem.chmod(0o600);password.chmod(0o600)

    def sign(self,context=None,**changes):
        values=dict(context=context or self.context,at=self.at,key_root=str(self.keys),password_root=str(self.passwords));values.update(changes)
        return sign_protected_digest(self.digest,**values)

    def test_real_encrypted_pkcs8_two_curves_and_public_only_result(self):
        for key in (self.key,ec.generate_private_key(ec.SECP256R1())):
            context=self.make_context(key);self.write_material(context,key)
            stamp=self.sign(context)
            verified=verify_digest(self.digest,base64.b64decode(stamp.signature_base64),certificate_der=context.certificate_der,at=self.at,expected_curve=key.curve.name)
            self.assertEqual(stamp,verified)
            self.assertFalse(stamp.can_finalize or stamp.production_ready or stamp.certificate_trust_verified)
            self.assertNotIn(self.password.decode(),str(asdict(stamp)))

    def test_missing_wrong_identity_password_key_and_unencrypted_material_rejected(self):
        with self.assertRaises(ProtectedSignerUnavailable):self.sign(replace(self.context,company_id=str(uuid.uuid4())))
        key_path,password_path=self.paths(self.context);password_path.write_bytes(b'wrong')
        with self.assertRaises(ProtectedSignerUnavailable) as caught:self.sign()
        self.assertNotIn(str(password_path),str(caught.exception));self.assertNotIn('wrong',str(caught.exception))
        self.write_material(self.context,ec.generate_private_key(ec.SECP256K1()))
        with self.assertRaises(ProtectedSignerUnavailable):self.sign()
        self.write_material(self.context,self.key,encrypted=False)
        with self.assertRaises(ProtectedSignerUnavailable):self.sign()

    def test_bounds_repository_roots_nested_roots_and_context_tampering_rejected(self):
        for values in (dict(key_root=''),dict(key_root=str(Path(__file__).resolve().parents[2])),dict(password_root=str(self.keys)),dict(password_root=str(self.keys/'nested'))):
            with self.assertRaises(ProtectedSignerUnavailable):self.sign(**values)
        for context in (replace(self.context,certificate_sha256='d'*64),replace(self.context,egs_preparation_id='../escape')):
            with self.assertRaises(ProtectedSignerUnavailable):self.sign(context)
        key_path,password_path=self.paths(self.context);key_path.write_bytes(b'x'*20001)
        with self.assertRaises(ProtectedSignerUnavailable):self.sign()
        self.write_material(self.context,self.key);password_path.write_bytes(b'x'*4097)
        with self.assertRaises(ProtectedSignerUnavailable):self.sign()

    def test_atomic_and_invalid_digest_rejected_before_secret_read(self):
        with patch('sales.protected_signing._read') as reader:
            with patch('sales.protected_signing.connection',SimpleNamespace(in_atomic_block=True)):
                with self.assertRaises(ProtectedSignerUnavailable):self.sign()
            with self.assertRaises(ProtectedSignerUnavailable):sign_protected_digest(b'x',context=self.context,at=self.at,key_root=str(self.keys),password_root=str(self.passwords))
            reader.assert_not_called()
