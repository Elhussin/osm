import base64
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import subprocess
import uuid
from unittest.mock import patch
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction, IntegrityError, ProgrammingError
from django.db.migrations.executor import MigrationExecutor
from django_tenants.utils import tenant_context
from psycopg import sql
from access.services import assign_role, revoke_role
from directory.db_roles import grant_tenant_runtime
from sales.canonical_hash import InvoiceHash, CanonicalizerUnavailable
from sales.generation_hashes import record_generation_hash, load_generation_hash
from sales.models import FiscalGenerationHash, FiscalGenerationInput
from . import test_generation_inputs as input_fixtures


class GenerationHashTests(input_fixtures.GenerationInputTests):
    def prepared_input(self):
        reservation, claim = self.slot()
        row = self.allocate(reservation, claim)
        return reservation, claim, row

    def result(self, xml, **kwargs):
        self.assertFalse(connection.in_atomic_block, "No database lock may span the engine")
        # Storage boundary stub only; actual engine is verified separately below.
        digest = hashlib.sha256(b"synthetic canonical boundary result").digest()
        return InvoiceHash(hashlib.sha256(xml).hexdigest(), digest.hex(), base64.b64encode(digest).decode(), 123, "20914", "a"*64)

    def record(self, reservation, claim, **changes):
        return record_generation_hash(self.owner.pk, **(dict(reservation_id=reservation.pk, claim_id=claim.pk,
            operation_key=uuid.uuid4(), reason="Synthetic canonical result") | changes))

    def test_hash_atomic_replay_recovery_failures_and_exact_input_binding(self):
        with tenant_context(self.a):
            reservation, claim, row = self.prepared_input()
            before = self.effects()
            with self.assertRaises(CanonicalizerUnavailable), transaction.atomic():
                self.record(reservation, claim)
            with patch("sales.generation_hashes.canonical_invoice_hash", side_effect=CanonicalizerUnavailable("Missing engine")):
                with self.assertRaises(CanonicalizerUnavailable):
                    self.record(reservation, claim)
            for change in (dict(source_sha256="b"*64), dict(invoice_hash="A"*44), dict(canonical_size=0), dict(engine_version="invalid"), dict(engine_sha256="bad")):
                with patch("sales.generation_hashes.canonical_invoice_hash", return_value=replace(self.result(bytes(row.unsigned_xml)), **change)):
                    with self.assertRaises(CanonicalizerUnavailable):
                        self.record(reservation, claim)
            self.assertFalse(FiscalGenerationHash.objects.exists())
            key = uuid.uuid4()
            with patch("sales.generation_hashes.canonical_invoice_hash", side_effect=self.result) as engine:
                with patch("sales.generation_hashes.audit", side_effect=RuntimeError("Synthetic audit rollback")):
                    with self.assertRaises(RuntimeError):
                        self.record(reservation, claim, operation_key=key)
                self.assertFalse(FiscalGenerationHash.objects.exists())
                saved = self.record(reservation, claim, operation_key=key)
                calls = engine.call_count
                self.assertEqual(self.record(reservation, claim, operation_key=key).pk, saved.pk)
                self.assertEqual(engine.call_count, calls)
                self.assertEqual(engine.call_args.args[0], bytes(row.unsigned_xml))
                with self.assertRaises(ValidationError):
                    self.record(reservation, claim)
            newer = self.resume(reservation)
            with self.assertRaises(ValidationError):
                self.record(reservation, claim, operation_key=key)
            self.assertEqual(load_generation_hash(self.owner.pk, reservation_id=reservation.pk, claim_id=newer.pk).pk, saved.pk)
            self.assertEqual(self.effects(), before)

    def test_hash_rechecks_claim_and_permissions_after_engine_before_insert(self):
        with tenant_context(self.a):
            reservation, claim, row = self.prepared_input()
            def recover(xml, **kwargs):
                result = self.result(xml)
                self.resume(reservation)
                return result
            with patch("sales.generation_hashes.canonical_invoice_hash", side_effect=recover):
                with self.assertRaises(ValidationError):
                    self.record(reservation, claim)
            self.assertFalse(FiscalGenerationHash.objects.exists())
            current = reservation.claims.order_by("-version").first()
            grant = assign_role(self.owner.pk, user_id=self.cashier.pk, role_code="integration_admin")
            def revoke(xml, **kwargs):
                result = self.result(xml)
                revoke_role(self.owner.pk, assignment_id=grant.pk)
                return result
            kwargs = dict(reservation_id=reservation.pk, claim_id=current.pk, operation_key=uuid.uuid4(), reason="Synthetic revocation during engine")
            with patch("sales.generation_hashes.canonical_invoice_hash", side_effect=revoke):
                with self.assertRaises(PermissionDenied):
                    record_generation_hash(self.cashier.pk, **kwargs)
            self.assertFalse(FiscalGenerationHash.objects.exists())
            with patch("sales.generation_hashes.canonical_invoice_hash") as engine:
                with self.assertRaises(PermissionDenied):
                    record_generation_hash(self.cashier.pk, **kwargs)
                engine.assert_not_called()
        with tenant_context(self.b):
            with self.assertRaises(PermissionDenied):
                load_generation_hash(self.owner.pk, reservation_id=reservation.pk, claim_id=current.pk)

    def test_hash_concurrent_same_key_and_conflicting_key(self):
        with tenant_context(self.a):
            reservation, claim, row = self.prepared_input()
        key = uuid.uuid4()
        with patch("sales.generation_hashes.canonical_invoice_hash", side_effect=self.result):
            results = self.parallel([lambda: self.record(reservation, claim, operation_key=key)]*2)
        self.assertIsNotNone(results[0])
        self.assertEqual(results[0], results[1])
        with tenant_context(self.a):
            self.assertEqual(FiscalGenerationHash.objects.count(), 1)
            with patch("sales.generation_hashes.canonical_invoice_hash") as engine:
                with self.assertRaises(ValidationError):
                    self.record(reservation, claim)
                engine.assert_not_called()

    def test_hash_sql_guard_formats_source_claim_immutability_and_runtime(self):
        with tenant_context(self.a):
            reservation, claim, row = self.prepared_input()
            result = self.result(bytes(row.unsigned_xml))
            values = dict(generation_input=row, recorded_claim=claim, source_sha256=row.source_sha256,
                canonical_sha256=result.canonical_sha256, invoice_hash=result.invoice_hash, canonical_size=123,
                engine_version="20914", engine_sha256="a"*64, algorithm=result.algorithm,
                operation_key=uuid.uuid4(), payload_digest="a"*64, reason="Synthetic SQL guard", created_by=self.owner)
            for change in (dict(source_sha256="b"*64), dict(canonical_sha256="nothex"), dict(invoice_hash="A"*43+"="),
                dict(canonical_size=0), dict(engine_version="invalid"), dict(engine_sha256="invalid"), dict(algorithm="other")):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    FiscalGenerationHash.objects.create(**(values | change))
            claim = self.resume(reservation)
            with self.assertRaises(IntegrityError), transaction.atomic():
                FiscalGenerationHash.objects.create(**values)
            role = "qa_hash_"+uuid.uuid4().hex[:12]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(role)))
                grant_tenant_runtime(cursor, self.a.schema_name, role)
                cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(role)))
                cursor.execute(sql.SQL("GRANT SELECT ON public.directory_company TO {}").format(sql.Identifier(role)))
            try:
                # SET ROLE session-level so the service can start outside atomic.
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(role)))
                try:
                    with patch("sales.generation_hashes.canonical_invoice_hash", side_effect=self.result):
                        saved = self.record(reservation, claim)
                    self.assertEqual(load_generation_hash(self.owner.pk, reservation_id=reservation.pk, claim_id=claim.pk).pk, saved.pk)
                    with self.assertRaises(ProgrammingError), transaction.atomic(), connection.cursor() as cursor:
                        cursor.execute("DELETE FROM sales_fiscalgenerationhash WHERE false")
                finally:
                    with connection.cursor() as cursor:
                        cursor.execute("RESET ROLE")
                for statement in ("UPDATE sales_fiscalgenerationhash SET reason='changed'", "DELETE FROM sales_fiscalgenerationhash"):
                    with self.assertRaises(IntegrityError), transaction.atomic(), connection.cursor() as cursor:
                        cursor.execute(statement)
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
                    cursor.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))

    def test_hash_actual_docker_engine_and_additive_migration(self):
        with tenant_context(self.a):
            reservation, claim, row = self.prepared_input()
            executor = MigrationExecutor(connection)
            leaves = executor.loader.graph.leaf_nodes()
            try:
                executor.migrate([("sales", "0020_generation_input_guards")])
                self.assertEqual(bytes(FiscalGenerationInput.objects.get(pk=row.pk).unsigned_xml), bytes(row.unsigned_xml))
            finally:
                MigrationExecutor(connection).migrate(leaves)
            def actual_engine(xml, **kwargs):
                self.assertFalse(connection.in_atomic_block)
                root = Path(__file__).resolve().parents[2]
                command = ["docker", "compose", "--env-file", str(root/"rebuild/.env"), "-f", str(root/"rebuild/compose.yaml"),
                    "exec", "-T", "web", "pdm", "run", "python", "manage.py", "canonical_invoice_hash", "--stdin"]
                process = subprocess.run(command, input=xml, capture_output=True, timeout=60, check=False)
                self.assertEqual(process.returncode, 0, "Actual Docker engine unavailable/failed; raw details suppressed")
                report = json.loads(process.stdout)
                self.assertEqual(report["status"], "passed")
                return InvoiceHash(**{key: report[key] for key in ("source_sha256", "canonical_sha256", "invoice_hash", "canonical_size", "engine_version", "engine_sha256")})
            with patch("sales.generation_hashes.canonical_invoice_hash", side_effect=actual_engine):
                saved = self.record(reservation, claim)
            self.assertEqual(saved.source_sha256, hashlib.sha256(bytes(row.unsigned_xml)).hexdigest())
            self.assertEqual(saved.invoice_hash, base64.b64encode(bytes.fromhex(saved.canonical_sha256)).decode())
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regclass('public.sales_fiscalgenerationhash')")
            self.assertIsNone(cursor.fetchone()[0])
