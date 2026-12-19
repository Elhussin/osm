from asgiref.sync import sync_to_async
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright,expect
from clinical.models import Customer
from finance.models import JournalEntry
from inventory.models import StockMovement
from wholesale.models import TradeCustomer,CustomerRevision
from . import test_workspace_browser as fixtures
from . import test_cost_setup_browser as snapshots


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TradeCustomersBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.WorkspaceBrowserTests.sign_in
    snapshot=snapshots.CostSetupBrowserTests.snapshot
    def setUp(self):
        fixtures.WorkspaceBrowserTests.setUp(self)
        connection.set_schema_to_public()
    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    async def test_desktop_phone_nojs_commercial_create_terms_edit_inactive_and_scoped_reader(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            for phone in (False,True):
                context=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},java_script_enabled=not phone)
                reader=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},java_script_enabled=not phone)
                page=await context.new_page();read=await reader.new_page();suffix='phone' if phone else 'desktop'
                await self.sign_in(page)
                if phone:
                    await page.goto(self.live_server_url+'/trade-customers/')
                else:
                    await page.get_by_role('link',name='عملاء الجملة',exact=True).click()
                await page.get_by_role('link',name='إضافة عميل جملة',exact=True).click()
                await page.get_by_label('رمز العميل التجاري الثابت',exact=True).fill('TRADE-'+suffix)
                await page.get_by_label('الاسم التجاري',exact=True).fill('متجر البصريات التجاري '+suffix)
                await page.get_by_label('فروع التعامل المصرح بها',exact=True).select_option(self.branch_id)
                await page.get_by_label('تفعيل شروط الآجل',exact=True).check()
                await page.get_by_label('حد الائتمان الموحد SAR',exact=True).fill('2500.00')
                await page.get_by_label('أيام الاستحقاق',exact=True).fill('45')
                await page.get_by_label('سبب الحفظ أو تعديل الشروط',exact=True).fill('تهيئة شروط تجارية تجريبية')
                await self.snapshot(page,f'trade-customer-form-{suffix}.png',phone)
                await page.get_by_role('button',name='حفظ العميل وشروطه',exact=True).click()
                await expect(page.get_by_role('heading',name='ملف العميل التجاري',exact=True)).to_be_visible()
                await page.get_by_role('link',name='تعديل العميل وشروطه',exact=True).click()
                await expect(page.get_by_label('رمز العميل التجاري الثابت',exact=True)).to_have_count(0)
                await page.get_by_label('حد الائتمان الموحد SAR',exact=True).fill('3000.00')
                await page.get_by_label('سبب الحفظ أو تعديل الشروط',exact=True).fill('رفع الحد التجاري التجريبي')
                await page.get_by_role('button',name='حفظ العميل وشروطه',exact=True).click();profile=page.url
                await expect(page.get_by_role('main')).to_contain_text('3000.00 SAR')
                await self.snapshot(page,f'trade-customer-owner-{suffix}.png',phone)
                await self.sign_in(read,'sara');await read.goto(profile)
                await expect(read.get_by_role('main')).not_to_contain_text('3000.00')
                await expect(read.get_by_role('link',name='تعديل العميل وشروطه',exact=True)).to_have_count(0)
                await self.snapshot(read,f'trade-customer-reader-{suffix}.png',phone)
                await page.get_by_role('link',name='تعديل العميل وشروطه',exact=True).click()
                await page.get_by_label('العميل نشط',exact=True).uncheck()
                await page.get_by_label('سبب الحفظ أو تعديل الشروط',exact=True).fill('إيقاف التعامل التجاري التجريبي')
                await page.get_by_role('button',name='حفظ العميل وشروطه',exact=True).click()
                await read.reload();await expect(read.get_by_role('main')).to_contain_text('معطل')
                await context.close();await reader.close()
            await browser.close()
        def verify():
            with tenant_context(self.company):
                self.assertEqual(TradeCustomer.objects.count(),2);self.assertEqual(CustomerRevision.objects.count(),6)
                self.assertEqual(Customer.objects.count(),0);self.assertEqual(JournalEntry.objects.count(),0);self.assertEqual(StockMovement.objects.count(),0)
        await sync_to_async(verify,thread_sensitive=True)()
