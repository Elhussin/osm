"""Synthetic PostgreSQL regressions. No provider operations or release evidence."""
import uuid

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django_tenants.utils import tenant_context

from access.services import revoke_branch_access
from catalog.services import update_variant
from inventory.models import StockBalance
from sales.models import OrderHold
from sales.reconciliation import shift_reconciliation
from sales.shifts import expected_cash
from wholesale.positions import invoice_position
from wholesale_tests import test_cycle
from . import test_orders, test_returns


@override_settings(
    ALLOWED_HOSTS=["a.r05.test", "b.r05.test"], SECURE_SSL_REDIRECT=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class LensetrackRegressionTests(TransactionTestCase):
    def fixture(self, case):
        self.assertEqual(connection.vendor, "postgresql")
        core = case()
        core.client = self.client
        self.addCleanup(core.doCleanups)
        core.setUp()
        return core

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def test_lt01_release_one_hold_after_rejected_third_order(self):
        f = self.fixture(test_orders.CashOrderTests)
        with tenant_context(f.a):
            first, second, third = [f.save().order for _ in range(3)]
            f.action(first)
            f.action(second)
            with self.assertRaises(ValidationError):
                f.action(third)
            balance = StockBalance.objects.get()
            self.assertEqual((balance.on_hand, balance.reserved, balance.available), (2, 2, 0))
            f.action(first, "cancel")
            balance.refresh_from_db()
            self.assertEqual(balance.available, 1)
            f.action(third)
            balance.refresh_from_db()
            self.assertEqual((balance.on_hand, balance.reserved, balance.available), (2, 2, 0))

    def test_lt02_price_changes_cannot_reuse_stale_draft(self):
        f = self.fixture(test_orders.CashOrderTests)
        with tenant_context(f.a):
            order = f.save().order
            for version, price in enumerate(("200", "150"), start=1):
                update_variant(f.owner.pk, variant_id=f.variant.pk, expected_version=version,
                               base_price=price, active=True)
                with self.assertRaises(ValidationError):
                    f.action(order)
                self.assertFalse(OrderHold.objects.exists())
                self.assertEqual(StockBalance.objects.get().reserved, 0)
            self.assertEqual(order.revisions.get(version=1).quote.payload["sources"][0]
                             ["catalog"]["unit_price"], "100.00")

    def test_lt03_lt11_replay_after_revocation_and_cross_tenant_denial(self):
        f = self.fixture(test_returns.SaleReturnTests)
        with tenant_context(f.f.a):
            key = uuid.uuid4()
            f.post(operation_key=key)
            revoke_branch_access(f.f.owner.pk, user_id=f.f.cashier.pk, branch_id=f.f.branch.pk)
            before = f.counts()
            with self.assertRaises(PermissionDenied):
                f.post(operation_key=key)
            self.assertEqual(f.counts(), before)
        with tenant_context(f.f.b):
            with self.assertRaises(PermissionDenied):
                f.post(operation_key=key)
        with tenant_context(f.f.a):
            self.assertEqual(f.counts(), before)

    def test_lt05_full_return_cannot_be_refunded_or_dispatched_again(self):
        f = self.fixture(test_returns.SaleReturnTests)
        with tenant_context(f.f.a):
            key = uuid.uuid4()
            document = f.post(operation_key=key)
            before = f.counts()
            self.assertEqual(f.post(operation_key=key).pk, document.pk)
            with self.assertRaises(ValidationError):
                f.post()
            with self.assertRaises(ValidationError):
                f.core.deliver()
            self.assertEqual(f.counts(), before)
            report = shift_reconciliation(f.f.owner.pk, shift_id=f.f.shift.pk)
            self.assertTrue(report["ledger"]["matched"])
            self.assertEqual((report["received"], report["returned"], expected_cash(f.f.shift)),
                             (115, 115, 100))
            self.assertEqual(StockBalance.objects.get().on_hand, 2)

    def test_lt04_lt07_lt08_uncollected_credit_return_reconciles_each_leg(self):
        f = self.fixture(test_cycle.CommercialCycleTests)
        with tenant_context(f.f.a):
            order = f.draft()
            f.commit(order)
            invoice = f.invoice(order)
            a = f.send(invoice)
            b = f.send(invoice, remaining=1)
            f.check_book(3, "30")
            first = f.returned(a)
            self.assertEqual(invoice_position(invoice)["outstanding"], invoice.payable-first.credit)
            f.check_book(4, "40")
            last = f.returned(b)
            self.assertEqual(first.credit + last.credit, invoice.payable)
            f.check_book(5, "50")
            pos = invoice_position(invoice)
            self.assertEqual((pos["outstanding"], pos["customer_credit"], f.used()), (0, 0, 0))
            self.assertFalse(test_cycle.TradeCollection.objects.exists())
            self.assertFalse(test_cycle.TradeRefund.objects.exists())
            self.assertFalse(test_cycle.CashShift.objects.exists())
