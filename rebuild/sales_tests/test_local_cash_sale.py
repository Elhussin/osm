"""Composed local accounting acceptance; fiscal issuance is deliberately closed."""
import uuid
from decimal import Decimal
from unittest.mock import patch
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection
from django.db.models import Sum
from django.test import TransactionTestCase,override_settings
from django_tenants.utils import tenant_context
from access.services import assign_role,revoke_branch_access
from clinical.services import record_prescription
from clinical_tests.test_clinical import measurements
from finance.models import JournalEntry,JournalLine
from inventory.models import StockBalance,StockMovement
from sales.documents import prepare_invoice_document
from sales.invoices import post_invoice
from sales.payments import collect_cash,outstanding
from sales.deliveries import deliver_sale
from sales.returns import post_sale_return,reverse_sale_return
from sales.shifts import act_on_shift,expected_cash,open_shift
from sales.reconciliation import shift_reconciliation
from sales.models import Invoice,SaleReturn,CashPayment
from . import test_billing as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class LocalCashSaleTests(TransactionTestCase):
    def setUp(self):
        self.f=fixtures.BillingPreparationTests();self.f.client=self.client
        self.addCleanup(self.f.doCleanups);self.f.setUp()
        with tenant_context(self.f.a):
            self.f.mapping()
            for role in ('branch_manager','optometrist'):
                assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code=role,branch_id=self.f.branch.pk)

    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def intent(self,**values):return dict(operation_key=uuid.uuid4(),reason='Synthetic composed local sale')|values
    def source(self):
        f=self.f
        prescription=record_prescription(f.owner.pk,customer_id=f.customer.pk,branch_id=f.branch.pk,**measurements())
        quote=f.quote(customer_id=f.customer.pk,lines=[dict(sku=f.variant.sku,quantity=2,price_basis='gross',unit_amount='115',
            discount_kind='percent',discount_value='10')],document_discount_kind='percent',document_discount_value='10')
        self.assertEqual(quote.payable,Decimal('186.30'))
        order=f.save(quote_id=quote.pk,prescription_revision_id=prescription.pk).order
        f.action(order);order.refresh_from_db()
        self.assertEqual((StockBalance.objects.get().on_hand,StockBalance.objects.get().reserved),(2,2))
        document=prepare_invoice_document(f.cashier.pk,order_id=order.pk,expected_version=0,expected_order_version=order.version,
            kind='simplified',buyer={},**self.intent())
        values=self.intent(order_id=order.pk,expected_version=order.version,document_revision_id=document.pk)
        with self.assertRaises(ValidationError):post_invoice(f.cashier.pk,**values)
        self.assertFalse(Invoice.objects.exists() or JournalEntry.objects.exists())
        with patch('sales.invoices._require_activation'):
            invoice=post_invoice(f.cashier.pk,**values)
        self.assertNotIn('prescription',str(invoice.snapshot))
        self.assertNotIn('Synthetic order customer',str(invoice.snapshot))
        self.assertEqual((invoice.net,invoice.vat,invoice.payable),(162,Decimal('24.30'),Decimal('186.30')))
        return invoice

    def pay(self,invoice,amount):
        values=self.intent(invoice_id=invoice.pk,shift_id=self.f.shift.pk,value=amount)
        row=collect_cash(self.f.cashier.pk,**values)
        self.assertEqual(collect_cash(self.f.cashier.pk,**values).pk,row.pk)
        return row,values
    def delivery(self,invoice):return deliver_sale(self.f.cashier.pk,invoice_id=invoice.pk,lines=[dict(position=1,quantity=1)],**self.intent())
    def returned(self,delivery,shift=None):
        values=self.intent(delivery_id=delivery.pk,shift_id=(shift or self.f.shift).pk,lines=[dict(position=1,quantity=1)])
        row=post_sale_return(self.f.cashier.pk,**values)
        self.assertEqual(post_sale_return(self.f.cashier.pk,**values).pk,row.pk)
        return row
    def close(self,shift,amount):
        shift.refresh_from_db()
        return act_on_shift(self.f.cashier.pk,shift_id=shift.pk,action='submit_count',expected_version=shift.version,
            counted_cash=amount,**self.intent())
    def counts(self):return (JournalEntry.objects.count(),StockMovement.objects.count(),SaleReturn.objects.count(),CashPayment.objects.count())

    def test_discounted_clinical_order_to_partial_pay_delivery_return_correction_and_close(self):
        with tenant_context(self.f.a):
            f=self.f;invoice=self.source();before=self.counts()
            with self.assertRaises(ValidationError):self.delivery(invoice)
            self.assertEqual(self.counts(),before)
            self.pay(invoice,'50');before=self.counts()
            with self.assertRaises(ValidationError):self.delivery(invoice)
            with self.assertRaises(ValidationError):self.pay(invoice,'136.31')
            self.assertEqual(self.counts(),before)
            self.pay(invoice,'136.30');self.assertEqual(outstanding(invoice),0)
            first=self.delivery(invoice)
            self.assertEqual((StockBalance.objects.get().on_hand,StockBalance.objects.get().reserved),(1,1))
            self.delivery(invoice)
            self.assertEqual((StockBalance.objects.get().on_hand,StockBalance.objects.get().reserved),(0,0))
            returned=self.returned(first);self.assertEqual(returned.credit,Decimal('93.15'))
            line=returned.lines.get()
            self.assertEqual(line.delivery_line_id,first.lines.get().pk)
            self.assertEqual((line.movement.branch_id,line.movement.variant_id,line.movement.delta),(f.branch.pk,f.variant.pk,1))
            self.assertEqual(returned.posted_entry.sale_return_id,returned.pk)
            correction=reverse_sale_return(f.cashier.pk,return_id=returned.pk,shift_id=f.shift.pk,**self.intent())
            self.assertEqual(correction.reverses_id,returned.pk)
            self.returned(first)
            self.assertEqual((StockBalance.objects.get().on_hand,StockBalance.objects.get().reserved),(1,0))
            self.assertEqual(expected_cash(f.shift),Decimal('193.15'))
            self.close(f.shift,'193.15')
            report=shift_reconciliation(f.owner.pk,shift_id=f.shift.pk)
            self.assertEqual((report['state'],report['expected'],report['counted'],report['difference']),('closed',Decimal('193.15'),Decimal('193.15'),0))
            self.assertTrue(report['count_matches'] and report['ledger']['matched'])
            def balance(account):
                sums=JournalLine.objects.filter(account=account).aggregate(d=Sum('debit'),c=Sum('credit'))
                return (sums['d'] or 0)-(sums['c'] or 0)
            self.assertEqual(balance(f.accounts['receivable']),0)
            self.assertEqual(balance(f.accounts['revenue']),-81)
            self.assertEqual(balance(f.accounts['vat_payable']),Decimal('-12.15'))
            self.assertEqual(balance(f.shift.register.cash_account),Decimal('93.15'))
            self.assertEqual(JournalEntry.objects.count(),6)
            self.assertTrue(all(e.total_debit==e.total_credit for e in JournalEntry.objects.all()))

    def test_later_shift_return_preserves_original_count_and_revoked_recovery_denied(self):
        with tenant_context(self.f.a):
            f=self.f;invoice=self.source();_,payment_values=self.pay(invoice,'186.30')
            delivery=self.delivery(invoice);self.close(f.shift,'286.30');before=self.counts()
            with self.assertRaises(ValidationError):self.returned(delivery)
            self.assertEqual(self.counts(),before)
            later=open_shift(f.cashier.pk,register_id=f.shift.register_id,opening_cash='100',**self.intent()).shift
            self.returned(delivery,later);self.close(later,'6.85')
            old=shift_reconciliation(f.owner.pk,shift_id=f.shift.pk)
            new=shift_reconciliation(f.owner.pk,shift_id=later.pk)
            self.assertEqual((old['expected'],old['counted'],new['expected'],new['counted']),
                (Decimal('286.30'),Decimal('286.30'),Decimal('6.85'),Decimal('6.85')))
            self.assertTrue(old['ledger']['matched'] and new['ledger']['matched'])
            before=self.counts();revoke_branch_access(f.owner.pk,user_id=f.cashier.pk,branch_id=f.branch.pk)
            with self.assertRaises(PermissionDenied):collect_cash(f.cashier.pk,**payment_values)
            with self.assertRaises(PermissionDenied):shift_reconciliation(f.cashier.pk,shift_id=later.pk)
            self.assertEqual(self.counts(),before)
