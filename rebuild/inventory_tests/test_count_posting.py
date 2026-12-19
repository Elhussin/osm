import copy
import uuid
from decimal import Decimal
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import connection, transaction
from django.test import TransactionTestCase, override_settings
from django_tenants.utils import tenant_context
from access.services import assign_role
from finance.setup_services import create_account
from finance.models import Account, JournalEntry, JournalOperation
from inventory.models import CostCount, CostPool, CostValueEvent, CostValueLine, StockBalance, StockOperation, StockMovement
from inventory.count_posting import post_count_cost, reverse_count_cost
from inventory.count_cost import review_count_correction
from inventory_tests import test_issue_cost as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test', 'b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ValuedCountPostingTests(TransactionTestCase):
    def setUp(self):
        self.h = fixtures.StandaloneIssueCostReviewTests()
        self.h.client = self.client
        self.addCleanup(self.h.doCleanups)
        self.h.setUp()
        self.f = self.h.f

    def request(self, **values):
        from inventory.count_approval import request_count
        for role, branch in [('accountant', None), ('catalog_reader', None), ('branch_manager', self.f.branch.pk)]:
            assign_role(self.f.owner.pk, user_id=self.f.cashier.pk, role_code=role, branch_id=branch)
        return request_count(self.f.cashier.pk, **values)

    def post(self, actor, **values):
        request = self.request(**values)
        return post_count_cost(actor, request_id=request.pk, **values)

    def reverse(self, actor, **values):
        request = self.request(reverse=True, **values)
        return reverse_count_cost(actor, request_id=request.pk, **values)

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def _setup_accounts(self):
        loss_op = create_account(self.f.owner.pk, code='5999', name='خسائر عجز الجرد', kind='expense',
            normal_side='debit', is_group=False, operation_key=uuid.uuid4(), reason='Synthetic count loss account')
        self.loss_account = loss_op.account
        gain_op = create_account(self.f.owner.pk, code='4999', name='أرباح زيادة الجرد', kind='revenue',
            normal_side='credit', is_group=False, operation_key=uuid.uuid4(), reason='Synthetic count gain account')
        self.gain_account = gain_op.account

    def values(self, epoch, **changes):
        variant = changes.get('variant_id', self.f.variant.pk)
        pool = CostPool.objects.get(epoch=epoch, variant_id=variant)
        return dict(
            branch_id=self.f.branch.pk,
            variant_id=variant,
            counted_quantity=1,
            expected_balance_version=pool.balance.version,
            expected_pool_version=pool.version,
            operation_key=uuid.uuid4(),
            reason='Synthetic physical count execution',
            reference='REF-COUNT-01',
        ) | changes

    def test_actual_loss_posts_variance_and_reduces_pool_atomically(self):
        with tenant_context(self.f.a):
            self._setup_accounts()
            _, epoch = self.h.book()
            pool_before = CostPool.objects.select_related('balance').get(epoch=epoch, variant_id=self.f.variant.pk)
            balance_before_version = pool_before.balance.version
            self.assertEqual(pool_before.quantity, 2)
            self.assertEqual(str(pool_before.value), '17.03')

            op = self.post(self.f.owner.pk, variance_account_id=self.loss_account.pk, **self.values(epoch, counted_quantity=1))
            self.assertEqual(op.kind, 'count')

            count_obj = CostCount.objects.get(stock_operation=op)
            self.assertEqual(count_obj.kind, 'loss')
            self.assertEqual(count_obj.counted_quantity, 1)
            self.assertEqual(count_obj.quantity_delta, -1)
            self.assertEqual(str(count_obj.value_delta), '8.52')
            self.assertTrue(count_obj.sealed)

            # Cost pool
            pool_after = CostPool.objects.get(epoch=epoch, variant_id=self.f.variant.pk)
            self.assertEqual(pool_after.quantity, 1)
            self.assertEqual(str(pool_after.value), '8.51')
            self.assertEqual(pool_after.version, pool_before.version + 1)
            self.assertEqual(pool_after.balance_version, balance_before_version + 1)

            # Stock balance
            balance = StockBalance.objects.get(branch_id=self.f.branch.pk, variant_id=self.f.variant.pk)
            self.assertEqual(balance.on_hand, 1)
            self.assertEqual(balance.version, balance_before_version + 1)

            # Value event & line
            event = CostValueEvent.objects.get(cost_count=count_obj)
            self.assertTrue(event.sealed)
            line = CostValueLine.objects.get(event=event)
            self.assertEqual(line.before_quantity, 2)
            self.assertEqual(line.after_quantity, 1)
            self.assertEqual(str(line.before_value), '17.03')
            self.assertEqual(str(line.after_value), '8.51')

            # Journal entry
            je = JournalEntry.objects.get(cost_count=count_obj)
            self.assertEqual(je.total_debit, Decimal('8.52'))
            self.assertEqual(je.total_credit, Decimal('8.52'))
            lines = list(je.lines.order_by('position'))
            self.assertEqual(len(lines), 2)
            self.assertEqual(lines[0].account_id, self.loss_account.pk)
            self.assertEqual(lines[0].debit, Decimal('8.52'))
            self.assertEqual(lines[1].account_id, epoch.opening.setup.inventory_asset.pk)
            self.assertEqual(lines[1].credit, Decimal('8.52'))

            # Journal operation
            self.assertTrue(JournalOperation.objects.filter(entry=je, kind='count_cost_posted').exists())

    def test_actual_gain_posts_inventory_with_explicit_acquisition_value(self):
        with tenant_context(self.f.a):
            self._setup_accounts()
            _, epoch = self.h.book()
            pool_before = CostPool.objects.get(epoch=epoch, variant_id=self.f.variant.pk)

            op = self.post(self.f.owner.pk, variance_account_id=self.gain_account.pk,
                gain_value='10.00', gain_reason='Found two untracked units in stockroom',
                **self.values(epoch, counted_quantity=4))

            count_obj = CostCount.objects.get(stock_operation=op)
            self.assertEqual(count_obj.kind, 'gain')
            self.assertEqual(count_obj.counted_quantity, 4)
            self.assertEqual(count_obj.quantity_delta, 2)
            self.assertEqual(str(count_obj.value_delta), '10.00')

            pool_after = CostPool.objects.get(epoch=epoch, variant_id=self.f.variant.pk)
            self.assertEqual(pool_after.quantity, 4)
            self.assertEqual(str(pool_after.value), '27.03')

            # Journal
            je = JournalEntry.objects.get(cost_count=count_obj)
            self.assertEqual(je.total_debit, Decimal('10.00'))
            lines = list(je.lines.order_by('position'))
            self.assertEqual(lines[0].account_id, epoch.opening.setup.inventory_asset.pk)
            self.assertEqual(lines[0].debit, Decimal('10.00'))
            self.assertEqual(lines[1].account_id, self.gain_account.pk)
            self.assertEqual(lines[1].credit, Decimal('10.00'))

    def test_zero_gain_explained_has_no_journal_entry(self):
        with tenant_context(self.f.a):
            self._setup_accounts()
            _, epoch = self.h.book()

            op = self.post(self.f.owner.pk, variance_account_id=self.gain_account.pk,
                gain_value='0.00', gain_reason='Approved sample zero acquisition',
                **self.values(epoch, counted_quantity=3))

            count_obj = CostCount.objects.get(stock_operation=op)
            self.assertEqual(count_obj.kind, 'gain')
            self.assertEqual(count_obj.value_delta, Decimal('0.00'))
            self.assertFalse(JournalEntry.objects.filter(cost_count=count_obj).exists())

            pool_after = CostPool.objects.get(epoch=epoch, variant_id=self.f.variant.pk)
            self.assertEqual(pool_after.quantity, 3)
            self.assertEqual(str(pool_after.value), '17.03')

    def test_unchanged_count_has_no_journal_or_pool_value_change(self):
        with tenant_context(self.f.a):
            _, epoch = self.h.book()
            pool_before = CostPool.objects.get(epoch=epoch, variant_id=self.f.variant.pk)

            op = self.post(self.f.owner.pk, **self.values(epoch, counted_quantity=2))
            count_obj = CostCount.objects.get(stock_operation=op)
            self.assertEqual(count_obj.kind, 'unchanged')
            self.assertEqual(count_obj.quantity_delta, 0)
            self.assertEqual(count_obj.value_delta, Decimal('0.00'))
            self.assertIsNone(count_obj.variance_account)
            self.assertFalse(CostValueEvent.objects.filter(cost_count=count_obj).exists())
            self.assertFalse(JournalEntry.objects.filter(cost_count=count_obj).exists())

            pool_after = CostPool.objects.get(epoch=epoch, variant_id=self.f.variant.pk)
            self.assertEqual(pool_after.quantity, 2)
            self.assertEqual(pool_after.value, pool_before.value)
            self.assertEqual(pool_after.version, pool_before.version)
            self.assertEqual(pool_after.balance_version, pool_before.balance_version + 1)

    def test_replay_idempotency_same_key_returns_same_result(self):
        with tenant_context(self.f.a):
            self._setup_accounts()
            _, epoch = self.h.book()
            key = uuid.uuid4()

            values = self.values(epoch, counted_quantity=1, operation_key=key)
            op1 = self.post(self.f.owner.pk, variance_account_id=self.loss_account.pk, **values)
            op2 = self.post(self.f.owner.pk, variance_account_id=self.loss_account.pk, **values)
            self.assertEqual(op1.pk, op2.pk)
            self.assertEqual(CostCount.objects.filter(operation_key=key).count(), 1)
            self.assertEqual(JournalEntry.objects.filter(cost_count__operation_key=key).count(), 1)

    def test_same_key_different_payload_fails_closed(self):
        with tenant_context(self.f.a):
            self._setup_accounts()
            _, epoch = self.h.book()
            key = uuid.uuid4()

            self.post(self.f.owner.pk, variance_account_id=self.loss_account.pk,
                **self.values(epoch, counted_quantity=1, operation_key=key))
            with self.assertRaises(ValidationError):
                self.post(self.f.owner.pk, variance_account_id=self.loss_account.pk,
                    **self.values(epoch, counted_quantity=0, operation_key=key))

    def test_stale_balance_or_pool_version_rejected_before_write(self):
        with tenant_context(self.f.a):
            self._setup_accounts()
            _, epoch = self.h.book()

            with self.assertRaises(ValidationError):
                self.post(self.f.owner.pk, variance_account_id=self.loss_account.pk,
                    **self.values(epoch, counted_quantity=1, expected_balance_version=99))
            with self.assertRaises(ValidationError):
                self.post(self.f.owner.pk, variance_account_id=self.loss_account.pk,
                    **self.values(epoch, counted_quantity=1, expected_pool_version=99))

    def test_correction_reversal_restores_saved_cost_and_reverses_journal(self):
        with tenant_context(self.f.a):
            self._setup_accounts()
            _, epoch = self.h.book()

            op = self.post(self.f.owner.pk, variance_account_id=self.loss_account.pk,
                **self.values(epoch, counted_quantity=1))
            bal_after = StockBalance.objects.get(branch_id=self.f.branch.pk, variant_id=self.f.variant.pk)
            pool_after = CostPool.objects.get(epoch=epoch, variant_id=self.f.variant.pk)
            rev_op = self.reverse(self.f.owner.pk, branch_id=self.f.branch.pk, operation_id=op.pk,
                expected_balance_version=bal_after.version, expected_pool_version=pool_after.version, operation_key=uuid.uuid4(),
                reason='Synthetic count correction')
            self.assertEqual(rev_op.kind, 'reversal')
            correction = CostCount.objects.get(stock_operation=rev_op)
            self.assertEqual(correction.snapshot['quantity_before'], 1)
            self.assertEqual(correction.snapshot['counted_quantity'], 2)
            self.assertEqual(correction.day.isoformat(), correction.snapshot['day'])

            # Pool restored to original
            pool = CostPool.objects.get(epoch=epoch, variant_id=self.f.variant.pk)
            self.assertEqual(pool.quantity, 2)
            self.assertEqual(str(pool.value), '17.03')

            # Review correction returns true can_reverse
            rev_review = review_count_correction(self.f.owner.pk, branch_id=self.f.branch.pk, operation_id=op.pk)
            self.assertTrue(rev_review['can_reverse'])

            # Cannot reverse twice
            with self.assertRaises(ValidationError):
                self.reverse(self.f.owner.pk, branch_id=self.f.branch.pk, operation_id=op.pk,
                    expected_balance_version=bal_after.version + 1, expected_pool_version=pool_after.version + 1, operation_key=uuid.uuid4(),
                    reason='Second reverse attempt')

    def test_cannot_reverse_after_intervening_movement(self):
        with tenant_context(self.f.a):
            self._setup_accounts()
            _, epoch = self.h.book()

            op = self.post(self.f.owner.pk, variance_account_id=self.loss_account.pk,
                **self.values(epoch, counted_quantity=1))
            bal_after = StockBalance.objects.get(branch_id=self.f.branch.pk, variant_id=self.f.variant.pk)
            pool_after = CostPool.objects.get(epoch=epoch, variant_id=self.f.variant.pk)

            with self.assertRaises(ValidationError):
                self.reverse(self.f.owner.pk, branch_id=self.f.branch.pk, operation_id=op.pk,
                    expected_balance_version=bal_after.version - 1, expected_pool_version=pool_after.version, operation_key=uuid.uuid4(),
                    reason='Intervening movement should block reverse')

    def test_old_unvalued_count_cannot_be_reversed_with_saved_cost(self):
        from inventory.operations import post_operation
        with tenant_context(self.f.a):
            # Create a raw unvalued StockOperation
            balance = StockBalance.objects.get(branch_id=self.f.branch.pk, variant_id=self.f.variant.pk)
            from inventory.physical_count_approval import request_physical_count
            for role, branch in [('catalog_reader', None), ('branch_manager', self.f.branch.pk)]:
                assign_role(self.f.owner.pk, user_id=self.f.cashier.pk, role_code=role, branch_id=branch)
            values = dict(source_balance_id=balance.pk, quantity=1, expected_version=balance.version,
                          operation_key=uuid.uuid4(), reason='Raw unvalued count without cost epoch')
            request = request_physical_count(self.f.cashier.pk, **values)
            raw_op = post_operation(self.f.owner.pk, kind='count', request_id=request.pk, **values)
            with self.assertRaisesMessage(ValidationError, 'الجرد السابق بلا مصدر تكلفة جرد محفوظ'):
                review_count_correction(self.f.owner.pk, branch_id=self.f.branch.pk, operation_id=raw_op.pk)
            with self.assertRaisesMessage(ValidationError, 'الجرد السابق بلا مصدر تكلفة جرد محفوظ'):
                self.reverse(self.f.owner.pk, branch_id=self.f.branch.pk, operation_id=raw_op.pk,
                    expected_balance_version=balance.version + 1, expected_pool_version=1,
                    operation_key=uuid.uuid4(), reason='Reversing unvalued count fails')

    def test_invalid_variance_account_rejected(self):
        with tenant_context(self.f.a):
            self._setup_accounts()
            _, epoch = self.h.book()

            # Loss requires expense account; using revenue account fails
            with self.assertRaises(ValidationError):
                self.post(self.f.owner.pk, variance_account_id=self.gain_account.pk,
                    **self.values(epoch, counted_quantity=1))

            # Gain requires revenue account; using expense account fails
            with self.assertRaises(ValidationError):
                self.post(self.f.owner.pk, variance_account_id=self.loss_account.pk,
                    gain_value='5.00', gain_reason='Gain', **self.values(epoch, counted_quantity=3))

    def test_sealed_count_is_immutable_against_direct_sql_update(self):
        with tenant_context(self.f.a):
            self._setup_accounts()
            _, epoch = self.h.book()
            op = self.post(self.f.owner.pk, variance_account_id=self.loss_account.pk,
                **self.values(epoch, counted_quantity=1))
            count_obj = CostCount.objects.get(stock_operation=op)

            with self.assertRaises(Exception):
                with connection.cursor() as c:
                    c.execute('UPDATE inventory_costcount SET counted_quantity=999 WHERE id=%s', [count_obj.pk])
