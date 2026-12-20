import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch
from psycopg import sql
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, connections, transaction, IntegrityError, ProgrammingError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.models import AuditEvent
from access.services import revoke_branch_access
from catalog.services import create_product,create_variant
from catalog_tests.test_catalog import CONTACT
from directory.db_roles import grant_tenant_runtime
from finance.models import JournalEntry
from inventory.models import StockBalance,StockMovement,StockLot,ReservationEvent
from inventory.receiving import receive_stock
from inventory.reservations import _change_reservation
from sales.deliveries import deliver_sale,reverse_delivery
from sales.models import SaleDelivery,SaleDeliveryLine
from . import test_payments as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SaleDeliveryTests(TransactionTestCase):
    def setUp(self):
        self.c=fixtures.CashPaymentTests();self.c.client=self.client
        self.addCleanup(self.c.doCleanups);self.c.setUp()
        self.f=self.c.f;self.invoice=self.c.invoice

    def tearDown(self):
        connection.set_schema_to_public();super().tearDown()

    def pay(self): return self.c.collect(invoice_id=self.invoice.pk,value=str(self.invoice.payable))

    def deliver(self,actor=None,**changes):
        return deliver_sale(actor or self.f.cashier.pk,**(dict(invoice_id=self.invoice.pk,lines=[dict(position=1,quantity=1)],
            operation_key=uuid.uuid4(),reason='Synthetic delivery')|changes))

    def reverse(self,delivery,**changes):
        return reverse_delivery(self.f.owner.pk,**(dict(delivery_id=delivery.pk,operation_key=uuid.uuid4(),reason='Synthetic correction')|changes))

    def source(self,rows,positions=None):
        q=self.f.quote(customer_id=self.f.customer.pk,lines=rows)
        order=self.f.save(quote_id=q.pk,positions=positions or [None]*len(rows)).order
        self.f.action(order);order.refresh_from_db()
        document=self.f.prepare_document(order)
        self.invoice=self.f.issue_core(order_id=order.pk,expected_version=order.version,document_revision_id=document.pk)
        return self.invoice

    def row(self,sku=None,quantity=1):
        return dict(sku=sku or self.f.variant.sku,quantity=quantity,price_basis='gross',unit_amount='115',discount_kind='amount',discount_value='0')

    def test_delivery_and_full_correction_preserve_stock_source_and_financial_history(self):
        with tenant_context(self.f.a):
            self.pay();entries=JournalEntry.objects.count()
            delivery=self.deliver();delivery.refresh_from_db();self.assertTrue(delivery.sealed)
            self.assertEqual((StockBalance.objects.get().on_hand,StockBalance.objects.get().reserved),(1,0))
            line=delivery.lines.get();self.assertEqual(line.stock_event.kind,'issue')
            correction=self.reverse(delivery)
            self.assertEqual(correction.lines.get().stock_event.reverses_id,line.stock_event_id)
            self.assertEqual((StockBalance.objects.get().on_hand,StockBalance.objects.get().reserved),(2,0))
            self.assertEqual(JournalEntry.objects.count(),entries)
            self.assertEqual(SaleDelivery.objects.count(),2)
            with self.assertRaises(ValidationError):self.deliver()
            with self.assertRaises(ValidationError):self.reverse(delivery)
            with self.assertRaises(ValidationError):self.reverse(correction)

    def test_partial_and_multiple_lines_include_service_without_fake_stock(self):
        with tenant_context(self.f.a):
            receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,quantity=4,operation_key=uuid.uuid4(),reason='Synthetic extra stock')
            product=create_product(self.f.owner.pk,code_value='DELIVERY-SERVICE',name='Synthetic service',kind='service')
            service=create_variant(self.f.owner.pk,product_id=product.pk,sku='DEL-SERVICE',unit='service',base_price='100',specifications={'description':'Synthetic fitting'})
            self.f.revision(variant_id=service.pk)
            self.source([self.row(quantity=2),self.row(service.sku)])
            self.pay()
            first=self.deliver(lines=[dict(position=1,quantity=1),dict(position=2,quantity=1)])
            self.assertIsNone(first.lines.get(position=2).stock_event_id)
            self.deliver()
            self.assertEqual(SaleDeliveryLine.objects.filter(delivery__invoice=self.invoice).count(),3)
            with self.assertRaises(ValidationError):self.deliver()
            self.reverse(first)
            self.assertEqual(first.lines.get(position=1).stock_event.reservation.held,0)

    def test_full_payment_reversed_invoice_and_strict_input_failures(self):
        with tenant_context(self.f.a):
            with self.assertRaises(ValidationError):self.deliver()
            with self.assertRaisesMessage(IntegrityError,'Delivery needs full payment'),transaction.atomic():
                SaleDelivery.objects.create(invoice=self.invoice,operation_key=uuid.uuid4(),payload_digest='a'*64,reason='Unpaid SQL',created_by=self.f.cashier)
            payment=self.c.collect(value='30')
            with self.assertRaises(ValidationError):self.deliver()
            self.c.collect(value='85')
            for lines in ([],[dict(position=1,quantity=True)],[dict(position=1,quantity='01')],[dict(position=2,quantity=1)],
                          [dict(position=1,quantity=2)],[dict(position=1,quantity=1)]*2,[dict(position=1,quantity=1,actor='forged')]):
                with self.assertRaises(ValidationError):self.deliver(lines=lines)
            with self.assertRaises(ValidationError):self.deliver(operation_key=uuid.UUID(int=0))
            self.c.manager();self.c.refund(payment)
            from sales.models import CashPayment
            self.c.refund(CashPayment.objects.exclude(pk=payment.pk).get())
            self.f.reverse_core(self.invoice)
            with self.assertRaises(ValidationError):self.deliver()
            self.assertFalse(SaleDelivery.objects.exists())

    def test_permissions_replay_withdrawal_superuser_and_tenant_denial(self):
        with tenant_context(self.f.a):
            self.pay();key=uuid.uuid4();delivery=self.deliver(operation_key=key)
            self.assertEqual(self.deliver(operation_key=key).pk,delivery.pk)
            with self.assertRaises(ValidationError):self.deliver(operation_key=key,reason='Different')
            with self.assertRaises(PermissionDenied):reverse_delivery(self.f.cashier.pk,delivery_id=delivery.pk,operation_key=uuid.uuid4(),reason='Denied')
            self.f.cashier.is_superuser=True;self.f.cashier.save(update_fields=['is_superuser'])
            revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
            with self.assertRaises(PermissionDenied):self.deliver(operation_key=key)
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):self.deliver()
            with self.assertRaises(PermissionDenied):self.reverse(delivery)
        with tenant_context(self.f.a):
            correction_key=uuid.uuid4();self.reverse(delivery,operation_key=correction_key)
            self.assertEqual(self.reverse(delivery,operation_key=correction_key).reverses_id,delivery.pk)

    def test_failure_rolls_back_header_stock_audit_and_child_key_cannot_be_adopted(self):
        with tenant_context(self.f.a):
            self.pay();before=(AuditEvent.objects.count(),StockMovement.objects.count(),ReservationEvent.objects.count())
            with patch('sales.deliveries.audit',side_effect=RuntimeError('synthetic audit failure')):
                with self.assertRaises(RuntimeError):self.deliver()
            self.assertEqual(before,(AuditEvent.objects.count(),StockMovement.objects.count(),ReservationEvent.objects.count()))
            self.assertFalse(SaleDelivery.objects.exists())
            self.assertEqual(StockBalance.objects.get().reserved,1)
            key=uuid.uuid4()
            # Use a real unrelated reserve event carrying the child key.
            from inventory.reservations import reserve_stock
            reserve_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,quantity=1,
                operation_key=uuid.uuid5(key,'delivery-line-1'),reason='Synthetic preclaim')
            with self.assertRaises(ValidationError):self.deliver(operation_key=key)
            self.assertFalse(SaleDelivery.objects.exists())

    def test_tracked_identity_expiry_rechecked_and_correction_restores_original_position(self):
        with tenant_context(self.f.a):
            product=create_product(self.f.owner.pk,code_value='DEL-CONTACT',name='Synthetic contact',kind='contact_lens')
            variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='DEL-CONTACT',unit='box',base_price='100',specifications=CONTACT)
            self.f.revision(variant_id=variant.pk)
            receipt=receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=variant.pk,quantity=2,lot_code='DEL-LOT',
                expires_on=timezone.localdate()+timedelta(days=1),operation_key=uuid.uuid4(),reason='Synthetic lot')
            position=receipt.movements.get().position
            self.source([self.row(variant.sku)],[str(position.pk)]);self.pay()
            # Simulated passage of time, no mutation of immutable lot identity.
            with patch('inventory.tracking.timezone.localdate',return_value=timezone.localdate()+timedelta(days=2)):
                with self.assertRaises(ValidationError):self.deliver()
            delivery=self.deliver();self.assertEqual(delivery.lines.get().stock_event.reservation.position_id,position.pk)
            self.reverse(delivery);position.refresh_from_db()
            self.assertEqual((position.on_hand,position.reserved),(2,0))

    def concurrent(self,calls):
        barrier=Barrier(2)
        def run(call):
            connections.close_all()
            try:
                with tenant_context(self.f.a):
                    barrier.wait(timeout=15)
                    try:return call().pk
                    except ValidationError:return None
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:return list(pool.map(run,calls))

    def test_concurrent_deliveries_and_full_corrections_have_one_effect(self):
        with tenant_context(self.f.a):self.pay()
        results=self.concurrent([lambda:self.deliver(),lambda:self.deliver()])
        self.assertEqual(sum(x is not None for x in results),1)
        with tenant_context(self.f.a):delivery=SaleDelivery.objects.get()
        results=self.concurrent([lambda:self.reverse(delivery),lambda:self.reverse(delivery)])
        self.assertEqual(sum(x is not None for x in results),1)
        with tenant_context(self.f.a):self.assertEqual(StockBalance.objects.get().on_hand,2)

    def test_sql_immutable_orphan_overdelivery_late_lines_and_detached_order_issue(self):
        with tenant_context(self.f.a):
            self.pay();hold=self.invoice.order_revision.holds.select_related('reservation').get()
            with self.assertRaises(IntegrityError),transaction.atomic():
                _change_reservation(self.f.cashier.pk,reservation_id=hold.reservation_id,kind='issue',expected_version=hold.reservation.version,
                    quantity=1,operation_key=uuid.uuid4(),reason='Synthetic detached issue')
                with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
            with self.assertRaises(IntegrityError),transaction.atomic():
                SaleDelivery.objects.create(invoice=self.invoice,operation_key=uuid.uuid4(),payload_digest='a'*64,reason='Orphan',created_by=self.f.cashier)
                with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
            delivery=self.deliver()
            for call in (lambda:SaleDelivery.objects.filter(pk=delivery.pk).update(reason='Changed'),
                         lambda:SaleDeliveryLine.objects.filter(delivery=delivery).update(quantity=1),
                         lambda:SaleDeliveryLine.objects.create(delivery=delivery,position=2,quantity=1),
                         lambda:SaleDelivery.objects.filter(pk=delivery.pk).delete()):
                with self.assertRaises(IntegrityError),transaction.atomic():call()
            with self.assertRaises(IntegrityError),transaction.atomic():
                fake=SaleDelivery.objects.create(invoice=self.invoice,operation_key=uuid.uuid4(),payload_digest='a'*64,reason='Overdelivery',created_by=self.f.cashier)
                SaleDeliveryLine.objects.create(delivery=fake,position=1,quantity=1)
                with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')

    def test_financial_reversal_after_cash_refund_requires_delivery_correction(self):
        with tenant_context(self.f.a):
            payment=self.pay();delivery=self.deliver();self.c.manager();self.c.refund(payment)
            with self.assertRaises(ValidationError):self.f.reverse_core(self.invoice)
            self.reverse(delivery)
            self.f.reverse_core(self.invoice)

    def test_restricted_runtime_can_deliver_correct_but_cannot_edit_history(self):
        with tenant_context(self.f.a):
            self.pay();role='delivery_test_'+uuid.uuid4().hex[:14]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                grant_tenant_runtime(cursor,self.f.a.schema_name,role)
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    delivery=self.deliver();self.reverse(delivery)
                for table in ('sales_saledelivery','sales_saledeliveryline'):
                    for verb in ('UPDATE '+table+' SET id=id WHERE false','DELETE FROM '+table+' WHERE false'):
                        with self.assertRaises(ProgrammingError),transaction.atomic(),connection.cursor() as cursor:
                            cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)));cursor.execute(verb)
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('public.sales_saledelivery')");self.assertIsNone(cursor.fetchone()[0])

    def test_additive_migration_preserves_invoice_holds_and_stock(self):
        with tenant_context(self.f.a):
            before=(self.invoice.pk,StockBalance.objects.get().on_hand,self.invoice.order_revision.holds.get().reservation_id)
            executor=MigrationExecutor(connection);executor.migrate([('sales','0034_cash_refund_open_period')])
            executor=MigrationExecutor(connection);executor.migrate([('sales','0036_delivery_guards')])
            self.invoice.refresh_from_db()
            self.assertEqual(before,(self.invoice.pk,StockBalance.objects.get().on_hand,self.invoice.order_revision.holds.get().reservation_id))
            self.pay();self.deliver()

    def test_service_only_delivery_correction_has_no_inventory_events(self):
        with tenant_context(self.f.a):
            product=create_product(self.f.owner.pk,code_value='PURE-SERVICE',name='Synthetic service',kind='service')
            variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='PURE-SERVICE',unit='service',base_price='100',specifications={'description':'Synthetic service'})
            self.f.revision(variant_id=variant.pk)
            self.source([self.row(variant.sku)]);self.pay()
            before=(ReservationEvent.objects.count(),StockMovement.objects.count())
            delivery=self.deliver();correction=self.reverse(delivery)
            self.assertIsNone(correction.lines.get().stock_event_id)
            self.assertEqual(before,(ReservationEvent.objects.count(),StockMovement.objects.count()))

    def test_concurrent_same_operation_recovers_one_delivery(self):
        with tenant_context(self.f.a):self.pay()
        key=uuid.uuid4()
        result=self.concurrent([lambda:self.deliver(operation_key=key)]*2)
        self.assertIsNotNone(result[0]);self.assertEqual(result[0],result[1])
        with tenant_context(self.f.a):
            self.assertEqual(SaleDelivery.objects.count(),1)
            self.assertEqual(StockBalance.objects.get().on_hand,1)

    def test_sql_rejects_unrelated_stock_issue_and_incomplete_correction_membership(self):
        from inventory.reservations import reserve_stock
        with tenant_context(self.f.a):
            self.pay()
            with self.assertRaisesMessage(IntegrityError,'Delivery stock event mismatch'),transaction.atomic():
                unrelated=reserve_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,quantity=1,
                    operation_key=uuid.uuid4(),reason='Synthetic unrelated stock').reservation
                event=_change_reservation(self.f.owner.pk,reservation_id=unrelated.pk,kind='issue',expected_version=unrelated.version,
                    quantity=1,operation_key=uuid.uuid4(),reason='Synthetic unrelated issue')
                fake=SaleDelivery.objects.create(invoice=self.invoice,operation_key=uuid.uuid4(),payload_digest='a'*64,reason='Wrong stock source',created_by=self.f.owner)
                SaleDeliveryLine.objects.create(delivery=fake,position=1,quantity=1,stock_event=event)
                with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
            delivery=self.deliver()
            with self.assertRaisesMessage(IntegrityError,'Delivery stock membership mismatch'),transaction.atomic():
                fake=SaleDelivery.objects.create(invoice=self.invoice,reverses=delivery,operation_key=uuid.uuid4(),payload_digest='a'*64,reason='Wrong correction',created_by=self.f.owner)
                SaleDeliveryLine.objects.create(delivery=fake,position=1,quantity=1)
                with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
            self.assertEqual(SaleDelivery.objects.count(),1)
