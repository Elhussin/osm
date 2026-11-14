from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier
import uuid
from unittest.mock import patch
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, connections, transaction, IntegrityError, ProgrammingError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django_tenants.utils import tenant_context
from psycopg import sql
from access.models import AuditEvent
from access.services import assign_role, revoke_role, revoke_branch_access
from directory.db_roles import grant_tenant_runtime
from sales.archive_foundation import initialize_archive_head, archive_proposal_for
from sales.models import FiscalArchiveHead, FiscalGenerationArchive, FiscalGenerationInput, FiscalArtifactCandidate
from sales.verification_context import load_verification_context, verification_context_for, VerificationContextUnavailable
from . import test_configured_verification as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test', 'b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ArchiveFoundationTests(TransactionTestCase):
    def setUp(self):
        # Compose helpers without inheriting/recollecting earlier test methods.
        self.f = fixtures.ConfiguredVerificationTests()
        self.f.client = self.client
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def initialize(self, actor=None, unit=None, **changes):
        args = dict(unit_id=(unit or self.f.unit).pk, operation_key=uuid.uuid4(), reason='Synthetic archive genesis')
        args.update(changes)
        return initialize_archive_head(actor or self.f.owner.pk, **args)

    def configuration(self, reservation):
        fixture = self.f.configured(reservation)
        return fixture, override_settings(VERIFICATION_MANIFEST=str(fixture.path), VERIFICATION_MANIFEST_SHA256=fixture.write())

    def proposal(self, reservation, claim, candidate, actor=None):
        return archive_proposal_for(actor or self.f.owner.pk, reservation_id=reservation.pk, claim_id=claim.pk, candidate_id=candidate.pk)

    def parallel(self, unit, keys):
        barrier = Barrier(2)
        def work(key):
            connections.close_all()
            try:
                with tenant_context(self.f.a):
                    barrier.wait(timeout=20)
                    try:
                        return self.initialize(unit=unit, operation_key=key).pk
                    except ValidationError:
                        return None
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(work, keys))

    def test_genesis_idempotency_conflicts_and_atomic_audit_rollback(self):
        with tenant_context(self.f.a):
            key = uuid.uuid4(); before = AuditEvent.objects.count()
            head = self.initialize(operation_key=key)
            self.assertEqual((head.counter, head.last_archive_id, head.canonical_sha256), (0, None, None))
            self.assertEqual(self.initialize(operation_key=key).pk, head.pk)
            self.assertEqual(AuditEvent.objects.count(), before+1)
            with self.assertRaises(ValidationError): self.initialize(operation_key=key, reason='changed')
            with self.assertRaises(ValidationError): self.initialize()
            other = self.f.make_unit(code='ROLLBACK')
            before_rollback = AuditEvent.objects.count()
            with patch('sales.archive_foundation.audit', side_effect=RuntimeError('Synthetic audit failure')):
                with self.assertRaises(RuntimeError): self.initialize(unit=other)
            self.assertFalse(FiscalArchiveHead.objects.filter(pk=other.pk).exists())
            self.assertEqual(AuditEvent.objects.count(), before_rollback)
            self.assertFalse(FiscalGenerationArchive.objects.exists())

    def test_concurrent_initialization_keeps_one_head_and_one_audit(self):
        key = uuid.uuid4()
        results = self.parallel(self.f.unit, [key, key])
        self.assertIsNotNone(results[0]); self.assertEqual(results[0], results[1])
        with tenant_context(self.f.a):
            other = self.f.make_unit(code='COMPETING')
        results = self.parallel(other, [uuid.uuid4(), uuid.uuid4()])
        self.assertEqual(sum(value is not None for value in results), 1)
        with tenant_context(self.f.a):
            self.assertEqual(FiscalArchiveHead.objects.count(), 2)
            self.assertEqual(AuditEvent.objects.filter(action='sales.archive.genesis_initialized').count(), 2)

    def test_permissions_before_replay_branch_unknown_and_cross_company(self):
        with tenant_context(self.f.a):
            user = self.f.cashier; user.is_superuser = True; user.save(update_fields=['is_superuser'])
            with self.assertRaises(PermissionDenied): self.initialize(actor=user.pk)
            integration = assign_role(self.f.owner.pk, user_id=user.pk, role_code='integration_admin')
            with self.assertRaises(PermissionDenied): self.initialize(actor=user.pk)
            assign_role(self.f.owner.pk, user_id=user.pk, role_code='company_admin')
            key = uuid.uuid4(); head = self.initialize(actor=user.pk, operation_key=key)
            revoke_role(self.f.owner.pk, assignment_id=integration.pk)
            with self.assertRaises(PermissionDenied): self.initialize(actor=user.pk, operation_key=key)
            assign_role(self.f.owner.pk, user_id=user.pk, role_code='integration_admin')
            revoke_branch_access(self.f.owner.pk, user_id=user.pk, branch_id=self.f.branch.pk)
            with self.assertRaises(PermissionDenied): self.initialize(actor=user.pk, operation_key=key)
            with self.assertRaises(PermissionDenied): initialize_archive_head(self.f.owner.pk, unit_id=uuid.uuid4(), operation_key=uuid.uuid4(), reason='unknown')
            self.assertEqual(FiscalArchiveHead.objects.count(), 1)
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied): initialize_archive_head(self.f.owner.pk, unit_id=head.pk, operation_key=key, reason='Synthetic archive genesis')

    def test_real_public_context_saved_source_binding_is_read_only_and_closed(self):
        with tenant_context(self.f.a):
            reservation, claim, candidate = self.f.candidate()
            fixture, config = self.configuration(reservation)
            with config:
                with self.assertRaises(ValidationError): self.proposal(reservation, claim, candidate)
                self.initialize()
                before = (AuditEvent.objects.count(), FiscalArtifactCandidate.objects.count())
                with patch('sales.protected_signing._read') as secrets, patch('subprocess.run') as engines:
                    proposal = self.proposal(reservation, claim, candidate)
                    secrets.assert_not_called(); engines.assert_not_called()
                self.assertEqual(proposal.intent.binding.generation.input_id, candidate.generation_hash.generation_input_id)
                self.assertEqual(proposal.intent.binding.generation.document_uuid, reservation.preparation_id)
                self.assertEqual(proposal.intent.binding.raw_sha256, candidate.raw_sha256)
                self.assertEqual(proposal.intent.binding.verification_context_sha256, fixture.write())
                self.assertEqual(proposal.expected_head.counter, 0)
                self.assertFalse(proposal.can_finalize or proposal.can_advance_chain or proposal.production_ready)
                self.assertEqual(before, (AuditEvent.objects.count(), FiscalArtifactCandidate.objects.count()))
                recovered = self.f.resume(reservation)
                with self.assertRaises(ValidationError): self.proposal(reservation, claim, candidate)
                updated = self.proposal(reservation, recovered, candidate)
                self.assertEqual(updated.intent.binding, proposal.intent.binding)
                self.assertNotEqual(updated.intent.digest, proposal.intent.digest)
                with transaction.atomic(), self.assertRaises(ValidationError): self.proposal(reservation, recovered, candidate)
                self.assertFalse(FiscalGenerationArchive.objects.exists())
        with tenant_context(self.f.b), patch('sales.verification_context.load_verification_context') as files:
            with self.assertRaises(PermissionDenied): self.proposal(reservation, claim, candidate)
            files.assert_not_called()

    def test_role_and_claim_withdrawal_during_context_read_block_proposal(self):
        with tenant_context(self.f.a):
            reservation, claim, candidate = self.f.candidate(); self.initialize()
            fixture, config = self.configuration(reservation)
            grant = assign_role(self.f.owner.pk, user_id=self.f.cashier.pk, role_code='integration_admin')
            def withdraw(**values):
                self.assertFalse(connection.in_atomic_block)
                context = load_verification_context(**values)
                revoke_role(self.f.owner.pk, assignment_id=grant.pk)
                return context
            with config, patch('sales.verification_context.load_verification_context', side_effect=withdraw):
                with self.assertRaises(PermissionDenied): self.proposal(reservation, claim, candidate, actor=self.f.cashier.pk)
            def recover(**values):
                self.assertFalse(connection.in_atomic_block)
                context = load_verification_context(**values); self.f.resume(reservation); return context
            with override_settings(VERIFICATION_MANIFEST=str(fixture.path), VERIFICATION_MANIFEST_SHA256=fixture.write()), patch('sales.verification_context.load_verification_context', side_effect=recover):
                with self.assertRaises(ValidationError): self.proposal(reservation, claim, candidate)
            self.assertEqual(FiscalArchiveHead.objects.get().counter, 0)
            self.assertFalse(FiscalGenerationArchive.objects.exists())

    def archive_values(self, reservation, claim, candidate, proposal):
        binding = proposal.intent.binding; source = binding.generation
        return dict(head_id=reservation.egs_preparation_id, reservation=reservation, candidate=candidate, recorded_claim=claim,
                    counter=source.counter, previous_hash=source.previous_hash, xml=bytes(candidate.xml), raw_sha256=binding.raw_sha256,
                    canonical_sha256=binding.canonical_sha256, unsigned_sha256=source.unsigned_sha256,
                    financial_sha256=source.financial_sha256, context_sha256=binding.verification_context_sha256,
                    intent_sha256=proposal.intent.digest, operation_key=uuid.uuid4(), payload_digest='a'*64,
                    reason='Synthetic blocked archive', created_by_id=self.f.owner.pk)

    def test_head_sql_rejects_production_missing_unit_non_genesis_and_stale_profile(self):
        with tenant_context(self.f.a):
            production = self.f.make_unit(code='PRODUCTION-METADATA', deployment_scope='production')
            with self.assertRaises(PermissionDenied): self.initialize(unit=production)
            def raw(**changes):
                values = dict(egs_preparation_id=self.f.unit.pk, operation_key=uuid.uuid4(), payload_digest='a'*64,
                              reason='Synthetic raw genesis', created_by_id=self.f.owner.pk)
                values.update(changes)
                return FiscalArchiveHead.objects.create(**values)
            for changes in ({'egs_preparation_id': production.pk}, {'egs_preparation_id': uuid.uuid4()}, {'counter': 1},
                            {'canonical_sha256': 'a'*64}, {'last_archive_id': uuid.uuid4()}, {'payload_digest': 'bad'}):
                with self.subTest(changes=changes), self.assertRaisesMessage(IntegrityError, 'invalid test archive'), transaction.atomic(): raw(**changes)
            with self.assertRaises(ValidationError): self.initialize(operation_key=uuid.UUID(int=0))
            from finance.services import save_fiscal_profile, latest_profile
            from finance_tests.test_fiscal import data
            save_fiscal_profile(self.f.owner.pk, data=data(), expected_version=latest_profile().version, operation_key=uuid.uuid4(), reason='Synthetic profile revision')
            with self.assertRaisesMessage(IntegrityError, 'invalid test archive'), transaction.atomic(): raw()
            self.assertFalse(FiscalArchiveHead.objects.exists())

    def test_missing_or_substituted_context_cannot_create_state_or_bind_foreign_values(self):
        with tenant_context(self.f.a):
            reservation, claim, candidate = self.f.candidate()
            with override_settings(VERIFICATION_MANIFEST='', VERIFICATION_MANIFEST_SHA256=''):
                with self.assertRaises(VerificationContextUnavailable): self.proposal(reservation, claim, candidate)
            self.assertFalse(FiscalArchiveHead.objects.exists())
            self.initialize(); _, config = self.configuration(reservation)
            with config:
                context = verification_context_for(self.f.owner.pk, reservation_id=reservation.pk, claim_id=claim.pk, candidate_id=candidate.pk)
                for changed in (replace(context, company_id=str(uuid.uuid4())), replace(context, egs_preparation_id=str(uuid.uuid4())),
                                replace(context, manifest_sha256='f'*64)):
                    with patch('sales.archive_foundation.verification_context_for', return_value=changed):
                        with self.assertRaises(VerificationContextUnavailable): self.proposal(reservation, claim, candidate)
            self.assertFalse(FiscalGenerationArchive.objects.exists())

    def test_sql_source_guards_and_checkpoint_reject_even_well_formed_owner_insert(self):
        with tenant_context(self.f.a):
            reservation, claim, candidate = self.f.candidate(); head = self.initialize()
            _, config = self.configuration(reservation)
            with config: proposal = self.proposal(reservation, claim, candidate)
            values = self.archive_values(reservation, claim, candidate, proposal)
            for changes in ({'xml': b'changed'}, {'reservation_id': uuid.uuid4()}, {'financial_sha256': 'f'*64}):
                bad = dict(values)
                if 'reservation_id' in changes: bad.pop('reservation')
                bad.update(changes)
                with self.assertRaisesMessage(IntegrityError, 'binding mismatch'), transaction.atomic():
                    FiscalGenerationArchive.objects.create(**bad)
            with self.assertRaisesMessage(IntegrityError, 'completion checkpoint'), transaction.atomic():
                FiscalGenerationArchive.objects.create(**values)
            for change in ({'counter': 0}, {'reason': 'changed'}, {'operation_key': uuid.uuid4()}):
                with self.assertRaises(IntegrityError), transaction.atomic(): FiscalArchiveHead.objects.filter(pk=head.pk).update(**change)
            with self.assertRaises(IntegrityError), transaction.atomic(): head.delete()
            recovered = self.f.resume(reservation)
            with self.assertRaises(IntegrityError), transaction.atomic(): FiscalGenerationArchive.objects.create(**values)
            self.assertNotEqual(recovered.pk, claim.pk)
            self.assertEqual(FiscalArchiveHead.objects.get().counter, 0)
            self.assertFalse(FiscalGenerationArchive.objects.exists())

    def test_runtime_grants_genesis_only_and_no_archive_write(self):
        with tenant_context(self.f.a):
            schema = connection.schema_name; role = 'qa_archive_'+uuid.uuid4().hex[:16]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                grant_tenant_runtime(cursor, schema, role)
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with connection.cursor() as cursor:
                    cursor.execute('SELECT has_table_privilege(%s,%s,\'INSERT\'),has_table_privilege(%s,%s,\'INSERT\')',
                                   [role, schema+'.sales_fiscalarchivehead', role, schema+'.sales_fiscalgenerationarchive'])
                    self.assertEqual(cursor.fetchone(), (True, False))
                with transaction.atomic(), connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    head = FiscalArchiveHead.objects.create(egs_preparation=self.f.unit, operation_key=uuid.uuid4(), payload_digest='a'*64,
                                                           reason='Runtime genesis shape', created_by_id=self.f.owner.pk)
                    self.assertEqual(FiscalGenerationArchive.objects.count(), 0)
                for query in ('UPDATE {}.sales_fiscalarchivehead SET reason=reason', 'DELETE FROM {}.sales_fiscalarchivehead',
                              'INSERT INTO {}.sales_fiscalgenerationarchive (id) VALUES (gen_random_uuid())'):
                    with self.assertRaises(ProgrammingError), transaction.atomic(), connection.cursor() as cursor:
                        cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                        cursor.execute(sql.SQL(query).format(sql.Identifier(schema)))
                self.assertTrue(FiscalArchiveHead.objects.filter(pk=head.pk).exists())
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_forward_lock_repair_preserves_history_and_rejects_missing_lock(self):
        with tenant_context(self.f.a):
            leaves = MigrationExecutor(connection).loader.graph.leaf_nodes()
            try:
                MigrationExecutor(connection).migrate([('sales', '0030_archive_foundation_guards')])
                with self.assertRaisesMessage(ProgrammingError, 'column "id" does not exist'), transaction.atomic():
                    self.initialize()
                self.assertFalse(FiscalArchiveHead.objects.exists())
            finally:
                MigrationExecutor(connection).migrate(leaves)
            head = self.initialize()
            self.assertEqual(head.counter, 0)
            other = self.f.make_unit(code='MISSING-LOCK')
            with self.assertRaisesMessage(IntegrityError, 'archive access lock missing'), transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute('DELETE FROM access_accesslock WHERE key=1')
                FiscalArchiveHead.objects.create(egs_preparation=other, operation_key=uuid.uuid4(), payload_digest='a'*64,
                                                reason='Synthetic missing lock', created_by_id=self.f.owner.pk)
            self.assertEqual(FiscalArchiveHead.objects.count(), 1)

    def test_additive_migration_keeps_old_input_claim_candidate_and_no_public_tables(self):
        with tenant_context(self.f.a):
            reservation, claim, candidate = self.f.candidate()
            source = candidate.generation_hash.generation_input
            baseline = (bytes(source.unsigned_xml), bytes(candidate.xml), source.allocated_claim_id)
            leaves = MigrationExecutor(connection).loader.graph.leaf_nodes()
            try:
                MigrationExecutor(connection).migrate([('sales', '0028_artifact_proof_guards')])
                with connection.cursor() as cursor:
                    cursor.execute('SELECT to_regclass(%s)', [connection.schema_name+'.sales_fiscalarchivehead'])
                    self.assertIsNone(cursor.fetchone()[0])
            finally:
                MigrationExecutor(connection).migrate(leaves)
            source.refresh_from_db(); candidate.refresh_from_db()
            self.assertEqual(baseline, (bytes(source.unsigned_xml), bytes(candidate.xml), source.allocated_claim_id))
            self.assertEqual(source.reservation_id, reservation.pk)
            self.assertEqual(source.allocated_claim_id, claim.pk)
            self.assertEqual(FiscalArchiveHead.objects.count(), 0)
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('public.sales_fiscalarchivehead'),to_regclass('public.sales_fiscalgenerationarchive')")
                self.assertEqual(cursor.fetchone(), (None, None))
            self.initialize()
