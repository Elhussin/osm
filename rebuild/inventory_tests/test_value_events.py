import uuid
from decimal import Decimal
from unittest.mock import patch
from psycopg import sql
from django.core.exceptions import PermissionDenied
from django.db import connection, transaction, IntegrityError, ProgrammingError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django_tenants.utils import tenant_context
from access.services import assign_role, revoke_branch_access
from directory.db_roles import grant_tenant_runtime
from inventory.models import CostEpoch, CostPool, CostValueEvent, CostValueLine
from inventory.cost_book import seed_epoch, epoch_detail
from inventory_tests import test_cost_book as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class OpeningValueEventTests(TransactionTestCase):
    def setUp(self):
        self.core = fixtures.CostBookSeedTests(); self.core.client = self.client
        self.addCleanup(self.core.doCleanups); self.core.setUp(); self.f = self.core.f

    def tearDown(self):
        connection.set_schema_to_public(); super().tearDown()

    def seed(self, **changes):
        opening = self.core.core.post(**changes)
        return opening, seed_epoch(self.f.owner.pk, **self.core.values(opening))

    def detail(self, epoch, actor=None):
        return epoch_detail(actor or self.f.owner.pk, branch_id=self.f.branch.pk, epoch_id=epoch.pk)

    def counts(self):
        return (self.core.counts(),CostValueEvent.objects.count(),CostValueLine.objects.count(),
            list(CostPool.objects.order_by('pk').values_list('quantity','value','version','reserved')))

    def test_source_events_retirement_versions_and_reconciliation_without_reposting(self):
        with tenant_context(self.f.a):
            opening, epoch = self.seed(); before = self.core.core.counts()
            data = self.detail(epoch); event = epoch.events.get(); line = event.lines.get()
            self.assertTrue(event.sealed); self.assertEqual(event.source_id, opening.pk)
            self.assertEqual((line.before_quantity,line.after_quantity,line.before_value,line.after_value,
                line.before_version,line.after_version), (0,2,0,Decimal('17.03'),0,1))
            self.assertTrue(data['source_match'] and data['pool_match'] and data['ledger_match'])
            key = uuid.uuid4(); correction = self.core.core.reverse(opening,operation_key=key)
            data = self.detail(epoch); retired = epoch.events.get(source=correction)
            self.assertEqual(retired.reverses_id,event.pk); self.assertTrue(retired.sealed)
            self.assertEqual((data['total'],data['original_total'],data['active'],data['can_operate']), (0,Decimal('17.03'),False,False))
            self.assertEqual([e['value_delta'] for e in data['events']], [Decimal('17.03'),Decimal('-17.03')])
            self.assertTrue(data['source_match'] and data['pool_match'] and data['ledger_match'])
            self.assertEqual(list(epoch.pools.values_list('quantity','value','version')),[(0,0,2)])
            after = self.core.core.counts(); self.assertEqual(after[-2:],before[-2:])
            self.assertEqual(after[3],before[3]+1)  # The existing actual correction JE only.
            counts = self.counts()
            self.assertEqual(self.core.core.reverse(opening,operation_key=key).pk,correction.pk)
            self.assertEqual(self.counts(),counts)

    def test_zero_reserved_source_retirement_no_fake_journal(self):
        from inventory.reservations import reserve_stock
        with tenant_context(self.f.a):
            reserve_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,
                quantity=1,operation_key=uuid.uuid4(),reason='Synthetic reserved source')
            values = self.core.core.values(); values['values'][0].update(value='0.00',zero_reason='Explicit free acquisition')
            opening, epoch = self.seed(**values); before = self.core.core.counts()
            self.core.core.reverse(opening); data = self.detail(epoch)
            self.assertEqual([e['value_delta'] for e in data['events']], [0,0])
            self.assertEqual(self.core.core.counts()[3:],before[3:])
            self.assertEqual(list(epoch.pools.values_list('quantity','value','version','reserved')),[(0,0,2,0)])
            self.assertTrue(data['source_match'] and data['pool_match'] and data['ledger_match'])

    def test_event_failure_rolls_back_source_correction_journal_audit_and_pools(self):
        with tenant_context(self.f.a):
            opening, epoch = self.seed()
            for target in ('inventory.value_events._complete','inventory.value_events.CostValueLine.objects.bulk_create'):
                before = self.counts(); key = uuid.uuid4()
                with patch(target,side_effect=RuntimeError('Synthetic event failure')),self.assertRaises(RuntimeError):
                    self.core.core.reverse(opening,operation_key=key)
                self.assertEqual(self.counts(),before)
                self.assertTrue(self.detail(epoch)['active'])
            self.core.core.reverse(opening,operation_key=key)

    def test_sql_requires_opening_and_correction_events_in_same_transaction(self):
        with tenant_context(self.f.a):
            opening = self.core.core.post(); before = self.counts()
            with patch('inventory.value_events._record',return_value=None),self.assertRaises(IntegrityError),transaction.atomic():
                seed_epoch(self.f.owner.pk,**self.core.values(opening))
            self.assertEqual(self.counts(),before)
            epoch = seed_epoch(self.f.owner.pk,**self.core.values(opening)); before = self.counts()
            with patch('inventory.value_events._retire',return_value=None),self.assertRaises(IntegrityError),transaction.atomic():
                self.core.core.reverse(opening)
            self.assertEqual(self.counts(),before); self.assertTrue(self.detail(epoch)['active'])

    def test_sql_forged_orphan_late_lines_and_direct_pool_transition_denied(self):
        with tenant_context(self.f.a):
            old_opening = self.core.core.post()
            foreign_source = self.core.core.reverse(old_opening)
            opening = self.core.core.post()
            for bad in ({'after_value':'1.00'},{'after_quantity':3},{'after_version':2}):
                with self.subTest(bad=bad),self.assertRaises(IntegrityError),transaction.atomic():
                    with patch('inventory.value_events._record',return_value=None):
                        epoch = seed_epoch(self.f.owner.pk,**self.core.values(opening))
                    event = CostValueEvent.objects.create(epoch=epoch,source=opening,operation_key=uuid.uuid4(),created_by=self.f.owner)
                    pool = epoch.pools.get()
                    CostValueLine.objects.create(**(dict(event=event,pool=pool,source_line=opening.lines.get(),
                        before_quantity=0,after_quantity=2,before_value=0,after_value=opening.total,before_version=0,after_version=1)|bad))
            with self.assertRaises(IntegrityError),transaction.atomic():
                with patch('inventory.value_events._record',return_value=None): epoch=seed_epoch(self.f.owner.pk,**self.core.values(opening))
                CostValueEvent.objects.create(epoch=epoch,source=opening,operation_key=uuid.uuid4(),created_by=self.f.owner)
                with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
            epoch=seed_epoch(self.f.owner.pk,**self.core.values(opening));event=epoch.events.get();line=event.lines.get()
            for action in (lambda:CostValueEvent.objects.filter(pk=event.pk).update(sealed=False),
                lambda:CostValueLine.objects.filter(pk=line.pk).update(after_value='1.00'),
                lambda:CostValueLine.objects.create(event=event,pool=line.pool,source_line=line.source_line,
                    before_quantity=0,after_quantity=2,before_value=0,after_value=opening.total,before_version=0,after_version=1),
                lambda:CostValueEvent.objects.create(epoch=epoch,source=foreign_source,reverses=event,
                    operation_key=uuid.uuid4(),created_by=self.f.owner),
                lambda:CostValueLine.objects.filter(pk=line.pk).delete(),
                lambda:CostValueEvent.objects.filter(pk=event.pk).delete(),
                lambda:CostPool.objects.filter(epoch=epoch).update(quantity=0,value=0,version=2,reserved=0)):
                with self.assertRaises(IntegrityError),transaction.atomic():action()

    def test_restricted_runtime_seed_and_correction_but_no_direct_transitions(self):
        with tenant_context(self.f.a):
            opening=self.core.core.post();role='qa_value_'+uuid.uuid4().hex[:12]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                grant_tenant_runtime(cursor,self.f.a.schema_name,role)
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    epoch=seed_epoch(self.f.owner.pk,**self.core.values(opening))
                    self.core.core.reverse(opening);self.assertTrue(self.detail(epoch)['ledger_match'])
                with self.assertRaises(IntegrityError),transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    CostPool.objects.filter(epoch=epoch).update(value=1)
                for table in ('inventory_costvalueevent','inventory_costvalueline'):
                    with self.assertRaises(ProgrammingError),transaction.atomic(),connection.cursor() as cursor:
                        cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                        cursor.execute(sql.SQL('DELETE FROM {} WHERE false').format(sql.Identifier(table)))
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_independent_same_key_and_competing_corrections_consume_source_once(self):
        with tenant_context(self.f.a):
            opening,epoch=self.seed();key=uuid.uuid4()
            results=self.core.core.parallel([lambda:self.core.core.reverse(opening,operation_key=key)]*2)
            self.assertEqual([r[0] for r in results],['ok','ok']);self.assertEqual(results[0][1],results[1][1])
            self.assertEqual(epoch.events.count(),2)
            opening,epoch=self.seed()
            results=self.core.core.parallel([lambda:self.core.core.reverse(opening),lambda:self.core.core.reverse(opening)])
            self.assertEqual(sorted(r[0] for r in results),['ok','rejected']);self.assertEqual(epoch.events.count(),2)

    def test_reader_redaction_no_current_stock_and_live_withdrawal_before_events(self):
        with tenant_context(self.f.a):
            opening,epoch=self.seed();self.core.core.reverse(opening)
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
            with CaptureQueriesContext(connection) as queries:data=self.detail(epoch,self.f.cashier.pk)
            self.assertTrue(data['ledger_match']);self.assertEqual(data['total'],0)
            self.assertFalse(any('inventory_stock' in q['sql'].lower() or 'catalog_variant' in q['sql'].lower() for q in queries))
            self.assertFalse(any(key in str(data) for key in ('operation_key','created_by','reason','payload_digest')))
            revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):self.detail(epoch,self.f.cashier.pk)
            self.assertFalse(any('inventory_costvalue' in q['sql'].lower() for q in queries))

    def test_additive_backfill_active_retired_epochs_preserves_sources_pools_and_public_absence(self):
        with tenant_context(self.f.a):
            original,retired=self.seed();self.core.core.reverse(original);current,active=self.seed()
            before=self.core.counts();pool_ids=set(CostPool.objects.values_list('id',flat=True))
            try:MigrationExecutor(connection).migrate([('inventory','0011_cost_epoch_seed_guards')])
            finally:MigrationExecutor(connection).migrate([('inventory','0016_delivery_cost_source_storage')])
            self.assertEqual(self.core.counts(),before);self.assertEqual(set(CostPool.objects.values_list('id',flat=True)),pool_ids)
            for epoch in (retired,active):
                data=self.detail(epoch);self.assertTrue(data['source_match'] and data['pool_match'] and data['ledger_match'])
            self.assertEqual(retired.events.count(),2);self.assertEqual(active.events.count(),1)
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('public.inventory_costvalueevent'),to_regclass('public.inventory_costvalueline')")
                self.assertEqual(cursor.fetchone(),(None,None))

    def test_reconciliation_detects_trusted_pool_drift_without_stock_reads(self):
        with tenant_context(self.f.a):
            opening,epoch=self.seed();pool=epoch.pools.get()
            with connection.cursor() as cursor:
                cursor.execute('ALTER TABLE inventory_costpool DISABLE TRIGGER inventory_pool_seed_guard')
                cursor.execute('UPDATE inventory_costpool SET value=value+0.01')
            try:
                data=self.detail(epoch);self.assertFalse(data['pool_match']);self.assertFalse(data['ledger_match']);self.assertTrue(data['source_match'])
            finally:
                with connection.cursor() as cursor:
                    cursor.execute('UPDATE inventory_costpool SET value=value-0.01')
                    cursor.execute('ALTER TABLE inventory_costpool ENABLE TRIGGER inventory_pool_seed_guard')
            self.assertTrue(self.detail(epoch)['pool_match'])
            with connection.cursor() as cursor:
                cursor.execute('ALTER TABLE inventory_costopeningline DISABLE TRIGGER inventory_opening_line_guard')
                cursor.execute('UPDATE inventory_costopeningline SET value=value+0.01 WHERE id=%s',[pool.opening_line_id])
            try:
                self.assertFalse(self.detail(epoch)['source_match'])
            finally:
                with connection.cursor() as cursor:
                    cursor.execute('UPDATE inventory_costopeningline SET value=value-0.01 WHERE id=%s',[pool.opening_line_id])
                    cursor.execute('ALTER TABLE inventory_costopeningline ENABLE TRIGGER inventory_opening_line_guard')
            self.assertTrue(self.detail(epoch)['source_match'])
