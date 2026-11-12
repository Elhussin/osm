from copy import deepcopy
from datetime import date
from pathlib import Path
import uuid
from unittest.mock import patch
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction, IntegrityError, ProgrammingError
from django.db.migrations.executor import MigrationExecutor
from django_tenants.utils import tenant_context
from psycopg import sql
from access.services import assign_role, revoke_role
from directory.db_roles import grant_tenant_runtime
from sales.artifact_validation import record_artifact_validation, artifact_validations_for
from sales.sdk_validation import SDKResult, SDKUnavailable, validate_xml
from sales.models import FiscalArtifactValidation, FiscalArtifactCandidate
from sales.fiscal_preparations import prepare_fiscal_document
from sales.generation_reservations import reserve_generation_work
from sales.fiscal_xml import FIRST_PIH
from .fiscal_fixtures import commercial_buyer
from . import test_artifact_candidates as candidate_fixtures
from . import test_generation_reservations as reservation_fixtures


class ArtifactValidationTests(reservation_fixtures.GenerationReservationTests):
    slot = candidate_fixtures.ArtifactCandidateTests.slot
    allocate = candidate_fixtures.ArtifactCandidateTests.allocate
    prepared_input = candidate_fixtures.ArtifactCandidateTests.prepared_input
    result = candidate_fixtures.ArtifactCandidateTests.result
    record = candidate_fixtures.ArtifactCandidateTests.record
    hashed = candidate_fixtures.ArtifactCandidateTests.hashed
    stage = candidate_fixtures.ArtifactCandidateTests.stage
    actual_engine = candidate_fixtures.ArtifactCandidateTests.actual_engine

    def candidate(self):
        reservation, claim, row, saved = self.hashed()
        with patch("sales.artifact_candidates.canonical_invoice_hash", side_effect=self.result):
            candidate = self.stage(reservation, claim, bytes(row.unsigned_xml))
        return reservation, claim, candidate

    def valid_sdk(self, xml, **kwargs):
        self.assertFalse(connection.in_atomic_block)
        return SDKResult(0, "PASSED", {k: "PASSED" for k in ("XSD", "EN", "KSA", "PIH", "QR", "SIGNATURE")}, (), True), dict(version="3.0.8", sha256={k: "a"*64 for k in ("cli", "xsd", "en", "ksa", "usage", "xsd_tree")})

    def verify(self, reservation, claim, candidate, **changes):
        return record_artifact_validation(self.owner.pk, **(dict(reservation_id=reservation.pk, claim_id=claim.pk,
            candidate_id=candidate.pk, sdk_root="synthetic-sdk", java="synthetic-java", operation_key=uuid.uuid4(), reason="Synthetic exact-byte validation") | changes))

    def test_diagnostic_statuses_required_stages_exact_bytes_replay_and_rollback(self):
        with tenant_context(self.a):
            reservation, claim, candidate = self.candidate()
            before, key = self.effects(), uuid.uuid4()
            with self.assertRaises(SDKUnavailable), transaction.atomic():
                self.verify(reservation, claim, candidate)
            with self.assertRaises(ValidationError):
                self.verify(reservation, claim, candidate, certificate="raw/private/path!")
            with patch("sales.artifact_validation.validate_xml", side_effect=self.valid_sdk) as sdk:
                with patch("sales.artifact_validation.audit", side_effect=RuntimeError("Synthetic rollback")):
                    with self.assertRaises(RuntimeError):
                        self.verify(reservation, claim, candidate, operation_key=key)
                self.assertFalse(FiscalArtifactValidation.objects.exists())
                passed = self.verify(reservation, claim, candidate, operation_key=key)
                count = sdk.call_count
                self.assertEqual(self.verify(reservation, claim, candidate, operation_key=key).pk, passed.pk)
                self.assertEqual(sdk.call_count, count)
                self.assertEqual(sdk.call_args.args[0], bytes(candidate.xml))
                self.assertEqual(sdk.call_args.kwargs["previous_hash"], FIRST_PIH)
                self.assertFalse(passed.report["can_finalize"] or passed.report["certificate_trust_verified"])
                with self.assertRaises(ValidationError):
                    self.verify(reservation, claim, candidate, operation_key=key, reason="Changed operation")
            result, metadata = self.valid_sdk(bytes(candidate.xml))
            for stage in ("QR", "SIGNATURE", "XSD", "PIH"):
                stages = result.stages.copy(); stages.pop(stage)
                with patch("sales.artifact_validation.validate_xml", return_value=(SDKResult(0, "PASSED", stages, (), True), metadata)):
                    self.assertEqual(self.verify(reservation, claim, candidate).report["status"], "failed")
            with patch("sales.artifact_validation.validate_xml", side_effect=SDKUnavailable("Synthetic unavailable")):
                blocked = self.verify(reservation, claim, candidate)
                self.assertEqual((blocked.report["status"], blocked.report["sdk_hashes"]), ("blocked", {}))
            with patch("sales.artifact_validation.validate_xml", return_value=(result, {})):
                self.assertEqual(self.verify(reservation, claim, candidate).report["status"], "blocked")
            self.assertEqual(self.effects(), before)
            self.assertEqual(candidate.verification_state, "unverified")

    def test_validation_rechecks_claim_and_role_after_sdk_and_cross_tenant(self):
        with tenant_context(self.a):
            reservation, claim, candidate = self.candidate()
            def recover(xml, **kwargs):
                result = self.valid_sdk(xml)
                self.resume(reservation)
                return result
            with patch("sales.artifact_validation.validate_xml", side_effect=recover):
                with self.assertRaises(ValidationError):
                    self.verify(reservation, claim, candidate)
            claim = reservation.claims.order_by("-version").first()
            grant = assign_role(self.owner.pk, user_id=self.cashier.pk, role_code="integration_admin")
            values = dict(reservation_id=reservation.pk, claim_id=claim.pk, candidate_id=candidate.pk, sdk_root="synthetic", java="synthetic",
                operation_key=uuid.uuid4(), reason="Synthetic revoked worker")
            def revoke(xml, **kwargs):
                result = self.valid_sdk(xml)
                revoke_role(self.owner.pk, assignment_id=grant.pk)
                return result
            with patch("sales.artifact_validation.validate_xml", side_effect=revoke):
                with self.assertRaises(PermissionDenied):
                    record_artifact_validation(self.cashier.pk, **values)
            self.assertFalse(FiscalArtifactValidation.objects.exists())
            with patch("sales.artifact_validation.validate_xml") as sdk:
                with self.assertRaises(PermissionDenied):
                    record_artifact_validation(self.cashier.pk, **values)
                sdk.assert_not_called()
            with patch("sales.artifact_validation.validate_xml", side_effect=self.valid_sdk):
                saved = self.verify(reservation, claim, candidate)
            newer = self.resume(reservation, version=2)
            self.assertEqual(artifact_validations_for(self.owner.pk, reservation_id=reservation.pk, claim_id=newer.pk, candidate_id=candidate.pk).get().pk, saved.pk)
            with self.assertRaises(ValidationError):
                artifact_validations_for(self.owner.pk, reservation_id=reservation.pk, claim_id=claim.pk, candidate_id=candidate.pk)
        with tenant_context(self.b):
            with self.assertRaises(PermissionDenied):
                artifact_validations_for(self.owner.pk, reservation_id=reservation.pk, claim_id=newer.pk, candidate_id=candidate.pk)

    def test_validation_concurrency_same_key_and_new_attempt(self):
        with tenant_context(self.a):
            reservation, claim, candidate = self.candidate()
        key = uuid.uuid4()
        with patch("sales.artifact_validation.validate_xml", side_effect=self.valid_sdk):
            results = self.parallel([lambda: self.verify(reservation, claim, candidate, operation_key=key)]*2)
        self.assertIsNotNone(results[0]); self.assertEqual(results[0], results[1])
        with tenant_context(self.a), patch("sales.artifact_validation.validate_xml", side_effect=self.valid_sdk):
            self.verify(reservation, claim, candidate)
            self.assertEqual(FiscalArtifactValidation.objects.count(), 2)

    def test_validation_postgresql_report_guards_runtime_and_additive_migration(self):
        with tenant_context(self.a):
            reservation, claim, candidate = self.candidate()
            executor = MigrationExecutor(connection); leaves = executor.loader.graph.leaf_nodes()
            try:
                executor.migrate([("sales", "0024_artifact_candidate_guards")])
                self.assertEqual(bytes(FiscalArtifactCandidate.objects.get().xml), bytes(candidate.xml))
            finally:
                MigrationExecutor(connection).migrate(leaves)
            with patch("sales.artifact_validation.validate_xml", side_effect=self.valid_sdk):
                saved = self.verify(reservation, claim, candidate)
            for changes in (dict(can_finalize=True), dict(certificate_trust_verified=True), dict(production_ready=True), dict(xml_sha256="b"*64),
                dict(candidate_id=str(uuid.uuid4())), dict(stages={"XSD": "PASSED"}), dict(extra_raw="forbidden"), dict(required_stages=["XSD"])):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    FiscalArtifactValidation.objects.create(candidate=candidate, recorded_claim=claim, report=saved.report | changes,
                        operation_key=uuid.uuid4(), payload_digest="a"*64, reason="Synthetic invalid report", created_by=self.owner)
            newer = self.resume(reservation)
            with self.assertRaises(IntegrityError), transaction.atomic():
                FiscalArtifactValidation.objects.create(candidate=candidate, recorded_claim=claim, report=saved.report,
                    operation_key=uuid.uuid4(), payload_digest="a"*64, reason="Synthetic stale worker", created_by=self.owner)
            role = "qa_artifact_val_"+uuid.uuid4().hex[:10]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(role)))
                grant_tenant_runtime(cursor, self.a.schema_name, role)
                cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(role)))
                cursor.execute(sql.SQL("GRANT SELECT ON public.directory_company TO {}").format(sql.Identifier(role)))
            try:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(role)))
                try:
                    with patch("sales.artifact_validation.validate_xml", side_effect=self.valid_sdk):
                        self.verify(reservation, newer, candidate)
                    with self.assertRaises(ProgrammingError), transaction.atomic(), connection.cursor() as cursor:
                        cursor.execute("DELETE FROM sales_fiscalartifactvalidation WHERE false")
                finally:
                    with connection.cursor() as cursor: cursor.execute("RESET ROLE")
                for statement in ("UPDATE sales_fiscalartifactvalidation SET reason='changed'", "DELETE FROM sales_fiscalartifactvalidation"):
                    with self.assertRaises(IntegrityError), transaction.atomic(), connection.cursor() as cursor: cursor.execute(statement)
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
                    cursor.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regclass('public.sales_fiscalartifactvalidation')"); self.assertIsNone(cursor.fetchone()[0])

    def test_actual_sdk_exact_candidates_standard_pass_and_unsigned_simplified_fail(self):
        root = Path(__file__).resolve().parents[2]
        sdk = root/"zatca-envoice-sdk-203/zatca-envoice-sdk-203"
        java = next((root/"rebuild/.tools/java11").glob("*/bin/java.exe"))
        with tenant_context(self.a):
            for kind in ("simplified", "standard"):
                if kind == "simplified":
                    reservation, claim, row = self.prepared_input()
                else:
                    self.unit = self.make_unit(code="STANDARD-VALIDATION")
                    self.order = self.confirmed()
                    invoice = self.issue(self.prepare(kind="standard", buyer=commercial_buyer(), supply_date=date(2026,11,12), payment_means="30"))
                    prep = prepare_fiscal_document(self.owner.pk, **self.inputs(invoice))
                    reservation = reserve_generation_work(self.owner.pk, **self.reservation_values(prep)); claim = reservation.claims.get()
                    row = self.allocate(reservation, claim)
                with patch("sales.generation_hashes.canonical_invoice_hash", side_effect=self.actual_engine): self.record(reservation, claim)
                with patch("sales.artifact_candidates.canonical_invoice_hash", side_effect=self.actual_engine): candidate = self.stage(reservation, claim, bytes(row.unsigned_xml))
                def actual(xml, **kwargs):
                    self.assertFalse(connection.in_atomic_block)
                    self.assertEqual(xml, bytes(candidate.xml)); self.assertEqual(kwargs["previous_hash"], row.previous_hash)
                    return validate_xml(xml, **kwargs)
                with patch("sales.artifact_validation.validate_xml", side_effect=actual):
                    saved = self.verify(reservation, claim, candidate, sdk_root=sdk, java=java)
                self.assertEqual(saved.report["status"], "passed" if kind == "standard" else "failed")
                self.assertEqual(saved.report["xml_sha256"], candidate.raw_sha256)
                self.assertEqual(saved.report["sdk_version"], "3.0.8")
                self.assertFalse(saved.report["can_finalize"] or saved.report["certificate_trust_verified"] or saved.report["production_ready"])
                self.assertEqual(candidate.verification_state, "unverified")
