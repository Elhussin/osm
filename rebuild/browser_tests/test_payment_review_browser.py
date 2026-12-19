import uuid
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright, expect
from purchasing.models import PurchaseInvoice
from purchasing.payment_sources import revise_payment_source
from . import test_payment_sources_browser as fixtures


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PaymentReviewBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.PaymentSourcesBrowserTests.sign_in
    snapshot=fixtures.PaymentSourcesBrowserTests.snapshot
    def setUp(self):
        fixtures.PaymentSourcesBrowserTests.setUp(self)
        with tenant_context(self.company):
            actor=get_user_model().objects.get(username='owner').pk
            self.invoice_id=PurchaseInvoice.objects.get(reference='UI-OPEN').pk
            for kind,code in [('bank','1600'),('treasury','1601')]:
                revise_payment_source(actor,branch_id=self.branch_id,source_kind=kind,expected_version=0,
                    state='configured',account_code=code,operation_key=uuid.uuid4(),reason='Synthetic review source')
        connection.set_schema_to_public()
    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    async def test_desktop_phone_nojs_partial_full_review_without_finalization(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            for phone in (False,True):
                context=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},
                    java_script_enabled=not phone)
                page=await context.new_page();await self.sign_in(page);suffix='phone' if phone else 'desktop'
                await page.goto(self.live_server_url+f'/purchases/{self.branch_id}/invoices/{self.invoice_id}/')
                await page.get_by_role('link',name='تجهيز سداد المورد',exact=True).click()
                await page.get_by_label('مصدر الدفعة المقترحة',exact=True).select_option('bank')
                await page.get_by_label('مبلغ الدفعة المقترحة',exact=True).fill('4.56')
                await page.get_by_label('مرجع الدفعة المقترحة',exact=True).fill('SYNTHETIC-REVIEW')
                await page.get_by_label('سبب الدفعة المقترحة',exact=True).fill('مراجعة دفعة تجريبية غير مرحّلة')
                await page.get_by_role('button',name='مراجعة الدفعة دون ترحيل',exact=True).click()
                await expect(page.get_by_role('heading',name='مراجعة الدفعة المقترحة',exact=True)).to_be_visible()
                await expect(page.get_by_role('main')).to_contain_text('4.56 SAR')
                await expect(page.get_by_role('main')).to_contain_text('لا توجد قيود مسجلة لهذا الحساب')
                await expect(page.get_by_role('button',name='اعتماد السداد',exact=True)).to_have_count(0)
                await self.snapshot(page,f'supplier-payment-review-partial-{suffix}.png',phone)
                await page.get_by_label('مصدر الدفعة المقترحة',exact=True).select_option('treasury')
                await page.get_by_label('مبلغ الدفعة المقترحة',exact=True).fill('11.50')
                await page.get_by_role('button',name='مراجعة الدفعة دون ترحيل',exact=True).click()
                await expect(page.get_by_role('main')).to_contain_text('11.50 SAR')
                await self.snapshot(page,f'supplier-payment-review-full-{suffix}.png',phone)
                await context.close()
            await browser.close()
