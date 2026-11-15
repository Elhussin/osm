import uuid
from decimal import Decimal
from django.test import TransactionTestCase, override_settings, Client
from django.test.utils import CaptureQueriesContext
from django.db import connection
from django_tenants.utils import tenant_context
from access.models import AuditEvent
from access.services import revoke_branch_access
from finance.models import JournalEntry
from sales.models import CashPayment, CashPaymentReversal
from sales.payments import outstanding
from . import test_payments as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CashPaymentHttpTests(TransactionTestCase):
    def setUp(self):
        self.core=fixtures.CashPaymentTests(); self.core.client=self.client
        self.addCleanup(self.core.doCleanups); self.core.setUp()
        self.f=self.core.f; self.invoice=self.core.invoice
        self.path=f'/sales/invoices/{self.invoice.pk}/cash/'
        self.f.login('cashier')

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def values(self, **changes):
        return dict(shift_id=str(self.f.shift.pk), value='30.00', operation_key=str(uuid.uuid4()), reason='HIDDEN_CASH_REASON') | changes

    def post(self, data, path=None):
        return self.f.post(path or self.path,data)

    def test_collection_link_receipt_redaction_and_closed_shift_replay(self):
        self.assertContains(self.f.get(f'/sales/invoices/{self.invoice.pk}/'),'التحصيل وسجل الدفعات')
        self.assertContains(self.f.get(self.path),'115.00')
        data=self.values(); response=self.post(data)
        self.assertEqual(response.status_code,302)
        with tenant_context(self.f.a):
            payment=CashPayment.objects.get(); self.core.shift_action('submit_count','130')
        self.assertRedirects(self.post(data),response.url,fetch_redirect_response=False)
        receipt=self.f.get(response.url)
        self.assertContains(receipt,'سند قبض نقدي'); self.assertContains(receipt,'30.00')
        for hidden in ('HIDDEN_CASH_REASON',data['operation_key'],'Synthetic order customer','Synthetic receivable','prescription','عرض القيد المحاسبي'):
            self.assertNotContains(receipt,hidden)
        with tenant_context(self.f.a): self.assertEqual(CashPayment.objects.count(),1)
        self.assertEqual(response.url,f'/sales/payments/{payment.pk}/')

    def test_refund_permission_confirmation_receipt_and_repeated_post(self):
        response=self.post(self.values())
        with tenant_context(self.f.a): payment=CashPayment.objects.get()
        reverse=f'/sales/payments/{payment.pk}/reverse/'
        self.assertEqual(self.f.get(reverse).status_code,403)
        self.assertNotContains(self.f.get(response.url),'عكس التحصيل')
        with tenant_context(self.f.a): self.core.manager()
        self.assertContains(self.f.get(reverse),'تأكيد العكس ورد المبلغ')
        data=self.values(value='1.00'); response=self.post(data,reverse)
        self.assertEqual(response.status_code,302)
        receipt=self.f.get(response.url)
        self.assertContains(receipt,'سند رد نقدي'); self.assertContains(receipt,'30.00')
        self.assertNotContains(receipt,'HIDDEN_CASH_REASON')
        with tenant_context(self.f.a):
            reversal=CashPaymentReversal.objects.get(); self.assertEqual(outstanding(self.invoice),Decimal('115'))
            self.core.shift_action('submit_count','100')
        self.assertContains(receipt,str(reversal.pk))
        self.assertRedirects(self.post(data,reverse),response.url,fetch_redirect_response=False)
        original=self.f.get(f'/sales/payments/{payment.pk}/')
        self.assertContains(original,'معكوسة بالكامل'); self.assertContains(original,'30.00')

    def test_invalid_overpayment_forged_shift_and_server_selected_identity(self):
        for changes in (dict(value='116'),dict(value='0'),dict(value='1.001'),dict(shift_id=str(uuid.uuid4()))):
            data=self.values(**changes); response=self.post(data)
            self.assertEqual(response.status_code,422)
            self.assertContains(response,data['operation_key'],status_code=422)
        data=self.values(invoice_id=str(uuid.uuid4()),actor_id=str(self.f.owner.pk))
        self.assertEqual(self.post(data).status_code,302)
        with tenant_context(self.f.a):
            payment=CashPayment.objects.get()
            self.assertEqual((payment.invoice_id,payment.created_by_id),(self.invoice.pk,self.f.cashier.pk))

    def test_pending_handover_and_permissions_changed_after_form(self):
        self.assertEqual(self.f.get(self.path).status_code,200)
        with tenant_context(self.f.a): self.core.shift_action('request_handover','100',recipient_username=self.f.owner.username)
        self.assertEqual(self.post(self.values()).status_code,422)
        self.assertNotContains(self.f.get(self.path),'تسجيل التحصيل')
        with tenant_context(self.f.a):
            self.core.shift_action('cancel_handover')
            revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
        with CaptureQueriesContext(connection) as queries:
            response=self.f.get(self.path)
        self.assertEqual(response.status_code,403)
        self.assertFalse(any('sales_cashpayment' in query['sql'].lower() for query in queries))
        self.assertEqual(self.post(self.values()).status_code,403)

    def test_receipt_get_only_no_side_effects_unknown_and_cross_tenant(self):
        response=self.post(self.values())
        with tenant_context(self.f.a):
            before=(CashPayment.objects.count(),CashPaymentReversal.objects.count(),JournalEntry.objects.count(),AuditEvent.objects.count())
        for _ in range(2): self.assertEqual(self.f.get(response.url).status_code,200)
        self.assertEqual(self.post({},response.url).status_code,405)
        self.assertEqual(self.f.get(response.url+'refund/').status_code,404)
        self.assertEqual(self.f.get(f'/sales/payments/{uuid.uuid4()}/').status_code,404)
        self.assertEqual(self.f.client.get(response.url,HTTP_HOST='b.r05.test').status_code,403)
        with tenant_context(self.f.a):
            self.assertEqual((CashPayment.objects.count(),CashPaymentReversal.objects.count(),JournalEntry.objects.count(),AuditEvent.objects.count()),before)

    def test_history_scoped_pagination_and_conditional_ledger_link(self):
        with tenant_context(self.f.a):
            for _ in range(21): self.core.collect(value='1')
        response=self.f.get(self.path)
        self.assertEqual(response.context['page_obj'].paginator.count,21)
        self.assertEqual(len(response.context['page_obj']),20)
        self.assertContains(response,'id="listing"')
        response=self.f.get(self.path,{'page':2})
        self.assertEqual(len(response.context['page_obj']),1)
        receipt_id=response.context['page_obj'][0]['id']
        self.assertNotContains(self.f.get(f'/sales/payments/{receipt_id}/'),'عرض القيد المحاسبي')
        self.f.login('owner')
        self.assertContains(self.f.get(f'/sales/payments/{receipt_id}/'),'عرض القيد المحاسبي')

    def test_authenticated_csrf_and_no_unauthorized_source_disclosure(self):
        csrf=Client(enforce_csrf_checks=True)
        csrf.cookies=self.f.client.cookies.copy()
        response=csrf.get(self.path,HTTP_HOST='a.r05.test')
        data=self.values(operation_key=str(response.context['form'].initial['operation_key']))
        self.assertEqual(csrf.post(self.path,data,HTTP_HOST='a.r05.test').status_code,403)
        data['csrfmiddlewaretoken']=csrf.cookies['csrftoken'].value
        self.assertEqual(csrf.post(self.path,data,HTTP_HOST='a.r05.test').status_code,302)
        self.f.login('owner')
        self.assertNotContains(self.f.get(self.path),'data-cash-collection')  # owner is not current custodian
        self.assertEqual(self.post(self.values()).status_code,422)

    def test_reversed_financial_invoice_has_no_collectible_balance_or_form(self):
        with tenant_context(self.f.a): self.f.reverse_core(self.invoice)
        response=self.f.get(self.path)
        self.assertEqual(response.context['remaining'],Decimal('0.00'))
        self.assertContains(response,'المستند معكوس محاسبيًا ولا يقبل تحصيلًا جديدًا')
        self.assertNotContains(response,'data-cash-collection')
        self.assertEqual(self.post(self.values()).status_code,422)
        with tenant_context(self.f.a): self.assertFalse(CashPayment.objects.exists())
