"""Pure EGS/generation planning contract, not provisioning, authorization or issuance."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import re
import unicodedata
from uuid import UUID, uuid4
from django.core.exceptions import ValidationError


def _uuid(value):
    try:
        parsed = UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        raise ValidationError("A valid explicit UUID is required.") from None
    if parsed.int == 0:
        raise ValidationError("A nil UUID cannot identify an EGS or document.")
    return parsed


def _component(value):
    # Application bounds, not a claim about the complete CSR profile constraints.
    if not isinstance(value, str) or value != value.strip() or not 1 <= len(value) <= 64 or any(unicodedata.category(c).startswith("C") or c == "|" for c in value):
        raise ValidationError("Invalid EGS serial component.")
    return value


@dataclass(frozen=True)
class EgsIdentity:
    company_id: UUID
    branch_id: UUID
    unit_id: UUID
    manufacturer: str
    model: str
    serial_id: UUID
    vat_number: str
    deployment_scope: str

    def __post_init__(self):
        for name in ("company_id", "branch_id", "unit_id", "serial_id"):
            object.__setattr__(self, name, _uuid(getattr(self, name)))
        _component(self.manufacturer)
        _component(self.model)
        if not isinstance(self.vat_number, str) or not re.fullmatch(r"3[0-9]{13}3", self.vat_number):
            raise ValidationError("An explicit Saudi VAT registration number is required.")
        if self.deployment_scope not in ("test", "production"):
            raise ValidationError("Select an explicit internal deployment scope.")

    @property
    def egs_serial(self):
        return f"1-{self.manufacturer}|2-{self.model}|3-{self.serial_id}"


def new_egs_identity(*, company_id, branch_id, manufacturer, model, vat_number, deployment_scope):
    return EgsIdentity(company_id, branch_id, uuid4(), manufacturer, model, uuid4(), vat_number, deployment_scope)


@dataclass(frozen=True)
class FiscalGenerationPlan:
    identity: EgsIdentity
    invoice_id: UUID
    document_uuid: UUID
    kind: str
    issued_at: datetime
    replacement_for: UUID | None = None
    can_issue_invoice: bool = field(default=False, init=False)
    can_submit_to_zatca: bool = field(default=False, init=False)

    def __post_init__(self):
        if not isinstance(self.identity, EgsIdentity):
            raise ValidationError("An explicit validated EGS identity is required.")
        for name in ("invoice_id", "document_uuid"):
            object.__setattr__(self, name, _uuid(getattr(self, name)))
        if self.invoice_id == self.document_uuid:
            raise ValidationError("The electronic generation has a separate UUID from the accounting invoice.")
        if self.replacement_for is not None:
            object.__setattr__(self, "replacement_for", _uuid(self.replacement_for))
            if self.replacement_for in (self.document_uuid, self.invoice_id):
                raise ValidationError("A replacement must reference a distinct prior electronic generation.")
        if self.kind not in ("standard", "simplified"):
            raise ValidationError("Select an explicit supported invoice kind.")
        if not isinstance(self.issued_at, datetime) or self.issued_at.tzinfo is None or self.issued_at.utcoffset() is None or self.issued_at.microsecond:
            raise ValidationError("An aware whole-second generation time is required.")
        object.__setattr__(self, "issued_at", self.issued_at.astimezone(timezone.utc))

    @property
    def delivery_route(self):
        return "clearance" if self.kind == "standard" else "reporting"

    @property
    def stamp_issuer(self):
        return "authority" if self.kind == "standard" else "egs"


def plan_fiscal_generation(identity, *, company_id, branch_id, **values):
    if not isinstance(identity, EgsIdentity) or identity.company_id != _uuid(company_id) or identity.branch_id != _uuid(branch_id):
        raise ValidationError("EGS identity does not match the explicit company and branch.")
    return FiscalGenerationPlan(identity=identity, **values)
