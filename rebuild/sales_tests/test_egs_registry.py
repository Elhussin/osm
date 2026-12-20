import uuid
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction, IntegrityError, ProgrammingError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django_tenants.utils import tenant_context
from psycopg import sql
from access.models import Branch, RoleAssignment
from access.services import create_member, assign_role, grant_branch_access, revoke_role
from directory.db_roles import grant_tenant_runtime
from finance.services import save_fiscal_profile
from finance.models import FiscalProfileRevision, JournalEntry
from finance_tests.test_fiscal import data
from sales.models import EgsUnitPreparation, Invoice
from sales.egs_registry import prepare_egs_unit, egs_preparations_for
from workspace_tests import test_workspace as fixtures
from . import test_taxes as tax_fixtures


@override_settings(ALLOWED_HOSTS=["a.r05.test", "b.r05.test"], SECURE_SSL_REDIRECT=False, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class EgsRegistryTests(TransactionTestCase):
    setUp = fixtures.WorkspaceTests.setUp
    login = fixtures.WorkspaceTests.login
    parallel = tax_fixtures.RetailTaxTests.parallel

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def profile(self, version=0, **changes):
        return save_fiscal_profile(self.owner.pk, data=data(**changes), expected_version=version, operation_key=uuid.uuid4(), reason="Synthetic fiscal profile")

    def values(self, **changes):
        return dict(branch_id=self.branch.pk, code="UNIT-01", deployment_scope="test", manufacturer="Synthetic optics", model="Rebuild",
            expected_profile_version=1, operation_key=uuid.uuid4(), reason="Synthetic preparation") | changes

    def unit(self, actor_id=None, **changes):
        return prepare_egs_unit(actor_id or self.owner.pk, **self.values(**changes))

    def test_identity_scopes_replay_multiple_units_and_preserved_profile_history(self):
        with tenant_context(self.a):
            profile = self.profile()
            values = self.values()
            unit = prepare_egs_unit(self.owner.pk, **values)
            self.assertEqual(prepare_egs_unit(self.owner.pk, **values).pk, unit.pk)
            production = self.unit(deployment_scope="production")
            other = self.unit(code="UNIT-02")
            self.assertEqual((unit.company_id, unit.branch_id, unit.fiscal_profile_id, unit.vat_number), (self.a.pk, self.branch.pk, profile.pk, profile.vat_number))
            self.assertEqual(len({unit.pk, production.pk, other.pk}), 3)
            self.assertEqual(len({unit.serial_id, production.serial_id, other.serial_id}), 3)
            self.assertFalse(hasattr(unit, "certificate") or hasattr(unit, "counter") or hasattr(unit, "active"))
            self.assertEqual(egs_preparations_for(self.owner.pk).count(), 3)
            self.profile(version=1, vat_number="300000000000013")
            unit.refresh_from_db()
            self.assertEqual(unit.vat_number, profile.vat_number)
            self.assertEqual(prepare_egs_unit(self.owner.pk, **values).pk, unit.pk)
            with self.assertRaises(ValidationError):
                self.unit(code="STALE")
            fresh = self.unit(code="NEW-VAT", expected_profile_version=2)
            self.assertEqual(fresh.vat_number, "300000000000013")
            self.assertFalse(Invoice.objects.exists() or JournalEntry.objects.exists())

    def test_missing_unregistered_stale_and_invalid_inputs_fail_without_records(self):
        with tenant_context(self.a):
            with self.assertRaises(ValidationError):
                self.unit()
            self.profile(registration_status="unknown", vat_number="")
            with self.assertRaises(ValidationError):
                self.unit()
            self.profile(version=1, vat_number="100000000000001")
            with self.assertRaises(ValidationError):
                self.unit(expected_profile_version=2)
            self.profile(version=2)
            for changes in ({"code": "lowercase"}, {"deployment_scope": "active"}, {"manufacturer": "injected|value"}, {"model": "bad\u202ename"},
                {"expected_profile_version": True}, {"expected_profile_version": 2}, {"operation_key": "bad"}, {"reason": ""}):
                with self.subTest(changes=changes), self.assertRaises(ValidationError):
                    self.unit(**({"expected_profile_version": 3} | changes))
            self.assertFalse(EgsUnitPreparation.objects.exists())

    def test_composite_permissions_superuser_scope_and_replay_after_revocation(self):
        with tenant_context(self.a):
            self.profile()
            self.cashier.is_superuser = True
            self.cashier.save(update_fields=["is_superuser"])
            with self.assertRaises(PermissionDenied):
                self.unit(self.cashier.pk)
            with self.assertRaises(PermissionDenied):
                egs_preparations_for(self.cashier.pk)
            member = create_member(self.owner.pk, username="integration", password=fixtures.PASSWORD)
            grant = assign_role(self.owner.pk, user_id=member.pk, role_code="integration_admin")
            with self.assertRaises(PermissionDenied):
                egs_preparations_for(member.pk)
            assign_role(self.owner.pk, user_id=member.pk, role_code="accountant")
            grant_branch_access(self.owner.pk, user_id=member.pk, branch_id=self.branch.pk)
            self.assertEqual(egs_preparations_for(member.pk).count(), 0)
            with self.assertRaises(PermissionDenied):
                self.unit(member.pk)
            assign_role(self.owner.pk, user_id=member.pk, role_code="company_admin")
            values = self.values()
            prepare_egs_unit(member.pk, **values)
            revoke_role(self.owner.pk, assignment_id=grant.pk)
            with self.assertRaises(PermissionDenied):
                prepare_egs_unit(member.pk, **values)
        with tenant_context(self.b):
            foreign_branch = Branch.objects.get(code="MAIN").pk
            with self.assertRaises(PermissionDenied):
                egs_preparations_for(self.owner.pk)
            owner_b = get_user_model().objects.get(username="owner")
            self.assertEqual(egs_preparations_for(owner_b.pk).count(), 0)
            with self.assertRaises(PermissionDenied):
                self.unit(owner_b.pk)
        with tenant_context(self.a):
            with self.assertRaises(PermissionDenied):
                self.unit(branch_id=foreign_branch)
        with self.assertRaises(PermissionDenied):
            egs_preparations_for(self.owner.pk)

    def test_audit_rollback_and_same_key_or_code_concurrency(self):
        with tenant_context(self.a):
            self.profile()
            with patch("sales.egs_registry.audit", side_effect=RuntimeError("Synthetic failure")):
                with self.assertRaises(RuntimeError):
                    self.unit()
            self.assertFalse(EgsUnitPreparation.objects.exists())
        values = self.values()
        same = self.parallel([lambda: prepare_egs_unit(self.owner.pk, **values)]*2)
        self.assertIsNotNone(same[0])
        self.assertEqual(same[0], same[1])
        collision = self.parallel([lambda: self.unit(code="RACE")]*2)
        self.assertEqual(sum(item is not None for item in collision), 1)
        with tenant_context(self.a):
            with self.assertRaises(ValidationError):
                prepare_egs_unit(self.owner.pk, **(values | {"reason": "Changed"}))
            self.assertEqual(EgsUnitPreparation.objects.count(), 2)

    def test_postgresql_source_immutability_and_restricted_runtime(self):
        with tenant_context(self.a):
            self.profile()
            unit = self.unit()
            for action in (lambda: EgsUnitPreparation.objects.filter(pk=unit.pk).update(code="CHANGED"), lambda: EgsUnitPreparation.objects.filter(pk=unit.pk).delete()):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    action()
            raw = {field.attname: getattr(unit, field.attname) for field in unit._meta.concrete_fields if field.name not in ("id", "created_at")}
            for changes in ({"company_id": self.b.pk}, {"vat_number": "300000000000013"}, {"serial_id": uuid.UUID(int=0)}, {"model": "bad|model"}, {"deployment_scope": "active"}):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    EgsUnitPreparation.objects.create(**(raw | {"code": "INVALID", "serial_id": uuid.uuid4(), "operation_key": uuid.uuid4()} | changes))
            role = "qa_egs_"+uuid.uuid4().hex[:12]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(role)))
                grant_tenant_runtime(cursor, self.a.schema_name, role)
                cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(role)))
                cursor.execute(sql.SQL("GRANT SELECT ON public.directory_company TO {}").format(sql.Identifier(role)))
            try:
                with transaction.atomic(), connection.cursor() as cursor:
                    cursor.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
                    self.unit(code="RUNTIME")
                for statement in ("UPDATE sales_egsunitpreparation SET code=code WHERE false", "DELETE FROM sales_egsunitpreparation WHERE false"):
                    with self.assertRaises(ProgrammingError), transaction.atomic(), connection.cursor() as cursor:
                        cursor.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
                        cursor.execute(statement)
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
                    cursor.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))

    def test_additive_migration_preserves_fiscal_history_and_public_absence(self):
        with tenant_context(self.a):
            profile = self.profile()
            executor = MigrationExecutor(connection)
            leaves = executor.loader.graph.leaf_nodes()
            try:
                executor.migrate([("sales", "0012_validation_attempt_guard")])
                self.assertEqual(FiscalProfileRevision.objects.get(pk=profile.pk).vat_number, profile.vat_number)
            finally:
                MigrationExecutor(connection).migrate(leaves)
            self.assertEqual(FiscalProfileRevision.objects.get(pk=profile.pk).vat_number, profile.vat_number)
            self.unit()
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regclass('public.sales_egsunitpreparation')")
            self.assertIsNone(cursor.fetchone()[0])
