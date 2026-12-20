import uuid
from asgiref.sync import sync_to_async
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright,expect
from wholesale.services import save_customer
from wholesale.models import CustomerRevision,CreditCommitment,CreditRelease,TradeOrderRevision
from wholesale.orders import save_order
from clinical.models import Customer
from inventory.models import StockMovement
from finance.models import JournalEntry
from . import test_trade_orders_browser as fixtures


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TradeCreditBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.TradeOrdersBrowserTests.sign_in
    snapshot=fixtures.TradeOrdersBrowserTests.snapshot
    def setUp(self):
        fixtures.TradeOrdersBrowserTests.setUp(self)
        self.orders=[]
        with tenant_context(self.company):
            owner=get_user_model().objects.get(username='owner');profile=CustomerRevision.objects.latest('version')
            save_customer(owner.pk,customer_id=profile.customer_id,data=profile.data,branch_ids=profile.branch_ids,credit_enabled=True,credit_limit='1000',payment_days=30,expected_version=profile.version,operation_key=uuid.uuid4(),reason='Synthetic credit terms')
            for i in range(2):
                row=save_order(owner.pk,branch_id=self.branch_id,customer_id=self.profile,lines=[dict(sku='PRICE-DESKTOP',quantity=1,discount_kind='amount',discount_value='0')],operation_key=uuid.uuid4(),reason='Synthetic credit draft')
                self.orders.append(str(row.order_id))
        connection.set_schema_to_public()
    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    async def test_desktop_phone_nojs_credit_reserve_release_and_reader(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            for i,phone in enumerate((False,True)):
                suffix='phone' if phone else 'desktop'
                context=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},java_script_enabled=not phone)
                reader=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},java_script_enabled=not phone)
                page=await context.new_page();read=await reader.new_page();await self.sign_in(page)
                url=f'{self.live_server_url}/trade-customers/{self.branch_id}/{self.profile}/orders/{self.orders[i]}/'
                await page.goto(url);await page.get_by_role('link',name='مراجعة حجز الائتمان',exact=True).click()
                await expect(page.get_by_role('main')).to_contain_text('115.00 SAR')
                await page.get_by_label('سبب الإجراء الائتماني',exact=True).fill('اعتماد حجز تجريبي')
                await self.snapshot(page,f'trade-credit-review-{suffix}.png',phone)
                await page.get_by_role('button',name='اعتماد وحجز الائتمان',exact=True).click()
                await expect(page.get_by_role('heading',name='ائتمان محجوز · الإصدار 1',exact=True)).to_be_visible()
                await expect(page.get_by_role('link',name='تعديل المسودة',exact=True)).to_have_count(0)
                await self.snapshot(page,f'trade-credit-held-{suffix}.png',phone)
                await self.sign_in(read,'sara');await read.goto(url)
                await expect(read.get_by_role('link',name='تحرير حجز الائتمان',exact=True)).to_have_count(0)
                await page.get_by_role('link',name='تحرير حجز الائتمان',exact=True).click()
                await page.get_by_label('سبب الإجراء الائتماني',exact=True).fill('تحرير حجز تجريبي محفوظ')
                await page.get_by_role('button',name='تحرير الحجز وإلغاء الطلب',exact=True).click()
                await expect(page.get_by_role('heading',name='ملغى · الإصدار 2',exact=True)).to_be_visible()
                await self.snapshot(page,f'trade-credit-released-{suffix}.png',phone)
                await context.close();await reader.close()
            await browser.close()
        def verify():
            with tenant_context(self.company):
                self.assertEqual(CreditCommitment.objects.count(),2);self.assertEqual(CreditRelease.objects.count(),2)
                self.assertEqual(TradeOrderRevision.objects.count(),4)
                for model in (Customer,StockMovement,JournalEntry):self.assertEqual(model.objects.count(),0)
        await sync_to_async(verify,thread_sensitive=True)()
