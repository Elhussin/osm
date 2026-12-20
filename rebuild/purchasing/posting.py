"""Atomic combined supplier invoice, goods receipt and payable posting service."""
import hashlib
import json
import unicodedata
import uuid
from decimal import Decimal
from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.utils import timezone

from access.authorization import current_company, require
from access.models import Branch
from access.services import audit, lock_access
from catalog.models import Variant
from finance import journals
from finance.journals import _open_period
from finance.models import Account, JournalEntry, JournalLine, JournalOperation
from finance.setup_services import _text
from inventory.cost_setup import cost_setup_status
from inventory.costing import CostError, Pool, cents, money, receive
from inventory.models import CostEpoch, CostPool, CostValueEvent, CostValueLine, StockBalance, StockLot, StockMovement, StockPosition
from inventory.tracking import MAX_BALANCE, change_position, check_stockable, snapshot
from suppliers.models import Supplier
from .models import PurchaseDraft, PurchaseInvoice, PurchaseInvoiceLine, PurchaseRevision
from .money import optional, uuid_value


def _normalize_ref(value):
    normalized = unicodedata.normalize('NFKC', str(value)).upper()
    return ' '.join(normalized.split())


def _access(actor_id, branch_id, *, writing=False):
    branch_id = uuid_value(branch_id)
    require(actor_id, 'purchase.read', [branch_id])
    require(actor_id, 'supplier.read')
    if writing:
        require(actor_id, 'purchase.prepare', [branch_id])
        require(actor_id, 'stock.receive', [branch_id])
        require(actor_id, 'ledger.post', [branch_id])
    try:
        return Branch.objects.get(pk=branch_id, active=True)
    except Branch.DoesNotExist:
        raise PermissionDenied from None


def _seal_purchase():
    # Complete the value side before validating the whole commercial source.
    with connection.cursor() as cursor:
        cursor.execute('SET CONSTRAINTS inventory_value_event_complete IMMEDIATE')
        cursor.execute('SET CONSTRAINTS inventory_value_event_complete DEFERRED')


def _begin_purchase_source():
    with connection.cursor() as cursor:
        cursor.execute('SET CONSTRAINTS purchasing_source_complete DEFERRED')


def _complete_purchase_source():
    with connection.cursor() as cursor:
        cursor.execute('SET CONSTRAINTS purchasing_source_complete IMMEDIATE')
        cursor.execute('SET CONSTRAINTS purchasing_source_complete DEFERRED')


@transaction.atomic
def post_combined_purchase(actor_id, *, branch_id, draft_id, expected_version, operation_key, reason):
    lock_access()
    branch = _access(actor_id, branch_id, writing=True)
    _begin_purchase_source()
    try:
        key = uuid.UUID(str(operation_key))
    except (ValueError, TypeError, AttributeError):
        raise ValidationError('مفتاح عملية الشراء غير صالح.') from None
    if not key.int:
        raise ValidationError('مفتاح عملية الشراء غير صالح.')
    reason = _text(optional(reason, 300), 300)

    try:
        draft = PurchaseDraft.objects.select_for_update().get(pk=draft_id, branch=branch)
    except (PurchaseDraft.DoesNotExist, ValueError, ValidationError):
        raise ValidationError('مسودة الشراء غير متاحة.') from None

    if type(expected_version) is not int or draft.version != expected_version or draft.state != 'draft':
        raise ValidationError('مسودة متغيرة أو ملغاة؛ راجع الإصدار الحالي.')

    intent = dict(
        company=str(current_company().pk),
        actor=str(actor_id),
        kind='post_combined_purchase',
        draft=str(draft.pk),
        branch=str(branch.pk),
        expected_version=expected_version,
        reason=reason,
    )
    digest = hashlib.sha256(json.dumps(intent, sort_keys=True).encode()).hexdigest()
    previous = PurchaseInvoice.objects.filter(operation_key=key).first()
    if previous:
        if previous.payload_digest != digest:
            raise ValidationError('مفتاح عملية الشراء مستخدم بمحتوى مختلف.')
        return previous

    if PurchaseInvoice.objects.filter(draft=draft, reverses__isnull=True).exists():
        raise ValidationError('مسودة الشراء مرحّلة بالفعل؛ لا ترحيل مكرر.')

    revision = draft.revisions.get(version=draft.version)
    data = revision.data
    facts = data['facts']
    rows = data['rows']
    totals = data['totals']

    # Supplier verification
    try:
        supplier = Supplier.objects.get(pk=draft.supplier_id)
    except Supplier.DoesNotExist:
        raise ValidationError('المورد غير متاح.') from None
    if not supplier.data['active']:
        raise ValidationError('المورد معطل.')

    # Normalized reference uniqueness
    normalized_ref = _normalize_ref(facts['reference'])
    if PurchaseInvoice.objects.filter(supplier=supplier, normalized_reference=normalized_ref, reverses__isnull=True).exists():
        raise ValidationError('مرجع فاتورة المورد مسجل سابقًا لدى هذا المورد.')

    # Tax basis resolution
    for r in rows:
        if r['vat_basis'] not in ('cost', 'recoverable') or r.get('amounts', {}).get('acquisition') is None:
            raise ValidationError('يلزم تسوية الأساس الضريبي لجميع البنود قبل الترحيل.')

    # Accounting period
    period = _open_period(facts['invoice_on'])

    # Branch valuation setup & active epoch
    setup = cost_setup_status(actor_id, branch_id=branch.pk)
    if setup['state'] not in ('configured_unposted', 'opening_frozen') or setup['review_code']:
        raise ValidationError('إعداد التكلفة للفرع غير مكتمل أو قيد المراجعة.')

    epoch = CostEpoch.objects.filter(
        opening__branch=branch,
        sealed=True,
        opening__reverses__isnull=True,
        opening__correction__isnull=True,
    ).order_by('-created_at').first()
    if epoch is None:
        raise ValidationError('لا توجد حقبة تكلفة نشطة ومختومة لهذا الفرع.')
    if str(setup['configuration']['id']) != str(epoch.opening.setup_id):
        raise ValidationError('إعداد حسابات الشراء لا يطابق حقبة التكلفة؛ يلزم حسم الإعداد قبل الترحيل.')

    accounts = setup['configuration']['accounts']
    asset_acc_data = accounts['inventory_asset']
    payable_acc_data = accounts['supplier_payable']
    input_vat_acc_data = accounts.get('input_vat')

    asset_acc_id = asset_acc_data['id'] if isinstance(asset_acc_data, dict) else asset_acc_data
    payable_acc_id = payable_acc_data['id'] if isinstance(payable_acc_data, dict) else payable_acc_data
    input_vat_acc_id = (input_vat_acc_data['id'] if isinstance(input_vat_acc_data, dict) else input_vat_acc_data) if input_vat_acc_data else None

    recoverable_vat = Decimal(totals['recoverable_vat']) if totals['recoverable_vat'] is not None else Decimal('0.00')
    if recoverable_vat > 0 and not input_vat_acc_id:
        raise ValidationError('حساب ضريبة المدخلات المستردة مطلوب في إعداد تكلفة الفرع.')

    # Variants lookup
    variant_ids = sorted({r['variant_id'] for r in rows})
    variants = {
        str(v.pk): v
        for v in Variant.objects.filter(pk__in=variant_ids).select_related('product')
    }
    if len(variants) != len(variant_ids):
        raise ValidationError('صنف شراء غير متاح.')

    # 1. Create immutable PurchaseInvoice header
    invoice = PurchaseInvoice.objects.create(
        draft=draft,
        revision=revision,
        branch=branch,
        supplier=supplier,
        period=period,
        reference=facts['reference'],
        normalized_reference=normalized_ref,
        invoice_date=facts['invoice_on'],
        due_date=facts['due_on'],
        subtotal=Decimal(totals.get('subtotal') or totals['net']),
        tax_total=Decimal(totals.get('tax_total') or totals['tax']),
        total=Decimal(totals['payable']),
        acquisition_total=Decimal(totals['acquisition']),
        recoverable_vat=recoverable_vat,
        currency=facts.get('currency', 'SAR'),
        operation_key=key,
        payload_digest=digest,
        reason=reason,
        data=data,
        created_by_id=actor_id,
    )

    # 2. Lock stock balances and ensure CostPool exists for each variant in this epoch
    balances = {}
    for vid in variant_ids:
        variant = variants[vid]
        if not CostPool.objects.filter(epoch=epoch, variant=variant).exists():
            from inventory.empty_coverage import review_empty_coverage
            from inventory.empty_admission import admit_empty_coverage
            snap = review_empty_coverage(actor_id, branch_id=branch.pk, epoch_id=epoch.pk, variant_id=variant.pk)['snapshot']
            admit_empty_coverage(
                actor_id,
                branch_id=branch.pk,
                epoch_id=epoch.pk,
                variant_id=variant.pk,
                snapshot=snap,
                operation_key=uuid.uuid5(key, f'empty-admission-{vid}'),
                reason=f'Initial admission for purchase {facts["reference"]}',
            )
        b = StockBalance.objects.select_for_update().get(branch=branch, variant_id=vid)
        balances[vid] = b

    # Process lines & physical tracking
    invoice_lines = []
    line_positions = {}
    for r in rows:
        variant = variants[r['variant_id']]
        check_stockable(variant)
        qty = r['quantity']
        kind = variant.product.kind
        position = None
        lot = None

        if kind == 'contact_lens':
            lot_code = r.get('lot_code', '').strip()
            expires_on = r.get('expires_on')
            if not lot_code or not expires_on:
                raise ValidationError('اللاصقة تحتاج رقم دفعة وتاريخ صلاحية.')
            lot, _ = StockLot.objects.get_or_create(
                variant=variant,
                code=lot_code,
                defaults={'expires_on': expires_on, 'created_by_id': actor_id},
            )
            lot_exp = lot.expires_on.isoformat() if hasattr(lot.expires_on, 'isoformat') else str(lot.expires_on)
            if lot_exp != str(expires_on):
                raise ValidationError('صلاحية الدفعة المسجلة لا تتغير.')
            position, _ = StockPosition.objects.select_for_update().get_or_create(
                variant=variant,
                branch=branch,
                lot=lot,
                defaults={'created_by_id': actor_id},
            )
        elif kind == 'device':
            serial = r.get('serial', '').strip()
            if not serial or qty != 1:
                raise ValidationError('الجهاز وحدة واحدة برقم تسلسلي مستقل.')
            if StockPosition.objects.filter(serial=serial).exists():
                raise ValidationError('الرقم التسلسلي مسجل سابقًا.')
            position = StockPosition.objects.create(
                variant=variant,
                branch=branch,
                serial=serial,
                created_by_id=actor_id,
            )

        line = PurchaseInvoiceLine.objects.create(
            invoice=invoice,
            line_number=r['position'],
            variant=variant,
            quantity=qty,
            unit=r['unit'],
            unit_cost=Decimal(r['unit_cost']),
            discount=Decimal(r['discount']),
            vat_basis=r['vat_basis'],
            subtotal=Decimal(r['amounts']['net']),
            tax_amount=Decimal(r['amounts']['tax']),
            payable=Decimal(r['amounts']['payable']),
            acquisition=Decimal(r['amounts']['acquisition']),
            recoverable_vat=Decimal(r['amounts']['recoverable_vat']),
            lot=lot,
            position=position,
            lot_code=r.get('lot_code', ''),
            expires_on=r.get('expires_on'),
            serial=r.get('serial', ''),
            variant_snapshot=r['variant'],
        )
        invoice_lines.append(line)
        line_positions[line.pk] = position

    # Physical stock updates & StockMovement creation
    for line in invoice_lines:
        variant = line.variant
        balance = balances[str(variant.pk)]
        qty = line.quantity
        position = line_positions[line.pk]

        before = balance.on_hand
        if before + qty > MAX_BALANCE:
            raise ValidationError('الرصيد يتجاوز سعة التخزين.')
        balance.on_hand += qty
        balance.version += 1
        balance.save(update_fields=['on_hand', 'version'])

        if position:
            change_position(position, delta=qty)

        StockMovement.objects.create(
            purchase_line=line,
            branch=branch,
            position=position,
            variant=variant,
            delta=qty,
            before=before,
            after=balance.on_hand,
            reserved_after=balance.reserved,
            variant_snapshot=line.variant_snapshot,
        )

    # Valuation & CostPool updates via moving average
    cost_event = CostValueEvent.objects.create(
        epoch=epoch,
        purchase=invoice,
        operation_key=uuid.uuid5(key, 'purchase-cost-event'),
        created_by_id=actor_id,
        sealed=False,
    )

    for vid in variant_ids:
        variant = variants[vid]
        balance = balances[vid]
        variant_lines = [l for l in invoice_lines if str(l.variant_id) == vid]
        variant_qty = sum(l.quantity for l in variant_lines)
        variant_acq_cents = sum(cents(format(l.acquisition, '.2f')) for l in variant_lines)

        pool = CostPool.objects.select_for_update().get(epoch=epoch, variant=variant)
        before_qty = pool.quantity
        before_val = pool.value
        before_ver = pool.version

        kernel_pool = Pool(pool.quantity, cents(format(pool.value, '.2f')))
        try:
            after_kernel = receive(kernel_pool, variant_qty, money(variant_acq_cents))
        except CostError as err:
            raise ValidationError(str(err)) from None
        after_qty = after_kernel.quantity
        after_val = Decimal(after_kernel.value)
        after_ver = pool.version + 1

        CostValueLine.objects.create(
            event=cost_event,
            pool=pool,
            purchase=invoice,
            before_quantity=before_qty,
            after_quantity=after_qty,
            before_value=before_val,
            after_value=after_val,
            before_version=before_ver,
            after_version=after_ver,
        )

    # Double-entry Journal Posting
    if invoice.total > 0:
        asset_acc = Account.objects.get(pk=asset_acc_id)
        payable_acc = Account.objects.get(pk=payable_acc_id)

        rows_journal = [
            dict(
                account_id=asset_acc.pk,
                debit=invoice.acquisition_total,
                credit=Decimal('0.00'),
                description='إثبات اقتناء مخزون المشتريات',
                account_snapshot=dict(code=asset_acc.code, name=asset_acc.name),
            )
        ]
        if invoice.recoverable_vat > 0:
            input_vat_acc = Account.objects.get(pk=input_vat_acc_id)
            rows_journal.append(
                dict(
                    account_id=input_vat_acc.pk,
                    debit=invoice.recoverable_vat,
                    credit=Decimal('0.00'),
                    description='ضريبة القيمة المضافة لمدخلات المشتريات',
                    account_snapshot=dict(code=input_vat_acc.code, name=input_vat_acc.name),
                )
            )
        rows_journal.append(
            dict(
                account_id=payable_acc.pk,
                debit=Decimal('0.00'),
                credit=invoice.total,
                description='مستحق المورد عن فاتورة مشتريات',
                account_snapshot=dict(code=payable_acc.code, name=payable_acc.name),
            )
        )

        entry = journals._publish(
            actor_id,
            branch_id=branch.pk,
            period=period,
            entry_date=invoice.invoice_date,
            reference=invoice.reference,
            description=reason,
            debit=invoice.total,
            credit=invoice.total,
            rows=rows_journal,
            purchase=invoice,
        )
        JournalOperation.objects.create(
            entry=entry,
            kind='purchase_posted',
            reason=reason,
            operation_key=uuid.uuid5(key, 'purchase-journal-op'),
            payload_digest=digest,
            created_by_id=actor_id,
        )

    _seal_purchase()
    audit(actor_id, 'purchase.posted', invoice.pk)
    _complete_purchase_source()
    return invoice


@transaction.atomic
def reverse_combined_purchase(actor_id, *, branch_id, purchase_id, operation_key, reason):
    lock_access()
    branch = _access(actor_id, branch_id, writing=True)
    _begin_purchase_source()
    try:
        key = uuid.UUID(str(operation_key))
    except (ValueError, TypeError, AttributeError):
        raise ValidationError('مفتاح عكس الشراء غير صالح.') from None
    if not key.int:
        raise ValidationError('مفتاح عكس الشراء غير صالح.')
    reason = _text(optional(reason, 300), 300)

    try:
        original = PurchaseInvoice.objects.select_for_update().get(pk=purchase_id, branch=branch)
    except (PurchaseInvoice.DoesNotExist, ValueError, ValidationError):
        raise ValidationError('فاتورة الشراء غير متاحة.') from None

    if original.reverses_id is not None:
        raise ValidationError('لا يمكن عكس فاتورة عكسية.')
    intent = dict(
        company=str(current_company().pk),
        actor=str(actor_id),
        kind='reverse_combined_purchase',
        purchase_id=str(original.pk),
        branch=str(branch.pk),
        reason=reason,
    )
    digest = hashlib.sha256(json.dumps(intent, sort_keys=True).encode()).hexdigest()
    previous = PurchaseInvoice.objects.filter(operation_key=key).first()
    if previous:
        if previous.payload_digest != digest:
            raise ValidationError('مفتاح عكس الشراء مستخدم بمحتوى مختلف.')
        return previous

    from .payments import effective_payments
    from .returns import effective_returns
    if effective_returns(original.pk).exists():
        raise ValidationError('صحح المرتجعات القائمة قبل عكس فاتورة المورد.')
    if effective_payments(original.pk).exists():
        raise ValidationError('صحح سندات السداد القائمة قبل عكس فاتورة المورد.')
    if PurchaseInvoice.objects.filter(reverses=original).exists():
        raise ValidationError('فاتورة الشراء معكوسة بالفعل؛ لا عكس مكرر.')

    # Check physical stock availability for each original line
    orig_lines = list(original.lines.select_related('variant', 'position', 'lot').order_by('line_number'))
    variant_ids = sorted({l.variant_id for l in orig_lines})
    balances = {
        str(b.variant_id): b
        for b in StockBalance.objects.select_for_update().filter(branch=branch, variant_id__in=variant_ids)
    }

    for l in orig_lines:
        b = balances[str(l.variant_id)]
        if b.available < l.quantity:
            raise ValidationError('كمية المخزون المتاحة لا تكفي لعكس الشراء.')
        if l.position_id:
            pos = StockPosition.objects.select_for_update().get(pk=l.position_id)
            if pos.available < l.quantity:
                raise ValidationError('كمية المخزون المتتبع لا تكفي لعكس الشراء.')

    # Check pool availability
    orig_event = CostValueEvent.objects.get(purchase=original)
    orig_val_lines = list(orig_event.lines.select_related('pool').order_by('pool_id'))
    for vl in orig_val_lines:
        pool = CostPool.objects.select_for_update().get(pk=vl.pool_id)
        delta_qty = vl.after_quantity - vl.before_quantity
        if pool.quantity < delta_qty:
            raise ValidationError('كمية المجمع لا تكفي لعكس الشراء.')

    # Open period for reversal
    period = _open_period(timezone.localdate())

    # Create reversal PurchaseInvoice
    reversal = PurchaseInvoice.objects.create(
        draft=original.draft,
        revision=original.revision,
        branch=branch,
        supplier=original.supplier,
        period=period,
        reference=f"REV-{original.reference}",
        normalized_reference=f"REV-{original.normalized_reference}",
        invoice_date=timezone.localdate(),
        due_date=timezone.localdate(),
        subtotal=original.subtotal,
        tax_total=original.tax_total,
        total=original.total,
        acquisition_total=original.acquisition_total,
        recoverable_vat=original.recoverable_vat,
        currency=original.currency,
        reverses=original,
        operation_key=key,
        payload_digest=digest,
        reason=reason,
        data=original.data,
        created_by_id=actor_id,
    )

    # Create reversal lines and update stock
    rev_lines = []
    for l in orig_lines:
        rev_line = PurchaseInvoiceLine.objects.create(
            invoice=reversal,
            line_number=l.line_number,
            variant=l.variant,
            quantity=l.quantity,
            unit=l.unit,
            unit_cost=l.unit_cost,
            discount=l.discount,
            vat_basis=l.vat_basis,
            subtotal=l.subtotal,
            tax_amount=l.tax_amount,
            payable=l.payable,
            acquisition=l.acquisition,
            recoverable_vat=l.recoverable_vat,
            lot=l.lot,
            position=l.position,
            lot_code=l.lot_code,
            expires_on=l.expires_on,
            serial=l.serial,
            variant_snapshot=l.variant_snapshot,
        )
        rev_lines.append(rev_line)

        # Stock deduction
        b = balances[str(l.variant_id)]
        before = b.on_hand
        b.on_hand -= l.quantity
        b.version += 1
        b.save(update_fields=['on_hand', 'version'])

        if l.position_id:
            pos = StockPosition.objects.select_for_update().get(pk=l.position_id)
            change_position(pos, delta=-l.quantity)

        StockMovement.objects.create(
            purchase_line=rev_line,
            branch=branch,
            position=l.position,
            variant=l.variant,
            delta=-l.quantity,
            before=before,
            after=b.on_hand,
            reserved_after=b.reserved,
            variant_snapshot=l.variant_snapshot,
        )

    # Reversal CostValueEvent and CostValueLine
    rev_cost_event = CostValueEvent.objects.create(
        epoch=orig_event.epoch,
        purchase=reversal,
        reverses=orig_event,
        operation_key=uuid.uuid5(key, 'reverse-purchase-cost-event'),
        created_by_id=actor_id,
        sealed=False,
    )

    for vl in orig_val_lines:
        pool = CostPool.objects.select_for_update().get(pk=vl.pool_id)
        delta_qty = vl.after_quantity - vl.before_quantity
        delta_val = vl.after_value - vl.before_value

        before_qty = pool.quantity
        before_val = pool.value
        before_ver = pool.version
        after_qty = pool.quantity - delta_qty
        after_val = pool.value - delta_val
        after_ver = pool.version + 1

        CostValueLine.objects.create(
            event=rev_cost_event,
            pool=pool,
            purchase=reversal,
            reverses=vl,
            before_quantity=before_qty,
            after_quantity=after_qty,
            before_value=before_val,
            after_value=after_val,
            before_version=before_ver,
            after_version=after_ver,
        )

    # Reversal Journal Entry
    if hasattr(original, 'posted_entry') and original.posted_entry is not None:
        orig_entry = original.posted_entry
        rows_journal = [
            dict(
                account_id=line.account_id,
                debit=line.credit,
                credit=line.debit,
                description=f"عكس: {line.description}",
                account_snapshot=line.account_snapshot,
            )
            for line in orig_entry.lines.order_by('position')
        ]
        entry = journals._publish(
            actor_id,
            branch_id=branch.pk,
            period=period,
            entry_date=reversal.invoice_date,
            reference=reversal.reference,
            description=reason,
            debit=orig_entry.total_credit,
            credit=orig_entry.total_debit,
            rows=rows_journal,
            reverses=orig_entry,
            purchase=reversal,
        )
        JournalOperation.objects.create(
            entry=entry,
            kind='purchase_reversed',
            reason=reason,
            operation_key=uuid.uuid5(key, 'purchase-reversal-journal-op'),
            payload_digest=digest,
            created_by_id=actor_id,
        )

    _seal_purchase()
    audit(actor_id, 'purchase.reversed', reversal.pk)
    _complete_purchase_source()
    return reversal


@transaction.atomic
def purchase_detail(actor_id, *, branch_id, purchase_id):
    lock_access()
    branch = _access(actor_id, branch_id)
    try:
        invoice = PurchaseInvoice.objects.select_related('supplier', 'period', 'reverses').get(pk=purchase_id, branch=branch)
    except (PurchaseInvoice.DoesNotExist, ValueError, ValidationError):
        raise PermissionDenied from None

    lines = list(invoice.lines.select_related('variant__product', 'lot', 'position').order_by('line_number'))
    reversal = PurchaseInvoice.objects.filter(reverses=invoice).first()
    has_reversal = reversal is not None
    from .payments import effective_payments
    has_payments=effective_payments(invoice.pk).exists()
    from .returns import effective_returns
    has_returns=effective_returns(invoice.pk).exists()

    entry = getattr(invoice, 'posted_entry', None)
    journal_data = None
    if entry:
        journal_data = dict(
            id=entry.pk,
            number=entry.number,
            display_number=entry.display_number,
            entry_date=entry.entry_date.isoformat(),
            total_debit=str(entry.total_debit),
            total_credit=str(entry.total_credit),
            reverses_id=entry.reverses_id,
        )

    return dict(
        id=invoice.pk,
        branch_id=branch.pk,
        supplier=dict(
            id=str(invoice.supplier_id),
            code=invoice.supplier.code,
            name=invoice.supplier.data['name'],
        ),
        period=dict(
            id=str(invoice.period_id),
            code=invoice.period.code,
            name=invoice.period.name,
        ),
        reference=invoice.reference,
        normalized_reference=invoice.normalized_reference,
        invoice_date=invoice.invoice_date.isoformat(),
        due_date=invoice.due_date.isoformat(),
        subtotal=str(invoice.subtotal),
        tax_total=str(invoice.tax_total),
        total=str(invoice.total),
        acquisition_total=str(invoice.acquisition_total),
        recoverable_vat=str(invoice.recoverable_vat),
        currency=invoice.currency,
        is_reversal=invoice.reverses_id is not None,
        reverses_id=invoice.reverses_id,
        reversal_id=reversal.pk if reversal else None,
        can_reverse=not invoice.reverses_id and not has_reversal and not has_payments and not has_returns,
        has_effective_payments=has_payments,
        lines=[
            dict(
                id=l.pk,
                line_number=l.line_number,
                variant_id=str(l.variant_id),
                sku=l.variant.sku,
                product=l.variant.product.name,
                kind=l.variant.product.kind,
                quantity=l.quantity,
                unit=l.unit,
                unit_cost=str(l.unit_cost),
                discount=str(l.discount),
                vat_basis=l.vat_basis,
                subtotal=str(l.subtotal),
                tax_amount=str(l.tax_amount),
                payable=str(l.payable),
                acquisition=str(l.acquisition),
                recoverable_vat=str(l.recoverable_vat),
                lot_code=l.lot_code,
                expires_on=l.expires_on.isoformat() if hasattr(l.expires_on, 'isoformat') else (str(l.expires_on) if l.expires_on else None),
                serial=l.serial,
            )
            for l in lines
        ],
        journal=journal_data,
    )
