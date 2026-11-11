import uuid
from datetime import timedelta
from unittest.mock import patch
from psycopg import sql
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction, IntegrityError, ProgrammingError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, Client, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.services import assign_role, create_member, grant_branch_access, revoke_role
from access.models import AuditEvent
from clinical.models import CustomerBranchAccess
from clinical.services import record_prescription
from clinical_tests.test_clinical import measurements
from directory.db_roles import grant_tenant_runtime
from finance.setup_services import create_account, create_period, change_account, change_period
from finance.services import save_fiscal_profile
from finance.models import JournalEntry
from finance_tests.test_fiscal import data
from inventory.models import StockBalance, StockMovement
from sales.models import PostingProfileRevision, TaxQuote
from sales.billing_setup import revise_posting_profile, profiles_for
from sales.billing_preview import preview_invoice_posting, billing_orders_for
from sales_tests import test_orders as fixtures


@override_settings(ALLOWED_HOSTS=["a.r05.test", "b.r05.test"], SECURE_SSL_REDIRECT=False, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class BillingPreparationTests(TransactionTestCase):
    login = fixtures.CashOrderTests.login
    get = fixtures.CashOrderTests.get
    post = fixtures.CashOrderTests.post
    profile = fixtures.CashOrderTests.profile
    revision = fixtures.CashOrderTests.revision
    quote = fixtures.CashOrderTests.quote
    save = fixtures.CashOrderTests.save
    action = fixtures.CashOrderTests.action
    parallel = fixtures.CashOrderTests.parallel

    def setUp(self):
        fixtures.CashOrderTests.setUp(self)
        with tenant_context(self.a):
            self.accounts = {}
            for role, code, kind, side in (("receivable", "1200", "asset", "debit"), ("revenue", "4000", "revenue", "credit"), ("vat_payable", "2100", "liability", "credit"), ("rounding", "5900", "expense", "debit")):
                self.accounts[role] = create_account(self.owner.pk, code=code, name="Synthetic " + role, kind=kind, normal_side=side, is_group=False, operation_key=uuid.uuid4(), reason="Synthetic setup").account
            self.period = create_period(self.owner.pk, code="BILL", name="Synthetic billing period", starts_on=timezone.localdate(), ends_on=timezone.localdate()+timedelta(days=5), operation_key=uuid.uuid4(), reason="Synthetic period").period

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def setup_values(self, **changes):
        return dict(branch_id=self.branch.pk, expected_version=0, valid_from=timezone.localdate(), state="enabled",
            **{role+"_code": account.code for role, account in self.accounts.items()}, operation_key=uuid.uuid4(), reason="Synthetic mapping") | changes

    def mapping(self, **changes):
        return revise_posting_profile(self.owner.pk, **self.setup_values(**changes))

    def confirmed(self, **changes):
        order = self.save(**changes).order
        self.action(order)
        order.refresh_from_db()
        return order

    def test_setup_history_replay_blocking_dates_and_failure_rollback(self):
        with tenant_context(self.a):
            values = self.setup_values()
            first = revise_posting_profile(self.owner.pk, **values)
            self.assertEqual(revise_posting_profile(self.owner.pk, **values).pk, first.pk)
            with self.assertRaises(ValidationError):
                revise_posting_profile(self.owner.pk, **(values | {"reason": "Changed"}))
            with self.assertRaises(ValidationError):
                self.mapping()
            with patch("sales.billing_setup.audit", side_effect=RuntimeError("Synthetic audit failure")):
                with self.assertRaises(RuntimeError):
                    self.mapping(expected_version=1)
            self.assertEqual(PostingProfileRevision.objects.count(), 1)
            self.mapping(expected_version=1, valid_from=timezone.localdate()+timedelta(days=1))
            with self.assertRaises(ValidationError):
                self.mapping(expected_version=2)
            self.assertEqual(first.snapshot["receivable"]["code"], "1200")

    def test_invalid_accounts_cash_group_inactive_and_shape(self):
        with tenant_context(self.a):
            for changes in ({"receivable_code": "1109"}, {"revenue_code": "1200"}, {"rounding_code": "missing"}, {"receivable_code": ""}, {"state": "blocked"}, {"expected_version": True}):
                with self.subTest(changes=changes), self.assertRaises(ValidationError):
                    self.mapping(**changes)
            change_account(self.owner.pk, account_id=self.accounts["revenue"].pk, action="disable", expected_version=1, operation_key=uuid.uuid4(), reason="Synthetic disable")
            with self.assertRaises(ValidationError):
                self.mapping()
            self.assertFalse(PostingProfileRevision.objects.exists())

    def test_preview_balanced_frozen_prices_no_side_effects_and_cashier_redaction(self):
        from catalog.services import update_variant
        with tenant_context(self.a):
            self.mapping()
            order = self.confirmed()
            update_variant(self.owner.pk, variant_id=self.variant.pk, expected_version=1, base_price="999", active=True)
            before = (AuditEvent.objects.count(), TaxQuote.objects.count(), StockMovement.objects.count(), StockBalance.objects.get().reserved)
            with CaptureQueriesContext(connection) as queries:
                result = preview_invoice_posting(self.owner.pk, order_id=order.pk)
            self.assertFalse(any('"sales_orderrevision"' in query["sql"] or '"clinical_prescription' in query["sql"] or '"clinical_examimage"' in query["sql"] for query in queries))
            self.assertEqual((result["debit"], result["credit"], result["totals"]["payable"]), ("115.00", "115.00", "115.00"))
            self.assertEqual([(row["account_code"], row["debit"], row["credit"]) for row in result["lines"]], [("1200", "115.00", "0.00"), ("4000", "0.00", "100.00"), ("2100", "0.00", "15.00")])
            redacted = preview_invoice_posting(self.cashier.pk, order_id=order.pk)
            self.assertIsNone(redacted["lines"])
            self.assertIsNone(redacted["period_name"])
            self.assertFalse(result["can_issue_invoice"] or result["can_submit_to_zatca"])
            self.assertEqual((AuditEvent.objects.count(), TaxQuote.objects.count(), StockMovement.objects.count(), StockBalance.objects.get().reserved), before)
            self.assertFalse(JournalEntry.objects.exists())

    def test_blocked_effective_profile_does_not_fall_back(self):
        with tenant_context(self.a):
            self.mapping()
            order = self.confirmed()
            self.mapping(expected_version=1, state="blocked", receivable_code="", revenue_code="", vat_payable_code="", rounding_code="")
            with self.assertRaisesMessage(ValidationError, "محظور"):
                preview_invoice_posting(self.owner.pk, order_id=order.pk)
            tomorrow = timezone.localdate()+timedelta(days=1)
            self.mapping(expected_version=2, valid_from=tomorrow)
            with self.assertRaisesMessage(ValidationError, "محظور"):
                preview_invoice_posting(self.owner.pk, order_id=order.pk)
            with patch("sales.billing_preview.timezone.localdate", return_value=tomorrow):
                result = preview_invoice_posting(self.owner.pk, order_id=order.pk)
                self.assertEqual((result["mapping_version"], result["as_of"], result["totals"]["payable"]), (3, tomorrow.isoformat(), "115.00"))
            self.mapping(expected_version=3, valid_from=tomorrow, state="blocked", receivable_code="", revenue_code="", vat_payable_code="", rounding_code="")
            with patch("sales.billing_preview.timezone.localdate", return_value=tomorrow):
                with self.assertRaisesMessage(ValidationError, "محظور"):
                    preview_invoice_posting(self.owner.pk, order_id=order.pk)

    def test_missing_mapping_vat_account_closed_period_and_changed_tax(self):
        with tenant_context(self.a):
            order = self.confirmed()
            with self.assertRaises(ValidationError):
                preview_invoice_posting(self.owner.pk, order_id=order.pk)
            self.mapping(vat_payable_code="")
            with self.assertRaisesMessage(ValidationError, "الضريبة المستحقة"):
                preview_invoice_posting(self.owner.pk, order_id=order.pk)
            self.mapping(expected_version=1)
            change_period(self.owner.pk, period_id=self.period.pk, action="close", expected_version=1, operation_key=uuid.uuid4(), reason="Synthetic close")
            with self.assertRaisesMessage(ValidationError, "فترة مالية مفتوحة"):
                preview_invoice_posting(self.owner.pk, order_id=order.pk)
            change_period(self.owner.pk, period_id=self.period.pk, action="reopen", expected_version=2, operation_key=uuid.uuid4(), reason="Synthetic reopen")
            self.revision(expected_version=1, valid_from=timezone.localdate(), state="blocked", category="")
            with self.assertRaisesMessage(ValidationError, "التصنيف"):
                preview_invoice_posting(self.owner.pk, order_id=order.pk)

    def test_changed_seller_and_corrupted_financial_snapshot_fail_closed(self):
        with tenant_context(self.a):
            self.mapping()
            order = self.confirmed()
            quote = order.confirmed_quote
            payload = dict(quote.payload)
            TaxQuote.objects.filter(pk=quote.pk).update(payload={})
            with self.assertRaises(ValidationError):
                preview_invoice_posting(self.owner.pk, order_id=order.pk)
            TaxQuote.objects.filter(pk=quote.pk).update(payload=payload, net="99", tax_inclusive="114", payable="114")
            with self.assertRaisesMessage(ValidationError, "رؤوس"):
                preview_invoice_posting(self.owner.pk, order_id=order.pk)
            TaxQuote.objects.filter(pk=quote.pk).update(net="100", tax_inclusive="115", payable="115")
            save_fiscal_profile(self.owner.pk, data=data(city="Changed synthetic city"), expected_version=1, operation_key=uuid.uuid4(), reason="Synthetic change")
            with self.assertRaisesMessage(ValidationError, "ملف البائع"):
                preview_invoice_posting(self.owner.pk, order_id=order.pk)

    def test_accountant_sees_financial_projection_without_clinical_or_catalog_access(self):
        with tenant_context(self.a):
            self.mapping()
            assign_role(self.owner.pk, user_id=self.cashier.pk, role_code="optometrist", branch_id=self.branch.pk)
            prescription = record_prescription(self.owner.pk, customer_id=self.customer.pk, branch_id=self.branch.pk, **measurements())
            order = self.confirmed(prescription_revision_id=prescription.pk)
            accountant = create_member(self.owner.pk, username="accountant", password="Synthetic-Workspace-2026!")
            grant = assign_role(self.owner.pk, user_id=accountant.pk, role_code="accountant")
            grant_branch_access(self.owner.pk, user_id=accountant.pk, branch_id=self.branch.pk)
            self.assertTrue(billing_orders_for(accountant.pk).filter(pk=order.pk).exists())
            self.assertEqual(preview_invoice_posting(accountant.pk, order_id=order.pk)["totals"]["payable"], "115.00")
            with self.assertRaises(PermissionDenied):
                revise_posting_profile(accountant.pk, **self.setup_values(expected_version=1))
            revoke_role(self.owner.pk, assignment_id=grant.pk)
            accountant.is_superuser = True
            accountant.save(update_fields=["is_superuser"])
            with self.assertRaises(PermissionDenied):
                preview_invoice_posting(accountant.pk, order_id=order.pk)

    def test_branch_customer_tenant_and_replay_authorization(self):
        with tenant_context(self.a):
            values = self.setup_values()
            revise_posting_profile(self.owner.pk, **values)
            with self.assertRaises(PermissionDenied):
                revise_posting_profile(self.cashier.pk, **values)
            self.assertFalse(profiles_for(self.owner.pk).filter(branch_id=self.other.pk).exists())
            order = self.confirmed()
            CustomerBranchAccess.objects.filter(customer=self.customer, branch=self.branch).delete()
            with self.assertRaises(PermissionDenied):
                preview_invoice_posting(self.cashier.pk, order_id=order.pk)
        with tenant_context(self.b):
            self.assertFalse(PostingProfileRevision.objects.exists())
            with self.assertRaises(PermissionDenied):
                preview_invoice_posting(self.owner.pk, order_id=order.pk)
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regclass('public.sales_postingprofilerevision')")
            self.assertIsNone(cursor.fetchone()[0])

    def test_concurrent_same_key_and_stale_revision(self):
        values = self.setup_values()
        result = self.parallel([lambda: revise_posting_profile(self.owner.pk, **values)]*2)
        self.assertIsNotNone(result[0])
        self.assertEqual(result[0], result[1])
        result = self.parallel([lambda: self.mapping(expected_version=1)]*2)
        self.assertEqual(sum(item is not None for item in result), 1)

    def test_postgresql_constraints_runtime_and_additive_migration(self):
        with tenant_context(self.a):
            order = self.confirmed()
            executor = MigrationExecutor(connection)
            executor.migrate([("sales", "0007_alter_saleorder_state")])
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes("sales"))
            order.refresh_from_db()
            self.assertEqual(order.state, "confirmed")
            role = "billing_test_"+uuid.uuid4().hex[:16]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(role)))
                grant_tenant_runtime(cursor, self.a.schema_name, role)
                cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(role)))
                cursor.execute(sql.SQL("GRANT SELECT ON public.directory_company TO {}").format(sql.Identifier(role)))
            try:
                with transaction.atomic(), connection.cursor() as cursor:
                    cursor.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
                    mapping = self.mapping()
                    self.assertEqual(preview_invoice_posting(self.owner.pk, order_id=order.pk)["debit"], "115.00")
                for statement in ("UPDATE sales_postingprofilerevision SET snapshot=snapshot WHERE false", "DELETE FROM sales_postingprofilerevision WHERE false"):
                    with self.assertRaises(ProgrammingError), transaction.atomic(), connection.cursor() as cursor:
                        cursor.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
                        cursor.execute(statement)
                with self.assertRaises(IntegrityError), transaction.atomic():
                    PostingProfileRevision.objects.filter(pk=mapping.pk).update(state="blocked")
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
                    cursor.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))

    def test_http_read_permissions_csrf_and_no_issue_endpoint(self):
        with tenant_context(self.a):
            self.mapping()
            order = self.confirmed()
        self.assertContains(self.get("/sales/posting-setup/"), "1200")
        self.assertContains(self.get(f"/sales/billing/{order.pk}/"), "115.00")
        self.assertEqual(self.post(f"/sales/billing/{order.pk}/").status_code, 405)
        self.login("cashier")
        self.assertEqual(self.get("/sales/posting-setup/").status_code, 403)
        response = self.get(f"/sales/billing/{order.pk}/")
        self.assertContains(response, "115.00")
        self.assertNotContains(response, "Synthetic receivable")
        self.assertNotContains(response, "القيد المقترح")
        csrf = Client(enforce_csrf_checks=True)
        self.assertEqual(csrf.post("/sales/posting-setup/", {}, HTTP_HOST="a.r05.test").status_code, 403)

    def test_rounding_both_directions_zero_and_nonregistered_service(self):
        from catalog.services import create_product, create_variant, update_variant
        with tenant_context(self.a):
            self.mapping()
            product = create_product(self.owner.pk, code_value="SERVICE", name="Synthetic billing service", kind="service")
            variant = create_variant(self.owner.pk, product_id=product.pk, sku="BILL-SERVICE", unit="service", base_price="0.03", specifications={"description": "Synthetic adjustment"})
            self.revision(variant_id=variant.pk)
            def review(price="0.04", basis="gross", count=1, discount="0"):
                row = dict(sku=variant.sku, quantity=1, price_basis=basis, unit_amount=price if basis == "gross" else None, discount_kind="amount", discount_value="0")
                quote = self.quote(customer_id=self.customer.pk, lines=[row]*count, document_discount_kind="percent", document_discount_value=discount)
                order = self.confirmed(quote_id=quote.pk, positions=[None]*count)
                return preview_invoice_posting(self.owner.pk, order_id=order.pk)
            positive = review()
            self.assertEqual(positive["lines"][-1]["credit"], "0.01")
            self.assertEqual(positive["lines"][-1]["account_code"], "5900")
            negative = review(basis="catalog_net", count=2)
            self.assertEqual(negative["lines"][-1]["debit"], "0.01")
            with self.assertRaisesMessage(ValidationError, "الصفري"):
                review(price="115", discount="100")
            save_fiscal_profile(self.owner.pk, data=data(registration_status="not_registered", vat_number=""), expected_version=1, operation_key=uuid.uuid4(), reason="Synthetic nonregistered")
            self.mapping(expected_version=1, vat_payable_code="")
            result = review(price="100")
            self.assertEqual((len(result["lines"]), result["totals"]["vat"]), (2, "0.00"))

    def test_incomplete_reservation_and_inactive_account_ancestor(self):
        from inventory.models import StockReservation
        with tenant_context(self.a):
            self.mapping()
            order = self.confirmed()
            StockReservation.objects.update(held=0, released=1)
            with self.assertRaisesMessage(ValidationError, "حجز الطلب"):
                preview_invoice_posting(self.owner.pk, order_id=order.pk)
            StockReservation.objects.update(held=1, released=0)
            group = create_account(self.owner.pk, code="4", name="Synthetic revenue group", kind="revenue", normal_side="credit", is_group=True, operation_key=uuid.uuid4(), reason="Synthetic group").account
            child = create_account(self.owner.pk, code="4100", name="Synthetic revenue child", kind="revenue", normal_side="credit", is_group=False, parent_id=group.pk, operation_key=uuid.uuid4(), reason="Synthetic child").account
            self.mapping(expected_version=1, revenue_code=child.code)
            with self.assertRaises(ValidationError):
                change_account(self.owner.pk, account_id=group.pk, action="disable", expected_version=1, operation_key=uuid.uuid4(), reason="Synthetic disable")
            # Privileged corruption fixture: normal setup already prevents this state.
            type(group).objects.filter(pk=group.pk).update(active=False)
            with self.assertRaises(ValidationError):
                preview_invoice_posting(self.owner.pk, order_id=order.pk)

    def test_html_setup_posts_scoped_revision_and_rejects_forgery(self):
        values = self.setup_values()
        response = self.post("/sales/posting-setup/", values)
        self.assertEqual(response.status_code, 302)
        self.assertContains(self.get("/sales/posting-setup/"), "Synthetic mapping")
        self.assertContains(self.get("/sales/posting-setup/?branch=invalid"), "قراءة الإعداد فقط")
        self.assertEqual(self.post("/sales/posting-setup/", self.setup_values()).status_code, 422)
        with tenant_context(self.a):
            bad_branch = self.other.pk
        self.login("cashier")
        self.assertEqual(self.post("/sales/posting-setup/", self.setup_values(branch_id=bad_branch)).status_code, 403)
