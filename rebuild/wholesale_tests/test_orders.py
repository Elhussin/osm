import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,connections,transaction,DatabaseError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase,override_settings,Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.services import assign_role,revoke_branch_access
from access.models import AuditEvent
from catalog.services import create_product,create_variant,update_variant
from finance.services import save_fiscal_profile
from finance_tests.test_fiscal import data
from sales.taxes import revise_treatment
from sales.models import CashShift,SaleOrder,TaxQuote
from wholesale.models import TradeOrder,TradeOrderRevision
from wholesale.orders import save_order,cancel_order,order_detail,orders_list
from . import test_customers as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TradeOrderTests(TransactionTestCase):
    def setUp(self):
        self.t=fixtures.TradeCustomerTests();self.t.client=self.client;self.addCleanup(self.t.doCleanups);self.t.setUp();self.f=self.t.f
        with tenant_context(self.f.a):
            self.customer=self.t.save()
            product=create_product(self.f.owner.pk,code_value='DRAFT-P',name='Synthetic commercial accessory',kind='accessory')
            self.variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='DRAFT-SKU',unit='piece',base_price='100',specifications={})
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def setup_tax(self):
        save_fiscal_profile(self.f.owner.pk,data=data(),expected_version=0,operation_key=uuid.uuid4(),reason='Synthetic seller setup')
        self.tax()
    def tax(self,**changes):
        return revise_treatment(self.f.owner.pk,**(dict(variant_id=self.variant.pk,expected_version=0,valid_from=timezone.localdate(),state='reviewed',category='S',basis='Synthetic tax evidence',operation_key=uuid.uuid4(),reason='Synthetic review')|changes))
    def args(self,**changes):
        return dict(branch_id=self.f.branch.pk,customer_id=self.customer.customer_id,lines=[dict(sku='DRAFT-SKU',quantity=2,discount_kind='amount',discount_value='10')],
            document_discount_kind='amount',document_discount_value='20',expected_version=0,operation_key=uuid.uuid4(),reason='Synthetic draft')|changes
    def save(self,**changes):return save_order(self.f.owner.pk,**self.args(**changes))
    def no_effects(self):return self.t.effects()[2:6]+(CashShift.objects.count(),SaleOrder.objects.count(),TaxQuote.objects.count())

    def test_actual_draft_versions_snapshot_replay_cancel_and_no_posting(self):
        with tenant_context(self.f.a):
            self.setup_tax();before=self.no_effects();args=self.args()
            with CaptureQueriesContext(connection) as queries:first=save_order(self.f.owner.pk,**args)
            self.assertFalse(any('clinical_' in q['sql'] for q in queries))
            self.assertEqual(str(first.payable),'200.00');self.assertEqual(first.snapshot['totals']['vat'],'26.09')
            self.assertNotIn('credit_limit',first.snapshot['customer']);self.assertNotIn('branch_ids',first.snapshot['customer'])
            count=AuditEvent.objects.count();self.assertEqual(save_order(self.f.owner.pk,**args).pk,first.pk);self.assertEqual(AuditEvent.objects.count(),count)
            update_variant(self.f.owner.pk,variant_id=self.variant.pk,expected_version=1,base_price='120',active=True)
            second=self.save(order_id=first.order_id,expected_version=1)
            self.assertEqual(second.snapshot['sources'][0]['catalog']['unit_price'],'120.00');self.assertEqual(first.snapshot['sources'][0]['catalog']['unit_price'],'100.00')
            with self.assertRaises(ValidationError):self.save(order_id=first.order_id,expected_version=1)
            cancel=dict(branch_id=self.f.branch.pk,customer_id=self.customer.customer_id,order_id=first.order_id,expected_version=2,operation_key=uuid.uuid4(),reason='Synthetic cancellation')
            last=cancel_order(self.f.owner.pk,**cancel);self.assertEqual(last.state,'cancelled');self.assertEqual(last.snapshot,second.snapshot)
            self.assertEqual(cancel_order(self.f.owner.pk,**cancel).pk,last.pk)
            with self.assertRaises(ValidationError):self.save(order_id=first.order_id,expected_version=3)
            detail=order_detail(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=self.customer.customer_id,order_id=first.order_id)
            self.assertEqual(len(detail['history']),3);self.assertEqual(orders_list(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=self.customer.customer_id)['paging'].paginator.count,1)
            self.assertEqual(before,self.no_effects())

    def test_failure_scope_and_http_csrf_tamper(self):
        with tenant_context(self.f.a):
            with self.assertRaises(ValidationError):self.save()
            save_fiscal_profile(self.f.owner.pk,data=data(),expected_version=0,operation_key=uuid.uuid4(),reason='Synthetic fiscal')
            with self.assertRaises(ValidationError):self.save()
            self.tax();self.tax(expected_version=1,state='blocked',category='')
            with self.assertRaises(ValidationError):self.save()
            self.tax(expected_version=2)
            before=self.no_effects()
            with self.assertRaises(ValidationError):self.save(lines=[dict(sku='DRAFT-SKU',quantity=1,unit_price='1',discount_kind='amount',discount_value='0')])
            with self.assertRaises(ValidationError):self.save(document_discount_value='999')
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='catalog_reader')
            first=save_order(self.f.cashier.pk,**self.args())
            self.assertEqual(before,self.no_effects())
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):self.save()
        self.f.login();client=Client(enforce_csrf_checks=True);client.cookies=self.f.client.cookies.copy()
        url=reverse('trade-order-new',args=[self.f.branch.pk,self.customer.customer_id]);self.assertEqual(client.get(url,HTTP_HOST='a.r05.test').status_code,200)
        csrf=client.cookies['csrftoken'].value
        body={'document_discount_kind':'amount','document_discount_value':'0','reason':'Synthetic HTTP','expected_version':0,'operation_key':str(uuid.uuid4()),
            'lines-TOTAL_FORMS':1,'lines-INITIAL_FORMS':0,'lines-0-sku':'DRAFT-SKU','lines-0-quantity':1,'lines-0-discount_kind':'amount','lines-0-discount_value':'0',
            'customer_id':str(uuid.uuid4()),'branch_id':str(uuid.uuid4()),'state':'confirmed','payable':'0'}
        self.assertEqual(client.post(url,body,HTTP_HOST='a.r05.test').status_code,403)
        response=client.post(url,body|dict(csrfmiddlewaretoken=csrf),HTTP_HOST='a.r05.test');self.assertEqual(response.status_code,302)
        self.assertContains(client.get(response.url,HTTP_HOST='a.r05.test'),'115.00 SAR')
        with tenant_context(self.f.a):
            revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
            with CaptureQueriesContext(connection) as queries:
                with self.assertRaises(PermissionDenied):order_detail(self.f.cashier.pk,branch_id=self.f.branch.pk,customer_id=self.customer.customer_id,order_id=first.order_id)
            self.assertFalse(any('wholesale_tradeorder' in q['sql'] for q in queries))

    def test_native_runtime_audit_incomplete_and_retained_loss(self):
        with tenant_context(self.f.a):
            self.setup_tax()
            with self.t.role():first=self.save()
            before=list(TradeOrderRevision.objects.values());audit_count=AuditEvent.objects.count()
            for table in ('wholesale_tradeorder','wholesale_tradeorderrevision'):
                with self.assertRaises(DatabaseError),transaction.atomic(),connection.cursor() as c:c.execute(f'UPDATE {table} SET id=id')
                with self.assertRaises(DatabaseError),transaction.atomic(),connection.cursor() as c:c.execute(f'DELETE FROM {table}')
            with self.assertRaises(DatabaseError),transaction.atomic():
                with patch('wholesale.orders.audit',return_value=None):self.save()
            with self.assertRaises(DatabaseError),transaction.atomic():
                TradeOrder.objects.create(branch=self.f.branch,customer_id=self.customer.customer_id,created_by=self.f.owner)
                with connection.cursor() as c:c.execute('SET CONSTRAINTS ALL IMMEDIATE')
            fields={field.name:getattr(first,field.name) for field in first._meta.fields if field.name not in ('id','created_at')}
            with self.assertRaises(DatabaseError),transaction.atomic():TradeOrderRevision.objects.create(**(fields|dict(version=2,state='confirmed',operation_key=uuid.uuid4())))
            try:
                with self.assertRaises(RuntimeError):MigrationExecutor(connection).migrate([('wholesale','0001_commercial_customers')])
            finally:MigrationExecutor(connection).migrate([('wholesale','0012_atomic_trade_refunds')])
            self.assertEqual(before,list(TradeOrderRevision.objects.values()));self.assertEqual(audit_count,AuditEvent.objects.count())

    def test_independent_concurrent_version_and_same_key(self):
        with tenant_context(self.f.a):self.setup_tax();first=self.save()
        def race(args):
            barrier=Barrier(2)
            def worker(i):
                connections.close_all()
                try:
                    with tenant_context(self.f.a):
                        barrier.wait(timeout=15)
                        try:return str(save_order(self.f.owner.pk,**args(i)).pk)
                        except ValidationError:return 'stale'
                finally:connections.close_all()
            with ThreadPoolExecutor(max_workers=2) as pool:return list(pool.map(worker,range(2)))
        same=self.args();results=race(lambda i:same);self.assertEqual(results[0],results[1])
        results=race(lambda i:self.args(order_id=first.order_id,expected_version=1,reason=f'Synthetic competing {i}'))
        self.assertEqual(results.count('stale'),1)
        with tenant_context(self.f.a):self.assertEqual(TradeOrder.objects.count(),2);self.assertEqual(TradeOrderRevision.objects.count(),3)
