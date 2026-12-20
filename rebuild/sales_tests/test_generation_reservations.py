import uuid
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction, IntegrityError, ProgrammingError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django_tenants.utils import tenant_context
from psycopg import sql
from access.services import assign_role, revoke_role, revoke_branch_access
from directory.db_roles import grant_tenant_runtime
from finance.services import save_fiscal_profile
from finance_tests.test_fiscal import data
from sales.models import FiscalDocumentPreparation, FiscalPreparationAbandonment, FiscalGenerationReservation, FiscalGenerationClaim
from sales.fiscal_preparations import prepare_fiscal_document, fiscal_preparation_xml_candidate
from sales.fiscal_xml import FIRST_PIH
from sales.generation_reservations import reserve_generation_work, resume_generation_work, check_generation_claim, generation_reservations_for
from . import test_fiscal_preparations as fixtures


@override_settings(ALLOWED_HOSTS=["a.r05.test", "b.r05.test"], SECURE_SSL_REDIRECT=False, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class GenerationReservationTests(TransactionTestCase):
    setUp = fixtures.FiscalPreparationTests.setUp
    login = fixtures.FiscalPreparationTests.login
    get = fixtures.FiscalPreparationTests.get
    post = fixtures.FiscalPreparationTests.post
    profile = fixtures.FiscalPreparationTests.profile
    revision = fixtures.FiscalPreparationTests.revision
    quote = fixtures.FiscalPreparationTests.quote
    save = fixtures.FiscalPreparationTests.save
    action = fixtures.FiscalPreparationTests.action
    parallel = fixtures.FiscalPreparationTests.parallel
    setup_values = fixtures.FiscalPreparationTests.setup_values
    mapping = fixtures.FiscalPreparationTests.mapping
    confirmed = fixtures.FiscalPreparationTests.confirmed
    values = fixtures.FiscalPreparationTests.values
    prepare = fixtures.FiscalPreparationTests.prepare
    issue = fixtures.FiscalPreparationTests.issue
    make_unit = fixtures.FiscalPreparationTests.make_unit
    inputs = fixtures.FiscalPreparationTests.inputs
    effects = fixtures.FiscalPreparationTests.effects
    abandon = fixtures.FiscalPreparationTests.abandon

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def source(self):
        invoice = self.issue(self.prepare())
        return prepare_fiscal_document(self.owner.pk, **self.inputs(invoice))

    def reservation_values(self, preparation, **changes):
        return dict(preparation_id=preparation.pk, operation_key=uuid.uuid4(), reason="Synthetic persistent work slot") | changes

    def resume(self, reservation, version=1, **changes):
        return resume_generation_work(self.owner.pk, **(dict(reservation_id=reservation.pk, expected_version=version,
            operation_key=uuid.uuid4(), reason="Synthetic explicit recovery") | changes))

    def test_atomic_initial_claim_replay_no_counter_or_sdk_and_abandonment_blocked(self):
        with tenant_context(self.a), patch("sales.sdk_validation.subprocess.run") as sdk:
            preparation = self.source()
            before = self.effects()
            values = self.reservation_values(preparation)
            with patch("sales.generation_reservations.audit", side_effect=RuntimeError("Synthetic audit failure")):
                with self.assertRaises(RuntimeError):
                    reserve_generation_work(self.owner.pk, **values)
            self.assertFalse(FiscalGenerationReservation.objects.exists() or FiscalGenerationClaim.objects.exists())
            reservation = reserve_generation_work(self.owner.pk, **values)
            self.assertEqual(reserve_generation_work(self.owner.pk, **values).pk, reservation.pk)
            self.assertEqual(reservation.claims.get().version, 1)
            self.assertEqual(reservation.preparation_id, preparation.pk)
            self.assertFalse(hasattr(reservation, "counter") or hasattr(reservation, "previous_hash"))
            with self.assertRaises(ValidationError):
                self.abandon(preparation)
            with self.assertRaises(IntegrityError), transaction.atomic():
                FiscalPreparationAbandonment.objects.create(preparation=preparation, operation_key=uuid.uuid4(), payload_digest="a"*64,
                    reason="Forbidden raw cancellation", created_by=self.owner)
            with self.assertRaises(ValidationError):
                fiscal_preparation_xml_candidate(self.owner.pk, preparation_id=preparation.pk, counter=1, previous_hash=FIRST_PIH)
            self.assertEqual(before, self.effects())
            sdk.assert_not_called()

    def test_recovery_fences_old_workers_historical_replay_and_source_change_pause(self):
        with tenant_context(self.a):
            preparation = self.source()
            reservation = reserve_generation_work(self.owner.pk, **self.reservation_values(preparation))
            first = reservation.claims.get()
            key = uuid.uuid4()
            second = self.resume(reservation, operation_key=key)
            self.assertEqual((second.version, second.previous_claim_id), (2, first.pk))
            self.assertEqual(check_generation_claim(self.owner.pk, reservation_id=reservation.pk, claim_id=second.pk).pk, second.pk)
            with self.assertRaises(ValidationError):
                check_generation_claim(self.owner.pk, reservation_id=reservation.pk, claim_id=first.pk)
            with self.assertRaises(IntegrityError), transaction.atomic(), connection.cursor() as cursor:
                cursor.execute("SELECT sales_assert_generation_claim(%s,%s)", [reservation.pk, first.pk])
            third = self.resume(reservation, version=2)
            self.assertEqual(self.resume(reservation, operation_key=key).pk, second.pk)
            with self.assertRaises(ValidationError):
                check_generation_claim(self.owner.pk, reservation_id=reservation.pk, claim_id=second.pk)
            with self.assertRaises(ValidationError):
                self.resume(reservation, version=1)
            with self.assertRaises(ValidationError):
                self.resume(reservation, version=True)
            save_fiscal_profile(self.owner.pk, data=data(commercial_registration="1010101010"), expected_version=2, operation_key=uuid.uuid4(), reason="Synthetic updated source")
            with self.assertRaises(ValidationError):
                self.resume(reservation, version=3)
            with self.assertRaises(IntegrityError), transaction.atomic(), connection.cursor() as cursor:
                cursor.execute("SELECT sales_assert_generation_claim(%s,%s)", [reservation.pk, third.pk])
            self.assertEqual(reservation.claims.count(), 3)
            self.assertEqual(reservation.preparation_id, preparation.pk)

    def test_concurrent_reservation_and_recovery_compare_version_and_audit_rollback(self):
        with tenant_context(self.a):
            preparation = self.source()
            values = self.reservation_values(preparation)
        result = self.parallel([lambda: reserve_generation_work(self.owner.pk, **values)]*2)
        self.assertIsNotNone(result[0])
        self.assertEqual(result[0], result[1])
        with tenant_context(self.a):
            reservation = FiscalGenerationReservation.objects.get(pk=result[0])
        recovered = self.parallel([lambda: self.resume(reservation)]*2)
        self.assertEqual(sum(row is not None for row in recovered), 1)
        key = uuid.uuid4()
        same = self.parallel([lambda: self.resume(reservation, version=2, operation_key=key)]*2)
        self.assertIsNotNone(same[0])
        self.assertEqual(same[0], same[1])
        with tenant_context(self.a):
            with patch("sales.generation_reservations.audit", side_effect=RuntimeError("Synthetic audit failure")):
                with self.assertRaises(RuntimeError):
                    self.resume(reservation, version=3)
            self.assertEqual(reservation.claims.count(), 3)
            with self.assertRaises(ValidationError):
                self.resume(reservation, version=2, operation_key=key, reason="Changed")

    def test_production_rejected_and_unit_exclusivity_with_independent_unit(self):
        with tenant_context(self.a):
            test_unit = self.unit
            self.unit = self.make_unit(code="PROD", deployment_scope="production")
            production = self.source()
            with self.assertRaises(ValidationError):
                reserve_generation_work(self.owner.pk, **self.reservation_values(production))
            with self.assertRaises(IntegrityError), transaction.atomic():
                FiscalGenerationReservation.objects.create(preparation=production, egs_preparation=self.unit, operation_key=uuid.uuid4(), payload_digest="a"*64, reason="Forbidden production slot", created_by=self.owner)
            self.abandon(production)
            self.unit = test_unit
            first = prepare_fiscal_document(self.owner.pk, **self.inputs(production.invoice, previous_preparation_id=production.pk))
            reserve_generation_work(self.owner.pk, **self.reservation_values(first))
            self.order = self.confirmed()
            second = self.source()
            with self.assertRaises(ValidationError):
                reserve_generation_work(self.owner.pk, **self.reservation_values(second))
            self.abandon(second)
            self.unit = self.make_unit(code="INDEPENDENT")
            other = prepare_fiscal_document(self.owner.pk, **self.inputs(second.invoice, previous_preparation_id=second.pk))
            reserve_generation_work(self.owner.pk, **self.reservation_values(other))
            self.assertEqual(FiscalGenerationReservation.objects.count(), 2)

    def test_authorization_before_replay_recovery_and_cross_tenant_access(self):
        with tenant_context(self.a):
            preparation = self.source()
            values = self.reservation_values(preparation)
            self.cashier.is_superuser = True
            self.cashier.save(update_fields=["is_superuser"])
            with self.assertRaises(PermissionDenied):
                reserve_generation_work(self.cashier.pk, **values)
            grant = assign_role(self.owner.pk, user_id=self.cashier.pk, role_code="integration_admin")
            row = reserve_generation_work(self.cashier.pk, **values)
            revoke_role(self.owner.pk, assignment_id=grant.pk)
            for call in (lambda: reserve_generation_work(self.cashier.pk, **values),
                lambda: resume_generation_work(self.cashier.pk, reservation_id=row.pk, expected_version=1, operation_key=uuid.uuid4(), reason="Revoked")):
                with self.assertRaises(PermissionDenied):
                    call()
            assign_role(self.owner.pk, user_id=self.cashier.pk, role_code="integration_admin")
            revoke_branch_access(self.owner.pk, user_id=self.cashier.pk, branch_id=self.branch.pk)
            with self.assertRaises(PermissionDenied):
                reserve_generation_work(self.cashier.pk, **values)
        with tenant_context(self.b):
            owner_b = get_user_model().objects.get(username="owner")
            self.assertEqual(generation_reservations_for(owner_b.pk).count(), 0)
            with self.assertRaises(PermissionDenied):
                resume_generation_work(owner_b.pk, reservation_id=row.pk, expected_version=1, operation_key=uuid.uuid4(), reason="Foreign")

    def test_postgresql_initial_claim_chain_immutability_and_runtime_fence(self):
        with tenant_context(self.a):
            preparation = self.source()
            row = reserve_generation_work(self.owner.pk, **self.reservation_values(preparation))
            first = row.claims.get()
            with self.assertRaises(IntegrityError), transaction.atomic():
                FiscalGenerationClaim.objects.create(reservation=row, version=3, previous_claim=first, operation_key=uuid.uuid4(), payload_digest="a"*64, reason="Invalid jump", created_by=self.owner)
            self.unit = self.make_unit(code="OTHER")
            self.order = self.confirmed()
            other = self.source()
            with self.assertRaises(IntegrityError), transaction.atomic():
                FiscalGenerationReservation.objects.create(preparation=other, egs_preparation=self.unit, operation_key=uuid.uuid4(), payload_digest="a"*64, reason="Orphan slot", created_by=self.owner)
            self.assertEqual(FiscalGenerationReservation.objects.count(), 1)
            for table in ("sales_fiscalgenerationreservation", "sales_fiscalgenerationclaim"):
                for statement in (f"UPDATE {table} SET reason='changed'", f"DELETE FROM {table}"):
                    with self.assertRaises(IntegrityError), transaction.atomic(), connection.cursor() as cursor:
                        cursor.execute(statement)
            role = "qa_work_"+uuid.uuid4().hex[:12]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(role)))
                grant_tenant_runtime(cursor, self.a.schema_name, role)
                cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(role)))
                cursor.execute(sql.SQL("GRANT SELECT ON public.directory_company TO {}").format(sql.Identifier(role)))
            try:
                with transaction.atomic(), connection.cursor() as cursor:
                    cursor.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
                    runtime = reserve_generation_work(self.owner.pk, **self.reservation_values(other))
                    claim = self.resume(runtime)
                    check_generation_claim(self.owner.pk, reservation_id=runtime.pk, claim_id=claim.pk)
                for table in ("sales_fiscalgenerationreservation", "sales_fiscalgenerationclaim"):
                    with self.assertRaises(ProgrammingError), transaction.atomic(), connection.cursor() as cursor:
                        cursor.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
                        cursor.execute(f"DELETE FROM {table} WHERE false")
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
                    cursor.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))

    def test_additive_migration_preserves_preparation_identity_and_public_absence(self):
        with tenant_context(self.a):
            preparation = self.source()
            executor = MigrationExecutor(connection)
            leaves = executor.loader.graph.leaf_nodes()
            try:
                executor.migrate([("sales", "0016_fiscal_preparation_guards")])
                self.assertEqual(FiscalDocumentPreparation.objects.get(pk=preparation.pk).source_digest, preparation.source_digest)
            finally:
                MigrationExecutor(connection).migrate(leaves)
            row = reserve_generation_work(self.owner.pk, **self.reservation_values(preparation))
            self.assertEqual(row.preparation_id, preparation.pk)
        with connection.cursor() as cursor:
            for table in ("sales_fiscalgenerationreservation", "sales_fiscalgenerationclaim"):
                cursor.execute("SELECT to_regclass(%s)", ["public."+table])
                self.assertIsNone(cursor.fetchone()[0])
