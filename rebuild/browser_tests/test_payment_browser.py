import uuid
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright, expect
from sales.billing_setup import revise_posting_profile
from sales.documents import prepare_invoice_document
from sales.invoices import post_invoice
from sales.models import SaleOrder
from finance_tests.test_fiscal import data
from . import test_billing_browser as fixtures
from . import test_tax_browser as tax_fixture
from .test_workspace_browser import ARTIFACTS


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'], SECURE_SSL_REDIRECT=False,
                   DEBUG=False, PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CashPaymentBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.BillingPreparationBrowserTests.sign_in

    def setUp(self):
        with patch.object(tax_fixture,'data',return_value=data(commercial_registration='1010101010')):
            fixtures.BillingPreparationBrowserTests.setUp(self)
        with tenant_context(self.company):
            owner=get_user_model().objects.get(username='owner')
            revise_posting_profile(owner.pk,branch_id=self.branch_id,expected_version=0,valid_from=timezone.localdate(),state='enabled',
                receivable_code='1200',revenue_code='4000',vat_payable_code='2100',rounding_code='5900',
                operation_key=uuid.uuid4(),reason='Synthetic cash UI setup')
            order=SaleOrder.objects.get(pk=self.order_id)
            document=prepare_invoice_document(owner.pk,order_id=order.pk,expected_version=0,expected_order_version=order.version,
                kind='simplified',buyer={},operation_key=uuid.uuid4(),reason='Synthetic cash UI document')
            with patch('sales.invoices._require_activation'):
                self.invoice=post_invoice(owner.pk,order_id=order.pk,expected_version=order.version,document_revision_id=document.pk,
                    operation_key=uuid.uuid4(),reason='Synthetic cash UI financial source')

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    async def workflow(self,page,suffix,js):
        await self.sign_in(page)
        await page.goto(self.live_server_url+f'/sales/invoices/{self.invoice.pk}/')
        await page.get_by_role('link',name='التحصيل وسجل الدفعات',exact=True).click()
        await expect(page.get_by_role('heading',name='التحصيل النقدي',level=1)).to_be_visible()
        self.assertLessEqual(await page.locator('body').evaluate('el => el.scrollWidth'),1440 if js else 390)
        await page.screenshot(path=str(ARTIFACTS/f'cash-collection-{suffix}.png'),full_page=True)
        await page.get_by_label('وردية الصندوق',exact=True).select_option(str(self.shift.pk))
        await page.get_by_label('المبلغ النقدي (SAR)',exact=True).fill('30.00')
        await page.get_by_label('سبب التحصيل',exact=True).fill('HIDDEN_BROWSER_CASH_REASON')
        await page.get_by_role('button',name='تسجيل التحصيل',exact=True).click()
        await expect(page.get_by_role('heading',name='سند قبض نقدي',level=1)).to_be_visible()
        receipt=page.get_by_role('article',name='السند النقدي')
        await expect(receipt).to_contain_text('30.00')
        for private in ('HIDDEN_BROWSER_CASH_REASON','عميل طلب تجريبي','Synthetic billing 1200','Synthetic cash'):
            await expect(receipt).not_to_contain_text(private)
        self.assertLessEqual(await page.locator('body').evaluate('el => el.scrollWidth'),1440 if js else 390)
        await page.screenshot(path=str(ARTIFACTS/f'cash-receipt-{suffix}.png'),full_page=True)
        if js:
            await page.evaluate('() => { window.__cashPrints=0; window.print=() => { window.__cashPrints += 1; }; }')
            self.assertEqual(await page.evaluate('window.__cashPrints'),0)
            await page.get_by_role('button',name='طباعة السند',exact=True).click()
            self.assertEqual(await page.evaluate('window.__cashPrints'),1)
            await page.emulate_media(media='print')
            await expect(page.locator('.sidebar')).to_be_hidden()
            await expect(page.get_by_role('navigation',name='روابط السند')).to_be_hidden()
            await page.screenshot(path=str(ARTIFACTS/'cash-receipt-print.png'),full_page=True)
            await page.emulate_media(media='screen')
            receipt_url=page.url
            await page.evaluate('window.__cashNav=1')
            await page.locator('.sidebar').get_by_role('link',name='نظرة عامة',exact=True).click()
            await page.wait_for_url('**/account/')
            await expect(page.locator('#page-title')).to_contain_text('مرحبًا')
            self.assertEqual(await page.evaluate('window.__cashNav'),1)
            self.assertFalse(await page.locator('body').evaluate('el => el.classList.contains("cash-receipt-page")'))
            await page.goto(receipt_url)
        else:
            await expect(page.get_by_role('button',name='طباعة السند',exact=True)).to_be_hidden()
        await page.get_by_role('link',name='عكس التحصيل',exact=True).click()
        await expect(page.get_by_role('heading',name='عكس التحصيل النقدي',level=1)).to_be_visible()
        await page.get_by_label('وردية الصندوق',exact=True).select_option(str(self.shift.pk))
        await page.get_by_label('سبب العكس الكامل',exact=True).fill('HIDDEN_BROWSER_REFUND_REASON')
        await page.get_by_role('button',name='تأكيد العكس ورد المبلغ',exact=True).click()
        await expect(page.get_by_role('heading',name='سند رد نقدي',level=1)).to_be_visible()
        await expect(page.get_by_role('article',name='السند النقدي')).to_contain_text('30.00')
        await expect(page.get_by_role('article',name='السند النقدي')).not_to_contain_text('HIDDEN_BROWSER_REFUND_REASON')
        self.assertLessEqual(await page.locator('body').evaluate('el => el.scrollWidth'),1440 if js else 390)
        await page.screenshot(path=str(ARTIFACTS/f'cash-refund-{suffix}.png'),full_page=True)
        await page.get_by_role('link',name='سجل الدفعات',exact=True).click()
        await expect(page.get_by_role('main')).to_contain_text('115.00')
        await expect(page.get_by_role('main')).to_contain_text('معكوسة بالكامل')

    async def test_desktop_collection_refund_and_print_view(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            page=await browser.new_page(viewport={'width':1440,'height':1000})
            await self.workflow(page,'desktop',True)
            await browser.close()

    async def test_mobile_collection_and_refund_without_javascript(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            page=await browser.new_page(viewport={'width':390,'height':844},java_script_enabled=False)
            await self.workflow(page,'phone',False)
            await browser.close()
