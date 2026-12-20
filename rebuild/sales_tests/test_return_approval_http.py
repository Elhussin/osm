import uuid
from unittest.mock import patch
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import TransactionTestCase,Client,override_settings
from django.test.utils import CaptureQueriesContext
from django_tenants.utils import tenant_context
from access.models import AuditEvent,RoleAssignment
from access.services import revoke_branch_access,revoke_role
from finance.models import JournalEntry,JournalCounter
from inventory.models import StockBalance,StockMovement
from inventory.receiving import receive_stock
from sales.models import SaleReturn,SaleReturnLine
from sales.shifts import expected_cash
from sales.returns import post_sale_return
from . import test_returns as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ReturnApprovalHttpTests(TransactionTestCase):
    def setUp(self):
        self.core=fixtures.SaleReturnTests();self.core.client=self.client
        self.addCleanup(self.core.doCleanups);self.core.setUp();self.f=self.core.f
        self.f.login('cashier')
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    @property
    def review(self):return f'/sales/deliveries/{self.core.delivery.pk}/return-review/'
    @property
    def approve(self):return f'/sales/deliveries/{self.core.delivery.pk}/returns/approve/'
    def proposal(self):
        response=self.f.post(self.review,{'quantity_1':'1'})
        self.assertEqual(response.status_code,200)
        return response.context['approval_form'].initial['proposal']
    def values(self,token,**changes):
        return dict(proposal=token,shift_id=str(self.f.shift.pk),confirmed='on',reason='HIDDEN_UI_RETURN_REASON')|changes
    def counts(self):return (SaleReturn.objects.count(),SaleReturnLine.objects.count(),StockMovement.objects.count(),JournalEntry.objects.count(),AuditEvent.objects.count(),JournalCounter.objects.get().next_number)
    def multiple(self,n=2):
        receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,quantity=n,operation_key=uuid.uuid4(),reason='Synthetic UI return stock')
        self.core.core.source([self.core.core.row(quantity=n)]);self.core.core.pay()
        self.core.delivery=self.core.core.deliver(lines=[dict(position=1,quantity=n)])

    def test_review_approve_actual_stock_cash_source_and_redacted_readonly_detail(self):
        with tenant_context(self.f.a):before=self.counts()
        token=self.proposal()
        with tenant_context(self.f.a):self.assertEqual(self.counts(),before)
        response=self.f.post(self.approve,self.values(token,credit='9999',actor_id=str(self.f.owner.pk),delivery_id=str(uuid.uuid4())))
        self.assertEqual(response.status_code,302)
        detail=self.f.get(response.url);self.assertContains(detail,'مرتجع معتمد ورد نقدي محفوظ')
        for hidden in ('HIDDEN_UI_RETURN_REASON',token,'Synthetic order customer','Synthetic receivable','عرض القيد المحاسبي'):
            self.assertNotContains(detail,hidden)
        with tenant_context(self.f.a):
            document=SaleReturn.objects.get();self.assertEqual((document.created_by_id,document.delivery_id,document.credit),(self.f.cashier.pk,self.core.delivery.pk,115))
            self.assertEqual((StockBalance.objects.get().on_hand,expected_cash(self.f.shift)),(2,100));before=self.counts()
        self.assertEqual(self.f.post(response.url,{}).status_code,405)
        self.assertEqual(self.f.get(self.approve).status_code,405)
        self.assertEqual(self.f.get(response.url).status_code,200)
        with tenant_context(self.f.a):self.assertEqual(self.counts(),before)

    def test_confirmation_signature_actor_binding_and_invalid_shift_do_not_post(self):
        token=self.proposal()
        for changes in (dict(confirmed=''),dict(reason=''),dict(shift_id=str(uuid.uuid4()))):
            self.assertEqual(self.f.post(self.approve,self.values(token,**changes)).status_code,422)
        self.assertEqual(self.f.post(self.approve,self.values(token+'tampered')).status_code,422)
        self.f.login('owner')
        self.assertEqual(self.f.post(self.approve,self.values(token)).status_code,422)
        with tenant_context(self.f.a):self.assertFalse(SaleReturn.objects.exists())

    def test_expiry_only_new_requests_and_replay_after_correction_closed_shift(self):
        token=self.proposal();data=self.values(token)
        with patch('sales.return_proposals.MAX_AGE',-1):
            response=self.f.post(self.approve,data);self.assertEqual(response.status_code,422)
            self.assertNotContains(response,'إعادة محاولة الطلب نفسه',status_code=422)
        response=self.f.post(self.approve,data);self.assertEqual(response.status_code,302)
        with tenant_context(self.f.a):
            self.core.reverse(SaleReturn.objects.get());self.core.core.c.shift_action('submit_count','215');before=self.counts()
        with patch('sales.return_proposals.MAX_AGE',-1):
            self.assertRedirects(self.f.post(self.approve,data),response.url,fetch_redirect_response=False)
        self.assertEqual(self.f.post(self.approve,data|{'reason':'Different intent'}).status_code,422)
        with tenant_context(self.f.a):self.assertEqual(self.counts(),before)

    def test_intervening_return_invalidates_review_and_core_expected_version(self):
        with tenant_context(self.f.a):self.multiple()
        token=self.proposal()
        with tenant_context(self.f.a):
            self.core.post();before=self.counts()
            with self.assertRaises(ValidationError):
                post_sale_return(self.f.cashier.pk,delivery_id=self.core.delivery.pk,shift_id=self.f.shift.pk,lines=[dict(position=1,quantity=1)],
                    operation_key=uuid.uuid4(),reason='Synthetic stale source',expected_version=0)
        response=self.f.post(self.approve,self.values(token));self.assertEqual(response.status_code,422)
        self.assertContains(response,'أعد المعاينة',status_code=422)
        with tenant_context(self.f.a):self.assertEqual(self.counts(),before)
        self.assertEqual(self.f.post(self.approve,self.values(self.proposal())).status_code,302)

    def test_withdrawal_superuser_source_status_and_scope_denial(self):
        token=self.proposal()
        with tenant_context(self.f.a):
            self.f.cashier.is_superuser=True;self.f.cashier.save(update_fields=['is_superuser'])
            revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
        with CaptureQueriesContext(connection) as queries:response=self.f.post(self.approve,self.values(token))
        self.assertEqual(response.status_code,403)
        self.assertFalse(any('sales_cashpayment' in q['sql'].lower() for q in queries))
        self.f.login('owner')
        self.assertEqual(self.f.get(f'/sales/returns/{uuid.uuid4()}/').status_code,403)
        self.assertEqual(self.f.client.get(self.review,HTTP_HOST='b.r05.test').status_code,403)

    def test_changed_payment_or_corrected_delivery_after_review_rejected(self):
        token=self.proposal()
        with tenant_context(self.f.a):self.core.core.c.refund(self.core.payment);before=self.counts()
        self.assertEqual(self.f.post(self.approve,self.values(token)).status_code,422)
        with tenant_context(self.f.a):
            self.assertEqual(self.counts(),before);self.core.core.pay()
        token=self.proposal()
        with tenant_context(self.f.a):self.core.core.reverse(self.core.delivery);before=self.counts()
        self.assertEqual(self.f.post(self.approve,self.values(token)).status_code,422)
        with tenant_context(self.f.a):self.assertEqual(self.counts(),before)

    def test_correction_confirmation_lifo_replay_and_no_raw_audit_exposure(self):
        with tenant_context(self.f.a):self.multiple()
        first=self.f.post(self.approve,self.values(self.proposal()))
        second=self.f.post(self.approve,self.values(self.proposal()))
        self.assertNotContains(self.f.get(first.url),'تصحيح المرتجع كاملًا')
        path=second.url+'correct/'
        values=dict(shift_id=str(self.f.shift.pk),operation_key=str(uuid.uuid4()),reason='HIDDEN_UI_CORRECTION')
        self.assertEqual(self.f.post(path,values).status_code,422)
        values['confirmed']='on';response=self.f.post(path,values);self.assertEqual(response.status_code,302)
        self.assertContains(self.f.get(response.url),'تصحيح محفوظ واستلام نقد')
        self.assertNotContains(self.f.get(response.url),'HIDDEN_UI_CORRECTION')
        with tenant_context(self.f.a):
            self.core.core.c.shift_action('submit_count','330');before=self.counts()
        self.assertRedirects(self.f.post(path,values),response.url,fetch_redirect_response=False)
        self.assertEqual(self.f.get(response.url+'correct/').status_code,403)
        self.assertContains(self.f.get(second.url),'عرض التصحيح المحفوظ')
        with tenant_context(self.f.a):self.assertEqual(self.counts(),before)

    def test_readonly_role_history_ledger_permission_and_no_ledger_queries_for_cashier(self):
        response=self.f.post(self.approve,self.values(self.proposal()))
        with CaptureQueriesContext(connection) as queries:detail=self.f.get(response.url)
        self.assertNotContains(detail,'عرض القيد المحاسبي')
        self.assertFalse(any('finance_journal' in q['sql'].lower() for q in queries))
        self.f.login('owner');self.assertContains(self.f.get(response.url),'عرض القيد المحاسبي')
        with tenant_context(self.f.a):
            assignment=RoleAssignment.objects.get(user=self.f.cashier,role_id='branch_manager',branch=self.f.branch)
            revoke_role(self.f.owner.pk,assignment_id=assignment.pk)
        self.f.login('cashier')
        self.assertEqual(self.f.get(response.url).status_code,200)
        self.assertNotContains(self.f.get(response.url),'تصحيح المرتجع كاملًا')
        self.assertEqual(self.f.get(response.url+'correct/').status_code,403)
        self.assertEqual(self.f.post(self.approve,self.values('bad')).status_code,403)

    def test_history_scoped_21_records_20_per_page_no_writes(self):
        with tenant_context(self.f.a):
            self.multiple(21)
            for _ in range(21):self.core.post()
            before=self.counts()
        path=f'/sales/invoices/{self.core.core.invoice.pk}/returns/'
        response=self.f.get(path);self.assertEqual((response.context['history'].paginator.count,len(response.context['history'])),(21,20))
        response=self.f.get(path,{'page':2});self.assertEqual(len(response.context['history']),1)
        self.assertContains(response,'صفحات سجل المرتجعات')
        with tenant_context(self.f.a):self.assertEqual(self.counts(),before)

    def test_authenticated_csrf_approval_and_correction_positive_flow(self):
        csrf=Client(enforce_csrf_checks=True);csrf.cookies=self.f.client.cookies.copy()
        csrf.get(self.review,HTTP_HOST='a.r05.test')
        response=csrf.post(self.review,{'quantity_1':'1','csrfmiddlewaretoken':csrf.cookies['csrftoken'].value},HTTP_HOST='a.r05.test')
        token=response.context['approval_form'].initial['proposal'];data=self.values(token)
        self.assertEqual(csrf.post(self.approve,data,HTTP_HOST='a.r05.test').status_code,403)
        data['csrfmiddlewaretoken']=csrf.cookies['csrftoken'].value
        response=csrf.post(self.approve,data,HTTP_HOST='a.r05.test');self.assertEqual(response.status_code,302)
        path=response.url+'correct/';response=csrf.get(path,HTTP_HOST='a.r05.test')
        values=dict(shift_id=str(self.f.shift.pk),confirmed='on',reason='Synthetic csrf correction',operation_key=str(response.context['form'].initial['operation_key']))
        self.assertEqual(csrf.post(path,values,HTTP_HOST='a.r05.test').status_code,403)
        values['csrfmiddlewaretoken']=csrf.cookies['csrftoken'].value
        self.assertEqual(csrf.post(path,values,HTTP_HOST='a.r05.test').status_code,302)
