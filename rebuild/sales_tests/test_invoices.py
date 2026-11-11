import uuid
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from psycopg import sql
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction, IntegrityError, ProgrammingError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings, Client
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.services import revoke_role, assign_role, revoke_branch_access
from access.models import RoleAssignment
from clinical.models import CustomerBranchAccess
from directory.db_roles import grant_tenant_runtime
from finance.models import JournalEntry, JournalLine, JournalOperation, JournalCounter
from finance.journals import reverse_journal, save_journal_draft, act_on_journal_draft
from finance.setup_services import change_period, create_period, change_account
from inventory.models import StockBalance, StockMovement
from sales.models import Invoice, InvoiceCounter, InvoiceReversal, SaleOrder
from sales.invoices import post_invoice, reverse_invoice_posting, invoices_for
from sales.documents import prepare_invoice_document
from sales_tests import test_billing as fixtures


@override_settings(ALLOWED_HOSTS=["a.r05.test", "b.r05.test"], SECURE_SSL_REDIRECT=False, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class InvoiceCoreTests(TransactionTestCase):
    login = fixtures.BillingPreparationTests.login
    get = fixtures.BillingPreparationTests.get
    post = fixtures.BillingPreparationTests.post
    profile = fixtures.BillingPreparationTests.profile
    revision = fixtures.BillingPreparationTests.revision
    quote = fixtures.BillingPreparationTests.quote
    save = fixtures.BillingPreparationTests.save
    action = fixtures.BillingPreparationTests.action
    parallel = fixtures.BillingPreparationTests.parallel
    setup_values = fixtures.BillingPreparationTests.setup_values
    mapping = fixtures.BillingPreparationTests.mapping
    confirmed = fixtures.BillingPreparationTests.confirmed

    def setUp(self):
        fixtures.BillingPreparationTests.setUp(self)
        with tenant_context(self.a):
            self.mapping()
            self.order = self.confirmed()
            self.document = self.prepare_document(self.order)

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def values(self, **changes):
        return dict(order_id=self.order.pk, expected_version=self.order.version, document_revision_id=self.document.pk, operation_key=uuid.uuid4(), reason="Synthetic invoice core") | changes

    def prepare_document(self, order):
        return prepare_invoice_document(self.cashier.pk, order_id=order.pk, expected_version=0, expected_order_version=order.version, kind="simplified", buyer={}, operation_key=uuid.uuid4(), reason="Synthetic document")

    def issue_core(self, **changes):
        # Isolates the currently closed fiscal boundary, not an SDK/compliance proof.
        with patch("sales.invoices._require_activation"):
            return post_invoice(self.cashier.pk, **self.values(**changes))

    def reverse_core(self, invoice, **changes):
        values = dict(invoice_id=invoice.pk, entry_date=timezone.localdate(), operation_key=uuid.uuid4(), reason="Synthetic reversal core") | changes
        with patch("sales.invoices._require_reversal_activation"):
            return reverse_invoice_posting(self.owner.pk, **values)

    def test_activation_closed_without_writes_or_counter_consumption(self):
        with tenant_context(self.a):
            with self.assertRaisesMessage(ValidationError, "غير مفعلين"):
                post_invoice(self.cashier.pk, **self.values())
            self.assertFalse(Invoice.objects.exists() or JournalEntry.objects.exists() or InvoiceCounter.objects.exists() or JournalCounter.objects.exists())
            self.assertEqual(StockBalance.objects.get().reserved, 1)

    def test_atomic_invoice_explicit_source_amounts_and_financial_snapshot(self):
        with tenant_context(self.a):
            count = StockMovement.objects.count()
            invoice = self.issue_core()
            entry = invoice.posted_entry
            self.assertEqual((invoice.display_number, entry.display_number), ("INV-00000001", "JE-00000001"))
            self.assertIsNone(entry.draft_id)
            self.assertIsNone(entry.revision_id)
            self.assertEqual((invoice.net, invoice.vat, invoice.payable, entry.total_debit), (Decimal("100"), Decimal("15"), Decimal("115"), Decimal("115")))
            self.assertEqual(JournalOperation.objects.get(entry=entry).kind, "invoice_posted")
            self.assertEqual((StockMovement.objects.count(), StockBalance.objects.get().reserved), (count, 1))
            self.assertEqual(InvoiceCounter.objects.get().next_number, 2)
            self.assertEqual(JournalCounter.objects.get().next_number, 2)
            self.assertNotIn("prescription", str(invoice.snapshot))
            self.assertNotIn("Synthetic order customer", str(invoice.snapshot))
            self.assertEqual(invoice.snapshot["quote"]["totals"]["payable"], "115.00")

    def test_replay_conflict_alternate_key_and_revoked_role(self):
        with tenant_context(self.a):
            values = self.values()
            with patch("sales.invoices._require_activation"):
                invoice = post_invoice(self.cashier.pk, **values)
            # Replay returns the immutable result even while fiscal activation is closed.
            self.assertEqual(post_invoice(self.cashier.pk, **values).pk, invoice.pk)
            with self.assertRaises(ValidationError):
                post_invoice(self.cashier.pk, **(values | {"reason": "Different"}))
            with self.assertRaises(ValidationError):
                self.issue_core()
            grant = RoleAssignment.objects.get(user=self.cashier, role_id="cashier")
            revoke_role(self.owner.pk, assignment_id=grant.pk)
            self.cashier.is_superuser = True
            self.cashier.save(update_fields=["is_superuser"])
            with self.assertRaises(PermissionDenied):
                post_invoice(self.cashier.pk, **values)
            self.assertEqual((Invoice.objects.count(), JournalEntry.objects.count()), (1, 1))

    def test_audit_and_line_failure_roll_back_both_counters_and_all_records(self):
        with tenant_context(self.a):
            for target in ("sales.invoices.audit", "finance.journals.audit", "finance.journals.JournalLine.objects.bulk_create"):
                with self.subTest(target=target), patch(target, side_effect=RuntimeError("Synthetic failure")):
                    with self.assertRaises(RuntimeError):
                        self.issue_core()
                self.assertFalse(Invoice.objects.exists() or JournalEntry.objects.exists() or JournalOperation.objects.exists())
                self.assertFalse(InvoiceCounter.objects.exists() or JournalCounter.objects.exists())
            self.assertEqual(self.issue_core().number, 1)

    def test_stale_order_closed_shift_and_changed_period(self):
        from sales.shifts import act_on_shift
        with tenant_context(self.a):
            with self.assertRaises(ValidationError):
                self.issue_core(expected_version=self.order.version-1)
            change_period(self.owner.pk, period_id=self.period.pk, action="close", expected_version=1, operation_key=uuid.uuid4(), reason="Synthetic close")
            with self.assertRaises(ValidationError):
                self.issue_core()
            change_period(self.owner.pk, period_id=self.period.pk, action="reopen", expected_version=2, operation_key=uuid.uuid4(), reason="Synthetic reopen")
            act_on_shift(self.cashier.pk, shift_id=self.shift.pk, action="submit_count", counted_cash="100", expected_version=1, operation_key=uuid.uuid4(), reason="Synthetic close")
            with self.assertRaises(ValidationError):
                self.issue_core()
            self.assertFalse(Invoice.objects.exists() or JournalEntry.objects.exists())

    def test_concurrent_same_request_and_different_requests_post_once(self):
        values = self.values()
        with patch("sales.invoices._require_activation"):
            result = self.parallel([lambda: post_invoice(self.cashier.pk, **values)]*2)
        self.assertIsNotNone(result[0])
        self.assertEqual(result[0], result[1])
        with tenant_context(self.a):
            self.order = self.confirmed()
            self.document = self.prepare_document(self.order)
        with patch("sales.invoices._require_activation"):
            result = self.parallel([lambda: post_invoice(self.cashier.pk, **self.values())]*2)
        self.assertEqual(sum(item is not None for item in result), 1)
        with tenant_context(self.a):
            self.assertEqual((Invoice.objects.count(), JournalEntry.objects.count(), InvoiceCounter.objects.get().next_number), (2, 2, 3))

    def test_reversal_preserves_original_and_prevents_order_cancel_and_generic_reverse(self):
        with tenant_context(self.a):
            invoice = self.issue_core()
            original_snapshot = invoice.snapshot
            with self.assertRaises(ValidationError):
                self.action(self.order, "cancel")
            with self.assertRaises(ValidationError):
                reverse_journal(self.owner.pk, entry_id=invoice.posted_entry.pk, entry_date=timezone.localdate(), operation_key=uuid.uuid4(), reason="Denied generic reverse")
            reversal = self.reverse_core(invoice)
            self.assertEqual(reversal.entry.reverses_id, invoice.posted_entry.pk)
            self.assertEqual(list(reversal.entry.lines.order_by("position").values_list("debit", "credit")), [(Decimal("0"), Decimal("115")), (Decimal("100"), Decimal("0")), (Decimal("15"), Decimal("0"))])
            with self.assertRaises(ValidationError):
                self.reverse_core(invoice)
            with self.assertRaises(ValidationError):
                self.action(self.order, "cancel")
            invoice.refresh_from_db()
            self.assertEqual(invoice.snapshot, original_snapshot)
            self.assertEqual(StockBalance.objects.get().reserved, 1)

    def test_reversal_replay_and_rollback_and_permissions(self):
        with tenant_context(self.a):
            invoice = self.issue_core()
            values = dict(invoice_id=invoice.pk, entry_date=timezone.localdate(), operation_key=uuid.uuid4(), reason="Synthetic reversal core")
            with patch("sales.invoices._require_reversal_activation"):
                with self.assertRaises(PermissionDenied):
                    reverse_invoice_posting(self.cashier.pk, **values)
                with patch("sales.invoices.audit", side_effect=RuntimeError("Synthetic failure")):
                    with self.assertRaises(RuntimeError):
                        reverse_invoice_posting(self.owner.pk, **values)
                self.assertFalse(InvoiceReversal.objects.exists())
                self.assertEqual((JournalEntry.objects.count(), JournalCounter.objects.get().next_number), (1, 2))
                reversal = reverse_invoice_posting(self.owner.pk, **values)
            self.assertEqual(reverse_invoice_posting(self.owner.pk, **values).pk, reversal.pk)
            with self.assertRaises(ValidationError):
                reverse_invoice_posting(self.owner.pk, **(values | {"reason": "Different"}))

    def test_reversal_in_later_period_with_inactive_original_accounts(self):
        with tenant_context(self.a):
            invoice = self.issue_core()
            tomorrow = self.period.ends_on+timedelta(days=1)
            change_period(self.owner.pk, period_id=self.period.pk, action="close", expected_version=1, operation_key=uuid.uuid4(), reason="Synthetic close")
            create_period(self.owner.pk, code="NEXT", name="Synthetic next period", starts_on=tomorrow, ends_on=tomorrow, operation_key=uuid.uuid4(), reason="Synthetic period")
            change_account(self.owner.pk, account_id=self.accounts["revenue"].pk, action="disable", expected_version=1, operation_key=uuid.uuid4(), reason="Synthetic disable")
            reversal = self.reverse_core(invoice, entry_date=tomorrow)
            self.assertEqual(reversal.entry.entry_date, tomorrow)

    def test_postgresql_rejects_orphan_header_wrong_source_and_late_line_mutation(self):
        with tenant_context(self.a):
            invoice = self.issue_core()
            with self.assertRaises(IntegrityError), transaction.atomic():
                JournalLine.objects.filter(entry=invoice.posted_entry, account=self.accounts["revenue"]).update(account=self.accounts["rounding"])
            with self.assertRaises(IntegrityError), transaction.atomic():
                Invoice.objects.filter(pk=invoice.pk).update(order_version=1)
            with self.assertRaises(IntegrityError), transaction.atomic():
                SaleOrder.objects.filter(pk=self.order.pk).update(state="cancelled", version=self.order.version+1)
            # A new valid invoice header without its JE must fail at outer commit.
            second = self.confirmed()
            second_document = self.prepare_document(second)
            with self.assertRaises(IntegrityError), transaction.atomic():
                fields = {field.attname: getattr(invoice, field.attname) for field in Invoice._meta.fields if field.name not in {"id", "number", "created_at"}}
                fields.update(order_id=second.pk, order_revision_id=second.current_revision_id, order_version=second.version, document_revision_id=second_document.pk, quote_id=second.confirmed_quote_id, operation_key=uuid.uuid4())
                Invoice.objects.create(number=2, **fields)

    def test_restricted_runtime_posts_and_reverses_but_cannot_edit_or_delete(self):
        with tenant_context(self.a):
            role = "invoice_test_"+uuid.uuid4().hex[:16]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(role)))
                grant_tenant_runtime(cursor, self.a.schema_name, role)
                cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(role)))
                cursor.execute(sql.SQL("GRANT SELECT ON public.directory_company TO {}").format(sql.Identifier(role)))
            try:
                with transaction.atomic(), connection.cursor() as cursor:
                    cursor.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
                    invoice = self.issue_core()
                    self.reverse_core(invoice)
                for statement in ("DELETE FROM sales_invoice WHERE false", "UPDATE sales_invoice SET snapshot=snapshot WHERE false", "DELETE FROM sales_invoicereversal WHERE false", "UPDATE sales_invoicecounter SET id=id WHERE false", "DELETE FROM sales_invoicecounter WHERE false"):
                    with self.assertRaises(ProgrammingError), transaction.atomic(), connection.cursor() as cursor:
                        cursor.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
                        cursor.execute(statement)
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
                    cursor.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))

    def test_tenant_branch_isolation_and_historical_financial_read(self):
        with tenant_context(self.a):
            invoice = self.issue_core()
            CustomerBranchAccess.objects.filter(customer=self.customer, branch=self.branch).delete()
            self.assertEqual(invoices_for(self.cashier.pk).get().pk, invoice.pk)
            with self.assertRaises(PermissionDenied):
                post_invoice(self.cashier.pk, **self.values())
            revoke_branch_access(self.owner.pk, user_id=self.cashier.pk, branch_id=self.branch.pk)
            with self.assertRaises(PermissionDenied):
                invoices_for(self.cashier.pk)
        with tenant_context(self.b):
            self.assertFalse(Invoice.objects.exists())
            with self.assertRaises(PermissionDenied):
                invoices_for(self.cashier.pk)
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regclass('public.sales_invoice')")
            self.assertIsNone(cursor.fetchone()[0])

    def manual_draft(self, **changes):
        return save_journal_draft(self.owner.pk, **(dict(branch_id=self.branch.pk, entry_date=timezone.localdate(), description="Synthetic manual",
            lines=[dict(account_code="1200", debit="1", credit="0"), dict(account_code="4000", debit="0", credit="1")], operation_key=uuid.uuid4(), reason="Synthetic manual") | changes))

    def test_preclaimed_journal_key_cannot_be_adopted(self):
        with tenant_context(self.a):
            key = uuid.uuid4()
            self.manual_draft(operation_key=uuid.uuid5(key, "invoice-journal"))
            with self.assertRaisesMessage(ValidationError, "مفتاح القيد التابع"):
                self.issue_core(operation_key=key)
            self.assertFalse(Invoice.objects.exists() or JournalEntry.objects.exists() or InvoiceCounter.objects.exists())

    def test_additive_migrations_preserve_manual_entry_and_independent_numbering(self):
        with tenant_context(self.a):
            draft = self.manual_draft().draft
            old = act_on_journal_draft(self.owner.pk, draft_id=draft.pk, action="post", expected_version=1, operation_key=uuid.uuid4(), reason="Synthetic post").entry
            original_rows = list(old.lines.order_by("position").values_list("account_id", "debit", "credit", "account_snapshot"))
            MigrationExecutor(connection).migrate([("finance", "0004_journal_balance_triggers")])
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())
            self.document = self.prepare_document(self.order)
            old.refresh_from_db()
            self.assertIsNone(old.invoice_id)
            self.assertEqual(list(old.lines.order_by("position").values_list("account_id", "debit", "credit", "account_snapshot")), original_rows)
            invoice = self.issue_core()
            self.assertEqual((invoice.number, invoice.posted_entry.number), (1, 2))

    def test_reversal_gate_closed_and_late_reversal_line_corruption_rejected(self):
        with tenant_context(self.a):
            invoice = self.issue_core()
            with self.assertRaisesMessage(ValidationError, "غير مفعلين"):
                reverse_invoice_posting(self.owner.pk, invoice_id=invoice.pk, entry_date=timezone.localdate(), operation_key=uuid.uuid4(), reason="Synthetic blocked reversal")
            reversal = self.reverse_core(invoice)
            with self.assertRaises(IntegrityError), transaction.atomic():
                JournalLine.objects.filter(entry=reversal.entry, account=self.accounts["revenue"]).update(account=self.accounts["rounding"])

    def test_http_read_only_scope_privacy_and_generic_reverse_block(self):
        with tenant_context(self.a):
            invoice = self.issue_core()
            entry_id = invoice.posted_entry.pk
        response = self.get(f"/sales/invoices/{invoice.pk}/")
        self.assertContains(response, "INV-00000001")
        self.assertContains(response, "عرض القيد المحاسبي")
        self.assertNotContains(self.get("/sales/billing/"), str(self.order.pk))
        self.assertRedirects(self.get(f"/sales/billing/{self.order.pk}/"), f"/sales/invoices/{invoice.pk}/", fetch_redirect_response=False)
        with tenant_context(self.a):
            frozen_branch = invoice.snapshot["branch"]["name"]
            type(self.branch).objects.filter(pk=self.branch.pk).update(name="Changed synthetic branch")
        self.assertContains(self.get(f"/sales/invoices/{invoice.pk}/"), frozen_branch)
        self.assertEqual(self.post(f"/sales/invoices/{invoice.pk}/").status_code, 405)
        self.assertNotContains(self.get(f"/finance/entries/{entry_id}/"), "اعتماد العكس", status_code=200)
        self.assertEqual(self.post(f"/finance/entries/{entry_id}/reverse/").status_code, 403)
        self.login("cashier")
        response = self.get(f"/sales/invoices/{invoice.pk}/")
        self.assertContains(response, "115.00")
        self.assertNotContains(response, "عرض القيد المحاسبي")
        self.assertNotContains(response, "Synthetic order customer")
        self.assertNotContains(response, "Synthetic receivable")
        self.assertEqual(self.get(f"/sales/invoices/{uuid.uuid4()}/").status_code, 404)
        self.assertEqual(self.post("/sales/invoices/").status_code, 405)
        csrf = Client(enforce_csrf_checks=True)
        self.assertEqual(csrf.post(f"/sales/invoices/{invoice.pk}/", {}, HTTP_HOST="a.r05.test").status_code, 403)
