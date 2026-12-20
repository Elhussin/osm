"""Persist internally generated diagnostics, without treating them as fiscal approval."""
import hashlib
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from access.authorization import require
from access.services import lock_access, audit
from .document_validation import verify_invoice_candidate
from .fiscal_xml import _binary
from .invoices import invoices_for
from .models import Invoice, InvoiceValidationAttempt
from .sdk_validation import SDKUnavailable
from .taxes import _request


def _invoice(actor_id, invoice_id, *, writing=False):
    try:
        invoice = invoices_for(actor_id).get(pk=invoice_id)
    except (Invoice.DoesNotExist, ValueError, ValidationError):
        raise PermissionDenied from None
    if writing:
        require(actor_id, "invoice.create", [invoice.branch_id])
    return invoice


def validation_attempts_for(actor_id, *, invoice_id):
    invoice = _invoice(actor_id, invoice_id)
    return InvoiceValidationAttempt.objects.filter(invoice=invoice).order_by("-created_at", "-id")


def record_invoice_validation(actor_id, *, invoice_id, counter, previous_hash, sdk_root, java, operation_key, reason, certificate=None):
    if connection.in_atomic_block:
        raise SDKUnavailable("Validation attempts must start outside a database transaction.")
    invoice = _invoice(actor_id, invoice_id, writing=True)
    if type(counter) is not int or not 1 <= counter <= 9223372036854775807:
        raise ValidationError("Invalid explicit diagnostic counter.")
    _binary(previous_hash, hash_value=True)
    if certificate is not None and not isinstance(certificate, str):
        raise ValidationError("Public certificate must be text.")
    digest = lambda value: hashlib.sha256(str(value).encode("utf-8")).hexdigest()
    key, payload, reason = _request(actor_id, operation_key, reason, kind="invoice_validation_attempt", invoice_id=str(invoice.pk),
        snapshot_digest=invoice.snapshot_digest, counter=counter, previous_hash_digest=digest(previous_hash),
        certificate_digest=digest(certificate) if certificate is not None else None, sdk_location_digest=digest(sdk_root), java_location_digest=digest(java))

    def replay():
        prior = InvoiceValidationAttempt.objects.filter(operation_key=key).first()
        if prior and prior.payload_digest != payload:
            raise ValidationError("Operation key was used with different validation inputs.")
        return prior

    prior = replay()
    if prior:
        return prior
    # No access lock or transaction spans the subprocess. No report/XML input is accepted.
    report = verify_invoice_candidate(actor_id, invoice_id=invoice.pk, counter=counter, previous_hash=previous_hash,
        sdk_root=sdk_root, java=java, certificate=certificate).to_dict()
    with transaction.atomic():
        lock_access()
        _invoice(actor_id, invoice.pk, writing=True)
        prior = replay()
        if prior:
            return prior
        attempt = InvoiceValidationAttempt.objects.create(invoice=invoice, report=report, operation_key=key,
            payload_digest=payload, reason=reason, created_by_id=actor_id)
        audit(actor_id, "sales.invoice.validation_recorded", attempt.pk)
        return attempt
