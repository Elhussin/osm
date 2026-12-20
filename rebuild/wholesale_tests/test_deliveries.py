import uuid
from decimal import Decimal
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.test import TransactionTestCase,override_settings,Client
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,connections,transaction,DatabaseError
from django.db.migrations.executor import MigrationExecutor
from django.urls import reverse
from django_tenants.utils import tenant_context
from django.utils import timezone
from access.services import create_member,assign_role,grant_branch_access,revoke_branch_access
from access.models import AuditEvent
from finance.setup_services import create_account
from finance.models import JournalEntry,JournalCounter
from inventory.receiving import receive_stock
from inventory.cost_setup import revise_cost_setup
from inventory.opening_review import opening_snapshot
from inventory.opening_posting import post_opening
from inventory.cost_book import seed_epoch
from inventory.models import CostPool,CostValueEvent,StockBalance,StockPosition,ReservationEvent
from inventory.reservations import change_reservation
from wholesale.deliveries import deliver,reverse_delivery,delivered_quantity
from wholesale.models import TradeDelivery
from wholesale.invoices import credit_status
from . import test_invoices as fixtures


def configure_book(owner,branch,variant,*,zero=False):
    receive_stock(owner,branch_id=branch,variant_id=variant,quantity=5,operation_key=uuid.uuid4(),reason='Synthetic commercial delivery stock')
    codes={}
    for role,kind,side in (('inventory_asset','asset','debit'),('supplier_payable','liability','credit'),('cogs','expense','debit'),('opening_offset','equity','credit'),('rounding','expense','debit')):
        codes[role]=create_account(owner,code='TD-'+role.upper().replace('_','-'),name='Synthetic trade '+role,kind=kind,normal_side=side,is_group=False,operation_key=uuid.uuid4(),reason='Synthetic trade cost setup').account.code
    revise_cost_setup(owner,branch_id=branch,expected_version=0,effective_on=timezone.localdate(),state='configured',account_codes=codes|{'input_vat':None},operation_key=uuid.uuid4(),reason='Synthetic commercial cost setup')
    snap=opening_snapshot(owner,branch_id=branch,effective_on=timezone.localdate())
    opening=post_opening(owner,branch_id=branch,effective_on=timezone.localdate(),snapshot=snap,
        values=[dict(variant_id=r['variant_id'],value='0.00' if zero and r['variant_id']==str(variant) else '50.00',zero_reason='Synthetic explicitly free stock' if zero and r['variant_id']==str(variant) else '') for r in snap['lines']],
        operation_key=uuid.uuid4(),reason='Synthetic trade opening')
    return seed_epoch(owner,branch_id=branch,opening_id=opening.pk,operation_key=uuid.uuid4(),reason='Synthetic trade cost book')


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class DeliveryTests(TransactionTestCase):
    def setUp(self):
        self.t=fixtures.TradeInvoiceTests();self.t.client=self.client;self.addCleanup(self.t.doCleanups);self.t.setUp();self.f=self.t.f
        with tenant_context(self.f.a):
            self.invoice=self.t.post();self.variant=self.t.r.c.t.variant
            if self._testMethodName=='test_zero_known_cost_and_serial_original_identity':
                from catalog.services import create_product,create_variant
                product=create_product(self.f.owner.pk,code_value='TD-SERIAL',name='Synthetic delivery device',kind='device')
                self.serial=create_variant(self.f.owner.pk,product_id=product.pk,sku='TD-SERIAL',unit='piece',base_price='100',specifications={'specification':'Synthetic'})
                self.t.r.c.t.tax(variant_id=self.serial.pk)
                receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.serial.pk,quantity=1,serial='SYNTHETIC-DELIVERY-SERIAL',operation_key=uuid.uuid4(),reason='Synthetic tracked commercial stock')
            self.epoch=configure_book(self.f.owner.pk,self.f.branch.pk,self.variant.pk,zero=self._testMethodName=='test_zero_known_cost_and_serial_original_identity')
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def args(self,**changes):return dict(branch_id=self.f.branch.pk,customer_id=self.t.r.row.order.customer_id,invoice_id=self.invoice.pk,line_position=1,quantity=1,expected_remaining=2,operation_key=uuid.uuid4(),reason='Synthetic actual trade delivery')|changes
    def send(self,**changes):return deliver(self.f.owner.pk,**self.args(**changes))
    def inverse(self,row,**changes):return reverse_delivery(self.f.owner.pk,**(dict(branch_id=self.f.branch.pk,customer_id=self.t.r.row.order.customer_id,delivery_id=row.pk,operation_key=uuid.uuid4(),reason='Synthetic saved trade delivery inverse')|changes))
    def state(self):return tuple(list(m.objects.order_by('pk').values()) for m in (TradeDelivery,CostValueEvent,CostPool,StockBalance,ReservationEvent,JournalEntry,JournalCounter,AuditEvent))

    def test_actual_partial_full_saved_cost_inverse_and_invoice_fence(self):
        with tenant_context(self.f.a):
            first=self.send();last=self.send(expected_remaining=1)
            pool=CostPool.objects.get(epoch=self.epoch,variant=self.variant)
            self.assertEqual((pool.quantity,pool.value),(3,Decimal('30.00')));self.assertEqual(first.total_cost,10)
            self.assertEqual(delivered_quantity(self.invoice.pk,1),2);self.assertEqual(Decimal(credit_status(self.t.r.row.order.customer_id,timezone.localdate())['used']),200)
            with self.assertRaises(ValidationError):self.t.inverse(self.invoice)
            with self.assertRaises(DatabaseError),patch('wholesale.deliveries.TradeDelivery.objects.filter') as mocked:
                # Service check bypass independently exercises the native invoice fence.
                mocked.return_value.exists.return_value=False;self.t.inverse(self.invoice)
            corrected=self.inverse(last);self.inverse(first)
            self.assertEqual(corrected.snapshot,last.snapshot);self.assertEqual(corrected.stock_event.cost_event.reverses_id,last.stock_event.cost_event.pk)
            pool.refresh_from_db();self.assertEqual((pool.quantity,pool.value),(5,Decimal('50.00')))
            self.t.inverse(self.invoice);self.assertEqual(TradeDelivery.objects.count(),4)

    def test_permissions_runtime_http_rollback_generic_inverse_and_retained_loss(self):
        with tenant_context(self.f.a):
            actor=create_member(self.f.owner.pk,username='trade-dispatch',password='Synthetic-Dispatch-2026!');assign_role(self.f.owner.pk,user_id=actor.pk,role_code='accountant');grant_branch_access(self.f.owner.pk,user_id=actor.pk,branch_id=self.f.branch.pk)
            with self.assertRaises(PermissionDenied):deliver(actor.pk,**self.args())
            assign_role(self.f.owner.pk,user_id=actor.pk,role_code='catalog_reader');assign_role(self.f.owner.pk,user_id=actor.pk,role_code='inventory_clerk',branch_id=self.f.branch.pk)
            before=self.state()
            with self.assertRaises(DatabaseError),patch('wholesale.deliveries.audit',return_value=None):self.send()
            self.assertEqual(self.state(),before)
            with self.assertRaises(DatabaseError),patch('wholesale.deliveries.Decimal',return_value=Decimal('1.00')):self.send()
            self.assertEqual(self.state(),before)
            with self.t.r.c.t.t.role():row=deliver(actor.pk,**self.args())
            args=self.args(expected_remaining=1);saved=deliver(actor.pk,**args)
            self.assertEqual(deliver(actor.pk,**args).pk,saved.pk)
            with self.assertRaises(ValidationError):deliver(actor.pk,**(args|dict(reason='Changed replay intent')))
            with self.assertRaises(ValidationError):self.send(quantity=3)
            with self.assertRaises(DatabaseError),patch('wholesale.deliveries.delivered_quantity',return_value=0):self.send()
            before=self.state()
            with self.assertRaises(DatabaseError):change_reservation(self.f.owner.pk,reservation_id=row.stock_event.reservation_id,kind='reverse_issue',expected_version=row.stock_event.reservation.version,issue_id=row.stock_event_id,operation_key=uuid.uuid4(),reason='Forbidden generic delivery reverse')
            self.assertEqual(self.state(),before)
            with self.assertRaises(DatabaseError),transaction.atomic():TradeDelivery.objects.filter(pk=row.pk).update(quantity=row.quantity)
            try:
                with self.assertRaises(RuntimeError):MigrationExecutor(connection).migrate([('wholesale','0007_atomic_trade_collections')])
            finally:MigrationExecutor(connection).migrate([('wholesale','0012_atomic_trade_refunds')])
            revoke_branch_access(self.f.owner.pk,user_id=actor.pk,branch_id=self.f.branch.pk)
            with self.assertRaises(PermissionDenied):deliver(actor.pk,**args)
            with self.assertRaises(PermissionDenied):deliver(self.f.cashier.pk,**args)
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):self.send()
        self.f.login();client=Client(enforce_csrf_checks=True);client.cookies=self.f.client.cookies.copy()
        url=reverse('trade-delivery-reverse',args=[self.f.branch.pk,self.t.r.row.order.customer_id,row.pk])
        read=reverse('trade-delivery',args=[self.f.branch.pk,self.t.r.row.order.customer_id,row.pk]);self.assertEqual(client.get(read,HTTP_HOST='a.r05.test').status_code,200)
        body=dict(operation_key=str(uuid.uuid4()),reason='Synthetic HTTP saved inverse',quantity='999',invoice_id=str(uuid.uuid4()))
        self.assertEqual(client.post(url,body,HTTP_HOST='a.r05.test').status_code,403);body['csrfmiddlewaretoken']=client.cookies['csrftoken'].value
        self.assertEqual(client.post(url,body,HTTP_HOST='a.r05.test').status_code,302)
        with tenant_context(self.f.a):
            self.inverse(saved)
            from inventory.reservations import reserve_stock
            from access.services import audit
            hold=reserve_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.variant.pk,quantity=1,operation_key=uuid.uuid4(),reason='Synthetic unrelated issue')
            event=change_reservation(self.f.owner.pk,reservation_id=hold.reservation_id,kind='issue',quantity=1,expected_version=hold.version,operation_key=uuid.uuid4(),reason='Synthetic unrelated issue')
            before=self.state()
            with self.assertRaises(DatabaseError),transaction.atomic():
                late=TradeDelivery.objects.create(invoice=self.invoice,branch=self.f.branch,line_position=1,variant=self.variant,stock_event=event,quantity=1,total_cost='10.00',snapshot=event.reservation.variant_snapshot,
                    delivered_on=timezone.localdate(),operation_key=uuid.uuid4(),payload_digest='a'*64,reason='Synthetic unrelated issue',created_by=self.f.owner)
                audit(self.f.owner.pk,'trade_delivery.recorded',late.pk)
                from wholesale.deliveries import _flush
                _flush()
            self.assertEqual(self.state(),before)
            change_reservation(self.f.owner.pk,reservation_id=hold.reservation_id,kind='reverse_issue',expected_version=event.reservation.version,issue_id=event.pk,operation_key=uuid.uuid4(),reason='Synthetic unlinked source inverse remains allowed')

    def test_independent_same_key_competing_quantity_and_invoice_correction(self):
        def parallel(callback):
            barrier=Barrier(2)
            def worker(i):
                connections.close_all()
                try:
                    with tenant_context(self.f.a):
                        barrier.wait(timeout=15)
                        try:return callback(i)
                        except ValidationError:return 'refused'
                finally:connections.close_all()
            with ThreadPoolExecutor(max_workers=2) as p:return list(p.map(worker,range(2)))
        args=self.args();result=parallel(lambda i:str(deliver(self.f.owner.pk,**args).pk));self.assertEqual(result[0],result[1])
        result=parallel(lambda i:str(self.send(expected_remaining=1).pk));self.assertEqual(result.count('refused'),1)
        with tenant_context(self.f.a):
            self.assertEqual(delivered_quantity(self.invoice.pk,1),2)
            for row in TradeDelivery.objects.filter(reverses__isnull=True):self.inverse(row)
        result=parallel(lambda i:str(self.send().pk) if i==0 else str(self.t.inverse(self.invoice).pk));self.assertEqual(result.count('refused'),1)

    def test_zero_known_cost_and_serial_original_identity(self):
        with tenant_context(self.f.a):
            count=JournalEntry.objects.count();zero=self.send();self.assertEqual(zero.total_cost,0);self.assertEqual(JournalEntry.objects.count(),count)
            self.inverse(zero);self.assertEqual(JournalEntry.objects.count(),count)
            row=self.t.r.c.draft(lines=[dict(sku='TD-SERIAL',quantity=1,discount_kind='amount',discount_value='0')],document_discount_value='0');self.t.r.c.reserve(row)
            invoice=self.t.post(order_id=row.order_id);position=StockPosition.objects.get(variant=self.serial)
            tracked=self.send(invoice_id=invoice.pk,position_id=position.pk,expected_remaining=1)
            self.assertEqual(tracked.snapshot['tracking']['serial'],'SYNTHETIC-DELIVERY-SERIAL');position.refresh_from_db();self.assertEqual(position.on_hand,0)
            self.inverse(tracked);position.refresh_from_db();self.assertEqual(position.on_hand,1)
