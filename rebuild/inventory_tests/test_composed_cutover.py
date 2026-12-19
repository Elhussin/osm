"""Real public-service composition; synthetic PostgreSQL only (ADR0104/0105)."""
import uuid
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django_tenants.utils import tenant_context

from access.models import AuditEvent
from access.services import assign_role, create_branch
from finance.models import JournalEntry
from finance.setup_services import create_account
from inventory.cost_book import epoch_detail
from inventory.count_approval import approve_count, request_count
from inventory.models import CostPool, CostValueEvent, StockBalance, StockMovement, StockOperation
from inventory.operations import post_operation
from inventory.receiving import receive_stock
from inventory.reservations import change_reservation, reserve_stock
from purchasing.posting import post_combined_purchase, reverse_combined_purchase
from purchasing.services import save_draft
from purchasing_tests import test_posting as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test', 'b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ComposedCutoverTests(TransactionTestCase):
    def setUp(self):
        self.h = fixtures.CombinedPurchasePostingTests()
        self.h.client = self.client
        self.addCleanup(self.h.doCleanups)
        self.h.setUp()
        self.f = self.h.f

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def state(self):
        return (
            list(StockBalance.objects.order_by('pk').values_list('pk', 'on_hand', 'reserved', 'version')),
            list(CostPool.objects.order_by('pk').values_list('pk', 'quantity', 'value', 'reserved', 'version')),
            StockMovement.objects.count(), StockOperation.objects.count(),
            CostValueEvent.objects.count(), JournalEntry.objects.count(), AuditEvent.objects.count(),
        )

    def reconcile(self, quantity, value):
        pool = CostPool.objects.get(epoch=self.h.epoch, variant=self.f.variant)
        balance = StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant)
        self.assertEqual((pool.quantity, pool.value, pool.reserved), (quantity, Decimal(value), 0))
        self.assertEqual((balance.on_hand, balance.reserved), (quantity, 0))
        detail = epoch_detail(self.f.owner.pk, branch_id=self.f.branch.pk, epoch_id=self.h.epoch.pk)
        self.assertTrue(all(detail[k] for k in ('source_match', 'pool_match', 'ledger_match')))
        for entry in JournalEntry.objects.all():
            self.assertEqual(entry.total_debit, entry.total_credit)

    def purchase(self):
        draft = save_draft(self.f.owner.pk, **self.h.draft_values())
        args = dict(branch_id=self.f.branch.pk, draft_id=draft.draft_id, expected_version=draft.version,
                    operation_key=uuid.uuid4(), reason='Synthetic composed purchase')
        return post_combined_purchase(self.f.owner.pk, **args), args

    def test_purchase_issue_independent_count_and_saved_corrections(self):
        with tenant_context(self.f.a):
            invoice, purchase_args = self.purchase()
            self.reconcile(7, '77.50')
            held = reserve_stock(self.f.owner.pk, branch_id=self.f.branch.pk, variant_id=self.f.variant.pk,
                                 quantity=2, operation_key=uuid.uuid4(), reason='Synthetic composed hold')
            issue_args = dict(reservation_id=held.reservation_id, kind='issue', quantity=2,
                              expected_version=held.version, operation_key=uuid.uuid4(), reason='Synthetic composed issue')
            issued = change_reservation(self.f.owner.pk, **issue_args)
            self.reconcile(5, '55.36')
            loss = create_account(self.f.owner.pk, code='5997', name='Synthetic composed loss', kind='expense',
                                  normal_side='debit', is_group=False, operation_key=uuid.uuid4(),
                                  reason='Synthetic loss account').account
            for role, branch in [('accountant', None), ('catalog_reader', None), ('branch_manager', self.f.branch.pk)]:
                assign_role(self.f.owner.pk, user_id=self.f.cashier.pk, role_code=role, branch_id=branch)
            balance = StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant)
            pool = CostPool.objects.get(epoch=self.h.epoch, variant=self.f.variant)
            request = request_count(self.f.cashier.pk, branch_id=self.f.branch.pk, variant_id=self.f.variant.pk,
                                    counted_quantity=4, expected_balance_version=balance.version,
                                    expected_pool_version=pool.version, variance_account_id=loss.pk,
                                    operation_key=uuid.uuid4(), reason='Synthetic composed count')
            before = self.state()
            with self.assertRaises((PermissionDenied, ValidationError)):
                approve_count(self.f.cashier.pk, request_id=request.pk)
            self.assertEqual(before, self.state())
            count = approve_count(self.f.owner.pk, request_id=request.pk)
            self.assertNotEqual(count.created_by_id, request.created_by_id)
            self.reconcile(4, '44.29')
            balance.refresh_from_db(); pool.refresh_from_db()
            correction = request_count(self.f.cashier.pk, reverse=True, branch_id=self.f.branch.pk,
                                       operation_id=count.pk, expected_balance_version=balance.version,
                                       expected_pool_version=pool.version, operation_key=uuid.uuid4(),
                                       reason='Synthetic composed count correction')
            approve_count(self.f.owner.pk, request_id=correction.pk)
            self.reconcile(5, '55.36')
            change_reservation(self.f.owner.pk, reservation_id=held.reservation_id, kind='reverse_issue',
                               issue_id=issued.pk, expected_version=issued.version, operation_key=uuid.uuid4(),
                               reason='Synthetic composed saved issue correction')
            self.reconcile(7, '77.50')
            reverse_combined_purchase(self.f.owner.pk, branch_id=self.f.branch.pk, purchase_id=invoice.pk,
                                      operation_key=uuid.uuid4(), reason='Synthetic composed purchase correction')
            self.reconcile(2, '20.00')
            for variant in (self.h.cl_variant, self.h.dev_variant):
                tracked = CostPool.objects.get(epoch=self.h.epoch, variant=variant)
                self.assertEqual((tracked.quantity, tracked.value), (0, Decimal('0.00')))
            before = self.state()
            self.assertEqual(post_combined_purchase(self.f.owner.pk, **purchase_args).pk, invoice.pk)
            self.assertEqual(change_reservation(self.f.owner.pk, **issue_args).pk, issued.pk)
            self.assertEqual(approve_count(self.f.owner.pk, request_id=request.pk).pk, count.pk)
            self.assertEqual(before, self.state())

    def test_unvalued_operations_and_both_mixed_transfer_directions_preserve_books(self):
        with tenant_context(self.f.a):
            self.purchase()
            other = create_branch(self.f.owner.pk, code='COMPOSED-UNVALUED', name='Synthetic unvalued branch')
            receive_stock(self.f.owner.pk, branch_id=other.pk, variant_id=self.f.variant.pk, quantity=3,
                          operation_key=uuid.uuid4(), reason='Synthetic physical-only receipt')
            financial_before = (CostValueEvent.objects.count(), JournalEntry.objects.count())
            held = reserve_stock(self.f.owner.pk, branch_id=other.pk, variant_id=self.f.variant.pk, quantity=1,
                                 operation_key=uuid.uuid4(), reason='Synthetic physical-only hold')
            issued = change_reservation(self.f.owner.pk, reservation_id=held.reservation_id, kind='issue', quantity=1,
                                        expected_version=held.version, operation_key=uuid.uuid4(),
                                        reason='Synthetic physical-only issue')
            for source, destination in ((self.f.branch, other), (other, self.f.branch)):
                src = StockBalance.objects.get(branch=source, variant=self.f.variant)
                dst = StockBalance.objects.get(branch=destination, variant=self.f.variant)
                before = self.state()
                with self.assertRaises(ValidationError):
                    post_operation(self.f.owner.pk, source_balance_id=src.pk, destination_id=destination.pk,
                                   kind='transfer', quantity=1, expected_version=src.version,
                                   expected_destination_version=dst.version, operation_key=uuid.uuid4(),
                                   reason='Synthetic forbidden mixed transfer')
                self.assertEqual(before, self.state())
            change_reservation(self.f.owner.pk, reservation_id=held.reservation_id, kind='reverse_issue',
                               issue_id=issued.pk, expected_version=issued.version, operation_key=uuid.uuid4(),
                               reason='Synthetic physical-only correction')
            self.assertEqual((CostValueEvent.objects.count(), JournalEntry.objects.count()), financial_before)
            self.assertFalse(CostPool.objects.filter(epoch__opening__branch=other).exists())
            self.assertEqual(StockBalance.objects.get(branch=other, variant=self.f.variant).on_hand, 3)
            self.reconcile(7, '77.50')
