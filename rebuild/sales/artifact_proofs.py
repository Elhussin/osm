"""Authorized immutable local evidence, not finalization or provider approval."""
from datetime import date
import hashlib
import re
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from access.services import lock_access, audit
from .artifact_candidates import load_artifact_candidate
from .fiscal_preparations import _prior
from .fiscal_xml import FiscalContext, build_invoice_xml
from .models import FiscalArtifactProof
from .proof_bundle import verify_proof_bundle, ProofBundle, ProofBundleError
from .taxes import _request


def _source(candidate):
    source = candidate.generation_hash.generation_input
    preparation = source.reservation.preparation
    invoice = preparation.invoice
    doc = invoice.snapshot['document']
    context = FiscalContext(document_id=invoice.display_number, document_uuid=str(preparation.pk), issued_at=preparation.planned_at,
        kind=preparation.kind, buyer=doc['buyer'] or None, supply_date=date.fromisoformat(doc['supply_date']) if doc['supply_date'] else None,
        payment_means=doc['payment_means'] or None, counter=source.counter, previous_hash=source.previous_hash)
    if build_invoice_xml(invoice.snapshot, context) != bytes(source.unsigned_xml) or hashlib.sha256(bytes(source.unsigned_xml)).hexdigest() != source.source_sha256:
        raise ValidationError('Saved unsigned source differs from reconstructed immutable context.')
    if hashlib.sha256(bytes(candidate.xml)).hexdigest() != candidate.raw_sha256:
        raise ValidationError('Saved candidate checksum mismatch.')
    return source, invoice.snapshot, context


def _report(bundle, candidate, source):
    if not isinstance(bundle, ProofBundle) or bundle.local_checks_passed is not True or any((bundle.can_finalize,
            bundle.production_ready, bundle.certificate_trust_verified, bundle.provider_profile_approved, bundle.full_xades_verified, bundle.qr_verified)):
        raise ProofBundleError('Unsupported local proof result.')
    references = bundle.policy.references
    if bundle.source_sha256 != candidate.raw_sha256 or bundle.schema.source_sha256 != candidate.raw_sha256 or bundle.qr_source.transport.source_sha256 != candidate.raw_sha256 or references.source_sha256 != candidate.raw_sha256 or bundle.qr_source.references != references or not bundle.schema.ubl_schema_verified:
        raise ProofBundleError('Proof does not bind saved candidate bytes.')
    if bundle.qr_source.unsigned_source_sha256 != source.source_sha256 or references.invoice_sha256 != candidate.canonical_sha256:
        raise ProofBundleError('Proof does not bind saved financial source.')
    return dict(candidate_id=str(candidate.pk),xml_sha256=candidate.raw_sha256,unsigned_sha256=source.source_sha256,
        canonical_sha256=references.invoice_sha256,certificate_sha256=references.certificate_sha256,
        policy_sha256=bundle.policy.policy_sha256,schema_tree_sha256=bundle.schema.schema_tree_sha256,
        schema_profile=bundle.schema.profile,qr_profile=bundle.qr_source.profile,
        engine_sha256=bundle.schema.engine_sha256,engine_version=bundle.schema.engine_version,
        local_checks_passed=True,qr_verified=False,full_xades_verified=False,certificate_trust_verified=False,
        provider_profile_approved=False,can_finalize=False,production_ready=False)


def record_artifact_proof(actor_id, *, reservation_id, claim_id, candidate_id, certificate_der, expected_curve, expected_policy,
        qr_profile, schema_root, schema_tree_sha256, schema_profile, signature_information_id, business_signature_id,
        operation_key, reason, executable='/usr/bin/xmllint', expected_engine_sha256=None, _deployment_sha256=None):
    if connection.in_atomic_block:
        raise ProofBundleError('Proof recording must start outside a database transaction.')
    if type(certificate_der) is not bytes or not 1 <= len(certificate_der) <= 100_000:
        raise ValidationError('Bounded expected public certificate bytes required.')
    binding = {}
    for key,value in (('expected_engine_sha256',expected_engine_sha256),('deployment_sha256',_deployment_sha256)):
        if value is not None:
            if not isinstance(value,str) or not re.fullmatch('[a-f0-9]{64}',value):raise ValidationError('Pinned deployment fingerprints required.')
            binding[key] = value
    digest = lambda value: hashlib.sha256(str(value).encode('utf-8')).hexdigest()
    with transaction.atomic():
        candidate = load_artifact_candidate(actor_id,reservation_id=reservation_id,claim_id=claim_id,candidate_id=candidate_id)
        source,snapshot,context = _source(candidate)
        request = _request(actor_id,operation_key,reason,kind='artifact_proof',candidate_id=str(candidate.pk),claim_id=str(claim_id),
            raw_sha256=candidate.raw_sha256,unsigned_sha256=source.source_sha256,certificate_sha256=hashlib.sha256(certificate_der).hexdigest(),
            curve=expected_curve,policy_identifier_digest=digest(expected_policy.identifier),policy_sha256=expected_policy.sha256.hex(),
            qr_profile=qr_profile,schema_root_digest=digest(schema_root),schema_tree_sha256=schema_tree_sha256,schema_profile=schema_profile,
            signature_information_id=signature_information_id,business_signature_id=business_signature_id,engine_location_digest=digest(executable),**binding)
        prior = _prior(FiscalArtifactProof,request)
        if prior:return prior
        xml = bytes(candidate.xml)
    bundle = verify_proof_bundle(xml,snapshot=snapshot,context=context,certificate_der=certificate_der,expected_curve=expected_curve,
        expected_policy=expected_policy,qr_profile=qr_profile,schema_root=schema_root,schema_tree_sha256=schema_tree_sha256,
        schema_profile=schema_profile,signature_information_id=signature_information_id,business_signature_id=business_signature_id,executable=executable)
    report = _report(bundle,candidate,source)
    if expected_engine_sha256 is not None and report['engine_sha256'] != expected_engine_sha256:
        raise ProofBundleError('Verification engine differs from deployment pin.')
    if report['certificate_sha256'] != hashlib.sha256(certificate_der).hexdigest() or report['schema_profile'] != schema_profile or report['schema_tree_sha256'] != schema_tree_sha256 or report['qr_profile'] != qr_profile or report['policy_sha256'] != expected_policy.sha256.hex():
        raise ProofBundleError('Proof differs from expected verification context.')
    with transaction.atomic():
        lock_access()
        current = load_artifact_candidate(actor_id,reservation_id=reservation_id,claim_id=claim_id,candidate_id=candidate_id)
        current_source,_,_ = _source(current)
        if current.raw_sha256 != report['xml_sha256'] or current_source.source_sha256 != report['unsigned_sha256'] or current.canonical_sha256 != report['canonical_sha256']:
            raise ValidationError('Saved source changed during verification.')
        prior = _prior(FiscalArtifactProof,request)
        if prior:return prior
        saved = FiscalArtifactProof.objects.create(candidate=current,recorded_claim_id=claim_id,report=report,operation_key=request[0],
            payload_digest=request[1],reason=request[2],created_by_id=actor_id)
        audit(actor_id,'sales.artifact.proof_recorded',saved.pk)
        return saved


@transaction.atomic
def artifact_proofs_for(actor_id, *, reservation_id, claim_id, candidate_id):
    candidate = load_artifact_candidate(actor_id,reservation_id=reservation_id,claim_id=claim_id,candidate_id=candidate_id)
    return FiscalArtifactProof.objects.filter(candidate=candidate).order_by('-created_at','id')
