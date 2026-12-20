import uuid
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright, expect
from sales.payments import collect_cash
from . import test_payment_browser as fixtures
from .test_workspace_browser import ARTIFACTS


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'], SECURE_SSL_REDIRECT=False,
                   DEBUG=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ShiftReconciliationBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.CashPaymentBrowserTests.sign_in

    def setUp(self):
        fixtures.CashPaymentBrowserTests.setUp(self)
        with tenant_context(self.company):
            owner=get_user_model().objects.get(username='owner')
            collect_cash(owner.pk,invoice_id=self.invoice.pk,shift_id=self.shift.pk,value='30',
                operation_key=uuid.uuid4(),reason='HIDDEN_RECONCILIATION_BROWSER')

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    async def workflow(self, page, phone=False):
        await self.sign_in(page)
        await page.goto(self.live_server_url+f'/sales/shifts/{self.shift.pk}/')
        await page.get_by_role('link',name='مطابقة حركات الصندوق',exact=True).click()
        await expect(page.get_by_role('heading',name='مطابقة الصندوق',level=1)).to_be_visible()
        await expect(page.get_by_role('main')).to_contain_text('الحركات المرتبطة متطابقة مع قيودها.')
        await expect(page.get_by_role('main')).not_to_contain_text('HIDDEN_RECONCILIATION_BROWSER')
        await page.get_by_role('link',name='جرد الوردية ومراجعة الفروق',exact=True).click()
        await page.get_by_label('إجراء الوردية',exact=True).select_option('submit_count')
        await page.get_by_label('المبلغ المعدود',exact=True).fill('129' if phone else '130')
        await page.get_by_label('سبب العملية',exact=True).fill('Synthetic reconciliation count')
        await page.get_by_role('button',name='تنفيذ إجراء الوردية',exact=True).click()
        if phone:
            await page.get_by_label('إجراء الوردية',exact=True).select_option('approve_variance')
            await page.get_by_label('سبب العملية',exact=True).fill('Synthetic explicit variance review')
            await page.get_by_role('button',name='تنفيذ إجراء الوردية',exact=True).click()
        await page.get_by_role('link',name='مطابقة حركات الصندوق',exact=True).click()
        await expect(page.get_by_role('main')).to_contain_text('فرق الجرد معتمد إداريًا' if phone else 'الجرد مطابق للمتوقع.')
        await expect(page.get_by_role('main')).to_contain_text('130.00')
        self.assertLessEqual(await page.locator('body').evaluate('el => el.scrollWidth'),390 if phone else 1440)
        await page.screenshot(path=str(ARTIFACTS/('shift-reconciliation-phone.png' if phone else 'shift-reconciliation-desktop.png')),full_page=True)

    async def test_desktop_matched_close(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            page=await browser.new_page(viewport={'width':1440,'height':1000})
            await self.workflow(page)
            await browser.close()

    async def test_phone_nojs_variance_review(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            page=await browser.new_page(viewport={'width':390,'height':844},java_script_enabled=False)
            await self.workflow(page,True)
            await browser.close()
