import uuid
from unittest.mock import patch
from psycopg import sql
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction, IntegrityError, ProgrammingError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django_tenants.utils import tenant_context
from access.services import assign_role, revoke_branch_access, transfer_ownership
from directory.db_roles import grant_tenant_runtime
from inventory.models import CostEpoch, CostPool, StockBalance
from inventory.cost_book import seed_epoch, epoch_detail
from inventory.receiving import receive_stock
from inventory_tests import test_opening_posting as fixtures
from workspace_tests.test_workspace import PASSWORD


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CostBookSeedTests(TransactionTestCase):
    def setUp(self):
        self.core = fixtures.OpeningPostingTests(); self.core.client = self.client
        self.addCleanup(self.core.doCleanups); self.core.setUp(); self.f = self.core.f

    def tearDown(self):
        connection.set_schema_to_public(); super().tearDown()

    def values(self, opening, **changes):
        return dict(branch_id=self.f.branch.pk, opening_id=opening.pk, operation_key=uuid.uuid4(),
            reason='Synthetic epoch seed') | changes

    def counts(self):
        return self.core.counts(), CostEpoch.objects.count(), CostPool.objects.count()

    def test_seed_exact_source_pools_replay_and_no_stock_or_journal_effects(self):
        with tenant_context(self.f.a):
            opening = self.core.post(); values = self.values(opening); before = self.core.counts()
            epoch = seed_epoch(self.f.owner.pk, **values); pool = epoch.pools.get()
            self.assertTrue(epoch.sealed)
            self.assertEqual((pool.quantity, pool.value, pool.version), (2, opening.total, 1))
            self.assertEqual(pool.opening_line_id, opening.lines.get().pk)
            after = self.core.counts()
            self.assertEqual(before[:2] + before[3:], after[:2] + after[3:])
            self.assertEqual(after[2], before[2] + 1)
            counts = self.counts()
            self.assertEqual(seed_epoch(self.f.owner.pk, **values).pk, epoch.pk)
            self.assertEqual(counts, self.counts())
            for changes in ({'reason':'Changed intent'}, {'opening_id':uuid.uuid4()}):
                with self.assertRaises(ValidationError): seed_epoch(self.f.owner.pk, **(values | changes))
            with self.assertRaises(ValidationError): seed_epoch(self.f.owner.pk, **self.values(opening))
            with self.assertRaises(IntegrityError):
                receive_stock(self.f.owner.pk, branch_id=self.f.branch.pk, variant_id=self.f.variant.pk,
                    quantity=1, operation_key=uuid.uuid4(), reason='Still frozen')

    def test_correction_keeps_historical_epoch_and_new_opening_has_new_epoch(self):
        with tenant_context(self.f.a):
            opening = self.core.post(); values = self.values(opening)
            epoch = seed_epoch(self.f.owner.pk, **values); old = list(opening.lines.values())
            self.core.reverse(opening)
            self.assertEqual(seed_epoch(self.f.owner.pk, **values).pk, epoch.pk)
            view = epoch_detail(self.f.owner.pk, branch_id=self.f.branch.pk, epoch_id=epoch.pk)
            self.assertFalse(view['active']); self.assertFalse(view['can_operate'])
            self.assertEqual(list(opening.lines.values()), old)
            self.assertEqual(list(epoch.pools.values_list('quantity','value','version','reserved')), [(0,0,2,0)])
            self.assertTrue(view['source_match']); self.assertTrue(view['pool_match']); self.assertTrue(view['ledger_match'])
            with self.assertRaises(PermissionDenied): seed_epoch(self.f.owner.pk, **self.values(opening))
            new = self.core.post(); current = seed_epoch(self.f.owner.pk, **self.values(new))
            self.assertNotEqual(current.pk, epoch.pk)
            self.assertTrue(epoch_detail(self.f.owner.pk, branch_id=self.f.branch.pk, epoch_id=current.pk)['active'])

    def test_explicit_zero_and_reserved_quantity_preserved(self):
        from inventory.reservations import reserve_stock
        with tenant_context(self.f.a):
            reserve_stock(self.f.owner.pk, branch_id=self.f.branch.pk, variant_id=self.f.variant.pk,
                quantity=1, operation_key=uuid.uuid4(), reason='Synthetic held stock')
            values = self.core.values(); values['values'][0].update(value='0.00', zero_reason='Explicit free stock')
            opening = self.core.post(**values); before = self.core.counts()
            pool = seed_epoch(self.f.owner.pk, **self.values(opening)).pools.get()
            self.assertEqual((pool.quantity, pool.reserved, pool.value), (2, 1, 0))
            self.assertEqual(self.core.counts()[3:], before[3:])

    def test_tracked_positions_seeded_and_current_drift_rejected_by_service_and_sql(self):
        from catalog.services import create_product, create_variant
        with tenant_context(self.f.a):
            product = create_product(self.f.owner.pk, code_value='EPOCH-DEVICE', name='Synthetic device', kind='device')
            variant = create_variant(self.f.owner.pk, product_id=product.pk, sku='EPOCH-DEVICE', unit='piece',
                base_price='999', specifications={'specification':'Synthetic'})
            receive_stock(self.f.owner.pk, branch_id=self.f.branch.pk, variant_id=variant.pk, quantity=1,
                serial='EPOCH-SYNTHETIC-SERIAL', operation_key=uuid.uuid4(), reason='Synthetic tracked source')
            opening = self.core.post(); before = self.counts()
            # Trusted corruption fixture only: demonstrate independent source checks.
            with connection.cursor() as cursor:
                cursor.execute('ALTER TABLE inventory_stockposition DISABLE TRIGGER inventory_opening_position_fence')
                cursor.execute('UPDATE inventory_stockposition SET version=version+1')
            try:
                with self.assertRaises(ValidationError): seed_epoch(self.f.owner.pk, **self.values(opening))
                self.assertEqual(self.counts(), before)
                with self.assertRaises(IntegrityError), transaction.atomic():
                    epoch = CostEpoch.objects.create(opening=opening, operation_key=uuid.uuid4(), payload_digest='b'*64,
                        reason='Synthetic SQL drift', created_by_id=self.f.owner.pk)
                    for line in opening.lines.all():
                        balance = StockBalance.objects.get(branch=self.f.branch, variant_id=line.variant_id)
                        CostPool.objects.create(epoch=epoch, opening_line=line, variant_id=line.variant_id, balance=balance, quantity=line.quantity,
                            value=line.value, reserved=balance.reserved, balance_version=balance.version)
                    with connection.cursor() as cursor: cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
            finally:
                with connection.cursor() as cursor:
                    cursor.execute('UPDATE inventory_stockposition SET version=version-1')
                    cursor.execute('ALTER TABLE inventory_stockposition ENABLE TRIGGER inventory_opening_position_fence')
            def balance_drift(*args):
                with connection.cursor() as cursor:
                    cursor.execute('ALTER TABLE inventory_stockbalance DISABLE TRIGGER inventory_opening_balance_fence')
                    cursor.execute('UPDATE inventory_stockbalance SET version=version+1')
                    cursor.execute('ALTER TABLE inventory_stockbalance ENABLE TRIGGER inventory_opening_balance_fence')
            with patch('inventory.cost_book.audit', side_effect=balance_drift), self.assertRaises(IntegrityError):
                seed_epoch(self.f.owner.pk, **self.values(opening))
            self.assertEqual(self.counts(), before)
            epoch = seed_epoch(self.f.owner.pk, **self.values(opening))
            self.assertEqual(epoch.pools.count(), 2)

    def test_faults_rollback_epoch_pools_and_audit(self):
        with tenant_context(self.f.a):
            opening = self.core.post()
            for target in ('inventory.cost_book.audit', 'inventory.cost_book._complete',
                           'inventory.cost_book.CostPool.objects.bulk_create'):
                values = self.values(opening); before = self.counts()
                with patch(target, side_effect=RuntimeError('Synthetic fault')), self.assertRaises(RuntimeError):
                    seed_epoch(self.f.owner.pk, **values)
                self.assertEqual(self.counts(), before)
            seed_epoch(self.f.owner.pk, **values)

    def test_readonly_accountant_no_current_stock_queries_and_live_scope_before_recovery(self):
        with tenant_context(self.f.a):
            opening = self.core.post(); values = self.values(opening); epoch = seed_epoch(self.f.owner.pk, **values)
            assign_role(self.f.owner.pk, user_id=self.f.cashier.pk, role_code='accountant')
            self.f.cashier.is_superuser = True; self.f.cashier.save(update_fields=['is_superuser'])
            with CaptureQueriesContext(connection) as queries:
                data = epoch_detail(self.f.cashier.pk, branch_id=self.f.branch.pk, epoch_id=epoch.pk)
            self.assertEqual(data['total'], opening.total); self.assertFalse(data['can_operate'])
            self.assertFalse(any('inventory_stock' in q['sql'].lower() or 'catalog_variant' in q['sql'].lower() for q in queries))
            for actor, branch in ((self.f.cashier.pk, self.f.branch.pk), (self.f.owner.pk, uuid.uuid4())):
                with CaptureQueriesContext(connection) as queries, self.assertRaises(PermissionDenied):
                    seed_epoch(actor, **(values | {'branch_id':branch}))
                self.assertFalse(any('inventory_costepoch' in q['sql'].lower() for q in queries))
            transfer_ownership(self.f.owner.pk, new_owner_id=self.f.cashier.pk, password=PASSWORD)
            with CaptureQueriesContext(connection) as queries, self.assertRaises(PermissionDenied): seed_epoch(self.f.owner.pk, **values)
            self.assertFalse(any('inventory_costepoch' in q['sql'].lower() for q in queries))
            with self.assertRaises(ValidationError): seed_epoch(self.f.cashier.pk, **values)
            transfer_ownership(self.f.cashier.pk, new_owner_id=self.f.owner.pk, password=PASSWORD)
            revoke_branch_access(self.f.owner.pk, user_id=self.f.owner.pk, branch_id=self.f.branch.pk)
            with CaptureQueriesContext(connection) as queries, self.assertRaises(PermissionDenied):
                epoch_detail(self.f.owner.pk, branch_id=self.f.branch.pk, epoch_id=epoch.pk)
            self.assertFalse(any('inventory_costepoch' in q['sql'].lower() for q in queries))
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied): seed_epoch(self.f.owner.pk, **values)

    def test_independent_connections_same_key_and_competing_requests(self):
        with tenant_context(self.f.a):
            opening = self.core.post(); values = self.values(opening)
            results = self.core.parallel([lambda:seed_epoch(self.f.owner.pk, **values)] * 2)
            self.assertEqual([r[0] for r in results], ['ok','ok']); self.assertEqual(results[0][1], results[1][1])
            self.core.reverse(opening); opening = self.core.post()
            a = self.values(opening); b = self.values(opening)
            results = self.core.parallel([lambda:seed_epoch(self.f.owner.pk, **a), lambda:seed_epoch(self.f.owner.pk, **b)])
            self.assertEqual(sorted(r[0] for r in results), ['ok','rejected'])

    def test_sql_orphan_forged_pool_sealing_and_immutable_history(self):
        with tenant_context(self.f.a):
            opening = self.core.post(); line = opening.lines.get(); balance = StockBalance.objects.get(branch=self.f.branch)
            header = dict(opening=opening, operation_key=uuid.uuid4(), payload_digest='a'*64,
                reason='Synthetic SQL seed', created_by_id=self.f.owner.pk)
            with self.assertRaises(IntegrityError), transaction.atomic():
                CostEpoch.objects.create(**header)
                with connection.cursor() as cursor: cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
            for bad in ({'quantity':3}, {'value':'0.01'}, {'balance_version':999}, {'reserved':1}, {'version':2}):
                with self.subTest(bad=bad), self.assertRaises(IntegrityError), transaction.atomic():
                    epoch = CostEpoch.objects.create(**(header | {'operation_key':uuid.uuid4()}))
                    CostPool.objects.create(**(dict(epoch=epoch, opening_line=line, variant_id=line.variant_id, balance=balance, quantity=2,
                        value=line.value, reserved=0, balance_version=balance.version) | bad))
            with self.assertRaises(IntegrityError), transaction.atomic(): CostEpoch.objects.create(**(header | {'sealed':True}))
            epoch = seed_epoch(self.f.owner.pk, **self.values(opening)); pool = epoch.pools.get()
            for action in (lambda:CostEpoch.objects.filter(pk=epoch.pk).update(sealed=False),
                lambda:CostPool.objects.filter(pk=pool.pk).update(value='9.00'),
                lambda:CostEpoch.objects.filter(pk=epoch.pk).delete(), lambda:CostPool.objects.filter(pk=pool.pk).delete(),
                lambda:CostPool.objects.create(epoch=epoch, opening_line=line, variant_id=line.variant_id, balance=balance, quantity=2,
                    value=line.value, reserved=0, balance_version=balance.version)):
                with self.assertRaises(IntegrityError), transaction.atomic(): action()

    def test_restricted_runtime_positive_seed_and_forbidden_mutation(self):
        with tenant_context(self.f.a):
            opening = self.core.post(); role = 'qa_epoch_' + uuid.uuid4().hex[:12]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                grant_tenant_runtime(cursor, self.f.a.schema_name, role)
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(), connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    row = seed_epoch(self.f.owner.pk, **self.values(opening)); self.assertTrue(row.sealed)
                for table in ('inventory_costepoch','inventory_costpool'):
                    with self.assertRaises(ProgrammingError), transaction.atomic(), connection.cursor() as cursor:
                        cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                        cursor.execute(sql.SQL('DELETE FROM {} WHERE false').format(sql.Identifier(table)))
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_additive_migration_preserves_opening_and_no_public_epoch_tables(self):
        with tenant_context(self.f.a):
            opening = self.core.post(); before = self.core.counts()
            try:
                MigrationExecutor(connection).migrate([('inventory','0009_cost_opening_guards')])
            finally:
                MigrationExecutor(connection).migrate([('inventory','0016_delivery_cost_source_storage')])
            self.assertEqual(self.core.counts(), before)
            self.assertTrue(seed_epoch(self.f.owner.pk, **self.values(opening)).sealed)
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('public.inventory_costepoch'),to_regclass('public.inventory_costpool')")
                self.assertEqual(cursor.fetchone(), (None,None))
