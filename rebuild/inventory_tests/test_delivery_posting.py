import uuid
from decimal import Decimal
from unittest.mock import patch
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,transaction,IntegrityError
from django.test import TransactionTestCase,override_settings
from django_tenants.utils import tenant_context
from inventory.delivery_posting import _deliver_valued_sale,_reverse_valued_delivery
from inventory.cost_book import epoch_detail
from inventory.models import CostValueEvent,CostDeliveryAllocation,CostPool,StockBalance
from inventory_tests import test_delivery_cost as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ValuedDeliveryPostingTests(TransactionTestCase):
    def setUp(self):
        self.review=fixtures.DeliveryCostReviewTests();self.review.client=self.client
        self.addCleanup(self.review.doCleanups);self.review.setUp();self.f=self.review.f;self.sale=self.review.sale
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def post(self,actor=None,**changes):
        return _deliver_valued_sale(actor or self.f.cashier.pk,**(dict(invoice_id=self.sale.invoice.pk,
            lines=[dict(position=1,quantity=1)],operation_key=uuid.uuid4(),reason='Synthetic valued delivery')|changes))
    def reverse(self,delivery,**changes):
        return _reverse_valued_delivery(self.f.owner.pk,**(dict(delivery_id=delivery.pk,operation_key=uuid.uuid4(),reason='Synthetic valued correction')|changes))
    def detail(self,epoch):return epoch_detail(self.f.owner.pk,branch_id=self.f.branch.pk,epoch_id=epoch.pk)

    def test_real_cashier_delivery_and_exact_saved_cost_correction_reconcile(self):
        with tenant_context(self.f.a):
            _,epoch=self.review.book();key=uuid.uuid4();delivery=self.post(operation_key=key)
            self.assertTrue(delivery.sealed);event=delivery.cost_event;self.assertTrue(event.sealed)
            alloc=delivery.lines.get().cost_allocation;self.assertEqual(alloc.value,Decimal('8.52'))
            pool=epoch.pools.get();balance=StockBalance.objects.get(pk=pool.balance_id)
            self.assertEqual((pool.quantity,pool.value,pool.reserved,pool.version,pool.balance_version),(1,Decimal('8.51'),0,2,balance.version))
            self.assertEqual(event.posted_entry.total_debit,Decimal('8.52'))
            data=self.detail(epoch);self.assertTrue(data['source_match'] and data['pool_match'] and data['ledger_match'])
            before=self.review.counts();self.assertEqual(self.post(operation_key=key).pk,delivery.pk);self.assertEqual(before,self.review.counts())
            with self.assertRaises(PermissionDenied):_reverse_valued_delivery(self.f.cashier.pk,delivery_id=delivery.pk,operation_key=uuid.uuid4(),reason='Denied')
            from finance.setup_services import change_account
            account=self.review.accounts['cogs']
            change_account(self.f.owner.pk,account_id=account.pk,expected_version=account.version,action='rename',name='Synthetic renamed COGS',operation_key=uuid.uuid4(),reason='Synthetic name change')
            reverse_key=uuid.uuid4()
            correction=self.reverse(delivery,operation_key=reverse_key);new=correction.cost_event;pool.refresh_from_db();balance.refresh_from_db()
            self.assertEqual(self.reverse(delivery,operation_key=reverse_key).pk,correction.pk)
            self.assertEqual((pool.quantity,pool.value,pool.reserved,pool.version,pool.balance_version),(2,Decimal('17.03'),0,3,balance.version))
            self.assertEqual(new.reverses_id,event.pk);self.assertEqual(new.posted_entry.reverses_id,event.posted_entry.pk)
            self.assertEqual(correction.lines.get().cost_allocation.reverses_id,alloc.pk)
            data=self.detail(epoch);self.assertTrue(data['source_match'] and data['pool_match'] and data['ledger_match'])
            with self.assertRaises(ValidationError):self.reverse(delivery)

    def test_same_variant_residual_aggregate_and_exact_reversal(self):
        from inventory.receiving import receive_stock
        with tenant_context(self.f.a):
            receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,quantity=3,operation_key=uuid.uuid4(),reason='Synthetic stock')
            self.sale.source([self.sale.row(),self.sale.row()]);_,epoch=self.review.book()
            delivery=self.post(lines=[dict(position=2,quantity=1),dict(position=1,quantity=1)])
            self.assertEqual(list(delivery.lines.order_by('position').values_list('cost_allocation__value',flat=True)),[Decimal('3.41'),Decimal('3.40')])
            self.assertEqual(delivery.cost_event.posted_entry.total_debit,Decimal('6.81'))
            self.reverse(delivery);pool=epoch.pools.get()
            self.assertEqual((pool.quantity,pool.value,pool.reserved),(5,Decimal('17.03'),1))
            self.assertTrue(self.detail(epoch)['ledger_match'])

    def states(self):
        return (self.review.counts(),list(CostPool.objects.order_by('id').values_list('id','quantity','value','version','reserved','balance_version')),
            list(CostDeliveryAllocation.objects.order_by('id').values_list('id','delivery_line_id','value_line_id','quantity','value','reverses_id')))

    def test_zero_cost_and_service_have_no_fake_journal_or_service_allocation(self):
        from catalog.services import create_product,create_variant
        from finance.models import JournalEntry,JournalCounter
        with tenant_context(self.f.a):
            product=create_product(self.f.owner.pk,code_value='VALUE-SERVICE',name='Synthetic fitting',kind='service')
            variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='VALUE-SERVICE',unit='service',base_price='999',specifications={'description':'Synthetic fitting'})
            self.f.revision(variant_id=variant.pk);self.sale.source([self.sale.row(),self.sale.row(variant.sku)])
            _,epoch=self.review.book(value='0.00');before=(JournalEntry.objects.count(),list(JournalCounter.objects.values_list('next_number',flat=True)))
            delivery=self.post(lines=[dict(position=1,quantity=1),dict(position=2,quantity=1)])
            self.assertEqual(delivery.lines.get(position=1).cost_allocation.value,Decimal(0))
            self.assertFalse(CostDeliveryAllocation.objects.filter(delivery_line=delivery.lines.get(position=2)).exists())
            self.assertFalse(hasattr(delivery.cost_event,'posted_entry'))
            self.reverse(delivery)
            self.assertEqual(before,(JournalEntry.objects.count(),list(JournalCounter.objects.values_list('next_number',flat=True))))
            self.assertTrue(self.detail(epoch)['ledger_match'])

    def test_partial_sources_restore_saved_zero_and_nonzero_after_average_changes(self):
        from inventory.receiving import receive_stock
        with tenant_context(self.f.a):
            receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,quantity=1,operation_key=uuid.uuid4(),reason='Synthetic stock')
            self.sale.source([self.sale.row(quantity=2)]);_,epoch=self.review.book(value='0.01')
            first=self.post();self.assertEqual(first.lines.get().cost_allocation.value,Decimal('0.00'))
            from django.test.utils import CaptureQueriesContext
            with CaptureQueriesContext(connection) as early:self.detail(epoch)
            before=self.states()
            with self.assertRaises(IntegrityError):self.sale.deliver()
            self.assertEqual(before,self.states())
            second=self.post();self.assertEqual(second.lines.get().cost_allocation.value,Decimal('0.01'))
            self.reverse(first);pool=epoch.pools.get();self.assertEqual((pool.quantity,pool.value),(2,Decimal('0.00')))
            self.reverse(second);pool.refresh_from_db()
            self.assertEqual((pool.quantity,pool.value,pool.reserved,pool.version),(3,Decimal('0.01'),1,5))
            with CaptureQueriesContext(connection) as later:data=self.detail(epoch)
            self.assertTrue(data['source_match'] and data['ledger_match'])
            self.assertEqual(len(early),len(later))

    def test_unpaid_closed_period_and_disabled_account_fail_without_posting(self):
        from finance.setup_services import change_account,change_period
        with tenant_context(self.f.a):
            self.review.book(paid=False);before=self.states()
            with self.assertRaises(ValidationError):self.post()
            self.assertEqual(before,self.states());self.sale.pay()
            account=self.review.accounts['cogs']
            change_account(self.f.owner.pk,account_id=account.pk,expected_version=account.version,action='disable',operation_key=uuid.uuid4(),reason='Synthetic inactive')
            before=self.states()
            with self.assertRaises(ValidationError):self.post()
            self.assertEqual(before,self.states())
            change_account(self.f.owner.pk,account_id=account.pk,expected_version=2,action='activate',operation_key=uuid.uuid4(),reason='Synthetic restored')
            change_period(self.f.owner.pk,period_id=self.f.period.pk,expected_version=1,action='close',operation_key=uuid.uuid4(),reason='Synthetic closed')
            before=self.states()
            with self.assertRaises(ValidationError):self.post()
            self.assertEqual(before,self.states())

    def test_sql_rederives_cost_and_rejects_forged_internal_plan(self):
        import copy
        from inventory.delivery_cost import _prepare_sale_delivery_cost
        with tenant_context(self.f.a):
            self.review.book();plan=_prepare_sale_delivery_cost(self.f.cashier.pk,invoice_id=self.sale.invoice.pk,lines=[dict(position=1,quantity=1)])
            before=self.states()
            mutations=(lambda p:p['rows'][0].update(cost='0.00'),lambda p:p['pools'][0].update(cost='0.00'),
                lambda p:p['pools'][0].update(balance_version=999),lambda p:p.update(total_cost='0.00'),
                lambda p:p.update(actor_id=str(self.f.owner.pk)),lambda p:p['rows'][0].update(reservation_version=999),
                lambda p:p['accounts']['cogs'].update(id=str(self.review.accounts['inventory_asset'].pk)))
            def forged_zero(p):
                p['total_cost']='0.00';p['journal']=[]
                for row in p['rows']:
                    if row['stock']:row['cost']='0.00'
                for group in p['pools']:group.update(cost='0.00',value_after=group['value_before'])
            mutations=(*mutations,forged_zero)
            for mutate in mutations:
                forged=copy.deepcopy(plan);mutate(forged)
                with patch('inventory.delivery_posting._prepare_sale_delivery_cost',return_value=forged),self.assertRaises(IntegrityError):self.post()
                self.assertEqual(before,self.states())

    def test_missing_journal_audit_failure_and_duplicate_physical_change_roll_back_everything(self):
        from django.db.models import F
        from inventory import delivery_posting as core
        with tenant_context(self.f.a):
            self.review.book();before=self.states()
            with patch('inventory.delivery_posting._journal'),self.assertRaises(IntegrityError):self.post()
            self.assertEqual(before,self.states())
            with patch('inventory.delivery_posting.audit',side_effect=RuntimeError('Synthetic audit failure')),self.assertRaises(RuntimeError):self.post()
            self.assertEqual(before,self.states())
            with patch('inventory.reservations.StockMovement.objects.create',return_value=None),self.assertRaises(IntegrityError):self.post()
            self.assertEqual(before,self.states())
            with patch('inventory.reservations.StockReservation.save',return_value=None),self.assertRaises(IntegrityError):self.post()
            self.assertEqual(before,self.states())
            def fail_after_seal(document,*args,**kwargs):
                self.assertTrue(CostValueEvent.objects.filter(delivery=document,sealed=True).exists())
                self.assertTrue(CostPool.objects.filter(quantity=1,value=Decimal('8.51'),version=2).exists())
                raise RuntimeError('Synthetic failure after native pool completion')
            with patch('sales.models.SaleDelivery.refresh_from_db',autospec=True,side_effect=fail_after_seal),self.assertRaises(RuntimeError):self.post()
            self.assertEqual(before,self.states())
            original=core._change_reservation
            def duplicate(*args,**kwargs):
                result=original(*args,**kwargs)
                StockBalance.objects.filter(branch=self.f.branch,variant=self.f.variant).update(on_hand=F('on_hand')-1,version=F('version')+1)
                return result
            with patch('inventory.delivery_posting._change_reservation',side_effect=duplicate),self.assertRaises(IntegrityError):self.post()
            self.assertEqual(before,self.states())

    def test_live_branch_scope_before_replay_and_superuser_or_other_company_is_not_authority(self):
        from access.services import revoke_branch_access
        from django.test.utils import CaptureQueriesContext
        with tenant_context(self.f.a):
            self.review.book();key=uuid.uuid4();delivery=self.post(operation_key=key)
            revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
            self.f.cashier.is_superuser=True;self.f.cashier.save(update_fields=['is_superuser'])
            before=self.states()
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):self.post(operation_key=key)
            self.assertFalse(any('inventory_costvalueevent' in q['sql'].lower() for q in queries))
            self.assertEqual(before,self.states())
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):self.post(operation_key=key)
            with self.assertRaises(PermissionDenied):self.reverse(delivery)

    def test_independent_same_key_competing_delivery_and_correction_consume_once(self):
        with tenant_context(self.f.a):self.review.book()
        key=uuid.uuid4();ids=self.f.parallel([lambda:self.post(operation_key=key)]*2)
        self.assertIsNotNone(ids[0]);self.assertEqual(ids[0],ids[1])
        with tenant_context(self.f.a):
            from sales.models import SaleDelivery
            delivery=SaleDelivery.objects.get(pk=ids[0])
        ids=self.f.parallel([lambda:self.reverse(delivery),lambda:self.reverse(delivery)])
        self.assertEqual(sum(i is not None for i in ids),1)
        with tenant_context(self.f.a):
            self.assertEqual(CostValueEvent.objects.filter(delivery__isnull=False).count(),2)
            self.assertEqual(CostDeliveryAllocation.objects.count(),2)

    def test_old_unvalued_delivery_cannot_receive_cost_or_reverse_using_current_average(self):
        with tenant_context(self.f.a):
            self.sale.pay();old=self.sale.deliver();self.review.book(paid=False);before=self.states()
            with self.assertRaises(ValidationError):self.reverse(old)
            with self.assertRaises(ValidationError):self.post(operation_key=old.operation_key,reason=old.reason)
            self.assertEqual(before,self.states())

    def test_tracked_contact_identity_exhaustion_and_exact_restoration(self):
        from datetime import timedelta
        from django.utils import timezone
        from catalog.services import create_product,create_variant
        from catalog_tests.test_catalog import CONTACT
        from inventory.receiving import receive_stock
        from inventory.models import StockPosition
        with tenant_context(self.f.a):
            product=create_product(self.f.owner.pk,code_value='VALUED-CONTACT',name='Synthetic contact',kind='contact_lens')
            variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='VALUED-CONTACT',unit='box',base_price='999',specifications=CONTACT)
            receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=variant.pk,quantity=1,lot_code='VALUED-LOT',
                expires_on=timezone.localdate()+timedelta(days=1),operation_key=uuid.uuid4(),reason='Synthetic tracked stock')
            position=StockPosition.objects.get(variant=variant);self.f.revision(variant_id=variant.pk)
            self.sale.source([self.sale.row(variant.sku)],positions=[position.pk]);_,epoch=self.review.book()
            delivery=self.post();position.refresh_from_db()
            self.assertEqual((position.on_hand,position.reserved),(0,0))
            self.assertEqual(delivery.lines.get().cost_allocation.value,Decimal('17.03'))
            self.reverse(delivery);position.refresh_from_db()
            self.assertEqual((position.on_hand,position.reserved),(1,0))
            self.assertTrue(self.detail(epoch)['source_match'] and self.detail(epoch)['ledger_match'])

    def test_restricted_runtime_positive_post_and_correction_immutable_cost_and_no_generic_je_reverse(self):
        from psycopg import sql
        from django.db import ProgrammingError
        from directory.db_roles import grant_tenant_runtime
        from finance.journals import reverse_journal
        with tenant_context(self.f.a):
            _,epoch=self.review.book();role='qa_delivery_post_'+uuid.uuid4().hex[:10]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                grant_tenant_runtime(cursor,self.f.a.schema_name,role)
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    delivery=self.post();self.assertTrue(self.detail(epoch)['ledger_match'])
                before=self.states()
                with self.assertRaises(ValidationError):reverse_journal(self.f.owner.pk,entry_id=delivery.cost_event.posted_entry.pk,
                    entry_date=delivery.cost_event.delivery_snapshot['day'],operation_key=uuid.uuid4(),reason='Denied generic reverse')
                from finance import journals
                original=delivery.cost_event.posted_entry
                with self.assertRaises(IntegrityError),transaction.atomic():
                    rows=[dict(account_id=l.account_id,debit=l.credit,credit=l.debit,account_snapshot=l.account_snapshot)
                          for l in original.lines.order_by('position')]
                    entry=journals._publish(self.f.owner.pk,branch_id=self.f.branch.pk,period=original.period,entry_date=original.entry_date,
                        reference='Synthetic forged reverse',description='Synthetic forged reverse',debit=original.total_debit,
                        credit=original.total_credit,rows=rows,reverses=original)
                    req=journals._request(self.f.owner.pk,'journal_reversed',uuid.uuid4(),'Synthetic forged reverse',entry=original.pk)
                    journals._record(self.f.owner.pk,'journal_reversed',req,entry=entry);journals._check_balance()
                for query in ('UPDATE inventory_costpool SET balance_version=balance_version+1',
                              'UPDATE inventory_costpool SET value=value+1'):
                    with self.assertRaises(IntegrityError),transaction.atomic(),connection.cursor() as cursor:
                        cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)));cursor.execute(query)
                for query in ('UPDATE inventory_costdeliveryallocation SET value=0 WHERE false',
                              'DELETE FROM inventory_costdeliveryallocation WHERE false'):
                    with self.assertRaises(ProgrammingError),transaction.atomic(),connection.cursor() as cursor:
                        cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)));cursor.execute(query)
                self.assertEqual(before,self.states())
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    self.reverse(delivery);self.assertTrue(self.detail(epoch)['ledger_match'])
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_real_valued_history_blocks_lossy_downgrade_and_late_sql_changes(self):
        from django.db.migrations.executor import MigrationExecutor
        with tenant_context(self.f.a):
            self.review.book();delivery=self.post();before=self.states()
            try:
                with self.assertRaises(RuntimeError):MigrationExecutor(connection).migrate([('inventory','0016_delivery_cost_source_storage')])
                with connection.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM django_migrations WHERE app='inventory' AND name='0018_delivery_source_guards'")
                    self.assertEqual(cursor.fetchone()[0],1)
            finally:
                executor=MigrationExecutor(connection);executor.migrate(executor.loader.graph.leaf_nodes())
            self.assertEqual(before,self.states());event=delivery.cost_event
            with self.assertRaises(IntegrityError),transaction.atomic():CostValueEvent.objects.filter(pk=event.pk).update(delivery_snapshot={})
            with self.assertRaises(IntegrityError),transaction.atomic():CostDeliveryAllocation.objects.filter(delivery_line__delivery=delivery).update(value=0)
            self.assertEqual(before,self.states())

    def test_archived_cost_read_does_not_query_current_stock_or_catalog(self):
        from django.test.utils import CaptureQueriesContext
        with tenant_context(self.f.a):
            _,epoch=self.review.book();delivery=self.post();self.reverse(delivery);before=self.states()
            with CaptureQueriesContext(connection) as queries:
                data=self.detail(epoch)
            self.assertTrue(data['source_match'] and data['pool_match'] and data['ledger_match'])
            self.assertFalse(any(('inventory_stockbalance' in q['sql'].lower() or 'inventory_stockposition' in q['sql'].lower()
                or 'catalog_variant' in q['sql'].lower()) for q in queries))
            self.assertEqual(before,self.states())

    def test_postgresql_capacity_reserves_corrections_and_retirement_is_not_a_bypass(self):
        from inventory.opening_posting import reverse_opening
        from django.utils import timezone
        with tenant_context(self.f.a):
            opening,epoch=self.review.book();delivery=self.post();before=self.states()
            with self.assertRaises(IntegrityError):reverse_opening(self.f.owner.pk,branch_id=self.f.branch.pk,opening_id=opening.pk,
                effective_on=timezone.localdate(),operation_key=uuid.uuid4(),reason='Denied retirement before correction')
            self.assertEqual(before,self.states())
            with connection.cursor() as cursor:
                for args,expected in (((1998,79998,0,0,1,-1),True),((1999,0,0,0,0,-1),False),
                    ((0,79999,0,0,1,-1),False),((1999,79999,1,1,1,1),True),((0,0,0,0,1,1),False),((-1,0,0,0,0,-1),False)):
                    cursor.execute('SELECT inventory_delivery_capacity(%s,%s,%s,%s,%s,%s)',args)
                    self.assertIs(cursor.fetchone()[0],expected)

    def test_ledger_ui_hides_generic_reversal_and_cashier_cannot_read_cost_entry(self):
        from django.urls import reverse
        with tenant_context(self.f.a):
            self.review.book();delivery=self.post();entry=delivery.cost_event.posted_entry;before=self.states()
        self.f.login()
        response=self.f.get(reverse('journal-entry',args=[entry.pk]))
        self.assertEqual(response.status_code,200);self.assertFalse(response.context['can_reverse'])
        self.assertContains(response,'قيد تكلفة تسليم')
        self.assertNotContains(response,reverse('journal-reverse',args=[entry.pk]))
        self.assertEqual(self.f.post(reverse('journal-reverse',args=[entry.pk]),dict(operation_key=uuid.uuid4(),
            entry_date=entry.entry_date,reason='Denied generic reverse')).status_code,403)
        self.f.login('cashier')
        self.assertEqual(self.f.get(reverse('journal-entry',args=[entry.pk])).status_code,403)
        with tenant_context(self.f.a):
            after=self.states()
            self.assertEqual((before[0][1:],before[1:]),(after[0][1:],after[1:]))

    def test_accountant_archive_under_readonly_sql_role_without_current_stock_or_catalog(self):
        from psycopg import sql
        from access.models import RoleAssignment
        from access.services import assign_role,revoke_role
        from access.authorization import allowed
        with tenant_context(self.f.a):
            _,epoch=self.review.book();delivery=self.post();self.reverse(delivery)
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
            grant=RoleAssignment.objects.get(user=self.f.cashier,role_id='cashier',active=True)
            revoke_role(self.f.owner.pk,assignment_id=grant.pk)
            self.assertFalse(allowed(self.f.cashier.pk,'stock.read',[self.f.branch.pk]))
            before=self.states();role='qa_delivery_read_'+uuid.uuid4().hex[:10]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA {},public TO {}').format(sql.Identifier(self.f.a.schema_name),sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}').format(sql.Identifier(self.f.a.schema_name),sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT UPDATE ON access_accesslock TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT EXECUTE ON FUNCTION inventory_assert_delivery_journal(uuid) TO {}').format(sql.Identifier(role)))
                for table in ('inventory_stockbalance','inventory_stockposition','inventory_stockreservation','catalog_variant','catalog_product'):
                    cursor.execute(sql.SQL('REVOKE SELECT ON {} FROM {}').format(sql.Identifier(table),sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    data=epoch_detail(self.f.cashier.pk,branch_id=self.f.branch.pk,epoch_id=epoch.pk)
                    self.assertTrue(data['source_match'] and data['pool_match'] and data['ledger_match'])
                self.assertEqual(before,self.states())
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))
