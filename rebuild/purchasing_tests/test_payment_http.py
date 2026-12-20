import uuid
from decimal import Decimal
from django.db import connection
from django.test import TransactionTestCase,override_settings,Client
from django.urls import reverse
from django_tenants.utils import tenant_context
from access.services import assign_role
from purchasing.models import SupplierPayment
from purchasing.payments import paid_amount
from . import test_payments as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SupplierPaymentHttpTests(TransactionTestCase):
    def setUp(self):
        self.base=fixtures.SupplierPaymentTests();self.base.client=self.client
        self.addCleanup(self.base.doCleanups);self.base.setUp();self.f=self.base.f;self.invoice=self.base.core.invoice
        self.f.login();self.client=Client(enforce_csrf_checks=True);self.client.cookies=self.f.client.cookies.copy()
        self.entry=reverse('supplier-payment-prepare',args=[self.f.branch.pk,self.invoice.pk])
        self.confirm=reverse('supplier-payment-confirm',args=[self.f.branch.pk,self.invoice.pk])
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def get(self,url):return self.client.get(url,HTTP_HOST='a.r05.test')
    def post(self,url,body):return self.client.post(url,body,HTTP_HOST='a.r05.test')
    def review(self):
        self.get(self.entry);csrf=self.client.cookies['csrftoken'].value
        response=self.post(self.entry,dict(source_kind='bank',proposed_amount='4.56',reference='<b>SYNTHETIC-PAY</b>',
            reason='Synthetic confirmed payment',csrfmiddlewaretoken=csrf))
        self.assertEqual(response.status_code,200);self.assertContains(response,'اعتماد السداد')
        return response.context['confirm_form'].initial['review_token'],csrf

    def test_csrf_tamper_stale_review_real_confirmation_receipt_and_correction(self):
        token,csrf=self.review();body=dict(review_token=token,confirmed='on',csrfmiddlewaretoken=csrf)
        self.assertEqual(self.post(self.confirm,{'review_token':token,'confirmed':'on'}).status_code,403)
        self.assertEqual(self.post(self.confirm,body|{'review_token':token+'x'}).status_code,422)
        with tenant_context(self.f.a):self.base.core.fund('1.00')
        self.assertEqual(self.post(self.confirm,body).status_code,422)
        with tenant_context(self.f.a):self.assertEqual(SupplierPayment.objects.count(),0)
        token,csrf=self.review();body=dict(review_token=token,confirmed='on',csrfmiddlewaretoken=csrf,actor_id=str(self.f.cashier.pk))
        response=self.post(self.confirm,body);self.assertEqual(response.status_code,302)
        receipt=self.get(response.url);self.assertContains(receipt,'&lt;b&gt;SYNTHETIC-PAY&lt;/b&gt;',html=False)
        with tenant_context(self.f.a):
            row=SupplierPayment.objects.get();self.assertEqual(row.created_by_id,self.f.owner.pk)
            self.assertEqual(paid_amount(self.invoice.pk),Decimal('4.56'))
            entry_id=row.posted_entry.pk
        journal=self.get(reverse('journal-entry',args=[entry_id]))
        self.assertContains(journal,'قيد سداد مورد')
        self.assertNotContains(journal,'اعتماد العكس')
        self.assertEqual(self.post(reverse('journal-reverse',args=[entry_id]),
            dict(entry_date='2026-11-29',operation_key=str(uuid.uuid4()),reason='Denied generic view',csrfmiddlewaretoken=csrf)).status_code,403)
        self.assertEqual(self.post(self.confirm,body).url,response.url)
        self.assertEqual(self.get(self.confirm).status_code,405)
        invoice_page=self.get(reverse('purchase-invoice-detail',args=[self.f.branch.pk,self.invoice.pk]))
        self.assertContains(invoice_page,'صحح سندات السداد القائمة')
        correction=receipt.context['correction_form']
        undo=dict(reference='SYNTHETIC-CANCEL',reason='Synthetic actual cancellation',operation_key=str(correction.initial['operation_key']),confirmed='on')
        url=reverse('supplier-payment-correct',args=[self.f.branch.pk,row.pk])
        self.assertEqual(self.post(url,undo).status_code,403)
        undo['csrfmiddlewaretoken']=self.client.cookies['csrftoken'].value
        result=self.post(url,undo);self.assertEqual(result.status_code,302)
        self.assertContains(self.get(result.url),'سند تصحيح سداد المورد')
        self.assertEqual(self.post(url,undo).url,result.url)
        with tenant_context(self.f.a):
            self.assertEqual(SupplierPayment.objects.count(),2);self.assertEqual(paid_amount(self.invoice.pk),Decimal('0.00'))

    def test_actor_bound_review_accountant_direct_record_and_current_permissions(self):
        token,_=self.review()
        with tenant_context(self.f.a):assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
        self.f.login('cashier');self.client=Client(enforce_csrf_checks=True);self.client.cookies=self.f.client.cookies.copy()
        self.get(self.entry);csrf=self.client.cookies['csrftoken'].value
        self.assertEqual(self.post(self.confirm,dict(review_token=token,confirmed='on',csrfmiddlewaretoken=csrf)).status_code,403)
        token,csrf=self.review()
        result=self.post(self.confirm,dict(review_token=token,confirmed='on',csrfmiddlewaretoken=csrf));self.assertEqual(result.status_code,302)
        with tenant_context(self.f.a):self.assertEqual(SupplierPayment.objects.get().created_by_id,self.f.cashier.pk)
