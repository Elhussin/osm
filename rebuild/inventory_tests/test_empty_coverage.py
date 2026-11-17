import copy
import uuid
from datetime import timedelta
from unittest.mock import patch
from psycopg import sql
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.services import assign_role, revoke_branch_access, transfer_ownership
from catalog.services import create_product, create_variant, update_variant
from inventory.models import StockBalance, StockPosition, StockLot, CostValueEvent, CostValueLine
from inventory.cost_book import seed_epoch
from inventory.empty_coverage import review_empty_coverage
from inventory_tests import test_cost_book as fixtures
from workspace_tests.test_workspace import PASSWORD


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class EmptyCoverageReviewTests(TransactionTestCase):
    def setUp(self):
        self.core=fixtures.CostBookSeedTests();self.core.client=self.client
        self.addCleanup(self.core.doCleanups);self.core.setUp();self.f=self.core.f

    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    def variant(self,kind='accessory'):
        code='EMPTY-'+uuid.uuid4().hex[:12]
        product=create_product(self.f.owner.pk,code_value=code,name='Synthetic empty coverage',kind=kind)
        specs={'accessory':{'size':'Synthetic'},'device':{'specification':'Synthetic'},
            'service':{'description':'Synthetic'},'contact_lens':dict(material='Synthetic',diameter='14',
                base_curve='8.6',sphere='0',pack_size='1',replacement='daily')}
        return create_variant(self.f.owner.pk,product_id=product.pk,sku=code,
            unit={'contact_lens':'box','service':'service'}.get(kind,'piece'),base_price='999',specifications=specs[kind])

    def epoch(self):
        opening=self.core.core.post()
        return opening,seed_epoch(self.f.owner.pk,**self.core.values(opening))

    def review(self,epoch,variant,actor=None,**changes):
        return review_empty_coverage(actor or self.f.owner.pk,**(dict(branch_id=self.f.branch.pk,
            epoch_id=epoch.pk,variant_id=variant.pk)|changes))

    def counts(self):
        return (self.core.counts(),CostValueEvent.objects.count(),CostValueLine.objects.count(),
            list(StockPosition.objects.order_by('id').values_list('id','on_hand','reserved','version')))

    def test_absent_balance_is_explicit_proof_not_created_pool_or_selling_price(self):
        with tenant_context(self.f.a):
            variant=self.variant();_,epoch=self.epoch();before=self.counts()
            with CaptureQueriesContext(connection) as queries:result=self.review(epoch,variant)
            self.assertIsNone(result['snapshot']['balance']);self.assertEqual(result['snapshot']['positions'],[])
            self.assertEqual((result['snapshot']['quantity'],result['snapshot']['value']),(0,'0.00'))
            self.assertTrue(result['empty']);self.assertFalse(result['can_seed'] or result['can_operate'] or result['stock_effects'] or result['journal_effects'])
            self.assertNotIn('base_price',str(result));self.assertEqual(len(result['fingerprint']),64)
            self.assertFalse(any('base_price' in q['sql'] for q in queries if 'catalog_variant' in q['sql']))
            self.assertEqual(self.review(epoch,variant,expected_snapshot=result['snapshot']),result)
            self.assertEqual(self.counts(),before)

    def test_existing_zero_row_preserves_exact_identity_version_and_no_writes(self):
        with tenant_context(self.f.a):
            variant=self.variant();balance=StockBalance.objects.create(branch=self.f.branch,variant=variant)
            _,epoch=self.epoch();before=self.counts();result=self.review(epoch,variant)
            self.assertEqual(result['snapshot']['balance'],dict(id=balance.pk,on_hand=0,reserved=0,version=1))
            forged=copy.deepcopy(result['snapshot']);forged['balance']=None
            with self.assertRaises(ValidationError):self.review(epoch,variant,expected_snapshot=forged)
            with connection.cursor() as cursor:
                cursor.execute('ALTER TABLE inventory_stockbalance DISABLE TRIGGER inventory_opening_balance_fence')
                cursor.execute('UPDATE inventory_stockbalance SET version=version+1 WHERE id=%s',[balance.pk])
            try:
                with self.assertRaises(ValidationError):self.review(epoch,variant,expected_snapshot=result['snapshot'])
                self.assertEqual(self.review(epoch,variant)['snapshot']['balance']['version'],2)
            finally:
                with connection.cursor() as cursor:
                    cursor.execute('UPDATE inventory_stockbalance SET version=version-1 WHERE id=%s',[balance.pk])
                    cursor.execute('ALTER TABLE inventory_stockbalance ENABLE TRIGGER inventory_opening_balance_fence')
            self.assertEqual(self.counts(),before)

    def test_covered_and_uncovered_positive_quantity_never_receive_zero_cost(self):
        with tenant_context(self.f.a):
            variant=self.variant();balance=StockBalance.objects.create(branch=self.f.branch,variant=variant)
            _,epoch=self.epoch()
            with self.assertRaises(ValidationError):self.review(epoch,self.f.variant)
            with connection.cursor() as cursor:
                cursor.execute('ALTER TABLE inventory_stockbalance DISABLE TRIGGER inventory_opening_balance_fence')
                cursor.execute('UPDATE inventory_stockbalance SET on_hand=1,version=version+1 WHERE id=%s',[balance.pk])
            try:
                before=self.counts()
                with self.assertRaises(ValidationError):self.review(epoch,variant)
                self.assertEqual(self.counts(),before)
            finally:
                with connection.cursor() as cursor:
                    cursor.execute('UPDATE inventory_stockbalance SET on_hand=0,version=version-1 WHERE id=%s',[balance.pk])
                    cursor.execute('ALTER TABLE inventory_stockbalance ENABLE TRIGGER inventory_opening_balance_fence')
            self.assertTrue(self.review(epoch,variant)['empty'])

    def test_zero_tracking_identities_bounds_and_positive_position_drift(self):
        with tenant_context(self.f.a):
            device=self.variant('device');contact=self.variant('contact_lens');plain=self.variant();other_contact=self.variant('contact_lens')
            lot=StockLot.objects.create(variant=contact,code='EMPTY-LOT',expires_on=timezone.localdate()-timedelta(days=1),created_by=self.f.owner)
            position=StockPosition.objects.create(branch=self.f.branch,variant=contact,lot=lot,created_by=self.f.owner)
            devices=[StockPosition.objects.create(branch=self.f.branch,variant=device,serial='EMPTY-SERIAL-'+str(i),created_by=self.f.owner) for i in range(3)]
            StockPosition.objects.create(branch=self.f.branch,variant=plain,serial='EMPTY-PLAIN',created_by=self.f.owner)
            wrong_lot=StockLot.objects.create(variant=contact,code='EMPTY-OTHER-LOT',expires_on=lot.expires_on,created_by=self.f.owner)
            StockPosition.objects.create(branch=self.f.branch,variant=other_contact,lot=wrong_lot,created_by=self.f.owner)
            _,epoch=self.epoch();before=self.counts()
            proof=self.review(epoch,contact)['snapshot'];self.assertEqual(proof['positions'][0]['id'],str(position.pk))
            self.assertEqual(proof['positions'][0]['expires_on'],lot.expires_on.isoformat())
            device_proof=self.review(epoch,device)['snapshot'];self.assertEqual(len(device_proof['positions']),3)
            for invalid in (plain,other_contact):
                with self.assertRaises(ValidationError):self.review(epoch,invalid)
            with patch('inventory.empty_coverage.MAX_POSITIONS',2),self.assertRaises(ValidationError):self.review(epoch,device)
            with connection.cursor() as cursor:
                cursor.execute('ALTER TABLE inventory_stockposition DISABLE TRIGGER inventory_opening_position_fence')
                cursor.execute('UPDATE inventory_stockposition SET on_hand=1,version=version+1 WHERE id=%s',[devices[0].pk])
            try:
                with self.assertRaises(ValidationError):self.review(epoch,device)
                with connection.cursor() as cursor:cursor.execute('UPDATE inventory_stockposition SET on_hand=0 WHERE id=%s',[devices[0].pk])
                with self.assertRaises(ValidationError):self.review(epoch,device,expected_snapshot=device_proof)
                self.assertTrue(self.review(epoch,device)['empty'])
            finally:
                with connection.cursor() as cursor:
                    cursor.execute('UPDATE inventory_stockposition SET on_hand=0,version=version-1 WHERE id=%s',[devices[0].pk])
                    cursor.execute('ALTER TABLE inventory_stockposition ENABLE TRIGGER inventory_opening_position_fence')
            self.assertEqual(self.counts(),before)

    def test_catalog_version_staleness_inactive_variant_and_snapshot_strict_types(self):
        with tenant_context(self.f.a):
            variant=self.variant();_,epoch=self.epoch();old=self.review(epoch,variant)['snapshot']
            for field,value in [('quantity',False),('actor_id',str(uuid.uuid4())),('variant_id',str(uuid.uuid4())),
                ('value','0'),('unexpected',True),('positions',{}),('variant_version',True)]:
                bad=copy.deepcopy(old);bad[field]=value
                with self.subTest(field=field),self.assertRaises(ValidationError):self.review(epoch,variant,expected_snapshot=bad)
            for bad in ([], 'not a snapshot', {'value':float('nan')}, {'large':'x'*1048577}):
                with self.assertRaises(ValidationError):self.review(epoch,variant,expected_snapshot=bad)
            update_variant(self.f.owner.pk,variant_id=variant.pk,expected_version=1,base_price='998',active=True)
            with self.assertRaises(ValidationError):self.review(epoch,variant,expected_snapshot=old)
            self.assertEqual(self.review(epoch,variant)['snapshot']['variant_version'],2)
            update_variant(self.f.owner.pk,variant_id=variant.pk,expected_version=2,base_price='998',active=False)
            with self.assertRaises(ValidationError):self.review(epoch,variant)

    def test_permissions_tenant_branch_superuser_and_new_owner_proof_binding(self):
        with tenant_context(self.f.a):
            variant=self.variant();_,epoch=self.epoch();snapshot=self.review(epoch,variant)['snapshot']
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
            self.f.cashier.is_superuser=True;self.f.cashier.save(update_fields=['is_superuser'])
            for actor,branch in ((self.f.cashier.pk,self.f.branch.pk),(self.f.owner.pk,uuid.uuid4())):
                with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):self.review(epoch,variant,actor=actor,branch_id=branch)
                self.assertFalse(any(any(table in q['sql'].lower() for table in ('inventory_costepoch','catalog_variant','inventory_stock')) for q in queries))
            transfer_ownership(self.f.owner.pk,new_owner_id=self.f.cashier.pk,password=PASSWORD)
            with self.assertRaises(PermissionDenied):self.review(epoch,variant,expected_snapshot=snapshot)
            with self.assertRaises(ValidationError):self.review(epoch,variant,actor=self.f.cashier.pk,expected_snapshot=snapshot)
            transfer_ownership(self.f.cashier.pk,new_owner_id=self.f.owner.pk,password=PASSWORD)
            revoke_branch_access(self.f.owner.pk,user_id=self.f.owner.pk,branch_id=self.f.branch.pk)
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):self.review(epoch,variant)
            self.assertFalse(any('inventory_costepoch' in q['sql'].lower() for q in queries))
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):self.review(epoch,variant)

    def test_retired_unknown_or_malformed_sources_and_unsupported_variant_rejected(self):
        with tenant_context(self.f.a):
            variant=self.variant();service=self.variant('service');opening,epoch=self.epoch()
            with self.assertRaises(ValidationError):self.review(epoch,service)
            for changes,error in [({'epoch_id':uuid.uuid4()},PermissionDenied),({'variant_id':uuid.uuid4()},PermissionDenied),
                ({'epoch_id':'not-a-uuid'},ValidationError),({'variant_id':uuid.UUID(int=0)},ValidationError)]:
                with self.subTest(changes=changes),self.assertRaises(error):self.review(epoch,variant,**changes)
            old=self.review(epoch,variant)['snapshot'];self.core.core.reverse(opening)
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):self.review(epoch,variant,expected_snapshot=old)
            self.assertFalse(any('catalog_variant' in q['sql'].lower() or 'inventory_stock' in q['sql'].lower() for q in queries))

    def test_inconsistent_book_refuses_review_before_catalog_and_state_is_restored(self):
        with tenant_context(self.f.a):
            variant=self.variant();_,epoch=self.epoch()
            with connection.cursor() as cursor:
                cursor.execute('ALTER TABLE inventory_costpool DISABLE TRIGGER inventory_pool_seed_guard')
                cursor.execute('UPDATE inventory_costpool SET value=value+0.01')
            try:
                with CaptureQueriesContext(connection) as queries,self.assertRaises(ValidationError):self.review(epoch,variant)
                self.assertFalse(any('catalog_variant' in q['sql'].lower() or 'inventory_stock' in q['sql'].lower() for q in queries))
            finally:
                with connection.cursor() as cursor:
                    cursor.execute('UPDATE inventory_costpool SET value=value-0.01')
                    cursor.execute('ALTER TABLE inventory_costpool ENABLE TRIGGER inventory_pool_seed_guard')
            self.assertTrue(self.review(epoch,variant)['empty'])

    def test_database_role_with_select_and_access_fence_only_can_review_without_writes(self):
        with tenant_context(self.f.a):
            variant=self.variant();_,epoch=self.epoch();before=self.counts()
            role='qa_empty_ro_'+uuid.uuid4().hex[:12]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA {},public TO {}').format(sql.Identifier(self.f.a.schema_name),sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}').format(sql.Identifier(self.f.a.schema_name),sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT UPDATE ON access_accesslock TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    self.assertTrue(self.review(epoch,variant)['empty'])
                self.assertEqual(self.counts(),before)
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))
