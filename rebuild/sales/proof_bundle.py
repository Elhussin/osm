"""Fresh exact-byte diagnostic aggregation; never fiscal approval."""
from copy import deepcopy
from dataclasses import dataclass, field
import hashlib
from django.db import connection
from .canonical_hash import MAX_XML
from .signature_policy import PolicyProof, verify_signature_policy
from .qr_source import QrSourceProof, verify_qr_source
from .ubl_schema import UblSchemaResult, validate_ubl_schema


class ProofBundleError(ValueError):
    pass


@dataclass(frozen=True)
class ProofBundle:
    source_sha256: str
    policy: PolicyProof
    qr_source: QrSourceProof
    schema: UblSchemaResult
    local_checks_passed: bool = field(default=True, init=False)
    full_xades_verified: bool = field(default=False, init=False)
    qr_verified: bool = field(default=False, init=False)
    certificate_trust_verified: bool = field(default=False, init=False)
    provider_profile_approved: bool = field(default=False, init=False)
    can_finalize: bool = field(default=False, init=False)
    production_ready: bool = field(default=False, init=False)


def verify_proof_bundle(xml, *, snapshot, context, certificate_der, expected_curve, expected_policy,
        qr_profile, schema_root, schema_tree_sha256, schema_profile,
        signature_information_id, business_signature_id, executable="/usr/bin/xmllint"):
    """No imported reports, mutable byte buffers, implicit profiles or fallback.

    Caller selection/authorization and persistent live-claim evidence are
    separate unfinished boundaries. Snapshot mutable input before engines.
    """
    if connection.in_atomic_block:
        raise ProofBundleError("Proof engines must run outside a database transaction.")
    if type(xml) is not bytes or not 1 <= len(xml) <= MAX_XML:
        raise ProofBundleError("Bounded immutable source bytes required.")
    snapshot, context = deepcopy(snapshot), deepcopy(context)
    source = hashlib.sha256(xml).hexdigest()
    schema = validate_ubl_schema(xml, schema_root=schema_root, expected_tree_sha256=schema_tree_sha256,
        profile=schema_profile, signature_information_id=signature_information_id,
        business_signature_id=business_signature_id, executable=executable)
    if not schema.ubl_schema_verified:
        raise ProofBundleError("Whole-invoice schema diagnostic did not pass; no bundle produced.")
    policy = verify_signature_policy(xml, expected_policy=expected_policy, certificate_der=certificate_der,
        expected_signing_time=context.issued_at, expected_curve=expected_curve, executable=executable)
    qr = verify_qr_source(xml, snapshot=snapshot, context=context, certificate_der=certificate_der,
        expected_curve=expected_curve, profile=qr_profile, executable=executable)
    if any(digest != source for digest in (schema.source_sha256, policy.references.source_sha256,
            qr.transport.source_sha256, qr.references.source_sha256)):
        raise ProofBundleError("Component proofs do not bind the identical raw source.")
    if policy.references != qr.references:
        raise ProofBundleError("Fresh reference proofs disagree; no bundle produced.")
    if schema.profile != schema_profile or schema.schema_tree_sha256 != schema_tree_sha256 or qr.profile != qr_profile:
        raise ProofBundleError("Component profile differs from explicit expected context.")
    return ProofBundle(source, policy, qr, schema)
