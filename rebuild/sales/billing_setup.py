from django.core.exceptions import ValidationError
from django.db import transaction
from access.authorization import require, visible_branches
from access.services import lock_access, audit
from finance.journals import _accounts
from finance.setup_services import _text, account_snapshot
from .taxes import _request, _day
from .models import PostingProfileRevision, CashRegister

ACCOUNT_ROLES = {"receivable": ("asset", "debit"), "revenue": ("revenue", "credit"), "vat_payable": ("liability", "credit"), "rounding": ("expense", "debit")}


def setup_branches(actor_id):
    require(actor_id, "ledger.read")
    return visible_branches(actor_id, "ledger.read").filter(pk__in=visible_branches(actor_id, "invoice.read"))


def profiles_for(actor_id):
    return PostingProfileRevision.objects.filter(branch__in=setup_branches(actor_id))


def validate_accounts(codes):
    accounts = _accounts([{"account_code": code} for code in codes.values() if code])
    result = {}
    for role, code in codes.items():
        if code is None:
            result[role] = None
            continue
        account = accounts[code]
        if (account.kind, account.normal_side) != ACCOUNT_ROLES[role]:
            raise ValidationError("تصنيف الحساب وطبيعته لا يطابقان دوره في ترحيل المبيعات.")
        if CashRegister.objects.filter(cash_account=account).exists():
            raise ValidationError("حساب الصندوق مخصص للتحصيل؛ لا يستخدم بدل ذمم أو إعداد ترحيل المبيعات.")
        result[role] = account
    return result


@transaction.atomic
def revise_posting_profile(actor_id, *, branch_id, expected_version, valid_from, state, receivable_code="", revenue_code="", vat_payable_code="", rounding_code="", operation_key, reason):
    lock_access()
    require(actor_id, "company.manage")
    for action in ("ledger.read", "ledger.post", "invoice.read"):
        require(actor_id, action, [branch_id])
    if isinstance(expected_version, bool) or not isinstance(expected_version, int) or not 0 <= expected_version < 2147483647:
        raise ValidationError("إصدار الإعداد غير صالح.")
    day = _day(valid_from)
    values = {"receivable": receivable_code, "revenue": revenue_code, "vat_payable": vat_payable_code, "rounding": rounding_code}
    if any(not isinstance(value, str) for value in values.values()):
        raise ValidationError("أدخل رموز الحسابات نصًا.")
    codes = {role: _text(code, 30, code=True) if code.strip() else None for role, code in values.items()}
    if state == "enabled":
        if not all(codes[role] for role in ("receivable", "revenue", "rounding")):
            raise ValidationError("حدد حسابات الذمم والإيراد والتقريب صراحةً.")
    elif state != "blocked" or any(codes.values()):
        raise ValidationError("الحظر يترك رموز الحسابات فارغة؛ لا إعداد افتراضي.")
    request = _request(actor_id, operation_key, reason, kind="posting_profile", branch_id=str(branch_id), expected_version=expected_version, valid_from=day.isoformat(), state=state, codes=codes)
    prior = PostingProfileRevision.objects.filter(operation_key=request[0]).first()
    if prior:
        if prior.payload_digest != request[1]:
            raise ValidationError("مفتاح العملية مستخدم بمحتوى مختلف.")
        return prior
    latest = PostingProfileRevision.objects.filter(branch_id=branch_id).order_by("-version").first()
    if expected_version != (latest.version if latest else 0) or (latest and day < latest.valid_from):
        raise ValidationError("تغير الإصدار أو تاريخ البدء أقدم من آخر إعداد؛ حدّث الصفحة.")
    accounts = validate_accounts(codes) if state == "enabled" else dict.fromkeys(ACCOUNT_ROLES)
    revision = PostingProfileRevision.objects.create(branch_id=branch_id, version=expected_version+1, valid_from=day, state=state,
        **accounts, snapshot={role: account_snapshot(account) if account else None for role, account in accounts.items()},
        operation_key=request[0], payload_digest=request[1], reason=request[2], created_by_id=actor_id)
    audit(actor_id, "sales.posting_profile.revised", revision.pk)
    return revision
