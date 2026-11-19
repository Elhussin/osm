import copy
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from psycopg import sql
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, connections, transaction, IntegrityError, ProgrammingError, close_old_connections
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django_tenants.utils import tenant_context
from access.services import create_branch, transfer_ownership, audit
from directory.db_roles import grant_tenant_runtime
from finance.models import Account
from finance.setup_services import create_account, change_account
from inventory.models import TransferAccountingRevision, CostSetupRevision
from inventory.cost_setup import revise_cost_setup
from inventory.transfer_setup import revise_transfer_accounting, transfer_accounting_status
from sales.registers import create_register
from inventory_tests import test_cost_setup as fixtures
from workspace_tests import test_workspace as workspace_fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test', 'b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TransferSetupTests(TransactionTestCase):
    def setUp(self):
        self.h = fixtures.CostSetupTests(); self.h.client = self.client
        self.addCleanup(self.h.doCleanups); self.h.setUp(); self.f = self.h.f
        with tenant_context(self.f.a):
            self.clearing = create_account(self.f.owner.pk, code='TRANSFER-CLEARING', name='Synthetic interbranch',
                kind='asset', normal_side='debit', is_group=False, operation_key=uuid.uuid4(), reason='Synthetic clearing').account
            self.cash = create_account(self.f.owner.pk, code='TRANSFER-CASH', name='Synthetic cash',
                kind='asset', normal_side='debit', is_group=False, operation_key=uuid.uuid4(), reason='Synthetic cash').account
            self.register = create_register(self.f.owner.pk, branch_id=self.f.branch.pk, code='QA-CASH',
                name='Synthetic register', cash_account_code=self.cash.code, operation_key=uuid.uuid4(),
                reason='Synthetic register').register

    def tearDown(self):
        connection.set_schema_to_public(); super().tearDown()

    def values(self, **changes):
        return dict(expected_version=0, state='configured', clearing_code=self.clearing.code,
            operation_key=uuid.uuid4(), reason='Synthetic transfer setup') | changes

    def save(self, **changes): return revise_transfer_accounting(self.f.owner.pk, **self.values(**changes))

    def raw(self, row, **changes):
        values = {f.attname: getattr(row, f.attname) for f in row._meta.concrete_fields if f.name not in ('id', 'created_at')}
        values.update(operation_key=uuid.uuid4()); values.update(changes)
        return TransferAccountingRevision.objects.create(**values)

    def test_lifecycle_exact_historical_replay_rename_review_block_and_no_business_effects(self):
        with tenant_context(self.f.a):
            before = self.h.counts(); values = self.values()
            self.assertEqual(transfer_accounting_status(self.f.owner.pk)['state'], 'missing')
            row = revise_transfer_accounting(self.f.owner.pk, **values)
            saved = copy.deepcopy(row.snapshot)
            status = transfer_accounting_status(self.f.owner.pk)
            self.assertEqual(status['state'], 'configured'); self.assertFalse(status['can_transfer'])
            change_account(self.f.owner.pk, account_id=self.clearing.pk, action='rename', expected_version=1,
                name='Synthetic renamed clearing', operation_key=uuid.uuid4(), reason='Synthetic rename')
            self.assertEqual(transfer_accounting_status(self.f.owner.pk)['state'], 'needs_review')
            self.save(expected_version=1)
            self.save(expected_version=2, state='blocked', clearing_code=None)
            self.assertEqual(transfer_accounting_status(self.f.owner.pk)['state'], 'blocked')
            self.assertEqual(revise_transfer_accounting(self.f.owner.pk, **values).pk, row.pk)
            row.refresh_from_db(); self.assertEqual(saved, row.snapshot)
            self.assertEqual([r['version'] for r in transfer_accounting_status(self.f.owner.pk)['history']], [3, 2, 1])
            # Original cost-setup and physical/financial counts are unchanged.
            self.assertEqual(before[2:], self.h.counts()[2:])
            self.assertEqual(CostSetupRevision.objects.count(), 0)

    def test_strict_inputs_global_cost_maps_cash_tree_and_version_fail_closed(self):
        with tenant_context(self.f.a):
            for changes in [dict(expected_version=True), dict(expected_version=-1), dict(expected_version=2147483647),
                dict(state='invalid'), dict(state='blocked'), dict(operation_key=uuid.UUID(int=0)), dict(operation_key='bad'),
                dict(reason=''), dict(clearing_code=None), dict(clearing_code=True), dict(clearing_code='MISSING'),
                dict(clearing_code=self.h.codes['supplier_payable']), dict(clearing_code=self.h.codes['cogs'])]:
                with self.assertRaises(ValidationError): self.save(**changes)
            from sales.models import CashRegister
            for code in CashRegister.objects.values_list('cash_account__code', flat=True):
                with self.assertRaises(ValidationError): self.save(clearing_code=code)
            group = create_account(self.f.owner.pk, code='TC-GROUP', name='Synthetic group', kind='asset',
                normal_side='debit', is_group=True, operation_key=uuid.uuid4(), reason='Synthetic group').account
            with self.assertRaises(ValidationError): self.save(clearing_code=group.code)
            branch = create_branch(self.f.owner.pk, code='TRANSFER-MAP', name='Synthetic other branch')
            revise_cost_setup(self.f.owner.pk, **(self.h.values() | dict(branch_id=branch.pk,
                account_codes=self.h.codes | {'inventory_asset': self.clearing.code})))
            with self.assertRaises(ValidationError): self.save()
            self.assertEqual(TransferAccountingRevision.objects.count(), 0)
            self.save(clearing_code=self.h.codes['inventory_asset'])
            with self.assertRaises(ValidationError): self.save(clearing_code=self.h.codes['inventory_asset'])

    def test_current_owner_company_superuser_and_actor_bound_recovery_before_lookup(self):
        with tenant_context(self.f.a):
            values = self.values(); revise_transfer_accounting(self.f.owner.pk, **values)
            with self.assertRaises(ValidationError): revise_transfer_accounting(self.f.owner.pk, **(values | {'reason': 'changed'}))
            self.f.cashier.is_superuser = True; self.f.cashier.save(update_fields=['is_superuser'])
            with CaptureQueriesContext(connection) as queries, self.assertRaises(PermissionDenied):
                revise_transfer_accounting(self.f.cashier.pk, **values)
            self.assertFalse(any('inventory_transferaccountingrevision' in q['sql'].lower() for q in queries))
            with self.assertRaises(PermissionDenied): transfer_accounting_status(self.f.cashier.pk)
            transfer_ownership(self.f.owner.pk, new_owner_id=self.f.cashier.pk, password=workspace_fixtures.PASSWORD)
            with CaptureQueriesContext(connection) as queries, self.assertRaises(PermissionDenied):
                revise_transfer_accounting(self.f.owner.pk, **values)
            self.assertFalse(any('inventory_transferaccountingrevision' in q['sql'].lower() for q in queries))
            with self.assertRaises(ValidationError): revise_transfer_accounting(self.f.cashier.pk, **values)
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied): transfer_accounting_status(self.f.owner.pk)
            with self.assertRaises(PermissionDenied): revise_transfer_accounting(self.f.owner.pk, **values)

    def test_independent_same_key_and_competing_version_connections(self):
        barrier = Barrier(2)
        def worker(values):
            close_old_connections()
            try:
                with tenant_context(self.f.a):
                    barrier.wait(timeout=30)
                    try: return str(revise_transfer_accounting(self.f.owner.pk, **values).pk)
                    except ValidationError: return 'stale'
            finally: connections.close_all()
        values = self.values()
        with ThreadPoolExecutor(2) as pool: results = list(pool.map(worker, [values, values]))
        self.assertEqual(results[0], results[1]); self.assertNotEqual(results[0], 'stale')
        barrier = Barrier(2)
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(worker, [self.values(expected_version=1, reason=r) for r in ('A', 'B')]))
        self.assertEqual(results.count('stale'), 1)
        with tenant_context(self.f.a): self.assertEqual(TransferAccountingRevision.objects.count(), 2)

    def test_audit_failure_and_native_missing_audit_roll_back_whole_revision(self):
        with tenant_context(self.f.a):
            with patch('inventory.transfer_setup.audit', side_effect=RuntimeError('Synthetic audit failure')):
                with self.assertRaises(RuntimeError): self.save()
            self.assertEqual(TransferAccountingRevision.objects.count(), 0)
            row = self.save()
            snapshot = row.snapshot | {'version': 2}
            with self.assertRaises(IntegrityError), transaction.atomic(): self.raw(row, version=2, snapshot=snapshot)
            self.assertEqual(TransferAccountingRevision.objects.count(), 1)

    def test_native_immutability_forged_snapshot_owner_role_and_account_guards(self):
        with tenant_context(self.f.a):
            row = self.save()
            with self.assertRaises(ValidationError):
                change_account(self.f.owner.pk, account_id=self.clearing.pk, action='disable', expected_version=1,
                    operation_key=uuid.uuid4(), reason='Synthetic current clearing disable')
            probes = [lambda: TransferAccountingRevision.objects.filter(pk=row.pk).update(reason='bad'),
                lambda: TransferAccountingRevision.objects.filter(pk=row.pk).delete(),
                lambda: self.raw(row, version=3), lambda: self.raw(row, version=2),
                lambda: self.raw(row, version=2, snapshot=row.snapshot | {'version': 2}, created_by_id=self.f.cashier.pk),
                lambda: Account.objects.filter(pk=self.clearing.pk).update(active=False, version=2)]
            for probe in probes:
                with self.assertRaises(IntegrityError), transaction.atomic(): probe()
            with self.assertRaises(IntegrityError), transaction.atomic(), connection.cursor() as c:
                c.execute('TRUNCATE inventory_transferaccountingrevision')
            self.save(expected_version=1, state='blocked', clearing_code=None)
            change_account(self.f.owner.pk, account_id=self.clearing.pk, action='disable', expected_version=1,
                operation_key=uuid.uuid4(), reason='Synthetic clearing retired')
            row.refresh_from_db(); self.assertTrue(row.snapshot['clearing']['active'])

    def test_reserved_clearing_cannot_be_reused_by_cost_setup_or_cash_after_block(self):
        with tenant_context(self.f.a):
            self.save(); self.save(expected_version=1, state='blocked', clearing_code=None)
            with self.assertRaises(ValidationError):
                self.h.save(account_codes=self.h.codes | {'inventory_asset': self.clearing.code})
            with self.assertRaises(ValidationError):
                create_register(self.f.owner.pk, branch_id=self.f.branch.pk, code='TC', name='Synthetic conflict',
                    cash_account_code=self.clearing.code, operation_key=uuid.uuid4(), reason='Synthetic role conflict')
            self.h.save(); row = CostSetupRevision.objects.get(branch=self.f.branch)
            values = {f.attname: getattr(row, f.attname) for f in row._meta.concrete_fields if f.name not in ('id', 'created_at')}
            values.update(version=2, operation_key=uuid.uuid4(), inventory_asset_id=self.clearing.pk)
            values['snapshot'] = copy.deepcopy(row.snapshot); values['snapshot']['version'] = 2
            from finance.setup_services import account_snapshot
            values['snapshot']['accounts']['inventory_asset'] = account_snapshot(self.clearing) | {'id': str(self.clearing.pk)}
            with self.assertRaises(IntegrityError), transaction.atomic(): CostSetupRevision.objects.create(**values)
            from sales.models import CashRegister
            register = CashRegister.objects.first()
            with self.assertRaises(IntegrityError), transaction.atomic():
                CashRegister.objects.filter(pk=register.pk).update(cash_account=self.clearing)

    def test_positive_restricted_runtime_append_and_negative_sql_mutations(self):
        with tenant_context(self.f.a):
            role = 'qa_transfer_setup_' + uuid.uuid4().hex[:10]
            with connection.cursor() as c:
                c.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                grant_tenant_runtime(c, self.f.a.schema_name, role)
                c.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(), connection.cursor() as c:
                    c.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    row = self.save(); self.assertEqual(transfer_accounting_status(self.f.owner.pk)['state'], 'configured')
                    for privilege in ('UPDATE', 'DELETE', 'TRUNCATE'):
                        c.execute('SELECT has_table_privilege(%s,%s,%s)', [role, 'inventory_transferaccountingrevision', privilege])
                        self.assertFalse(c.fetchone()[0])
                    with self.assertRaises(ProgrammingError), transaction.atomic():
                        TransferAccountingRevision.objects.filter(pk=row.pk).update(reason='bad')
                    with self.assertRaises(IntegrityError), transaction.atomic(): self.raw(row, version=2)
                self.assertEqual(TransferAccountingRevision.objects.count(), 1)
            finally:
                with connection.cursor() as c:
                    c.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    c.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_additive_migration_preserves_existing_and_refuses_history_loss(self):
        with tenant_context(self.f.a):
            cost = self.h.save(); original = copy.deepcopy(cost.snapshot)
            executor = MigrationExecutor(connection)
            target = [('inventory', '0024_standalone_issue_cost')]
            executor.migrate(target)
            try:
                self.assertEqual(CostSetupRevision.objects.get(pk=cost.pk).snapshot, original)
                executor = MigrationExecutor(connection); executor.migrate(executor.loader.graph.leaf_nodes())
                row = self.save(); saved = copy.deepcopy(row.snapshot)
                with self.assertRaisesMessage(RuntimeError, 'Retained transfer accounting history'):
                    MigrationExecutor(connection).migrate(target)
                self.assertEqual(TransferAccountingRevision.objects.get(pk=row.pk).snapshot, saved)
                self.assertEqual(CostSetupRevision.objects.get(pk=cost.pk).snapshot, original)
            finally:
                executor = MigrationExecutor(connection); executor.migrate(executor.loader.graph.leaf_nodes())

    def test_sealed_opening_and_original_cost_setup_are_unchanged_by_new_company_config(self):
        from django.utils import timezone
        from inventory.opening_review import opening_snapshot
        from inventory.opening_posting import post_opening
        with tenant_context(self.f.a):
            cost = self.h.save(); day = timezone.localdate()
            snap = opening_snapshot(self.f.owner.pk, branch_id=self.f.branch.pk, effective_on=day)
            opening = post_opening(self.f.owner.pk, branch_id=self.f.branch.pk, effective_on=day, snapshot=snap,
                values=[dict(variant_id=r['variant_id'], value='17.03', zero_reason='') for r in snap['lines']],
                operation_key=uuid.uuid4(), reason='Synthetic retained opening')
            before = self.h.counts(); saved = copy.deepcopy(cost.snapshot)
            self.save(); self.save(expected_version=1, state='blocked', clearing_code=None)
            cost.refresh_from_db(); opening.refresh_from_db()
            self.assertEqual(cost.snapshot, saved); self.assertTrue(opening.sealed)
            self.assertEqual(self.h.counts()[2:], before[2:])
