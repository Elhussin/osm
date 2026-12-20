"""Owner-only immediate company configuration; never a stock/financial writer."""
import hashlib
import uuid

from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from access.authorization import current_company, require
from access.services import lock_access, audit
from finance.journals import _accounts
from finance.setup_services import _text, account_snapshot
from sales.models import CashRegister
from .cost_setup import ROLES
from .empty_coverage import _canonical
from .models import CostSetupRevision, TransferAccountingRevision


def _authorize(actor_id):
    lock_access()
    for action in ('cost.configure', 'ledger.read', 'ledger.post'):
        require(actor_id, action)


def validate_transfer_clearing(code):
    code = _text(code, 30, code=True)
    account = _accounts([{'account_code': code}])[code]
    if (account.kind, account.normal_side) != ('asset', 'debit'):
        raise ValidationError('جاري الفروع يحتاج حساب أصل مستقلًا بطبيعة مدينة.')
    latest = CostSetupRevision.objects.order_by('branch_id', '-version').distinct('branch_id')
    if any(account.pk == getattr(row, role + '_id') for row in latest for role in ROLES) or CashRegister.objects.filter(cash_account=account).exists():
        raise ValidationError('جاري الفروع مستقل عن جميع إعدادات التكلفة والصناديق في الشركة.')
    return account


@transaction.atomic
def revise_transfer_accounting(actor_id, *, expected_version, state, clearing_code, operation_key, reason):
    _authorize(actor_id)
    if type(expected_version) is not int or not 0 <= expected_version < 2147483647:
        raise ValidationError('إصدار إعداد التحويل غير صالح.')
    if state not in ('configured', 'blocked') or (state == 'blocked' and clearing_code is not None):
        raise ValidationError('الإعداد المحظور لا يحمل حسابًا.')
    code = _text(clearing_code, 30, code=True) if state == 'configured' else None
    reason = _text(reason, 300)
    try:
        key = uuid.UUID(str(operation_key))
        if not key.int: raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise ValidationError('مفتاح العملية غير صالح.') from None
    company = current_company()
    intent = dict(company_id=str(company.pk), actor_id=str(actor_id), version=expected_version,
        state=state, clearing_code=code, reason=reason)
    digest = hashlib.sha256(_canonical(intent).encode()).hexdigest()
    previous = TransferAccountingRevision.objects.filter(operation_key=key).first()
    if previous:
        if previous.payload_digest != digest:
            raise ValidationError('مفتاح العملية مستخدم بمحتوى مختلف.')
        return previous
    latest = TransferAccountingRevision.objects.order_by('-version').first()
    if expected_version != (latest.version if latest else 0):
        raise ValidationError('تغير إعداد التحويل؛ أعد تحميل الإصدار.')
    account = validate_transfer_clearing(code) if state == 'configured' else None
    snapshot = dict(schema=1, company_id=str(company.pk), version=expected_version+1, state=state,
        clearing=account_snapshot(account) | {'id': str(account.pk)} if account else None)
    row = TransferAccountingRevision.objects.create(version=expected_version+1, state=state, clearing=account,
        snapshot=snapshot, operation_key=key, payload_digest=digest, reason=reason, created_by_id=actor_id)
    audit(actor_id, 'inventory.transfer_setup.revised', row.pk)
    return row


@transaction.atomic
def transfer_accounting_status(actor_id, *, page=1):
    _authorize(actor_id)
    rows = TransferAccountingRevision.objects.order_by('-version')
    latest = rows.select_related('clearing').first()
    state = 'missing'
    if latest:
        state = latest.state
        if state == 'configured':
            try:
                account = validate_transfer_clearing(latest.clearing.code)
                if latest.snapshot['clearing'] != account_snapshot(account) | {'id': str(account.pk)}:
                    state = 'needs_review'
            except ValidationError:
                state = 'needs_review'
    history = Paginator(rows.values('id', 'version', 'state'), 20).get_page(page)
    history.object_list = list(history)
    return dict(state=state, configuration=latest.snapshot if latest else None, history=history,
        can_post=False, can_transfer=False, journal_policy_ready=False)
