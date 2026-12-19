"""Private readonly source evidence; caller holds AccessLock and live scope."""
from collections import defaultdict
from decimal import Decimal, localcontext
import hashlib
import json
import unicodedata
import uuid

from django.core.exceptions import ValidationError
from django.db import connection
from access.authorization import current_company
from access.models import AuditEvent
from finance.models import JournalEntry, JournalLine, JournalOperation
from inventory.models import CostValueEvent, CostValueLine, StockMovement
from .models import PurchaseInvoice, PurchaseInvoiceLine, PurchaseRevision
from .money import FIELDS, calculate


class InvalidHistory(Exception):
    pass


class UnboundHistory(Exception):
    pass


def _require(condition):
    if not condition:
        raise InvalidHistory


def _audit(packet, epoch, company_id):
    """Pure packet checks: real-data collection and authorization are separate."""
    invoices = {row['id']: row for row in packet['invoices']}
    revisions = {row['id']: row for row in packet['revisions']}
    events = {row['purchase_id']: row for row in packet['events']}
    event_ids = {row['id'] for row in packet['events']}
    by_invoice, movements, value_lines, entries, journals, operations = (defaultdict(list) for _ in range(6))
    for row in packet['lines']: by_invoice[row['invoice_id']].append(row)
    for row in packet['movements']: movements[row['purchase_line_id']].append(row)
    for row in packet['value_lines']: value_lines[row['event_id']].append(row)
    for row in packet['entries']: entries[row['purchase_id']].append(row)
    for row in packet['journal_lines']: journals[row['entry_id']].append(row)
    for row in packet['operations']: operations[row['entry_id']].append(row)
    _require(len(events) == len(packet['events']) == len(invoices) and len(event_ids) == len(events))
    _require({row['event_id'] for row in packet['value_lines']} <= event_ids)
    mapping = packet['account_map']
    for key, invoice in invoices.items():
        event = events.get(key)
        _require(event is not None and event['sealed'] and event['epoch_id'] == epoch and event['created_by_id'] == invoice['created_by_id'])
        revision = revisions.get(invoice['revision_id'])
        _require(revision is not None and revision['draft_id'] == invoice['draft_id'] and invoice['data'] == revision['data'])
        data = invoice['data']; facts = data['facts']
        _require(data['schema'] == 1 and data['company_id'] == str(company_id) and
                 data['branch']['id'] == str(invoice['branch_id']) and data['supplier']['id'] == str(invoice['supplier_id']))
        raw = [{name: row[name] for name in FIELDS} for row in data['rows']]
        calculated, totals = calculate(raw)
        _require(totals == data['totals'] and len(calculated) == len(data['rows']))
        for result, saved in zip(calculated, data['rows']):
            _require(all(saved[name] == result[name] for name in result))
        for field, total in [('subtotal', 'net'), ('tax_total', 'tax'), ('total', 'payable'),
                             ('acquisition_total', 'acquisition'), ('recoverable_vat', 'recoverable_vat')]:
            _require(invoice[field] == Decimal(totals[total]))
        _require(invoice['currency'] == facts['currency'] == 'SAR')
        original = invoices.get(invoice['reverses_id']) if invoice['reverses_id'] else None
        sign = -1 if original else 1
        if invoice['reverses_id']:
            _require(original is not None and original['reverses_id'] is None)
            _require(all(invoice[name] == original[name] for name in ('draft_id', 'revision_id', 'branch_id', 'supplier_id', 'data',
                         'subtotal', 'tax_total', 'total', 'acquisition_total', 'recoverable_vat', 'currency')))
            _require(invoice['reference'] == 'REV-' + original['reference'] and invoice['normalized_reference'] == 'REV-' + original['normalized_reference'])
            _require(invoice['invoice_date'] == invoice['due_date'] and event['reverses_id'] == events[original['id']]['id'])
            intent = dict(company=str(company_id), actor=str(invoice['created_by_id']), kind='reverse_combined_purchase',
                          purchase_id=str(original['id']), branch=str(invoice['branch_id']), reason=invoice['reason'])
        else:
            _require(invoice['reference'] == facts['reference'] and invoice['invoice_date'].isoformat() == facts['invoice_on'] and
                     invoice['due_date'].isoformat() == facts['due_on'] and event['reverses_id'] is None)
            normalized = ' '.join(unicodedata.normalize('NFKC', invoice['reference']).upper().split())
            _require(invoice['normalized_reference'] == normalized)
            intent = dict(company=str(company_id), actor=str(invoice['created_by_id']), kind='post_combined_purchase',
                          draft=str(invoice['draft_id']), branch=str(invoice['branch_id']), expected_version=revision['version'], reason=invoice['reason'])
        digest = hashlib.sha256(json.dumps(intent, sort_keys=True).encode()).hexdigest()
        _require(invoice['payload_digest'] == digest)
        suffix = 'reverse-purchase-cost-event' if original else 'purchase-cost-event'
        _require(event['operation_key'] == uuid.uuid5(invoice['operation_key'], suffix))
        actual = sorted(by_invoice[key], key=lambda row: row['line_number'])
        _require(len(actual) == len(data['rows']))
        groups = defaultdict(list)
        for line, row in zip(actual, data['rows']):
            _require(row['variant']['id'] == row['variant_id'] and row['variant']['unit'] == row['unit'])
            _require(line['line_number'] == row['position'] and str(line['variant_id']) == row['variant_id'] and line['variant_snapshot'] == row['variant'])
            _require(all(line[name] == row[name] for name in ('quantity', 'unit', 'vat_basis', 'lot_code', 'serial')))
            _require((line['expires_on'].isoformat() if line['expires_on'] else None) == row['expires_on'])
            for name in ('unit_cost', 'discount'): _require(line[name] == Decimal(row[name]))
            for field, name in [('subtotal','net'), ('tax_amount','tax'), ('payable','payable'), ('acquisition','acquisition'), ('recoverable_vat','recoverable_vat')]:
                _require(line[field] == Decimal(row['amounts'][name]))
            kind = row['variant']['kind']
            if kind in ('frame', 'stock_lens', 'accessory'):
                _require(line['position_id'] is None and line['lot_id'] is None and not line['lot_code'] and not line['serial'] and line['expires_on'] is None)
            elif kind == 'contact_lens':
                _require(line['position_id'] is not None and line['lot_id'] is not None and bool(line['lot_code']) and line['expires_on'] is not None and not line['serial'])
            elif kind == 'device':
                _require(line['position_id'] is not None and line['lot_id'] is None and bool(line['serial']) and line['quantity'] == 1)
            else: raise InvalidHistory
            if original:
                saved = next((item for item in by_invoice[original['id']] if item['line_number'] == line['line_number']), None)
                _require(saved is not None and all(line[name] == value for name, value in saved.items() if name not in ('id', 'invoice_id')))
            matching = movements[line['id']]
            _require(len(matching) == 1)
            movement = matching[0]
            _require(all(movement[name] is None for name in ('receipt_id', 'reservation_event_id', 'sale_return_line_id', 'operation_id')))
            _require(movement['branch_id'] == invoice['branch_id'] and movement['variant_id'] == line['variant_id'] and
                     movement['position_id'] == line['position_id'] and movement['variant_snapshot'] == line['variant_snapshot'] and
                     movement['delta'] == sign * line['quantity'] and movement['after'] == movement['before'] + movement['delta'] and
                     0 <= movement['reserved_after'] <= min(movement['before'], movement['after']))
            groups[line['variant_id']].append((line, movement))
        costs = value_lines[event['id']]
        _require(len(costs) == len(groups))
        for cost in costs:
            _require(cost['pool__epoch_id'] == epoch and cost['purchase_id'] == key and cost['pool__variant_id'] in groups)
            _require(all(cost[name] is None for name in ('source_line_id', 'empty_source_id', 'delivery_id', 'sale_return_id', 'reservation_event_id', 'transfer_id', 'cost_count_id')))
            group = groups.pop(cost['pool__variant_id'])
            for first, second in zip(group, group[1:]): _require(first[1]['after'] == second[1]['before'])
            _require(cost['before_quantity'] == group[0][1]['before'] and cost['after_quantity'] == group[-1][1]['after'])
            _require(cost['after_quantity'] - cost['before_quantity'] == sign * sum(line['quantity'] for line, _ in group))
            _require(cost['after_value'] - cost['before_value'] == sign * sum((line['acquisition'] for line, _ in group), Decimal(0)))
            _require(cost['after_version'] == cost['before_version'] + 1)
            if original:
                saved = next((item for item in value_lines[events[original['id']]['id']] if item['pool_id'] == cost['pool_id']), None)
                _require(saved is not None and cost['reverses_id'] == saved['id'] and
                         cost['after_value']-cost['before_value'] == saved['before_value']-saved['after_value'])
            else: _require(cost['reverses_id'] is None)
        _require(not groups)
        js = entries[key]
        _require(len(js) == int(invoice['total'] > 0))
        if js:
            entry = js[0]; rows = sorted(journals[entry['id']], key=lambda item: item['position'])
            _require(entry['branch_id'] == invoice['branch_id'] and entry['period_id'] == invoice['period_id'] and entry['entry_date'] == invoice['invoice_date'] and
                     entry['created_by_id'] == invoice['created_by_id'] and entry['reference'] == invoice['reference'] and
                     entry['total_debit'] == entry['total_credit'] == invoice['total'] and entry['currency'] == 'SAR')
            for field, value in entry.items():
                if field.endswith('_id') and field not in ('branch_id','period_id','purchase_id','created_by_id','reverses_id'):
                    _require(value is None)
            _require([row['position'] for row in rows] == list(range(1, len(rows)+1)))
            _require(sum((row['debit'] for row in rows), Decimal(0)) == sum((row['credit'] for row in rows), Decimal(0)) == invoice['total'])
            if original:
                old = entries[original['id']]; _require(len(old) == 1 and entry['reverses_id'] == old[0]['id'])
                old_rows = sorted(journals[old[0]['id']], key=lambda item: item['position'])
                _require(len(old_rows) == len(rows))
                for row, saved in zip(rows, old_rows):
                    _require(row['account_id'] == saved['account_id'] and row['debit'] == saved['credit'] and row['credit'] == saved['debit'] and row['account_snapshot'] == saved['account_snapshot'])
            else:
                _require(entry['reverses_id'] is None)
                expected = [('inventory_asset', invoice['acquisition_total'], Decimal(0))]
                if invoice['recoverable_vat'] > 0: expected.append(('input_vat', invoice['recoverable_vat'], Decimal(0)))
                expected.append(('supplier_payable', Decimal(0), invoice['total']))
                _require(len(rows) == len(expected))
                for row, (role, debit, credit) in zip(rows, expected):
                    account = mapping.get(role)
                    if not account or str(row['account_id']) != account['id']: raise UnboundHistory
                    _require(row['debit'] == debit and row['credit'] == credit and
                             row['account_snapshot'].get('code') == account['code'] and bool(row['account_snapshot'].get('name')))
            op = operations[entry['id']]; _require(len(op) == 1)
            suffix = 'purchase-reversal-journal-op' if original else 'purchase-journal-op'
            _require(op[0]['kind'] == ('purchase_reversed' if original else 'purchase_posted') and op[0]['operation_key'] == uuid.uuid5(invoice['operation_key'], suffix) and
                     op[0]['payload_digest'] == digest and op[0]['created_by_id'] == invoice['created_by_id'] and op[0]['reason'] == invoice['reason'])
        action = 'purchase.reversed' if original else 'purchase.posted'
        markers = [row for row in packet['audit'] if row['target_id'] == str(key) and row['action'] == action]
        _require(len(markers) == 1 and markers[0]['actor_id'] == invoice['created_by_id'])


def collect_purchase_evidence(epoch, purchase_ids):
    if not connection.in_atomic_block:
        raise RuntimeError('Private purchase inspection requires authorized fenced transaction.')
    invoices = list(PurchaseInvoice.objects.filter(pk__in=purchase_ids, branch_id=epoch.opening.branch_id).order_by('pk').values())
    # Never follow a corrupt epoch->purchase link into another branch's payload.
    requested_ids = set(purchase_ids)
    purchase_ids = [row['id'] for row in invoices]
    packet = dict(invoices=invoices,
        revisions=list(PurchaseRevision.objects.filter(pk__in=[row['revision_id'] for row in invoices]).order_by('pk').values()),
        lines=list(PurchaseInvoiceLine.objects.filter(invoice_id__in=purchase_ids).order_by('pk').values()),
        events=list(CostValueEvent.objects.filter(purchase_id__in=purchase_ids).order_by('pk').values()),
        movements=list(StockMovement.objects.filter(purchase_line__invoice_id__in=purchase_ids).order_by('pk').values()),
        value_lines=list(CostValueLine.objects.filter(purchase_id__in=purchase_ids).order_by('pk').values('id','event_id','pool_id','purchase_id','reverses_id',
            'before_quantity','after_quantity','before_value','after_value','before_version','after_version','pool__epoch_id','pool__variant_id',
            'source_line_id','empty_source_id','delivery_id','sale_return_id','reservation_event_id','transfer_id','cost_count_id')),
        entries=list(JournalEntry.objects.filter(purchase_id__in=purchase_ids).order_by('pk').values()),
        journal_lines=list(JournalLine.objects.filter(entry__purchase_id__in=purchase_ids).order_by('pk').values()),
        operations=list(JournalOperation.objects.filter(entry__purchase_id__in=purchase_ids).order_by('pk').values()),
        audit=list(AuditEvent.objects.filter(target_id__in=[str(key) for key in purchase_ids], action__in=['purchase.posted','purchase.reversed']).order_by('pk').values()),
        account_map=epoch.opening.setup.snapshot['accounts'])
    try:
        _require(set(purchase_ids) == requested_ids)
        with localcontext() as context:
            context.prec = 40
            _audit(packet, epoch.pk, current_company().pk)
    except UnboundHistory:
        return packet, 'incomplete', 'purchase_account_binding_unavailable'
    except (InvalidHistory, KeyError, TypeError, ValueError, ArithmeticError, ValidationError):
        return packet, 'invalid', 'purchase_history_mismatch'
    return packet, 'consistent_readonly', None
