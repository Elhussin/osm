"""Original-line supplier returns and saved corrections, without cash refunds."""
import hashlib
import json
import uuid
from decimal import Decimal, localcontext

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.db.models import Sum
from django.utils import timezone

from access.authorization import current_company, require
from access.services import audit, lock_access
from finance import journals
from finance.models import JournalOperation
from finance.setup_services import _text
from inventory.models import CostPool, CostValueEvent, CostValueLine, StockBalance, StockMovement
from inventory.tracking import change_position, position_for
from catalog.models import UNITS
from .models import PurchaseInvoiceLine, PurchaseReturn
from .money import optional, uuid_value
from .return_amounts import allocate_purchase_return


def effective_returns(invoice_id):
    return PurchaseReturn.objects.filter(invoice_id=invoice_id, reverses__isnull=True, reversal__isnull=True)


def returned_amount(invoice_id):
    return effective_returns(invoice_id).aggregate(total=Sum('total'))['total'] or Decimal('0.00')


def settlement(invoice, paid=None):
    from .payments import paid_amount, refunded_amount
    if paid is None:
        paid = paid_amount(invoice.pk)
    returned = returned_amount(invoice.pk)
    refunded = refunded_amount(invoice.pk)
    with localcontext() as context:
        context.prec = 60
        net = invoice.total - paid - returned + refunded
    if invoice.reverses_id or type(invoice).objects.filter(reverses=invoice).exists():
        net = Decimal('0.00')
    return dict(paid=paid, returned=returned, refunded=refunded, outstanding=max(net, Decimal('0.00')),
                supplier_receivable=max(net.copy_negate(), Decimal('0.00')))


def ensure_unrefunded(invoice, amount):
    position = settlement(invoice)
    with localcontext() as context:
        context.prec = 60
        available = max(position['paid']+position['returned']-amount-invoice.total,Decimal('0.00'))
    if position['refunded'] > available:
        raise ValidationError('صحح سندات الاسترداد التي تعتمد على هذا الرصيد أولًا.')


def _access(actor, branch_id, *, correction=False, write=True):
    lock_access()
    try:
        branch = uuid_value(branch_id)
    except ValidationError:
        raise PermissionDenied from None
    require(actor, 'supplier.read')
    for name in ('purchase.read', 'stock.read', 'catalog.read', 'ledger.read'):
        require(actor, name, [branch])
    if write:
        require(actor, 'supplier_return.reverse' if correction else 'supplier_return.record', [branch])
        require(actor, 'stock.reverse' if correction else 'stock.issue', [branch])
        require(actor, 'ledger.post', [branch])
    return branch


def _line(branch, line_id):
    try:
        return PurchaseInvoiceLine.objects.select_related('invoice__supplier', 'variant__product').get(
            pk=uuid_value(line_id), invoice__branch_id=branch, invoice__reverses__isnull=True)
    except (PurchaseInvoiceLine.DoesNotExist, ValidationError):
        raise PermissionDenied from None


@transaction.atomic
def return_entry(actor, *, branch_id, line_id):
    branch = _access(actor, branch_id)
    line = _line(branch, line_id)
    returned = effective_returns(line.invoice_id).filter(original_line=line).aggregate(total=Sum('quantity'))['total'] or 0
    return dict(line=line, invoice=line.invoice, unit_label=dict(UNITS).get(line.unit,line.unit), remaining_quantity=line.quantity-returned,
                settlement=settlement(line.invoice), history=list(PurchaseReturn.objects.filter(
                    original_line=line).order_by('created_at', 'id')))


@transaction.atomic
def record_purchase_return(actor, *, branch_id, line_id, quantity, reference, reason, operation_key,
                           correction_id=None, expected_state=None):
    branch = _access(actor, branch_id, correction=correction_id is not None)
    if type(quantity) is not int or quantity < 1:
        raise ValidationError('كمية المرتجع عدد صحيح موجب.')
    line_id = uuid_value(line_id)
    correction_id = uuid_value(correction_id) if correction_id is not None else None
    reference = _text(optional(reference, 100), 100)
    reason = _text(optional(reason, 300), 300)
    from .posting import _normalize_ref, _seal_purchase
    normalized = _normalize_ref(reference)
    if len(normalized) > 100:
        raise ValidationError('مرجع المرتجع يتجاوز الحد بعد توحيده.')
    try:
        key = uuid.UUID(str(operation_key))
        if not key.int:
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise ValidationError('مفتاح المرتجع غير صالح.') from None
    intent = dict(company=str(current_company().pk), actor=str(actor), branch=branch, line=line_id,
                  quantity=quantity, reference=reference, reason=reason, correction=correction_id, expected_state=expected_state)
    digest = hashlib.sha256(json.dumps(intent, sort_keys=True).encode()).hexdigest()
    previous = PurchaseReturn.objects.filter(branch_id=branch, operation_key=key).first()
    if previous:
        if previous.payload_digest != digest:
            raise ValidationError('مفتاح المرتجع مستخدم بمحتوى مختلف.')
        return previous
    line = _line(branch, line_id)
    invoice = line.invoice
    if type(invoice).objects.filter(reverses=invoice).exists():
        raise ValidationError('الفاتورة مصححة بالفعل.')
    original = None
    if correction_id:
        try:
            original = PurchaseReturn.objects.get(pk=correction_id, branch_id=branch, original_line=line,
                reverses__isnull=True, reversal__isnull=True)
        except PurchaseReturn.DoesNotExist:
            raise ValidationError('سند المرتجع غير متاح للتصحيح.') from None
        ensure_unrefunded(invoice, original.total)
        if quantity != original.quantity:
            raise ValidationError('التصحيح يعكس كمية السند كاملة.')
        if effective_returns(invoice.pk).filter(original_line=line, returned_quantity_before__gt=original.returned_quantity_before).exists():
            raise ValidationError('صحح المرتجعات اللاحقة لهذا البند أولًا لحفظ فروق التقريب.')
    elif not invoice.supplier.data['active']:
        raise ValidationError('المورد معطل.')
    if not original and PurchaseReturn.objects.filter(invoice=invoice, normalized_reference=normalized, reverses__isnull=True).exists():
        raise ValidationError('مرجع مرتجع المورد مسجل لهذه الفاتورة؛ راجع السند السابق.')
    returned = effective_returns(invoice.pk).filter(original_line=line).aggregate(total=Sum('quantity'))['total'] or 0
    if expected_state is not None:
        current = settlement(invoice)
        if expected_state != dict(quantity=returned, paid=format(current['paid'], '.2f'), returned=format(current['returned'], '.2f'),refunded=format(current['refunded'],'.2f')):
            raise ValidationError('تغير السداد أو المرتجعات؛ أعد مراجعة المبالغ قبل الاعتماد.')
    if original:
        values = {name: getattr(original, name) for name in ('subtotal', 'tax_amount', 'total', 'acquisition', 'recoverable_vat')}
    else:
        from inventory.costing import CostError
        try:
            amounts = allocate_purchase_return(source_quantity=line.quantity, quantity=quantity,
                previously_returned=returned, vat_basis=line.vat_basis,
                original_amounts={name: format(getattr(line, name), '.2f') for name in
                    ('subtotal', 'tax_amount', 'payable', 'acquisition', 'recoverable_vat')})
        except CostError as error:
            raise ValidationError('الكمية تتجاوز المتبقي أو مبالغ المصدر غير متطابقة.') from error
        values = {('total' if name == 'payable' else name): Decimal(value) for name, value in amounts.items()}
    pool = CostPool.objects.select_for_update().select_related('epoch').get(
        epoch=invoice.cost_event.epoch, variant=line.variant)
    balance = StockBalance.objects.select_for_update().get(branch_id=branch, variant=line.variant)
    position = position_for(line.variant, branch, line.position_id, for_use=False)
    direction = 1 if original else -1
    if not original and (balance.available < quantity or position and position.available < quantity):
        raise ValidationError('كمية الصنف أو دفعة الاستلام المتاحة لا تكفي للمرتجع.')
    today = timezone.localdate()
    period = journals._open_period(today)
    # Database insertion validates the source and captures actual before-state,
    # original accounts, allocation history and transaction provenance itself.
    row = PurchaseReturn.objects.create(invoice=invoice, original_line=line, branch_id=branch, period=period,
        entry_date=today, quantity=quantity, returned_quantity_before=returned, paid_before=0, returned_before=0,
        reference=reference, normalized_reference=normalized, reason=reason, snapshot={}, operation_key=key,
        payload_digest=digest, reverses=original, created_by_id=actor, **values)
    row.refresh_from_db()
    balance.on_hand += direction*quantity
    balance.version += 1
    balance.save(update_fields=['on_hand', 'version'])
    change_position(position, delta=direction*quantity)
    StockMovement.objects.create(purchase_return=row, branch_id=branch, variant=line.variant,
        position=position, delta=direction*quantity, before=row.snapshot['stock']['on_hand'],
        after=balance.on_hand, reserved_after=balance.reserved, variant_snapshot=line.variant_snapshot)
    event = CostValueEvent.objects.create(purchase_return=row, epoch=pool.epoch,
        operation_key=uuid.uuid5(key, 'purchase-return-value'), created_by_id=actor,
        reverses=original.cost_event if original else None)
    with localcontext() as context:
        context.prec = 60
        after_value = pool.value + direction*row.acquisition
    CostValueLine.objects.create(purchase_return=row, event=event, pool=pool,
        before_quantity=pool.quantity, after_quantity=pool.quantity+direction*quantity,
        before_value=pool.value, after_value=after_value, before_version=pool.version, after_version=pool.version+1,
        reverses=original.value_line if original else None)
    if row.total:
        rows = []
        for saved in row.snapshot['accounts']:
            payable = saved['position'] == len(row.snapshot['accounts'])
            amount = row.total if payable else row.acquisition if saved['position'] == 1 else row.recoverable_vat
            if not amount:
                continue
            debit = payable != bool(original)
            rows.append(dict(account_id=saved['account_id'],
                debit=amount if debit else Decimal('0.00'),
                credit=Decimal('0.00') if debit else amount,
                description=reason, account_snapshot=saved['snapshot']))
        accounts = journals._accounts([dict(account_code=r['account_snapshot']['code']) for r in rows])
        if {str(a.pk) for a in accounts.values()} != {str(r['account_id']) for r in rows}:
            raise ValidationError('حسابات الاستلام الأصلية غير متاحة.')
        entry = journals._publish(actor, branch_id=branch, period=period, entry_date=today, reference=reference,
            description=reason, debit=row.total, credit=row.total, purchase_return=row,
            reverses=original.posted_entry if original else None, rows=rows)
        JournalOperation.objects.create(entry=entry, kind='purchase_return_rev' if original else 'purchase_return',
            operation_key=uuid.uuid5(key, 'purchase-return-journal'), payload_digest=digest, reason=reason, created_by_id=actor)
    audit(actor, 'purchase_return.reversed' if original else 'purchase_return.posted', row.pk)
    _seal_purchase()
    journals._check_balance()
    with connection.cursor() as cursor:
        cursor.execute('SET CONSTRAINTS purchasing_return_complete IMMEDIATE')
        cursor.execute('SET CONSTRAINTS purchasing_return_complete DEFERRED')
    return row


@transaction.atomic
def return_detail(actor, *, branch_id, return_id):
    branch = _access(actor, branch_id, write=False)
    try:
        row = PurchaseReturn.objects.select_related('invoice', 'original_line', 'branch').get(pk=uuid_value(return_id), branch_id=branch)
    except (PurchaseReturn.DoesNotExist, ValidationError):
        raise PermissionDenied from None
    return dict(receipt=row, invoice=row.invoice, line=row.original_line, unit_label=dict(UNITS).get(row.original_line.unit,row.original_line.unit), settlement=settlement(row.invoice),
                corrected=PurchaseReturn.objects.filter(reverses=row).first())
