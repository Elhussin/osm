import uuid,copy
from contextlib import contextmanager
from datetime import timedelta
from unittest.mock import patch
from psycopg import sql
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,transaction
from django.test import TransactionTestCase,override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.services import create_member,assign_role,revoke_branch_access,grant_branch_access
from access.models import AuditEvent
from catalog.services import update_variant
from finance.models import JournalEntry,JournalOperation,JournalCounter
from finance.setup_services import change_period
from sales.billing_setup import revise_posting_profile
from wholesale.models import CreditCommitment,CreditRelease,TradeOrderRevision,TradeOrder
from wholesale.invoice_review import preview_invoice
from wholesale.services import save_customer
from . import test_credit as fixtures
from .invoice_review_fixtures import configure_posting


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class InvoiceReviewTests(TransactionTestCase):
    def setUp(self):
        self.c=fixtures.CreditTests();self.c.client=self.client;self.addCleanup(self.c.doCleanups);self.c.setUp();self.f=self.c.f
        with tenant_context(self.f.a):self.row=self.c.draft();self.commit=self.c.reserve(self.row)
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def review(self,actor=None,**changes):return preview_invoice(actor or self.f.owner.pk,**(dict(branch_id=self.f.branch.pk,customer_id=self.row.order.customer_id,order_id=self.row.order_id)|changes))
    def effects(self):
        return tuple(list(m.objects.order_by('pk').values()) for m in (CreditCommitment,CreditRelease,TradeOrder,TradeOrderRevision,AuditEvent,JournalEntry,JournalOperation,JournalCounter))

    def test_actual_saved_price_terms_due_balanced_and_no_write(self):
        with tenant_context(self.f.a):
            configure_posting(self.f.owner.pk,self.f.branch.pk)
            old=self.commit.customer_revision
            save_customer(self.f.owner.pk,**self.c.t.t.values(customer_id=old.customer_id,code=None,expected_version=old.version,payment_days=7))
            update_variant(self.f.owner.pk,variant_id=self.c.t.variant.pk,expected_version=1,base_price='999',active=False)
            before=self.effects()
            with CaptureQueriesContext(connection) as queries:result=self.review()
            self.assertEqual(result['proposed_due_on'],(timezone.localdate()+timedelta(days=30)).isoformat());self.assertEqual(result['payment_days'],30)
            self.assertEqual((result['debit'],result['credit']),('200.00','200.00'))
            self.assertEqual([(r['account_code'],r['debit'],r['credit']) for r in result['lines']],
                [('CI-AR','200.00','0.00'),('CI-REV','0.00','173.91'),('CI-VAT','0.00','26.09')])
            self.assertFalse(any(result[k] for k in ('can_post','can_issue_invoice','can_submit_to_zatca','can_deliver')))
            self.assertFalse(any(any(t in q['sql'] for t in ('clinical_','catalog_','inventory_')) for q in queries))
            self.assertEqual(before,self.effects())

    @contextmanager
    def readonly_role(self):
        role='qa_invoice_review_'+uuid.uuid4().hex[:8];schema=self.f.a.schema_name
        with connection.cursor() as c:
            c.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
            c.execute(sql.SQL('GRANT USAGE ON SCHEMA {} TO {}').format(sql.Identifier(schema),sql.Identifier(role)))
            c.execute(sql.SQL('GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}').format(sql.Identifier(schema),sql.Identifier(role)))
            c.execute(sql.SQL('GRANT UPDATE ON {}.access_accesslock TO {}').format(sql.Identifier(schema),sql.Identifier(role)))
            c.execute('SELECT tablename FROM pg_tables WHERE schemaname=%s AND (tablename LIKE %s OR tablename LIKE %s OR tablename LIKE %s)',[schema,'clinical_%','catalog_%','inventory_%'])
            for (table,) in c.fetchall():c.execute(sql.SQL('REVOKE SELECT ON {}.{} FROM {}').format(sql.Identifier(schema),sql.Identifier(table),sql.Identifier(role)))
            c.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)));c.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
        try:
            with transaction.atomic(),connection.cursor() as c:
                c.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)));yield
        finally:
            with connection.cursor() as c:c.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)));c.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_accountant_sql_readonly_no_catalog_medical_stock_and_permissions(self):
        with tenant_context(self.f.a):
            configure_posting(self.f.owner.pk,self.f.branch.pk)
            accountant=create_member(self.f.owner.pk,username='ci-accountant',password='Synthetic-Invoice-2026!')
            assign_role(self.f.owner.pk,user_id=accountant.pk,role_code='accountant')
            grant_branch_access(self.f.owner.pk,user_id=accountant.pk,branch_id=self.f.branch.pk)
            before=self.effects()
            with self.readonly_role():self.assertEqual(self.review(accountant.pk)['totals']['payable'],'200.00')
            self.assertEqual(before,self.effects())
            with self.assertRaises(PermissionDenied):self.review(self.f.cashier.pk)
            revoke_branch_access(self.f.owner.pk,user_id=accountant.pk,branch_id=self.f.branch.pk)
            with CaptureQueriesContext(connection) as queries:
                with self.assertRaises(PermissionDenied):self.review(accountant.pk)
            self.assertFalse(any('wholesale_' in q['sql'] for q in queries))
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):self.review()

    def test_mapping_period_tax_released_source_and_corruption_fail_closed(self):
        with tenant_context(self.f.a):
            with self.assertRaises(ValidationError):self.review()
            accounts,period,mapping,values=configure_posting(self.f.owner.pk,self.f.branch.pk)
            change_period(self.f.owner.pk,period_id=period.pk,action='close',expected_version=1,operation_key=uuid.uuid4(),reason='Synthetic closed period')
            with self.assertRaises(ValidationError):self.review()
            change_period(self.f.owner.pk,period_id=period.pk,action='reopen',expected_version=2,operation_key=uuid.uuid4(),reason='Synthetic reopen')
            revise_posting_profile(self.f.owner.pk,**(values|dict(expected_version=1,vat_payable_code='',operation_key=uuid.uuid4())))
            with self.assertRaises(ValidationError):self.review()
            revise_posting_profile(self.f.owner.pk,**(values|dict(expected_version=2,operation_key=uuid.uuid4())))
            forged=copy.deepcopy(self.row.snapshot);forged['totals']['net']='1.00'
            with patch('wholesale.orders._calculate',return_value=(forged,self.row.fiscal_profile)):bad=self.c.draft()
            with patch('wholesale.credit._current',return_value=(bad,bad.customer_revision)):self.c.reserve(bad)
            with self.assertRaises(ValidationError):self.review(order_id=bad.order_id)
            revise_posting_profile(self.f.owner.pk,**(values|dict(expected_version=3,state='blocked',receivable_code='',revenue_code='',vat_payable_code='',rounding_code='',operation_key=uuid.uuid4())))
            with self.assertRaises(ValidationError):self.review()
            revise_posting_profile(self.f.owner.pk,**(values|dict(expected_version=4,operation_key=uuid.uuid4())))
            self.c.t.tax(expected_version=1,state='blocked',category='')
            with self.assertRaises(ValidationError):self.review()
            self.c.t.tax(expected_version=2)
            # A restored treatment is a new revision, not the old saved tax evidence.
            with self.assertRaises(ValidationError):self.review()
            self.c.release(self.row)
            with self.assertRaises(ValidationError):self.review()

    def test_http_get_only_ignores_date_amount_scope_and_denies_cashier(self):
        with tenant_context(self.f.a):configure_posting(self.f.owner.pk,self.f.branch.pk)
        self.f.login();url=reverse('trade-invoice-review',args=[self.f.branch.pk,self.row.order.customer_id,self.row.order_id])
        before=None
        with tenant_context(self.f.a):before=self.effects()
        response=self.f.get(url,dict(as_of='2000-01-01',due_on='2000-01-01',amount='0',branch_id=str(uuid.uuid4())))
        self.assertEqual(response.status_code,200);self.assertContains(response,'200.00 SAR');self.assertNotContains(response,'2000-01-01')
        self.assertEqual(self.f.post(url,dict(action='post')).status_code,405)
        with tenant_context(self.f.a):self.assertEqual(before,self.effects())
        self.f.login('cashier');self.assertEqual(self.f.get(url).status_code,403)
