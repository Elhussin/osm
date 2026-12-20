import uuid
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from playwright.async_api import async_playwright,expect
from . import test_delivery_browser as fixtures
from .test_workspace_browser import ARTIFACTS


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ReturnApprovalBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.SaleDeliveryBrowserTests.sign_in
    def setUp(self):fixtures.SaleDeliveryBrowserTests.setUp(self)
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    async def snapshot(self,page,name,phone):
        self.assertLessEqual(await page.locator('body').evaluate('el => el.scrollWidth'),390 if phone else 1440)
        await page.screenshot(path=str(ARTIFACTS/name),full_page=True)
    async def workflow(self,page,phone=False):
        suffix='phone' if phone else 'desktop'
        await self.sign_in(page)
        await page.goto(self.live_server_url+f'/sales/invoices/{self.invoice.pk}/cash/')
        await page.get_by_label('وردية الصندوق',exact=True).select_option(str(self.shift.pk))
        await page.get_by_label('المبلغ النقدي (SAR)',exact=True).fill('230')
        await page.get_by_label('سبب التحصيل',exact=True).fill('Synthetic full cash payment')
        await page.get_by_role('button',name='تسجيل التحصيل',exact=True).click()
        await page.goto(self.live_server_url+f'/sales/invoices/{self.invoice.pk}/deliveries/')
        await page.get_by_label('كمية تسليم TAX-BROWSER (البند 1)',exact=True).fill('2')
        await page.get_by_label('سبب التسليم',exact=True).fill('Synthetic full delivery')
        await page.get_by_role('button',name='تأكيد التسليم',exact=True).click()
        await page.get_by_role('link',name='مراجعة مرتجع جزئي',exact=True).click()
        await page.get_by_label('كمية إرجاع TAX-BROWSER (البند 1)',exact=True).fill('1')
        await page.get_by_role('button',name='معاينة قيمة المرتجع',exact=True).click()
        await expect(page.get_by_role('main')).to_contain_text('115.00')
        await page.get_by_label('وردية رد النقد',exact=True).select_option(str(self.shift.pk))
        await page.get_by_label('أؤكد صلاحية الأصناف للبيع وإعادتها ورد المبلغ المعروض معًا',exact=True).check()
        await page.get_by_label('سبب المرتجع ورد النقد',exact=True).fill('HIDDEN_BROWSER_APPROVAL')
        await self.snapshot(page,f'return-approval-{suffix}.png',phone)
        await page.get_by_role('button',name='اعتماد المرتجع ورد النقد',exact=True).click()
        await expect(page.get_by_role('heading',name='تفاصيل المرتجع ورد النقد',level=1)).to_be_visible()
        await expect(page.get_by_role('main')).not_to_contain_text('HIDDEN_BROWSER_APPROVAL')
        await self.snapshot(page,f'return-approved-{suffix}.png',phone)
        await page.get_by_role('link',name='تصحيح المرتجع كاملًا',exact=True).click()
        await page.get_by_label('وردية استلام النقد',exact=True).select_option(str(self.shift.pk))
        await page.get_by_label('أؤكد استلام النقد وسحب الأصناف لتصحيح المرتجع كاملًا',exact=True).check()
        await page.get_by_label('سبب تصحيح المرتجع',exact=True).fill('HIDDEN_BROWSER_RETURN_CORRECTION')
        await page.get_by_role('button',name='تأكيد التصحيح واستلام النقد',exact=True).click()
        await expect(page.get_by_role('heading',name='تفاصيل تصحيح المرتجع',level=1)).to_be_visible()
        await expect(page.get_by_role('main')).not_to_contain_text('HIDDEN_BROWSER_RETURN_CORRECTION')
        await page.get_by_role('link',name='المرتجع الأصلي',exact=True).click()
        await expect(page.get_by_role('main')).to_contain_text('مرتجع مصحح بالكامل')
        await page.goto(self.live_server_url+f'/sales/shifts/{self.shift.pk}/reconciliation/')
        await expect(page.get_by_role('main')).to_contain_text('330.00')
        await expect(page.get_by_role('main')).to_contain_text('الحركات المرتبطة متطابقة مع قيودها.')
        await self.snapshot(page,f'return-ui-reconciled-{suffix}.png',phone)
    async def test_desktop_approve_refund_correct_and_reconcile(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch();page=await browser.new_page(viewport={'width':1440,'height':1000})
            await self.workflow(page);await browser.close()
    async def test_phone_nojs_approve_refund_correct_and_reconcile(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch();page=await browser.new_page(viewport={'width':390,'height':844},java_script_enabled=False)
            await self.workflow(page,True);await browser.close()
