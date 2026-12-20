import copy,uuid
from datetime import timedelta
from unittest.mock import patch
from psycopg import sql
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,transaction,IntegrityError
from django.test import TransactionTestCase,override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.models import AuditEvent
from access.services import assign_role,revoke_branch_access,transfer_ownership
from catalog.services import create_product,create_variant,update_variant
from catalog_tests.test_catalog import CONTACT
from finance.models import JournalEntry,JournalLine,JournalCounter
from finance.setup_services import create_account,change_account,change_period
from inventory.models import StockBalance,StockReservation,ReservationEvent,StockPosition,StockMovement,CostPool,CostValueEvent,CostValueLine
from inventory.cost_setup import revise_cost_setup
from inventory.opening_review import opening_snapshot
from inventory.opening_posting import post_opening,reverse_opening
from inventory.cost_book import seed_epoch
from inventory.receiving import receive_stock
from inventory.delivery_cost import review_sale_delivery_cost
from sales.models import SaleDelivery,SaleDeliveryLine
from sales_tests import test_deliveries as fixtures
from workspace_tests.test_workspace import PASSWORD


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class DeliveryCostReviewTests(TransactionTestCase):
    def setUp(self):
        self.sale=fixtures.SaleDeliveryTests();self.sale.client=self.client
        self.addCleanup(self.sale.doCleanups);self.sale.setUp();self.f=self.sale.f

    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    def book(self,paid=True,value='17.03'):
        if paid:self.sale.pay()
        self.accounts={}
        for role,code,kind,side in [('inventory_asset','1300','asset','debit'),('supplier_payable','2200','liability','credit'),
            ('cogs','5100','expense','debit'),('opening_offset','3000','equity','credit'),('input_vat','1400','asset','debit')]:
            self.accounts[role]=create_account(self.f.owner.pk,code=code,name='Synthetic delivery '+role,kind=kind,normal_side=side,
                is_group=False,operation_key=uuid.uuid4(),reason='Synthetic cost chart').account
        self.accounts['rounding']=self.f.accounts['rounding']
        revise_cost_setup(self.f.owner.pk,branch_id=self.f.branch.pk,expected_version=0,effective_on=timezone.localdate(),
            state='configured',account_codes={k:v.code for k,v in self.accounts.items()},operation_key=uuid.uuid4(),reason='Synthetic cost setup')
        snap=opening_snapshot(self.f.owner.pk,branch_id=self.f.branch.pk,effective_on=timezone.localdate())
        opening=post_opening(self.f.owner.pk,branch_id=self.f.branch.pk,effective_on=timezone.localdate(),snapshot=snap,
            values=[dict(variant_id=r['variant_id'],value=value,zero_reason='Explicit approved free stock' if value=='0.00' else '') for r in snap['lines']],
            operation_key=uuid.uuid4(),reason='Synthetic explicit opening')
        epoch=seed_epoch(self.f.owner.pk,branch_id=self.f.branch.pk,opening_id=opening.pk,operation_key=uuid.uuid4(),reason='Synthetic cost epoch')
        return opening,epoch

    def review(self,epoch,actor=None,**changes):
        return review_sale_delivery_cost(actor or self.f.owner.pk,**(dict(branch_id=self.f.branch.pk,epoch_id=epoch.pk,
            invoice_id=self.sale.invoice.pk,lines=[dict(position=1,quantity=1)])|changes))

    def counts(self):
        return (AuditEvent.objects.count(),JournalEntry.objects.count(),JournalLine.objects.count(),list(JournalCounter.objects.values_list('next_number',flat=True)),
            SaleDelivery.objects.count(),SaleDeliveryLine.objects.count(),CostValueEvent.objects.count(),CostValueLine.objects.count(),StockMovement.objects.count(),
            list(StockBalance.objects.order_by('pk').values_list('on_hand','reserved','version')),
            list(StockReservation.objects.order_by('pk').values_list('held','issued','released','version')),
            list(StockPosition.objects.order_by('pk').values_list('on_hand','reserved','version')))

    def test_known_cost_projection_journal_and_no_stock_financial_or_clinical_effects(self):
        with tenant_context(self.f.a):
            _,epoch=self.book();before=self.counts();result=self.review(epoch);plan=result['snapshot']
            self.assertEqual((plan['total_cost'],plan['rows'][0]['cost']),('8.52','8.52'))
            pool=plan['pools'][0]
            self.assertEqual((pool['quantity_before'],pool['quantity_after'],pool['value_after'],pool['reserved_after']),(2,1,'8.51',0))
            self.assertEqual(plan['journal'],[dict(account_id=str(self.accounts['cogs'].pk),debit='8.52',credit='0.00'),
                dict(account_id=str(self.accounts['inventory_asset'].pk),debit='0.00',credit='8.52')])
            self.assertEqual(self.review(epoch,expected_snapshot=plan),result)
            self.assertFalse(result['can_deliver'] or result['can_post'] or result['stock_effects'] or result['journal_effects'])
            for forbidden in ('unit_price','unit_amount','customer_id','prescription','phone','base_price'):self.assertNotIn(forbidden,str(plan))
            with self.assertRaises(IntegrityError):self.sale.deliver()
            self.assertEqual(self.counts(),before)

    def test_same_variant_lines_aggregate_once_and_allocate_residual_without_selling_price(self):
        with tenant_context(self.f.a):
            receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,quantity=3,operation_key=uuid.uuid4(),reason='Synthetic stock')
            self.sale.source([self.sale.row(),self.sale.row()]);_,epoch=self.book();before=self.counts()
            plan=self.review(epoch,lines=[dict(position=2,quantity=1),dict(position=1,quantity=1)])['snapshot']
            self.assertEqual([r['cost'] for r in plan['rows']],['3.41','3.40'])
            self.assertEqual((plan['total_cost'],len(plan['pools'])),('6.81',1))
            self.assertEqual((plan['pools'][0]['quantity_after'],plan['pools'][0]['value_after'],plan['pools'][0]['reserved_after']),(3,'10.22',1))
            self.assertEqual(plan['pools'][0]['balance_version_after'],plan['pools'][0]['balance_version']+2)
            self.assertEqual(self.counts(),before)

    def test_services_have_no_stock_cost_and_known_zero_has_no_fake_journal(self):
        with tenant_context(self.f.a):
            product=create_product(self.f.owner.pk,code_value='COST-SERVICE',name='Synthetic service',kind='service')
            variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='COST-SERVICE',unit='service',base_price='100',specifications={'description':'Synthetic'})
            self.f.revision(variant_id=variant.pk);self.sale.source([self.sale.row(),self.sale.row(variant.sku)])
            _,epoch=self.book(value='0.00');before=self.counts()
            plan=self.review(epoch,lines=[dict(position=1,quantity=1),dict(position=2,quantity=1)])['snapshot']
            self.assertEqual((plan['rows'][0]['cost'],plan['rows'][1]['cost'],plan['total_cost'],plan['journal']),('0.00',None,'0.00',[]))
            self.assertFalse(plan['rows'][1]['stock']);self.assertEqual(self.counts(),before)

    def test_payment_accounts_and_current_period_are_required_before_stock_lookup(self):
        with tenant_context(self.f.a):
            _,epoch=self.book(paid=False)
            with CaptureQueriesContext(connection) as queries,self.assertRaises(ValidationError):self.review(epoch)
            self.assertFalse(any('inventory_stockbalance' in q['sql'].lower() for q in queries))
            self.sale.pay();self.assertEqual(self.review(epoch)['snapshot']['total_cost'],'8.52')
            account=self.accounts['cogs']
            change_account(self.f.owner.pk,account_id=account.pk,action='disable',expected_version=1,operation_key=uuid.uuid4(),reason='Synthetic inactive COGS')
            with self.assertRaises(ValidationError):self.review(epoch)
            change_account(self.f.owner.pk,account_id=account.pk,action='activate',expected_version=2,operation_key=uuid.uuid4(),reason='Synthetic restored COGS')
            change_period(self.f.owner.pk,period_id=self.f.period.pk,action='close',expected_version=1,operation_key=uuid.uuid4(),reason='Synthetic closed period')
            with self.assertRaises(ValidationError):self.review(epoch)

    def test_strict_line_inputs_snapshot_tampering_and_catalog_version_staleness(self):
        with tenant_context(self.f.a):
            _,epoch=self.book();old=self.review(epoch)['snapshot'];before=self.counts()
            for lines in ([],[{'position':True,'quantity':1}],[{'position':1,'quantity':1.0}],[{'position':1,'quantity':0}],
                [{'position':2,'quantity':1}],[{'position':1,'quantity':2}],[{'position':1,'quantity':1}]*2,
                [{'position':1,'quantity':1,'cost':'0.00'}]):
                with self.assertRaises(ValidationError):self.review(epoch,lines=lines)
            for mutate in (lambda s:s.update(actor_id=str(self.f.cashier.pk)),lambda s:s.update(total_cost='0.00'),
                lambda s:s['pools'][0].update(pool_version=True),lambda s:s.update(unexpected=True)):
                bad=copy.deepcopy(old);mutate(bad)
                with self.assertRaises(ValidationError):self.review(epoch,expected_snapshot=bad)
            self.assertEqual(self.counts(),before)
            update_variant(self.f.owner.pk,variant_id=self.f.variant.pk,expected_version=self.f.variant.version,base_price='999',active=True)
            with self.assertRaises(ValidationError):self.review(epoch,expected_snapshot=old)
            self.assertEqual(self.review(epoch)['snapshot']['total_cost'],'8.52')

    def test_current_balance_version_drift_and_retired_epoch_never_reuse_saved_cost(self):
        with tenant_context(self.f.a):
            opening,epoch=self.book();balance=StockBalance.objects.get(branch=self.f.branch,variant=self.f.variant)
            with connection.cursor() as cursor:
                cursor.execute('ALTER TABLE inventory_stockbalance DISABLE TRIGGER inventory_opening_balance_fence')
                cursor.execute('UPDATE inventory_stockbalance SET version=version+1 WHERE id=%s',[balance.pk])
            try:
                with self.assertRaises(ValidationError):self.review(epoch)
            finally:
                with connection.cursor() as cursor:
                    cursor.execute('UPDATE inventory_stockbalance SET version=version-1 WHERE id=%s',[balance.pk])
                    cursor.execute('ALTER TABLE inventory_stockbalance ENABLE TRIGGER inventory_opening_balance_fence')
            reverse_opening(self.f.owner.pk,branch_id=self.f.branch.pk,opening_id=opening.pk,effective_on=timezone.localdate(),
                operation_key=uuid.uuid4(),reason='Synthetic retired cost')
            with self.assertRaises(PermissionDenied):self.review(epoch)

    def test_tracked_identity_and_expiry_are_current_but_do_not_change_position(self):
        with tenant_context(self.f.a):
            product=create_product(self.f.owner.pk,code_value='COST-CONTACT',name='Synthetic contact',kind='contact_lens')
            variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='COST-CONTACT',unit='box',base_price='999',specifications=CONTACT)
            receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=variant.pk,quantity=1,lot_code='COST-LOT',
                expires_on=timezone.localdate()+timedelta(days=1),operation_key=uuid.uuid4(),reason='Synthetic tracked stock')
            position=StockPosition.objects.get(variant=variant);self.f.revision(variant_id=variant.pk)
            self.sale.source([self.sale.row(variant.sku)],positions=[position.pk]);_,epoch=self.book();before=self.counts()
            plan=self.review(epoch)['snapshot'];self.assertEqual(plan['total_cost'],'17.03')
            self.assertEqual((plan['positions'][0]['id'],plan['positions'][0]['on_hand_after'],plan['positions'][0]['reserved_after']),(str(position.pk),0,0))
            with patch('django.utils.timezone.localdate',return_value=timezone.localdate()+timedelta(days=2)),self.assertRaises(ValidationError):self.review(epoch)
            self.assertEqual(self.counts(),before)

    def test_live_cost_scope_before_invoice_lookup_no_cashier_or_superuser_cost_access(self):
        with tenant_context(self.f.a):
            _,epoch=self.book();old=self.review(epoch)['snapshot']
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
            self.f.cashier.is_superuser=True;self.f.cashier.save(update_fields=['is_superuser'])
            for actor,branch in ((self.f.cashier.pk,self.f.branch.pk),(self.f.owner.pk,uuid.uuid4())):
                with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):self.review(epoch,actor,branch_id=branch)
                self.assertFalse(any('sales_invoice' in q['sql'].lower() or 'inventory_stockbalance' in q['sql'].lower() for q in queries))
            transfer_ownership(self.f.owner.pk,new_owner_id=self.f.cashier.pk,password=PASSWORD)
            with self.assertRaises(PermissionDenied):self.review(epoch)
            with self.assertRaises(ValidationError):self.review(epoch,self.f.cashier.pk,expected_snapshot=old)
            transfer_ownership(self.f.cashier.pk,new_owner_id=self.f.owner.pk,password=PASSWORD)
            revoke_branch_access(self.f.owner.pk,user_id=self.f.owner.pk,branch_id=self.f.branch.pk)
            with self.assertRaises(PermissionDenied):self.review(epoch)
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):self.review(epoch)

    def test_select_only_business_role_can_review_under_access_fence_without_mutations(self):
        with tenant_context(self.f.a):
            _,epoch=self.book();before=self.counts();role='qa_cost_review_'+uuid.uuid4().hex[:12]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA {},public TO {}').format(sql.Identifier(self.f.a.schema_name),sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}').format(sql.Identifier(self.f.a.schema_name),sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT UPDATE ON access_accesslock TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    self.assertEqual(self.review(epoch)['snapshot']['total_cost'],'8.52')
                self.assertEqual(self.counts(),before)
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))
