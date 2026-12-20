import copy
import uuid
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import connection, transaction, IntegrityError
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django_tenants.utils import tenant_context
from access.services import assign_role, revoke_branch_access
from access.authorization import allowed
from inventory.count_cost import review_count_cost, count_cost_readiness, review_count_correction
from inventory.models import StockBalance, CostPool, CostValueEvent, CostValueLine, StockPosition
from inventory.reservation_coverage import _reserve_valued_stock
from inventory.operations import post_operation
from inventory_tests import test_issue_cost as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CountCostReviewTests(TransactionTestCase):
    def setUp(self):
        self.h=fixtures.StandaloneIssueCostReviewTests();self.h.client=self.client
        self.addCleanup(self.h.doCleanups);self.h.setUp();self.f=self.h.f
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def values(self, epoch, **changes):
        variant=changes.get('variant_id',self.f.variant.pk)
        pool=CostPool.objects.get(epoch=epoch,variant_id=variant)
        return dict(branch_id=self.f.branch.pk,epoch_id=epoch.pk,variant_id=variant,counted_quantity=1,
            expected_balance_version=pool.balance.version,expected_pool_version=pool.version)|changes
    def review(self,epoch,**changes):return review_count_cost(self.f.owner.pk,**self.values(epoch,**changes))

    def test_actual_loss_exhaustion_gain_zero_unchanged_and_no_effects(self):
        with tenant_context(self.f.a):
            _,epoch=self.h.book();before=self.h.state()
            p=self.review(epoch)['snapshot'];self.assertEqual(p['pool']['value_after'],'8.51')
            self.assertEqual(p['pool']['value_delta_cents'],-852)
            self.assertEqual(self.review(epoch,counted_quantity=0)['snapshot']['pool']['value_after'],'0.00')
            self.assertEqual(self.review(epoch,counted_quantity=4,gain_value='5.00',gain_reason='Synthetic total for two found units')['snapshot']['pool']['value_after'],'22.03')
            self.assertEqual(self.review(epoch,counted_quantity=3,gain_value='0.00',gain_reason='Synthetic approved zero')['snapshot']['pool']['value_after'],'17.03')
            result=self.review(epoch,counted_quantity=2);self.assertEqual(result['snapshot']['kind'],'unchanged')
            self.assertFalse(any(result[k] for k in ('can_count','can_post','can_reverse','approval_ready','journal_policy_ready','stock_effects','journal_effects')))
            self.assertEqual(self.review(epoch,expected_snapshot=p)['snapshot'],p)
            self.assertEqual(before,self.h.state())

    def test_strict_input_unknown_gain_stale_snapshot_and_versions_fail(self):
        with tenant_context(self.f.a):
            _,epoch=self.h.book();before=self.h.state();p=self.review(epoch)['snapshot']
            for change in [dict(counted_quantity=True),dict(counted_quantity=-1),dict(counted_quantity=1.0),
                dict(expected_balance_version=True),dict(expected_pool_version=0),dict(expected_pool_version=9),
                dict(expected_position_version=1),dict(counted_quantity=3),dict(counted_quantity=3,gain_value='1.00'),
                dict(counted_quantity=3,gain_value=1.0,gain_reason='Synthetic'),dict(counted_quantity=2,gain_value='0.00'),
                dict(gain_reason='Unexpected'),dict(variant_id=uuid.uuid4())]:
                with self.assertRaises(ValidationError):self.review(epoch,**change) if 'variant_id' not in change else review_count_cost(self.f.owner.pk,**(self.values(epoch)|change))
            bad=copy.deepcopy(p);bad['pool']['value_after']='0.00'
            with self.assertRaises(ValidationError):self.review(epoch,expected_snapshot=bad)
            self.assertEqual(before,self.h.state())

    def test_reserved_stock_cannot_be_lost_and_old_snapshot_fails(self):
        with tenant_context(self.f.a):
            _,epoch=self.h.book();p=self.review(epoch)['snapshot']
            _reserve_valued_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,
                quantity=1,operation_key=uuid.uuid4(),reason='Synthetic count held stock')
            before=self.h.state()
            with self.assertRaises(ValidationError):self.review(epoch,counted_quantity=0)
            with self.assertRaises(ValidationError):self.review(epoch,expected_snapshot=p)
            self.assertEqual(self.review(epoch)['snapshot']['pool']['reserved'],1)
            self.assertEqual(before,self.h.state())

    def test_manager_redaction_revocation_other_company_and_no_financial_grants(self):
        with tenant_context(self.f.a):
            _,epoch=self.h.book();actor=self.f.cashier.pk
            assign_role(self.f.owner.pk,user_id=actor,role_code='branch_manager',branch_id=self.f.branch.pk)
            assign_role(self.f.owner.pk,user_id=actor,role_code='catalog_reader')
            self.assertFalse(allowed(actor,'cost.read',[self.f.branch.pk]))
            values=self.values(epoch);ready={k:v for k,v in values.items() if k not in ('epoch_id','expected_pool_version')}
            result=count_cost_readiness(actor,**ready)
            self.assertNotIn('pool',result);self.assertNotIn('value_after',result);self.assertNotIn('epoch_id',result)
            gain=count_cost_readiness(actor,**(ready|{'counted_quantity':3}))
            self.assertTrue(gain['valuation_required']);self.assertEqual(gain['quantity_delta'],1)
            with self.assertRaises(TypeError):count_cost_readiness(actor,**(ready|{'gain_value':'9999999999999999.99'}))
            with self.assertRaises(PermissionDenied):review_count_cost(actor,**values)
            revoke_branch_access(self.f.owner.pk,user_id=actor,branch_id=self.f.branch.pk)
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):count_cost_readiness(actor,**ready)
            self.assertFalse(any('inventory_cost' in q['sql'].lower() for q in queries))
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):review_count_cost(self.f.owner.pk,**values)

    def test_old_unvalued_count_has_no_saved_correction_and_generic_valued_count_stays_closed(self):
        with tenant_context(self.f.a):
            balance=StockBalance.objects.get(branch=self.f.branch,variant=self.f.variant)
            old=post_operation(self.f.owner.pk,source_balance_id=balance.pk,kind='count',quantity=2,
                expected_version=balance.version,operation_key=uuid.uuid4(),reason='Synthetic old count')
            _,epoch=self.h.book();before=self.h.state()
            with self.assertRaises(ValidationError):review_count_correction(self.f.owner.pk,branch_id=self.f.branch.pk,operation_id=old.pk)
            with self.assertRaises(IntegrityError):post_operation(self.f.owner.pk,source_balance_id=balance.pk,kind='count',quantity=1,
                expected_version=StockBalance.objects.get(pk=balance.pk).version,operation_key=uuid.uuid4(),reason='Synthetic public route closed')
            self.assertEqual(before,self.h.state())

    def test_restricted_sql_readonly_review_without_business_posting_privileges(self):
        from psycopg import sql
        with tenant_context(self.f.a):
            _,epoch=self.h.book();before=self.h.state();role='qa_count_read_'+uuid.uuid4().hex[:10]
            with connection.cursor() as c:
                c.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                c.execute(sql.SQL('GRANT USAGE ON SCHEMA {},public TO {}').format(sql.Identifier(self.f.a.schema_name),sql.Identifier(role)))
                c.execute(sql.SQL('GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}').format(sql.Identifier(self.f.a.schema_name),sql.Identifier(role)))
                c.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
                c.execute(sql.SQL('GRANT UPDATE ON access_accesslock TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as c:
                    c.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    self.assertEqual(self.review(epoch)['snapshot']['pool']['value_after'],'8.51')
                self.assertEqual(before,self.h.state())
            finally:
                with connection.cursor() as c:
                    c.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    c.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_tracked_count_uses_position_delta_and_whole_variant_average(self):
        from datetime import timedelta
        from django.utils import timezone
        from catalog.services import create_product,create_variant
        from catalog_tests.test_catalog import CONTACT
        from inventory.receiving import receive_stock
        with tenant_context(self.f.a):
            product=create_product(self.f.owner.pk,code_value='COUNT-LOT',name='Synthetic lot',kind='contact_lens')
            variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='COUNT-LOT',unit='box',base_price='999',specifications=CONTACT)
            for code in ('COUNT-A','COUNT-B'):
                receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=variant.pk,quantity=2,lot_code=code,
                    expires_on=timezone.localdate()+timedelta(days=1),operation_key=uuid.uuid4(),reason='Synthetic two lots')
            product=create_product(self.f.owner.pk,code_value='COUNT-SERIAL',name='Synthetic serial',kind='device')
            serial=create_variant(self.f.owner.pk,product_id=product.pk,sku='COUNT-SERIAL',unit='piece',base_price='999',specifications={'specification':'Synthetic'})
            receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=serial.pk,quantity=1,serial='COUNT-SYNTHETIC',
                operation_key=uuid.uuid4(),reason='Synthetic serial')
            _,epoch=self.h.book();before=self.h.state()
            position=StockPosition.objects.filter(variant=variant).first()
            values=dict(variant_id=variant.pk,position_id=position.pk,expected_position_version=position.version)
            p=self.review(epoch,**values)['snapshot']
            self.assertEqual(p['quantity_before'],2);self.assertEqual(p['pool']['quantity_before'],4)
            self.assertEqual(p['pool']['quantity_after'],3);self.assertEqual(p['pool']['value_after'],'12.77')
            with self.assertRaises(ValidationError):self.review(epoch,**(values|{'expected_position_version':position.version+1}))
            position=StockPosition.objects.get(variant=serial)
            with self.assertRaises(ValidationError):self.review(epoch,variant_id=serial.pk,position_id=position.pk,
                expected_position_version=position.version,counted_quantity=2,gain_value='1.00',gain_reason='Synthetic')
            self.assertEqual(self.review(epoch,variant_id=serial.pk,position_id=position.pk,
                expected_position_version=position.version,counted_quantity=0)['snapshot']['pool']['value_after'],'0.00')
            self.assertEqual(before,self.h.state())
            from inventory.models import StockLot
            lot_position=StockPosition.objects.filter(variant=variant).first()
            StockLot.objects.filter(pk=lot_position.lot_id).update(expires_on=timezone.localdate()-timedelta(days=1))
            self.assertEqual(self.review(epoch,**values)['snapshot']['pool']['value_after'],'12.77')

    def test_closed_period_inactive_account_and_unknown_pool_deny_review(self):
        from finance.setup_services import change_period,change_account
        from catalog.services import create_product,create_variant
        from catalog_tests.test_catalog import FRAME
        with tenant_context(self.f.a):
            _,epoch=self.h.book()
            product=create_product(self.f.owner.pk,code_value='COUNT-UNKNOWN',name='Synthetic unknown',kind='frame')
            variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='COUNT-UNKNOWN',unit='piece',base_price='999',specifications=FRAME)
            with self.assertRaises(ValidationError):review_count_cost(self.f.owner.pk,**(self.values(epoch)|dict(variant_id=variant.pk)))
            change_period(self.f.owner.pk,period_id=self.f.period.pk,action='close',expected_version=1,
                operation_key=uuid.uuid4(),reason='Synthetic closed review')
            with self.assertRaises(ValidationError):self.review(epoch)
            change_period(self.f.owner.pk,period_id=self.f.period.pk,action='reopen',expected_version=2,
                operation_key=uuid.uuid4(),reason='Synthetic reopen')
            cogs=epoch.opening.setup.cogs
            change_account(self.f.owner.pk,account_id=cogs.pk,action='disable',expected_version=cogs.version,
                operation_key=uuid.uuid4(),reason='Synthetic COGS not count policy')
            self.assertFalse(self.review(epoch)['journal_policy_ready'])
            account=epoch.opening.setup.inventory_asset
            change_account(self.f.owner.pk,account_id=account.pk,action='disable',expected_version=account.version,
                operation_key=uuid.uuid4(),reason='Synthetic inactive map')
            before=self.h.state()
            with self.assertRaises(ValidationError):self.review(epoch)
            self.assertEqual(before,self.h.state())

    def test_known_zero_pool_and_readiness_errors_do_not_reveal_cost(self):
        from finance.setup_services import change_account
        with tenant_context(self.f.a):
            _,epoch=self.h.book(value='0.00');before=self.h.state()
            result=self.review(epoch,counted_quantity=0)
            self.assertEqual(result['snapshot']['pool']['value_after'],'0.00')
            self.assertEqual(result['snapshot']['pool']['value_delta_cents'],0)
            self.assertEqual(before,self.h.state())
            actor=self.f.cashier.pk
            assign_role(self.f.owner.pk,user_id=actor,role_code='branch_manager',branch_id=self.f.branch.pk)
            assign_role(self.f.owner.pk,user_id=actor,role_code='catalog_reader')
            asset=epoch.opening.setup.inventory_asset
            change_account(self.f.owner.pk,account_id=asset.pk,action='disable',expected_version=asset.version,
                operation_key=uuid.uuid4(),reason='Synthetic unavailable review')
            values={k:v for k,v in self.values(epoch).items() if k not in ('epoch_id','expected_pool_version')}
            before=self.h.state()
            with self.assertRaisesMessage(ValidationError,'مراجعة الجرد غير متاحة') as error:
                count_cost_readiness(actor,**values)
            self.assertNotIn(asset.code,str(error.exception));self.assertEqual(before,self.h.state())
