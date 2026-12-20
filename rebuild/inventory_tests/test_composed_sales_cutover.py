"""Public purchase/sales composition across actual PostgreSQL cost epochs."""
import uuid
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context

from access.models import RoleAssignment
from access.services import assign_role, revoke_role
from finance.models import JournalEntry
from inventory.cost_book import epoch_detail, seed_epoch
from inventory.models import CostPool, CostValueEvent, StockBalance
from inventory.opening_posting import post_opening, reverse_opening
from inventory.opening_review import opening_snapshot
from inventory_tests import test_return_posting as return_fixtures
from purchasing.posting import post_combined_purchase, reverse_combined_purchase
from purchasing.services import save_draft
from purchasing_tests.test_posting import purchase_line
from sales.deliveries import deliver_sale, reverse_delivery
from sales.returns import post_sale_return, reverse_sale_return
from sales.shifts import expected_cash
from suppliers.services import save_supplier


@override_settings(ALLOWED_HOSTS=['a.r05.test', 'b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ComposedSalesCutoverTests(TransactionTestCase):
    def setUp(self):
        self.h = return_fixtures.ValuedReturnPostingTests()
        self.h.client = self.client
        self.addCleanup(self.h.doCleanups)
        self.h.setUp()
        self.f, self.sale = self.h.f, self.h.sale

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def state(self):
        return self.h.states(), expected_cash(self.f.shift)

    def reconcile(self, epoch, quantity, value, reserved=0):
        pool = CostPool.objects.get(epoch=epoch, variant=self.f.variant)
        balance = StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant)
        self.assertEqual((pool.quantity, pool.value, pool.reserved), (quantity, Decimal(value), reserved))
        self.assertEqual((balance.on_hand, balance.reserved), (quantity, reserved))
        detail = self.book_detail(epoch)
        for entry in JournalEntry.objects.all():
            self.assertEqual(entry.total_debit, entry.total_credit)
        return detail

    def book_detail(self, epoch):
        detail = epoch_detail(self.f.owner.pk, branch_id=self.f.branch.pk, epoch_id=epoch.pk)
        self.assertTrue(all(detail[k] for k in ('source_match', 'pool_match', 'ledger_match')))
        return detail

    def purchase(self, supplier, quantity, unit_cost, reference):
        draft = save_draft(self.f.owner.pk, branch_id=self.f.branch.pk, supplier_id=supplier.pk,
            expected_version=0, reference=reference, invoice_on=timezone.localdate(), due_on=timezone.localdate(),
            lines=[purchase_line(self.f.variant.pk, quantity=quantity, unit_cost=unit_cost,
                tax_amount=format(Decimal(unit_cost) * quantity * Decimal('0.15'), '.2f'), vat_basis='cost')],
            operation_key=uuid.uuid4(), reason='Synthetic composed sale purchase draft')
        args = dict(branch_id=self.f.branch.pk, draft_id=draft.draft_id, expected_version=draft.version,
                    operation_key=uuid.uuid4(), reason='Synthetic composed sale purchase')
        return post_combined_purchase(self.f.owner.pk, **args), args

    def new_epoch(self, value):
        snapshot = opening_snapshot(self.f.owner.pk, branch_id=self.f.branch.pk, effective_on=timezone.localdate())
        opening = post_opening(self.f.owner.pk, branch_id=self.f.branch.pk, effective_on=timezone.localdate(),
            snapshot=snapshot, values=[dict(variant_id=row['variant_id'], value=value, zero_reason='')
                                      for row in snapshot['lines']],
            operation_key=uuid.uuid4(), reason='Synthetic new forward epoch opening')
        return seed_epoch(self.f.owner.pk, branch_id=self.f.branch.pk, opening_id=opening.pk,
                          operation_key=uuid.uuid4(), reason='Synthetic new forward epoch')

    def retire(self, opening):
        reverse_opening(self.f.owner.pk, branch_id=self.f.branch.pk, opening_id=opening.pk,
                        effective_on=timezone.localdate(), operation_key=uuid.uuid4(),
                        reason='Synthetic composed epoch retirement')

    def test_purchase_paid_sale_changed_average_refund_corrections_and_new_epoch_replay(self):
        with tenant_context(self.f.a):
            opening, epoch = self.h.core.review.book(value='20.00')  # real local cash settlement
            supplier = save_supplier(self.f.owner.pk, code='COMPOSED-SALE', expected_version=0,
                data=dict(name='Synthetic sale-cycle supplier', phone='', email='', address='', tax_reference='', active=True),
                operation_key=uuid.uuid4(), reason='Synthetic composed supplier').supplier
            first, first_args = self.purchase(supplier, 3, '20.000000', 'COMPOSED-SALE-1')
            self.reconcile(epoch, 5, '89.00', reserved=1)
            delivery_args = dict(invoice_id=self.sale.invoice.pk, lines=[dict(position=1, quantity=1)],
                                 operation_key=uuid.uuid4(), reason='Synthetic composed paid delivery')
            delivery = deliver_sale(self.f.cashier.pk, **delivery_args)
            self.reconcile(epoch, 4, '71.20')
            self.assertEqual(delivery.lines.get().cost_allocation.value, Decimal('17.80'))
            second, _ = self.purchase(supplier, 1, '40.000000', 'COMPOSED-SALE-2')
            self.reconcile(epoch, 5, '117.20')  # current average23.44 differs from saved17.80
            return_args = dict(delivery_id=delivery.pk, shift_id=self.f.shift.pk,
                               lines=[dict(position=1, quantity=1)], operation_key=uuid.uuid4(),
                               reason='Synthetic composed refund and saved-cost return')
            returned = post_sale_return(self.f.cashier.pk, **return_args)
            self.assertEqual(returned.lines.get().cost_allocation.value, Decimal('17.80'))
            self.assertEqual(expected_cash(self.f.shift), Decimal('100.00'))
            self.reconcile(epoch, 6, '135.00')
            before = self.state()
            with self.assertRaises(ValidationError):
                reverse_delivery(self.f.owner.pk, delivery_id=delivery.pk, operation_key=uuid.uuid4(),
                                 reason='Cannot correct delivery before active return')
            self.assertEqual(before, self.state())
            inverse_return_args = dict(return_id=returned.pk, shift_id=self.f.shift.pk,
                                       operation_key=uuid.uuid4(), reason='Synthetic composed return correction')
            inverse_return = reverse_sale_return(self.f.cashier.pk, **inverse_return_args)
            self.assertEqual(expected_cash(self.f.shift), Decimal('215.00'))
            self.reconcile(epoch, 5, '117.20')
            inverse_delivery_args = dict(delivery_id=delivery.pk, operation_key=uuid.uuid4(),
                                         reason='Synthetic composed delivery correction')
            manager = RoleAssignment.objects.get(user=self.f.cashier, role_id='branch_manager',
                                                 branch=self.f.branch, active=True)
            revoke_role(self.f.owner.pk, assignment_id=manager.pk)
            before = self.state()
            with self.assertRaises(PermissionDenied):
                reverse_delivery(self.f.cashier.pk, **inverse_delivery_args)
            self.assertEqual(before, self.state())
            assign_role(self.f.owner.pk, user_id=self.f.cashier.pk, role_code='branch_manager',
                        branch_id=self.f.branch.pk)
            inverse_delivery = reverse_delivery(self.f.owner.pk, **inverse_delivery_args)
            self.reconcile(epoch, 6, '135.00')
            for document, quantity, value in ((second, 5, '89.00'), (first, 2, '20.00')):
                reverse_combined_purchase(self.f.owner.pk, branch_id=self.f.branch.pk, purchase_id=document.pk,
                                          operation_key=uuid.uuid4(), reason='Synthetic composed supplier correction')
                self.reconcile(epoch, quantity, value)
            self.retire(opening)
            self.assertFalse(self.book_detail(epoch)['active'])
            archived = list(CostPool.objects.filter(epoch=epoch).values())
            fresh = self.new_epoch('30.00')
            self.reconcile(fresh, 2, '30.00')
            before = self.state()
            for call, actor, args, expected in (
                (post_combined_purchase, self.f.owner.pk, first_args, first),
                (deliver_sale, self.f.cashier.pk, delivery_args, delivery),
                (post_sale_return, self.f.cashier.pk, return_args, returned),
                (reverse_sale_return, self.f.cashier.pk, inverse_return_args, inverse_return),
                (reverse_delivery, self.f.owner.pk, inverse_delivery_args, inverse_delivery),
            ):
                self.assertEqual(call(actor, **args).pk, expected.pk)
            self.assertEqual(before, self.state())
            self.assertEqual(archived, list(CostPool.objects.filter(epoch=epoch).values()))
            self.assertFalse(self.book_detail(epoch)['active'])
            self.reconcile(fresh, 2, '30.00')

    def test_old_unvalued_sale_history_replay_and_corrections_across_epoch_boundary(self):
        with tenant_context(self.f.a):
            self.sale.pay()
            delivery_args = dict(invoice_id=self.sale.invoice.pk, lines=[dict(position=1, quantity=1)],
                                 operation_key=uuid.uuid4(), reason='Synthetic historical unvalued delivery')
            delivery = deliver_sale(self.f.cashier.pk, **delivery_args)
            return_args = dict(delivery_id=delivery.pk, shift_id=self.f.shift.pk,
                               lines=[dict(position=1, quantity=1)], operation_key=uuid.uuid4(),
                               reason='Synthetic historical unvalued refund')
            returned = post_sale_return(self.f.cashier.pk, **return_args)
            self.assertEqual(expected_cash(self.f.shift), Decimal('100.00'))
            opening, epoch = self.h.core.review.book(paid=False, value='20.00')
            self.reconcile(epoch, 2, '20.00')
            correction_args = dict(return_id=returned.pk, shift_id=self.f.shift.pk, operation_key=uuid.uuid4(),
                                   reason='Synthetic old return correction')
            before = self.state()
            self.assertEqual(deliver_sale(self.f.cashier.pk, **delivery_args).pk, delivery.pk)
            self.assertEqual(post_sale_return(self.f.cashier.pk, **return_args).pk, returned.pk)
            for call, actor, args in (
                (reverse_sale_return, self.f.cashier.pk, correction_args),
                (reverse_delivery, self.f.owner.pk, dict(delivery_id=delivery.pk, operation_key=uuid.uuid4(),
                                                       reason='Synthetic forbidden old delivery correction')),
            ):
                with self.assertRaises(ValidationError):
                    call(actor, **args)
            self.assertEqual(before, self.state())
            self.retire(opening)
            correction = reverse_sale_return(self.f.cashier.pk, **correction_args)
            self.assertEqual(expected_cash(self.f.shift), Decimal('215.00'))
            reverse_delivery(self.f.owner.pk, delivery_id=delivery.pk, operation_key=uuid.uuid4(),
                             reason='Synthetic old physical delivery correction after retirement')
            self.assertFalse(CostValueEvent.objects.filter(sale_return__in=[returned, correction]).exists())
            self.assertFalse(CostValueEvent.objects.filter(delivery=delivery).exists())
            self.assertFalse(self.book_detail(epoch)['active'])
            fresh = self.new_epoch('30.00')
            before = self.state()
            self.assertEqual(reverse_sale_return(self.f.cashier.pk, **correction_args).pk, correction.pk)
            self.assertEqual(post_sale_return(self.f.cashier.pk, **return_args).pk, returned.pk)
            self.assertEqual(before, self.state())
            self.reconcile(fresh, 2, '30.00')
            self.assertFalse(self.book_detail(epoch)['active'])
