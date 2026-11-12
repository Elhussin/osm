import uuid
from copy import deepcopy
from threading import Barrier
from unittest.mock import patch
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction, IntegrityError, ProgrammingError
from django.test import TransactionTestCase, override_settings
from django_tenants.utils import tenant_context
from psycopg import sql
from access.services import revoke_branch_access
from directory.db_roles import grant_tenant_runtime
from finance.models import JournalEntry
from inventory.models import StockBalance
from sales.models import Invoice, InvoiceValidationAttempt
from sales.validation_attempts import record_invoice_validation, validation_attempts_for
from sales.sdk_validation import SDKResult, SDKUnavailable
from sales.fiscal_xml import FIRST_PIH
from . import test_documents as fixtures


@override_settings(ALLOWED_HOSTS=["a.r05.test", "b.r05.test"], SECURE_SSL_REDIRECT=False, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class StoredValidationTests(TransactionTestCase):
    setUp = fixtures.InvoiceDocumentTests.setUp
    login = fixtures.InvoiceDocumentTests.login
    get = fixtures.InvoiceDocumentTests.get
    post = fixtures.InvoiceDocumentTests.post
    profile = fixtures.InvoiceDocumentTests.profile
    revision = fixtures.InvoiceDocumentTests.revision
    quote = fixtures.InvoiceDocumentTests.quote
    save = fixtures.InvoiceDocumentTests.save
    action = fixtures.InvoiceDocumentTests.action
    parallel = fixtures.InvoiceDocumentTests.parallel
    setup_values = fixtures.InvoiceDocumentTests.setup_values
    mapping = fixtures.InvoiceDocumentTests.mapping
    confirmed = fixtures.InvoiceDocumentTests.confirmed
    values = fixtures.InvoiceDocumentTests.values
    prepare = fixtures.InvoiceDocumentTests.prepare
    issue = fixtures.InvoiceDocumentTests.issue

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def inputs(self, invoice, **changes):
        return dict(invoice_id=invoice.pk, counter=1, previous_hash=FIRST_PIH, sdk_root="synthetic", java="synthetic",
            operation_key=uuid.uuid4(), reason="Synthetic diagnostic attempt") | changes

    def adapter(self, *, failed=False):
        self.assertFalse(connection.in_atomic_block)
        return SDKResult(0, "FAILED" if failed else "PASSED", dict.fromkeys(("XSD", "EN", "KSA", "PIH"), "PASSED"),
            ("BR-KSA-F-04",) if failed else (), True), dict(version="synthetic", sha256={"cli": "a"*64})

    def test_stored_validation_replay_history_and_no_financial_effect(self):
        with tenant_context(self.a):
            invoice = self.issue(self.prepare())
            before = (Invoice.objects.count(), JournalEntry.objects.count(), StockBalance.objects.get().reserved)
            values = self.inputs(invoice)
            with patch("sales.document_validation.validate_xml", side_effect=lambda *a, **k: self.adapter()) as sdk:
                first = record_invoice_validation(self.cashier.pk, **values)
                self.assertEqual(record_invoice_validation(self.cashier.pk, **values).pk, first.pk)
                self.assertEqual(sdk.call_count, 1)
                with self.assertRaises(ValidationError):
                    record_invoice_validation(self.cashier.pk, **(values | {"counter": 2}))
            with patch("sales.document_validation.validate_xml", side_effect=lambda *a, **k: self.adapter(failed=True)):
                failed = record_invoice_validation(self.cashier.pk, **self.inputs(invoice))
            with patch("sales.document_validation.validate_xml", side_effect=SDKUnavailable("synthetic private path")):
                blocked = record_invoice_validation(self.cashier.pk, **self.inputs(invoice))
            self.assertEqual([x.report["status"] for x in validation_attempts_for(self.cashier.pk, invoice_id=invoice.pk)], ["blocked", "failed", "passed"])
            self.assertEqual({x.report["xml_sha256"] for x in (first, failed, blocked)}, {first.report["xml_sha256"]})
            self.assertNotIn("private path", str(blocked.report))
            self.assertFalse(first.report["can_issue_invoice"] or first.report["production_ready"])
            self.assertEqual(before, (Invoice.objects.count(), JournalEntry.objects.count(), StockBalance.objects.get().reserved))

    def test_stored_validation_rollback_and_reauthorization_after_sdk(self):
        with tenant_context(self.a):
            invoice = self.issue(self.prepare())
            with patch("sales.document_validation.validate_xml", side_effect=lambda *a, **k: self.adapter()):
                with patch("sales.validation_attempts.audit", side_effect=RuntimeError("synthetic audit failure")):
                    with self.assertRaises(RuntimeError):
                        record_invoice_validation(self.cashier.pk, **self.inputs(invoice))
            self.assertFalse(InvoiceValidationAttempt.objects.exists())
            def revoke(*args, **kwargs):
                result = self.adapter()
                revoke_branch_access(self.owner.pk, user_id=self.cashier.pk, branch_id=self.branch.pk)
                return result
            with patch("sales.document_validation.validate_xml", side_effect=revoke):
                with self.assertRaises(PermissionDenied):
                    record_invoice_validation(self.cashier.pk, **self.inputs(invoice))
            self.assertFalse(InvoiceValidationAttempt.objects.exists())

    def test_stored_validation_concurrent_replay_and_scope_before_adapter(self):
        with tenant_context(self.a):
            invoice = self.issue(self.prepare())
            values = self.inputs(invoice)
        barrier = Barrier(2)
        def run_adapter(*args, **kwargs):
            result = self.adapter()
            barrier.wait(timeout=30)
            return result
        with patch("sales.document_validation.validate_xml", side_effect=run_adapter):
            results = self.parallel([lambda: record_invoice_validation(self.cashier.pk, **values)]*2)
        self.assertIsNotNone(results[0])
        self.assertEqual(results[0], results[1])
        with tenant_context(self.a), patch("sales.document_validation.validate_xml") as sdk:
            self.assertEqual(InvoiceValidationAttempt.objects.count(), 1)
            with transaction.atomic(), self.assertRaises(SDKUnavailable):
                record_invoice_validation(self.cashier.pk, **values)
            revoke_branch_access(self.owner.pk, user_id=self.cashier.pk, branch_id=self.branch.pk)
            with self.assertRaises(PermissionDenied):
                record_invoice_validation(self.cashier.pk, **values)
            sdk.assert_not_called()
        with tenant_context(self.b), patch("sales.document_validation.validate_xml") as sdk:
            with self.assertRaises(PermissionDenied):
                validation_attempts_for(self.cashier.pk, invoice_id=invoice.pk)
            with self.assertRaises(PermissionDenied):
                record_invoice_validation(self.cashier.pk, **values)
            sdk.assert_not_called()

    def test_stored_validation_postgresql_guards_runtime_and_additive_migration(self):
        from django.db.migrations.executor import MigrationExecutor
        with tenant_context(self.a):
            invoice = self.issue(self.prepare())
            with patch("sales.document_validation.validate_xml", side_effect=lambda *a, **k: self.adapter()):
                attempt = record_invoice_validation(self.cashier.pk, **self.inputs(invoice))
            for action in (lambda: InvoiceValidationAttempt.objects.filter(pk=attempt.pk).update(reason="changed"),
                           lambda: InvoiceValidationAttempt.objects.filter(pk=attempt.pk).delete()):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    action()
            for changes in ({"invoice_id": str(uuid.uuid4())}, {"can_issue_invoice": True}, {"xml_sha256": "invalid"}, {"xml_bytes": 0}, {"extra": "forbidden"}):
                report = deepcopy(attempt.report) | changes
                with self.assertRaises(IntegrityError), transaction.atomic():
                    InvoiceValidationAttempt.objects.create(invoice=invoice, report=report, operation_key=uuid.uuid4(), payload_digest="a"*64,
                        reason="invalid", created_by=self.cashier)
            role = "qa_validation_"+uuid.uuid4().hex[:10]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(role)))
                grant_tenant_runtime(cursor, connection.schema_name, role)
                cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(role)))
                cursor.execute(sql.SQL("GRANT SELECT ON public.directory_company TO {}").format(sql.Identifier(role)))
            try:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(role)))
                try:
                    with patch("sales.document_validation.validate_xml", side_effect=lambda *a, **k: self.adapter()):
                        record_invoice_validation(self.cashier.pk, **self.inputs(invoice))
                    with self.assertRaises(ProgrammingError), transaction.atomic():
                        InvoiceValidationAttempt.objects.filter(pk=attempt.pk).update(reason="forbidden")
                finally:
                    with connection.cursor() as cursor:
                        cursor.execute("RESET ROLE")
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
                    cursor.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))
            executor = MigrationExecutor(connection)
            leaves = executor.loader.graph.leaf_nodes()
            try:
                executor.migrate([("sales", "0010_invoicedocumentrevision_invoice_document_revision_and_more")])
                self.assertTrue(Invoice.objects.filter(pk=invoice.pk).exists())
            finally:
                MigrationExecutor(connection).migrate(leaves)
            self.assertTrue(Invoice.objects.filter(pk=invoice.pk).exists())
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regclass('public.sales_invoicevalidationattempt')")
            self.assertIsNone(cursor.fetchone()[0])
