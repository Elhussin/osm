import uuid
import copy
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from datetime import timedelta
from decimal import Decimal
from django.test import TransactionTestCase,override_settings,Client
from django.db import connection,connections,transaction,DatabaseError
from django.db.migrations.executor import MigrationExecutor
from django.core.exceptions import PermissionDenied,ValidationError
from django.urls import reverse
from django.utils import timezone
from django_tenants.utils import tenant_context
from wholesale.invoices import post_invoice,reverse_invoice,credit_status,invoice_detail
from wholesale.models import TradeInvoice
from wholesale.models import CreditRelease
from finance.models import JournalEntry,JournalLine,JournalCounter,JournalOperation
from finance import journals
from access.models import AuditEvent
from access.services import create_member,assign_role,grant_branch_access,revoke_branch_access
from wholesale.invoice_review import preview_invoice
from wholesale.orders import save_order
from . import test_invoice_review as fixtures
from .invoice_review_fixtures import configure_posting


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TradeInvoiceTests(TransactionTestCase):
    def setUp(self):
        self.r=fixtures.InvoiceReviewTests();self.r.client=self.client;self.addCleanup(self.r.doCleanups);self.r.setUp();self.f=self.r.f
        with tenant_context(self.f.a):self.accounts,self.period,self.mapping,self.mapping_values=configure_posting(self.f.owner.pk,self.f.branch.pk)
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def args(self,**changes):return dict(branch_id=self.f.branch.pk,customer_id=self.r.row.order.customer_id,order_id=self.r.row.order_id,operation_key=uuid.uuid4(),reason='Synthetic commercial invoice')|changes
    def post(self,**changes):return post_invoice(self.f.owner.pk,**self.args(**changes))
    def inverse(self,invoice,**changes):return reverse_invoice(self.f.owner.pk,**(dict(branch_id=invoice.branch_id,customer_id=self.r.row.order.customer_id,invoice_id=invoice.pk,operation_key=uuid.uuid4(),reason='Synthetic saved invoice correction')|changes))

    def test_actual_post_due_transfer_saved_inverse_and_native_overdue_boundary(self):
        with tenant_context(self.f.a):
            today=timezone.localdate();customer=self.r.row.order.customer_id
            before=Decimal(credit_status(customer,today)['used']);invoice=self.post()
            self.assertEqual((invoice.net,invoice.vat,invoice.payable),(Decimal('173.91'),Decimal('26.09'),Decimal('200.00')))
            self.assertEqual(invoice.due_on,today+timedelta(days=30))
            self.assertEqual(Decimal(credit_status(customer,today)['used']),before)
            self.assertFalse(credit_status(customer,invoice.due_on)['overdue']);self.assertTrue(credit_status(customer,invoice.due_on+timedelta(days=1))['overdue'])
            entry=invoice.posted_entry
            self.assertEqual(entry.total_debit,Decimal('200.00'));self.assertEqual(entry.total_credit,Decimal('200.00'))
            correction=self.inverse(invoice)
            self.assertEqual(correction.snapshot,invoice.snapshot);self.assertEqual(correction.posted_entry.reverses_id,entry.pk)
            self.assertEqual(Decimal(credit_status(customer,today)['used']),before)
            self.assertFalse(credit_status(customer,invoice.due_on+timedelta(days=1))['overdue'])
            self.r.c.release(self.r.row)
            self.assertEqual(Decimal(credit_status(customer,today)['used']),0)
            self.assertEqual(TradeInvoice.objects.count(),2);self.assertEqual(JournalEntry.objects.count(),2)

    def state(self):
        return tuple(list(m.objects.order_by('pk').values()) for m in (TradeInvoice,JournalEntry,JournalLine,JournalCounter,JournalOperation,AuditEvent,CreditRelease))

    def test_accountant_runtime_permissions_replay_scope_and_csrf(self):
        with tenant_context(self.f.a):
            actor=create_member(self.f.owner.pk,username='invoice-accountant',password='Synthetic-Invoice-2026!')
            assign_role(self.f.owner.pk,user_id=actor.pk,role_code='accountant');grant_branch_access(self.f.owner.pk,user_id=actor.pk,branch_id=self.f.branch.pk)
            args=self.args()
            with self.r.c.t.t.role():invoice=post_invoice(actor.pk,**args)
            before=self.state();self.assertEqual(post_invoice(actor.pk,**args).pk,invoice.pk);self.assertEqual(before,self.state())
            with self.assertRaises(ValidationError):self.post()
            with self.assertRaises(PermissionDenied):post_invoice(self.f.cashier.pk,**args)
            with self.assertRaises(ValidationError):self.r.c.release(self.r.row)
            revoke_branch_access(self.f.owner.pk,user_id=actor.pk,branch_id=self.f.branch.pk)
            with self.assertRaises(PermissionDenied):post_invoice(actor.pk,**args)
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):self.post()
        self.f.login();client=Client(enforce_csrf_checks=True);client.cookies=self.f.client.cookies.copy()
        url=reverse('trade-invoice-reverse',args=[self.f.branch.pk,self.r.row.order.customer_id,invoice.pk])
        read=reverse('trade-invoice',args=[self.f.branch.pk,self.r.row.order.customer_id,invoice.pk]);self.assertEqual(client.get(read,HTTP_HOST='a.r05.test').status_code,200)
        body=dict(operation_key=str(uuid.uuid4()),reason='Synthetic HTTP correction',payable='0',due_on='2000-01-01')
        self.assertEqual(client.post(url,body,HTTP_HOST='a.r05.test').status_code,403)
        body['csrfmiddlewaretoken']=client.cookies['csrftoken'].value
        self.assertEqual(client.post(url,body,HTTP_HOST='a.r05.test').status_code,302)
        with tenant_context(self.f.a):self.assertEqual(TradeInvoice.objects.get(reverses=invoice).due_on,invoice.due_on)

    def test_native_source_rollback_amount_generic_inverse_release_and_loss(self):
        with tenant_context(self.f.a):
            before=self.state()
            with self.assertRaises(DatabaseError):
                with patch('wholesale.invoices.audit',return_value=None):self.post()
            self.assertEqual(before,self.state())
            plan=preview_invoice(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=self.r.row.order.customer_id,order_id=self.r.row.order_id)
            bad=copy.deepcopy(plan);bad['totals']['net']='1.00';bad['totals']['vat']='199.00'
            with self.assertRaises(DatabaseError):
                with patch('wholesale.invoices.preview_invoice',return_value=bad):self.post()
            self.assertEqual(before,self.state())
            publish=journals._publish
            def corrupt(*args,**kwargs):
                kwargs['rows'][0]['debit']+=Decimal('.01');return publish(*args,**kwargs)
            with self.assertRaises(DatabaseError):
                with patch('finance.journals._publish',side_effect=corrupt):self.post()
            self.assertEqual(before,self.state())
            invoice=self.post();posted=self.state()
            with self.assertRaises((ValidationError,DatabaseError)):
                journals.reverse_journal(self.f.owner.pk,entry_id=invoice.posted_entry.pk,entry_date=timezone.localdate(),operation_key=uuid.uuid4(),reason='Generic reverse must refuse')
            # Independently bypass that service rejection and exercise the native typed-source fence.
            with self.assertRaises(DatabaseError),transaction.atomic():
                original=invoice.posted_entry
                rows=[dict(account_id=line.account_id,debit=line.credit,credit=line.debit,description=line.description,
                    account_snapshot=line.account_snapshot) for line in original.lines.order_by('position')]
                generic=journals._publish(self.f.owner.pk,branch_id=self.f.branch.pk,period=self.period,entry_date=timezone.localdate(),
                    reference='Native generic bypass',description='Native generic bypass',debit=original.total_credit,credit=original.total_debit,rows=rows,reverses=original)
                JournalOperation.objects.create(entry=generic,kind='journal_reversed',operation_key=uuid.uuid4(),payload_digest='a'*64,reason='Native generic bypass',created_by=self.f.owner)
                journals._check_balance()
            with self.assertRaises(DatabaseError),transaction.atomic():
                CreditRelease.objects.create(commitment=self.r.commit,operation_key=uuid.uuid4(),payload_digest='a'*64,reason='Direct consumed release',created_by=self.f.owner)
            with self.assertRaises(DatabaseError),transaction.atomic(),connection.cursor() as c:c.execute('UPDATE wholesale_tradeinvoice SET net=net')
            try:
                with self.assertRaises(RuntimeError):MigrationExecutor(connection).migrate([('wholesale','0004_tradeinvoice')])
            finally:MigrationExecutor(connection).migrate([('wholesale','0012_atomic_trade_refunds')])
            self.assertEqual(posted,self.state())

    def test_independent_same_key_post_and_invoice_release_race(self):
        with tenant_context(self.f.a):args=self.args()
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
            with ThreadPoolExecutor(max_workers=2) as pool:return list(pool.map(worker,range(2)))
        result=parallel(lambda i:str(post_invoice(self.f.owner.pk,**args).pk));self.assertEqual(result[0],result[1])
        with tenant_context(self.f.a):
            self.assertEqual(TradeInvoice.objects.count(),1);self.assertEqual(JournalEntry.objects.count(),1)
            row=self.r.c.draft();self.r.c.reserve(row)
        race_args=self.args(order_id=row.order_id)
        def act(i):
            if i==0:post_invoice(self.f.owner.pk,**race_args);return 'posted'
            self.r.c.release(row);return 'released'
        result=parallel(act);self.assertEqual(result.count('refused'),1)
        with tenant_context(self.f.a):self.assertEqual(TradeInvoice.objects.filter(commitment__order=row.order,reverses__isnull=True).exists(),'posted' in result)

    def test_percentage_and_largest_remainder_group_tax_native_matches(self):
        with tenant_context(self.f.a):
            row=self.r.c.draft(lines=[dict(sku='DRAFT-SKU',quantity=1,discount_kind='percent',discount_value='7')]*3,
                document_discount_kind='amount',document_discount_value='1.00')
            self.r.c.reserve(row)
            invoice=self.post(order_id=row.order_id)
            self.assertEqual(str(invoice.payable),row.snapshot['totals']['payable']);self.assertEqual(str(invoice.net),row.snapshot['totals']['net'])
            self.assertEqual(str(invoice.vat),row.snapshot['totals']['vat'])
            self.assertEqual(invoice.rounding,Decimal('.01'))
            from catalog.services import create_product,create_variant
            product=create_product(self.f.owner.pk,code_value='INV-ROUND-P',name='Synthetic rounding accessory',kind='accessory')
            variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='INV-ROUND',unit='piece',base_price='0.03',specifications={})
            self.r.c.t.tax(variant_id=variant.pk)
            negative=self.r.c.draft(lines=[dict(sku='INV-ROUND',quantity=1,discount_kind='amount',discount_value='0')]*2,document_discount_value='0')
            self.r.c.reserve(negative);posted=self.post(order_id=negative.order_id)
            self.assertEqual(posted.rounding,Decimal('-.01'));self.assertEqual(posted.payable,Decimal('.06'))
            self.assertEqual(posted.posted_entry.total_debit,Decimal('.07'));self.assertEqual(posted.posted_entry.total_credit,Decimal('.07'))
