import copy
import time
import uuid
from unittest.mock import patch
from django.core.exceptions import ValidationError
from django.db import connection,transaction,IntegrityError
from django.test import TransactionTestCase,Client,override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.services import assign_role,revoke_branch_access,transfer_ownership
from finance.setup_services import change_period
from inventory.models import StockBalance,CostOpening
from inventory.opening_read import opening_detail,opening_history
from inventory.opening_proposals import make_token,read_token
from inventory.opening_posting import post_opening,reverse_opening
from inventory.receiving import receive_stock
from inventory_tests import test_opening_posting as fixtures
from workspace_tests.test_workspace import PASSWORD


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class OpeningWorkspaceTests(TransactionTestCase):
    def setUp(self):
        self.core=fixtures.OpeningPostingTests();self.core.client=self.client
        self.addCleanup(self.core.doCleanups);self.core.setUp();self.f=self.core.f
        self.f.login();self.client=self.f.client;self.branch=self.f.branch.pk

    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def url(self,name,source=None,branch=None):return reverse(name,args=[branch or self.branch]+([source] if source else []))
    def get(self,name,source=None,**kwargs):return self.client.get(self.url(name,source),HTTP_HOST='a.r05.test',**kwargs)
    def post(self,name,body,source=None):return self.client.post(self.url(name,source),body,HTTP_HOST='a.r05.test')
    def counts(self):return self.core.counts()
    def review_data(self,response=None):
        response=response or self.get('cost-opening-review');self.assertEqual(response.status_code,200)
        form=response.context['form']
        body=dict(proposal=form['proposal'].value(),effective_on=timezone.localdate().isoformat(),reason='HIDDEN_SOURCE_REASON')
        for row in form.rows:body[row['value'].name]='17.03';body[row['zero'].name]=''
        return body
    def preview(self,**changes):
        body=self.review_data();body.update(changes)
        response=self.post('cost-opening-review',body);self.assertEqual(response.status_code,200)
        return dict(proposal=response.context['form']['proposal'].value(),confirmed='on')
    def approve(self,body=None):
        response=self.post('cost-opening-approve',body or self.preview());self.assertEqual(response.status_code,302)
        with tenant_context(self.f.a):return CostOpening.objects.filter(reverses__isnull=True).latest('created_at')
    def correction_data(self,row):
        response=self.get('cost-opening-detail',row.pk);self.assertEqual(response.status_code,200)
        return dict(proposal=response.context['form']['proposal'].value(),reason='Synthetic correction',confirmed='on')

    def test_composed_review_approval_reconciliation_correction_resume_and_historical_receipt(self):
        with tenant_context(self.f.a):before=self.counts()
        approval=self.preview()
        with tenant_context(self.f.a):self.assertEqual(self.counts(),before)
        row=self.approve(approval);page=self.get('cost-opening-detail',row.pk)
        self.assertTrue(page.context['source_match']);self.assertTrue(page.context['ledger_match']);self.assertTrue(page.context['stock_match'])
        self.assertContains(page,'حركات المخزون والحجز ما زالت متوقفة')
        with tenant_context(self.f.a):
            data=opening_detail(self.f.owner.pk,branch_id=self.branch,opening_id=row.pk)
            with CaptureQueriesContext(connection) as queries:repr(data)
            self.assertEqual(len(queries),0);before=self.counts()
            with self.assertRaises(IntegrityError),transaction.atomic():
                receive_stock(self.f.owner.pk,branch_id=self.branch,variant_id=self.f.variant.pk,quantity=1,
                    operation_key=uuid.uuid4(),reason='Frozen source negative control')
            self.assertEqual(self.counts(),before)
        correction=self.correction_data(row)
        self.assertEqual(self.post('cost-opening-correct',correction,row.pk).status_code,302)
        page=self.get('cost-opening-detail',row.pk)
        self.assertEqual(page.context['pool_value'],0);self.assertEqual(page.context['ledger_net'],0)
        self.assertTrue(page.context['ledger_match']);self.assertIsNone(page.context['stock_match']);self.assertIsNone(page.context['form'])
        with tenant_context(self.f.a):
            receive_stock(self.f.owner.pk,branch_id=self.branch,variant_id=self.f.variant.pk,quantity=1,
                operation_key=uuid.uuid4(),reason='Unvalued operations resumed')
        later=self.approve();self.assertNotEqual(row.pk,later.pk)
        with tenant_context(self.f.a):before=self.counts()
        self.assertEqual(self.post('cost-opening-approve',approval).status_code,302)
        self.assertEqual(self.post('cost-opening-correct',correction,row.pk).status_code,302)
        with tenant_context(self.f.a):self.assertEqual(self.counts(),before)
        page=self.get('cost-opening-detail',row.pk)
        self.assertEqual(page.context['active_id'],later.pk);self.assertContains(page,'حركات المخزون والحجز ما زالت متوقفة')

    def test_zero_explanations_invalid_values_full_field_bound_and_no_preview_writes(self):
        body=self.review_data();value_key=next(k for k in body if k.startswith('value_'));zero_key=next(k for k in body if k.startswith('zero_'))
        with tenant_context(self.f.a):before=self.counts()
        for value in ('','1e2','-1.00','1.234','0.00'):
            self.assertEqual(self.post('cost-opening-review',body|{value_key:value}).status_code,422)
        zero=body|{value_key:'0.00',zero_key:'Approved synthetic free stock'}
        page=self.post('cost-opening-review',zero);self.assertEqual(page.status_code,200)
        approval=dict(proposal=page.context['form']['proposal'].value(),confirmed='on')
        # More than1000 fields parses, but the explicit global cap still rejects excess.
        self.assertEqual(self.post('cost-opening-review',body|{f'extra_{i}':'x' for i in range(1000)}).status_code,200)
        self.assertEqual(self.post('cost-opening-review',{f'extra_{i}':'x' for i in range(1101)}).status_code,400)
        with tenant_context(self.f.a):self.assertEqual(self.counts(),before)
        row=self.approve(approval);page=self.get('cost-opening-detail',row.pk)
        self.assertEqual(page.context['pool_value'],0);self.assertIsNone(page.context['original_journal'])
        self.assertTrue(page.context['source_match']);self.assertTrue(page.context['ledger_match'])
        self.assertContains(page,'افتتاح صفري؛ لا قيد مالي')

    def test_tampered_expired_cross_actor_and_completed_expired_recovery(self):
        approval=self.preview()
        self.assertEqual(self.post('cost-opening-approve',approval|{'proposal':approval['proposal']+'x'}).status_code,422)
        self.assertEqual(self.post('cost-opening-approve',{'proposal':approval['proposal']}).status_code,422)
        with tenant_context(self.f.a):
            envelope=read_token(self.f.owner.pk,self.branch,'post',approval['proposal']);before=self.counts()
            with patch('django.core.signing.time.time',return_value=time.time()-901):
                old=make_token(self.f.owner.pk,self.branch,'post',envelope['data'],key=envelope['key'])
        self.assertEqual(self.post('cost-opening-approve',approval|{'proposal':old}).status_code,422)
        with tenant_context(self.f.a):self.assertEqual(self.counts(),before)
        row=self.approve(approval)
        with tenant_context(self.f.a):
            change_period(self.f.owner.pk,period_id=self.f.period.pk,action='close',expected_version=1,
                operation_key=uuid.uuid4(),reason='Synthetic closed after acceptance');before=self.counts()
        self.assertEqual(self.post('cost-opening-approve',approval|{'proposal':old}).status_code,302)
        with tenant_context(self.f.a):self.assertEqual(self.counts(),before)
        self.assertEqual(self.get('cost-opening-approve').status_code,405)

    def test_stale_snapshot_and_post_preview_fail_without_automatic_refresh(self):
        body=self.review_data()
        with tenant_context(self.f.a):
            receive_stock(self.f.owner.pk,branch_id=self.branch,variant_id=self.f.variant.pk,quantity=1,
                operation_key=uuid.uuid4(),reason='Synthetic changed after initial screen');before=self.counts()
        self.assertEqual(self.post('cost-opening-review',body).status_code,422)
        with tenant_context(self.f.a):self.assertEqual(self.counts(),before)
        approval=self.preview()
        with tenant_context(self.f.a):self.core.core.block(1);before=self.counts()
        self.assertEqual(self.post('cost-opening-approve',approval).status_code,422)
        with tenant_context(self.f.a):self.assertEqual(self.counts(),before)

    def test_reader_stock_separation_and_live_branch_tenant_ownership_denial(self):
        approval=self.preview();row=self.approve(approval)
        with tenant_context(self.f.a):
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
            self.f.cashier.is_superuser=True;self.f.cashier.save(update_fields=['is_superuser'])
        self.f.login('cashier');self.client=self.f.client
        with CaptureQueriesContext(connection) as queries:page=self.get('cost-opening-detail',row.pk)
        self.assertEqual(page.status_code,200);self.assertIsNone(page.context['form']);self.assertFalse(page.context['stock_visible'])
        self.assertFalse(any('inventory_stockbalance' in q['sql'].lower() or 'inventory_stockposition' in q['sql'].lower() for q in queries))
        self.assertEqual(self.get('cost-opening-review').status_code,403)
        self.assertEqual(self.post('cost-opening-approve',approval).status_code,403)
        with tenant_context(self.f.a):revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.branch)
        with CaptureQueriesContext(connection) as queries:page=self.get('cost-openings')
        self.assertEqual(page.status_code,403);self.assertFalse(any('inventory_costopening' in q['sql'].lower() for q in queries))
        foreign=Client();foreign.cookies=self.client.cookies.copy()
        self.assertEqual(foreign.get(self.url('cost-openings'),HTTP_HOST='b.r05.test').status_code,403)
        self.f.login();self.client=self.f.client
        with tenant_context(self.f.a):transfer_ownership(self.f.owner.pk,new_owner_id=self.f.cashier.pk,password=PASSWORD)
        with CaptureQueriesContext(connection) as queries:page=self.post('cost-opening-approve',approval)
        self.assertEqual(page.status_code,403);self.assertFalse(any('inventory_costopening' in q['sql'].lower() for q in queries))
        self.f.login('cashier');self.client=self.f.client
        self.assertEqual(self.post('cost-opening-approve',approval).status_code,422)
        self.assertEqual(self.client.get(self.url('cost-openings',branch=uuid.uuid4()),HTTP_HOST='a.r05.test').status_code,403)

    def test_authenticated_csrf_approval_and_correction(self):
        strict=Client(enforce_csrf_checks=True);strict.cookies=self.client.cookies.copy();self.client=strict
        body=self.review_data();csrf=self.client.cookies['csrftoken'].value
        with tenant_context(self.f.a):before=self.counts()
        self.assertEqual(self.post('cost-opening-review',body).status_code,403)
        page=self.post('cost-opening-review',body|{'csrfmiddlewaretoken':csrf});self.assertEqual(page.status_code,200)
        approval=dict(proposal=page.context['form']['proposal'].value(),confirmed='on')
        self.assertEqual(self.post('cost-opening-approve',approval).status_code,403)
        with tenant_context(self.f.a):self.assertEqual(self.counts(),before)
        row=self.approve(approval|{'csrfmiddlewaretoken':csrf});correction=self.correction_data(row)
        self.assertEqual(self.post('cost-opening-correct',correction,row.pk).status_code,403)
        self.assertEqual(self.post('cost-opening-correct',correction|{'csrfmiddlewaretoken':csrf},row.pk).status_code,302)

    def test_history_twenty_rows_redaction_materialization_and_unknown_source(self):
        with tenant_context(self.f.a):
            for _ in range(21):
                values=self.core.values();values['values'][0].update(value='0.00',zero_reason='Explicit zero')
                row=post_opening(self.f.owner.pk,**values)
                reverse_opening(self.f.owner.pk,branch_id=self.branch,opening_id=row.pk,effective_on=timezone.localdate(),
                    operation_key=uuid.uuid4(),reason='Synthetic history correction')
            before=self.counts();first=opening_history(self.f.owner.pk,branch_id=self.branch)
            second=opening_history(self.f.owner.pk,branch_id=self.branch,page=2)
            self.assertEqual((first['history'].paginator.count,len(first['history']),len(second['history'])),(21,20,1))
            with CaptureQueriesContext(connection) as queries:repr(first);repr(second)
            self.assertEqual(len(queries),0);self.assertNotIn('operation_key',str(first));self.assertNotIn('payload_digest',str(first))
            self.assertEqual(self.counts(),before)
        self.assertEqual(self.get('cost-opening-detail',uuid.uuid4()).status_code,403)

    def test_reconciliation_detects_trusted_offline_quantity_drift(self):
        row=self.approve()
        with tenant_context(self.f.a),transaction.atomic():
            balance=StockBalance.objects.get(branch_id=self.branch)
            # Negative control on this disposable tenant only, never a supported stock writer.
            with connection.cursor() as cursor:cursor.execute('ALTER TABLE inventory_stockbalance DISABLE TRIGGER inventory_opening_balance_fence')
            try:
                StockBalance.objects.filter(pk=balance.pk).update(on_hand=balance.on_hand+1)
                data=opening_detail(self.f.owner.pk,branch_id=self.branch,opening_id=row.pk)
                self.assertFalse(data['stock_match']);self.assertTrue(data['ledger_match']);self.assertTrue(data['source_match'])
                StockBalance.objects.filter(pk=balance.pk).update(on_hand=balance.on_hand)
            finally:
                with connection.cursor() as cursor:
                    cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
                    cursor.execute('SET CONSTRAINTS ALL DEFERRED')
                    cursor.execute('ALTER TABLE inventory_stockbalance ENABLE TRIGGER inventory_opening_balance_fence')
