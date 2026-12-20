"""Read-only diagnostic evidence, never an issuance authorization or SDK report import."""
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
from django.db import connection
from .sdk_validation import SDKUnavailable, validate_xml
from .xml_candidates import invoice_xml_candidate


@dataclass(frozen=True)
class DocumentValidationReport:
    invoice_id: str
    xml_sha256: str
    xml_bytes: int
    checked_at: str
    status: str
    sdk_version: str | None
    sdk_hashes: tuple
    exit_code: int | None
    global_result: str | None
    stages: tuple
    codes: tuple
    protocol_valid: bool
    can_issue_invoice: bool = field(default=False, init=False)
    can_submit_to_zatca: bool = field(default=False, init=False)
    production_ready: bool = field(default=False, init=False)

    def to_dict(self):
        result = asdict(self)
        result["sdk_hashes"] = dict(self.sdk_hashes)
        result["stages"] = dict(self.stages)
        return result


def verify_invoice_candidate(actor_id, *, invoice_id, counter, previous_hash, sdk_root, java, certificate=None):
    """Reauthorize and build canonical bytes before invoking the local adapter outside locks.

    No supplied report, transformed compatibility XML, or production state is accepted.
    A diagnostic pass applies only to this exact hash and this local SDK invocation.
    """
    if connection.in_atomic_block:
        raise SDKUnavailable("Document verification is forbidden inside a database transaction.")
    xml = invoice_xml_candidate(actor_id, invoice_id=invoice_id, counter=counter, previous_hash=previous_hash)
    identity = dict(invoice_id=str(invoice_id), xml_sha256=hashlib.sha256(xml).hexdigest(), xml_bytes=len(xml),
        checked_at=datetime.now(timezone.utc).isoformat())
    try:
        result, sdk = validate_xml(xml, sdk_root=sdk_root, java=java, previous_hash=previous_hash, certificate=certificate)
    except SDKUnavailable:
        # Paths, process messages and certificate data must not enter diagnostic output.
        return DocumentValidationReport(**identity, status="blocked", sdk_version=None, sdk_hashes=(), exit_code=None,
            global_result=None, stages=(), codes=(), protocol_valid=False)
    return DocumentValidationReport(**identity, status="passed" if result.passed else "failed", sdk_version=sdk["version"],
        sdk_hashes=tuple(sorted(sdk["sha256"].items())), exit_code=result.exit_code, global_result=result.global_result,
        stages=tuple(sorted(result.stages.items())), codes=tuple(result.codes), protocol_valid=result.protocol_valid)
