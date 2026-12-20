import uuid
from unittest.mock import patch
from psycopg import sql
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,transaction,IntegrityError
from django.db.migrations.executor import MigrationExecutor
from django.test.utils import CaptureQueriesContext
from django.test import TransactionTestCase,override_settings
from django_tenants.utils import tenant_context
from access.authorization import allowed
from access.services import revoke_branch_access
from directory.db_roles import grant_tenant_runtime
from finance.models import JournalEntry,JournalCounter
from inventory.models import CostValueEvent,CostPool,StockBalance,StockMovement
from inventory.reservation_coverage import _reserve_valued_stock,_release_valued_stock,_cancel_valued_stock
from inventory_tests import test_reservation_coverage as fixtures
from sales.models import SaleOrder,OrderHold,OrderEvent,TaxQuote
from sales.valued_orders import _act_on_valued_order


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ReservationWorkflowTests(TransactionTestCase):
    def setUp(self):
        self.core=fixtures.ReservationCoverageTests();self.core.client=self.client
        self.addCleanup(self.core.doCleanups);self.core.setUp();self.f=self.core.f
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def cancel(self,event,**changes):
        return _cancel_valued_stock(self.f.owner.pk,**(dict(reservation_id=event.reservation_id,expected_version=event.version,
            operation_key=uuid.uuid4(),reason='Synthetic cost cancellation')|changes))
    def action(self,order,action='confirm',actor=None,**changes):
        order.refresh_from_db()
        return _act_on_valued_order(actor or self.f.cashier.pk,**(dict(order_id=order.pk,action=action,expected_version=order.version,
            operation_key=uuid.uuid4(),reason='Synthetic owned '+action)|changes))
    def money(self):return (JournalEntry.objects.count(),list(JournalCounter.objects.values_list('next_number',flat=True)),StockMovement.objects.count())
    def states(self):
        return (self.core.states(),list(SaleOrder.objects.order_by('id').values_list('id','state','version','current_revision_id','confirmed_quote_id')),
            list(OrderHold.objects.order_by('id').values_list('id','revision_id','position','reservation_id')),OrderEvent.objects.count(),TaxQuote.objects.count())

    def test_standalone_cancel_remaining_and_zero_held_preserve_value_and_quantity(self):
        with tenant_context(self.f.a):
            _,epoch=self.core.book();before=self.money();hold=self.core.hold(quantity=2)
            part=self.core.release(hold,quantity=1);cancel=self.cancel(part)
            self.assertEqual((cancel.quantity,cancel.held_after,cancel.released_after),(1,0,2))
            self.assertTrue(cancel.reservation.cancelled and cancel.cost_event.sealed)
            other=self.core.hold();released=self.core.release(other);zero=self.cancel(released)
            self.assertEqual((zero.quantity,zero.held_after),(0,0));self.assertTrue(zero.reservation.cancelled)
            pool=epoch.pools.get();self.assertEqual((pool.quantity,pool.reserved),(2,0));self.assertEqual(self.money(),before)
            self.assertTrue(self.core.detail(epoch)['source_match'] and self.core.detail(epoch)['ledger_match'])

    def test_cashier_confirm_cancel_binds_real_parent_and_hold_without_stock_or_cost_grants(self):
        with tenant_context(self.f.a):
            order=self.f.save().order;_,epoch=self.core.book();before=self.money()
            self.assertFalse(allowed(self.f.cashier.pk,'stock.reserve',[self.f.branch.pk]));self.assertFalse(allowed(self.f.cashier.pk,'cost.read',[self.f.branch.pk]))
            confirmed=self.action(order);hold=OrderHold.objects.get(revision=order.current_revision)
            source=CostValueEvent.objects.get(order_event=confirmed)
            self.assertEqual(source.order_hold_id,hold.pk);self.assertEqual(source.reservation_event.reservation_id,hold.reservation_id)
            cancelled=self.action(order,'cancel');self.assertEqual(CostValueEvent.objects.get(order_event=cancelled).order_hold_id,hold.pk)
            self.assertEqual(self.money(),before);self.assertEqual(epoch.pools.get().reserved,0)
            data=self.core.detail(epoch);self.assertTrue(data['source_match'] and data['pool_match'] and data['ledger_match'])

    def test_multi_line_confirmation_and_cancellation_use_shared_pool_chain(self):
        with tenant_context(self.f.a):
            row=dict(sku=self.f.variant.sku,quantity=1,price_basis='gross',unit_amount='115',discount_kind='amount',discount_value='0')
            quote=self.f.quote(customer_id=self.f.customer.pk,lines=[row,row])
            order=self.f.save(quote_id=quote.pk,positions=[None,None]).order
            _,epoch=self.core.book();self.action(order);self.assertEqual(epoch.pools.get().reserved,2)
            self.action(order,'cancel');pool=epoch.pools.get()
            self.assertEqual((pool.quantity,pool.reserved,pool.version),(2,0,5));self.assertTrue(self.core.detail(epoch)['source_match'])

    def test_exact_replays_after_cancel_and_changed_intent_rejected_without_sources(self):
        with tenant_context(self.f.a):
            order=self.f.save().order;self.core.book();key=uuid.uuid4()
            first=self.action(order,operation_key=key);version=first.version-1
            before=self.states();self.assertEqual(self.action(order,operation_key=key,expected_version=version).pk,first.pk);self.assertEqual(self.states(),before)
            cancelled=self.action(order,'cancel');before=self.states()
            self.assertEqual(self.action(order,operation_key=key,expected_version=version).pk,first.pk);self.assertEqual(self.states(),before)
            with self.assertRaises(ValidationError):self.action(order,operation_key=key,expected_version=version,reason='Changed intent')
            self.assertEqual(cancelled.kind,'cancelled');self.assertEqual(self.states(),before)

    def test_current_scope_before_replay_and_other_company_is_not_authority(self):
        with tenant_context(self.f.a):
            order=self.f.save().order;self.core.book();key=uuid.uuid4();event=self.action(order,operation_key=key)
            revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk);before=self.states()
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):
                self.action(order,operation_key=key,expected_version=event.version-1)
            self.assertFalse(any('inventory_cost' in q['sql'].lower() for q in queries));self.assertEqual(self.states(),before)
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):_act_on_valued_order(self.f.cashier.pk,order_id=order.pk,action='confirm',expected_version=1,operation_key=key,reason='Other tenant')

    def test_draft_revision_binds_only_current_revision_and_stale_version_fails(self):
        with tenant_context(self.f.a):
            order=self.f.save().order;old=order.current_revision_id;self.core.book()
            row=dict(sku=self.f.variant.sku,quantity=2,price_basis='gross',unit_amount='115',discount_kind='amount',discount_value='0')
            quote=self.f.quote(customer_id=self.f.customer.pk,lines=[row])
            saved=self.f.save(order_id=order.pk,expected_version=1,quote_id=quote.pk,positions=[None]);order.refresh_from_db()
            before=self.states()
            with self.assertRaises(ValidationError):self.action(order,expected_version=1)
            self.assertEqual(self.states(),before);confirmed=self.action(order)
            source=CostValueEvent.objects.get(order_event=confirmed)
            self.assertNotEqual(source.order_hold.revision_id,old);self.assertEqual(source.order_hold.revision_id,saved.order.current_revision_id)
            self.assertEqual(source.reservation_event.quantity,2)

    def test_quote_change_and_stock_exhaustion_roll_back_all_owner_and_child_facts(self):
        from catalog.services import update_variant
        with tenant_context(self.f.a):
            order=self.f.save().order;self.core.book();self.core.hold(quantity=2);before=self.states()
            with self.assertRaises(ValidationError):self.action(order)
            self.assertEqual(self.states(),before)
            update_variant(self.f.owner.pk,variant_id=self.f.variant.pk,expected_version=1,base_price='999',active=False)
            before=self.states()
            with self.assertRaises(ValidationError):self.action(order)
            self.assertEqual(self.states(),before)

    def test_missing_parent_and_after_parent_seal_fault_rollback_everything(self):
        from sales import orders
        with tenant_context(self.f.a):
            order=self.f.save().order;self.core.book();before=self.states()
            def missing(actor,document,kind,request,event_id=None):return OrderEvent(id=event_id)
            with patch('sales.orders._event',side_effect=missing),self.assertRaises(IntegrityError):self.action(order)
            self.assertEqual(self.states(),before)
            real=orders._event;seen=[]
            def fail(actor,document,kind,request,event_id=None):
                result=real(actor,document,kind,request,event_id)
                with connection.cursor() as cursor:
                    cursor.execute('SET CONSTRAINTS inventory_order_source_complete IMMEDIATE')
                    cursor.execute('SET CONSTRAINTS inventory_order_source_complete DEFERRED')
                seen.append(CostValueEvent.objects.filter(order_event=result,sealed=True).count())
                raise RuntimeError('Synthetic after owner seal')
            with patch('sales.orders._event',side_effect=fail),self.assertRaises(RuntimeError):self.action(order)
            self.assertEqual(seen,[1]);self.assertEqual(self.states(),before);self.assertEqual(self.action(order).kind,'confirmed')

    def test_missing_or_forged_typed_owner_bindings_cannot_commit(self):
        from sales.valued_orders import _Coverage
        with tenant_context(self.f.a):
            order=self.f.save().order;self.core.book();before=self.states();real=_Coverage.context
            for changes in ({'before_version':999},{'order_id':str(uuid.uuid4())},{'hold_id':0}):
                def forged(obj,*args,**kwargs):return real(obj,*args,**kwargs)|changes
                with patch('sales.valued_orders._Coverage.context',new=forged),self.assertRaises(IntegrityError):self.action(order)
                self.assertEqual(self.states(),before)
            with patch('sales.valued_orders._Coverage.context',return_value=None),self.assertRaises(IntegrityError):self.action(order)
            self.assertEqual(self.states(),before)

    def test_parent_actor_cannot_differ_from_sealed_children(self):
        from sales import orders
        with tenant_context(self.f.a):
            order=self.f.save().order;self.core.book();before=self.states();real=orders._event
            def other_actor(actor,document,kind,request,event_id=None):return real(self.f.owner.pk,document,kind,request,event_id)
            with patch('sales.orders._event',side_effect=other_actor),self.assertRaises(IntegrityError):self.action(order)
            self.assertEqual(self.states(),before)

    def test_public_routes_and_standalone_cancel_cannot_take_sales_owned_holds(self):
        with tenant_context(self.f.a):
            order=self.f.save().order;self.core.book();before=self.states()
            with self.assertRaises(IntegrityError):self.f.action(order)
            self.assertEqual(self.states(),before);self.action(order);hold=OrderHold.objects.get(revision=order.current_revision)
            source=CostValueEvent.objects.get(order_hold=hold).reservation_event;before=self.states()
            with self.assertRaises(ValidationError):self.cancel(source)
            with self.assertRaises(IntegrityError):self.f.action(order,'cancel')
            self.assertEqual(self.states(),before)

    def test_invoiced_order_cancel_denied_by_service_and_native_owner_plan(self):
        from sales.documents import prepare_invoice_document
        from sales.invoices import post_invoice
        with tenant_context(self.f.a):
            self.f.mapping();order=self.f.save().order;self.core.book();self.action(order);order.refresh_from_db()
            document=prepare_invoice_document(self.f.cashier.pk,order_id=order.pk,expected_version=0,expected_order_version=order.version,
                kind='simplified',buyer={},operation_key=uuid.uuid4(),reason='Synthetic invoice ownership')
            with patch('sales.invoices._require_activation'):
                post_invoice(self.f.cashier.pk,order_id=order.pk,expected_version=order.version,document_revision_id=document.pk,
                    operation_key=uuid.uuid4(),reason='Synthetic real local invoice')
            before=self.states()
            with self.assertRaises(ValidationError):self.action(order,'cancel')
            self.assertEqual(self.states(),before)
            with patch('sales.models.Invoice.objects.filter') as source:
                source.return_value.exists.return_value=False
                with self.assertRaises(IntegrityError):self.action(order,'cancel')
            self.assertEqual(self.states(),before)

    def test_same_key_confirmation_and_competing_cancellation_consume_once(self):
        with tenant_context(self.f.a):
            order=self.f.save().order;_,epoch=self.core.book();key=uuid.uuid4();version=order.version
        def confirm():return _act_on_valued_order(self.f.cashier.pk,order_id=order.pk,action='confirm',expected_version=version,operation_key=key,reason='Same owner request')
        results=self.f.parallel([confirm,confirm]);self.assertIsNotNone(results[0]);self.assertEqual(results[0],results[1])
        def cancel():return _act_on_valued_order(self.f.cashier.pk,order_id=order.pk,action='cancel',expected_version=version+1,operation_key=uuid.uuid4(),reason='Competing owner cancel')
        results=self.f.parallel([cancel,cancel]);self.assertEqual(sum(x is not None for x in results),1)
        with tenant_context(self.f.a):
            self.assertEqual(CostValueEvent.objects.filter(order_event_id__isnull=False).count(),2);self.assertTrue(self.core.detail(epoch)['source_match'])

    def test_zero_held_cancel_last_physical_version_and_retirement(self):
        with tenant_context(self.f.a):
            StockBalance.objects.filter(branch=self.f.branch,variant=self.f.variant).update(version=2147483644)
            opening,epoch=self.core.book();hold=self.core.hold();released=self.core.release(hold);self.cancel(released)
            self.assertEqual(StockBalance.objects.get(branch=self.f.branch,variant=self.f.variant).version,2147483647)
            self.core.core.core.reverse(opening);self.assertTrue(self.core.detail(epoch)['ledger_match'])

    def test_protected_owner_links_quotes_and_events_after_retirement(self):
        with tenant_context(self.f.a):
            order=self.f.save().order;opening,epoch=self.core.book();event=self.action(order);self.action(order,'cancel')
            self.core.core.core.reverse(opening);source=CostValueEvent.objects.get(order_event=event)
            for mutation in (lambda:OrderEvent.objects.filter(pk=event.pk).update(reason='Changed'),
                lambda:OrderHold.objects.filter(pk=source.order_hold_id).update(position=2),
                lambda:order.revisions.filter(pk=order.current_revision_id).update(positions=[]),
                lambda:TaxQuote.objects.filter(pk=order.current_revision.quote_id).update(payload={}),
                lambda:TaxQuote.objects.filter(pk=source.reservation_snapshot['owner']['confirmed_quote_id']).update(payload={})):
                with self.assertRaises(IntegrityError),transaction.atomic():mutation()
            self.assertTrue(self.core.detail(epoch)['source_match'])

    def test_restricted_runtime_and_archive_denied_current_stock_catalog(self):
        with tenant_context(self.f.a):
            order=self.f.save().order;opening,epoch=self.core.book();role='qa_workflow_'+uuid.uuid4().hex[:9]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)));grant_tenant_runtime(cursor,self.f.a.schema_name,role)
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    self.action(order);self.action(order,'cancel');self.core.core.core.reverse(opening)
                with connection.cursor() as cursor:
                    for table in ('inventory_stockbalance','inventory_stockposition','inventory_stockreservation','catalog_variant','catalog_product'):
                        cursor.execute(sql.SQL('REVOKE SELECT ON {} FROM {}').format(sql.Identifier(table),sql.Identifier(role)))
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    data=self.core.detail(epoch);self.assertTrue(data['source_match'] and data['pool_match'] and data['ledger_match'])
                    self.assertFalse(any('customer' in str(e.keys()) for e in data['events']))
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)));cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_actual_history_refuses_lossy_downgrade_before_guard_removal(self):
        with tenant_context(self.f.a):
            order=self.f.save().order;self.core.book();self.action(order);before=self.states()
            with self.assertRaisesMessage(RuntimeError,'Refuse lossy'):MigrationExecutor(connection).migrate([('inventory','0020_reservation_coverage')])
            self.assertEqual(self.states(),before);self.assertEqual(self.action(order,'cancel').kind,'cancelled')

    def test_service_only_order_has_no_fabricated_stock_source(self):
        from catalog.services import create_product,create_variant
        with tenant_context(self.f.a):
            product=create_product(self.f.owner.pk,code_value='WORKFLOW-SERVICE',name='Synthetic fitting',kind='service')
            variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='WORKFLOW-SERVICE',unit='service',base_price='115',specifications={'description':'Synthetic fitting'})
            self.f.revision(variant_id=variant.pk)
            row=dict(sku=variant.sku,quantity=1,price_basis='gross',unit_amount='115',discount_kind='amount',discount_value='0')
            quote=self.f.quote(customer_id=self.f.customer.pk,lines=[row]);order=self.f.save(quote_id=quote.pk,positions=[None]).order
            self.core.book();before=self.money();self.action(order);self.action(order,'cancel')
            self.assertFalse(OrderHold.objects.exists());self.assertFalse(CostValueEvent.objects.filter(order_event_id__isnull=False).exists())
            self.assertEqual(self.money(),before)

    def test_tracked_order_cancel_preserves_selected_identity_when_variant_inactive(self):
        from datetime import timedelta
        from django.utils import timezone
        from catalog.services import create_product,create_variant,update_variant
        from catalog_tests.test_catalog import CONTACT
        from inventory.receiving import receive_stock
        from inventory.models import StockPosition
        with tenant_context(self.f.a):
            product=create_product(self.f.owner.pk,code_value='OWNED-CONTACT',name='Synthetic owned contact',kind='contact_lens')
            variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='OWNED-CONTACT',unit='box',base_price='115',specifications=CONTACT)
            receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=variant.pk,quantity=1,lot_code='OWNED-LOT',
                expires_on=timezone.localdate()+timedelta(days=1),operation_key=uuid.uuid4(),reason='Synthetic tracked ownership')
            position=StockPosition.objects.get(variant=variant);self.f.revision(variant_id=variant.pk)
            row=dict(sku=variant.sku,quantity=1,price_basis='gross',unit_amount='115',discount_kind='amount',discount_value='0')
            quote=self.f.quote(customer_id=self.f.customer.pk,lines=[row]);order=self.f.save(quote_id=quote.pk,positions=[position.pk]).order
            _,epoch=self.core.book();before=self.money();self.action(order)
            source=CostValueEvent.objects.get(order_event__order=order)
            self.assertEqual(source.reservation_snapshot['position']['id'],str(position.pk))
            update_variant(self.f.owner.pk,variant_id=variant.pk,expected_version=1,base_price='998',active=False)
            self.action(order,'cancel');position.refresh_from_db()
            self.assertEqual((position.on_hand,position.reserved),(1,0));self.assertEqual(self.money(),before)
            self.assertTrue(self.core.detail(epoch)['source_match'])
