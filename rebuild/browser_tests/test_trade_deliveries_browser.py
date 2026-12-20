from asgiref.sync import sync_to_async
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright,expect
from wholesale.models import TradeDelivery
from inventory.models import CostPool
from catalog.models import Variant
from wholesale_tests.test_deliveries import configure_book
from . import test_trade_collections_browser as fixtures


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TradeDeliveriesBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.TradeCollectionsBrowserTests.sign_in
    snapshot=fixtures.TradeCollectionsBrowserTests.snapshot
    def setUp(self):
        fixtures.TradeCollectionsBrowserTests.setUp(self)
        with tenant_context(self.company):
            owner=get_user_model().objects.get(username='owner');self.stock_variant=Variant.objects.get(sku='PRICE-DESKTOP')
            self.epoch=configure_book(owner.pk,self.branch_id,self.stock_variant.pk)
        connection.set_schema_to_public()
    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    async def test_desktop_phone_nojs_actual_stock_cost_and_saved_correction(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            for i,phone in enumerate((False,True)):
                suffix='phone' if phone else 'desktop'
                context=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},java_script_enabled=not phone)
                page=await context.new_page();await self.sign_in(page,'owner')
                invoice=f'{self.live_server_url}/trade-customers/{self.branch_id}/{self.profile}/invoices/{self.invoices[i]}/'
                await page.goto(invoice);await page.get_by_role('link',name='تسليم البند 1',exact=True).click()
                await page.get_by_label('كمية التسليم',exact=True).fill('1');await page.get_by_label('سبب التسليم',exact=True).fill('تسليم جملة تجريبي')
                await page.get_by_role('button',name='تسجيل التسليم والمخزون والتكلفة',exact=True).click()
                await expect(page.get_by_role('heading',name='سند تسليم جملة',exact=True)).to_be_visible()
                await expect(page.get_by_role('main')).to_contain_text('10.00 SAR');delivery=page.url
                await self.snapshot(page,f'trade-delivery-posted-{suffix}.png',phone)
                await page.get_by_role('link',name='قيد تكلفة التسليم',exact=True).click()
                await expect(page.get_by_text('عكس القيد',exact=True)).to_have_count(0)
                await page.goto(invoice);await expect(page.get_by_role('link',name='تسليم البند 1',exact=True)).to_have_count(0)
                await expect(page.get_by_role('button',name='تصحيح الفاتورة بالقيد الأصلي',exact=True)).to_have_count(0)
                await expect(page.get_by_role('main')).to_contain_text('115.00 SAR')
                await page.goto(delivery);await page.get_by_label('سبب العملية المحاسبية',exact=True).fill('تصحيح التسليم التجريبي')
                await page.get_by_role('button',name='تصحيح التسليم بالكمية والتكلفة الأصلية',exact=True).click()
                await expect(page.get_by_role('main')).to_contain_text('استعيدت الكمية والتكلفة الأصلية')
                await self.snapshot(page,f'trade-delivery-corrected-{suffix}.png',phone)
                await page.goto(invoice);await expect(page.get_by_role('link',name='تسليم البند 1',exact=True)).to_be_visible()
                await self.sign_in(page,'sara');response=await page.goto(delivery);self.assertEqual(response.status,403)
                await context.close()
            await browser.close()
        def verify():
            with tenant_context(self.company):
                self.assertEqual(TradeDelivery.objects.count(),4);pool=CostPool.objects.get(epoch=self.epoch,variant=self.stock_variant)
                self.assertEqual((pool.quantity,str(pool.value)),(5,'50.00'))
        await sync_to_async(verify,thread_sensitive=True)()
