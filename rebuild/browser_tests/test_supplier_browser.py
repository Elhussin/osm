from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django_tenants.utils import tenant_context
from django.contrib.auth import get_user_model
from access.services import assign_role
from playwright.async_api import async_playwright,expect
from . import test_workspace_browser as fixtures

@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SupplierBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.WorkspaceBrowserTests.sign_in
    def setUp(self):
        fixtures.WorkspaceBrowserTests.setUp(self)
        with tenant_context(self.company):
            owner=get_user_model().objects.get(username='owner')
            sara=get_user_model().objects.get(username='sara')
            assign_role(owner.pk,user_id=sara.pk,role_code='accountant')
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    async def flow(self,page,phone):
        suffix='phone' if phone else 'desktop';await self.sign_in(page)
        await page.goto(self.live_server_url+'/suppliers/')
        await page.get_by_role('link',name='إضافة مورد',exact=True).click()
        await page.get_by_label('رمز المورد الثابت',exact=True).fill(' optics-supply ')
        await page.get_by_label('اسم المورد',exact=True).fill('مورد العدسات التجريبي')
        await page.get_by_label('الهاتف',exact=True).fill('0500000000')
        await page.get_by_label('سبب الحفظ',exact=True).fill('HIDDEN_BROWSER_SUPPLIER')
        self.assertLessEqual(await page.locator('body').evaluate('el => el.scrollWidth'),390 if phone else 1440)
        await page.screenshot(path=str(fixtures.ARTIFACTS/f'supplier-form-{suffix}.png'),full_page=True)
        await page.get_by_role('button',name='حفظ المورد',exact=True).click()
        await expect(page.get_by_role('heading',name='ملف المورد',level=1)).to_be_visible()
        detail=page.url
        await expect(page.get_by_role('main')).to_contain_text('OPTICS-SUPPLY')
        await expect(page.get_by_role('main')).not_to_contain_text('HIDDEN_BROWSER_SUPPLIER')
        await page.get_by_role('link',name='تعديل بيانات المورد',exact=True).click()
        await page.get_by_label('المورد نشط',exact=True).uncheck()
        await page.get_by_label('سبب الحفظ',exact=True).fill('Synthetic deactivate')
        await page.get_by_role('button',name='حفظ المورد',exact=True).click()
        await expect(page.get_by_role('main')).to_contain_text('معطل')
        self.assertLessEqual(await page.locator('body').evaluate('el => el.scrollWidth'),390 if phone else 1440)
        await page.screenshot(path=str(fixtures.ARTIFACTS/f'supplier-detail-{suffix}.png'),full_page=True)
        # Independent login session; company accountant reads identity, cannot edit.
        await self.sign_in(page,'sara')
        await page.goto(detail)
        await expect(page.get_by_role('link',name='تعديل بيانات المورد',exact=True)).to_have_count(0)
        await page.goto(self.live_server_url+'/suppliers/?q=OPTICS-SUPPLY')
        await expect(page.get_by_role('main')).to_contain_text('مورد العدسات التجريبي')
        await page.screenshot(path=str(fixtures.ARTIFACTS/f'supplier-reader-{suffix}.png'),full_page=True)
    async def test_desktop_supplier_create_deactivate_and_accountant_read(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch();page=await browser.new_page(viewport={'width':1440,'height':1000})
            await self.flow(page,False);await browser.close()
    async def test_phone_nojs_supplier_create_deactivate_and_accountant_read(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch();page=await browser.new_page(viewport={'width':390,'height':844},java_script_enabled=False)
            await self.flow(page,True);await browser.close()
