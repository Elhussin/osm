import uuid,copy
from contextlib import contextmanager
from decimal import Decimal
from unittest.mock import patch
from psycopg import sql
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,transaction,IntegrityError,ProgrammingError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase,override_settings
from django.test.utils import CaptureQueriesContext
from django_tenants.utils import tenant_context
from access.authorization import allowed
from access.services import assign_role,revoke_role,revoke_branch_access
from access.models import RoleAssignment
from directory.db_roles import grant_tenant_runtime
from finance.models import JournalEntry,JournalCounter,AccountingPeriod
from finance.setup_services import change_account,change_period
from finance.journals import reverse_journal
from finance import journals
from inventory import return_posting as writer
from inventory.return_posting import _post_valued_return,_reverse_valued_return
from inventory.return_cost import review_sale_return_cost
from inventory.models import CostValueEvent,CostReturnAllocation,CostPool,StockBalance,StockMovement,StockPosition
from inventory.reservation_coverage import _reserve_valued_stock
from inventory.opening_posting import reverse_opening
from sales.returns import post_sale_return,reverse_sale_return
from sales.models import SaleReturn,CashPayment
from sales.shifts import expected_cash
from inventory_tests import test_return_cost as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ValuedReturnPostingTests(TransactionTestCase):
    def setUp(self):
        self.review=fixtures.SaleReturnCostReviewTests();self.review.client=self.client
        self.addCleanup(self.review.doCleanups);self.review.setUp();self.core=self.review.core;self.sale=self.review.sale;self.f=self.review.f
        with tenant_context(self.f.a):self.sale.c.manager()
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def post(self,delivery,actor=None,**changes):
        return _post_valued_return(actor or self.f.cashier.pk,**(dict(delivery_id=delivery.pk,shift_id=self.f.shift.pk,
            lines=[dict(position=1,quantity=1)],operation_key=uuid.uuid4(),reason='Synthetic valued return')|changes))
    def reverse(self,document,actor=None,**changes):
        return _reverse_valued_return(actor or self.f.cashier.pk,**(dict(return_id=document.pk,shift_id=self.f.shift.pk,
            operation_key=uuid.uuid4(),reason='Synthetic valued return correction')|changes))
    def states(self):return self.core.states(),list(SaleReturn.objects.order_by('sequence').values()),list(CostReturnAllocation.objects.order_by('id').values())
    @contextmanager
    def role(self,readonly=False):
        role='qa_return_'+uuid.uuid4().hex[:10]
        with connection.cursor() as c:
            c.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
            if readonly:
                c.execute(sql.SQL('GRANT USAGE ON SCHEMA {},public TO {}').format(sql.Identifier(self.f.a.schema_name),sql.Identifier(role)))
                c.execute(sql.SQL('GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}').format(sql.Identifier(self.f.a.schema_name),sql.Identifier(role)))
                c.execute(sql.SQL('GRANT UPDATE ON access_accesslock TO {}').format(sql.Identifier(role)))
                for fn in ('inventory_assert_delivery_journal(uuid)','inventory_assert_return_history(uuid)','inventory_assert_return_journal(uuid)','inventory_assert_reservation_history(uuid)'):
                    c.execute(sql.SQL('GRANT EXECUTE ON FUNCTION '+fn+' TO {}').format(sql.Identifier(role)))
                for table in ('inventory_stockbalance','inventory_stockposition','inventory_stockreservation','catalog_variant','catalog_product'):
                    c.execute(sql.SQL('REVOKE SELECT ON {} FROM {}').format(sql.Identifier(table),sql.Identifier(role)))
            else:
                grant_tenant_runtime(c,self.f.a.schema_name,role)
                c.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)))
            c.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
        try:yield role
        finally:
            with connection.cursor() as c:
                c.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)));c.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_actual_return_refund_asset_cogs_and_exact_correction_reconcile(self):
        with tenant_context(self.f.a):
            _,epoch=self.core.review.book();delivery=self.core.post();key=uuid.uuid4();document=self.post(delivery,operation_key=key)
            event=document.cost_event;pool=epoch.pools.get()
            self.assertTrue(event.sealed);self.assertTrue(document.sealed)
            self.assertEqual((pool.quantity,pool.value,pool.reserved,pool.version),(2,Decimal('17.03'),0,3))
            self.assertEqual(document.lines.get().cost_allocation.value,Decimal('8.52'))
            self.assertEqual(event.return_posted_entry.total_debit,Decimal('8.52'))
            self.assertNotEqual(event.return_posted_entry.pk,document.posted_entry.pk)
            self.assertEqual(expected_cash(self.f.shift),Decimal('100'))
            data=self.core.detail(epoch);self.assertTrue(data['source_match'] and data['pool_match'] and data['ledger_match'])
            before=self.states();self.assertEqual(self.post(delivery,operation_key=key).pk,document.pk);self.assertEqual(before,self.states())
            correction=self.reverse(document);pool.refresh_from_db()
            self.assertEqual((pool.quantity,pool.value,pool.reserved,pool.version),(1,Decimal('8.51'),0,4))
            self.assertEqual(correction.cost_event.reverses_id,event.pk)
            self.assertEqual(correction.cost_event.return_posted_entry.reverses_id,event.return_posted_entry.pk)
            self.assertEqual(correction.lines.get().cost_allocation.reverses_id,document.lines.get().cost_allocation.pk)
            self.assertEqual(expected_cash(self.f.shift),Decimal('215'))
            self.assertTrue(self.core.detail(epoch)['ledger_match'])
            self.assertEqual(self.post(delivery,operation_key=key).pk,document.pk)

    def test_actual_three_partial_cost_prefixes_exhaust_and_lifo_correction(self):
        from django.core.exceptions import ValidationError
        with tenant_context(self.f.a):
            self.review.extra_stock(2);self.sale.source([self.sale.row(quantity=3)]);_,epoch=self.core.review.book(value='0.02')
            delivery=self.core.post(lines=[dict(position=1,quantity=3)])
            documents=[self.post(delivery) for _ in range(3)]
            self.assertEqual([format(x.lines.get().cost_allocation.value,'.2f') for x in documents],['0.01','0.00','0.01'])
            self.assertFalse(hasattr(documents[1].cost_event,'return_posted_entry'))
            with self.assertRaises(ValidationError):self.post(delivery)
            with self.assertRaises(ValidationError):self.reverse(documents[0])
            self.reverse(documents[-1]);replacement=self.post(delivery)
            self.assertEqual(replacement.lines.get().cost_allocation.value,Decimal('0.01'))
            self.assertTrue(self.core.detail(epoch)['source_match'] and self.core.detail(epoch)['ledger_match'])

    def test_actual_stock_review_uses_prior_typed_cost_and_invalidates_stale_snapshot(self):
        with tenant_context(self.f.a):
            self.review.extra_stock(1);self.sale.source([self.sale.row(quantity=2)]);_,epoch=self.core.review.book(value='0.01')
            delivery=self.core.post(lines=[dict(position=1,quantity=2)])
            before=review_sale_return_cost(self.f.owner.pk,branch_id=self.f.branch.pk,delivery_id=delivery.pk,lines=[dict(position=1,quantity=1)])['snapshot']
            document=self.post(delivery)
            result=review_sale_return_cost(self.f.owner.pk,branch_id=self.f.branch.pk,delivery_id=delivery.pk,lines=[dict(position=1,quantity=1)])['snapshot']
            self.assertEqual((result['rows'][0]['previously_returned'],result['total_cost']),(1,'0.00'))
            self.assertFalse(allowed(self.f.cashier.pk,'cost.read',[self.f.branch.pk]));self.assertFalse(allowed(self.f.cashier.pk,'ledger.post',[self.f.branch.pk]))
            with self.assertRaises(ValidationError):review_sale_return_cost(self.f.owner.pk,branch_id=self.f.branch.pk,delivery_id=delivery.pk,lines=[dict(position=1,quantity=1)],expected_snapshot=before)
            self.reverse(document)
            with self.assertRaises(ValidationError):review_sale_return_cost(self.f.owner.pk,branch_id=self.f.branch.pk,delivery_id=delivery.pk,lines=[dict(position=1,quantity=1)],expected_snapshot=before)
            self.assertTrue(self.core.detail(epoch)['ledger_match'])

    def test_changed_current_average_does_not_change_original_restored_cost(self):
        with tenant_context(self.f.a):
            self.review.extra_stock(1);self.sale.source([self.sale.row(quantity=2)]);_,epoch=self.core.review.book(value='0.01')
            first=self.core.post();second=self.core.post();self.core.reverse(first)
            self.assertEqual(epoch.pools.get().value,Decimal('0.00'))
            document=self.post(second);self.assertEqual(document.lines.get().cost_allocation.value,Decimal('0.01'))
            self.assertTrue(self.core.detail(epoch)['ledger_match'])

    def test_distinct_original_line_residuals_and_multiline_correction(self):
        with tenant_context(self.f.a):
            self.review.extra_stock(3);self.sale.source([self.sale.row(),self.sale.row()]);_,epoch=self.core.review.book()
            delivery=self.core.post(lines=[dict(position=1,quantity=1),dict(position=2,quantity=1)])
            document=self.post(delivery,lines=[dict(position=2,quantity=1),dict(position=1,quantity=1)])
            self.assertEqual(list(document.lines.order_by('delivery_line__position').values_list('cost_allocation__value',flat=True)),[Decimal('3.41'),Decimal('3.40')])
            self.reverse(document);self.assertTrue(self.core.detail(epoch)['source_match'] and self.core.detail(epoch)['ledger_match'])

    def test_known_zero_and_service_do_not_fabricate_stock_cost_or_journal(self):
        from catalog.services import create_product,create_variant
        with tenant_context(self.f.a):
            product=create_product(self.f.owner.pk,code_value='COST-RETURN-SERVICE',name='Synthetic fitting',kind='service')
            variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='COST-RETURN-SERVICE',unit='service',base_price='999',specifications={'description':'Synthetic fitting'})
            self.f.revision(variant_id=variant.pk);self.sale.source([self.sale.row(),self.sale.row(variant.sku)])
            _,epoch=self.core.review.book(value='0.00');delivery=self.core.post(lines=[dict(position=1,quantity=1),dict(position=2,quantity=1)])
            document=self.post(delivery,lines=[dict(position=1,quantity=1),dict(position=2,quantity=1)])
            self.assertEqual(document.lines.get(delivery_line__position=1).cost_allocation.value,Decimal(0))
            self.assertFalse(CostReturnAllocation.objects.filter(return_line=document.lines.get(delivery_line__position=2)).exists())
            self.assertFalse(hasattr(document.cost_event,'return_posted_entry'));self.assertTrue(hasattr(document,'posted_entry'))
            correction=self.reverse(document);self.assertFalse(hasattr(correction.cost_event,'return_posted_entry'))
            self.assertTrue(self.core.detail(epoch)['ledger_match'])

    def test_zero_selling_price_does_not_zero_original_inventory_cost(self):
        from catalog.services import create_product,create_variant
        with tenant_context(self.f.a):
            product=create_product(self.f.owner.pk,code_value='PAID-RETURN-SERVICE',name='Synthetic paid fitting',kind='service')
            variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='PAID-RETURN-SERVICE',unit='service',base_price='115',specifications={'description':'Synthetic paid fitting'})
            self.f.revision(variant_id=variant.pk);row=self.sale.row();row['unit_amount']='0'
            self.sale.source([row,self.sale.row(variant.sku)]);_,epoch=self.core.review.book()
            delivery=self.core.post(lines=[dict(position=1,quantity=1),dict(position=2,quantity=1)]);document=self.post(delivery)
            self.assertEqual(document.credit,0);self.assertFalse(hasattr(document,'posted_entry'))
            self.assertEqual(document.cost_event.return_posted_entry.total_debit,Decimal('8.52'))
            self.reverse(document);self.assertTrue(self.core.detail(epoch)['ledger_match'])

    def test_live_branch_actor_and_company_before_recovery_or_cost_queries(self):
        with tenant_context(self.f.a):
            self.core.review.book();delivery=self.core.post();key=uuid.uuid4();document=self.post(delivery,operation_key=key)
            with self.assertRaises(ValidationError):self.post(delivery,operation_key=key,reason='Changed intent')
            revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
            self.f.cashier.is_superuser=True;self.f.cashier.save(update_fields=['is_superuser'])
            with CaptureQueriesContext(connection) as q,self.assertRaises(PermissionDenied):self.post(delivery,operation_key=key)
            self.assertFalse(any('inventory_cost' in row['sql'].lower() for row in q))
            with self.assertRaises(PermissionDenied):self.reverse(document)
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):self.post(delivery)
            with self.assertRaises(PermissionDenied):self.reverse(document)

    def test_after_native_seal_fault_and_second_journal_counter_failure_rollback_everything(self):
        with tenant_context(self.f.a):
            self.core.review.book();delivery=self.core.post();before=self.states();key=uuid.uuid4()
            with patch('inventory.return_posting._receipt',side_effect=RuntimeError('Synthetic after seal')),self.assertRaises(RuntimeError):self.post(delivery,operation_key=key)
            self.assertEqual(before,self.states())
            counter=JournalCounter.objects.get();saved=counter.next_number;counter.next_number=9223372036854775806;counter.save(update_fields=['next_number']);before_limit=self.states()
            with self.assertRaises(ValidationError):self.post(delivery,operation_key=key)
            self.assertEqual(before_limit,self.states());counter.next_number=saved;counter.save(update_fields=['next_number'])
            document=self.post(delivery,operation_key=key);before=self.states();reverse_key=uuid.uuid4()
            with patch('inventory.return_posting._receipt',side_effect=RuntimeError('Synthetic after correction seal')),self.assertRaises(RuntimeError):self.reverse(document,operation_key=reverse_key)
            self.assertEqual(before,self.states());self.reverse(document,operation_key=reverse_key)

    def test_missing_stock_allocation_or_cost_journal_and_bypassed_receipt_cannot_commit(self):
        with tenant_context(self.f.a):
            self.core.review.book();delivery=self.core.post();before=self.states()
            for target in ('inventory.return_posting._Coverage.bind','sales.returns.post_return_line','inventory.return_posting._Coverage.journal'):
                with patch(target),self.assertRaises(IntegrityError):self.post(delivery)
                self.assertEqual(before,self.states())
            with patch('inventory.return_posting._Coverage.finish'),patch('inventory.return_posting._receipt',side_effect=lambda d:d),self.assertRaises(IntegrityError):self.post(delivery)
            self.assertEqual(before,self.states())

    def test_forged_source_cost_actor_parent_and_allocation_cannot_be_authority(self):
        with tenant_context(self.f.a):
            self.core.review.book();delivery=self.core.post();before=self.states();plan=writer._physical_plan
            for change in ('cost','original','actor','company','version','source'):
                def forged(*args,**kwargs):
                    data=plan(*args,**kwargs)
                    if change=='cost':data['rows'][0]['cost']='0.00'
                    elif change=='original':data['rows'][0]['allocation_id']=str(uuid.uuid4())
                    elif change=='actor':data['actor_id']=str(self.f.owner.pk)
                    elif change=='company':data['company_id']=str(self.f.b.pk)
                    elif change=='version':data['pools'][0]['balance_version']+=1
                    else:data['source_event_id']=str(uuid.uuid4())
                    return data
                with patch('inventory.return_posting._physical_plan',side_effect=forged),self.assertRaises(IntegrityError):self.post(delivery)
                self.assertEqual(before,self.states())
            create=CostValueEvent.objects.create
            def missing_parent(**kwargs):
                kwargs.pop('sale_return');kwargs['sale_return_id']=uuid.uuid4();return create(**kwargs)
            with patch('inventory.return_posting.CostValueEvent.objects.create',side_effect=missing_parent),self.assertRaises(IntegrityError):self.post(delivery)
            self.assertEqual(before,self.states())
            allocation_create=CostReturnAllocation.objects.create
            def wrong_allocation(**kwargs):kwargs['value']='0.00';return allocation_create(**kwargs)
            with patch('inventory.return_posting.CostReturnAllocation.objects.create',side_effect=wrong_allocation),self.assertRaises(IntegrityError):self.post(delivery)
            self.assertEqual(before,self.states())

    def test_public_routes_old_unvalued_sources_and_generic_financial_reverse_stay_fenced(self):
        with tenant_context(self.f.a):
            self.core.review.book();delivery=self.core.post();before=self.states()
            with self.assertRaises(IntegrityError):post_sale_return(self.f.cashier.pk,delivery_id=delivery.pk,shift_id=self.f.shift.pk,lines=[dict(position=1,quantity=1)],operation_key=uuid.uuid4(),reason='Denied public valued return')
            self.assertEqual(before,self.states());document=self.post(delivery);entry=document.cost_event.return_posted_entry;before=self.states()
            with self.assertRaises(ValidationError):reverse_journal(self.f.owner.pk,entry_id=entry.pk,entry_date=entry.entry_date,operation_key=uuid.uuid4(),reason='Denied generic reverse')
            with self.assertRaises(IntegrityError):reverse_sale_return(self.f.cashier.pk,return_id=document.pk,shift_id=self.f.shift.pk,operation_key=uuid.uuid4(),reason='Denied public cost correction')
            with self.assertRaises(IntegrityError),transaction.atomic():
                rows=[dict(account_id=r.account_id,debit=r.credit,credit=r.debit,description=r.description,account_snapshot=r.account_snapshot) for r in entry.lines.order_by('position')]
                candidate=journals._publish(self.f.owner.pk,branch_id=entry.branch_id,period=entry.period,entry_date=entry.entry_date,reference='Synthetic wrong reversal',description='Denied',debit=entry.total_debit,credit=entry.total_credit,rows=rows,reverses=entry)
                request=journals._request(self.f.owner.pk,'journal_reversed',uuid.uuid4(),'Denied',entry=entry.pk)
                journals._record(self.f.owner.pk,'journal_reversed',request,entry=candidate);journals._check_balance()
            self.assertEqual(before,self.states())

    def test_old_unvalued_actual_return_cannot_be_adopted_or_corrected_with_current_cost(self):
        with tenant_context(self.f.a):
            self.sale.pay();delivery=self.sale.deliver();old=self.review.post_return(delivery)
            self.sale.source([self.sale.row()]);self.sale.pay();eligible=self.sale.deliver()
            self.core.review.book(paid=False);before=self.states()
            with self.assertRaises(ValidationError):self.reverse(old)
            with self.assertRaises(ValidationError):self.post(eligible)
            self.assertEqual(before,self.states());self.assertFalse(CostReturnAllocation.objects.exists())

    def test_independent_same_key_and_competing_source_correction_complete_once(self):
        with tenant_context(self.f.a):self.core.review.book();delivery=self.core.post()
        key=uuid.uuid4();ids=self.f.parallel([lambda:self.post(delivery,operation_key=key)]*2)
        self.assertIsNotNone(ids[0]);self.assertEqual(ids[0],ids[1])
        with tenant_context(self.f.a):document=SaleReturn.objects.get(pk=ids[0])
        ids=self.f.parallel([lambda:self.reverse(document),lambda:self.reverse(document)])
        self.assertEqual(sum(x is not None for x in ids),1)
        ids=self.f.parallel([lambda:self.post(delivery),lambda:self.post(delivery)])
        self.assertEqual(sum(x is not None for x in ids),1)
        with tenant_context(self.f.a):
            self.assertEqual(CostValueEvent.objects.filter(sale_return__isnull=False).count(),3)
            self.assertEqual(CostReturnAllocation.objects.count(),3)

    def test_runtime_positive_and_permanent_immutable_source_history(self):
        with tenant_context(self.f.a):
            _,epoch=self.core.review.book();delivery=self.core.post()
            with self.role() as role:
                with transaction.atomic(),connection.cursor() as c:
                    c.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)));document=self.post(delivery)
                    self.assertTrue(document.cost_event.sealed)
                    c.execute("SELECT has_table_privilege(current_user,'inventory_costreturnallocation','INSERT')");self.assertTrue(c.fetchone()[0])
                before=self.states()
                for query,params in [('UPDATE inventory_costreturnallocation SET value=0 WHERE false',None),('DELETE FROM inventory_costreturnallocation WHERE false',None),('TRUNCATE inventory_costreturnallocation',None),('UPDATE finance_journalentry SET cost_return_id=NULL WHERE false',None)]:
                    with self.assertRaises(ProgrammingError),transaction.atomic(),connection.cursor() as c:
                        c.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)));c.execute(query,params)
                with self.assertRaises(IntegrityError),transaction.atomic():CostReturnAllocation.objects.filter(return_line__document=document).update(value=0)
                with self.assertRaises(IntegrityError),transaction.atomic():CostValueEvent.objects.filter(sale_return=document).update(return_snapshot={})
                self.assertEqual(before,self.states())
                with transaction.atomic(),connection.cursor() as c:
                    c.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)));self.reverse(document)
                    self.assertTrue(self.core.detail(epoch)['ledger_match'])

    def test_archived_retired_source_with_readonly_role_denied_current_stock_catalog(self):
        from django.utils import timezone
        with tenant_context(self.f.a):
            opening,epoch=self.core.review.book();delivery=self.core.post();document=self.post(delivery);self.reverse(document);self.core.reverse(delivery)
            reverse_opening(self.f.owner.pk,branch_id=self.f.branch.pk,opening_id=opening.pk,effective_on=timezone.localdate(),operation_key=uuid.uuid4(),reason='Synthetic retirement after exact corrections')
            self.sale.c.shift_action('submit_count','215')
            before_replay=self.states();self.assertEqual(self.post(delivery,operation_key=document.operation_key).pk,document.pk);self.assertEqual(before_replay,self.states())
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
            for grant in RoleAssignment.objects.filter(user=self.f.cashier,active=True,role_id__in=['cashier','branch_manager']):revoke_role(self.f.owner.pk,assignment_id=grant.pk)
            self.assertFalse(allowed(self.f.cashier.pk,'stock.read',[self.f.branch.pk]));before=self.states()
            with self.role(readonly=True) as role,transaction.atomic(),connection.cursor() as c:
                c.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                from inventory.cost_book import epoch_detail
                result=epoch_detail(self.f.cashier.pk,branch_id=self.f.branch.pk,epoch_id=epoch.pk)
                self.assertTrue(result['source_match'] and result['pool_match'] and result['ledger_match']);self.assertFalse(result['active'])
            self.assertEqual(before,self.states())
            with self.assertRaises(IntegrityError),transaction.atomic():CostReturnAllocation.objects.filter(return_line__document=document).update(value=0)

    def test_reserve_actual_correction_slots_at_last_physical_version(self):
        from django.utils import timezone
        with tenant_context(self.f.a):
            StockBalance.objects.filter(branch=self.f.branch,variant=self.f.variant).update(version=2147483643)
            opening,epoch=self.core.review.book();delivery=self.core.post();document=self.post(delivery);before=self.states()
            with self.assertRaises(IntegrityError):_reserve_valued_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,quantity=1,operation_key=uuid.uuid4(),reason='Denied consuming saved correction capacity')
            self.assertEqual(before,self.states());self.reverse(document);self.core.reverse(delivery)
            self.assertEqual(StockBalance.objects.get(branch=self.f.branch,variant=self.f.variant).version,2147483647)
            reverse_opening(self.f.owner.pk,branch_id=self.f.branch.pk,opening_id=opening.pk,effective_on=timezone.localdate(),operation_key=uuid.uuid4(),reason='Synthetic final-version retirement')
            self.assertTrue(self.core.detail(epoch)['ledger_match'])

    def test_no_return_inverse_headroom_rejects_without_partial_effect(self):
        with tenant_context(self.f.a):
            StockBalance.objects.filter(branch=self.f.branch,variant=self.f.variant).update(version=2147483644)
            self.core.review.book();delivery=self.core.post();before=self.states()
            with self.assertRaises(IntegrityError):self.post(delivery)
            self.assertEqual(before,self.states())

    def test_other_delivery_preserves_outstanding_return_inverse_headroom(self):
        with tenant_context(self.f.a):
            old=self.sale.invoice;self.sale.pay();self.sale.source([self.sale.row()])
            StockBalance.objects.filter(branch=self.f.branch,variant=self.f.variant).update(version=2147483642)
            self.core.review.book();delivery=self.core.post();self.post(delivery);before=self.states()
            with self.assertRaises(IntegrityError):self.core.post(invoice_id=old.pk)
            self.assertEqual(before,self.states())

    def test_lossy_source_or_financial_downgrade_refuses_before_guard_removal(self):
        with tenant_context(self.f.a):
            self.core.review.book();delivery=self.core.post();document=self.post(delivery);before=self.states()
            for target in [('inventory','0022_return_cost_storage'),('finance','0015_delivery_cost_source')]:
                try:
                    with self.assertRaisesMessage(RuntimeError,'Refuse lossy'):MigrationExecutor(connection).migrate([target])
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT count(*) FROM django_migrations WHERE app='inventory' AND name='0023_atomic_return_cost'")
                        self.assertEqual(cursor.fetchone()[0],1)
                finally:
                    executor=MigrationExecutor(connection);executor.migrate(executor.loader.graph.leaf_nodes())
                self.assertEqual(before,self.states())
            self.reverse(document)

    def test_actual_lot_serial_expiry_and_inactive_variant_correction(self):
        from datetime import timedelta
        from django.utils import timezone
        from catalog.services import create_product,create_variant,update_variant
        from catalog_tests.test_catalog import CONTACT
        from inventory.receiving import receive_stock
        from inventory.models import StockLot
        with tenant_context(self.f.a):
            variants=[];positions=[]
            for kind,specs in [('contact_lens',CONTACT),('device',{'specification':'RETURN-SERIAL'})]:
                product=create_product(self.f.owner.pk,code_value='VALUE-RETURN-'+kind,name='Synthetic return '+kind,kind=kind)
                variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='VALUE-RETURN-'+kind,unit='box' if kind=='contact_lens' else 'piece',base_price='999',specifications=specs)
                self.f.revision(variant_id=variant.pk)
                identity=dict(lot_code='VALUE-RETURN-LOT',expires_on=timezone.localdate()+timedelta(days=1)) if kind=='contact_lens' else dict(serial='VALUE-RETURN-SERIAL')
                receipt=receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=variant.pk,quantity=1,operation_key=uuid.uuid4(),reason='Synthetic tracked return',**identity)
                variants.append(variant);positions.append(receipt.movements.get().position)
            self.sale.source([self.sale.row(v.sku) for v in variants],positions=[p.pk for p in positions]);_,epoch=self.core.review.book()
            delivery=self.core.post(lines=[dict(position=1,quantity=1),dict(position=2,quantity=1)])
            lot=StockLot.objects.get(pk=positions[0].lot_id);original=lot.expires_on
            StockLot.objects.filter(pk=lot.pk).update(expires_on=timezone.localdate()-timedelta(days=1));before=self.states()
            with self.assertRaises(IntegrityError):self.post(delivery)
            self.assertEqual(before,self.states());StockLot.objects.filter(pk=lot.pk).update(expires_on=original)
            contact=self.post(delivery);serial=self.post(delivery,lines=[dict(position=2,quantity=1)])
            self.assertEqual(contact.lines.get().movement.position_id,positions[0].pk);self.assertEqual(serial.lines.get().movement.position_id,positions[1].pk)
            update_variant(self.f.owner.pk,variant_id=variants[0].pk,expected_version=1,base_price='998',active=False)
            self.reverse(serial);self.reverse(contact)
            for position in positions:position.refresh_from_db();self.assertEqual(position.on_hand,0)
            self.assertTrue(self.core.detail(epoch)['source_match'] and self.core.detail(epoch)['ledger_match'])

    def test_closed_period_live_cost_accounts_and_saved_account_correction(self):
        with tenant_context(self.f.a):
            _,epoch=self.core.review.book();delivery=self.core.post();period=AccountingPeriod.objects.get()
            change_period(self.f.owner.pk,period_id=period.pk,action='close',expected_version=period.version,operation_key=uuid.uuid4(),reason='Synthetic close')
            before=self.states()
            with self.assertRaises(ValidationError):self.post(delivery)
            self.assertEqual(before,self.states());period.refresh_from_db()
            change_period(self.f.owner.pk,period_id=period.pk,action='reopen',expected_version=period.version,operation_key=uuid.uuid4(),reason='Synthetic reopen')
            account=self.core.review.accounts['cogs']
            change_account(self.f.owner.pk,account_id=account.pk,action='disable',expected_version=account.version,operation_key=uuid.uuid4(),reason='Synthetic deactivate')
            before=self.states()
            with self.assertRaises(ValidationError):self.post(delivery)
            self.assertEqual(before,self.states());account.refresh_from_db()
            change_account(self.f.owner.pk,account_id=account.pk,action='activate',expected_version=account.version,operation_key=uuid.uuid4(),reason='Synthetic activate')
            document=self.post(delivery);account.refresh_from_db()
            change_account(self.f.owner.pk,account_id=account.pk,action='rename',expected_version=account.version,name='Synthetic changed COGS label',operation_key=uuid.uuid4(),reason='Synthetic rename')
            correction=self.reverse(document)
            self.assertEqual(correction.cost_event.return_posted_entry.reverses_id,document.cost_event.return_posted_entry.pk)
            self.assertTrue(self.core.detail(epoch)['ledger_match'])

    def test_original_payment_custody_and_optimistic_version_denied_without_effects(self):
        with tenant_context(self.f.a):
            self.core.review.book();delivery=self.core.post();before=self.states()
            with self.assertRaises(ValidationError):self.post(delivery,actor=self.f.owner.pk)
            with self.assertRaises(ValidationError):self.post(delivery,expected_version=1)
            self.assertEqual(before,self.states())
            self.sale.c.refund(CashPayment.objects.get(invoice=self.sale.invoice));before=self.states()
            with self.assertRaises(ValidationError):self.post(delivery)
            self.assertEqual(before,self.states())

    def test_consumed_restored_cost_requires_source_settlement_before_correction(self):
        with tenant_context(self.f.a):
            old=self.sale.invoice;self.sale.pay();self.sale.source([self.sale.row()]);_,epoch=self.core.review.book()
            delivery=self.core.post();document=self.post(delivery);other=self.core.post(invoice_id=old.pk)
            pool=epoch.pools.get();self.assertEqual((pool.quantity,pool.value),(1,Decimal('8.51')))
            before=self.states()
            with self.assertRaises(ValidationError):self.reverse(document)
            self.assertEqual(before,self.states());self.core.reverse(other);self.reverse(document)
            self.assertTrue(self.core.detail(epoch)['source_match'] and self.core.detail(epoch)['ledger_match'])

    def test_actual_financial_stock_cycle_ignores_low_external_decimal_precision(self):
        from decimal import localcontext
        with tenant_context(self.f.a):
            _,epoch=self.core.review.book();delivery=self.core.post()
            with localcontext() as context:
                context.prec=2
                document=self.post(delivery);correction=self.reverse(document)
                self.assertEqual(context.prec,2)
            self.assertEqual(document.cost_event.return_posted_entry.total_debit,Decimal('8.52'))
            self.assertEqual(correction.cost_event.return_posted_entry.total_debit,Decimal('8.52'))
            self.assertTrue(self.core.detail(epoch)['ledger_match'])

    def test_ledger_ui_hides_generic_return_cost_reverse_and_cashier_costs(self):
        from django.urls import reverse
        with tenant_context(self.f.a):
            self.core.review.book();delivery=self.core.post();document=self.post(delivery);entry=document.cost_event.return_posted_entry
        self.f.login();response=self.f.get(reverse('journal-entry',args=[entry.pk]))
        self.assertEqual(response.status_code,200);self.assertFalse(response.context['can_reverse'])
        self.assertContains(response,'قيد تكلفة مرتجع');self.assertNotContains(response,reverse('journal-reverse',args=[entry.pk]))
        self.assertEqual(self.f.post(reverse('journal-reverse',args=[entry.pk]),dict(operation_key=uuid.uuid4(),entry_date=entry.entry_date,reason='Denied')).status_code,403)
        self.f.login('cashier');self.assertEqual(self.f.get(reverse('journal-entry',args=[entry.pk])).status_code,403)
