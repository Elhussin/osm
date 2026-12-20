"""Materialized branch-scoped opening reconciliation, never posting authority."""
from decimal import Decimal
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from access.authorization import allowed
from access.services import lock_access
from finance.models import JournalEntry
from .cost_setup import _branch
from .models import CostOpening, StockBalance, StockPosition


def can_write(actor, branch):
    return allowed(actor, 'cost.configure') and all(allowed(actor, action, [branch])
        for action in ('cost.read', 'ledger.read', 'ledger.post', 'stock.read'))


def _record(row):
    return dict(id=row.pk, day=row.day, total=row.total,
        corrected=hasattr(row, 'correction'), correction_id=row.correction.pk if hasattr(row, 'correction') else None)


@transaction.atomic
def opening_history(actor, *, branch_id, page=1):
    lock_access(); branch=_branch(actor, branch_id)
    query=CostOpening.objects.filter(branch=branch, reverses__isnull=True).order_by('-created_at','-id').values('id','day','total','correction__id')
    history=Paginator(query,20).get_page(page)
    history.object_list=[dict(id=row['id'],day=row['day'],total=row['total'],
        corrected=row['correction__id'] is not None,correction_id=row['correction__id']) for row in history]
    return dict(branch_id=branch.pk, branch_name=branch.name, history=history,
        active_id=CostOpening.objects.filter(branch=branch,reverses__isnull=True,correction__isnull=True).values_list('id',flat=True).first(),
        can_write=can_write(actor,branch.pk))


def _journal(row):
    entry=JournalEntry.objects.filter(cost_opening=row).first()
    lines=list(entry.lines.order_by('position')) if entry else []
    mapping=row.snapshot['snapshot']['accounts']
    expected=[(mapping[role]['id'], row.total if side=='debit' else Decimal(0),
        row.total if side=='credit' else Decimal(0), {k:v for k,v in mapping[role].items() if k!='id'})
        for role,side in (('inventory_asset','debit'),('opening_offset','credit'))]
    if row.reverses_id:expected=[(key,credit,debit,snap) for key,debit,credit,snap in expected]
    actual=[(str(line.account_id),line.debit,line.credit,line.account_snapshot) for line in lines]
    good=not entry if row.total==0 else bool(entry and entry.branch_id==row.branch_id
        and entry.period_id==row.period_id and entry.entry_date==row.day and entry.total_debit==row.total
        and entry.total_credit==row.total and actual==expected and (row.reverses_id or entry.reverses_id is None))
    signed=sum((line.debit-line.credit for line in lines if str(line.account_id)==mapping['inventory_asset']['id']),Decimal(0))
    return dict(id=entry.pk,number=entry.display_number) if entry else None,good,signed


def _stock_matches(branch, snapshot):
    expected={row['variant_id']:(row['balance_id'],row['on_hand'],row['reserved'],row['version']) for row in snapshot['lines']}
    actual={str(row['variant_id']):(row['id'],row['on_hand'],row['reserved'],row['version'])
        for row in StockBalance.objects.filter(branch=branch,on_hand__gt=0).values('variant_id','id','on_hand','reserved','version')[:501]}
    positions=list(StockPosition.objects.filter(branch=branch).select_related('lot').order_by('variant_id','id')[:2001])
    if expected!=actual or len(positions)>2000:return False
    for row in snapshot['lines']:
        physical=[dict(id=str(p.pk),version=p.version,on_hand=p.on_hand,reserved=p.reserved,
            lot_id=str(p.lot_id) if p.lot_id else None,serial=p.serial,
            expires_on=p.lot.expires_on.isoformat() if p.lot_id else None)
            for p in positions if str(p.variant_id)==row['variant_id']]
        if physical!=row['positions']:return False
    return not any(p.on_hand and str(p.variant_id) not in expected for p in positions)


@transaction.atomic
def opening_detail(actor, *, branch_id, opening_id, writing=False):
    lock_access();branch=_branch(actor,branch_id,writing=writing)
    row=CostOpening.objects.filter(pk=opening_id,branch=branch,reverses__isnull=True).select_related('correction').first()
    if row is None:raise PermissionDenied
    snapshot=row.snapshot['snapshot'];frozen={r['variant_id']:r for r in snapshot['lines']}
    values=row.snapshot['values'];actual=list(row.lines.order_by('variant_id'))
    lines_good=(len(actual)==len(values) and sum((r.value for r in actual),Decimal(0))==row.total
        and all(any(v['variant_id']==str(r.variant_id) and Decimal(v['value'])==r.value
        and v['zero_reason']==r.zero_reason and frozen[str(r.variant_id)]['on_hand']==r.quantity for v in values) for r in actual))
    rows=[dict(variant=frozen[str(r.variant_id)]['variant'],quantity=r.quantity,value=r.value,
        zero_reason=r.zero_reason,reserved=frozen[str(r.variant_id)]['reserved']) for r in actual]
    original_journal,ledger_good,net=_journal(row)
    correction=row.correction if hasattr(row,'correction') else None
    correction_journal=None
    if correction:
        correction_journal,correct_good,change=_journal(correction);net+=change
        copied=list(correction.lines.order_by('variant_id').values_list('variant_id','quantity','value','zero_reason'))
        lines_good=lines_good and copied==[(r.variant_id,r.quantity,r.value,r.zero_reason) for r in actual] and correction.total==row.total and correction.sealed
        original_entry=original_journal['id'] if original_journal else None
        correction_entry=JournalEntry.objects.filter(cost_opening=correction).first() if correction_journal else None
        ledger_good=ledger_good and correct_good and (not correction_entry or correction_entry.reverses_id==original_entry)
    pool_value=Decimal(0) if correction else row.total
    ledger_good=ledger_good and net==pool_value
    stock_visible=allowed(actor,'stock.read',[branch.pk])
    stock_match=_stock_matches(branch,snapshot) if stock_visible and not correction else None
    active_id=CostOpening.objects.filter(branch=branch,reverses__isnull=True,correction__isnull=True).values_list('id',flat=True).first()
    return dict(branch_id=branch.pk,branch_name=branch.name,document=_record(row),rows=rows,
        source_match=lines_good and row.sealed,ledger_match=ledger_good,ledger_net=net,pool_value=pool_value,
        stock_visible=stock_visible,stock_match=stock_match,
        original_journal=original_journal,correction_journal=correction_journal,
        active_id=active_id,can_correct=can_write(actor,branch.pk) and not correction)
