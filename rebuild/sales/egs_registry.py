"""Tenant-scoped preparation metadata, never an EGS activation or credential registry."""
import re
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from access.authorization import require, current_company, visible_branches
from access.models import Branch
from access.services import lock_access, audit
from finance.services import latest_profile
from .egs_contract import new_egs_identity, _component
from .models import EgsUnitPreparation
from .taxes import _request


def egs_preparations_for(actor_id):
    require(actor_id, "provider.configure")
    branches = visible_branches(actor_id, "invoice.read")
    if not branches.exists():
        raise PermissionDenied
    return EgsUnitPreparation.objects.filter(company_id=current_company().pk, branch__in=branches).order_by("code", "id")


@transaction.atomic
def prepare_egs_unit(actor_id, *, branch_id, code, deployment_scope, manufacturer, model, expected_profile_version, operation_key, reason):
    lock_access()
    require(actor_id, "provider.configure")
    require(actor_id, "company.manage")
    require(actor_id, "invoice.read", [branch_id])
    try:
        branch = Branch.objects.get(pk=branch_id, active=True)
    except (Branch.DoesNotExist, ValueError, ValidationError):
        raise PermissionDenied from None
    if not isinstance(code, str) or not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{0,39}", code):
        raise ValidationError("An explicit uppercase preparation code is required.")
    _component(manufacturer)
    _component(model)
    if deployment_scope not in ("test", "production") or type(expected_profile_version) is not int or expected_profile_version < 1:
        raise ValidationError("Select explicit scope and fiscal profile version.")
    key, payload, reason = _request(actor_id, operation_key, reason, kind="egs_preparation", branch_id=str(branch.pk), code=code,
        deployment_scope=deployment_scope, manufacturer=manufacturer, model=model, expected_profile_version=expected_profile_version)
    previous = EgsUnitPreparation.objects.filter(operation_key=key).first()
    if previous:
        if previous.payload_digest != payload:
            raise ValidationError("Operation key already used with different preparation data.")
        return previous
    profile = latest_profile()
    if profile is None or profile.version != expected_profile_version or profile.registration_status != "registered":
        raise ValidationError("A current explicit registered fiscal profile is required.")
    if EgsUnitPreparation.objects.filter(branch=branch, code=code, deployment_scope=deployment_scope).exists():
        raise ValidationError("Preparation code is already reserved in this branch and scope.")
    identity = new_egs_identity(company_id=current_company().pk, branch_id=branch.pk, manufacturer=manufacturer, model=model,
        vat_number=profile.vat_number, deployment_scope=deployment_scope)
    unit = EgsUnitPreparation.objects.create(id=identity.unit_id, company_id=identity.company_id, branch=branch, code=code,
        deployment_scope=deployment_scope, manufacturer=manufacturer, model=model, serial_id=identity.serial_id, vat_number=identity.vat_number,
        fiscal_profile=profile, operation_key=key, payload_digest=payload, reason=reason, created_by_id=actor_id)
    audit(actor_id, "sales.egs.prepared", unit.pk)
    return unit
