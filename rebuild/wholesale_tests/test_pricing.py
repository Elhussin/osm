from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from datetime import timedelta
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,connections,transaction,IntegrityError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase,override_settings,Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.services import assign_role,revoke_branch_access,create_branch,grant_branch_access,create_member
from catalog.services import create_product,create_variant,create_price_rule,quote_price,price_rules_for
from catalog.models import PriceRule
from wholesale.pricing import quote_trade_price,disable_trade_rule,price_workspace
from wholesale.services import save_customer
from . import test_customers as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TradePricingTests(TransactionTestCase):
    def setUp(self):
        self.t=fixtures.TradeCustomerTests();self.t.client=self.client
        self.addCleanup(self.t.doCleanups);self.t.setUp();self.f=self.t.f
        with tenant_context(self.f.a):
            self.profile=self.t.save();self.other=self.t.save(code='TRADE-2')
            p=create_product(self.f.owner.pk,code_value='TRADE-P',name='Synthetic accessory',kind='accessory')
            self.variant=create_variant(self.f.owner.pk,product_id=p.pk,sku='TRADE-SKU',unit='piece',base_price='100',specifications={})
            self.day=timezone.localdate()
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def rule(self,**changes):
        return create_price_rule(self.f.owner.pk,**(dict(variant_id=self.variant.pk,branch_id=self.f.branch.pk,
            trade_customer_id=self.profile.customer_id,channel='wholesale',valid_from=self.day,unit_price='60')|changes))
    def quote(self,**changes):
        return quote_trade_price(self.f.owner.pk,**(dict(branch_id=self.f.branch.pk,customer_id=self.profile.customer_id,variant_id=self.variant.pk)|changes))

    def test_priority_boundaries_exact_snapshots_and_no_clinical_sql(self):
        with tenant_context(self.f.a):
            before=self.t.effects()[2:6]
            self.assertEqual(self.quote()['source'],'base')
            self.rule(branch_id=None,trade_customer_id=None,unit_price='90')
            self.rule(branch_id=None,trade_customer_id=None,min_quantity=10,unit_price='80')
            self.assertEqual(self.quote(count=10)['unit_price'],'80.00')
            self.rule(trade_customer_id=None,unit_price='70')
            self.assertEqual(self.quote(count=10)['unit_price'],'70.00')
            one=self.rule(unit_price='19.99',valid_until=self.day+timedelta(days=2))
            self.rule(min_quantity=10,unit_price='0',valid_until=self.day+timedelta(days=2))
            with CaptureQueriesContext(connection) as queries:snapshot=self.quote(count=3,as_of=self.day+timedelta(days=2))
            self.assertFalse(any('clinical_' in q['sql'] for q in queries))
            self.assertEqual((snapshot['total'],snapshot['source'],snapshot['customer_id'],snapshot['trade_customer_id']),
                ('59.97','customer',None,str(self.profile.customer_id)))
            self.assertEqual(snapshot['tax_basis'],'exclusive');self.assertEqual(snapshot['trade_customer_version'],1)
            self.assertEqual(self.quote(count=10)['total'],'0.00')
            self.assertEqual(self.quote(as_of=self.day+timedelta(days=3))['unit_price'],'70.00')
            self.assertEqual(self.quote(as_of=self.day-timedelta(days=1))['source'],'base')
            self.assertEqual(self.quote(customer_id=self.other.customer_id)['unit_price'],'70.00')
            self.assertEqual(quote_price(self.f.owner.pk,variant_id=self.variant.pk,branch_id=self.f.branch.pk,channel='wholesale')['unit_price'],'70.00')
            self.assertFalse(price_rules_for(self.f.owner.pk,self.variant).filter(trade_customer__isnull=False).exists())
            disable_trade_rule(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=self.profile.customer_id,rule_id=one.pk)
            self.assertEqual(snapshot['unit_price'],'19.99');self.assertEqual(self.quote()['unit_price'],'70.00')
            self.assertEqual(before,self.t.effects()[2:6])

    def test_current_permissions_scope_http_csrf_and_inactive_customer(self):
        with tenant_context(self.f.a):
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='catalog_reader')
            rule=self.rule()
            self.assertEqual(quote_trade_price(self.f.cashier.pk,branch_id=self.f.branch.pk,customer_id=self.profile.customer_id,variant_id=self.variant.pk)['unit_price'],'60.00')
            with self.assertRaises(PermissionDenied):disable_trade_rule(self.f.cashier.pk,branch_id=self.f.branch.pk,customer_id=self.profile.customer_id,rule_id=rule.pk)
            with self.assertRaises(PermissionDenied):disable_trade_rule(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=self.other.customer_id,rule_id=rule.pk)
            other=create_branch(self.f.owner.pk,code='OTHER',name='Synthetic other');grant_branch_access(self.f.owner.pk,user_id=self.f.owner.pk,branch_id=other.pk)
            with self.assertRaises(PermissionDenied):self.quote(branch_id=other.pk)
            with self.assertRaises(PermissionDenied):self.rule(branch_id=other.pk)
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):self.quote()
        self.f.login();client=Client(enforce_csrf_checks=True);client.cookies=self.f.client.cookies.copy()
        url=reverse('trade-prices',args=[self.f.branch.pk,self.profile.customer_id])
        self.assertEqual(client.get(url,HTTP_HOST='a.r05.test').status_code,200);csrf=client.cookies['csrftoken'].value
        body=dict(action='create',sku='TRADE-SKU',min_quantity=2,unit_price='50',valid_from=self.day.isoformat())
        self.assertEqual(client.post(url,body,HTTP_HOST='a.r05.test').status_code,403)
        self.assertEqual(client.post(url,body|dict(csrfmiddlewaretoken=csrf,customer_id=self.other.customer_id,branch_id=other.pk),HTTP_HOST='a.r05.test').status_code,302)
        with tenant_context(self.f.a):
            self.assertEqual(PriceRule.objects.get(min_quantity=2).trade_customer_id,self.profile.customer_id)
            values=self.t.values(customer_id=self.profile.customer_id,code=None,expected_version=1,data=self.profile.data|{'active':False})
            save_customer(self.f.owner.pk,**values)
            with self.assertRaises(ValidationError):self.quote()
            with self.assertRaises(ValidationError):self.rule(min_quantity=3)
            disable_trade_rule(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=self.profile.customer_id,rule_id=rule.pk)
            revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
            with CaptureQueriesContext(connection) as queries:
                with self.assertRaises(PermissionDenied):quote_trade_price(self.f.cashier.pk,branch_id=self.f.branch.pk,customer_id=self.profile.customer_id,variant_id=self.variant.pk)
            self.assertFalse(any('catalog_pricerule' in q['sql'] or 'wholesale_customerrevision' in q['sql'] for q in queries))
        self.f.login('cashier');client.cookies=self.f.client.cookies.copy()
        self.assertEqual(client.get(url,HTTP_HOST='a.r05.test').status_code,403)

    def test_migration_preserves_old_rules_native_shapes_runtime_and_refused_loss(self):
        with tenant_context(self.f.a):
            target=('catalog','0003_remove_pricerule_catalog_global_rule_unique_and_more')
            executor=MigrationExecutor(connection);executor.migrate([('catalog','0002_variant_cylinder_variant_matrix_family_and_more')])
            try:
                old=executor.loader.project_state([('catalog','0002_variant_cylinder_variant_matrix_family_and_more')]).apps.get_model('catalog','PriceRule')
                retained=old.objects.create(variant_id=self.variant.pk,channel='retail',valid_from=self.day,unit_price='88',created_by_id=self.f.owner.pk)
            finally:MigrationExecutor(connection).migrate([target])
            self.assertEqual(PriceRule.objects.get(pk=retained.pk).unit_price,88)
            self.assertIsNone(PriceRule.objects.get(pk=retained.pk).trade_customer_id)
            with self.t.role():rule=self.rule()
            base=dict(variant_id=self.variant.pk,trade_customer_id=self.profile.customer_id,branch_id=self.f.branch.pk,channel='wholesale',valid_from=self.day,unit_price='1',created_by_id=self.f.owner.pk)
            for change in ({'channel':'retail'},{'branch_id':None},{}, {'trade_customer_id':self.other.customer_id,'branch_id':None}):
                with self.assertRaises(IntegrityError),transaction.atomic():PriceRule.objects.create(**(base|change))
            from clinical.services import create_customer
            medical=create_customer(self.f.owner.pk,branch_id=self.f.branch.pk,first_name='Synthetic medical',phone='')
            with self.assertRaises(IntegrityError),transaction.atomic():PriceRule.objects.create(**(base|{'customer_id':medical.pk,'min_quantity':3}))
            with self.assertRaises(RuntimeError):MigrationExecutor(connection).migrate([('catalog','0002_variant_cylinder_variant_matrix_family_and_more')])
            self.assertEqual(PriceRule.objects.get(pk=rule.pk).trade_customer_id,self.profile.customer_id)

    def test_concurrent_overlap_and_conflict_fail_closed(self):
        barrier=Barrier(2)
        def worker(i):
            connections.close_all()
            try:
                with tenant_context(self.f.a):
                    barrier.wait(timeout=15)
                    try:self.rule(valid_from=self.day+timedelta(days=i),valid_until=self.day+timedelta(days=5));return 'saved'
                    except ValidationError:return 'rejected'
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:self.assertCountEqual(list(pool.map(worker,range(2))),['saved','rejected'])
        with tenant_context(self.f.a):
            self.assertEqual(PriceRule.objects.count(),1)
            self.assertEqual(price_workspace(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=self.profile.customer_id)['rules'][0].trade_customer_id,self.profile.customer_id)
            PriceRule.objects.create(variant=self.variant,trade_customer_id=self.profile.customer_id,branch=self.f.branch,channel='wholesale',valid_from=self.day-timedelta(days=1),unit_price='1',created_by=self.f.owner)
            with self.assertRaises(ValidationError):self.quote(as_of=self.day+timedelta(days=1))
            with self.assertRaises(ValidationError):self.rule(channel='retail')
            with self.assertRaises(ValidationError):self.rule(valid_until=self.day-timedelta(days=1))
