import uuid
from unittest.mock import patch
from datetime import date
from psycopg import sql
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction, IntegrityError, ProgrammingError
from django.test import TransactionTestCase, Client, override_settings
from django_tenants.utils import tenant_context
from access.services import revoke_role
from access.models import RoleAssignment
from clinical.models import CustomerBranchAccess
from directory.db_roles import grant_tenant_runtime
from finance.models import JournalEntry
from finance.services import save_fiscal_profile
from finance_tests.test_fiscal import data
from inventory.models import StockBalance
from sales.documents import prepare_invoice_document
from sales.invoices import post_invoice
from sales.models import InvoiceDocumentRevision, Invoice, InvoiceCounter
from sales.xml_candidates import invoice_xml_candidate
from sales.fiscal_xml import FIRST_PIH
from sales.sdk_validation import validate_xml, SDKUnavailable
from sales_tests import test_billing as fixtures
from .fiscal_fixtures import commercial_buyer


@override_settings(ALLOWED_HOSTS=["a.r05.test", "b.r05.test"], SECURE_SSL_REDIRECT=False, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class InvoiceDocumentTests(TransactionTestCase):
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
            save_fiscal_profile(self.owner.pk, data=data(commercial_registration="1010101010"), expected_version=1, operation_key=uuid.uuid4(), reason="Synthetic valid fiscal identifier")
            self.mapping()
            self.order = self.confirmed()

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def values(self, **changes):
        return dict(order_id=self.order.pk, expected_version=0, expected_order_version=self.order.version, kind="simplified", buyer={}, operation_key=uuid.uuid4(), reason="Synthetic document") | changes

    def prepare(self, **changes):
        return prepare_invoice_document(self.cashier.pk, **self.values(**changes))

    def issue(self, document, **changes):
        with patch("sales.invoices._require_activation"):
            return post_invoice(self.cashier.pk, order_id=self.order.pk, expected_version=self.order.version, document_revision_id=document.pk, operation_key=uuid.uuid4(), reason="Synthetic XML source", **changes)

    def test_both_kinds_history_replay_and_no_posting_effects(self):
        with tenant_context(self.a):
            values = self.values()
            first = prepare_invoice_document(self.cashier.pk, **values)
            self.assertEqual(prepare_invoice_document(self.cashier.pk, **values).pk, first.pk)
            standard = self.prepare(expected_version=1, kind="standard", buyer=commercial_buyer(), supply_date=date(2026,11,11), payment_means="1")
            self.assertEqual((standard.version, first.buyer, first.kind), (2, {}, "simplified"))
            self.assertFalse(Invoice.objects.exists() or JournalEntry.objects.exists() or InvoiceCounter.objects.exists())
            self.assertEqual(StockBalance.objects.get().reserved, 1)
            with self.assertRaises(ValidationError):
                prepare_invoice_document(self.cashier.pk, **(values | {"reason": "Changed"}))

    def test_invalid_buyer_unknown_identity_and_stale_order_are_rejected(self):
        with tenant_context(self.a):
            for changes in ({"kind": "standard", "buyer": {}}, {"buyer": commercial_buyer()}, {"expected_order_version": 1}, {"expected_version": True},
                {"kind": "standard", "buyer": commercial_buyer() | {"company_id": "foreign"}, "supply_date": date(2026,11,11), "payment_means": "10"}):
                with self.subTest(changes=changes), self.assertRaises(ValidationError):
                    self.prepare(**changes)
            self.assertFalse(InvoiceDocumentRevision.objects.exists())

    def test_concurrent_preparation_and_audit_rollback(self):
        with tenant_context(self.a):
            with patch("sales.documents.audit", side_effect=RuntimeError("Synthetic audit failure")):
                with self.assertRaises(RuntimeError):
                    self.prepare()
            self.assertFalse(InvoiceDocumentRevision.objects.exists())
        values = self.values()
        results = self.parallel([lambda: prepare_invoice_document(self.cashier.pk, **values)]*2)
        self.assertEqual(results[0], results[1])
        self.assertIsNotNone(results[0])
        results = self.parallel([lambda: self.prepare(expected_version=1)]*2)
        self.assertEqual(sum(item is not None for item in results), 1)

    def test_source_revision_is_mandatory_latest_bound_and_immutable_after_issue(self):
        with tenant_context(self.a):
            first = self.prepare()
            second = self.prepare(expected_version=1, kind="standard", buyer=commercial_buyer(), supply_date=date(2026,11,11), payment_means="1")
            with self.assertRaises(ValidationError):
                self.issue(first)
            with patch("sales.invoices._require_activation"), self.assertRaises(ValidationError):
                post_invoice(self.cashier.pk, order_id=self.order.pk, expected_version=self.order.version, operation_key=uuid.uuid4(), reason="Missing document")
            invoice = self.issue(second)
            self.assertEqual(invoice.snapshot["document"]["buyer"], commercial_buyer())
            with self.assertRaises(ValidationError):
                self.prepare(expected_version=2)
            with self.assertRaises(IntegrityError), transaction.atomic():
                Invoice.objects.filter(pk=invoice.pk).update(document_revision=None)
            other_order = self.confirmed()
            other_document = prepare_invoice_document(self.cashier.pk, **(self.values() | {"order_id": other_order.pk, "expected_order_version": other_order.version}))
            with self.assertRaises(IntegrityError), transaction.atomic():
                Invoice.objects.filter(pk=invoice.pk).update(document_revision=other_document)

    def test_xml_uses_fixed_snapshot_without_new_financial_effects(self):
        with tenant_context(self.a):
            document = self.prepare(kind="standard", buyer=commercial_buyer(), supply_date=date(2026,11,11), payment_means="30")
            invoice = self.issue(document)
            before = (Invoice.objects.count(), JournalEntry.objects.count(), StockBalance.objects.get().reserved)
            xml = invoice_xml_candidate(self.cashier.pk, invoice_id=invoice.pk, counter=1, previous_hash=FIRST_PIH)
            self.assertIn(b'0100000', xml)
            self.assertIn(b'Synthetic registered buyer', xml)
            self.assertNotIn(b'Synthetic order customer', xml)
            self.assertEqual(xml, invoice_xml_candidate(self.cashier.pk, invoice_id=invoice.pk, counter=1, previous_hash=FIRST_PIH))
            self.assertEqual(before, (Invoice.objects.count(), JournalEntry.objects.count(), StockBalance.objects.get().reserved))
            with self.assertRaises(PermissionDenied):
                invoice_xml_candidate(self.cashier.pk, invoice_id=uuid.uuid4(), counter=1, previous_hash=FIRST_PIH)
            with self.assertRaises(IntegrityError), transaction.atomic():
                Invoice.objects.filter(pk=invoice.pk).update(snapshot={})

    def test_validation_report_binds_exact_bytes_context_and_has_no_write_authority(self):
        import hashlib
        from dataclasses import FrozenInstanceError
        from sales.document_validation import verify_invoice_candidate
        from sales.sdk_validation import SDKResult
        from access.models import AuditEvent
        with tenant_context(self.a):
            invoice = self.issue(self.prepare())
            before = (Invoice.objects.count(), JournalEntry.objects.count(), StockBalance.objects.get().reserved, AuditEvent.objects.count())
            values = dict(invoice_id=invoice.pk, counter=1, previous_hash=FIRST_PIH, sdk_root="synthetic", java="synthetic")
            result = SDKResult(0, "PASSED", dict.fromkeys(("XSD", "EN", "KSA", "PIH"), "PASSED"), (), True)
            sdk = dict(version="synthetic", sha256={"cli": "a"*64})
            with patch("sales.document_validation.validate_xml", return_value=(result, sdk)) as adapter:
                report = verify_invoice_candidate(self.cashier.pk, **values)
                xml = invoice_xml_candidate(self.cashier.pk, invoice_id=invoice.pk, counter=1, previous_hash=FIRST_PIH)
                self.assertEqual(adapter.call_args.args, (xml,))
                self.assertEqual((report.xml_sha256, report.xml_bytes, report.status), (hashlib.sha256(xml).hexdigest(), len(xml), "passed"))
                changed = verify_invoice_candidate(self.cashier.pk, **(values | {"counter": 2}))
                self.assertNotEqual(changed.xml_sha256, report.xml_sha256)
            result.stages["XSD"] = "FAILED"
            sdk["sha256"]["cli"] = "b"*64
            exported = report.to_dict()
            exported["stages"]["XSD"] = "FAILED"
            self.assertEqual(dict(report.stages)["XSD"], "PASSED")
            self.assertEqual(dict(report.sdk_hashes)["cli"], "a"*64)
            with self.assertRaises(FrozenInstanceError):
                report.status = "failed"
            self.assertFalse(report.can_issue_invoice or report.can_submit_to_zatca or report.production_ready)
            self.assertNotIn("Synthetic registered buyer", repr(report))
            self.assertEqual(before, (Invoice.objects.count(), JournalEntry.objects.count(), StockBalance.objects.get().reserved, AuditEvent.objects.count()))

    def test_validation_report_failed_blocked_and_unexpected_errors_are_distinct(self):
        from sales.document_validation import verify_invoice_candidate
        from sales.sdk_validation import SDKResult
        with tenant_context(self.a):
            invoice = self.issue(self.prepare())
            values = dict(invoice_id=invoice.pk, counter=1, previous_hash=FIRST_PIH, sdk_root="private-path", java="private-path")
            failed = SDKResult(0, "FAILED", {"XSD": "FAILED"}, ("BR-KSA-F-04",), True)
            with patch("sales.document_validation.validate_xml", return_value=(failed, dict(version="synthetic", sha256={}))):
                report = verify_invoice_candidate(self.cashier.pk, **values)
                self.assertEqual((report.status, report.exit_code, report.codes), ("failed", 0, ("BR-KSA-F-04",)))
            with patch("sales.document_validation.validate_xml", side_effect=SDKUnavailable("private-path certificate synthetic-data")):
                blocked = verify_invoice_candidate(self.cashier.pk, **values)
                self.assertEqual(blocked.status, "blocked")
                self.assertEqual(blocked.xml_sha256, report.xml_sha256)
                self.assertNotIn("private-path", repr(blocked.to_dict()))
                self.assertNotIn("certificate", repr(blocked.to_dict()))
                self.assertIsNone(blocked.exit_code)
            with patch("sales.document_validation.validate_xml", side_effect=RuntimeError("synthetic programmer error")):
                with self.assertRaises(RuntimeError):
                    verify_invoice_candidate(self.cashier.pk, **values)

    def test_validation_reauthorizes_and_rejects_tenant_branch_and_transaction_before_sdk(self):
        from sales.document_validation import verify_invoice_candidate
        from access.services import revoke_branch_access
        with tenant_context(self.a):
            invoice = self.issue(self.prepare())
            values = dict(invoice_id=invoice.pk, counter=1, previous_hash=FIRST_PIH, sdk_root="missing", java="missing")
            with patch("sales.document_validation.validate_xml") as adapter:
                with transaction.atomic(), self.assertRaises(SDKUnavailable):
                    verify_invoice_candidate(self.cashier.pk, **values)
                with self.assertRaises(PermissionDenied):
                    verify_invoice_candidate(self.cashier.pk, **(values | {"invoice_id": uuid.uuid4()}))
                revoke_branch_access(self.owner.pk, user_id=self.cashier.pk, branch_id=self.branch.pk)
                with self.assertRaises(PermissionDenied):
                    verify_invoice_candidate(self.cashier.pk, **values)
                adapter.assert_not_called()
        with tenant_context(self.b), patch("sales.document_validation.validate_xml") as adapter:
            with self.assertRaises(PermissionDenied):
                verify_invoice_candidate(self.cashier.pk, **values)
            adapter.assert_not_called()

    def test_live_permissions_branch_client_and_tenant_isolation(self):
        with tenant_context(self.a):
            values = self.values()
            prepare_invoice_document(self.cashier.pk, **values)
            CustomerBranchAccess.objects.filter(customer=self.customer, branch=self.branch).delete()
            with self.assertRaises(PermissionDenied):
                prepare_invoice_document(self.cashier.pk, **values)
            CustomerBranchAccess.objects.create(customer=self.customer, branch=self.branch)
            grant = RoleAssignment.objects.get(user=self.cashier, role_id="cashier")
            revoke_role(self.owner.pk, assignment_id=grant.pk)
            with self.assertRaises(PermissionDenied):
                prepare_invoice_document(self.cashier.pk, **values)
        with tenant_context(self.b):
            self.assertFalse(InvoiceDocumentRevision.objects.exists())
            with self.assertRaises(PermissionDenied):
                prepare_invoice_document(self.cashier.pk, **values)
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regclass('public.sales_invoicedocumentrevision')")
            self.assertIsNone(cursor.fetchone()[0])

    def test_postgresql_shape_runtime_immutability_and_no_java_under_locks(self):
        with tenant_context(self.a):
            document = self.prepare()
            with self.assertRaises(IntegrityError), transaction.atomic():
                InvoiceDocumentRevision.objects.filter(pk=document.pk).update(kind="standard")
            with transaction.atomic(), patch("sales.sdk_validation.subprocess.run") as process:
                with self.assertRaises(SDKUnavailable):
                    validate_xml(b'<Invoice/>', sdk_root="missing", java="missing", previous_hash=FIRST_PIH)
                process.assert_not_called()
            role = "doc_test_"+uuid.uuid4().hex[:16]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(role)))
                grant_tenant_runtime(cursor, self.a.schema_name, role)
                cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(role)))
                cursor.execute(sql.SQL("GRANT SELECT ON public.directory_company TO {}").format(sql.Identifier(role)))
            try:
                with transaction.atomic(), connection.cursor() as cursor:
                    cursor.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
                    self.prepare(expected_version=1)
                for statement in ("DELETE FROM sales_invoicedocumentrevision WHERE false", "UPDATE sales_invoicedocumentrevision SET buyer=buyer WHERE false"):
                    with self.assertRaises(ProgrammingError), transaction.atomic(), connection.cursor() as cursor:
                        cursor.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
                        cursor.execute(statement)
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
                    cursor.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))

    def test_http_type_selection_buyer_validation_csrf_and_actor_binding(self):
        self.login("cashier")
        path=f"/sales/billing/{self.order.pk}/document/"
        self.assertContains(self.get(path), "مبسطة للأفراد")
        values=dict(kind="standard", expected_version=0, expected_order_version=self.order.version, operation_key=str(uuid.uuid4()), reason="Synthetic HTTP", payment_means="1", supply_date="2026-11-11")
        self.assertEqual(self.post(path, values).status_code, 422)
        values.update({"buyer_"+key: value for key, value in commercial_buyer().items() if key != "country"})
        values["created_by"] = str(self.owner.pk)
        self.assertEqual(self.post(path, values).status_code, 302)
        with tenant_context(self.a):
            document=InvoiceDocumentRevision.objects.get()
            self.assertEqual(document.created_by_id, self.cashier.pk)
            self.assertEqual(document.buyer["vat_number"], commercial_buyer()["vat_number"])
            self.assertIsNone(self.customer.identifier)
        csrf=Client(enforce_csrf_checks=True)
        self.assertEqual(csrf.post(path, values, HTTP_HOST="a.r05.test").status_code, 403)
