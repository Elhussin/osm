"""Composed acceptance from draft to credit refund and saved corrections."""
import uuid
from decimal import Decimal
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,connections,DatabaseError
from django.db.models import Sum,F
from django.test import TransactionTestCase,override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.services import create_branch,grant_branch_access,create_member,assign_role,revoke_branch_access
from access.models import AuditEvent
from catalog.services import create_price_rule,update_variant,disable_price_rule
from wholesale.pricing import quote_trade_price
from catalog.models import PriceRule
from clinical.models import Customer,Prescription
from finance.models import JournalLine,JournalEntry
from sales.models import CashShift,SaleOrder
from sales.billing_setup import revise_posting_profile
from inventory.models import StockBalance,CostPool,StockMovement,CostValueEvent
from inventory.cost_book import epoch_detail
from wholesale.orders import save_order,order_detail
from wholesale.services import save_customer
from wholesale.credit import reserve_credit,release_credit
from wholesale.invoices import post_invoice,reverse_invoice,credit_status
from wholesale.collections import record_collection,reverse_collection
from wholesale.deliveries import deliver,reverse_delivery
from wholesale.returns import post_return
from wholesale.refunds import record_refund,reverse_refund,review_refund
from wholesale.positions import invoice_position,returned_quantities
from wholesale.statements import invoice_statement
from wholesale.models import TradeOrderRevision,CreditCommitment,CreditRelease,TradeInvoice,TradeCollection,TradeDelivery,TradeReturn,TradeRefund
from .test_deliveries import configure_book
from .test_collections import configure_sources
from .invoice_review_fixtures import configure_posting
from . import test_orders as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CommercialCycleTests(TransactionTestCase):
    def setUp(self):
        self.t=fixtures.TradeOrderTests();self.t.client=self.client;self.addCleanup(self.t.doCleanups);self.t.setUp();self.f=self.t.f
        with tenant_context(self.f.a):
            self.t.setup_tax();self.customer=self.t.customer.customer_id;self.branch=self.f.branch.pk;self.owner=self.f.owner.pk
            self.accounts,self.period,self.mapping,self.mapping_values=configure_posting(self.owner,self.branch)
            self.epoch=configure_book(self.owner,self.branch,self.t.variant.pk);self.cash=configure_sources(self.owner,self.branch)
            self.initial_ledger=self.ledger();self.isolated=(Customer.objects.count(),Prescription.objects.count(),CashShift.objects.count(),SaleOrder.objects.count())
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def scope(self,branch=None):return dict(branch_id=branch or self.branch,customer_id=self.customer)
    def intent(self):return dict(operation_key=uuid.uuid4(),reason='Synthetic composed commercial cycle')
    def draft(self,**changes):return self.t.save(**changes)
    def commit(self,row,**changes):return reserve_credit(self.owner,**(self.scope(row.order.branch_id)|dict(order_id=row.order_id,expected_version=row.version)|self.intent()|changes))
    def invoice(self,row):return post_invoice(self.owner,**self.scope(row.order.branch_id),order_id=row.order_id,**self.intent())
    def release(self,row):return release_credit(self.owner,**self.scope(row.order.branch_id),order_id=row.order_id,**self.intent())
    def invoice_inverse(self,row):return reverse_invoice(self.owner,**self.scope(row.branch_id),invoice_id=row.pk,**self.intent())
    def send(self,invoice,qty=1,remaining=2):return deliver(self.owner,**self.scope(invoice.branch_id),invoice_id=invoice.pk,line_position=1,quantity=qty,expected_remaining=remaining,**self.intent())
    def send_inverse(self,row):return reverse_delivery(self.owner,**self.scope(row.branch_id),delivery_id=row.pk,**self.intent())
    def collect(self,invoice,value):return record_collection(self.owner,**self.scope(invoice.branch_id),invoice_id=invoice.pk,source_kind='bank',proposed_amount=str(value),expected_open=str(invoice_position(invoice)['outstanding']),expected_source_version=1,reference='CYCLE-COL-'+uuid.uuid4().hex,**self.intent())
    def collect_inverse(self,row):return reverse_collection(self.owner,**self.scope(row.branch_id),receipt_id=row.pk,**self.intent())
    def returned(self,delivery,qty=1,original=None):
        lp,dp=returned_quantities(delivery)
        return post_return(self.owner,**self.scope(delivery.branch_id),delivery_id=delivery.pk,quantity=qty,expected_line_before=lp,expected_delivery_before=dp,correction_id=original.pk if original else None,**self.intent())
    def refund(self,invoice,value):
        plan=review_refund(self.owner,**self.scope(invoice.branch_id),invoice_id=invoice.pk,source_kind='bank')
        return record_refund(self.owner,**self.scope(invoice.branch_id),invoice_id=invoice.pk,source_kind='bank',proposed_amount=str(value),expected_credit=str(plan['position']['customer_credit']),expected_funds=str(plan['funds']),expected_source_version=plan['source'].version,reference='CYCLE-REF-'+uuid.uuid4().hex,**self.intent())
    def refund_inverse(self,row):return reverse_refund(self.owner,**self.scope(row.branch_id),refund_id=row.pk,**self.intent())
    def ledger(self):return {(r['entry__branch_id'],r['account_id']):r['balance'] for r in JournalLine.objects.values('entry__branch_id','account_id').annotate(balance=Sum(F('debit')-F('credit'))) if r['balance']}
    def used(self):return Decimal(credit_status(self.customer,timezone.localdate())['used'])
    def check_book(self,quantity,value):
        stock=StockBalance.objects.get(branch_id=self.branch,variant=self.t.variant);pool=CostPool.objects.get(epoch=self.epoch,variant=self.t.variant)
        self.assertEqual((stock.on_hand,stock.reserved,pool.quantity,pool.value),(quantity,0,quantity,Decimal(value)))
        book=epoch_detail(self.owner,branch_id=self.branch,epoch_id=self.epoch.pk)
        for key in ('source_match','pool_match','ledger_match'):self.assertTrue(book[key],key)
    def state(self):return tuple(list(m.objects.order_by('pk').values()) for m in (TradeOrderRevision,CreditCommitment,CreditRelease,TradeInvoice,TradeCollection,TradeDelivery,TradeReturn,TradeRefund,StockBalance,CostPool,CostValueEvent,StockMovement,JournalEntry,JournalLine,AuditEvent))

    def test_full_priced_draft_to_refund_and_ordered_saved_corrections(self):
        with tenant_context(self.f.a):
            rule=create_price_rule(self.owner,variant_id=self.t.variant.pk,branch_id=self.branch,trade_customer_id=self.customer,channel='wholesale',valid_from=timezone.localdate(),unit_price='90')
            row=self.draft();self.assertEqual(row.payable,177);self.assertEqual(row.snapshot['sources'][0]['catalog']['unit_price'],'90.00')
            row=self.draft(order_id=row.order_id,expected_version=1,reason='Synthetic reviewed draft revision');self.assertEqual(row.version,2)
            self.assertEqual(self.used(),0);self.assertEqual(self.ledger(),self.initial_ledger);self.commit(row);self.assertEqual(self.used(),177)
            invoice=self.invoice(row);self.assertEqual(self.used(),177);self.assertEqual(invoice.payable,177)
            # Credit sale dispatch is allowed before any collection, unlike the retail paid-first rule.
            first=self.send(invoice);last=self.send(invoice,remaining=1);self.check_book(3,'30')
            collection=self.collect(invoice,140);self.assertEqual(self.used(),37)
            with self.assertRaises(ValidationError):self.invoice_inverse(invoice)
            before=self.state()
            with self.assertRaises(DatabaseError),patch('wholesale.returns.audit',return_value=None):self.returned(first)
            self.assertEqual(before,self.state())
            one=self.returned(first);self.assertEqual(one.credit,Decimal('88.50'));self.assertEqual(self.used(),0);self.check_book(4,'40')
            self.assertEqual(invoice_position(invoice)['customer_credit'],Decimal('51.50'))
            refund_a=self.refund(invoice,20);refund_b=self.refund(invoice,'31.50')
            self.assertEqual(invoice_position(invoice)['customer_credit'],0)
            two=self.returned(last);self.assertEqual(one.credit+two.credit,invoice.payable);refund_c=self.refund(invoice,'88.50');self.check_book(5,'50')
            statement=invoice_statement(self.owner,**self.scope());self.assertEqual(statement['summary']['outstanding'],0);self.assertEqual(statement['refunded_total'],140);self.assertEqual(statement['return_summary']['customer_credit'],0)
            with self.assertRaises(ValidationError):self.returned(last,original=two)
            # Change current catalogue data after issue; saved inverse amounts/cost/accounts remain authoritative.
            update_variant(self.owner,variant_id=self.t.variant.pk,expected_version=1,base_price='120',active=True)
            disable_price_rule(self.owner,rule_id=rule.pk)
            create_price_rule(self.owner,variant_id=self.t.variant.pk,branch_id=self.branch,trade_customer_id=self.customer,channel='wholesale',valid_from=timezone.localdate(),unit_price='130')
            self.assertEqual(quote_trade_price(self.owner,**self.scope(),variant_id=self.t.variant.pk,count=2)['unit_price'],'130.00')
            for refund in (refund_c,refund_b,refund_a):self.refund_inverse(refund)
            self.assertEqual(invoice_position(invoice)['customer_credit'],140)
            with self.assertRaises(ValidationError):self.returned(first,original=one)
            self.returned(last,original=two);self.returned(first,original=one);self.assertEqual(self.used(),37);self.check_book(3,'30')
            self.collect_inverse(collection);self.assertEqual(self.used(),177)
            self.send_inverse(last);self.send_inverse(first);self.check_book(5,'50')
            self.invoice_inverse(invoice);self.assertEqual(self.used(),177);self.release(row);self.assertEqual(self.used(),0)
            self.assertEqual(self.ledger(),self.initial_ledger)
            self.assertEqual((Customer.objects.count(),Prescription.objects.count(),CashShift.objects.count(),SaleOrder.objects.count()),self.isolated)
            statement=invoice_statement(self.owner,**self.scope(),state='all');self.assertEqual((statement['summary']['count'],statement['summary']['billed'],statement['summary']['outstanding'],statement['refunded_total']),(1,0,0,0))
            self.assertTrue(statement['history'].object_list[0]['corrected']);self.assertEqual((TradeInvoice.objects.count(),TradeDelivery.objects.count(),TradeReturn.objects.count(),TradeRefund.objects.count()),(2,4,4,6))
            detail=order_detail(self.owner,**self.scope(),order_id=row.order_id);self.assertEqual(detail['state'],'cancelled')

    def test_actual_two_branch_debt_credit_competition_scope_and_restored_limit(self):
        with tenant_context(self.f.a):
            branch_b=create_branch(self.owner,code='CYCLE-B',name='Synthetic composed second branch');grant_branch_access(self.owner,user_id=self.owner,branch_id=branch_b.pk)
            save_customer(self.owner,**self.t.t.values(customer_id=self.customer,code=None,expected_version=1,branch_ids=[str(self.branch),str(branch_b.pk)],credit_limit='300',payment_days=1))
            revise_posting_profile(self.owner,**(self.mapping_values|dict(branch_id=branch_b.pk,operation_key=uuid.uuid4())))
            original=self.draft();self.commit(original);invoice=self.invoice(original);sent=self.send(invoice,qty=2)
            self.assertEqual(invoice.due_on,timezone.localdate()+timedelta(days=1));self.assertFalse(credit_status(self.customer,invoice.due_on)['overdue']);self.assertTrue(credit_status(self.customer,invoice.due_on+timedelta(days=1))['overdue'])
            paid=self.collect(invoice,100);self.assertEqual(self.used(),100)
            line=[dict(sku='DRAFT-SKU',quantity=1,discount_kind='amount',discount_value='0')]
            choices=[self.draft(lines=line,document_discount_value='0'),self.draft(branch_id=branch_b.pk,lines=line,document_discount_value='0')]
        barrier=Barrier(2)
        def work(row):
            connections.close_all()
            try:
                with tenant_context(self.f.a):
                    barrier.wait(timeout=15)
                    try:self.commit(row);return str(row.order_id)
                    except ValidationError:return 'refused'
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(work,choices))
        self.assertEqual(results.count('refused'),1)
        with tenant_context(self.f.a):
            winner=next(r for r in choices if str(r.order_id) in results);self.assertEqual(self.used(),215);self.release(winner)
            other=self.draft(branch_id=branch_b.pk,lines=line,document_discount_value='0');self.commit(other);invoice_b=self.invoice(other);self.assertEqual(self.used(),215)
            returned=self.returned(sent,qty=2);self.assertEqual(invoice_position(invoice)['customer_credit'],100);self.assertEqual(self.used(),115)
            self.assertEqual(invoice_statement(self.owner,**self.scope())['summary']['outstanding'],0)
            b=invoice_statement(self.owner,**self.scope(branch_b.pk));self.assertEqual((b['summary']['outstanding'],b['return_summary']['customer_credit']),(115,0))
            refund=self.refund(invoice,100);self.assertEqual(self.used(),115)
            held=self.draft(lines=line,document_discount_value='0');self.commit(held);self.assertEqual(self.used(),230)
            self.refund_inverse(refund);self.returned(sent,qty=2,original=returned);self.assertEqual(self.used(),330)
            blocked=self.draft(lines=line,document_discount_value='0')
            before=self.state()
            with self.assertRaises(ValidationError):self.commit(blocked)
            with self.assertRaises(PermissionDenied):post_invoice(self.f.cashier.pk,**self.scope(),order_id=blocked.order_id,**self.intent())
            reader=create_member(self.owner,username='cycle-reader',password='Synthetic-Cycle-2026!');assign_role(self.owner,user_id=reader.pk,role_code='accountant');grant_branch_access(self.owner,user_id=reader.pk,branch_id=self.branch)
            self.assertEqual(invoice_statement(reader.pk,**self.scope())['summary']['outstanding'],100)
            with self.assertRaises(PermissionDenied):invoice_statement(reader.pk,**self.scope(branch_b.pk))
            revoke_branch_access(self.owner,user_id=reader.pk,branch_id=self.branch)
            with self.assertRaises(PermissionDenied):invoice_statement(reader.pk,**self.scope())
            # Refused approval/cashier posting have not created additional business sources.
            self.assertEqual(before[:12],self.state()[:12])
            self.release(held);self.collect_inverse(paid);self.send_inverse(sent);self.invoice_inverse(invoice);self.release(original)
            self.invoice_inverse(invoice_b);self.release(other);self.assertEqual(self.used(),0);self.check_book(5,'50');self.assertEqual(self.ledger(),self.initial_ledger)
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):self.commit(blocked)
