"""Actual supplier-to-commercial shared cost and settlement acceptance."""
import uuid
from decimal import Decimal
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,connections,DatabaseError
from django.test import TransactionTestCase,override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.services import create_member,assign_role,grant_branch_access,revoke_branch_access
from access.models import AuditEvent
from finance import journals
from finance.setup_services import create_account,change_period
from finance.models import JournalEntry,JournalLine,JournalCounter
from suppliers.services import save_supplier
from inventory.models import StockBalance,StockMovement,CostPool,CostValueEvent
from purchasing.services import save_draft
from purchasing.posting import post_combined_purchase,reverse_combined_purchase
from purchasing.payment_review import review_supplier_payment
from purchasing.payments import record_supplier_payment,reverse_supplier_payment
from purchasing.returns import record_purchase_return,settlement
from purchasing.refunds import review_supplier_refund,record_supplier_refund,reverse_supplier_refund
from purchasing.statements import supplier_invoice_statement
from purchasing.models import PurchaseInvoice,PurchaseReturn,SupplierPayment
from wholesale.statements import invoice_statement
from wholesale.positions import invoice_position
from wholesale_tests import test_cycle as fixtures
from .test_posting import purchase_line


def prepare_supplier_and_funds(owner,branch,bank_code):
    supplier=save_supplier(owner,code='COMPOSED-SUP',data=dict(name='Synthetic combined supplier',phone='',email='',address='',tax_reference='',active=True),expected_version=0,operation_key=uuid.uuid4(),reason='Synthetic composed supplier master').supplier
    offset=create_account(owner,code='COMPOSED-FUND',name='Synthetic documented funding',kind='equity',normal_side='credit',is_group=False,operation_key=uuid.uuid4(),reason='Synthetic explicit funding account').account
    op=journals.save_journal_draft(owner,branch_id=branch,entry_date=timezone.localdate(),reference='SYNTHETIC-COMPOSED-FUND',description='Synthetic initial recorded funds',lines=[dict(account_code=bank_code,debit='200',credit='0'),dict(account_code=offset.code,debit='0',credit='200')],operation_key=uuid.uuid4(),reason='Synthetic bank funding')
    journals.act_on_journal_draft(owner,draft_id=op.draft_id,action='post',expected_version=op.draft_version,operation_key=uuid.uuid4(),reason='Synthetic funding journal posting')
    return supplier


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PurchaseCommercialCycleTests(TransactionTestCase):
    def setUp(self):
        self.c=fixtures.CommercialCycleTests();self.c.client=self.client;self.addCleanup(self.c.doCleanups);self.c.setUp();self.f=self.c.f
        with tenant_context(self.f.a):
            self.supplier=prepare_supplier_and_funds(self.c.owner,self.c.branch,self.c.cash['bank'].code);self.baseline=self.c.ledger()
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def intent(self):return self.c.intent()
    def purchase(self):
        row=save_draft(self.c.owner,branch_id=self.c.branch,supplier_id=self.supplier.pk,expected_version=0,reference='SYNTHETIC-COMBINED-'+uuid.uuid4().hex,invoice_on=timezone.localdate(),due_on=timezone.localdate(),lines=[purchase_line(self.c.t.variant.pk,quantity=3,unit_cost='20.000000',tax_amount='0.00')],**self.intent())
        args=dict(branch_id=self.c.branch,draft_id=row.draft_id,expected_version=row.version)|self.intent()
        invoice=post_combined_purchase(self.c.owner,**args);self.assertEqual(post_combined_purchase(self.c.owner,**args).pk,invoice.pk);return invoice
    def pay(self,invoice):
        r=review_supplier_payment(self.c.owner,branch_id=self.c.branch,purchase_id=invoice.pk,source_kind='bank',proposed_amount='60',reference='SYNTHETIC-SUP-PAY',reason='Synthetic supplier settlement')
        return record_supplier_payment(self.c.owner,branch_id=self.c.branch,purchase_id=invoice.pk,source_kind='bank',proposed_amount='60',expected_source_version=r['configuration_version'],expected_outstanding=str(r['outstanding']),expected_funds=str(r['book_balance']),reference='SYNTHETIC-SUP-PAY',**self.intent())
    def returned(self,invoice,original=None):return record_purchase_return(self.c.owner,branch_id=self.c.branch,line_id=invoice.lines.get().pk,quantity=3,reference='SYNTHETIC-SUP-RET-'+uuid.uuid4().hex,correction_id=original.pk if original else None,**self.intent())
    def refund_args(self,invoice,actor):
        r=review_supplier_refund(actor,branch_id=self.c.branch,purchase_id=invoice.pk,source_kind='bank',proposed_amount='60')
        return dict(branch_id=self.c.branch,purchase_id=invoice.pk,source_kind='bank',proposed_amount='60',expected_source_version=r['source']['version'],expected_credit=str(r['position']['supplier_receivable']),expected_funds=str(r['funds']),reference='SYNTHETIC-SUP-REF-'+uuid.uuid4().hex)|self.intent()
    def state(self):return self.c.state(),tuple(list(m.objects.order_by('pk').values()) for m in (PurchaseInvoice,PurchaseReturn,SupplierPayment,JournalCounter))

    def test_shared_weighted_cost_both_settlements_returns_refunds_and_saved_baseline(self):
        with tenant_context(self.f.a):
            purchase=self.purchase();self.assertEqual(purchase.total,60);self.c.check_book(8,'110');payment=self.pay(purchase)
            row=self.c.draft();self.c.commit(row);sale=self.c.invoice(row);delivery=self.c.send(sale,qty=2);self.assertEqual(delivery.total_cost,Decimal('27.50'));self.c.check_book(6,'82.50')
            collection=self.c.collect(sale,160);one=self.c.returned(delivery);self.assertEqual(one.cost,Decimal('13.75'));refund_a=self.c.refund(sale,60)
            two=self.c.returned(delivery);refund_b=self.c.refund(sale,100);self.c.check_book(8,'110')
            returned=self.returned(purchase);self.assertEqual((returned.acquisition,returned.total),(60,60));self.c.check_book(5,'50')
            self.assertEqual(settlement(purchase)['supplier_receivable'],60);self.assertEqual(invoice_position(sale)['customer_credit'],0)
            actor=create_member(self.c.owner,username='combined-accountant',password='Synthetic-Combined-2026!');assign_role(self.c.owner,user_id=actor.pk,role_code='accountant');grant_branch_access(self.c.owner,user_id=actor.pk,branch_id=self.c.branch)
            with self.assertRaises(PermissionDenied):record_purchase_return(actor.pk,branch_id=self.c.branch,line_id=purchase.lines.get().pk,quantity=1,reference='SYNTHETIC-DENIED-STOCK',**self.intent())
            args=self.refund_args(purchase,actor.pk);before=self.state()
            with self.assertRaises(DatabaseError),patch('purchasing.refunds.audit',return_value=None):record_supplier_refund(actor.pk,**args)
            self.assertEqual(before,self.state())
            with self.c.t.t.role():refund=record_supplier_refund(actor.pk,**args)
            state=self.state();self.assertEqual(record_supplier_refund(actor.pk,**args).pk,refund.pk);self.assertEqual(state,self.state())
            revoke_branch_access(self.c.owner,user_id=actor.pk,branch_id=self.c.branch)
            with self.assertRaises(PermissionDenied):record_supplier_refund(actor.pk,**args)
            self.assertEqual(settlement(purchase)['supplier_receivable'],0)
            supplier=supplier_invoice_statement(self.c.owner,supplier_id=self.supplier.pk,branch_id=self.c.branch)
            self.assertEqual((supplier['summary']['outstanding_total'],supplier['summary']['supplier_receivable_total'],supplier['summary']['refunded_total']),(0,0,60))
            commercial=invoice_statement(self.c.owner,**self.c.scope());self.assertEqual((commercial['summary']['outstanding'],commercial['refunded_total']),(0,160))
            self.assertEqual(self.c.ledger(),self.baseline)
            with self.assertRaises(ValidationError):self.returned(purchase,original=returned)
            reverse_supplier_refund(self.c.owner,branch_id=self.c.branch,refund_id=refund.pk,reference='SYNTHETIC-SUP-REF-CORR',**self.intent())
            self.returned(purchase,original=returned);reverse_supplier_payment(self.c.owner,branch_id=self.c.branch,payment_id=payment.pk,reference='SYNTHETIC-SUP-PAY-CORR',**self.intent())
            self.c.refund_inverse(refund_b);self.c.refund_inverse(refund_a);self.c.returned(delivery,original=two);self.c.returned(delivery,original=one)
            self.c.collect_inverse(collection);self.c.send_inverse(delivery);self.c.invoice_inverse(sale);self.c.release(row);self.c.check_book(8,'110')
            inverse_args=dict(branch_id=self.c.branch,purchase_id=purchase.pk)|self.intent()
            change_period(self.c.owner,period_id=self.c.period.pk,action='close',expected_version=1,**self.intent())
            closed=self.state()
            with self.assertRaises(ValidationError):reverse_combined_purchase(self.c.owner,**inverse_args)
            self.assertEqual(closed,self.state())
            change_period(self.c.owner,period_id=self.c.period.pk,action='reopen',expected_version=2,**self.intent())
            inverse=reverse_combined_purchase(self.c.owner,**inverse_args)
            change_period(self.c.owner,period_id=self.c.period.pk,action='close',expected_version=3,**self.intent())
            state=self.state();self.assertEqual(reverse_combined_purchase(self.c.owner,**inverse_args).pk,inverse.pk);self.assertEqual(state,self.state())
            with self.assertRaises(ValidationError):reverse_combined_purchase(self.c.owner,**(inverse_args|dict(reason='Changed saved correction request')))
            with self.assertRaises(PermissionDenied):reverse_combined_purchase(self.f.cashier.pk,**inverse_args)
            self.assertEqual(state,self.state())
            change_period(self.c.owner,period_id=self.c.period.pk,action='reopen',expected_version=4,**self.intent())
            self.c.check_book(5,'50');self.assertEqual(self.c.ledger(),self.baseline);self.assertEqual(self.c.used(),0)
            self.assertEqual(supplier_invoice_statement(self.c.owner,supplier_id=self.supplier.pk,branch_id=self.c.branch,state='all')['summary']['outstanding_total'],0)
            self.assertEqual((PurchaseInvoice.objects.count(),PurchaseReturn.objects.count(),SupplierPayment.objects.count()),(2,2,4))
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):reverse_combined_purchase(self.c.owner,**inverse_args)

    def test_independent_supplier_return_versus_commercial_issue_shared_stock_and_recovery(self):
        with tenant_context(self.f.a):
            purchase=self.purchase();draft=self.c.draft(lines=[dict(sku='DRAFT-SKU',quantity=7,discount_kind='amount',discount_value='0')],document_discount_value='0');self.c.commit(draft);sale=self.c.invoice(draft)
            before=StockMovement.objects.count()
        barrier=Barrier(2)
        def work(i):
            connections.close_all()
            try:
                with tenant_context(self.f.a):
                    barrier.wait(timeout=15)
                    try:return ('return',self.returned(purchase).pk) if i==0 else ('delivery',self.c.send(sale,qty=7,remaining=7).pk)
                    except ValidationError:return ('refused',None)
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:result=list(pool.map(work,range(2)))
        self.assertEqual(sum(kind=='refused' for kind,key in result),1)
        with tenant_context(self.f.a):
            kind,key=next(r for r in result if r[0]!='refused')
            self.assertEqual(StockMovement.objects.count()-before,1)
            if kind=='return':
                returned=PurchaseReturn.objects.get(pk=key);self.c.check_book(5,'50');self.returned(purchase,original=returned)
            else:
                from wholesale.models import TradeDelivery
                delivery=TradeDelivery.objects.get(pk=key);self.assertEqual(delivery.total_cost,Decimal('96.25'));self.c.check_book(1,'13.75');self.c.send_inverse(delivery)
            self.c.check_book(8,'110');self.c.invoice_inverse(sale);self.c.release(draft)
            reverse_combined_purchase(self.c.owner,branch_id=self.c.branch,purchase_id=purchase.pk,**self.intent());self.c.check_book(5,'50');self.assertEqual(self.c.ledger(),self.baseline)
