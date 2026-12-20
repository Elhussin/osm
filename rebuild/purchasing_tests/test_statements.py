"""Actual posted purchase workspace; no fabricated payable or settlement evidence."""
import uuid
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django_tenants.utils import tenant_context

from access.models import AuditEvent
from access.services import assign_role, create_branch, revoke_branch_access
from finance.models import JournalCounter, JournalEntry, JournalLine
from inventory.cost_book import seed_epoch
from inventory.cost_setup import revise_cost_setup
from inventory.opening_posting import post_opening
from inventory.opening_review import opening_snapshot
from inventory.receiving import receive_stock
from purchasing.models import PurchaseInvoice, PurchasePostingClaim
from purchasing.posting import post_combined_purchase, reverse_combined_purchase
from purchasing.services import save_draft
from purchasing.statements import supplier_invoice_statement
from suppliers.services import save_supplier
from . import test_posting as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SupplierInvoiceWorkspaceTests(TransactionTestCase):
    def setUp(self):
        self.p=fixtures.CombinedPurchasePostingTests();self.p.client=self.client
        self.addCleanup(self.p.doCleanups);self.p.setUp();self.f=self.p.f

    def tearDown(self):
        connection.set_schema_to_public();super().tearDown()

    def make(self,ref,**changes):
        values=self.p.draft_values(reference=ref,lines=[fixtures.purchase_line(
            self.f.variant.pk,quantity=1,unit_cost='10.000000',tax_amount='1.50')])|changes
        draft=save_draft(self.f.owner.pk,**values)
        return post_combined_purchase(self.f.owner.pk,branch_id=values['branch_id'],draft_id=draft.draft_id,
            expected_version=draft.version,operation_key=uuid.uuid4(),reason='Synthetic supplier invoice')

    def statement(self,actor=None,**changes):
        return supplier_invoice_statement(actor or self.f.owner.pk,supplier_id=self.p.supplier.pk,
            **(dict(branch_id=self.f.branch.pk)|changes))

    def state(self):
        return (self.p.h.state(),list(PurchaseInvoice.objects.order_by('pk').values()),
                list(PurchasePostingClaim.objects.order_by('pk').values()),
                list(JournalEntry.objects.order_by('pk').values()),list(JournalLine.objects.order_by('pk').values()),
                list(JournalCounter.objects.order_by('pk').values()),list(AuditEvent.objects.order_by('pk').values()))

    def url(self):
        return reverse('supplier-invoices',args=[self.p.supplier.pk])

    def test_exact_totals_due_boundaries_saved_reversal_zero_and_supplier_scope(self):
        with tenant_context(self.f.a):
            today=timezone.localdate()
            past=self.make('DUE-PAST',due_on=today)
            now=self.make('DUE-TODAY',due_on=today+timedelta(days=1))
            future=self.make('DUE-FUTURE',due_on=today+timedelta(days=2))
            inverse=reverse_combined_purchase(self.f.owner.pk,branch_id=self.f.branch.pk,purchase_id=future.pk,
                operation_key=uuid.uuid4(),reason='Synthetic saved full correction')
            zero=self.make('ZERO',due_on=today,lines=[fixtures.purchase_line(self.f.variant.pk,quantity=1,
                unit_cost='0.000000',tax_amount='0.00',zero_reason='Synthetic documented sample')])
            other=save_supplier(self.f.owner.pk,code='OTHER',expected_version=0,data=self.p.supplier.data,
                operation_key=uuid.uuid4(),reason='Synthetic other supplier').supplier
            self.make('OTHER-SUPPLIER-SECRET',supplier_id=other.pk)
            # A genuine draft is excluded too.
            save_draft(self.f.owner.pk,**self.p.draft_values(reference='UNPOSTED-DRAFT'))
            before=self.state()
            with patch('purchasing.statements.timezone.localdate',return_value=today+timedelta(days=1)):
                result=self.statement(state='all')
                self.assertEqual(result['summary'],dict(count=4,invoice_total=Decimal('34.50'),active_total=Decimal('23.00'),paid_total=Decimal('0.00'),outstanding_total=Decimal('23.00'),returned_total=Decimal('0.00'),supplier_receivable_total=Decimal('0.00'),refunded_total=Decimal('0.00')))
                self.assertEqual({r['id'] for r in result['history']},{past.pk,now.pk,future.pk,zero.pk})
                self.assertEqual({r['id'] for r in self.statement(due='overdue')['history']},{past.pk,zero.pk})
                self.assertEqual([r['id'] for r in self.statement(due='today')['history']],[now.pk])
                self.assertEqual(list(self.statement(due='future')['history']),[])
                reversed_rows=list(self.statement(state='reversed',due='future')['history'])
                self.assertEqual(len(reversed_rows),1);self.assertEqual(reversed_rows[0]['reversal_id'],inverse.pk)
                self.assertFalse(reversed_rows[0]['overdue'])
            self.assertEqual(before,self.state())
            # Deactivation cannot erase commercial history.
            save_supplier(self.f.owner.pk,supplier_id=self.p.supplier.pk,expected_version=1,
                data=self.p.supplier.data|{'active':False},operation_key=uuid.uuid4(),reason='Synthetic supplier inactive')
            before=self.state()
            self.assertEqual(self.statement()['summary']['count'],3)
            self.assertEqual(before,self.state())

    def test_full_result_aggregates_and_stable_pagination(self):
        with tenant_context(self.f.a):
            for i in range(22):self.make(f'PAGE-{i:02}')
            before=self.state()
            with CaptureQueriesContext(connection) as queries:first=self.statement()
            second=self.statement(page=2)
            self.assertEqual(first['summary']['count'],22)
            self.assertEqual(first['summary']['active_total'],Decimal('253.00'))
            self.assertEqual(first['summary'],second['summary'])
            self.assertEqual(len(first['history']),20);self.assertEqual(len(second['history']),2)
            ids=[r['id'] for r in first['history']]+[r['id'] for r in second['history']]
            self.assertEqual(len(set(ids)),22)
            self.assertEqual([r['id'] for r in self.statement()['history']],ids[:20])
            self.assertLess(len(queries),65)
            self.assertEqual(before,self.state())

    def test_live_branch_ledger_and_tenant_permissions_precede_financial_reads(self):
        with tenant_context(self.f.a):
            self.make('FIRST-BRANCH')
            other=create_branch(self.f.owner.pk,code='STMT-OTHER',name='Synthetic other branch')
            receive_stock(self.f.owner.pk,branch_id=other.pk,variant_id=self.f.variant.pk,quantity=1,
                operation_key=uuid.uuid4(),reason='Synthetic other opening stock')
            revise_cost_setup(self.f.owner.pk,branch_id=other.pk,expected_version=0,effective_on=timezone.localdate(),
                state='configured',account_codes=self.p.h.core.core.codes,operation_key=uuid.uuid4(),reason='Synthetic maps')
            opening=post_opening(self.f.owner.pk,branch_id=other.pk,effective_on=timezone.localdate(),
                snapshot=opening_snapshot(self.f.owner.pk,branch_id=other.pk,effective_on=timezone.localdate()),
                values=[dict(variant_id=str(self.f.variant.pk),value='10.00',zero_reason='')],
                operation_key=uuid.uuid4(),reason='Synthetic other branch value')
            seed_epoch(self.f.owner.pk,branch_id=other.pk,opening_id=opening.pk,
                operation_key=uuid.uuid4(),reason='Synthetic other epoch')
            self.make('OTHER-BRANCH-SECRET',branch_id=other.pk)
            self.assertEqual(self.statement()['summary']['count'],1)
            # Company-scoped accountant still requires explicit branch membership.
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
            self.assertEqual(self.statement(self.f.cashier.pk)['summary']['count'],1)
            for branch in (other.pk,'malformed',uuid.uuid4()):
                with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):
                    self.statement(self.f.cashier.pk,branch_id=branch)
                self.assertFalse(any('purchasing_purchaseinvoice' in q['sql'] or 'suppliers_supplier' in q['sql'] for q in queries))
            revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):self.statement(self.f.cashier.pk)
            self.assertFalse(any('purchasing_purchaseinvoice' in q['sql'] for q in queries))
        with tenant_context(self.f.b),CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):
            self.statement()
        self.assertFalse(any('purchasing_purchaseinvoice' in q['sql'] for q in queries))

    def test_authenticated_get_filters_escaping_navigation_and_no_effects(self):
        with tenant_context(self.f.a):
            invoice=self.make('<script>alert(1)</script>')
            for values in (dict(state='bad'),dict(due='bad')):
                with self.assertRaises(ValidationError):self.statement(**values)
        self.f.login();self.client=self.f.client
        with tenant_context(self.f.a):before=self.state()
        response=self.client.get(self.url(),HTTP_HOST='a.r05.test')
        self.assertEqual(response.status_code,200)
        self.assertContains(response,'&lt;SCRIPT&gt;ALERT(1)&lt;/SCRIPT&gt;',html=False)
        self.assertNotContains(response,'<script>alert(1)</script>')
        self.assertContains(response,reverse('purchase-invoice-detail',args=[self.f.branch.pk,invoice.pk]))
        self.assertContains(response,'سندات السداد المرتبطة')
        self.assertEqual(self.client.get(self.url(),{'state':'bad'},HTTP_HOST='a.r05.test').status_code,400)
        self.assertEqual(self.client.get(self.url(),{'branch':'bad'},HTTP_HOST='a.r05.test').status_code,403)
        self.assertEqual(self.client.post(self.url(),HTTP_HOST='a.r05.test').status_code,405)
        detail=self.client.get(reverse('supplier',args=[self.p.supplier.pk]),HTTP_HOST='a.r05.test')
        self.assertContains(detail,self.url())
        with tenant_context(self.f.a):self.assertEqual(before,self.state())
        self.f.login('cashier');self.client=self.f.client
        with CaptureQueriesContext(connection) as queries:
            denied=self.client.get(self.url(),HTTP_HOST='a.r05.test')
        self.assertEqual(denied.status_code,403)
        self.assertFalse(any('purchasing_purchaseinvoice' in q['sql'] for q in queries))
