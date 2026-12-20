"""Confidential proposed branch journals; no saved configuration or posting."""
import hashlib

from django.core.exceptions import ValidationError
from django.db import transaction

from finance.journals import _accounts
from finance.setup_services import _text, account_snapshot
from sales.models import CashRegister
from .cost_setup import ROLES
from .empty_coverage import _canonical
from .models import CostSetupRevision
from .transfer_cost import review_transfer_cost


def _paired_journals(transfer, account):
    """Private arithmetic only; caller owns authorization and source validity."""
    amount = transfer['transferred_cost']
    journals = []
    for side, debit, credit in (
        ('source', account, transfer['source']['inventory_asset']),
        ('destination', transfer['destination']['inventory_asset'], account),
    ):
        branch = transfer[side]
        journals.append(dict(side=side, branch_id=branch['branch_id'], period=branch['period'],
            entry_date=branch['day'], total_debit=amount, total_credit=amount,
            journal_required=amount != '0.00',
            lines=[dict(account=debit, debit=amount, credit='0.00'),
                   dict(account=credit, debit='0.00', credit=amount)] if amount != '0.00' else []))
    return journals


@transaction.atomic
def review_transfer_accounting(actor_id, *, proposed_clearing_code,
                               expected_snapshot=None, **transfer_input):
    # Authorize BOTH branches and reconcile current sources before account lookup.
    reviewed = review_transfer_cost(actor_id, **transfer_input)
    transfer = reviewed['snapshot']
    code = _text(proposed_clearing_code, 30, code=True)
    clearing = _accounts([{'account_code': code}])[code]
    if (clearing.kind, clearing.normal_side) != ('asset', 'debit'):
        raise ValidationError('جاري الفروع يحتاج حساب أصل مستقلًا بطبيعة مدينة.')
    setups = CostSetupRevision.objects.filter(pk__in=[transfer[side]['setup_id'] for side in ('source', 'destination')])
    occupied = {getattr(setup, role + '_id') for setup in setups for role in ROLES}
    if clearing.pk in occupied or CashRegister.objects.filter(cash_account=clearing).exists():
        raise ValidationError('حساب جاري الفروع مستقل عن أدوار التكلفة والصناديق.')
    account = account_snapshot(clearing) | {'id': str(clearing.pk)}
    journals = _paired_journals(transfer, account)
    snapshot = dict(transfer=transfer, policy='paired_branch_journals_v1',
        proposed_clearing=account, journals=journals, configuration_saved=False,
        correction_policy='reverse_both_saved_journals_and_saved_value_in_current_open_period')
    raw = _canonical(snapshot)
    if expected_snapshot is not None and (type(expected_snapshot) is not dict or _canonical(expected_snapshot) != raw):
        raise ValidationError('تغيرت الحسابات أو مصادر التحويل؛ أعد المراجعة.')
    return dict(snapshot=snapshot, fingerprint=hashlib.sha256(raw.encode()).hexdigest(),
        proposal_only=True, journal_policy_ready=False, can_transfer=False, can_reverse=False,
        can_post=False, stock_effects=False, journal_effects=False)
