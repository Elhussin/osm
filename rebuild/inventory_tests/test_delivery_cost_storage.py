"""Additive tenant storage and fail-closed gates, not valued posting acceptance."""
import uuid
from psycopg import sql
from django.db import connection,transaction,IntegrityError,ProgrammingError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase,override_settings
from django_tenants.utils import tenant_context
from directory.db_roles import grant_tenant_runtime
from inventory.models import CostValueEvent,CostValueLine,CostDeliveryAllocation,CostPool
from inventory.cost_book import epoch_detail
from inventory.opening_posting import reverse_opening
from django.utils import timezone
from inventory_tests import test_delivery_cost as fixtures


PROTECTED=('inventory','0023_atomic_return_cost')
PREVIOUS=('inventory','0015_empty_coverage_guards')


def restore_current_schema():
    # Restore the complete current graph before using current application code.
    executor = MigrationExecutor(connection)
    executor.migrate(executor.loader.graph.leaf_nodes())


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class DeliveryCostStorageTests(TransactionTestCase):
    def setUp(self):
        self.review=fixtures.DeliveryCostReviewTests();self.review.client=self.client
        self.addCleanup(self.review.doCleanups);self.review.setUp()
        self.f=self.review.f;self.sale=self.review.sale

    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    def sources(self):
        # Real earlier UNVALUED delivery, then opening only its remaining stock.
        self.sale.pay();delivery=self.sale.deliver()
        opening,epoch=self.review.book(paid=False)
        return delivery,opening,epoch

    def counts(self):
        return (self.review.counts(),list(CostPool.objects.order_by('id').values_list('id','quantity','value','version','balance_version','reserved')),
            list(CostValueEvent.objects.order_by('id').values_list('id','source_id','empty_source_id','sealed')),
            list(CostValueLine.objects.order_by('id').values_list('id','event_id','pool_id','before_quantity','after_quantity','before_value','after_value')))

    def detail(self,epoch):return epoch_detail(self.f.owner.pk,branch_id=self.f.branch.pk,epoch_id=epoch.pk)

    def test_additive_tenant_schema_round_trip_preserves_real_unvalued_and_opening_history(self):
        with tenant_context(self.f.a):
            delivery,opening,epoch=self.sources();before=self.counts();line=delivery.lines.get()
            self.assertFalse(CostDeliveryAllocation.objects.exists())
            with self.assertRaises(CostDeliveryAllocation.DoesNotExist):_ = line.cost_allocation
            self.assertFalse(CostValueEvent.objects.exclude(delivery=None).exists())
            try:
                MigrationExecutor(connection).migrate([PREVIOUS])
                with connection.cursor() as cursor:
                    cursor.execute("SELECT to_regclass(current_schema()||'.inventory_costdeliveryallocation')")
                    self.assertIsNone(cursor.fetchone()[0])
            finally:restore_current_schema()
            self.assertEqual(before,self.counts());self.assertFalse(CostDeliveryAllocation.objects.exists())
            self.assertTrue(all(self.detail(epoch)[k] for k in ('source_match','pool_match','ledger_match')))
            self.assertFalse(self.detail(epoch)['can_operate'])
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('public.inventory_costdeliveryallocation')")
                self.assertIsNone(cursor.fetchone()[0])
                constraints=connection.introspection.get_constraints(cursor,'inventory_costdeliveryallocation')
            self.assertTrue(any(c['foreign_key']==('sales_saledeliveryline','id') for c in constraints.values()))
            self.assertTrue(any(c['foreign_key']==('inventory_costvalueline','id') for c in constraints.values()))
            self.assertTrue(any(c['unique'] and c['columns']==['delivery_line_id'] for c in constraints.values()))
            self.assertTrue(constraints['inventory_delivery_allocation_valid']['check'])

    def test_actual_sealed_unvalued_delivery_and_forged_zero_cannot_be_valued_retroactively(self):
        with tenant_context(self.f.a):
            delivery,opening,epoch=self.sources();before=self.counts();value_line=epoch.events.get().lines.get();line=delivery.lines.get()
            for source in (None,opening):
                with self.assertRaises(IntegrityError),transaction.atomic():
                    CostValueEvent.objects.create(epoch=epoch,source=source,delivery=delivery,
                        operation_key=uuid.uuid4(),created_by_id=self.f.cashier.pk)
            with self.assertRaises(IntegrityError),transaction.atomic():
                CostValueLine.objects.create(event=epoch.events.get(),pool=epoch.pools.get(),delivery=delivery,
                    before_quantity=1,after_quantity=0,before_value='17.03',after_value='0.00',before_version=1,after_version=2)
            for value in ('0.00','17.03'):
                with self.assertRaises(IntegrityError),transaction.atomic():
                    CostDeliveryAllocation.objects.create(delivery_line=line,value_line=value_line,quantity=1,value=value)
            self.assertEqual(before,self.counts());self.assertFalse(CostDeliveryAllocation.objects.exists())
            self.assertFalse(CostValueEvent.objects.exclude(delivery=None).exists())
            self.assertTrue(self.detail(epoch)['ledger_match'])

    def test_runtime_guarded_insert_and_immutable_history_but_existing_correction_works(self):
        with tenant_context(self.f.a):
            delivery,opening,epoch=self.sources();role='qa_delivery_store_'+uuid.uuid4().hex[:10]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                grant_tenant_runtime(cursor,self.f.a.schema_name,role)
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    self.assertEqual(CostDeliveryAllocation.objects.count(),0)
                    cursor.execute("SELECT has_table_privilege(current_user,'inventory_costdeliveryallocation','INSERT')")
                    self.assertTrue(cursor.fetchone()[0])
                    for privilege in ('UPDATE','DELETE','TRUNCATE'):
                        cursor.execute("SELECT has_table_privilege(current_user,'inventory_costdeliveryallocation',%s)",[privilege])
                        self.assertFalse(cursor.fetchone()[0])
                for query in ('INSERT INTO inventory_costdeliveryallocation(id,quantity,value,delivery_line_id,value_line_id) VALUES (%s,1,0,%s,%s)',
                              'UPDATE inventory_costdeliveryallocation SET value=0 WHERE false',
                              'DELETE FROM inventory_costdeliveryallocation WHERE false',
                              'TRUNCATE inventory_costdeliveryallocation'):
                    expected=IntegrityError if query.startswith('INSERT') else ProgrammingError
                    with self.assertRaises(expected),transaction.atomic(),connection.cursor() as cursor:
                        cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                        params=[uuid.uuid4(),delivery.lines.get().pk,epoch.events.get().lines.get().pk] if query.startswith('INSERT') else None
                        cursor.execute(query,params)
                with self.assertRaises(IntegrityError),transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    CostValueEvent.objects.create(epoch=epoch,delivery=delivery,operation_key=uuid.uuid4(),created_by_id=self.f.cashier.pk)
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    reverse_opening(self.f.owner.pk,branch_id=self.f.branch.pk,opening_id=opening.pk,effective_on=timezone.localdate(),
                        operation_key=uuid.uuid4(),reason='Synthetic original correction')
                    self.assertTrue(self.detail(epoch)['ledger_match'])
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def assert_protected_stage_retained(self):
        with connection.cursor() as cursor:
            # A later issue-only layer without issue history may unwind safely;
            # the actual delivery/return history must stop its owning downgrade.
            cursor.execute("SELECT count(*) FROM django_migrations WHERE app='inventory' AND name=%s",[PROTECTED[1]])
            self.assertEqual(cursor.fetchone()[0],1)
            cursor.execute("SELECT to_regclass(current_schema()||'.inventory_costdeliveryallocation')")
            self.assertIsNotNone(cursor.fetchone()[0])

    def test_privileged_injected_allocation_history_blocks_lossy_downgrade_and_keeps_guard(self):
        with tenant_context(self.f.a):
            delivery,opening,epoch=self.sources();before=self.counts();key=uuid.uuid4()
            # Trusted migration-corruption probe only, never a valid cost writer.
            with connection.cursor() as cursor:
                cursor.execute('ALTER TABLE inventory_costdeliveryallocation DISABLE TRIGGER inventory_delivery_allocation_gate')
                try:
                    cursor.execute('INSERT INTO inventory_costdeliveryallocation(id,quantity,value,delivery_line_id,value_line_id) VALUES (%s,1,0,%s,%s)',
                        [key,delivery.lines.get().pk,epoch.events.get().lines.get().pk])
                finally:cursor.execute('ALTER TABLE inventory_costdeliveryallocation ENABLE TRIGGER inventory_delivery_allocation_gate')
            try:
                with self.assertRaisesMessage(RuntimeError,'Refuse lossy'):MigrationExecutor(connection).migrate([PREVIOUS])
                self.assert_protected_stage_retained();self.assertTrue(CostDeliveryAllocation.objects.filter(pk=key).exists())
                with self.assertRaises(IntegrityError),transaction.atomic():CostDeliveryAllocation.objects.filter(pk=key).update(value=1)
                with self.assertRaises(IntegrityError),transaction.atomic():CostDeliveryAllocation.objects.filter(pk=key).delete()
            finally:
                with connection.cursor() as cursor:
                    cursor.execute('ALTER TABLE inventory_costdeliveryallocation DISABLE TRIGGER inventory_delivery_allocation_gate')
                    try:cursor.execute('DELETE FROM inventory_costdeliveryallocation WHERE id=%s',[key])
                    finally:cursor.execute('ALTER TABLE inventory_costdeliveryallocation ENABLE TRIGGER inventory_delivery_allocation_gate')
                restore_current_schema()
            self.assertEqual(before,self.counts())

    def test_privileged_injected_delivery_source_history_blocks_downgrade_without_rewriting_opening(self):
        with tenant_context(self.f.a):
            delivery,opening,epoch=self.sources();before=self.counts();event=epoch.events.get()
            with connection.cursor() as cursor:
                cursor.execute('ALTER TABLE inventory_costvalueevent DISABLE TRIGGER inventory_value_event_guard')
                try:cursor.execute('UPDATE inventory_costvalueevent SET source_id=NULL,delivery_id=%s WHERE id=%s',[delivery.pk,event.pk])
                finally:cursor.execute('ALTER TABLE inventory_costvalueevent ENABLE TRIGGER inventory_value_event_guard')
            try:
                with self.assertRaisesMessage(RuntimeError,'Refuse lossy'):MigrationExecutor(connection).migrate([PREVIOUS])
                self.assert_protected_stage_retained()
            finally:
                with connection.cursor() as cursor:
                    cursor.execute('ALTER TABLE inventory_costvalueevent DISABLE TRIGGER inventory_value_event_guard')
                    try:cursor.execute('UPDATE inventory_costvalueevent SET source_id=%s,delivery_id=NULL WHERE id=%s',[opening.pk,event.pk])
                    finally:cursor.execute('ALTER TABLE inventory_costvalueevent ENABLE TRIGGER inventory_value_event_guard')
                restore_current_schema()
            self.assertEqual(before,self.counts());self.assertTrue(self.detail(epoch)['source_match'])
