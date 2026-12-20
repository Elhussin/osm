"""Business delivery authorization for shared costing; not a posting writer."""
import uuid
from unittest.mock import patch
from psycopg import sql
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,transaction,IntegrityError
from django.test import TransactionTestCase,override_settings
from django.test.utils import CaptureQueriesContext
from django_tenants.utils import tenant_context
from access.authorization import allowed
from access.models import RoleAssignment
from access.services import assign_role,revoke_role,revoke_branch_access,grant_branch_access
from finance.setup_services import change_account
from inventory.delivery_cost import _prepare_sale_delivery_cost,delivery_cost_readiness
from inventory.cost_book import epoch_detail
from inventory_tests import test_delivery_cost as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class BusinessDeliveryCostPlanTests(TransactionTestCase):
    def setUp(self):
        self.review=fixtures.DeliveryCostReviewTests();self.review.client=self.client
        self.addCleanup(self.review.doCleanups);self.review.setUp()
        self.f=self.review.f;self.sale=self.review.sale

    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    def prepare(self,actor=None,**changes):
        return _prepare_sale_delivery_cost(actor or self.f.cashier.pk,**(dict(invoice_id=self.sale.invoice.pk,
            lines=[dict(position=1,quantity=1)])|changes))

    def ready(self,actor=None,**changes):
        return delivery_cost_readiness(actor or self.f.cashier.pk,**(dict(invoice_id=self.sale.invoice.pk,
            lines=[dict(position=1,quantity=1)])|changes))

    def test_cashier_shared_exact_plan_without_financial_or_manual_stock_permissions(self):
        with tenant_context(self.f.a):
            _,epoch=self.review.book()
            for grant in RoleAssignment.objects.filter(user=self.f.cashier,role_id='catalog_reader',active=True):
                revoke_role(self.f.owner.pk,assignment_id=grant.pk)
            before=self.review.counts()
            for permission in ('catalog.read','cost.read','ledger.read','ledger.post','stock.read','stock.issue'):
                self.assertFalse(allowed(self.f.cashier.pk,permission,[self.f.branch.pk]))
            private=self.prepare();financial=self.review.review(epoch)['snapshot']
            self.assertEqual(private['actor_id'],str(self.f.cashier.pk))
            private['actor_id']=financial['actor_id'];self.assertEqual(private,financial)
            public=self.ready()
            self.assertEqual(public,dict(invoice_id=str(self.sale.invoice.pk),branch_id=str(self.f.branch.pk),
                lines=[dict(position=1,quantity=1)],can_deliver=False,can_post=False,stock_effects=False,journal_effects=False))
            with self.assertRaises(PermissionDenied):self.review.review(epoch,self.f.cashier.pk)
            with self.assertRaises(PermissionDenied):epoch_detail(self.f.cashier.pk,branch_id=self.f.branch.pk,epoch_id=epoch.pk)
            with self.assertRaises(IntegrityError):self.sale.deliver()
            self.assertEqual(before,self.review.counts())

    def test_business_plan_rebuilds_current_facts_and_redacts_finance_errors(self):
        with tenant_context(self.f.a):
            self.review.book();self.prepare()
            account=self.review.accounts['cogs']
            change_account(self.f.owner.pk,account_id=account.pk,expected_version=account.version,action='disable',
                operation_key=uuid.uuid4(),reason='Synthetic account disabled')
            after=self.review.counts()
            with self.assertRaises(ValidationError):self.prepare()
            with self.assertRaises(ValidationError) as error:self.ready()
            self.assertNotIn(account.code,str(error.exception));self.assertNotIn('cogs',str(error.exception))
            self.assertEqual(after,self.review.counts())
            with patch('inventory.delivery_cost._plan',side_effect=ValidationError('PRIVATE-COST-17.03-ACCOUNT-5100')):
                with self.assertRaises(ValidationError) as error:self.ready()
                self.assertNotIn('PRIVATE',str(error.exception));self.assertNotIn('17.03',str(error.exception))

    def test_role_branch_company_and_superuser_fail_before_cost_lookup(self):
        with tenant_context(self.f.a):
            self.review.book();before=self.review.counts();self.ready()
            revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
            for command in (self.prepare,self.ready):
                with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):command()
                self.assertFalse(any('inventory_cost' in q['sql'].lower() or 'inventory_stock' in q['sql'].lower() for q in queries))
            grant_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
            self.ready()
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
            assignment=RoleAssignment.objects.get(user=self.f.cashier,role_id='cashier',active=True)
            revoke_role(self.f.owner.pk,assignment_id=assignment.pk)
            self.f.cashier.is_superuser=True;self.f.cashier.save(update_fields=['is_superuser'])
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):self.ready()
            self.assertFalse(any('inventory_cost' in q['sql'].lower() for q in queries))
            # Access audits are expected; no stock/delivery/financial effects.
            self.assertEqual(before[1:],self.review.counts()[1:])
        with tenant_context(self.f.b):
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):self.ready()
            self.assertFalse(any('inventory_cost' in q['sql'].lower() for q in queries))

    def test_missing_epoch_unpaid_and_client_cost_injection_have_no_effects(self):
        with tenant_context(self.f.a):
            before=self.review.counts()
            with self.assertRaises(ValidationError):self.ready()
            self.assertEqual(before,self.review.counts())
            self.review.book(paid=False);before=self.review.counts()
            with self.assertRaises(ValidationError):self.ready()
            self.sale.pay();before=self.review.counts()
            for lines in ([],[dict(position=True,quantity=1)],[dict(position=1,quantity=1,cost='0.00')],
                [dict(position=1,quantity=2)],[dict(position=1,quantity=1)]*2):
                with self.assertRaises(ValidationError):self.ready(lines=lines)
            self.assertEqual(before,self.review.counts())
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):self.ready(invoice_id=uuid.uuid4())
            self.assertFalse(any('inventory_cost' in q['sql'].lower() for q in queries))

    def test_same_variant_residual_shared_by_cashier_without_cost_disclosure(self):
        from inventory.receiving import receive_stock
        with tenant_context(self.f.a):
            receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,quantity=3,
                operation_key=uuid.uuid4(),reason='Synthetic additional stock')
            self.sale.source([self.sale.row(),self.sale.row()]);_,epoch=self.review.book()
            lines=[dict(position=2,quantity=1),dict(position=1,quantity=1)];before=self.review.counts()
            plan=self.prepare(lines=lines)
            self.assertEqual((plan['total_cost'],[r['cost'] for r in plan['rows']]),('6.81',['3.41','3.40']))
            self.assertEqual(plan['pools'],self.review.review(epoch,lines=lines)['snapshot']['pools'])
            result=self.ready(lines=lines)
            self.assertEqual(result['lines'],list(reversed(lines)))
            self.assertEqual(set(result),{'invoice_id','branch_id','lines','can_deliver','can_post','stock_effects','journal_effects'})
            self.assertEqual(before,self.review.counts())

    def test_select_only_business_tables_support_internal_plan_and_redacted_readiness(self):
        with tenant_context(self.f.a):
            self.review.book();before=self.review.counts();role='qa_business_plan_'+uuid.uuid4().hex[:10]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA {},public TO {}').format(sql.Identifier(self.f.a.schema_name),sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}').format(sql.Identifier(self.f.a.schema_name),sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT UPDATE ON access_accesslock TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    self.assertEqual(self.prepare()['total_cost'],'8.52');self.assertFalse(self.ready()['can_deliver'])
                self.assertEqual(before,self.review.counts())
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))
