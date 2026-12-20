import uuid
from django.contrib.auth import get_user_model
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from psycopg import sql
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,connections,transaction,IntegrityError,ProgrammingError,close_old_connections
from django.test import TransactionTestCase,override_settings,Client
from django.test.utils import CaptureQueriesContext
from django.db.migrations.executor import MigrationExecutor
from django_tenants.utils import tenant_context
from access.services import assign_role,revoke_role,revoke_branch_access,transfer_ownership
from directory.db_roles import grant_tenant_runtime
from finance.models import JournalEntry
from inventory.models import StockMovement
from suppliers.models import Supplier,SupplierRevision
from suppliers.services import save_supplier
from workspace_tests import test_workspace as fixtures

@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SupplierTests(TransactionTestCase):
    def setUp(self):
        self.f=fixtures.WorkspaceTests();self.f.client=self.client
        self.addCleanup(self.f.doCleanups);self.f.setUp()
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def values(self,**changes):
        return dict(code=' supplier-1 ',data=dict(name='Synthetic supplier',phone='',email='',address='',tax_reference='',active=True),
            expected_version=0,operation_key=uuid.uuid4(),reason='HIDDEN_SUPPLIER_REASON')|changes
    def save(self,**changes):return save_supplier(self.f.owner.pk,**self.values(**changes))

    def test_normalized_history_state_replay_and_no_financial_or_stock_effects(self):
        with tenant_context(self.f.a):
            values=self.values();first=save_supplier(self.f.owner.pk,**values)
            self.assertEqual(first.supplier.code,'SUPPLIER-1')
            second=save_supplier(self.f.owner.pk,supplier_id=first.supplier_id,code=None,expected_version=1,
                data=first.snapshot|{'active':False},operation_key=uuid.uuid4(),reason='Synthetic deactivate')
            self.assertEqual(save_supplier(self.f.owner.pk,**values).pk,first.pk)
            self.assertEqual((second.version,second.supplier.data['active']),(2,False))
            third=self.save(code=None,supplier_id=first.supplier_id,expected_version=2,data=first.snapshot|{'active':True})
            self.assertEqual((third.version,third.supplier.data['active']),(3,True))
            self.assertEqual(SupplierRevision.objects.count(),3)
            self.assertFalse(JournalEntry.objects.exists() or StockMovement.objects.exists())
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):self.save()
            other_owner=get_user_model().objects.get(username='owner')
            self.assertEqual(save_supplier(other_owner.pk,**self.values()).supplier.code,'SUPPLIER-1')

    def test_invalid_input_conflicts_stale_and_audit_rollback(self):
        with tenant_context(self.f.a):
            v=self.values();first=save_supplier(self.f.owner.pk,**v)
            for changes in ({'reason':'different'},{'code':'SUPPLIER-2'}):
                with self.assertRaises(ValidationError):save_supplier(self.f.owner.pk,**(v|changes))
            for changes in ({'code':'supplier-1'},{'code':'bad code'},{'expected_version':True},
                            {'data':v['data']|{'active':'false'}},{'data':v['data']|{'email':'bad'}},{'data':v['data']|{'name':''}},
                            {'data':v['data']|{'name':'<script>\x00'}},{'reason':''}):
                with self.assertRaises(ValidationError):self.save(**changes)
            with self.assertRaises(ValidationError):
                self.save(supplier_id=first.supplier_id,code=None,expected_version=0)
            with patch('suppliers.services.audit',side_effect=RuntimeError('Synthetic rollback')):
                with self.assertRaises(RuntimeError):self.save(code='ROLLBACK')
            self.assertEqual((Supplier.objects.count(),SupplierRevision.objects.count()),(1,1))

    def test_authorization_owner_accountant_branch_superuser_and_live_withdrawal(self):
        first=self.f.post('/suppliers/new/',self.form_values())
        self.assertEqual(first.status_code,302)
        self.f.login('cashier')
        with CaptureQueriesContext(connection) as queries:self.assertEqual(self.f.get('/suppliers/').status_code,403)
        self.assertFalse(any('suppliers_supplier' in q['sql'] for q in queries))
        with tenant_context(self.f.a):
            self.f.cashier.is_superuser=True;self.f.cashier.save(update_fields=['is_superuser'])
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='company_admin')
        self.assertEqual(self.f.get('/suppliers/').status_code,403)
        with tenant_context(self.f.a):
            grant=assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
        self.assertContains(self.f.get('/suppliers/'),'Synthetic supplier')
        with tenant_context(self.f.a):revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
        self.assertEqual(self.f.get(first.url).status_code,200)  # company identity, no branch financial data
        self.assertNotContains(self.f.get(first.url),'تعديل بيانات المورد')
        self.assertEqual(self.f.get(first.url+'edit/').status_code,403)
        with tenant_context(self.f.a):revoke_role(self.f.owner.pk,assignment_id=grant.pk)
        self.assertEqual(self.f.get(first.url).status_code,403)
        self.f.login()
        self.assertEqual(self.f.client.get(first.url,HTTP_HOST='b.r05.test').status_code,403)
        self.assertEqual(self.f.get(f'/suppliers/{uuid.uuid4()}/').status_code,403)

    def form_values(self,**changes):
        v=self.values();return dict(code=v['code'],**v['data'],expected_version='0',operation_key=str(v['operation_key']),reason=v['reason'])|changes

    def test_http_csrf_immutable_code_materialized_paging_and_safe_history(self):
        csrf=Client(enforce_csrf_checks=True);csrf.cookies=self.f.client.cookies.copy()
        csrf.get('/suppliers/new/',HTTP_HOST='a.r05.test')
        data=self.form_values()
        self.assertEqual(csrf.post('/suppliers/new/',data,HTTP_HOST='a.r05.test').status_code,403)
        response=csrf.post('/suppliers/new/',data|{'csrfmiddlewaretoken':csrf.cookies['csrftoken'].value},HTTP_HOST='a.r05.test')
        self.assertEqual(response.status_code,302)
        self.assertEqual(csrf.post(response.url+'edit/',data,HTTP_HOST='a.r05.test').status_code,403)
        self.assertNotContains(self.f.get(response.url),'HIDDEN_SUPPLIER_REASON')
        self.assertEqual(self.f.post(response.url,{}).status_code,405)
        with tenant_context(self.f.a):
            for n in range(21):self.save(code=f'S-{n}')
            row=Supplier.objects.get(code='SUPPLIER-1')
            for version in range(1,21):
                self.save(code=None,supplier_id=row.pk,expected_version=version,data=row.data|{'name':f'Revision {version}'})
            before=SupplierRevision.objects.count()
        self.assertEqual(len(self.f.get(response.url).context['history']),20)
        self.assertEqual(len(self.f.get(response.url,{'page':2}).context['history']),1)
        page=self.f.get('/suppliers/');self.assertEqual((page.context['paging'].paginator.count,len(page.context['paging'])),(22,20))
        self.assertEqual(len(self.f.get('/suppliers/',{'page':2}).context['paging']),2)
        self.assertEqual(self.f.get('/suppliers/',{'q':'SUPPLIER-1'}).context['paging'].paginator.count,1)
        with tenant_context(self.f.a):self.assertEqual(SupplierRevision.objects.count(),before)

    def test_sql_identity_revision_and_incomplete_header_rejected(self):
        with tenant_context(self.f.a):
            first=self.save();row=first.supplier
            for operation in (lambda:Supplier.objects.filter(pk=row.pk).update(code='CHANGED'),
                              lambda:SupplierRevision.objects.filter(pk=first.pk).update(reason='changed'),
                              lambda:Supplier.objects.filter(pk=row.pk).update(version=2,data=row.data|{'name':'orphan'}),
                              lambda:Supplier.objects.create(code='ORPHAN',data=row.data,created_by=self.f.owner)):
                with self.assertRaises(IntegrityError),transaction.atomic():
                    operation()
                    with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
            self.assertEqual((Supplier.objects.count(),SupplierRevision.objects.count()),(1,1))
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('public.suppliers_supplier')");self.assertIsNone(cursor.fetchone()[0])

    def test_concurrent_same_request_and_competing_version(self):
        values=self.values();barrier=Barrier(2)
        def worker(v):
            close_old_connections()
            try:
                with tenant_context(self.f.a):
                    barrier.wait(timeout=20)
                    try:return str(save_supplier(self.f.owner.pk,**v).pk)
                    except ValidationError:return 'stale'
            finally:connections.close_all()
        with ThreadPoolExecutor(2) as pool:results=list(pool.map(worker,[values,values]))
        self.assertEqual(results[0],results[1])
        with tenant_context(self.f.a):row=Supplier.objects.get()
        barrier=Barrier(2)
        edits=[self.values(code=None,supplier_id=row.pk,expected_version=1,data=row.data|{'name':name}) for name in ('A','B')]
        with ThreadPoolExecutor(2) as pool:results=list(pool.map(worker,edits))
        self.assertEqual(results.count('stale'),1)
        with tenant_context(self.f.a):self.assertEqual(SupplierRevision.objects.count(),2)

    def test_restricted_runtime_positive_save_and_immutable_grants(self):
        with tenant_context(self.f.a):
            role='qa_supplier_'+uuid.uuid4().hex[:12]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                grant_tenant_runtime(cursor,self.f.a.schema_name,role)
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    first=self.save()
                    self.save(code=None,supplier_id=first.supplier_id,expected_version=1,data=first.snapshot|{'active':False})
                for statement in ('UPDATE suppliers_supplier SET code=code WHERE false','DELETE FROM suppliers_supplier WHERE false','UPDATE suppliers_supplierrevision SET reason=reason WHERE false'):
                    with self.assertRaises(ProgrammingError),transaction.atomic(),connection.cursor() as cursor:
                        cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)));cursor.execute(statement)
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_additive_guard_migration_preserves_supplier_and_identity(self):
        with tenant_context(self.f.a):
            MigrationExecutor(connection).migrate([('suppliers','0001_initial')])
            try:
                first=self.save()
                owner_id=self.f.owner.pk
            finally:MigrationExecutor(connection).migrate([('suppliers','0002_supplier_guards')])
            row=Supplier.objects.get(pk=first.supplier_id)
            self.assertEqual((row.code,row.created_by_id,row.data),(first.supplier.code,owner_id,first.snapshot))
            self.save(code=None,supplier_id=row.pk,expected_version=1,data=row.data|{'active':False})

    def test_stored_write_recovery_rechecks_ownership_and_actor_before_lookup(self):
        with tenant_context(self.f.a):
            values=self.values();save_supplier(self.f.owner.pk,**values)
            self.f.owner.is_superuser=True;self.f.owner.save(update_fields=['is_superuser'])
            transfer_ownership(self.f.owner.pk,new_owner_id=self.f.cashier.pk,password=fixtures.PASSWORD)
            with CaptureQueriesContext(connection) as queries:
                with self.assertRaises(PermissionDenied):save_supplier(self.f.owner.pk,**values)
            self.assertFalse(any('suppliers_' in q['sql'].lower() for q in queries))
            with self.assertRaises(ValidationError):save_supplier(self.f.cashier.pk,**values)
            self.assertEqual((Supplier.objects.count(),SupplierRevision.objects.count()),(1,1))
