import uuid
from decimal import Decimal
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,connections,close_old_connections,transaction,IntegrityError
from django.test import TransactionTestCase,override_settings,Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django_tenants.utils import tenant_context
from access.services import create_branch,grant_branch_access,revoke_branch_access,create_member,assign_role
from access.models import AuditEvent
from finance.models import JournalEntry
from inventory.models import StockMovement
from clinical.models import Customer,Prescription
from wholesale.services import save_customer,customer_detail,customer_list
from wholesale.models import TradeCustomer,CustomerRevision
from workspace_tests import test_workspace as fixtures
from purchasing_tests import test_source_fence as role_fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TradeCustomerTests(TransactionTestCase):
    role=role_fixtures.PurchaseSourceFenceTests.role
    def setUp(self):
        self.f=fixtures.WorkspaceTests();self.f.client=self.client
        self.addCleanup(self.f.doCleanups);self.f.setUp()
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def values(self,**changes):
        return dict(code='TRADE-1',data=dict(name='Synthetic trade customer',phone='',email='',address='',tax_reference='',active=True),
            branch_ids=[str(self.f.branch.pk)],credit_enabled=True,credit_limit='1000.00',payment_days=30,
            expected_version=0,operation_key=uuid.uuid4(),reason='Synthetic explicit commercial terms')|changes
    def save(self,**changes):return save_customer(self.f.owner.pk,**self.values(**changes))
    def effects(self):
        return (list(TradeCustomer.objects.order_by('pk').values()),list(CustomerRevision.objects.order_by('pk').values()),
            JournalEntry.objects.count(),StockMovement.objects.count(),Customer.objects.count(),Prescription.objects.count(),
            list(AuditEvent.objects.order_by('pk').values()))

    def test_actual_profile_terms_revision_and_read(self):
        with tenant_context(self.f.a):
            before=self.effects()[2:6]
            first=self.save()
            detail=customer_detail(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=first.customer_id)
            self.assertEqual(detail['credit_limit'],Decimal('1000.00'));self.assertEqual(detail['payment_days'],30)
            values=self.values(customer_id=first.customer_id,code=None,expected_version=1,credit_limit='1500.00')
            second=save_customer(self.f.owner.pk,**values)
            self.assertEqual(second.version,2);self.assertEqual(first.credit_limit,Decimal('1000.00'))
            self.assertEqual(customer_list(self.f.owner.pk,branch_id=self.f.branch.pk)['paging'].paginator.count,1)
            self.assertEqual(TradeCustomer.objects.count(),1);self.assertEqual(CustomerRevision.objects.count(),2)
            self.assertEqual(before,self.effects()[2:6])
            for change in ({'data':first.data|{'prescription':'FORBIDDEN'}},{'credit_limit':1.5},{'credit_enabled':True,'payment_days':0},
                           {'credit_enabled':False,'credit_limit':'1.00'},{'payment_days':True}):
                with self.subTest(change=change),self.assertRaises(ValidationError):self.save(code='INVALID',**change)

    def test_branch_removal_current_replay_history_financial_hiding_and_no_medical_reads(self):
        with tenant_context(self.f.a):
            other=create_branch(self.f.owner.pk,code='TRADE-OTHER',name='HIDDEN_OTHER_BRANCH')
            grant_branch_access(self.f.owner.pk,user_id=self.f.owner.pk,branch_id=other.pk)
            args=self.values(branch_ids=[str(self.f.branch.pk),str(other.pk)],reason='HIDDEN_HISTORY_OTHER_BRANCH')
            first=save_customer(self.f.owner.pk,**args)
            clerk=customer_detail(self.f.cashier.pk,branch_id=self.f.branch.pk,customer_id=first.customer_id)
            self.assertIsNone(clerk['credit_limit']);self.assertEqual(clerk['history'],[]);self.assertNotIn('branch_ids',clerk)
            self.save(code=None,customer_id=first.customer_id,expected_version=1,branch_ids=[str(other.pk)])
            self.assertEqual(customer_list(self.f.cashier.pk,branch_id=self.f.branch.pk)['paging'].paginator.count,0)
            with self.assertRaises(PermissionDenied):customer_detail(self.f.cashier.pk,branch_id=self.f.branch.pk,customer_id=first.customer_id)
            revoke_branch_access(self.f.owner.pk,user_id=self.f.owner.pk,branch_id=other.pk)
            with self.assertRaises(PermissionDenied):save_customer(self.f.owner.pk,**args)
            grant_branch_access(self.f.owner.pk,user_id=self.f.owner.pk,branch_id=other.pk)
            self.save(code=None,customer_id=first.customer_id,expected_version=2,branch_ids=[str(self.f.branch.pk)])
            revoke_branch_access(self.f.owner.pk,user_id=self.f.owner.pk,branch_id=other.pk)
            detail=customer_detail(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=first.customer_id)
            self.assertEqual([r['version'] for r in detail['history']],[3])
            accountant=create_member(self.f.owner.pk,username='trade_accountant',password=fixtures.PASSWORD)
            assign_role(self.f.owner.pk,user_id=accountant.pk,role_code='accountant')
            grant_branch_access(self.f.owner.pk,user_id=accountant.pk,branch_id=self.f.branch.pk)
            with CaptureQueriesContext(connection) as queries:
                details=customer_detail(accountant.pk,branch_id=self.f.branch.pk,customer_id=first.customer_id)
            self.assertEqual(details['credit_limit'],Decimal('1000.00'))
            self.assertFalse(any('clinical_' in q['sql'].lower() for q in queries))
            with CaptureQueriesContext(connection) as queries:
                with self.assertRaises(PermissionDenied):save_customer(accountant.pk,**self.values(code='DENIED'))
            self.assertFalse(any('wholesale_' in q['sql'].lower() for q in queries))
        with tenant_context(self.f.b),self.assertRaises(PermissionDenied):
            customer_detail(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=first.customer_id)

    def test_native_runtime_incomplete_audit_immutability_and_refused_loss(self):
        with tenant_context(self.f.a):
            with self.role():row=self.save()
            before=self.effects()
            with self.assertRaises(IntegrityError),transaction.atomic():TradeCustomer.objects.filter(pk=row.customer_id).update(code='CHANGED')
            with self.assertRaises(IntegrityError),transaction.atomic():CustomerRevision.objects.filter(pk=row.pk).update(credit_limit=1)
            with patch('wholesale.services.audit',return_value=None):
                with self.assertRaisesRegex(IntegrityError,'audit incomplete'):
                    self.save(code=None,customer_id=row.customer_id,expected_version=1)
            self.assertEqual(before,self.effects())
            with self.assertRaisesRegex(IntegrityError,'revision and audit incomplete'),transaction.atomic():
                TradeCustomer.objects.create(code='INCOMPLETE',created_by_id=self.f.owner.pk)
                with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS trade_master_complete IMMEDIATE')
            with self.assertRaisesRegex(IntegrityError,'commercial fields only'),transaction.atomic():
                CustomerRevision.objects.create(customer=row.customer,version=2,data=row.data|{'patient_id':str(uuid.uuid4())},
                    branch_ids=row.branch_ids,credit_enabled=True,credit_limit=1000,payment_days=30,operation_key=uuid.uuid4(),
                    payload_digest='a'*64,reason='Synthetic invalid clinical coupling',created_by_id=self.f.owner.pk)
            from django.db.migrations.executor import MigrationExecutor
            with self.assertRaisesRegex(RuntimeError,'Retained commercial customers'):
                MigrationExecutor(connection).migrate([('wholesale',None)])
            self.assertEqual(before,self.effects())

    def test_replay_stale_and_concurrent_versions(self):
        with tenant_context(self.f.a):
            args=self.values();first=save_customer(self.f.owner.pk,**args);before=self.effects()
            self.assertEqual(save_customer(self.f.owner.pk,**args).pk,first.pk);self.assertEqual(before,self.effects())
            with self.assertRaises(ValidationError):save_customer(self.f.owner.pk,**(args|{'credit_limit':'999.00'}))
            values=[self.values(code=None,customer_id=first.customer_id,expected_version=1,credit_limit=value) for value in ('1500.00','2000.00')]
        barrier=Barrier(2)
        def worker(values):
            close_old_connections()
            try:
                with tenant_context(self.f.a):
                    barrier.wait(timeout=30)
                    try:return save_customer(self.f.owner.pk,**values).version
                    except ValidationError:return 'stale'
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:result=list(pool.map(worker,values))
        self.assertEqual(sorted(map(str,result)),['2','stale'])
        with tenant_context(self.f.a):self.assertEqual(CustomerRevision.objects.count(),2)

    def test_http_csrf_escaping_owner_create_and_query_bound(self):
        self.f.login();client=Client(enforce_csrf_checks=True);client.cookies=self.f.client.cookies.copy()
        url=reverse('trade-customer-new');response=client.get(url,HTTP_HOST='a.r05.test');self.assertEqual(response.status_code,200)
        csrf=client.cookies['csrftoken'].value
        body=dict(code='HTTP-TRADE',name='<b>Trade</b>',phone='',email='',address='',tax_reference='',active='on',
            branches=[str(self.f.branch.pk)],credit_enabled='on',credit_limit='2500.00',payment_days=45,
            reason='Synthetic commercial HTTP',expected_version=0,operation_key=uuid.uuid4())
        self.assertEqual(client.post(url,body,HTTP_HOST='a.r05.test').status_code,403)
        response=client.post(url,body|{'csrfmiddlewaretoken':csrf},HTTP_HOST='a.r05.test');self.assertEqual(response.status_code,302)
        self.assertContains(client.get(response.url,HTTP_HOST='a.r05.test'),'&lt;b&gt;Trade&lt;/b&gt;')
        with tenant_context(self.f.a):
            for i in range(21):self.save(code=f'PAGE-{i:02}')
            with CaptureQueriesContext(connection) as queries:result=customer_list(self.f.owner.pk,branch_id=self.f.branch.pk)
            self.assertEqual(result['paging'].paginator.count,22);self.assertEqual(len(result['paging']),20);self.assertLess(len(queries),65)
        self.f.login('cashier');client.cookies=self.f.client.cookies.copy()
        self.assertEqual(client.get(url,HTTP_HOST='a.r05.test').status_code,403)
