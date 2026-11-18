import copy,uuid
from unittest.mock import patch
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,transaction,IntegrityError,ProgrammingError
from django.test import TransactionTestCase,override_settings
from django.test.utils import CaptureQueriesContext
from django_tenants.utils import tenant_context
from psycopg import sql
from access.authorization import allowed
from access.services import assign_role,revoke_role,revoke_branch_access
from access.models import RoleAssignment
from inventory.return_cost import review_sale_return_cost,return_cost_readiness
from inventory.costing import returned_value,cents
from inventory.models import CostDeliveryAllocation
from sales.returns import post_sale_return,reverse_sale_return
from sales.models import SaleReturn,SaleReturnLine
from inventory_tests import test_delivery_posting as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SaleReturnCostReviewTests(TransactionTestCase):
    def setUp(self):
        self.core=fixtures.ValuedDeliveryPostingTests();self.core.client=self.client
        self.addCleanup(self.core.doCleanups);self.core.setUp();self.f=self.core.f;self.sale=self.core.sale
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def review(self,delivery,actor=None,**changes):
        return review_sale_return_cost(actor or self.f.owner.pk,**(dict(branch_id=self.f.branch.pk,
            delivery_id=delivery.pk,lines=[dict(position=1,quantity=1)])|changes))
    def states(self):return self.core.states(),SaleReturn.objects.count(),SaleReturnLine.objects.count()
    def extra_stock(self,quantity):
        from inventory.receiving import receive_stock
        receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,quantity=quantity,
            operation_key=uuid.uuid4(),reason='Synthetic additional stock')
    def post_return(self,delivery,**changes):
        return post_sale_return(self.f.cashier.pk,**(dict(delivery_id=delivery.pk,shift_id=self.f.shift.pk,
            lines=[dict(position=1,quantity=1)],operation_key=uuid.uuid4(),reason='Synthetic reviewed return')|changes))

    def test_actual_saved_partial_full_residuals_and_arithmetic_conservation_without_writes(self):
        from inventory.receiving import receive_stock
        with tenant_context(self.f.a):
            receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,quantity=2,
                operation_key=uuid.uuid4(),reason='Synthetic stock')
            self.sale.source([self.sale.row(quantity=3)]);self.core.review.book(value='0.02')
            delivery=self.core.post(lines=[dict(position=1,quantity=3)]);before=self.states()
            result=self.review(delivery);row=result['snapshot']['rows'][0]
            self.assertEqual((row['source_quantity'],row['cost'],row['remaining_quantity'],row['remaining_cost']),(3,'0.01',2,'0.01'))
            full=self.review(delivery,lines=[dict(position=1,quantity=3)])
            self.assertEqual((full['snapshot']['total_cost'],full['snapshot']['rows'][0]['remaining_cost']),('0.02','0.00'))
            # Pure prefixes over the ACTUAL saved allocation, not fabricated posted returns.
            parts=[returned_value(source_quantity=3,source_value=row['source_cost'],quantity=1,previously_returned=i) for i in range(3)]
            self.assertEqual(parts,['0.01','0.00','0.01']);self.assertEqual(sum(map(cents,parts)),2)
            self.assertEqual(self.review(delivery,expected_snapshot=result['snapshot']),result)
            self.assertFalse(any(result[k] for k in ('can_return','can_post','stock_effects','journal_effects')))
            self.assertEqual(before,self.states())

    def test_each_original_line_keeps_its_own_rounding_residual(self):
        with tenant_context(self.f.a):
            self.extra_stock(3)
            self.sale.source([self.sale.row(),self.sale.row()]);self.core.review.book()
            delivery=self.core.post(lines=[dict(position=1,quantity=1),dict(position=2,quantity=1)])
            first=self.review(delivery)['snapshot'];second=self.review(delivery,lines=[dict(position=2,quantity=1)])['snapshot']
            self.assertEqual((first['total_cost'],second['total_cost']),('3.41','3.40'))
            self.assertNotEqual(first['rows'][0]['allocation_id'],second['rows'][0]['allocation_id'])

    def test_zero_cost_is_known_and_service_has_no_fabricated_allocation(self):
        from catalog.services import create_product,create_variant
        with tenant_context(self.f.a):
            product=create_product(self.f.owner.pk,code_value='RETURN-SERVICE',name='Synthetic fitting',kind='service')
            variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='RETURN-SERVICE',unit='service',base_price='999',specifications={'description':'Synthetic fitting'})
            self.f.revision(variant_id=variant.pk);self.sale.source([self.sale.row(),self.sale.row(variant.sku)])
            self.core.review.book(value='0.00');delivery=self.core.post(lines=[dict(position=1,quantity=1),dict(position=2,quantity=1)])
            before=self.states();plan=self.review(delivery,lines=[dict(position=2,quantity=1),dict(position=1,quantity=1)])['snapshot']
            self.assertEqual(plan['total_cost'],'0.00');self.assertEqual(plan['rows'][0]['cost'],'0.00')
            self.assertIsNone(plan['rows'][1]['cost']);self.assertNotIn('allocation_id',plan['rows'][1]);self.assertEqual(before,self.states())

    def test_stale_selection_actor_and_actual_delivery_correction_rejected(self):
        with tenant_context(self.f.a):
            self.extra_stock(1)
            self.sale.source([self.sale.row(quantity=2)]);self.core.review.book();delivery=self.core.post(lines=[dict(position=1,quantity=2)])
            snapshot=self.review(delivery)['snapshot'];bad=copy.deepcopy(snapshot);bad['actor_id']=str(self.f.cashier.pk)
            for data in (dict(expected_snapshot=bad),dict(lines=[dict(position=1,quantity=2)],expected_snapshot=snapshot)):
                with self.assertRaises(ValidationError):self.review(delivery,**data)
            bad=copy.deepcopy(snapshot);bad['rows'][0]['source_cost']='999999.00'
            with self.assertRaises(ValidationError):self.review(delivery,expected_snapshot=bad)
            self.core.reverse(delivery)
            with self.assertRaises(ValidationError):self.review(delivery,expected_snapshot=snapshot)

    def test_actual_later_correction_changes_average_but_not_original_return_cost(self):
        with tenant_context(self.f.a):
            self.extra_stock(1);self.sale.source([self.sale.row(quantity=2)]);_,epoch=self.core.review.book(value='0.01')
            first=self.core.post();second=self.core.post();self.core.reverse(first)
            pool=epoch.pools.get();self.assertEqual((pool.quantity,format(pool.value,'.2f')),(2,'0.00'))
            self.assertEqual(self.review(second)['snapshot']['total_cost'],'0.01')

    def test_live_scope_and_company_before_confidential_cost_queries(self):
        with tenant_context(self.f.a):
            self.core.review.book();delivery=self.core.post()
            with CaptureQueriesContext(connection) as q,self.assertRaises(PermissionDenied):self.review(delivery,actor=self.f.cashier.pk)
            self.assertFalse(any('inventory_cost' in r['sql'].lower() for r in q))
            self.sale.c.manager();return_cost_readiness(self.f.cashier.pk,delivery_id=delivery.pk,lines=[dict(position=1,quantity=1)])
            revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
            self.f.cashier.is_superuser=True;self.f.cashier.save(update_fields=['is_superuser'])
            with CaptureQueriesContext(connection) as q,self.assertRaises(PermissionDenied):
                return_cost_readiness(self.f.cashier.pk,delivery_id=delivery.pk,lines=[dict(position=1,quantity=1)])
            self.assertFalse(any('inventory_cost' in r['sql'].lower() for r in q))
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):self.review(delivery)

    def test_business_readiness_is_redacted_and_bad_selection_never_writes(self):
        with tenant_context(self.f.a):
            self.core.review.book();delivery=self.core.post();self.sale.c.manager();before=self.states()
            ready=return_cost_readiness(self.f.cashier.pk,delivery_id=delivery.pk,lines=[dict(position=1,quantity=1)])
            self.assertFalse(allowed(self.f.cashier.pk,'cost.read',[self.f.branch.pk]))
            self.assertEqual(ready['lines'],[dict(position=1,quantity=1)])
            for key in ('cost','fingerprint','snapshot','allocation_id','source_event_id','customer','prescription'):
                self.assertNotIn(key,str(ready))
            for lines in ([],[dict(position=1,quantity=True)],[dict(position=1,quantity=2)],
                          [dict(position=1,quantity=1)]*2,[dict(position=2,quantity=1)],
                          [dict(position=1,quantity=1,cost='0.00')]):
                with self.assertRaises(ValidationError):self.review(delivery,lines=lines)
            self.assertEqual(before,self.states())

    def test_actual_old_unvalued_return_is_not_retroactively_costed(self):
        with tenant_context(self.f.a):
            self.sale.pay();delivery=self.sale.deliver();self.sale.c.manager();document=self.post_return(delivery)
            self.assertTrue(document.sealed);self.core.review.book(paid=False);before=self.states()
            with self.assertRaises(ValidationError):self.review(delivery)
            with self.assertRaises(ValidationError):return_cost_readiness(self.f.cashier.pk,delivery_id=delivery.pk,lines=[dict(position=1,quantity=1)])
            self.assertEqual(before,self.states());self.assertFalse(CostDeliveryAllocation.objects.filter(delivery_line__delivery=delivery).exists())

    def test_actual_service_return_consumption_correction_and_review_version(self):
        from catalog.services import create_product,create_variant
        with tenant_context(self.f.a):
            product=create_product(self.f.owner.pk,code_value='RETURN-SERVICE-HISTORY',name='Synthetic fitting',kind='service')
            variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='RETURN-SERVICE-HISTORY',unit='service',base_price='999',specifications={'description':'Synthetic fitting'})
            self.f.revision(variant_id=variant.pk);self.sale.source([self.sale.row(variant.sku,quantity=2)])
            self.core.review.book();delivery=self.core.post(lines=[dict(position=1,quantity=2)]);self.sale.c.manager()
            snapshot=self.review(delivery)['snapshot'];first=self.post_return(delivery)
            plan=self.review(delivery)['snapshot'];self.assertEqual((plan['return_version'],plan['rows'][0]['previously_returned'],plan['rows'][0]['remaining_quantity']),(1,1,0))
            with self.assertRaises(ValidationError):self.review(delivery,expected_snapshot=snapshot)
            with self.assertRaises(ValidationError):self.review(delivery,lines=[dict(position=1,quantity=2)])
            second=self.post_return(delivery)
            with self.assertRaises(ValidationError):self.review(delivery)
            reverse_sale_return(self.f.cashier.pk,return_id=second.pk,shift_id=self.f.shift.pk,operation_key=uuid.uuid4(),reason='Synthetic service correction')
            plan=self.review(delivery)['snapshot'];self.assertEqual((plan['return_version'],plan['rows'][0]['previously_returned']),(3,1))

    def test_saved_tracked_identity_after_variant_deactivation(self):
        from datetime import timedelta
        from django.utils import timezone
        from catalog.services import create_product,create_variant,update_variant
        from catalog_tests.test_catalog import CONTACT
        from inventory.receiving import receive_stock
        from inventory.models import StockPosition
        with tenant_context(self.f.a):
            product=create_product(self.f.owner.pk,code_value='RETURN-CONTACT',name='Synthetic contact',kind='contact_lens')
            variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='RETURN-CONTACT',unit='box',base_price='999',specifications=CONTACT)
            receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=variant.pk,quantity=1,lot_code='RETURN-LOT',
                expires_on=timezone.localdate()+timedelta(days=1),operation_key=uuid.uuid4(),reason='Synthetic tracked source')
            position=StockPosition.objects.get(variant=variant);self.f.revision(variant_id=variant.pk)
            self.sale.source([self.sale.row(variant.sku)],positions=[position.pk]);self.core.review.book();delivery=self.core.post()
            update_variant(self.f.owner.pk,variant_id=variant.pk,expected_version=1,base_price='998',active=False)
            with CaptureQueriesContext(connection) as q:result=self.review(delivery)
            self.assertEqual(result['snapshot']['rows'][0]['position_id'],str(position.pk))
            self.assertFalse(any('catalog_variant' in r['sql'].lower() or 'inventory_stockposition' in r['sql'].lower() for r in q))

    def test_accountant_readonly_sql_role_denied_current_stock_catalog_and_writes(self):
        with tenant_context(self.f.a):
            self.core.review.book();delivery=self.core.post()
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
            grant=RoleAssignment.objects.get(user=self.f.cashier,role_id='cashier',active=True);revoke_role(self.f.owner.pk,assignment_id=grant.pk)
            self.assertFalse(allowed(self.f.cashier.pk,'stock.read',[self.f.branch.pk]));before=self.states();role='qa_return_read_'+uuid.uuid4().hex[:10]
            with connection.cursor() as c:
                c.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                c.execute(sql.SQL('GRANT USAGE ON SCHEMA {},public TO {}').format(sql.Identifier(self.f.a.schema_name),sql.Identifier(role)))
                c.execute(sql.SQL('GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}').format(sql.Identifier(self.f.a.schema_name),sql.Identifier(role)))
                c.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
                c.execute(sql.SQL('GRANT UPDATE ON access_accesslock TO {}').format(sql.Identifier(role)))
                c.execute(sql.SQL('GRANT EXECUTE ON FUNCTION inventory_assert_delivery_journal(uuid) TO {}').format(sql.Identifier(role)))
                for table in ('inventory_stockbalance','inventory_stockposition','inventory_stockreservation','catalog_variant','catalog_product'):
                    c.execute(sql.SQL('REVOKE SELECT ON {} FROM {}').format(sql.Identifier(table),sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as c:
                    c.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    self.assertEqual(self.review(delivery,actor=self.f.cashier.pk)['snapshot']['total_cost'],'8.52')
                with self.assertRaises(ProgrammingError),transaction.atomic(),connection.cursor() as c:
                    c.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    c.execute('UPDATE sales_salereturn SET sealed=true WHERE false')
                with connection.cursor() as c:c.execute(sql.SQL('REVOKE EXECUTE ON FUNCTION inventory_assert_delivery_journal(uuid) FROM {}').format(sql.Identifier(role)))
                with transaction.atomic(),connection.cursor() as c:
                    c.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    with self.assertRaises(ValidationError):self.review(delivery,actor=self.f.cashier.pk)
                self.assertEqual(before,self.states())
                with self.assertRaises(IntegrityError),transaction.atomic():CostDeliveryAllocation.objects.filter(delivery_line__delivery=delivery).update(value=0)
            finally:
                with connection.cursor() as c:
                    c.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)));c.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))
