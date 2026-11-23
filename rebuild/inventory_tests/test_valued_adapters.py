"""Tests for unified valued stock and sales domain adapters (ADR0101).

Verifies multi-source lifecycle reconciliation, cross-branch conservation,
tracking synchronization, old-unvalued compatibility, and trigger fence retention.
"""
import uuid
from decimal import Decimal
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import connection, transaction, IntegrityError
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context

from access.services import assign_role
from finance.setup_services import create_account
from finance.models import Account, JournalEntry
from inventory.cost_book import epoch_detail, seed_epoch
from inventory.models import (
    CostEpoch, CostPool, CostValueEvent, CostValueLine,
    StockBalance, StockPosition, StockOperation, StockMovement,
)
from inventory.opening_posting import post_opening, reverse_opening
from inventory.operations import post_operation, reverse_operation
from inventory.reservations import reserve_stock, change_reservation
from inventory.services import receive_matrix
from inventory.valued_adapters import (
    is_branch_valued,
    deliver_valued_sale,
    reverse_valued_delivery,
    post_valued_return,
    reverse_valued_return,
    reserve_valued_stock,
    release_valued_stock,
    cancel_valued_stock,
    issue_valued_stock,
    reverse_valued_issue,
    transfer_valued_stock,
    reverse_valued_transfer,
    count_valued_stock,
    reverse_valued_count,
)

from inventory_tests import test_transfer_preparation as transfer_fixtures
from inventory_tests import test_delivery_cost as delivery_fixtures
from inventory_tests import test_return_posting as return_fixtures


@override_settings(
    ALLOWED_HOSTS=['a.r05.test', 'b.r05.test'],
    SECURE_SSL_REDIRECT=False,
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
)
class ValuedStockAdaptersTests(TransactionTestCase):
    def setUp(self):
        self.transfer_h = transfer_fixtures.TransferPreparationTests()
        self.transfer_h.client = self.client
        self.addCleanup(self.transfer_h.doCleanups)
        self.transfer_h.setUp()
        self.f = self.transfer_h.f

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def _setup_variance_accounts(self):
        loss_op = create_account(
            self.f.owner.pk, code='5991', name='خسائر عجز الجرد للمحول', kind='expense',
            normal_side='debit', is_group=False, operation_key=uuid.uuid4(), reason='Synthetic count loss',
        )
        self.loss_account = loss_op.account
        gain_op = create_account(
            self.f.owner.pk, code='4991', name='أرباح زيادة الجرد للمحول', kind='revenue',
            normal_side='credit', is_group=False, operation_key=uuid.uuid4(), reason='Synthetic count gain',
        )
        self.gain_account = gain_op.account

    def test_is_branch_valued_helper_lifecycle(self):
        with tenant_context(self.f.a):
            # Before seeding, branch is not valued
            self.assertFalse(is_branch_valued(self.f.branch.pk))
            self.assertFalse(is_branch_valued(None))

            # Seed epoch
            source, destination, epochs = self.transfer_h.book()
            self.assertTrue(is_branch_valued(self.f.branch.pk))

            # Reverse opening retires the epoch
            reverse_opening(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                opening_id=source.pk,
                effective_on=timezone.localdate(),
                operation_key=uuid.uuid4(),
                reason='Synthetic opening retirement',
            )
            self.assertFalse(is_branch_valued(self.f.branch.pk))

    def test_reservation_and_issue_adapters_lifecycle(self):
        with tenant_context(self.f.a):
            self.transfer_h.book(value='20.00')
            src_epoch = CostEpoch.objects.filter(
                opening__branch_id=self.f.branch.pk,
                opening__correction__isnull=True,
                sealed=True,
            ).first()

            src_balance = StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant)
            src_pool = CostPool.objects.get(epoch=src_epoch, variant=self.f.variant)

            # 1. Reserve via adapter
            held = reserve_valued_stock(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                variant_id=self.f.variant.pk,
                quantity=1,
                operation_key=uuid.uuid4(),
                reason='Adapter lifecycle hold',
            )
            self.assertEqual(held.held_after, 1)
            src_balance.refresh_from_db()
            src_pool.refresh_from_db()
            self.assertEqual(src_balance.reserved, 1)
            self.assertEqual(src_pool.reserved, 1)
            d = epoch_detail(self.f.owner.pk, branch_id=self.f.branch.pk, epoch_id=src_epoch.pk)
            self.assertTrue(d['source_match'] and d['pool_match'] and d['ledger_match'])

            # 2. Standalone Issue via adapter
            issued = issue_valued_stock(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                reservation_id=held.reservation_id,
                quantity=1,
                expected_version=held.version,
                operation_key=uuid.uuid4(),
                reason='Adapter lifecycle issue',
            )
            src_balance.refresh_from_db()
            src_pool.refresh_from_db()
            self.assertEqual(src_balance.on_hand, 1)
            self.assertEqual(src_balance.reserved, 0)
            self.assertEqual(src_pool.quantity, 1)
            self.assertEqual(src_pool.reserved, 0)
            d = epoch_detail(self.f.owner.pk, branch_id=self.f.branch.pk, epoch_id=src_epoch.pk)
            self.assertTrue(d['source_match'] and d['pool_match'] and d['ledger_match'])

            # 3. Reverse Issue via adapter
            src_balance.refresh_from_db()
            reverse_valued_issue(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                reservation_id=held.reservation_id,
                issue_id=issued.pk,
                expected_version=held.version + 1,
                operation_key=uuid.uuid4(),
                reason='Reverse issue',
            )
            src_balance.refresh_from_db()
            src_pool.refresh_from_db()
            self.assertEqual(src_balance.on_hand, 2)
            self.assertEqual(src_pool.quantity, 2)
            d = epoch_detail(self.f.owner.pk, branch_id=self.f.branch.pk, epoch_id=src_epoch.pk)
            self.assertTrue(d['source_match'] and d['pool_match'] and d['ledger_match'])

            # 4. Partial Release and Cancel
            extra_hold = reserve_valued_stock(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                variant_id=self.f.variant.pk,
                quantity=2,
                operation_key=uuid.uuid4(),
                reason='Adapter extra hold',
            )
            released = release_valued_stock(
                self.f.owner.pk,
                reservation_id=extra_hold.reservation_id,
                quantity=1,
                expected_version=extra_hold.version,
                operation_key=uuid.uuid4(),
                reason='Adapter release hold',
            )
            cancelled = cancel_valued_stock(
                self.f.owner.pk,
                reservation_id=extra_hold.reservation_id,
                expected_version=released.version,
                operation_key=uuid.uuid4(),
                reason='Adapter cancel remaining hold',
            )
            src_balance.refresh_from_db()
            src_pool.refresh_from_db()
            self.assertEqual(src_balance.reserved, 0)
            self.assertEqual(src_pool.reserved, 0)
            d = epoch_detail(self.f.owner.pk, branch_id=self.f.branch.pk, epoch_id=src_epoch.pk)
            self.assertTrue(d['source_match'] and d['pool_match'] and d['ledger_match'])

    def test_transfer_adapter_lifecycle_and_exact_saved_reversal(self):
        with tenant_context(self.f.a):
            self.transfer_h.book(value='20.00')
            src_epoch = CostEpoch.objects.filter(
                opening__branch_id=self.f.branch.pk,
                opening__correction__isnull=True,
                sealed=True,
            ).first()
            dst_epoch = CostEpoch.objects.filter(
                opening__branch_id=self.transfer_h.h.destination.pk,
                opening__correction__isnull=True,
                sealed=True,
            ).first()

            src_balance = StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant)
            dst_balance = StockBalance.objects.get(branch=self.transfer_h.h.destination, variant=self.f.variant)
            src_pool = CostPool.objects.get(epoch=src_epoch, variant=self.f.variant)
            dst_pool = CostPool.objects.get(epoch=dst_epoch, variant=self.f.variant)

            # 1. Post Transfer via adapter
            transfer_op = transfer_valued_stock(
                self.f.owner.pk,
                source_branch_id=self.f.branch.pk,
                destination_branch_id=self.transfer_h.h.destination.pk,
                variant_id=self.f.variant.pk,
                quantity=1,
                expected_source_version=src_balance.version,
                expected_destination_version=dst_balance.version,
                operation_key=uuid.uuid4(),
                reason='Adapter lifecycle transfer',
            )
            self.assertEqual(transfer_op.kind, 'transfer')
            src_balance.refresh_from_db()
            dst_balance.refresh_from_db()
            src_pool.refresh_from_db()
            dst_pool.refresh_from_db()
            self.assertEqual(src_pool.quantity, 1)
            self.assertEqual(dst_pool.quantity, 5)

            d_src = epoch_detail(self.f.owner.pk, branch_id=self.f.branch.pk, epoch_id=src_epoch.pk)
            d_dst = epoch_detail(self.f.owner.pk, branch_id=self.transfer_h.h.destination.pk, epoch_id=dst_epoch.pk)
            self.assertTrue(d_src['source_match'] and d_src['pool_match'] and d_src['ledger_match'])
            self.assertTrue(d_dst['source_match'] and d_dst['pool_match'] and d_dst['ledger_match'])

            # 2. Reverse Transfer via adapter
            rev_transfer_op = reverse_valued_transfer(
                self.f.owner.pk,
                operation_id=transfer_op.pk,
                operation_key=uuid.uuid4(),
                reason='Reverse transfer',
            )
            self.assertEqual(rev_transfer_op.kind, 'reversal')
            src_balance.refresh_from_db()
            dst_balance.refresh_from_db()
            src_pool.refresh_from_db()
            dst_pool.refresh_from_db()
            self.assertEqual(src_pool.quantity, 2)
            self.assertEqual(dst_pool.quantity, 4)

            d_src = epoch_detail(self.f.owner.pk, branch_id=self.f.branch.pk, epoch_id=src_epoch.pk)
            d_dst = epoch_detail(self.f.owner.pk, branch_id=self.transfer_h.h.destination.pk, epoch_id=dst_epoch.pk)
            self.assertTrue(d_src['source_match'] and d_src['pool_match'] and d_src['ledger_match'])
            self.assertTrue(d_dst['source_match'] and d_dst['pool_match'] and d_dst['ledger_match'])

    def test_count_adapter_lifecycle_gain_loss_unchanged_and_reversal(self):
        with tenant_context(self.f.a):
            self._setup_variance_accounts()
            self.transfer_h.book(value='20.00')
            src_epoch = CostEpoch.objects.filter(
                opening__branch_id=self.f.branch.pk,
                opening__correction__isnull=True,
                sealed=True,
            ).first()

            src_balance = StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant)
            src_pool = CostPool.objects.get(epoch=src_epoch, variant=self.f.variant)

            # 1. Count Loss via adapter
            count_loss_op = count_valued_stock(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                variant_id=self.f.variant.pk,
                counted_quantity=1,
                expected_balance_version=src_balance.version,
                operation_key=uuid.uuid4(),
                reason='Adapter lifecycle count loss',
                variance_account_id=self.loss_account.pk,
            )
            src_balance.refresh_from_db()
            src_pool.refresh_from_db()
            self.assertEqual(src_balance.on_hand, 1)
            self.assertEqual(src_pool.quantity, 1)
            d_src = epoch_detail(self.f.owner.pk, branch_id=self.f.branch.pk, epoch_id=src_epoch.pk)
            self.assertTrue(d_src['source_match'] and d_src['pool_match'] and d_src['ledger_match'])

            # 2. Reverse Count Loss via adapter
            reverse_valued_count(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                operation_id=count_loss_op.pk,
                expected_balance_version=src_balance.version,
                operation_key=uuid.uuid4(),
                reason='Reverse count loss',
            )
            src_balance.refresh_from_db()
            src_pool.refresh_from_db()
            self.assertEqual(src_balance.on_hand, 2)
            self.assertEqual(src_pool.quantity, 2)
            d_src = epoch_detail(self.f.owner.pk, branch_id=self.f.branch.pk, epoch_id=src_epoch.pk)
            self.assertTrue(d_src['source_match'] and d_src['pool_match'] and d_src['ledger_match'])

            # 3. Count Gain via adapter
            count_gain_op = count_valued_stock(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                variant_id=self.f.variant.pk,
                counted_quantity=4,
                expected_balance_version=src_balance.version,
                operation_key=uuid.uuid4(),
                reason='Adapter lifecycle count gain',
                variance_account_id=self.gain_account.pk,
                gain_value='20.00',
                gain_reason='Approved acquisition value for untracked items',
            )
            src_balance.refresh_from_db()
            src_pool.refresh_from_db()
            self.assertEqual(src_balance.on_hand, 4)
            self.assertEqual(src_pool.quantity, 4)
            self.assertEqual(src_pool.value, Decimal('40.00'))
            d_src = epoch_detail(self.f.owner.pk, branch_id=self.f.branch.pk, epoch_id=src_epoch.pk)
            self.assertTrue(d_src['source_match'] and d_src['pool_match'] and d_src['ledger_match'])

            # 4. Reverse Count Gain via adapter
            reverse_valued_count(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                operation_id=count_gain_op.pk,
                expected_balance_version=src_balance.version,
                operation_key=uuid.uuid4(),
                reason='Reverse count gain',
            )
            src_balance.refresh_from_db()
            src_pool.refresh_from_db()
            self.assertEqual(src_balance.on_hand, 2)
            self.assertEqual(src_pool.quantity, 2)
            self.assertEqual(src_pool.value, Decimal('20.00'))
            d_src = epoch_detail(self.f.owner.pk, branch_id=self.f.branch.pk, epoch_id=src_epoch.pk)
            self.assertTrue(d_src['source_match'] and d_src['pool_match'] and d_src['ledger_match'])

            # 5. Count Unchanged via adapter
            v_before = src_balance.version
            count_unchanged_op = count_valued_stock(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                variant_id=self.f.variant.pk,
                counted_quantity=2,
                expected_balance_version=src_balance.version,
                operation_key=uuid.uuid4(),
                reason='Adapter lifecycle count unchanged',
            )
            src_balance.refresh_from_db()
            src_pool.refresh_from_db()
            self.assertEqual(src_balance.version, v_before + 1)
            self.assertEqual(src_pool.balance_version, src_balance.version)
            self.assertEqual(src_pool.value, Decimal('20.00'))
            d_src = epoch_detail(self.f.owner.pk, branch_id=self.f.branch.pk, epoch_id=src_epoch.pk)
            self.assertTrue(d_src['source_match'] and d_src['pool_match'] and d_src['ledger_match'])

    def test_generic_routes_stay_strictly_fenced(self):
        """Proves that unadapted generic routes remain blocked on valued branches."""
        with tenant_context(self.f.a):
            self.transfer_h.book(value='20.00')
            src_balance = StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant)

            # Generic transfer without cost is blocked by database trigger fence
            with self.assertRaises(IntegrityError):
                post_operation(
                    self.f.owner.pk,
                    source_balance_id=src_balance.pk,
                    kind='transfer',
                    quantity=1,
                    expected_version=src_balance.version,
                    destination_id=self.transfer_h.h.destination.pk,
                    operation_key=uuid.uuid4(),
                    reason='Generic unvalued transfer attempt',
                )

            # Standalone reservation issue without cost is blocked by trigger fence
            held = reserve_valued_stock(
                self.f.owner.pk,
                branch_id=self.f.branch.pk,
                variant_id=self.f.variant.pk,
                quantity=1,
                operation_key=uuid.uuid4(),
                reason='Valued hold for fence test',
            )
            with self.assertRaises(IntegrityError):
                change_reservation(
                    self.f.owner.pk,
                    reservation_id=held.reservation_id,
                    kind='issue',
                    quantity=1,
                    expected_version=held.version,
                    operation_key=uuid.uuid4(),
                    reason='Generic issue attempt without valued context',
                )

            # Generic matrix receiving is blocked with ValidationError
            with self.assertRaises(ValidationError):
                receive_matrix(
                    self.f.owner.pk,
                    product_id=self.f.variant.product_id,
                    template_id=uuid.uuid4(),
                    branch_id=self.f.branch.pk,
                    cells=[],
                    template_version=1,
                    operation_key=uuid.uuid4(),
                    reason='Generic matrix receive attempt on valued branch',
                )


@override_settings(
    ALLOWED_HOSTS=['a.r05.test', 'b.r05.test'],
    SECURE_SSL_REDIRECT=False,
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
)
class ValuedSalesAdaptersTests(TransactionTestCase):
    def setUp(self):
        self.ret_h = return_fixtures.ValuedReturnPostingTests()
        self.ret_h.client = self.client
        self.addCleanup(self.ret_h.doCleanups)
        self.ret_h.setUp()

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def test_sales_delivery_and_return_adapters(self):
        with tenant_context(self.ret_h.f.a):
            self.ret_h.core.review.book()
            delivery = self.ret_h.core.post()
            epoch = delivery.cost_event.epoch

            d = epoch_detail(self.ret_h.f.owner.pk, branch_id=self.ret_h.f.branch.pk, epoch_id=epoch.pk)
            self.assertTrue(d['source_match'] and d['pool_match'] and d['ledger_match'])

            # Post valued return via adapter
            ret_doc = post_valued_return(
                self.ret_h.f.cashier.pk,
                delivery_id=delivery.pk,
                shift_id=self.ret_h.f.shift.pk,
                lines=[dict(position=1, quantity=1)],
                operation_key=uuid.uuid4(),
                reason='Adapter valued return',
            )
            self.assertTrue(ret_doc.sealed)
            d = epoch_detail(self.ret_h.f.owner.pk, branch_id=self.ret_h.f.branch.pk, epoch_id=epoch.pk)
            self.assertTrue(d['source_match'] and d['pool_match'] and d['ledger_match'])

            # Reverse valued return via adapter
            rev_ret_doc = reverse_valued_return(
                self.ret_h.f.cashier.pk,
                return_id=ret_doc.pk,
                shift_id=self.ret_h.f.shift.pk,
                operation_key=uuid.uuid4(),
                reason='Adapter reverse return',
            )
            self.assertTrue(rev_ret_doc.sealed)
            d = epoch_detail(self.ret_h.f.owner.pk, branch_id=self.ret_h.f.branch.pk, epoch_id=epoch.pk)
            self.assertTrue(d['source_match'] and d['pool_match'] and d['ledger_match'])

            # Reverse delivery via adapter
            rev_del = reverse_valued_delivery(
                self.ret_h.f.owner.pk,
                delivery_id=delivery.pk,
                operation_key=uuid.uuid4(),
                reason='Adapter reverse delivery',
            )
            self.assertTrue(rev_del.sealed)
            d = epoch_detail(self.ret_h.f.owner.pk, branch_id=self.ret_h.f.branch.pk, epoch_id=epoch.pk)
            self.assertTrue(d['source_match'] and d['pool_match'] and d['ledger_match'])
