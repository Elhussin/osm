import uuid
from django.db import connection
from django.test import TransactionTestCase,override_settings,Client
from django.test.utils import CaptureQueriesContext
from django_tenants.utils import tenant_context
from access.models import AuditEvent
from access.services import assign_role,revoke_branch_access
from finance.models import JournalEntry
from inventory.models import StockMovement
from sales.models import SaleDelivery,CashPayment,CashPaymentReversal
from . import test_deliveries as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ReturnReviewHttpTests(TransactionTestCase):
    def setUp(self):
        self.core=fixtures.SaleDeliveryTests();self.core.client=self.client
        self.addCleanup(self.core.doCleanups);self.core.setUp();self.f=self.core.f
        with tenant_context(self.f.a):self.payment=self.core.pay();self.delivery=self.core.deliver()
        self.f.login('owner');self.path=f'/sales/deliveries/{self.delivery.pk}/return-review/'

    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    def counts(self):return (AuditEvent.objects.count(),JournalEntry.objects.count(),StockMovement.objects.count(),SaleDelivery.objects.count(),CashPayment.objects.count(),CashPaymentReversal.objects.count())

    def test_preview_exact_credit_no_writes_forged_money_and_source_ignored(self):
        with tenant_context(self.f.a):before=self.counts()
        self.assertContains(self.f.get(f'/sales/deliveries/{self.delivery.pk}/'),'مراجعة مرتجع جزئي')
        response=self.f.post(self.path,dict(quantity_1='1',price='999999',vat='0',credit='999',actor_id=str(self.f.cashier.pk),delivery_id=str(uuid.uuid4())))
        self.assertEqual(response.status_code,200);result=response.context['data']['result']
        self.assertEqual((result['totals']['credit'],result['cash_refundable']),('115.00','115.00'))
        self.assertContains(response,'معاينة فقط')
        for hidden in ('Synthetic order customer','Synthetic receivable','payload_digest','prescription'):
            self.assertNotContains(response,hidden)
        self.assertEqual(self.f.client.put(self.path,HTTP_HOST='a.r05.test').status_code,405)
        with tenant_context(self.f.a):self.assertEqual(self.counts(),before)

    def test_refunded_payment_cannot_create_cashback_and_invalid_selection_no_writes(self):
        with tenant_context(self.f.a):self.core.c.manager();self.core.c.refund(self.payment);before=self.counts()
        response=self.f.post(self.path,{'quantity_1':'1'})
        self.assertEqual(response.context['data']['result']['cash_refundable'],'0.00')
        for value in ('','0','-1','1.0','2'):
            self.assertEqual(self.f.post(self.path,{'quantity_1':value}).status_code,422)
        with tenant_context(self.f.a):self.assertEqual(self.counts(),before)

    def test_cashier_permission_withdrawal_superuser_and_unknown_tenant_scope(self):
        self.f.login('cashier')
        with CaptureQueriesContext(connection) as queries:response=self.f.get(self.path)
        self.assertEqual(response.status_code,403)
        self.assertFalse(any('sales_cashpayment' in q['sql'].lower() for q in queries))
        with tenant_context(self.f.a):
            self.core.c.manager();self.f.cashier.is_superuser=True;self.f.cashier.save(update_fields=['is_superuser'])
        self.assertEqual(self.f.get(self.path).status_code,200)
        with tenant_context(self.f.a):revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
        self.assertEqual(self.f.post(self.path,{'quantity_1':'1'}).status_code,403)
        self.f.login('owner')
        self.assertEqual(self.f.get(f'/sales/deliveries/{uuid.uuid4()}/return-review/').status_code,403)
        self.assertEqual(self.f.client.get(self.path,HTTP_HOST='b.r05.test').status_code,403)

    def test_corrected_delivery_and_correction_document_are_conflicts(self):
        with tenant_context(self.f.a):correction=self.core.reverse(self.delivery)
        self.assertEqual(self.f.get(self.path).status_code,409)
        self.assertEqual(self.f.get(f'/sales/deliveries/{correction.pk}/return-review/').status_code,409)
        self.assertNotContains(self.f.get(f'/sales/deliveries/{self.delivery.pk}/'),'مراجعة مرتجع جزئي')

    def test_csrf_required_and_partial_delivery_cap(self):
        from inventory.receiving import receive_stock
        with tenant_context(self.f.a):
            receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,quantity=2,operation_key=uuid.uuid4(),reason='Synthetic return review stock')
            self.core.source([self.core.row(quantity=2)]);self.core.pay();delivery=self.core.deliver()
        path=f'/sales/deliveries/{delivery.pk}/return-review/'
        csrf=Client(enforce_csrf_checks=True);csrf.cookies=self.f.client.cookies.copy()
        csrf.get(path,HTTP_HOST='a.r05.test')
        self.assertEqual(csrf.post(path,{'quantity_1':'1'},HTTP_HOST='a.r05.test').status_code,403)
        values=dict(quantity_1='1',csrfmiddlewaretoken=csrf.cookies['csrftoken'].value)
        response=csrf.post(path,values,HTTP_HOST='a.r05.test');self.assertEqual(response.status_code,200)
        self.assertEqual(response.context['data']['result']['totals']['credit'],'115.00')
        values['quantity_1']='2';self.assertEqual(csrf.post(path,values,HTTP_HOST='a.r05.test').status_code,422)
