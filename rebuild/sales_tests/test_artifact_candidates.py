import hashlib
import json
import base64
import re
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
from sales.artifact_candidates import stage_artifact_candidate, load_artifact_candidate
from sales.canonical_hash import InvoiceHash, CanonicalizerUnavailable
from sales.models import FiscalArtifactCandidate, FiscalGenerationHash
from sales.fiscal_xml import FIRST_PIH
from . import test_generation_hashes as hash_fixtures
from . import test_generation_inputs as input_fixtures
from . import test_generation_reservations as reservation_fixtures


class ArtifactCandidateTests(reservation_fixtures.GenerationReservationTests):
    slot = input_fixtures.GenerationInputTests.slot
    allocate = input_fixtures.GenerationInputTests.allocate
    prepared_input = hash_fixtures.GenerationHashTests.prepared_input
    result = hash_fixtures.GenerationHashTests.result
    record = hash_fixtures.GenerationHashTests.record

    def hashed(self, engine=None):
        reservation, claim, row = self.prepared_input()
        with patch("sales.generation_hashes.canonical_invoice_hash", side_effect=engine or self.result):
            saved = self.record(reservation, claim)
        return reservation, claim, row, saved

    def stage(self, reservation, claim, xml, **changes):
        return stage_artifact_candidate(self.owner.pk, **(dict(reservation_id=reservation.pk, claim_id=claim.pk, xml=xml,
            operation_key=uuid.uuid4(), reason="Synthetic unverified candidate") | changes))

    def actual_engine(self, xml, **kwargs):
        self.assertFalse(connection.in_atomic_block)
        root = Path(__file__).resolve().parents[2]
        command = ["docker", "compose", "--env-file", str(root/"rebuild/.env"), "-f", str(root/"rebuild/compose.yaml"),
            "exec", "-T", "web", "pdm", "run", "python", "manage.py", "canonical_invoice_hash", "--stdin"]
        process = subprocess.run(command, input=xml, capture_output=True, timeout=60, check=False)
        self.assertEqual(process.returncode, 0, "Actual Docker engine failed/unavailable; raw details suppressed")
        report = json.loads(process.stdout)
        self.assertEqual(report["status"], "passed")
        return InvoiceHash(**{key: report[key] for key in ("source_sha256", "canonical_sha256", "invoice_hash", "canonical_size", "engine_version", "engine_sha256")})

    def test_candidate_atomic_exact_bytes_multiple_attempts_replay_and_recovery(self):
        with tenant_context(self.a):
            reservation, claim, row, saved = self.hashed()
            before = self.effects()
            xml, key = bytes(row.unsigned_xml), uuid.uuid4()
            with patch("sales.artifact_candidates.canonical_invoice_hash", side_effect=self.result) as engine:
                with patch("sales.artifact_candidates.audit", side_effect=RuntimeError("Synthetic audit failure")):
                    with self.assertRaises(RuntimeError):
                        self.stage(reservation, claim, xml, operation_key=key)
                self.assertFalse(FiscalArtifactCandidate.objects.exists())
                candidate = self.stage(reservation, claim, xml, operation_key=key)
                calls = engine.call_count
                self.assertEqual(self.stage(reservation, claim, xml, operation_key=key).pk, candidate.pk)
                self.assertEqual(engine.call_count, calls)
                with self.assertRaises(ValidationError):
                    self.stage(reservation, claim, xml+b"\n", operation_key=key)
                other = self.stage(reservation, claim, xml+b"\n")
            self.assertEqual(bytes(candidate.xml), xml)
            self.assertEqual(candidate.raw_sha256, hashlib.sha256(xml).hexdigest())
            self.assertEqual(bytes(other.xml), xml+b"\n")
            self.assertNotEqual(candidate.raw_sha256, other.raw_sha256)
            self.assertEqual((candidate.verification_state, other.verification_state), ("unverified", "unverified"))
            newer = self.resume(reservation)
            with self.assertRaises(ValidationError):
                self.stage(reservation, claim, xml, operation_key=key)
            loaded = load_artifact_candidate(self.owner.pk, reservation_id=reservation.pk, claim_id=newer.pk, candidate_id=candidate.pk)
            self.assertEqual(bytes(loaded.xml), xml)
            self.assertEqual(self.effects(), before)

    def test_candidate_actual_engine_excluded_data_is_not_approval_and_tampering_rejected(self):
        with tenant_context(self.a):
            reservation, claim, row, saved = self.hashed(self.actual_engine)
            xml = bytes(row.unsigned_xml)
            qr = b'<cac:AdditionalDocumentReference><cbc:ID>QR</cbc:ID><cbc:DocumentDescription>Not a valid cryptographic QR</cbc:DocumentDescription></cac:AdditionalDocumentReference><cac:Signature><cbc:ID>Not a valid signature</cbc:ID></cac:Signature>'
            candidate_xml = xml.replace(b"</Invoice>", qr+b"</Invoice>")
            self.assertNotEqual(xml, candidate_xml)
            with patch("sales.artifact_candidates.canonical_invoice_hash", side_effect=self.actual_engine):
                candidate = self.stage(reservation, claim, candidate_xml)
                self.assertEqual(candidate.canonical_sha256, saved.canonical_sha256)
                self.assertEqual(candidate.verification_state, "unverified")
                self.assertEqual(bytes(candidate.xml), candidate_xml)
                changes = [xml.replace(str(reservation.preparation_id).encode(), str(uuid.uuid4()).encode()),
                    xml.replace(b'<cbc:UUID>1</cbc:UUID>', b'<cbc:UUID>2</cbc:UUID>'),
                    xml.replace(FIRST_PIH.encode(), base64.b64encode(b'x'*32)),
                    re.sub(rb'(<cbc:PayableAmount\b[^>]*>)[^<]+', rb'\g<1>99999.99', xml)]
                for changed in changes:
                    self.assertNotEqual(changed, xml)
                    with self.assertRaises(ValidationError):
                        self.stage(reservation, claim, changed)
            # Real secure parser is exercised before trying an unavailable engine.
            for invalid in (b'<!DOCTYPE Invoice [<!ENTITY x "forbidden">]><Invoice>&x;</Invoice>', b"<Invoice>"):
                with self.assertRaises(ValueError):
                    self.stage(reservation, claim, invalid, executable="missing")
            with self.assertRaises(CanonicalizerUnavailable):
                self.stage(reservation, claim, xml, executable="missing")
            with self.assertRaises(CanonicalizerUnavailable), transaction.atomic():
                self.stage(reservation, claim, xml)
            for invalid in ("not bytes", b"", b"x"*2_000_001):
                with self.assertRaises(ValidationError):
                    self.stage(reservation, claim, invalid)
            self.assertEqual(FiscalArtifactCandidate.objects.count(), 1)

    def test_candidate_rechecks_live_claim_and_actor_after_engine_and_cross_tenant(self):
        with tenant_context(self.a):
            reservation, claim, row, saved = self.hashed()
            xml = bytes(row.unsigned_xml)
            def recover(value, **kwargs):
                result = self.result(value)
                self.resume(reservation)
                return result
            with patch("sales.artifact_candidates.canonical_invoice_hash", side_effect=recover):
                with self.assertRaises(ValidationError):
                    self.stage(reservation, claim, xml)
            current = reservation.claims.order_by("-version").first()
            grant = assign_role(self.owner.pk, user_id=self.cashier.pk, role_code="integration_admin")
            kwargs = dict(reservation_id=reservation.pk, claim_id=current.pk, xml=xml, operation_key=uuid.uuid4(), reason="Synthetic revoked actor")
            def revoke(value, **options):
                result = self.result(value)
                revoke_role(self.owner.pk, assignment_id=grant.pk)
                return result
            with patch("sales.artifact_candidates.canonical_invoice_hash", side_effect=revoke):
                with self.assertRaises(PermissionDenied):
                    stage_artifact_candidate(self.cashier.pk, **kwargs)
            self.assertFalse(FiscalArtifactCandidate.objects.exists())
            self.cashier.is_superuser = True
            self.cashier.save(update_fields=["is_superuser"])
            with patch("sales.artifact_candidates.canonical_invoice_hash") as engine:
                with self.assertRaises(PermissionDenied):
                    stage_artifact_candidate(self.cashier.pk, **kwargs)
                engine.assert_not_called()
            with patch("sales.artifact_candidates.canonical_invoice_hash", side_effect=self.result):
                candidate = self.stage(reservation, current, xml)
        with tenant_context(self.b):
            with self.assertRaises(PermissionDenied):
                load_artifact_candidate(self.owner.pk, reservation_id=reservation.pk, claim_id=current.pk, candidate_id=candidate.pk)

    def test_candidate_concurrent_same_key_single_saved_result(self):
        with tenant_context(self.a):
            reservation, claim, row, saved = self.hashed()
        key = uuid.uuid4()
        with patch("sales.artifact_candidates.canonical_invoice_hash", side_effect=self.result):
            results = self.parallel([lambda: self.stage(reservation, claim, bytes(row.unsigned_xml), operation_key=key)]*2)
        self.assertIsNotNone(results[0])
        self.assertEqual(results[0], results[1])
        with tenant_context(self.a):
            self.assertEqual(FiscalArtifactCandidate.objects.count(), 1)

    def test_candidate_sql_binding_immutability_and_restricted_runtime(self):
        with tenant_context(self.a):
            reservation, claim, row, saved = self.hashed()
            xml = bytes(row.unsigned_xml)
            base = dict(generation_hash=saved, recorded_claim=claim, xml=xml, raw_sha256=hashlib.sha256(xml).hexdigest(),
                canonical_sha256=saved.canonical_sha256, engine_version="20914", engine_sha256="a"*64,
                operation_key=uuid.uuid4(), payload_digest="a"*64, reason="Synthetic raw candidate", created_by=self.owner)
            for change in (dict(raw_sha256="b"*64), dict(canonical_sha256="b"*64), dict(xml=b""), dict(engine_version="bad"), dict(engine_sha256="bad")):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    FiscalArtifactCandidate.objects.create(**(base | change))
            claim = self.resume(reservation)
            with self.assertRaises(IntegrityError), transaction.atomic():
                FiscalArtifactCandidate.objects.create(**base)
            role = "qa_candidate_"+uuid.uuid4().hex[:12]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(role)))
                grant_tenant_runtime(cursor, self.a.schema_name, role)
                cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(role)))
                cursor.execute(sql.SQL("GRANT SELECT ON public.directory_company TO {}").format(sql.Identifier(role)))
            try:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(role)))
                try:
                    with patch("sales.artifact_candidates.canonical_invoice_hash", side_effect=self.result):
                        candidate = self.stage(reservation, claim, xml)
                    self.assertEqual(load_artifact_candidate(self.owner.pk, reservation_id=reservation.pk, claim_id=claim.pk, candidate_id=candidate.pk).pk, candidate.pk)
                    with self.assertRaises(ProgrammingError), transaction.atomic(), connection.cursor() as cursor:
                        cursor.execute("DELETE FROM sales_fiscalartifactcandidate WHERE false")
                finally:
                    with connection.cursor() as cursor:
                        cursor.execute("RESET ROLE")
                for statement in ("UPDATE sales_fiscalartifactcandidate SET reason='changed'", "DELETE FROM sales_fiscalartifactcandidate"):
                    with self.assertRaises(IntegrityError), transaction.atomic(), connection.cursor() as cursor:
                        cursor.execute(statement)
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
                    cursor.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))

    def test_candidate_additive_migration_preserves_hash_and_public_absence(self):
        with tenant_context(self.a):
            reservation, claim, row, saved = self.hashed()
            executor = MigrationExecutor(connection)
            leaves = executor.loader.graph.leaf_nodes()
            try:
                executor.migrate([("sales", "0022_generation_hash_guards")])
                self.assertEqual(FiscalGenerationHash.objects.get().pk, saved.pk)
            finally:
                MigrationExecutor(connection).migrate(leaves)
            with patch("sales.artifact_candidates.canonical_invoice_hash", side_effect=self.result):
                self.stage(reservation, claim, bytes(row.unsigned_xml))
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regclass('public.sales_fiscalartifactcandidate')")
            self.assertIsNone(cursor.fetchone()[0])
