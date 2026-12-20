"""Pinned deployment public context, not a key store or certificate trust store."""
import base64
import binascii
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import re
import uuid
from django.conf import settings
from django.db import connection, transaction
from access.authorization import current_company
from .artifact_candidates import load_artifact_candidate
from .qr_source import QA_PROFILE
from .signature_policy import ExpectedSignaturePolicy
from .stamp_crypto import _certificate, StampCryptoError


class VerificationContextUnavailable(RuntimeError):
    pass


def _pairs(pairs):
    result = {}
    for key,value in pairs:
        if key in result:raise ValueError
        result[key] = value
    return result


def _sha(value):
    if not isinstance(value,str) or not re.fullmatch('[a-f0-9]{64}',value):raise ValueError
    return value


def _uuid(value):
    if not isinstance(value,str) or str(uuid.UUID(value)) != value:raise ValueError
    return value


def _label(value):
    if not isinstance(value,str) or not re.fullmatch('[a-z0-9][a-z0-9_.-]{0,79}',value):raise ValueError
    return value


def _identifier(value):
    if not isinstance(value,str) or not 1 <= len(value) <= 200 or any(not 33 <= ord(c) <= 126 for c in value):raise ValueError
    return value


def _path(value):
    if not isinstance(value,str) or not 1 <= len(value) <= 4096 or not Path(value).is_absolute() or any(ord(c)<32 for c in value):raise ValueError
    return value


@dataclass(frozen=True)
class VerificationContext:
    company_id: str
    egs_preparation_id: str
    manifest_sha256: str
    certificate_sha256: str
    certificate_der: bytes = field(repr=False)
    expected_curve: str
    expected_policy: ExpectedSignaturePolicy
    qr_profile: str
    schema_root: str = field(repr=False)
    schema_tree_sha256: str
    schema_profile: str
    signature_information_id: str
    business_signature_id: str
    executable: str = field(repr=False)
    engine_sha256: str
    certificate_trust_verified: bool = field(default=False,init=False)
    production_ready: bool = field(default=False,init=False)

    def worker_arguments(self):
        return dict(certificate_der=self.certificate_der,expected_curve=self.expected_curve,expected_policy=self.expected_policy,
            qr_profile=self.qr_profile,schema_root=self.schema_root,schema_tree_sha256=self.schema_tree_sha256,schema_profile=self.schema_profile,
            signature_information_id=self.signature_information_id,business_signature_id=self.business_signature_id,executable=self.executable,
            expected_engine_sha256=self.engine_sha256,_deployment_sha256=self.manifest_sha256)


KEYS = {'company_id','egs_preparation_id','scope','certificate_base64','certificate_sha256','curve','policy_identifier','policy_sha256',
    'qr_profile','schema_root','schema_tree_sha256','schema_profile','signature_information_id','business_signature_id','executable','engine_sha256'}


def load_verification_context(*, manifest_path, expected_sha256, company_id, egs_preparation_id, at):
    """Pure bounded read; manifest pin/path must come from deployment settings."""
    try:
        _sha(expected_sha256);_uuid(company_id);_uuid(egs_preparation_id)
        path=Path(_path(manifest_path))
        if path.is_symlink():raise ValueError
        with path.open('rb') as stream:raw=stream.read(1_000_001)
        if not 1 <= len(raw) <= 1_000_000 or hashlib.sha256(raw).hexdigest()!=expected_sha256:raise ValueError
        data=json.loads(raw.decode('utf-8'),object_pairs_hook=_pairs)
        if type(data) is not dict or set(data)!={'version','entries'} or type(data['version']) is not int or data['version']!=1 or type(data['entries']) is not list or not 1 <= len(data['entries']) <= 100:raise ValueError
        seen=set();selected=None
        for row in data['entries']:
            if type(row) is not dict or set(row)!=KEYS:raise ValueError
            key=(_uuid(row['company_id']),_uuid(row['egs_preparation_id']))
            if key in seen or row['scope']!='test' or row['qr_profile']!=QA_PROFILE:raise ValueError
            seen.add(key)
            if key==(company_id,egs_preparation_id):selected=row
        if selected is None:raise ValueError
        row=selected
        encoded=row['certificate_base64']
        if not isinstance(encoded,str) or not 1 <= len(encoded) <= 133336:raise ValueError
        certificate=base64.b64decode(encoded,validate=True)
        if base64.b64encode(certificate).decode('ascii')!=encoded or hashlib.sha256(certificate).hexdigest()!=_sha(row['certificate_sha256']):raise ValueError
        _certificate(b'\0'*32,certificate,at,row['curve'])
        executable=_path(row['executable'])
        engine=Path(executable)
        if engine.is_symlink() or not 1 <= engine.stat().st_size <= 20_000_000:raise ValueError
        if hashlib.sha256(engine.read_bytes()).hexdigest()!=_sha(row['engine_sha256']):raise ValueError
        return VerificationContext(company_id,egs_preparation_id,expected_sha256,row['certificate_sha256'],certificate,row['curve'],
            ExpectedSignaturePolicy(row['policy_identifier'],bytes.fromhex(_sha(row['policy_sha256']))),row['qr_profile'],_path(row['schema_root']),
            _sha(row['schema_tree_sha256']),_label(row['schema_profile']),_identifier(row['signature_information_id']),_identifier(row['business_signature_id']),
            executable,row['engine_sha256'])
    except (OSError,ValueError,TypeError,KeyError,UnicodeError,binascii.Error,StampCryptoError,RecursionError):
        raise VerificationContextUnavailable('Deployment verification context missing, changed or unsupported; raw values suppressed.') from None


def verification_context_for(actor_id, *, reservation_id, claim_id, candidate_id):
    if connection.in_atomic_block:raise VerificationContextUnavailable('Context selection must start outside a database transaction.')
    with transaction.atomic():
        candidate=load_artifact_candidate(actor_id,reservation_id=reservation_id,claim_id=claim_id,candidate_id=candidate_id)
        preparation=candidate.generation_hash.generation_input.reservation.preparation
        unit=preparation.egs_preparation
        if unit.deployment_scope!='test' or str(unit.company_id)!=str(current_company().pk):
            raise VerificationContextUnavailable('Only the current company test unit is supported.')
        company_id,unit_id,at=str(unit.company_id),str(unit.pk),preparation.planned_at
    selected=load_verification_context(manifest_path=settings.VERIFICATION_MANIFEST,expected_sha256=settings.VERIFICATION_MANIFEST_SHA256,
        company_id=company_id,egs_preparation_id=unit_id,at=at)
    with transaction.atomic():
        # Reauthorize after filesystem work, including a recovered/stale claim.
        load_artifact_candidate(actor_id,reservation_id=reservation_id,claim_id=claim_id,candidate_id=candidate_id)
    return selected


def record_configured_artifact_proof(actor_id, *, reservation_id, claim_id, candidate_id, operation_key, reason):
    from .artifact_proofs import record_artifact_proof
    context=verification_context_for(actor_id,reservation_id=reservation_id,claim_id=claim_id,candidate_id=candidate_id)
    return record_artifact_proof(actor_id,reservation_id=reservation_id,claim_id=claim_id,candidate_id=candidate_id,
        operation_key=operation_key,reason=reason,**context.worker_arguments())
