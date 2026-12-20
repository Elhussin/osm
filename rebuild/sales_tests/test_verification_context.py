import base64
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import uuid
from django.test import SimpleTestCase
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from sales.verification_context import load_verification_context, VerificationContextUnavailable
from sales.qr_source import QA_PROFILE


class VerificationContextTests(SimpleTestCase):
    def setUp(self):
        self.temp=TemporaryDirectory(prefix='optics-context-');self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.path=self.root/'context.json';self.engine=self.root/'engine-control'
        self.engine.write_bytes(b'not an executable: context-boundary fingerprint only')
        self.at=datetime(2026,11,13,12,tzinfo=timezone.utc);self.company=str(uuid.uuid4());self.unit=str(uuid.uuid4())
        key=ec.generate_private_key(ec.SECP256K1());name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'Synthetic public context')])
        certificate=x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(self.at-timedelta(days=1)).not_valid_after(self.at+timedelta(days=1)).add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True).add_extension(x509.KeyUsage(digital_signature=True,content_commitment=False,key_encipherment=False,data_encipherment=False,key_agreement=False,key_cert_sign=False,crl_sign=False,encipher_only=False,decipher_only=False),critical=True).sign(key,hashes.SHA256()).public_bytes(serialization.Encoding.DER)
        self.row=dict(company_id=self.company,egs_preparation_id=self.unit,scope='test',certificate_base64=base64.b64encode(certificate).decode(),certificate_sha256=hashlib.sha256(certificate).hexdigest(),curve='secp256k1',policy_identifier='https://example.invalid/policy',policy_sha256='a'*64,
            qr_profile=QA_PROFILE,schema_root=str(self.root),schema_tree_sha256='b'*64,schema_profile='qa',signature_information_id='qa-info',business_signature_id='qa-business',executable=str(self.engine),engine_sha256=hashlib.sha256(self.engine.read_bytes()).hexdigest())

    def write(self,data=None):
        self.path.write_text(json.dumps(data or dict(version=1,entries=[self.row])),encoding='utf-8')
        return hashlib.sha256(self.path.read_bytes()).hexdigest()

    def load(self,*,rewrite=True,**changes):
        args=dict(manifest_path=str(self.path),expected_sha256=self.write() if rewrite else hashlib.sha256(self.path.read_bytes()).hexdigest(),company_id=self.company,egs_preparation_id=self.unit,at=self.at);args.update(changes)
        return load_verification_context(**args)

    def test_explicit_pins_scope_and_public_certificate_preflight(self):
        context=self.load();args=context.worker_arguments()
        self.assertEqual((context.company_id,context.egs_preparation_id),(self.company,self.unit))
        self.assertEqual(args['_deployment_sha256'],context.manifest_sha256)
        self.assertEqual(args['expected_engine_sha256'],self.row['engine_sha256'])
        self.assertFalse(context.certificate_trust_verified or context.production_ready)
        self.assertNotIn(self.row['certificate_base64'],repr(context))

    def test_wrong_tenant_unit_time_pin_missing_file_and_engine_tamper_rejected(self):
        for changes in (dict(company_id=str(uuid.uuid4())),dict(egs_preparation_id=str(uuid.uuid4())),dict(at=self.at+timedelta(days=3)),dict(expected_sha256='c'*64),dict(manifest_path=str(self.root/'missing'))):
            with self.assertRaises(VerificationContextUnavailable):self.load(**changes)
        self.engine.write_bytes(b'changed')
        with self.assertRaises(VerificationContextUnavailable):self.load()

    def test_unknown_secret_fields_scope_hash_and_encoding_rejected(self):
        original=dict(self.row)
        for changes in (dict(scope='production'),dict(private_key='NEVER-READ-OR-LOG'),dict(certificate_sha256='c'*64),dict(certificate_base64='!'),dict(curve='unknown'),dict(qr_profile='automatic'),dict(schema_root='relative'),dict(schema_tree_sha256='no'),dict(policy_identifier='http://example.invalid'),dict(signature_information_id='has space')):
            self.row=original|changes
            with self.assertRaises(VerificationContextUnavailable) as caught:self.load()
            self.assertNotIn('NEVER',str(caught.exception))

    def test_duplicate_entries_json_keys_wrong_version_and_bounded_file(self):
        for data in (dict(version=1,entries=[self.row,self.row]),dict(version=True,entries=[self.row]),dict(version=1,entries=[]),dict(version=1,entries=[self.row],extra='raw')):
            digest=self.write(data)
            with self.assertRaises(VerificationContextUnavailable):self.load(rewrite=False,expected_sha256=digest)
        for raw in (b'{"version":1,"version":1,"entries":[]}',b'['*2000,b'x'*1_000_001):
            self.path.write_bytes(raw)
            with self.assertRaises(VerificationContextUnavailable):load_verification_context(manifest_path=str(self.path),expected_sha256=hashlib.sha256(raw).hexdigest(),company_id=self.company,egs_preparation_id=self.unit,at=self.at)
