import hashlib
import uuid
from unittest.mock import patch
from xml.etree import ElementTree as ET
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction, IntegrityError, ProgrammingError
from django.db.migrations.executor import MigrationExecutor
from django_tenants.utils import tenant_context
from psycopg import sql
from access.services import assign_role, revoke_role, revoke_branch_access
from directory.db_roles import grant_tenant_runtime
from sales.models import FiscalGenerationInput, FiscalGenerationReservation
from sales.generation_inputs import allocate_generation_input, load_generation_input
from sales.generation_reservations import reserve_generation_work
from sales.fiscal_xml import FIRST_PIH, NS
from . import test_generation_reservations as reservation_fixtures


class GenerationInputTests(reservation_fixtures.GenerationReservationTests):
    """Retains the reservation regression contract as well as new input cases."""

    def slot(self):
        preparation = self.source()
        reservation = reserve_generation_work(self.owner.pk, **self.reservation_values(preparation))
        return reservation, reservation.claims.get()

    def allocate(self, reservation, claim, **changes):
        return allocate_generation_input(self.owner.pk, **(dict(reservation_id=reservation.pk, claim_id=claim.pk,
            operation_key=uuid.uuid4(), reason="Synthetic fixed unsigned input") | changes))

    def test_input_atomic_exact_bytes_and_recovery_without_reallocation(self):
        with tenant_context(self.a), patch("sales.sdk_validation.subprocess.run") as sdk:
            reservation, claim = self.slot()
            before = self.effects()
            key = uuid.uuid4()
            with patch("sales.generation_inputs.audit", side_effect=RuntimeError("Synthetic audit rollback")):
                with self.assertRaises(RuntimeError):
                    self.allocate(reservation, claim, operation_key=key)
            self.assertFalse(FiscalGenerationInput.objects.exists())
            row = self.allocate(reservation, claim, operation_key=key)
            self.assertEqual(self.allocate(reservation, claim, operation_key=key).pk, row.pk)
            xml = bytes(row.unsigned_xml)
            root = ET.fromstring(xml)
            self.assertEqual(row.source_sha256, hashlib.sha256(xml).hexdigest())
            self.assertEqual((row.counter, row.previous_hash), (1, FIRST_PIH))
            self.assertEqual(root.findtext("cbc:UUID", namespaces=NS), str(reservation.preparation_id))
            self.assertEqual(root.findtext("cac:AdditionalDocumentReference/cbc:UUID", namespaces=NS), "1")
            self.assertIsNone(root.find("cac:Signature", NS))
            with self.assertRaises(ValidationError):
                self.allocate(reservation, claim)
            recovered = self.resume(reservation)
            with self.assertRaises(ValidationError):
                self.allocate(reservation, claim, operation_key=key)
            with self.assertRaises(ValidationError):
                load_generation_input(self.owner.pk, reservation_id=reservation.pk, claim_id=claim.pk)
            loaded = load_generation_input(self.owner.pk, reservation_id=reservation.pk, claim_id=recovered.pk)
            self.assertEqual((loaded.pk, bytes(loaded.unsigned_xml)), (row.pk, xml))
            self.assertEqual(FiscalGenerationInput.objects.count(), 1)
            self.assertEqual(self.effects(), before)
            sdk.assert_not_called()

    def test_input_permissions_rechecked_for_replay_and_recovery(self):
        with tenant_context(self.a):
            reservation, claim = self.slot()
            self.cashier.is_superuser = True
            self.cashier.save(update_fields=["is_superuser"])
            kwargs = dict(reservation_id=reservation.pk, claim_id=claim.pk, operation_key=uuid.uuid4(), reason="Synthetic authorization")
            with self.assertRaises(PermissionDenied):
                allocate_generation_input(self.cashier.pk, **kwargs)
            grant = assign_role(self.owner.pk, user_id=self.cashier.pk, role_code="integration_admin")
            row = allocate_generation_input(self.cashier.pk, **kwargs)
            revoke_role(self.owner.pk, assignment_id=grant.pk)
            with self.assertRaises(PermissionDenied):
                allocate_generation_input(self.cashier.pk, **kwargs)
            with self.assertRaises(PermissionDenied):
                load_generation_input(self.cashier.pk, reservation_id=reservation.pk, claim_id=claim.pk)
            self.assertEqual(FiscalGenerationInput.objects.get().pk, row.pk)
            with self.assertRaises(PermissionDenied):
                load_generation_input(self.owner.pk, reservation_id=uuid.uuid4(), claim_id=claim.pk)
        with tenant_context(self.b):
            with self.assertRaises(PermissionDenied):
                load_generation_input(self.owner.pk, reservation_id=reservation.pk, claim_id=claim.pk)

    def test_input_concurrent_allocation_and_stale_claim_rejected_by_sql(self):
        with tenant_context(self.a):
            reservation, claim = self.slot()
        key = uuid.uuid4()
        results = self.parallel([lambda: self.allocate(reservation, claim, operation_key=key)]*2)
        self.assertIsNotNone(results[0])
        self.assertEqual(results[0], results[1])
        with tenant_context(self.a):
            row = FiscalGenerationInput.objects.get()
            self.assertEqual(row.pk, results[0])
            self.resume(reservation)
            values = self.raw(row)
            for changed in (dict(allocated_claim=claim), dict(counter=2), dict(previous_hash="A"*44), dict(source_sha256="a"*64), dict(unsigned_xml=b"")):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    FiscalGenerationInput.objects.create(**(values | changed))

    def raw(self, row):
        return dict(reservation=row.reservation, allocated_claim=row.allocated_claim, counter=1, previous_hash=FIRST_PIH,
            unsigned_xml=bytes(row.unsigned_xml), source_sha256=row.source_sha256, operation_key=uuid.uuid4(),
            payload_digest="a"*64, reason="Synthetic raw invariant", created_by=self.owner)

    def test_input_postgresql_guards_and_restricted_runtime(self):
        with tenant_context(self.a):
            reservation, claim = self.slot()
            # Check guard errors on an empty input table, not hidden behind uniqueness.
            xml = b"<synthetic/>"
            base = dict(reservation=reservation, allocated_claim=claim, counter=1, previous_hash=FIRST_PIH,
                unsigned_xml=xml, source_sha256=hashlib.sha256(xml).hexdigest(), operation_key=uuid.uuid4(),
                payload_digest="a"*64, reason="Synthetic invalid inputs", created_by=self.owner)
            for changed in (dict(counter=2), dict(previous_hash="A"*44), dict(source_sha256="a"*64), dict(unsigned_xml=b""), dict(reason=" ")):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    FiscalGenerationInput.objects.create(**(base | changed))
            role = "qa_input_"+uuid.uuid4().hex[:12]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(role)))
                grant_tenant_runtime(cursor, self.a.schema_name, role)
                cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(role)))
                cursor.execute(sql.SQL("GRANT SELECT ON public.directory_company TO {}").format(sql.Identifier(role)))
            try:
                with transaction.atomic(), connection.cursor() as cursor:
                    cursor.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
                    row = self.allocate(reservation, claim)
                    self.assertEqual(load_generation_input(self.owner.pk, reservation_id=reservation.pk, claim_id=claim.pk).pk, row.pk)
                for statement in ("UPDATE sales_fiscalgenerationinput SET reason='changed'", "DELETE FROM sales_fiscalgenerationinput"):
                    with self.assertRaises(IntegrityError), transaction.atomic(), connection.cursor() as cursor:
                        cursor.execute(statement)
                    with self.assertRaises(ProgrammingError), transaction.atomic(), connection.cursor() as cursor:
                        cursor.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
                        cursor.execute(statement+" WHERE false")
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
                    cursor.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))

    def test_input_additive_migration_retains_reservation_and_no_public_table(self):
        with tenant_context(self.a):
            reservation, claim = self.slot()
            executor = MigrationExecutor(connection)
            leaves = executor.loader.graph.leaf_nodes()
            try:
                executor.migrate([("sales", "0018_generation_reservation_guards")])
                self.assertEqual(FiscalGenerationReservation.objects.get().pk, reservation.pk)
            finally:
                MigrationExecutor(connection).migrate(leaves)
            self.allocate(reservation, claim)
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regclass('public.sales_fiscalgenerationinput')")
            self.assertIsNone(cursor.fetchone()[0])
