"""External encrypted-file test signer; not HSM, OS attestation or issuance."""
import base64
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import uuid
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from access.services import lock_access, audit
from .artifact_candidates import load_artifact_candidate
from .stamp_crypto import DetachedStamp, StampCryptoError, _certificate, sign_digest, verify_digest
from .verification_context import VerificationContext, verification_context_for


class ProtectedSignerUnavailable(RuntimeError):
    pass


def _root(value):
    if not isinstance(value,str) or not value or not Path(value).is_absolute():raise ValueError
    path=Path(value)
    if path.is_symlink():raise ValueError
    path=path.resolve(strict=True)
    application=Path(settings.BASE_DIR).resolve()
    repository=application.parent if application.name=='rebuild' else application
    if not path.is_dir() or path.is_relative_to(repository):raise ValueError
    return path


def _read(root,relative,limit):
    path=root
    for component in relative.parts:
        path=path/component
        if path.is_symlink():raise ValueError
    if not path.resolve(strict=True).is_relative_to(root):raise ValueError
    info=path.stat()
    if not stat.S_ISREG(info.st_mode) or not 1 <= info.st_size <= limit:raise ValueError
    if os.name!='nt' and stat.S_IMODE(info.st_mode)&0o077:raise ValueError
    with path.open('rb') as stream:value=stream.read(limit+1)
    if not 1 <= len(value) <= limit:raise ValueError
    return value


def sign_protected_digest(digest, *, context, at, key_root, password_root):
    """Trusted worker primitive. Only public context and derived paths accepted.

    This adapter reads/exportable encrypted key bytes into process memory.
    Deployment owns read-only mounts/ACLs; no zeroization or HSM claim.
    """
    if connection.in_atomic_block:raise ProtectedSignerUnavailable('Secret access must run outside a database transaction.')
    try:
        if not isinstance(context,VerificationContext):raise ValueError
        company=uuid.UUID(context.company_id);unit=uuid.UUID(context.egs_preparation_id)
        if str(company)!=context.company_id or str(unit)!=context.egs_preparation_id:raise ValueError
        if not re.fullmatch('[a-f0-9]{64}',context.certificate_sha256) or hashlib.sha256(context.certificate_der).hexdigest()!=context.certificate_sha256:raise ValueError
        _certificate(digest,context.certificate_der,at,context.expected_curve)
        keys,passwords=_root(key_root),_root(password_root)
        if keys==passwords or keys.is_relative_to(passwords) or passwords.is_relative_to(keys):raise ValueError
        relative=Path(company.hex)/unit.hex/context.certificate_sha256
        pem=_read(keys,relative.with_suffix('.pk8.pem'),20_000)
        if not re.match(rb'\A-----BEGIN ENCRYPTED PRIVATE KEY-----\r?\n',pem):raise ValueError
        password=_read(passwords,relative.with_suffix('.password'),4096)
        try:
            return sign_digest(digest,private_key_pem=pem,password=password,certificate_der=context.certificate_der,at=at,expected_curve=context.expected_curve)
        finally:
            # Release references promptly; Python/crypto memory is not attested zeroized.
            del pem,password
    except (OSError,ValueError,TypeError,AttributeError,StampCryptoError):
        raise ProtectedSignerUnavailable('Protected test signer unavailable or material mismatch; raw values suppressed.') from None


@dataclass(frozen=True)
class SigningProbe:
    candidate_id: str
    claim_id: str
    manifest_sha256: str
    source_sha256: str
    stamp: DetachedStamp
    material_match_verified: bool = field(default=True,init=False)
    invoice_signed: bool = field(default=False,init=False)
    certificate_trust_verified: bool = field(default=False,init=False)
    can_finalize: bool = field(default=False,init=False)
    production_ready: bool = field(default=False,init=False)


def _binding(candidate,context,claim_id):
    source=candidate.generation_hash.generation_input
    unit=source.reservation.preparation.egs_preparation
    if str(unit.company_id)!=context.company_id or str(unit.pk)!=context.egs_preparation_id or unit.deployment_scope!='test':
        raise ValidationError('Signing context differs from saved test source.')
    if hashlib.sha256(bytes(candidate.xml)).hexdigest()!=candidate.raw_sha256 or hashlib.sha256(bytes(source.unsigned_xml)).hexdigest()!=source.source_sha256:
        raise ValidationError('Saved signing probe source checksum mismatch.')
    return dict(domain='optics-erp/test-signing-material-probe/v1',company=context.company_id,unit=context.egs_preparation_id,
        candidate=str(candidate.pk),reservation=str(source.reservation_id),claim=str(uuid.UUID(str(claim_id))),
        raw=candidate.raw_sha256,unsigned=source.source_sha256,manifest=context.manifest_sha256,certificate=context.certificate_sha256)


def probe_signing_material(actor_id, *, reservation_id, claim_id, candidate_id):
    """No caller digest/key/path: signs only a fixed-domain bound test challenge."""
    if connection.in_atomic_block:raise ProtectedSignerUnavailable('Signing probe must start outside a database transaction.')
    context=verification_context_for(actor_id,reservation_id=reservation_id,claim_id=claim_id,candidate_id=candidate_id)
    with transaction.atomic():
        candidate=load_artifact_candidate(actor_id,reservation_id=reservation_id,claim_id=claim_id,candidate_id=candidate_id)
        binding=_binding(candidate,context,claim_id)
        at=candidate.generation_hash.generation_input.reservation.preparation.planned_at
    digest=hashlib.sha256(json.dumps(binding,sort_keys=True,separators=(',',':')).encode()).digest()
    stamp=sign_protected_digest(digest,context=context,at=at,key_root=settings.SIGNING_KEY_ROOT,password_root=settings.SIGNING_PASSWORD_ROOT)
    if not isinstance(stamp,DetachedStamp):raise ProtectedSignerUnavailable('Unsupported signer response.')
    try:
        verified=verify_digest(digest,base64.b64decode(stamp.signature_base64,validate=True),certificate_der=context.certificate_der,at=at,expected_curve=context.expected_curve)
    except (ValueError,TypeError,StampCryptoError):
        raise ProtectedSignerUnavailable('Signer response failed independent verification.') from None
    with transaction.atomic():
        lock_access()
        current=load_artifact_candidate(actor_id,reservation_id=reservation_id,claim_id=claim_id,candidate_id=candidate_id)
        if _binding(current,context,claim_id)!=binding:raise ValidationError('Signing probe source changed.')
        with connection.cursor() as cursor:cursor.execute('SELECT sales_assert_generation_claim(%s,%s)',[reservation_id,claim_id])
        audit(actor_id,'sales.signing.probe_checked',current.pk)
    return SigningProbe(str(candidate.pk),binding['claim'],context.manifest_sha256,candidate.raw_sha256,verified)
