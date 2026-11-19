"""Fail-closed storage probes; privileged corruption is not valued-return proof."""
import uuid
from contextlib import contextmanager
from psycopg import sql
from django.db import connection,transaction,IntegrityError,ProgrammingError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase,override_settings
from django_tenants.utils import tenant_context
from directory.db_roles import grant_tenant_runtime
from inventory.models import CostReturnAllocation,CostValueEvent,CostValueLine
from sales.models import SaleReturn,SaleReturnLine
from inventory_tests import test_return_cost as fixtures


PROTECTED=('inventory','0023_atomic_return_cost')
PREVIOUS=('inventory','0021_reservation_workflow')


def restore_current_schema():
    # Restore the complete current graph before using current application code.
    executor = MigrationExecutor(connection)
    executor.migrate(executor.loader.graph.leaf_nodes())


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ReturnCostStorageTests(TransactionTestCase):
    def setUp(self):
        self.core=fixtures.SaleReturnCostReviewTests();self.core.client=self.client
        self.addCleanup(self.core.doCleanups);self.core.setUp();self.f=self.core.f;self.sale=self.core.sale
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def old_source(self,valued=False):
        self.sale.pay();delivery=self.sale.deliver();self.sale.c.manager();document=self.core.post_return(delivery)
        if valued:self.sale.source([self.sale.row()])
        opening,epoch=self.core.core.review.book(paid=valued)
        actual=self.core.core.post() if valued else None
        return document,opening,epoch,actual
    def counts(self):
        return self.core.states(),list(SaleReturn.objects.order_by('id').values()),list(SaleReturnLine.objects.order_by('id').values()),CostReturnAllocation.objects.count()
    def retained(self):
        with connection.cursor() as c:
            # Retained return history is protected at its owning stage. Later
            # issue-only guards without issue history may be safely removed first.
            c.execute("SELECT count(*) FROM django_migrations WHERE app='inventory' AND name=%s",[PROTECTED[1]])
            self.assertEqual(c.fetchone()[0],1)
            c.execute("SELECT count(*) FROM pg_trigger WHERE tgrelid IN('inventory_costvalueevent'::regclass,'inventory_costvalueline'::regclass,'inventory_costreturnallocation'::regclass) AND tgname IN('inventory_return_value_gate','inventory_return_allocation_gate') AND tgenabled='O'")
            self.assertEqual(c.fetchone()[0],3)
    @contextmanager
    def trusted_corruption(self,table,triggers):
        # Owner-only migration-corruption fixture, never a service/runtime bypass.
        with connection.cursor() as c:
            for trigger in triggers:c.execute(sql.SQL('ALTER TABLE {} DISABLE TRIGGER {}').format(sql.Identifier(table),sql.Identifier(trigger)))
        try:yield
        finally:
            with connection.cursor() as c:
                for trigger in triggers:c.execute(sql.SQL('ALTER TABLE {} ENABLE TRIGGER {}').format(sql.Identifier(table),sql.Identifier(trigger)))

    def test_additive_safe_roundtrip_preserves_actual_old_return_cash_stock_and_opening(self):
        with tenant_context(self.f.a):
            document,opening,epoch,_=self.old_source();before=self.counts()
            self.assertTrue(document.sealed);self.assertFalse(CostReturnAllocation.objects.exists())
            self.assertFalse(CostValueEvent.objects.filter(sale_return__isnull=False).exists())
            try:
                MigrationExecutor(connection).migrate([PREVIOUS])
                with connection.cursor() as c:
                    c.execute("SELECT to_regclass(current_schema()||'.inventory_costreturnallocation')");self.assertIsNone(c.fetchone()[0])
            finally:restore_current_schema()
            self.assertEqual(before,self.counts());self.retained()
            self.assertTrue(self.core.core.detail(epoch)['source_match'])
            with connection.cursor() as c:
                for name in ('inventory_costreturnallocation','inventory_gate_return_cost_storage()'):
                    c.execute('SELECT to_regclass(%s)' if '(' not in name else 'SELECT to_regprocedure(%s)',['public.'+name]);self.assertIsNone(c.fetchone()[0])
                constraints=connection.introspection.get_constraints(c,'inventory_costreturnallocation')
                self.assertTrue(any(x['foreign_key']==('sales_salereturnline','id') for x in constraints.values()))
                self.assertTrue(any(x['foreign_key']==('inventory_costdeliveryallocation','id') for x in constraints.values()))
                self.assertTrue(any(x['foreign_key']==('inventory_costvalueline','id') for x in constraints.values()))
                self.assertTrue(any(x['unique'] and x['columns']==['return_line_id'] for x in constraints.values()))
                self.assertTrue(any(x['unique'] and x['columns']==['reverses_id'] for x in constraints.values()))
                self.assertTrue(constraints['inventory_return_allocation_valid']['check'])

    def test_forged_return_event_line_zero_nonzero_allocation_and_relabelling_denied(self):
        with tenant_context(self.f.a):
            document,opening,epoch,actual=self.old_source(valued=True);before=self.counts()
            original=actual.lines.get().cost_allocation;event=epoch.events.get(source=opening);value_line=event.lines.get()
            for source in (None,opening):
                with self.assertRaises(IntegrityError),transaction.atomic():
                    CostValueEvent.objects.create(epoch=epoch,source=source,sale_return=document,return_snapshot={},
                        operation_key=uuid.uuid4(),created_by_id=self.f.cashier.pk)
            with self.assertRaises(IntegrityError),transaction.atomic():
                CostValueLine.objects.create(event=event,pool=epoch.pools.get(),sale_return=document,
                    before_quantity=2,after_quantity=3,before_value='17.03',after_value='25.55',before_version=1,after_version=2)
            for value in ('0.00','8.52'):
                with self.assertRaises(IntegrityError),transaction.atomic():
                    CostReturnAllocation.objects.create(return_line=document.lines.get(),original_allocation=original,
                        value_line=original.value_line,quantity=1,value=value)
            for changes in (dict(return_snapshot={}),dict(sale_return=document,return_snapshot={},source=None)):
                with self.assertRaises(IntegrityError),transaction.atomic():CostValueEvent.objects.filter(pk=event.pk).update(**changes)
            with self.assertRaises(IntegrityError),transaction.atomic():CostValueLine.objects.filter(pk=value_line.pk).update(source_line=None,sale_return=document)
            self.assertEqual(before,self.counts());self.assertTrue(self.core.core.detail(epoch)['ledger_match'])

    def test_runtime_guarded_insert_immutable_history_and_existing_sources(self):
        with tenant_context(self.f.a):
            document,opening,epoch,actual=self.old_source(valued=True);original=actual.lines.get().cost_allocation;before=self.counts()
            role='qa_return_store_'+uuid.uuid4().hex[:10]
            with connection.cursor() as c:
                c.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                grant_tenant_runtime(c,self.f.a.schema_name,role)
                c.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)))
                c.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as c:
                    c.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    self.assertEqual(CostReturnAllocation.objects.count(),0)
                    for privilege in ('UPDATE','DELETE','TRUNCATE'):
                        c.execute("SELECT has_table_privilege(current_user,'inventory_costreturnallocation',%s)",[privilege]);self.assertFalse(c.fetchone()[0])
                    for table,column in [('inventory_costvalueevent','sale_return_id'),('inventory_costvalueevent','return_snapshot'),('inventory_costvalueline','sale_return_id')]:
                        c.execute('SELECT has_column_privilege(current_user,%s,%s,%s)',[table,column,'UPDATE']);self.assertFalse(c.fetchone()[0])
                query='INSERT INTO inventory_costreturnallocation(id,return_line_id,original_allocation_id,value_line_id,quantity,value) VALUES(%s,%s,%s,%s,1,0)'
                params=[uuid.uuid4(),document.lines.get().pk,original.pk,original.value_line_id]
                for statement in (query,'UPDATE inventory_costreturnallocation SET value=0 WHERE false','DELETE FROM inventory_costreturnallocation WHERE false','TRUNCATE inventory_costreturnallocation'):
                    with self.assertRaises(IntegrityError if statement==query else ProgrammingError),transaction.atomic(),connection.cursor() as c:
                        c.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)));c.execute(statement,params if statement==query else None)
                with connection.cursor() as c:c.execute(sql.SQL('GRANT INSERT ON inventory_costreturnallocation TO {}').format(sql.Identifier(role)))
                with self.assertRaises(IntegrityError),transaction.atomic(),connection.cursor() as c:
                    c.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)));c.execute(query,params)
                with self.assertRaises(IntegrityError),transaction.atomic(),connection.cursor() as c:
                    c.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    CostValueEvent.objects.create(epoch=epoch,sale_return=document,return_snapshot={},operation_key=uuid.uuid4(),created_by_id=self.f.cashier.pk)
                self.assertEqual(before,self.counts())
                with transaction.atomic(),connection.cursor() as c:
                    c.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    self.core.core.reverse(actual);self.assertTrue(self.core.core.detail(epoch)['ledger_match'])
            finally:
                with connection.cursor() as c:
                    c.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)));c.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_privileged_injected_allocation_refuses_downgrade_before_gate_removal(self):
        with tenant_context(self.f.a):
            document,_,_,actual=self.old_source(valued=True);original=actual.lines.get().cost_allocation;before=self.counts();key=uuid.uuid4()
            with self.trusted_corruption('inventory_costreturnallocation',['inventory_return_allocation_gate']):
                CostReturnAllocation.objects.create(pk=key,return_line=document.lines.get(),original_allocation=original,value_line=original.value_line,quantity=1,value='0.00')
            try:
                with self.assertRaisesMessage(RuntimeError,'retained source/allocation history'):MigrationExecutor(connection).migrate([PREVIOUS])
                self.retained();self.assertTrue(CostReturnAllocation.objects.filter(pk=key).exists())
                with self.assertRaises(IntegrityError),transaction.atomic():CostReturnAllocation.objects.filter(pk=key).update(value='1.00')
                with self.assertRaises(IntegrityError),transaction.atomic():CostReturnAllocation.objects.filter(pk=key).delete()
            finally:
                with self.trusted_corruption('inventory_costreturnallocation',['inventory_return_allocation_gate']):CostReturnAllocation.objects.filter(pk=key).delete()
                restore_current_schema()
            self.assertEqual(before,self.counts())

    def test_privileged_injected_return_event_refuses_loss_without_rewriting_opening(self):
        with tenant_context(self.f.a):
            document,opening,epoch,_=self.old_source();event=epoch.events.get();before=self.counts()
            triggers=['inventory_return_value_gate','inventory_value_event_guard']
            with self.trusted_corruption('inventory_costvalueevent',triggers):
                CostValueEvent.objects.filter(pk=event.pk).update(source=None,sale_return=document,return_snapshot={})
            try:
                with self.assertRaisesMessage(RuntimeError,'retained source/allocation history'):MigrationExecutor(connection).migrate([PREVIOUS])
                self.retained()
                with self.assertRaises(IntegrityError),transaction.atomic():CostValueEvent.objects.filter(pk=event.pk).update(return_snapshot=None)
            finally:
                with self.trusted_corruption('inventory_costvalueevent',triggers):
                    CostValueEvent.objects.filter(pk=event.pk).update(source=opening,sale_return=None,return_snapshot=None)
                restore_current_schema()
            self.assertEqual(before,self.counts());self.assertTrue(self.core.core.detail(epoch)['source_match'])

    def test_privileged_injected_return_line_refuses_loss_before_columns_drop(self):
        with tenant_context(self.f.a):
            document,_,epoch,_=self.old_source();line=epoch.events.get().lines.get();original=line.source_line_id;before=self.counts()
            triggers=['inventory_return_value_gate','inventory_value_line_guard']
            with self.trusted_corruption('inventory_costvalueline',triggers):
                CostValueLine.objects.filter(pk=line.pk).update(source_line=None,sale_return=document)
            try:
                with self.assertRaisesMessage(RuntimeError,'retained source/allocation history'):MigrationExecutor(connection).migrate([PREVIOUS])
                self.retained()
                with self.assertRaises(IntegrityError),transaction.atomic():CostValueLine.objects.filter(pk=line.pk).update(sale_return=None)
            finally:
                with self.trusted_corruption('inventory_costvalueline',triggers):
                    CostValueLine.objects.filter(pk=line.pk).update(source_line_id=original,sale_return=None)
                restore_current_schema()
            self.assertEqual(before,self.counts());self.assertTrue(self.core.core.detail(epoch)['source_match'])
