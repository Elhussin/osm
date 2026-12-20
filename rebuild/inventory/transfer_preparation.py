"""Confidential writer input only. No posting, source recovery or public DTO."""
from django.core.exceptions import ValidationError
from django.db import connection
from access.services import lock_access
from finance.models import JournalCounter
from finance.setup_services import account_snapshot
from .cost_book import _uuid
from .empty_coverage import _canonical
from .models import CostEpoch, CostPool, StockBalance, StockPosition, TransferAccountingRevision
from .transfer_accounting import _paired_journals
from .transfer_cost import _scope, _plan
from .transfer_setup import validate_transfer_clearing


def _version(value):
    if type(value) is not int or not 1 <= value <= 2147483647:
        raise ValidationError('إصدار المخزون رقم صحيح موجب مطلوب.')
    return value


def _physical_changes(transfer):
    positions = transfer['positions']; source = positions['source']; target = positions['destination']
    if positions['kind'] == 'plain':
        return []
    if positions['kind'] == 'serial':
        return [dict(id=source['id'], branch_before=transfer['source']['branch_id'],
            branch_after=transfer['destination']['branch_id'], on_hand_before=1, on_hand_after=1,
            reserved=0, version_before=source['version'], version_after=source['version']+1,
            birth_required=False)]
    changes = [dict(id=source['id'], branch_before=transfer['source']['branch_id'],
        branch_after=transfer['source']['branch_id'], on_hand_before=source['on_hand'],
        on_hand_after=source['on_hand_after'], reserved=source['reserved'],
        version_before=source['version'], version_after=source['version_after'], birth_required=False)]
    changes.append(dict(id=target['id'], branch_before=transfer['destination']['branch_id'],
        branch_after=transfer['destination']['branch_id'], on_hand_before=target['on_hand'],
        on_hand_after=target['on_hand_after'], reserved=target['reserved'],
        version_before=target['version'], version_after=target['version_after'],
        birth_required=not target['present'], lot_id=source['lot_id'], expires_on=source['expires_on']))
    return changes


def _prepare_valued_transfer(actor_id, *, source_branch_id, destination_branch_id, variant_id, quantity,
                            expected_source_version, expected_destination_version, position_id=None,
                            expected_position_version=None, expected_destination_position_version=None,
                            expected_snapshot=None):
    """Must be recomputed inside the eventual writer's SAME atomic transaction.

    Returned amounts/accounts are service-internal. This is never a receipt,
    idempotency recovery, authorizing snapshot, or proof of full inverse capacity.
    """
    if not connection.in_atomic_block:
        raise RuntimeError('Transfer preparation requires the caller atomic transaction.')
    lock_access()
    branches = _scope(actor_id, source_branch_id, destination_branch_id)
    versions = [_version(expected_source_version), _version(expected_destination_version)]
    variant_id = _uuid(variant_id)
    configuration = TransferAccountingRevision.objects.select_related('clearing').order_by('-version').first()
    if configuration is None or configuration.state != 'configured':
        raise ValidationError('يلزم إعداد جاري فروع محفوظ ونافذ.')
    clearing = validate_transfer_clearing(configuration.clearing.code)
    account = account_snapshot(clearing) | {'id': str(clearing.pk)}
    if configuration.snapshot['clearing'] != account:
        raise ValidationError('تغير حساب جاري الفروع؛ أعد حفظ إعداده بصلاحية المالك.')
    epochs = {}
    for branch in sorted(branches, key=str):
        epoch = CostEpoch.objects.select_for_update(of=('self',)).filter(opening__branch_id=branch,
            opening__correction__isnull=True, sealed=True).first()
        if epoch is None:
            raise ValidationError('يلزم دفتر تكلفة نافذ في كلا الفرعين.')
        epochs[branch] = epoch.pk
    balances = list(StockBalance.objects.select_for_update().filter(branch_id__in=branches,
        variant_id=variant_id).order_by('branch_id', 'variant_id'))
    if len(balances) != 2:
        raise ValidationError('رصيد الوجهة غير معلوم؛ لا يبدأ بصفر مفترض.')
    by_branch = {balance.branch_id: balance for balance in balances}
    if any(by_branch[b].version != version for b, version in zip(branches, versions)):
        raise ValidationError('تغير إصدار أحد رصيدي التحويل.')
    pools = list(CostPool.objects.select_for_update().filter(epoch_id__in=epochs.values(),
        variant_id=variant_id).order_by('epoch_id', 'variant_id'))
    if len(pools) != 2:
        raise ValidationError('يلزم رصيد تكلفة معلوم في كلا الفرعين.')
    transfer = _plan(actor_id, branches, variant_id, quantity, epochs[branches[0]], epochs[branches[1]], position_id)
    physical = transfer['positions']
    expected = [('source', expected_position_version), ('destination', expected_destination_position_version)]
    for side, version in expected:
        position = physical[side]
        if position['present']:
            if _version(version) != position['version']:
                raise ValidationError('تغير إصدار هوية تتبع التحويل.')
        elif version is not None:
            raise ValidationError('لا يُعطى إصدار لهوية تتبع غير موجودة.')
    ids = {physical[side]['id'] for side in ('source', 'destination') if physical[side]['present']}
    locked = list(StockPosition.objects.select_for_update().filter(pk__in=ids).order_by('pk'))
    if len(locked) != len(ids):
        raise ValidationError('تغيرت هوية تتبع التحويل.')
    counter = None
    if transfer['transferred_cost'] != '0.00':
        row = JournalCounter.objects.select_for_update().filter(pk=1).first()
        if row is None or row.next_number > 9223372036854775807 - 4:
            raise ValidationError('عداد القيود لا يتسع لقيدي التحويل وتصحيحه المحتمل.')
        counter = dict(next_number=row.next_number, forward_entries=2, correction_entries=2)
    snapshot = dict(transfer=transfer, configuration_id=str(configuration.pk), configuration_version=configuration.version,
        clearing=account, journals=_paired_journals(transfer, account), physical_changes=_physical_changes(transfer),
        journal_counter=counter, posting_enabled=False, full_inverse_capacity_verified=False)
    if expected_snapshot is not None and (type(expected_snapshot) is not dict or _canonical(expected_snapshot) != _canonical(snapshot)):
        raise ValidationError('تغير إعداد التحويل أو مصادره؛ أعد تجهيز الأمر.')
    return snapshot
