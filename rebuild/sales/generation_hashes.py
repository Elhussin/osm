"""Hash immutable test inputs outside locks, then fence their durable result."""
import base64
import hashlib
import re
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from access.services import lock_access, audit
from .canonical_hash import canonical_invoice_hash, CanonicalizerUnavailable, InvoiceHash, C14N11, MAX_XML
from .generation_inputs import load_generation_input
from .fiscal_preparations import _prior
from .models import FiscalGenerationHash
from .taxes import _request


@transaction.atomic
def load_generation_hash(actor_id, *, reservation_id, claim_id):
    row = load_generation_input(actor_id, reservation_id=reservation_id, claim_id=claim_id)
    try:
        return FiscalGenerationHash.objects.get(generation_input=row)
    except FiscalGenerationHash.DoesNotExist:
        raise ValidationError("Canonical generation hash has not been recorded.") from None


def _checked_result(result, row):
    if not isinstance(result, InvoiceHash) or result.algorithm != C14N11 or result.production_ready is not False:
        raise CanonicalizerUnavailable("Canonical engine returned an unsupported result.")
    if result.source_sha256 != row.source_sha256 or hashlib.sha256(bytes(row.unsigned_xml)).hexdigest() != row.source_sha256:
        raise CanonicalizerUnavailable("Canonical result does not bind the stored input.")
    if any(not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value) for value in (result.canonical_sha256, result.engine_sha256)):
        raise CanonicalizerUnavailable("Canonical digest metadata invalid.")
    if result.invoice_hash != base64.b64encode(bytes.fromhex(result.canonical_sha256)).decode("ascii"):
        raise CanonicalizerUnavailable("Canonical digest representations disagree.")
    if type(result.canonical_size) is not int or not 1 <= result.canonical_size <= MAX_XML or not isinstance(result.engine_version, str) or not re.fullmatch(r"[0-9]{3,8}", result.engine_version):
        raise CanonicalizerUnavailable("Canonical engine metadata invalid.")


def record_generation_hash(actor_id, *, reservation_id, claim_id, operation_key, reason, executable="/usr/bin/xmllint"):
    if connection.in_atomic_block:
        raise CanonicalizerUnavailable("Generation hashing must start outside a database transaction.")
    # Read/fence in a short transaction, never retain its lock across the engine.
    with transaction.atomic():
        row = load_generation_input(actor_id, reservation_id=reservation_id, claim_id=claim_id)
        request = _request(actor_id, operation_key, reason, kind="generation_hash", input_id=str(row.pk), claim_id=str(claim_id))
        prior = _prior(FiscalGenerationHash, request)
        if prior:
            return prior
        if FiscalGenerationHash.objects.filter(generation_input=row).exists():
            raise ValidationError("Canonical result exists; load it with the current claim.")
    result = canonical_invoice_hash(bytes(row.unsigned_xml), executable=executable)
    _checked_result(result, row)
    with transaction.atomic():
        lock_access()
        current = load_generation_input(actor_id, reservation_id=reservation_id, claim_id=claim_id)
        if current.pk != row.pk or current.source_sha256 != result.source_sha256:
            raise ValidationError("Generation input changed during hashing.")
        prior = _prior(FiscalGenerationHash, request)
        if prior:
            return prior
        if FiscalGenerationHash.objects.filter(generation_input=current).exists():
            raise ValidationError("Another operation already recorded this input hash.")
        saved = FiscalGenerationHash.objects.create(generation_input=current, recorded_claim_id=claim_id,
            source_sha256=result.source_sha256, canonical_sha256=result.canonical_sha256, invoice_hash=result.invoice_hash,
            canonical_size=result.canonical_size, engine_version=result.engine_version, engine_sha256=result.engine_sha256,
            algorithm=result.algorithm, operation_key=request[0], payload_digest=request[1], reason=request[2], created_by_id=actor_id)
        audit(actor_id, "sales.generation.hash_recorded", saved.pk)
        return saved
