from asgiref.sync import sync_to_async
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.db.models import Sum
from django.test import override_settings
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright,expect
from wholesale.models import TradeReturn,TradeCollection
from inventory.models import CostPool
from finance.models import JournalLine
from . import test_trade_return_review_browser as fixtures


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TradeReturnsBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.TradeReturnReviewBrowserTests.sign_in
    snapshot=fixtures.TradeReturnReviewBrowserTests.snapshot
    def setUp(self):fixtures.TradeReturnReviewBrowserTests.setUp(self)
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    async def test_desktop_phone_nojs_actual_return_credit_journal_and_saved_inverse(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            for i,phone in enumerate((False,True)):
                suffix='phone' if phone else 'desktop'
                context=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},java_script_enabled=not phone)
                page=await context.new_page();await self.sign_in(page,'owner')
                delivery=f'{self.live_server_url}/trade-customers/{self.branch_id}/{self.profile}/deliveries/{self.deliveries[i]}/'
                await page.goto(delivery);await page.get_by_role('link',name='مراجعة مرتجع هذا التسليم',exact=True).click()
                await page.get_by_label('سبب المرتجع أو تصحيحه',exact=True).fill('مرتجع جملة تجريبي صالح للبيع')
                await page.get_by_role('button',name='اعتماد المرتجع والمخزون والقيود',exact=True).click()
                await expect(page.get_by_role('heading',name='سند مرتجع جملة',exact=True)).to_be_visible()
                await expect(page.get_by_role('main')).to_contain_text('80.00 SAR' if not phone else '115.00 SAR')
                await expect(page.get_by_role('main')).to_contain_text('10.00 SAR');receipt=page.url
                await self.snapshot(page,f'trade-return-posted-{suffix}.png',phone)
                await page.get_by_role('link',name='قيد المرتجع والمخزون',exact=True).click()
                await expect(page.get_by_text('عكس القيد',exact=True)).to_have_count(0)
                await page.goto(delivery)
                await expect(page.get_by_role('button',name='تصحيح التسليم بالكمية والتكلفة الأصلية',exact=True)).to_have_count(0)
                await expect(page.get_by_role('link',name='مراجعة مرتجع هذا التسليم',exact=True)).to_have_count(0)
                await page.goto(receipt);await page.get_by_label('سبب المرتجع أو تصحيحه',exact=True).fill('تصحيح المرتجع التجريبي بالمصدر المحفوظ')
                await page.get_by_role('button',name='تصحيح المرتجع بالمصدر الأصلي',exact=True).click()
                await expect(page.get_by_role('main')).to_contain_text('صحح المرتجع بالكمية والتكلفة والمبالغ الأصلية')
                await self.snapshot(page,f'trade-return-corrected-{suffix}.png',phone)
                await page.goto(delivery);await expect(page.get_by_role('link',name='مراجعة مرتجع هذا التسليم',exact=True)).to_be_visible()
                await self.sign_in(page,'sara');response=await page.goto(receipt);self.assertEqual(response.status,403)
                await context.close()
            await browser.close()
        def verify():
            with tenant_context(self.company):
                self.assertEqual(TradeReturn.objects.count(),4);self.assertEqual(TradeCollection.objects.count(),2)
                pool=CostPool.objects.get(epoch=self.epoch,variant=self.stock_variant);self.assertEqual((pool.quantity,str(pool.value)),(3,'30.00'))
                cash=JournalLine.objects.filter(account__code='COL-BANK').aggregate(debit=Sum('debit'),credit=Sum('credit'))
                self.assertEqual(cash['debit']-(cash['credit'] or 0),195)
        await sync_to_async(verify,thread_sensitive=True)()
