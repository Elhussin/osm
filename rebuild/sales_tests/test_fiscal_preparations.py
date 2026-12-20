import uuid
from datetime import date
from unittest.mock import patch
from xml.etree import ElementTree as ET
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction, IntegrityError, ProgrammingError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context
from psycopg import sql
from access.services import assign_role, revoke_role, revoke_branch_access, create_branch
from directory.db_roles import grant_tenant_runtime
from finance.models import JournalEntry, JournalCounter
from finance.services import latest_profile, save_fiscal_profile
from finance_tests.test_fiscal import data
from inventory.models import StockBalance, StockMovement
from sales.egs_registry import prepare_egs_unit
from sales.models import Invoice, InvoiceCounter, EgsUnitPreparation, FiscalDocumentPreparation, FiscalPreparationAbandonment
from sales.fiscal_preparations import prepare_fiscal_document, abandon_fiscal_preparation, fiscal_preparations_for, fiscal_preparation_xml_candidate
from sales.fiscal_xml import FIRST_PIH, NS
from sales.invoices import reverse_invoice_posting
from . import test_documents as fixtures


@override_settings(ALLOWED_HOSTS=["a.r05.test", "b.r05.test"], SECURE_SSL_REDIRECT=False, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class FiscalPreparationTests(TransactionTestCase):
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

    def setUp(self):
        fixtures.InvoiceDocumentTests.setUp(self)
        with tenant_context(self.a):
            self.unit = self.make_unit()

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def make_unit(self, **changes):
        return prepare_egs_unit(self.owner.pk, **(dict(branch_id=self.branch.pk, code="FISCAL-UNIT", deployment_scope="test",
            manufacturer="Synthetic optics", model="Rebuild", expected_profile_version=latest_profile().version, operation_key=uuid.uuid4(), reason="Synthetic unit") | changes))

    def inputs(self, invoice, **changes):
        return dict(invoice_id=invoice.pk, egs_preparation_id=self.unit.pk, expected_source_digest=invoice.snapshot_digest,
            operation_key=uuid.uuid4(), reason="Synthetic electronic preparation") | changes

    def abandon(self, row, **changes):
        return abandon_fiscal_preparation(self.owner.pk, **(dict(preparation_id=row.pk, operation_key=uuid.uuid4(), reason="Synthetic abandonment before generation") | changes))

    def effects(self):
        return (Invoice.objects.count(), JournalEntry.objects.count(), StockMovement.objects.count(), StockBalance.objects.get().reserved,
            InvoiceCounter.objects.get().next_number, JournalCounter.objects.get().next_number)

    def test_independent_uuid_both_kinds_deterministic_candidate_and_no_financial_effects(self):
        from .fiscal_fixtures import commercial_buyer
        with tenant_context(self.a), patch("sales.sdk_validation.subprocess.run") as sdk:
            for kind in ("simplified", "standard"):
                if kind == "standard":
                    self.order = self.confirmed()
                document = self.prepare(**(dict(kind=kind, buyer=commercial_buyer(), supply_date=date(2026,11,12), payment_means="30") if kind == "standard" else {}))
                invoice = self.issue(document)
                before = self.effects()
                values = self.inputs(invoice)
                row = prepare_fiscal_document(self.owner.pk, **values)
                self.assertNotEqual(row.pk, invoice.pk)
                self.assertEqual((row.invoice_id, row.egs_preparation_id, row.kind, row.source_digest), (invoice.pk, self.unit.pk, kind, invoice.snapshot_digest))
                self.assertEqual(prepare_fiscal_document(self.owner.pk, **values).pk, row.pk)
                xml = fiscal_preparation_xml_candidate(self.owner.pk, preparation_id=row.pk, counter=1, previous_hash=FIRST_PIH)
                self.assertEqual(ET.fromstring(xml).findtext("cbc:UUID", namespaces=NS), str(row.pk))
                self.assertEqual(xml, fiscal_preparation_xml_candidate(self.owner.pk, preparation_id=row.pk, counter=1, previous_hash=FIRST_PIH))
                self.assertFalse(hasattr(row, "counter") or hasattr(row, "certificate") or hasattr(row, "xml"))
                self.assertEqual(before, self.effects())
            sdk.assert_not_called()

    def test_abandonment_replay_successor_and_no_provider_rejection_state(self):
        with tenant_context(self.a):
            invoice = self.issue(self.prepare())
            values = self.inputs(invoice)
            first = prepare_fiscal_document(self.owner.pk, **values)
            before = self.effects()
            for changes in ({}, {"previous_preparation_id": first.pk}, {"previous_preparation_id": 0}):
                with self.assertRaises(ValidationError):
                    prepare_fiscal_document(self.owner.pk, **self.inputs(invoice, **changes))
            key = uuid.uuid4()
            event = self.abandon(first, operation_key=key)
            self.assertEqual(self.abandon(first, operation_key=key).pk, event.pk)
            with self.assertRaises(ValidationError):
                fiscal_preparation_xml_candidate(self.owner.pk, preparation_id=first.pk, counter=1, previous_hash=FIRST_PIH)
            successor = prepare_fiscal_document(self.owner.pk, **self.inputs(invoice, previous_preparation_id=first.pk))
            self.assertNotEqual(successor.pk, first.pk)
            self.assertEqual(successor.previous_preparation_id, first.pk)
            self.assertEqual(prepare_fiscal_document(self.owner.pk, **values).pk, first.pk)
            with self.assertRaises(ValidationError):
                prepare_fiscal_document(self.owner.pk, **self.inputs(invoice, previous_preparation_id=first.pk))
            with self.assertRaises(TypeError):
                prepare_fiscal_document(self.owner.pk, **(self.inputs(invoice) | {"rejected_document_id": successor.pk}))
            self.assertEqual(fiscal_preparations_for(self.owner.pk).count(), 2)
            self.assertEqual(before, self.effects())

    def test_invalid_unit_digest_predecessor_stale_profile_and_reversed_source(self):
        with tenant_context(self.a):
            invoice = self.issue(self.prepare())
            branch = create_branch(self.owner.pk, code="EGS-OTHER", name="Synthetic other")
            other_unit = self.make_unit(branch_id=branch.pk, code="OTHER")
            for changes, error in (({"egs_preparation_id": other_unit.pk}, ValidationError), ({"expected_source_digest": "a"*64}, ValidationError),
                ({"egs_preparation_id": uuid.uuid4()}, PermissionDenied), ({"previous_preparation_id": uuid.uuid4()}, PermissionDenied)):
                with self.subTest(changes=changes), self.assertRaises(error):
                    prepare_fiscal_document(self.owner.pk, **self.inputs(invoice, **changes))
            with patch("sales.invoices._require_reversal_activation"):
                reverse_invoice_posting(self.owner.pk, invoice_id=invoice.pk, entry_date=timezone.localdate(), operation_key=uuid.uuid4(), reason="Synthetic accounting reversal")
            with self.assertRaises(ValidationError):
                prepare_fiscal_document(self.owner.pk, **self.inputs(invoice))
            self.order = self.confirmed()
            second = self.issue(self.prepare())
            save_fiscal_profile(self.owner.pk, data=data(commercial_registration="1010101010"), expected_version=2, operation_key=uuid.uuid4(), reason="Synthetic newer profile")
            with self.assertRaises(ValidationError):
                prepare_fiscal_document(self.owner.pk, **self.inputs(second))
            self.assertFalse(FiscalDocumentPreparation.objects.exists())

    def test_permissions_replay_after_role_branch_revocation_and_tenant_scope(self):
        with tenant_context(self.a):
            invoice = self.issue(self.prepare())
            values = self.inputs(invoice)
            self.cashier.is_superuser = True
            self.cashier.save(update_fields=["is_superuser"])
            with self.assertRaises(PermissionDenied):
                prepare_fiscal_document(self.cashier.pk, **values)
            grant = assign_role(self.owner.pk, user_id=self.cashier.pk, role_code="integration_admin")
            row = prepare_fiscal_document(self.cashier.pk, **values)
            revoke_role(self.owner.pk, assignment_id=grant.pk)
            for call in (lambda: prepare_fiscal_document(self.cashier.pk, **values), lambda: fiscal_preparations_for(self.cashier.pk),
                lambda: abandon_fiscal_preparation(self.cashier.pk, preparation_id=row.pk, operation_key=uuid.uuid4(), reason="Revoked")):
                with self.assertRaises(PermissionDenied):
                    call()
            assign_role(self.owner.pk, user_id=self.cashier.pk, role_code="integration_admin")
            revoke_branch_access(self.owner.pk, user_id=self.cashier.pk, branch_id=self.branch.pk)
            with self.assertRaises(PermissionDenied):
                prepare_fiscal_document(self.cashier.pk, **values)
        with tenant_context(self.b):
            with self.assertRaises(PermissionDenied):
                fiscal_preparations_for(self.owner.pk)
            owner_b = get_user_model().objects.get(username="owner")
            self.assertEqual(fiscal_preparations_for(owner_b.pk).count(), 0)
            with self.assertRaises(PermissionDenied):
                fiscal_preparation_xml_candidate(owner_b.pk, preparation_id=row.pk, counter=1, previous_hash=FIRST_PIH)

    def test_atomic_rollback_and_concurrent_prepare_abandon_and_successor(self):
        with tenant_context(self.a):
            invoice = self.issue(self.prepare())
            values = self.inputs(invoice)
            with patch("sales.fiscal_preparations.audit", side_effect=RuntimeError("Synthetic audit failure")):
                with self.assertRaises(RuntimeError):
                    prepare_fiscal_document(self.owner.pk, **values)
            self.assertFalse(FiscalDocumentPreparation.objects.exists())
        results = self.parallel([lambda: prepare_fiscal_document(self.owner.pk, **values)]*2)
        self.assertIsNotNone(results[0])
        self.assertEqual(results[0], results[1])
        with tenant_context(self.a):
            first = FiscalDocumentPreparation.objects.get(pk=results[0])
            with patch("sales.fiscal_preparations.audit", side_effect=RuntimeError("Synthetic audit failure")):
                with self.assertRaises(RuntimeError):
                    self.abandon(first)
            self.assertFalse(FiscalPreparationAbandonment.objects.exists())
        cancelled = self.parallel([lambda: self.abandon(first)]*2)
        self.assertEqual(sum(row is not None for row in cancelled), 1)
        replacements = self.parallel([lambda: prepare_fiscal_document(self.owner.pk, **self.inputs(invoice, previous_preparation_id=first.pk))]*2)
        self.assertEqual(sum(row is not None for row in replacements), 1)

    def test_postgresql_binding_immutable_records_and_runtime_complete_lifecycle(self):
        with tenant_context(self.a):
            invoice = self.issue(self.prepare())
            first = prepare_fiscal_document(self.owner.pk, **self.inputs(invoice))
            event = self.abandon(first)
            raw = {f.attname: getattr(first, f.attname) for f in first._meta.concrete_fields if f.name not in ("id", "created_at")}
            for changes in ({"source_digest": "a"*64}, {"kind": "standard"}, {"id": invoice.pk}, {"egs_preparation_id": uuid.uuid4()}, {"previous_preparation_id": uuid.uuid4()}):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    FiscalDocumentPreparation.objects.create(**(raw | {"id": uuid.uuid4(), "previous_preparation_id": first.pk, "operation_key": uuid.uuid4()} | changes))
            for table in ("sales_fiscaldocumentpreparation", "sales_fiscalpreparationabandonment"):
                for statement in (f"UPDATE {table} SET reason='changed'", f"DELETE FROM {table}"):
                    with self.assertRaises(IntegrityError), transaction.atomic(), connection.cursor() as cursor:
                        cursor.execute(statement)
            role = "qa_fiscal_"+uuid.uuid4().hex[:12]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(role)))
                grant_tenant_runtime(cursor, self.a.schema_name, role)
                cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(role)))
                cursor.execute(sql.SQL("GRANT SELECT ON public.directory_company TO {}").format(sql.Identifier(role)))
            try:
                with transaction.atomic(), connection.cursor() as cursor:
                    cursor.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
                    successor = prepare_fiscal_document(self.owner.pk, **self.inputs(invoice, previous_preparation_id=first.pk))
                    self.abandon(successor)
                for table in ("sales_fiscaldocumentpreparation", "sales_fiscalpreparationabandonment"):
                    with self.assertRaises(ProgrammingError), transaction.atomic(), connection.cursor() as cursor:
                        cursor.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
                        cursor.execute(f"DELETE FROM {table} WHERE false")
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
                    cursor.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))
            self.assertEqual(FiscalDocumentPreparation.objects.count(), 2)
            self.assertEqual(FiscalPreparationAbandonment.objects.count(), 2)

    def test_additive_migrations_preserve_invoice_unit_and_no_public_tables(self):
        with tenant_context(self.a):
            invoice = self.issue(self.prepare())
            executor = MigrationExecutor(connection)
            leaves = executor.loader.graph.leaf_nodes()
            try:
                executor.migrate([("sales", "0014_egs_preparation_guard")])
                self.assertEqual(Invoice.objects.get(pk=invoice.pk).snapshot_digest, invoice.snapshot_digest)
                self.assertEqual(EgsUnitPreparation.objects.get(pk=self.unit.pk).serial_id, self.unit.serial_id)
            finally:
                MigrationExecutor(connection).migrate(leaves)
            prepare_fiscal_document(self.owner.pk, **self.inputs(invoice))
        with connection.cursor() as cursor:
            for table in ("sales_fiscaldocumentpreparation", "sales_fiscalpreparationabandonment"):
                cursor.execute("SELECT to_regclass(%s)", ["public."+table])
                self.assertIsNone(cursor.fetchone()[0])
