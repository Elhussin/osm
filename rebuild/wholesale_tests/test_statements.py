import uuid
from datetime import timedelta
from unittest.mock import patch
from django.test import TransactionTestCase,override_settings
from django.test.utils import CaptureQueriesContext
from django.db import connection
from django.core.exceptions import PermissionDenied,ValidationError
from django.urls import reverse
from django_tenants.utils import tenant_context
from access.services import create_member,assign_role,grant_branch_access,revoke_branch_access,create_branch
from sales.billing_setup import revise_posting_profile
from wholesale.services import save_customer
from wholesale.statements import invoice_statement
from . import test_collections as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class StatementTests(TransactionTestCase):
    def setUp(self):
        self.c=fixtures.CollectionTests();self.c.client=self.client;self.addCleanup(self.c.doCleanups);self.c.setUp();self.f=self.c.f;self.t=self.c.t
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def read(self,actor=None,**changes):return invoice_statement(actor or self.f.owner.pk,**(dict(branch_id=self.f.branch.pk,customer_id=self.t.r.row.order.customer_id)|changes))

    def test_actual_balances_filters_dates_corrections_pagination_and_no_writes(self):
        with tenant_context(self.f.a):
            first=self.c.collect();before=self.c.state();data=self.read(settlement='partial')
            self.assertEqual(data['summary'],dict(count=1,billed=200,collected=50,outstanding=150,overdue=0))
            self.assertEqual(self.c.state(),before);self.assertEqual(set(data['customer']),{'id','code','name'})
            with patch('wholesale.statements.timezone.localdate',return_value=self.c.invoice.due_on):
                self.assertEqual(self.read(due='today')['summary']['outstanding'],150);self.assertEqual(self.read(due='overdue')['summary']['count'],0)
            with patch('wholesale.statements.timezone.localdate',return_value=self.c.invoice.due_on+timedelta(days=1)):
                self.assertEqual(self.read(due='overdue')['summary']['overdue'],150)
            full=self.c.collect(proposed_amount='150.00',expected_open='150.00',reference='STATEMENT-FULL')
            self.assertEqual(self.read(settlement='paid')['summary']['outstanding'],0)
            self.assertEqual(self.read(due='future')['summary']['count'],0)
            self.c.inverse(full);self.assertEqual(self.read()['summary']['collected'],50)
            self.c.inverse(first);self.t.inverse(self.c.invoice)
            data=self.read(state='corrected');self.assertEqual(data['summary'],dict(count=1,billed=0,collected=0,outstanding=0,overdue=0))
            self.assertEqual(data['history'][0]['payable'],200)
            self.t.r.c.terms('100000')
            for i in range(21):
                row=self.t.r.c.draft();self.t.r.c.reserve(row);self.t.post(order_id=row.order_id)
            before=self.c.state()
            with CaptureQueriesContext(connection) as queries:data=self.read(state='all',page=1)
            self.assertEqual(data['summary']['count'],22);self.assertEqual(data['summary']['outstanding'],4200)
            self.assertEqual(len(data['history']),20);self.assertEqual(data['history'].paginator.num_pages,2)
            last=self.read(state='all',page=2);self.assertEqual(len(last['history']),2)
            self.assertFalse({r['id'] for r in data['history']} & {r['id'] for r in last['history']})
            self.assertEqual(len(self.read(state='all',page='invalid')['history']),20)
            self.assertEqual(self.c.state(),before)
            # No per-invoice receipt query; fixed aggregate/count/page SQL, not an N+1 loop.
            invoice_queries=[q['sql'] for q in queries if 'FROM "wholesale_tradeinvoice"' in q['sql']]
            self.assertEqual(len(invoice_queries),3)
            for changes in ({'state':'forged'},{'settlement':'forged'},{'due':'forged'}):
                with self.assertRaises(ValidationError):self.read(**changes)

    def test_current_branch_tenant_membership_sql_readonly_http_and_scope_forgery(self):
        with tenant_context(self.f.a):
            other=create_branch(self.f.owner.pk,code='STAT-HIDDEN',name='Hidden statement branch');grant_branch_access(self.f.owner.pk,user_id=self.f.owner.pk,branch_id=other.pk)
            self.t.r.c.terms('10000',[str(self.f.branch.pk),str(other.pk)])
            revise_posting_profile(self.f.owner.pk,**(self.t.mapping_values|dict(branch_id=other.pk,expected_version=0,operation_key=uuid.uuid4())))
            row=self.t.r.c.draft(branch_id=other.pk);self.t.r.c.reserve(row);hidden=self.t.post(branch_id=other.pk,order_id=row.order_id)
            actor=create_member(self.f.owner.pk,username='statement-accountant',password='Synthetic-Statement-2026!');assign_role(self.f.owner.pk,user_id=actor.pk,role_code='accountant');grant_branch_access(self.f.owner.pk,user_id=actor.pk,branch_id=self.f.branch.pk)
            before=self.c.state()
            with self.t.r.readonly_role():data=self.read(actor.pk)
            self.assertEqual(data['summary']['outstanding'],200);self.assertNotIn(hidden.pk,{r['id'] for r in data['history']})
            self.assertEqual(self.c.state(),before)
            with self.assertRaises(PermissionDenied):self.read(actor.pk,branch_id=other.pk,state='invalid')
            with self.assertRaises(PermissionDenied):self.read(self.f.cashier.pk)
            revoke_branch_access(self.f.owner.pk,user_id=actor.pk,branch_id=self.f.branch.pk)
            with self.assertRaises(PermissionDenied):self.read(actor.pk)
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):self.read()
        self.f.login();url=reverse('trade-statement',args=[self.f.branch.pk,self.t.r.row.order.customer_id])
        response=self.f.client.get(url,dict(branch=other.pk,customer=uuid.uuid4(),as_of='2100-01-01'),HTTP_HOST='a.r05.test')
        self.assertEqual(response.status_code,200);self.assertNotContains(response,str(hidden.pk));self.assertContains(response,'200.00 SAR')
        self.assertEqual(self.f.client.post(url,{},HTTP_HOST='a.r05.test').status_code,405)
        self.assertEqual(self.f.client.get(url+'?due=invalid',HTTP_HOST='a.r05.test').status_code,422)
        with tenant_context(self.f.a):
            old=self.t.r.c.t.t
            from wholesale.models import CustomerRevision
            profile=CustomerRevision.objects.filter(customer_id=self.t.r.row.order.customer_id).latest('version')
            save_customer(self.f.owner.pk,**old.values(customer_id=profile.customer_id,code=None,expected_version=profile.version,branch_ids=[str(other.pk)]))
            with self.assertRaises(PermissionDenied):self.read()
