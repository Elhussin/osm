import copy
import uuid
from datetime import timedelta
from decimal import Decimal
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context

from access.services import assign_role
from catalog.services import create_product, create_variant
from finance.models import Account, JournalEntry, JournalOperation
from inventory.cost_book import epoch_detail
from inventory.models import CostEpoch, CostPool, CostValueEvent, CostValueLine, StockBalance, StockLot, StockMovement, StockPosition
from inventory.valued_adapters import reserve_valued_stock
from inventory_tests import test_issue_cost as fixtures
from purchasing.models import PurchaseDraft, PurchaseInvoice, PurchaseInvoiceLine, PurchaseRevision
from purchasing.posting import post_combined_purchase, purchase_detail, reverse_combined_purchase
from purchasing.services import cancel_draft, save_draft
from suppliers.services import save_supplier


def purchase_line(variant_id=None, **changes):
    return dict(
        variant_id=str(variant_id or uuid.uuid4()),
        unit='piece',
        quantity=3,
        unit_cost='10.000000',
        discount='0.00',
        tax_amount='1.50',
        vat_basis='cost',
        tax_evidence='Synthetic tax invoice receipt',
        zero_reason='',
        lot_code='',
        expires_on=None,
        serial='',
    ) | changes


@override_settings(
    ALLOWED_HOSTS=['a.r05.test', 'b.r05.test'],
    SECURE_SSL_REDIRECT=False,
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
)
class CombinedPurchasePostingTests(TransactionTestCase):
    def setUp(self):
        self.h = fixtures.StandaloneIssueCostReviewTests()
        self.h.client = self.client
        self.addCleanup(self.h.doCleanups)
        self.h.setUp()
        self.f = self.h.f

        with tenant_context(self.f.a):
            self.opening, self.epoch = self.h.book(value='20.00')
            self.supplier = save_supplier(
                self.f.owner.pk,
                code='SUP-001',
                expected_version=0,
                data=dict(
                    name='Al-Futtaim Optics Supply',
                    phone='',
                    email='',
                    address='Riyadh Commercial District',
                    tax_reference='300000000000003',
                    active=True,
                ),
                operation_key=uuid.uuid4(),
                reason='Synthetic supplier setup',
            ).supplier

            from catalog_tests.test_catalog import CONTACT

            # Create contact lens variant (tracked by lot + expiry)
            p_cl = create_product(
                self.f.owner.pk,
                code_value='CL-PROD',
                name='Acuvue Oasys',
                kind='contact_lens',
            )
            self.cl_variant = create_variant(
                self.f.owner.pk,
                product_id=p_cl.pk,
                sku='CL-OASYS-01',
                unit='box',
                base_price='100.00',
                specifications=CONTACT,
            )

            # Create device variant (tracked by serial)
            p_dev = create_product(
                self.f.owner.pk,
                code_value='DEV-PROD',
                name='Autorefractor AR-1',
                kind='device',
            )
            self.dev_variant = create_variant(
                self.f.owner.pk,
                product_id=p_dev.pk,
                sku='DEV-AR1-01',
                unit='piece',
                base_price='5000.00',
                specifications={'specification': 'Standard AR-1'},
            )

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def draft_values(self, **changes):
        return dict(
            branch_id=self.f.branch.pk,
            supplier_id=self.supplier.pk,
            expected_version=0,
            reference=' INV-2026-001 ',
            invoice_on=timezone.localdate(),
            due_on=timezone.localdate() + timedelta(days=30),
            lines=[
                purchase_line(self.f.variant.pk, quantity=5, unit_cost='10.000000', discount='0.00', tax_amount='7.50', vat_basis='cost'),
                purchase_line(
                    self.cl_variant.pk,
                    unit='box',
                    quantity=10,
                    unit_cost='20.000000',
                    discount='0.00',
                    tax_amount='30.00',
                    vat_basis='recoverable',
                    lot_code='LOT-998877',
                    expires_on=(timezone.localdate() + timedelta(days=365)).isoformat(),
                ),
                purchase_line(
                    self.dev_variant.pk,
                    quantity=1,
                    unit_cost='500.000000',
                    discount='50.00',
                    tax_amount='67.50',
                    vat_basis='cost',
                    serial='SN-AUTO-001',
                ),
            ],
            operation_key=uuid.uuid4(),
            reason='Commercial stock purchase for Q4',
        ) | changes

    def test_combined_purchase_positive_posting(self):
        with tenant_context(self.f.a):
            # 1. Create purchase draft
            draft_rev = save_draft(self.f.owner.pk, **self.draft_values())
            self.assertEqual(draft_rev.state, 'draft')

            # Initial stock balances
            b_plain_before = StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant).on_hand
            pool_plain_before = CostPool.objects.get(epoch=self.epoch, variant=self.f.variant)
            self.assertEqual(pool_plain_before.quantity, b_plain_before)

            # 2. Post combined purchase
            post_key = uuid.uuid4()
            invoice = post_combined_purchase(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                draft_id=draft_rev.draft_id,
                expected_version=draft_rev.version,
                operation_key=post_key,
                reason='Post approved commercial purchase',
            )

            # 3. Verify PurchaseInvoice
            self.assertIsNotNone(invoice.pk)
            self.assertEqual(invoice.reference, 'INV-2026-001')
            self.assertEqual(invoice.normalized_reference, 'INV-2026-001')
            self.assertIsNone(invoice.reverses)
            self.assertEqual(invoice.lines.count(), 3)

            # Verify totals
            # Line 1 (plain): qty 5, cost 10 -> gross 50, tax 7.50, vat_basis='cost' -> acq 57.50, recoverable 0, payable 57.50
            # Line 2 (cl): qty 10, cost 20 -> gross 200, tax 30.00, vat_basis='recoverable' -> acq 200.00, recoverable 30.00, payable 230.00
            # Line 3 (dev): qty 1, cost 500, disc 50 -> net 450, tax 67.50, vat_basis='cost' -> acq 517.50, recoverable 0, payable 517.50
            # Totals: subtotal 700.00, tax 105.00, payable 805.00, acquisition 775.00, recoverable_vat 30.00
            self.assertEqual(invoice.acquisition_total, Decimal('775.00'))
            self.assertEqual(invoice.recoverable_vat, Decimal('30.00'))
            self.assertEqual(invoice.total, Decimal('805.00'))
            self.assertEqual(invoice.acquisition_total + invoice.recoverable_vat, invoice.total)

            # 4. Verify Physical Stock
            b_plain = StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant)
            self.assertEqual(b_plain.on_hand, b_plain_before + 5)

            b_cl = StockBalance.objects.get(branch=self.f.branch, variant=self.cl_variant)
            self.assertEqual(b_cl.on_hand, 10)
            pos_cl = StockPosition.objects.get(branch=self.f.branch, variant=self.cl_variant, lot__code='LOT-998877')
            self.assertEqual(pos_cl.on_hand, 10)

            b_dev = StockBalance.objects.get(branch=self.f.branch, variant=self.dev_variant)
            self.assertEqual(b_dev.on_hand, 1)
            pos_dev = StockPosition.objects.get(branch=self.f.branch, variant=self.dev_variant, serial='SN-AUTO-001')
            self.assertEqual(pos_dev.on_hand, 1)

            # Stock Movements
            movements = list(StockMovement.objects.filter(purchase_line__invoice=invoice).order_by('purchase_line__line_number'))
            self.assertEqual(len(movements), 3)
            self.assertEqual(movements[0].delta, 5)
            self.assertEqual(movements[1].delta, 10)
            self.assertEqual(movements[2].delta, 1)

            # 5. Verify Cost Value Event & Lines
            cost_event = CostValueEvent.objects.get(purchase=invoice)
            self.assertTrue(cost_event.sealed)
            self.assertIsNone(cost_event.reverses)

            # Cost Pools
            pool_plain = CostPool.objects.get(epoch=self.epoch, variant=self.f.variant)
            self.assertEqual(pool_plain.quantity, pool_plain_before.quantity + 5)
            self.assertEqual(pool_plain.value, pool_plain_before.value + Decimal('57.50'))

            pool_cl = CostPool.objects.get(epoch=self.epoch, variant=self.cl_variant)
            self.assertEqual(pool_cl.quantity, 10)
            self.assertEqual(pool_cl.value, Decimal('200.00'))

            pool_dev = CostPool.objects.get(epoch=self.epoch, variant=self.dev_variant)
            self.assertEqual(pool_dev.quantity, 1)
            self.assertEqual(pool_dev.value, Decimal('517.50'))

            # 6. Verify Balanced Journal Entry
            je = invoice.posted_entry
            self.assertIsNotNone(je)
            self.assertEqual(je.total_debit, Decimal('805.00'))
            self.assertEqual(je.total_credit, Decimal('805.00'))
            lines_je = list(je.lines.order_by('position'))
            self.assertEqual(len(lines_je), 3)
            # Debit Inventory Asset
            self.assertEqual(lines_je[0].debit, Decimal('775.00'))
            self.assertEqual(lines_je[0].credit, Decimal('0.00'))
            # Debit Input VAT
            self.assertEqual(lines_je[1].debit, Decimal('30.00'))
            self.assertEqual(lines_je[1].credit, Decimal('0.00'))
            # Credit Supplier Payable
            self.assertEqual(lines_je[2].debit, Decimal('0.00'))
            self.assertEqual(lines_je[2].credit, Decimal('805.00'))

            # Journal Operation
            op = JournalOperation.objects.get(entry=je)
            self.assertEqual(op.kind, 'purchase_posted')

            # 7. Cost Book Reconciliation
            detail = epoch_detail(self.f.owner.pk, branch_id=self.f.branch.pk, epoch_id=self.epoch.pk)
            self.assertTrue(detail['source_match'])
            self.assertTrue(detail['pool_match'])
            self.assertTrue(detail['ledger_match'])

    def test_saved_cost_reversal_and_clean_book_reconciliation(self):
        with tenant_context(self.f.a):
            # 1. Post combined purchase
            draft_rev = save_draft(self.f.owner.pk, **self.draft_values())
            invoice = post_combined_purchase(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                draft_id=draft_rev.draft_id,
                expected_version=draft_rev.version,
                operation_key=uuid.uuid4(),
                reason='Post approved commercial purchase',
            )

            # Initial balances before reversal
            b_plain_posted = StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant).on_hand
            pool_plain_posted = CostPool.objects.get(epoch=self.epoch, variant=self.f.variant).value

            # 2. Reverse purchase
            rev_key = uuid.uuid4()
            reversal = reverse_combined_purchase(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                purchase_id=invoice.pk,
                operation_key=rev_key,
                reason='Cancel purchase invoice due to delivery error',
            )

            # 3. Verify Reversal Document
            self.assertEqual(reversal.reverses, invoice)
            self.assertEqual(reversal.total, invoice.total)
            self.assertEqual(reversal.acquisition_total, invoice.acquisition_total)
            self.assertEqual(reversal.recoverable_vat, invoice.recoverable_vat)

            # 4. Verify Physical Stock Decreased
            b_plain = StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant)
            self.assertEqual(b_plain.on_hand, b_plain_posted - 5)

            b_cl = StockBalance.objects.get(branch=self.f.branch, variant=self.cl_variant)
            self.assertEqual(b_cl.on_hand, 0)
            pos_cl = StockPosition.objects.get(branch=self.f.branch, variant=self.cl_variant, lot__code='LOT-998877')
            self.assertEqual(pos_cl.on_hand, 0)

            b_dev = StockBalance.objects.get(branch=self.f.branch, variant=self.dev_variant)
            self.assertEqual(b_dev.on_hand, 0)
            pos_dev = StockPosition.objects.get(branch=self.f.branch, variant=self.dev_variant, serial='SN-AUTO-001')
            self.assertEqual(pos_dev.on_hand, 0)

            # 5. Verify Cost Pool Restored
            pool_plain = CostPool.objects.get(epoch=self.epoch, variant=self.f.variant)
            self.assertEqual(pool_plain.value, pool_plain_posted - Decimal('57.50'))

            pool_cl = CostPool.objects.get(epoch=self.epoch, variant=self.cl_variant)
            self.assertEqual(pool_cl.quantity, 0)
            self.assertEqual(pool_cl.value, Decimal('0.00'))

            pool_dev = CostPool.objects.get(epoch=self.epoch, variant=self.dev_variant)
            self.assertEqual(pool_dev.quantity, 0)
            self.assertEqual(pool_dev.value, Decimal('0.00'))

            # 6. Verify Reversal Journal
            rev_je = reversal.posted_entry
            self.assertIsNotNone(rev_je)
            self.assertEqual(rev_je.reverses, invoice.posted_entry)
            self.assertEqual(rev_je.total_debit, Decimal('805.00'))
            self.assertEqual(rev_je.total_credit, Decimal('805.00'))
            rev_lines_je = list(rev_je.lines.order_by('position'))
            # Swapped: Credit Inventory Asset (debit 0, credit 775.00)
            self.assertEqual(rev_lines_je[0].debit, Decimal('0.00'))
            self.assertEqual(rev_lines_je[0].credit, Decimal('775.00'))
            # Swapped: Credit Input VAT (debit 0, credit 30.00)
            self.assertEqual(rev_lines_je[1].debit, Decimal('0.00'))
            self.assertEqual(rev_lines_je[1].credit, Decimal('30.00'))
            # Swapped: Debit Supplier Payable (debit 805.00, credit 0)
            self.assertEqual(rev_lines_je[2].debit, Decimal('805.00'))
            self.assertEqual(rev_lines_je[2].credit, Decimal('0.00'))

            # Operation
            rev_op = JournalOperation.objects.get(entry=rev_je)
            self.assertEqual(rev_op.kind, 'purchase_reversed')

            # 7. Reject Double Reversal
            with self.assertRaises(ValidationError) as ctx:
                reverse_combined_purchase(
                    self.f.owner.pk,
                    branch_id=self.f.branch.pk,
                    purchase_id=invoice.pk,
                    operation_key=uuid.uuid4(),
                    reason='Second reversal attempt',
                )
            self.assertIn('فاتورة الشراء معكوسة بالفعل', str(ctx.exception))

            # Reject Reversing a Reversal
            with self.assertRaises(ValidationError) as ctx:
                reverse_combined_purchase(
                    self.f.owner.pk,
                    branch_id=self.f.branch.pk,
                    purchase_id=reversal.pk,
                    operation_key=uuid.uuid4(),
                    reason='Reversing a reversal attempt',
                )
            self.assertIn('لا يمكن عكس فاتورة عكسية', str(ctx.exception))

            # 8. Cost Book Reconciliation After Reversal
            detail = epoch_detail(self.f.owner.pk, branch_id=self.f.branch.pk, epoch_id=self.epoch.pk)
            self.assertTrue(detail['source_match'])
            self.assertTrue(detail['pool_match'])
            self.assertTrue(detail['ledger_match'])

    def test_reversal_rejected_when_stock_insufficient(self):
        with tenant_context(self.f.a):
            # 1. Post combined purchase
            draft_rev = save_draft(self.f.owner.pk, **self.draft_values())
            invoice = post_combined_purchase(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                draft_id=draft_rev.draft_id,
                expected_version=draft_rev.version,
                operation_key=uuid.uuid4(),
                reason='Post approved commercial purchase',
            )

            # 2. Reserve stock so available is less than received
            b = StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant)
            reserve_valued_stock(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                variant_id=self.f.variant.pk,
                quantity=b.on_hand,
                operation_key=uuid.uuid4(),
                reason='Reserve all stock',
            )

            # 3. Attempt reversal -> fails closed
            with self.assertRaises(ValidationError) as ctx:
                reverse_combined_purchase(
                    self.f.owner.pk,
                    branch_id=self.f.branch.pk,
                    purchase_id=invoice.pk,
                    operation_key=uuid.uuid4(),
                    reason='Attempt reversal with held stock',
                )
            self.assertIn('كمية المخزون المتاحة لا تكفي لعكس الشراء', str(ctx.exception))

    def test_normalized_reference_duplicate_rejection(self):
        with tenant_context(self.f.a):
            # 1. Post first purchase with reference ' INV / 2026 '
            draft1 = save_draft(self.f.owner.pk, **self.draft_values(reference=' INV / 2026 '))
            invoice1 = post_combined_purchase(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                draft_id=draft1.draft_id,
                expected_version=draft1.version,
                operation_key=uuid.uuid4(),
                reason='First purchase posting',
            )
            self.assertEqual(invoice1.normalized_reference, 'INV / 2026')

            # 2. Create second draft with whitespace variation 'inv/2026'
            draft2 = save_draft(
                self.f.owner.pk,
                **self.draft_values(
                    reference='inv / 2026',
                    lines=[
                        purchase_line(self.f.variant.pk, quantity=2, unit_cost='10.000000', discount='0.00', tax_amount='3.00', vat_basis='cost')
                    ],
                )
            )

            # 3. Posting second draft for same supplier must fail duplicate check
            with self.assertRaises(ValidationError) as ctx:
                post_combined_purchase(
                    self.f.owner.pk,
                    branch_id=self.f.branch.pk,
                    draft_id=draft2.draft_id,
                    expected_version=draft2.version,
                    operation_key=uuid.uuid4(),
                    reason='Second purchase posting',
                )
            self.assertIn('مرجع فاتورة المورد مسجل سابقًا لدى هذا المورد', str(ctx.exception))

            # 4. Posting same reference for a distinct supplier is allowed
            sup2 = save_supplier(
                self.f.owner.pk,
                code='SUP-002',
                expected_version=0,
                data=dict(
                    name='Different Supplier Co',
                    phone='',
                    email='',
                    address='Jeddah Commercial',
                    tax_reference='300000000000004',
                    active=True,
                ),
                operation_key=uuid.uuid4(),
                reason='Synthetic second supplier',
            ).supplier

            draft3 = save_draft(
                self.f.owner.pk,
                **self.draft_values(
                    supplier_id=sup2.pk,
                    reference='INV / 2026',
                    lines=[
                        purchase_line(self.f.variant.pk, quantity=1, unit_cost='10.000000', discount='0.00', tax_amount='1.50', vat_basis='cost')
                    ],
                )
            )
            invoice3 = post_combined_purchase(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                draft_id=draft3.draft_id,
                expected_version=draft3.version,
                operation_key=uuid.uuid4(),
                reason='Posting for distinct supplier with same reference',
            )
            self.assertEqual(invoice3.normalized_reference, 'INV / 2026')

    def test_unresolved_tax_basis_pending_rejection(self):
        with tenant_context(self.f.a):
            # Draft with vat_basis='pending'
            draft = save_draft(
                self.f.owner.pk,
                **self.draft_values(
                    lines=[
                        purchase_line(
                            self.f.variant.pk,
                            quantity=2,
                            unit_cost='10.000000',
                            discount='0.00',
                            tax_amount='3.00',
                            vat_basis='pending',
                            tax_evidence='',
                        )
                    ]
                )
            )

            with self.assertRaises(ValidationError) as ctx:
                post_combined_purchase(
                    self.f.owner.pk,
                    branch_id=self.f.branch.pk,
                    draft_id=draft.draft_id,
                    expected_version=draft.version,
                    operation_key=uuid.uuid4(),
                    reason='Attempt posting with pending VAT basis',
                )
            self.assertIn('يلزم تسوية الأساس الضريبي لجميع البنود قبل الترحيل', str(ctx.exception))

    def test_zero_total_sample_posting_and_reversal(self):
        with tenant_context(self.f.a):
            draft = save_draft(
                self.f.owner.pk,
                **self.draft_values(
                    reference='PROMO-FREE-01',
                    lines=[
                        purchase_line(
                            self.f.variant.pk,
                            quantity=4,
                            unit_cost='0.000000',
                            discount='0.00',
                            tax_amount='0.00',
                            vat_basis='cost',
                            tax_evidence='',
                            zero_reason='Approved promotional vendor free samples',
                        )
                    ],
                )
            )

            b_before = StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant).on_hand
            pool_before = CostPool.objects.get(epoch=self.epoch, variant=self.f.variant).value

            invoice = post_combined_purchase(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                draft_id=draft.draft_id,
                expected_version=draft.version,
                operation_key=uuid.uuid4(),
                reason='Post approved free samples',
            )

            self.assertEqual(invoice.total, Decimal('0.00'))
            self.assertEqual(invoice.acquisition_total, Decimal('0.00'))
            # Physical stock increased
            b_after = StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant).on_hand
            self.assertEqual(b_after, b_before + 4)
            # Pool value unchanged
            pool_after = CostPool.objects.get(epoch=self.epoch, variant=self.f.variant).value
            self.assertEqual(pool_after, pool_before)
            # No financial journal entry posted for zero total
            self.assertFalse(JournalEntry.objects.filter(purchase=invoice).exists())

            # Reversal of zero-total purchase
            reversal = reverse_combined_purchase(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                purchase_id=invoice.pk,
                operation_key=uuid.uuid4(),
                reason='Reverse zero total samples',
            )
            self.assertEqual(reversal.total, Decimal('0.00'))
            b_restored = StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant).on_hand
            self.assertEqual(b_restored, b_before)
            self.assertFalse(JournalEntry.objects.filter(purchase=reversal).exists())

            # Cost book check
            detail = epoch_detail(self.f.owner.pk, branch_id=self.f.branch.pk, epoch_id=self.epoch.pk)
            self.assertTrue(detail['ledger_match'])

    def test_idempotency_and_cancelled_draft_rejection(self):
        with tenant_context(self.f.a):
            draft = save_draft(self.f.owner.pk, **self.draft_values())
            op_key = uuid.uuid4()
            invoice = post_combined_purchase(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                draft_id=draft.draft_id,
                expected_version=draft.version,
                operation_key=op_key,
                reason='Idempotent posting test',
            )

            # Replay identical key -> returns same instance
            replayed = post_combined_purchase(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                draft_id=draft.draft_id,
                expected_version=draft.version,
                operation_key=op_key,
                reason='Idempotent posting test',
            )
            self.assertEqual(invoice.pk, replayed.pk)

            # Replay with same key but different reason -> raises ValidationError
            with self.assertRaises(ValidationError) as ctx:
                post_combined_purchase(
                    self.f.owner.pk,
                    branch_id=self.f.branch.pk,
                    draft_id=draft.draft_id,
                    expected_version=draft.version,
                    operation_key=op_key,
                    reason='Altered reason',
                )
            self.assertIn('مفتاح عملية الشراء مستخدم بمحتوى مختلف', str(ctx.exception))

            # Cannot post cancelled draft
            draft2 = save_draft(
                self.f.owner.pk,
                **self.draft_values(
                    reference='INV-CANCEL-01',
                    lines=[
                        purchase_line(self.f.variant.pk, quantity=1, unit_cost='10.000000', discount='0.00', tax_amount='1.50', vat_basis='cost'),
                    ],
                )
            )
            cancel_draft(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                draft_id=draft2.draft_id,
                expected_version=draft2.version,
                operation_key=uuid.uuid4(),
                reason='Cancel draft',
            )
            with self.assertRaises(ValidationError) as ctx:
                post_combined_purchase(
                    self.f.owner.pk,
                    branch_id=self.f.branch.pk,
                    draft_id=draft2.draft_id,
                    expected_version=draft2.version,
                    operation_key=uuid.uuid4(),
                    reason='Attempt to post cancelled draft',
                )
            self.assertIn('مسودة متغيرة أو ملغاة', str(ctx.exception))

    def test_purchase_detail_structure(self):
        with tenant_context(self.f.a):
            draft = save_draft(self.f.owner.pk, **self.draft_values())
            invoice = post_combined_purchase(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                draft_id=draft.draft_id,
                expected_version=draft.version,
                operation_key=uuid.uuid4(),
                reason='Detail test posting',
            )

            detail = purchase_detail(self.f.owner.pk, branch_id=self.f.branch.pk, purchase_id=invoice.pk)
            self.assertEqual(detail['id'], invoice.pk)
            self.assertEqual(detail['reference'], 'INV-2026-001')
            self.assertEqual(len(detail['lines']), 3)
            self.assertTrue(detail['can_reverse'])
            self.assertFalse(detail['is_reversal'])
            self.assertIsNotNone(detail['journal'])
            self.assertEqual(detail['journal']['total_debit'], '805.00')
