import uuid
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright,expect
from sales.payments import collect_cash
from sales.deliveries import deliver_sale
from sales.returns import post_sale_return
from . import test_delivery_browser as fixtures
from .test_workspace_browser import ARTIFACTS


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SaleReturnBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.SaleDeliveryBrowserTests.sign_in
    def setUp(self):
        fixtures.SaleDeliveryBrowserTests.setUp(self)
        with tenant_context(self.company):
            owner=get_user_model().objects.get(username='owner')
            collect_cash(owner.pk,invoice_id=self.invoice.pk,shift_id=self.shift.pk,value='230',operation_key=uuid.uuid4(),reason='Synthetic return balance')
            self.delivery=deliver_sale(owner.pk,invoice_id=self.invoice.pk,lines=[dict(position=1,quantity=2)],operation_key=uuid.uuid4(),reason='Synthetic return delivery')
            self.returned=post_sale_return(owner.pk,delivery_id=self.delivery.pk,shift_id=self.shift.pk,lines=[dict(position=1,quantity=1)],operation_key=uuid.uuid4(),reason='HIDDEN_RETURN_REASON')
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    async def workflow(self,page,phone=False):
        await self.sign_in(page)
        await page.goto(self.live_server_url+f'/sales/shifts/{self.shift.pk}/reconciliation/')
        await expect(page.get_by_role('main')).to_contain_text('رد مرتجع بيع')
        await expect(page.get_by_role('main')).to_contain_text('الحركات المرتبطة متطابقة مع قيودها.')
        await expect(page.get_by_role('main')).to_contain_text('215.00')
        await expect(page.get_by_role('main')).not_to_contain_text('HIDDEN_RETURN_REASON')
        self.assertLessEqual(await page.locator('body').evaluate('el => el.scrollWidth'),390 if phone else 1440)
        await page.screenshot(path=str(ARTIFACTS/('return-cash-phone.png' if phone else 'return-cash-desktop.png')),full_page=True)
        await page.goto(self.live_server_url+f'/sales/deliveries/{self.delivery.pk}/')
        await expect(page.get_by_role('link',name='تصحيح التسليم كاملًا',exact=True)).to_have_count(0)
        await page.get_by_role('link',name='مراجعة مرتجع جزئي',exact=True).click()
        await page.get_by_label('كمية إرجاع TAX-BROWSER (البند 1)',exact=True).fill('1')
        await page.get_by_role('button',name='معاينة قيمة المرتجع',exact=True).click()
        await expect(page.get_by_role('main')).to_contain_text('115.00')
        await expect(page.get_by_role('main')).to_contain_text('معاينة فقط')
    async def test_desktop_return_cash_statement(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch();page=await browser.new_page(viewport={'width':1440,'height':1000})
            await self.workflow(page);await browser.close()
    async def test_phone_nojs_return_cash_statement(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch();page=await browser.new_page(viewport={'width':390,'height':844},java_script_enabled=False)
            await self.workflow(page,True);await browser.close()
