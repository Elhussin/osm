from asgiref.sync import sync_to_async
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright,expect
from wholesale.models import TradeInvoice,CreditRelease
from finance.models import JournalEntry
from clinical.models import Customer
from inventory.models import StockMovement
from . import test_trade_invoice_review_browser as fixtures


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TradeInvoicesBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.TradeInvoiceReviewBrowserTests.sign_in
    snapshot=fixtures.TradeInvoiceReviewBrowserTests.snapshot
    def setUp(self):fixtures.TradeInvoiceReviewBrowserTests.setUp(self)
    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    async def test_desktop_phone_nojs_post_invoice_saved_inverse_then_release(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            for i,phone in enumerate((False,True)):
                suffix='phone' if phone else 'desktop'
                context=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},java_script_enabled=not phone)
                page=await context.new_page();await self.sign_in(page,'accountant')
                order=f'{self.live_server_url}/trade-customers/{self.branch_id}/{self.profile}/orders/{self.orders[i]}/'
                await page.goto(order);await page.get_by_role('link',name='مراجعة فاتورة الجملة الآجلة',exact=True).click()
                await page.get_by_label('سبب العملية المحاسبية',exact=True).fill('ترحيل جملة تجريبي')
                await page.get_by_role('button',name='ترحيل الفاتورة والذمة محليًا',exact=True).click()
                await expect(page.get_by_role('heading',name='فاتورة جملة محاسبية',exact=True)).to_be_visible()
                await expect(page.get_by_role('main')).to_contain_text('115.00 SAR')
                await self.snapshot(page,f'trade-invoice-posted-{suffix}.png',phone)
                invoice_url=page.url
                await page.get_by_role('link',name='القيد المحاسبي',exact=True).click()
                await expect(page.get_by_role('main')).to_contain_text('115,00')
                await expect(page.get_by_text('عكس القيد',exact=True)).to_have_count(0)
                await page.goto(invoice_url)
                await page.get_by_label('سبب العملية المحاسبية',exact=True).fill('تصحيح جملة تجريبي محفوظ')
                await page.get_by_role('button',name='تصحيح الفاتورة بالقيد الأصلي',exact=True).click()
                await expect(page.get_by_role('main')).to_contain_text('صححت الفاتورة')
                await self.snapshot(page,f'trade-invoice-corrected-{suffix}.png',phone)
                await self.sign_in(page,'owner');await page.goto(order)
                await page.get_by_role('link',name='تحرير حجز الائتمان',exact=True).click()
                await page.get_by_label('سبب الإجراء الائتماني',exact=True).fill('تحرير بعد التصحيح التجريبي')
                await page.get_by_role('button',name='تحرير الحجز وإلغاء الطلب',exact=True).click()
                await expect(page.get_by_role('heading',name='ملغى · الإصدار 2',exact=True)).to_be_visible()
                await self.snapshot(page,f'trade-invoice-released-{suffix}.png',phone)
                await context.close()
            await browser.close()
        def verify():
            with tenant_context(self.company):
                self.assertEqual(TradeInvoice.objects.count(),4);self.assertEqual(JournalEntry.objects.count(),4);self.assertEqual(CreditRelease.objects.count(),2)
                self.assertEqual(Customer.objects.count(),0);self.assertEqual(StockMovement.objects.count(),0)
        await sync_to_async(verify,thread_sensitive=True)()
