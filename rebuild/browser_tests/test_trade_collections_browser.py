import uuid
from asgiref.sync import sync_to_async
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright,expect
from wholesale_tests.test_collections import configure_sources
from wholesale.invoices import post_invoice
from wholesale.models import TradeCollection
from wholesale.collections import net_collected
from . import test_trade_invoice_review_browser as fixtures


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TradeCollectionsBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.TradeInvoiceReviewBrowserTests.sign_in
    snapshot=fixtures.TradeInvoiceReviewBrowserTests.snapshot
    def setUp(self):
        fixtures.TradeInvoiceReviewBrowserTests.setUp(self)
        with tenant_context(self.company):
            owner=get_user_model().objects.get(username='owner');configure_sources(owner.pk,self.branch_id)
            self.invoices=[str(post_invoice(owner.pk,branch_id=self.branch_id,customer_id=self.profile,order_id=order,operation_key=uuid.uuid4(),reason='Synthetic browser invoice').pk) for order in self.orders]
        connection.set_schema_to_public()
    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    async def test_desktop_phone_nojs_partial_full_and_saved_corrections(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            for i,phone in enumerate((False,True)):
                suffix='phone' if phone else 'desktop'
                context=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},java_script_enabled=not phone)
                page=await context.new_page();await self.sign_in(page,'accountant')
                invoice=f'{self.live_server_url}/trade-customers/{self.branch_id}/{self.profile}/invoices/{self.invoices[i]}/'
                receipts=[]
                for kind,amount in (('البنك','40.00'),('الخزينة','75.00')):
                    await page.goto(invoice);await page.get_by_role('link',name='تحصيل إلى '+kind,exact=True).click()
                    await page.get_by_label('مبلغ التحصيل SAR',exact=True).fill(amount)
                    await page.get_by_label('مرجع التحصيل',exact=True).fill(f'BROWSER-{suffix}-{kind}')
                    await page.get_by_label('سبب تسجيل التحصيل',exact=True).fill('تحصيل تجريبي مخصص')
                    await page.get_by_role('button',name='تسجيل التحصيل والقيد',exact=True).click()
                    await expect(page.get_by_role('heading',name='سند تحصيل جملة',exact=True)).to_be_visible()
                    receipts.append(page.url);await self.snapshot(page,f'trade-collection-{suffix}-{len(receipts)}.png',phone)
                await page.goto(invoice)
                await expect(page.get_by_role('link',name='تحصيل إلى البنك',exact=True)).to_have_count(0)
                await expect(page.get_by_role('button',name='تصحيح الفاتورة بالقيد الأصلي',exact=True)).to_have_count(0)
                for receipt in reversed(receipts):
                    await page.goto(receipt);await page.get_by_label('سبب العملية المحاسبية',exact=True).fill('تصحيح تحصيل تجريبي محفوظ')
                    await page.get_by_role('button',name='تصحيح سند التحصيل',exact=True).click()
                    await expect(page.get_by_role('main')).to_contain_text('صحح سند التحصيل')
                await page.goto(invoice);await expect(page.get_by_role('button',name='تصحيح الفاتورة بالقيد الأصلي',exact=True)).to_be_visible()
                await self.snapshot(page,f'trade-collection-restored-{suffix}.png',phone)
                await self.sign_in(page,'sara');response=await page.goto(receipts[0]);self.assertEqual(response.status,403)
                await context.close()
            await browser.close()
        def verify():
            with tenant_context(self.company):
                self.assertEqual(TradeCollection.objects.count(),8)
                for invoice in self.invoices:self.assertEqual(net_collected(invoice),0)
        await sync_to_async(verify,thread_sensitive=True)()
