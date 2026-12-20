import uuid
from decimal import Decimal
from datetime import timedelta
from django.test import TransactionTestCase,override_settings
from django.db import connection
from django.core.exceptions import ValidationError
from django_tenants.utils import tenant_context
from wholesale.returns import post_return
from wholesale.positions import invoice_position,returned_quantities
from wholesale.models import TradeReturn,TradeDelivery
from wholesale.invoices import credit_status
from inventory.models import CostPool
from inventory.cost_book import epoch_detail
from . import test_return_review as fixtures
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.db import connections,transaction,DatabaseError
from django.test import Client
from django.core.exceptions import PermissionDenied
from django.urls import reverse
from django.utils import timezone
from django.db.migrations.executor import MigrationExecutor
from access.services import create_member,assign_role,grant_branch_access,revoke_branch_access
from access.models import AuditEvent
from inventory.models import StockBalance,StockMovement,CostValueEvent,CostValueLine
from finance.models import JournalEntry,JournalLine,JournalCounter,JournalOperation
from wholesale.collections import record_collection,reverse_collection,review_collection
from wholesale.statements import invoice_statement
from wholesale.return_review import review_return


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TradeReturnTests(TransactionTestCase):
    def setUp(self):
        self.r=fixtures.ReturnReviewTests();self.r.client=self.client
        if self._testMethodName=='test_known_zero_money_cost_and_original_serial':
            self.d=fixtures.fixtures.DeliveryTests(methodName='test_zero_known_cost_and_serial_original_identity');self.d.client=self.client;self.addCleanup(self.d.doCleanups);self.d.setUp();self.f=self.d.f
            with tenant_context(self.f.a):
                self.delivery=self.d.send(quantity=2)
                from .test_collections import configure_sources
                configure_sources(self.f.owner.pk,self.f.branch.pk)
            self.r.f=self.f;self.r.d=self.d;self.r.t=self.d.t;self.r.delivery=self.delivery
        else:
            self.addCleanup(self.r.doCleanups);self.r.setUp();self.f=self.r.f;self.d=self.r.d;self.delivery=self.r.delivery
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def args(self,**changes):
        target=self.delivery if str(changes.get('delivery_id',self.delivery.pk))==str(self.delivery.pk) else TradeDelivery.objects.get(pk=changes['delivery_id'])
        lp,dp=returned_quantities(target)
        return dict(branch_id=self.f.branch.pk,customer_id=self.r.t.r.row.order.customer_id,delivery_id=self.delivery.pk,quantity=1,expected_line_before=lp,expected_delivery_before=dp,operation_key=uuid.uuid4(),reason='Synthetic actual commercial return')|changes
    def post(self,**changes):return post_return(self.f.owner.pk,**self.args(**changes))
    def inverse(self,row,**changes):return self.post(correction_id=row.pk,quantity=row.quantity,delivery_id=row.delivery_id,**changes)
    def state(self):return tuple(list(m.objects.order_by('pk').values()) for m in (TradeReturn,StockBalance,StockMovement,CostPool,CostValueEvent,CostValueLine,JournalEntry,JournalLine,JournalCounter,JournalOperation,AuditEvent))
    def test_actual_paid_partial_full_prefixes_credit_cost_and_saved_inverses(self):
        with tenant_context(self.f.a):
            self.r.paid('160.00');first=self.post()
            self.assertEqual((first.net,first.vat,first.credit,first.rounding,first.cost),(Decimal('86.95'),Decimal('13.04'),Decimal('100.00'),Decimal('.01'),Decimal('10.00')))
            position=invoice_position(self.d.invoice);self.assertEqual((position['outstanding'],position['customer_credit']),(0,60))
            self.assertEqual(Decimal(credit_status(self.r.t.r.row.order.customer_id,self.d.invoice.due_on+timedelta(days=1))['used']),0)
            second=self.post();self.assertEqual(second.rounding,Decimal('-.01'))
            self.assertEqual(invoice_position(self.d.invoice)['customer_credit'],160)
            pool=CostPool.objects.get(epoch=self.d.epoch,variant=self.d.variant);self.assertEqual((pool.quantity,pool.value),(5,50))
            book=epoch_detail(self.f.owner.pk,branch_id=self.f.branch.pk,epoch_id=self.d.epoch.pk)
            self.assertTrue(book['source_match']);self.assertTrue(book['pool_match']);self.assertTrue(book['ledger_match'])
            with self.assertRaises(ValidationError):self.inverse(first)
            with self.assertRaises(ValidationError):self.d.inverse(self.delivery)
            self.inverse(second);self.inverse(first)
            self.assertEqual(invoice_position(self.d.invoice)['outstanding'],40)
            self.assertTrue(credit_status(self.r.t.r.row.order.customer_id,self.d.invoice.due_on+timedelta(days=1))['overdue'])
            pool.refresh_from_db();self.assertEqual((pool.quantity,pool.value),(3,30));self.assertEqual(TradeReturn.objects.count(),4)

    def test_collection_correction_clamp_new_collection_bounds_and_actual_history(self):
        with tenant_context(self.f.a):
            payment=self.r.paid('160.00');first=self.post()
            reverse_collection(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=self.r.t.r.row.order.customer_id,receipt_id=payment.pk,operation_key=uuid.uuid4(),reason='Synthetic correct actual receipt with return credit')
            self.assertEqual(invoice_position(self.d.invoice)['outstanding'],100)
            proposal=review_return(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=self.r.t.r.row.order.customer_id,delivery_id=self.delivery.pk,quantity=1)
            self.assertEqual((proposal['values']['outstanding_before'],proposal['values']['outstanding_after']),( '100.00','0.00'))
            customer=self.r.t.r.row.order.customer_id
            record_collection(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=customer,invoice_id=self.d.invoice.pk,source_kind='bank',proposed_amount='50.00',expected_open='100.00',expected_source_version=1,reference='RETURN-NEW-COLLECT',reason='Synthetic actual collection after return',operation_key=uuid.uuid4())
            old_plan=review_collection(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=customer,invoice_id=self.d.invoice.pk,source_kind='bank')
            second=self.post();self.assertEqual(invoice_position(self.d.invoice)['customer_credit'],50)
            args=dict(branch_id=self.f.branch.pk,customer_id=customer,invoice_id=self.d.invoice.pk,source_kind='bank',proposed_amount='1.00',expected_open='50.00',expected_source_version=1,reference='NATIVE-COLLECTION-CAP',reason='Synthetic denied collection cap',operation_key=uuid.uuid4())
            with self.assertRaises(ValidationError):record_collection(self.f.owner.pk,**args)
            with self.assertRaises(DatabaseError),patch('wholesale.collections.review_collection',return_value=old_plan):record_collection(self.f.owner.pk,**args)
            statement=invoice_statement(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=customer)
            self.assertEqual(statement['summary']['outstanding'],0);self.assertEqual(statement['return_summary'],dict(returned=200,customer_credit=50))
            before=self.state()
            with self.assertRaises(DatabaseError),patch('wholesale.positions.active_returns',return_value=TradeReturn.objects.none()):self.d.inverse(self.delivery)
            self.assertEqual(before,self.state())

    def test_native_rollback_runtime_replay_scope_late_write_generic_inverse_and_loss(self):
        with tenant_context(self.f.a):
            before=self.state()
            with self.assertRaises(DatabaseError),patch('wholesale.returns.audit',return_value=None):self.post()
            self.assertEqual(before,self.state())
            from finance import journals
            publish=journals._publish
            def wrong(*a,**kw):kw['rows'][0]['credit']+=Decimal('.01');return publish(*a,**kw)
            with self.assertRaises(DatabaseError),patch('finance.journals._publish',side_effect=wrong):self.post()
            self.assertEqual(before,self.state())
            actor=create_member(self.f.owner.pk,username='return-posting',password='Synthetic-Return-2026!');assign_role(self.f.owner.pk,user_id=actor.pk,role_code='accountant');grant_branch_access(self.f.owner.pk,user_id=actor.pk,branch_id=self.f.branch.pk)
            with self.assertRaises(PermissionDenied):post_return(actor.pk,**self.args())
            assign_role(self.f.owner.pk,user_id=actor.pk,role_code='catalog_reader');assign_role(self.f.owner.pk,user_id=actor.pk,role_code='inventory_clerk',branch_id=self.f.branch.pk)
            args=self.args()
            with self.r.t.r.c.t.t.role():row=post_return(actor.pk,**args)
            before=self.state();self.assertEqual(post_return(actor.pk,**args).pk,row.pk);self.assertEqual(before,self.state())
            with self.assertRaises(ValidationError):post_return(actor.pk,**(args|dict(reason='Changed immutable intent')))
            revoke_branch_access(self.f.owner.pk,user_id=actor.pk,branch_id=self.f.branch.pk)
            with self.assertRaises(PermissionDenied):post_return(actor.pk,**args)
            with self.assertRaises(PermissionDenied):post_return(self.f.cashier.pk,**args)
            before=self.state()
            with self.assertRaises(DatabaseError),transaction.atomic():TradeReturn.objects.filter(pk=row.pk).update(quantity=row.quantity)
            from django.db.models import F
            with transaction.atomic():
                live=self.post()
                with self.assertRaises(DatabaseError),transaction.atomic():StockBalance.objects.filter(pk=live.snapshot['stock']['id']).update(on_hand=F('on_hand')+1)
            with self.assertRaises(DatabaseError),patch('wholesale.returns.returned_quantities',return_value=(0,0)):self.post(expected_line_before=0,expected_delivery_before=0)
            entry=row.posted_entry
            with self.assertRaises((ValidationError,DatabaseError)):journals.reverse_journal(self.f.owner.pk,entry_id=entry.pk,entry_date=timezone.localdate(),operation_key=uuid.uuid4(),reason='Denied generic return inverse')
            with self.assertRaises(DatabaseError),transaction.atomic():
                generic=journals._publish(self.f.owner.pk,branch_id=self.f.branch.pk,period=row.period,entry_date=timezone.localdate(),reference='NATIVE-RETURN-INVERSE',description='Native bypass',debit=entry.total_debit,credit=entry.total_credit,reverses=entry,
                    rows=[dict(account_id=l.account_id,debit=l.credit,credit=l.debit,account_snapshot=l.account_snapshot,description='') for l in entry.lines.order_by('position')])
                JournalOperation.objects.create(entry=generic,kind='journal_reversed',operation_key=uuid.uuid4(),payload_digest='a'*64,reason='Native bypass',created_by=self.f.owner);journals._check_balance()
            try:
                with self.assertRaises(RuntimeError):MigrationExecutor(connection).migrate([('wholesale','0009_tradereturn')])
            finally:MigrationExecutor(connection).migrate([('wholesale','0012_atomic_trade_refunds')])
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):self.post()
        self.f.login();client=Client(enforce_csrf_checks=True);client.cookies=self.f.client.cookies.copy()
        read=reverse('trade-return',args=[self.f.branch.pk,self.r.t.r.row.order.customer_id,live.pk]);self.assertEqual(client.get(read,HTTP_HOST='a.r05.test').status_code,200)
        url=reverse('trade-return-reverse',args=[self.f.branch.pk,self.r.t.r.row.order.customer_id,live.pk])
        body=dict(quantity=1,expected_line_before=2,expected_delivery_before=2,operation_key=str(uuid.uuid4()),reason='Synthetic HTTP saved return inverse',credit='99999',invoice_id=str(uuid.uuid4()))
        self.assertEqual(client.post(url,body,HTTP_HOST='a.r05.test').status_code,403);body['csrfmiddlewaretoken']=client.cookies['csrftoken'].value
        self.assertEqual(client.post(url,body,HTTP_HOST='a.r05.test').status_code,302)

    def test_independent_same_key_competing_quantity_and_delivery_inverse(self):
        def parallel(callback):
            barrier=Barrier(2)
            def work(i):
                connections.close_all()
                try:
                    with tenant_context(self.f.a):
                        barrier.wait(timeout=15)
                        try:return callback(i)
                        except ValidationError:return 'refused'
                finally:connections.close_all()
            with ThreadPoolExecutor(max_workers=2) as p:return list(p.map(work,range(2)))
        with tenant_context(self.f.a):args=self.args()
        results=parallel(lambda i:str(post_return(self.f.owner.pk,**args).pk));self.assertEqual(results[0],results[1])
        args=args|dict(expected_line_before=1,expected_delivery_before=1)
        results=parallel(lambda i:str(post_return(self.f.owner.pk,**(args|dict(operation_key=uuid.uuid4()))).pk));self.assertEqual(results.count('refused'),1)
        with tenant_context(self.f.a):
            for row in TradeReturn.objects.filter(reverses__isnull=True).order_by('-line_before'):self.inverse(row)
        with tenant_context(self.f.a):args=self.args()
        results=parallel(lambda i:str(post_return(self.f.owner.pk,**args).pk) if i==0 else str(self.d.inverse(self.delivery).pk));self.assertEqual(results.count('refused'),1)

    def test_multiple_invoice_lines_review_and_native_vat_allocation(self):
        with tenant_context(self.f.a):
            self.d.inverse(self.delivery)
            draft=self.r.t.r.c.draft(lines=[dict(sku='DRAFT-SKU',quantity=2,discount_kind='amount',discount_value='10')]*2)
            self.r.t.r.c.reserve(draft);invoice=self.r.t.post(order_id=draft.order_id)
            one=self.d.send(invoice_id=invoice.pk,quantity=2);two=self.d.send(invoice_id=invoice.pk,line_position=2,quantity=2)
            first=self.post(delivery_id=one.pk)
            review=review_return(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=self.r.t.r.row.order.customer_id,delivery_id=two.pk,quantity=1)
            self.assertEqual(Decimal(review['values']['outstanding_before']),invoice.payable-first.credit)
            second=self.post(delivery_id=two.pk)
            self.assertEqual((second.net,second.vat,second.credit,second.rounding),tuple(Decimal(review['values']['amounts'][key]) for key in ('net','vat','credit','rounding')))
            self.assertEqual(invoice_position(invoice)['outstanding'],invoice.payable-first.credit-second.credit)
            self.inverse(first);self.inverse(second)

    def test_known_zero_money_cost_and_original_serial(self):
        with tenant_context(self.f.a):
            zero_cost=self.post();self.assertEqual(zero_cost.cost,0);self.inverse(zero_cost)
            draft=self.r.t.r.c.draft(lines=[dict(sku='DRAFT-SKU',quantity=1,discount_kind='percent',discount_value='100'),dict(sku='TD-SERIAL',quantity=1,discount_kind='amount',discount_value='0')],document_discount_value='0')
            self.r.t.r.c.reserve(draft);invoice=self.r.t.post(order_id=draft.order_id);free=self.d.send(invoice_id=invoice.pk,quantity=1,expected_remaining=1)
            before=JournalEntry.objects.count();row=self.post(delivery_id=free.pk)
            self.assertEqual((row.credit,row.cost),(0,0));self.assertEqual(JournalEntry.objects.count(),before)
            self.inverse(row);self.assertEqual(JournalEntry.objects.count(),before)
            from inventory.models import StockPosition
            serial_invoice=self.r.t.r.c.draft(lines=[dict(sku='TD-SERIAL',quantity=1,discount_kind='amount',discount_value='0')],document_discount_value='0')
            self.r.t.r.c.reserve(serial_invoice);serial_invoice=self.r.t.post(order_id=serial_invoice.order_id)
            position=StockPosition.objects.get(variant=self.d.serial)
            dispatch=self.d.send(invoice_id=serial_invoice.pk,quantity=1,expected_remaining=1,position_id=position.pk)
            returned=self.post(delivery_id=dispatch.pk);position.refresh_from_db();self.assertEqual(position.on_hand,1);self.assertEqual(returned.cost,50)
            self.inverse(returned);position.refresh_from_db();self.assertEqual(position.on_hand,0)
            book=epoch_detail(self.f.owner.pk,branch_id=self.f.branch.pk,epoch_id=self.d.epoch.pk)
            self.assertTrue(book['source_match']);self.assertTrue(book['pool_match']);self.assertTrue(book['ledger_match'])
