import uuid
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.services import assign_role
from finance.setup_services import create_account,create_period
from playwright.async_api import async_playwright,expect
from . import test_workspace_browser as fixtures


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CostSetupBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.WorkspaceBrowserTests.sign_in
    def setUp(self):
        fixtures.WorkspaceBrowserTests.setUp(self);self.today=timezone.localdate().isoformat()
        with tenant_context(self.company):
            owner=get_user_model().objects.get(username='owner')
            reader=get_user_model().objects.get(username='sara')
            assign_role(owner.pk,user_id=reader.pk,role_code='accountant')
            self.codes={}
            for role,code,kind,side,name in (
                ('inventory_asset','1300','asset','debit','المخزون التجريبي'),
                ('supplier_payable','2200','liability','credit','ذمة الموردين التجريبية'),
                ('cogs','5100','expense','debit','تكلفة المبيعات التجريبية'),
                ('opening_offset','3000','equity','credit','مقابل الافتتاح التجريبي'),
                ('rounding','5900','expense','debit','فروق التقريب التجريبية'),
                ('input_vat','1400','asset','debit','مدخلات ضريبية تجريبية')):
                create_account(owner.pk,code=code,name=name,kind=kind,normal_side=side,is_group=False,
                    operation_key=uuid.uuid4(),reason='Synthetic browser cost setup')
                self.codes[role]=code
            create_period(owner.pk,code='COST',name='فترة الإعداد التجريبية',starts_on=timezone.localdate(),
                ends_on=timezone.localdate()+timedelta(days=2),operation_key=uuid.uuid4(),reason='Synthetic cost period')
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    async def snapshot(self,page,name,phone):
        self.assertLessEqual(await page.locator('body').evaluate('el => el.scrollWidth'),390 if phone else 1440)
        await page.screenshot(path=str(fixtures.ARTIFACTS/name),full_page=True)
    async def workflow(self,browser,phone):
        suffix='phone' if phone else 'desktop'
        owner=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},
                                        java_script_enabled=not phone)
        reader=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},
                                         java_script_enabled=not phone)
        page=await owner.new_page();readonly=await reader.new_page()
        await self.sign_in(page)
        await page.goto(self.live_server_url+'/inventory/cost-setup/')
        path=page.url
        await expect(page.get_by_role('heading',name='لم يُحفظ إعداد بعد',exact=True)).to_be_visible()
        await page.get_by_label('تاريخ الإعداد',exact=True).fill(self.today)
        for role,code in self.codes.items():await page.locator('#id_setup-'+role).fill(code)
        await page.get_by_label('سبب الإعداد',exact=True).fill('HIDDEN_BROWSER_COST_REASON')
        await page.get_by_role('button',name='حفظ إعداد الحسابات',exact=True).click()
        await expect(page.get_by_role('heading',name='إعداد محفوظ؛ الافتتاح غير معتمد',exact=True)).to_be_visible()
        await expect(page.get_by_role('main')).not_to_contain_text('HIDDEN_BROWSER_COST_REASON')
        await self.snapshot(page,f'cost-setup-configured-{suffix}.png',phone)
        await page.get_by_label('سبب الحظر',exact=True).fill('HIDDEN_BROWSER_COST_BLOCK')
        await page.get_by_role('button',name='حظر الإعداد',exact=True).click()
        await expect(page.get_by_role('heading',name='الإعداد محظور',exact=True)).to_be_visible()
        await expect(page.locator('#id_setup-inventory_asset')).to_have_value('')
        await self.snapshot(page,f'cost-setup-blocked-{suffix}.png',phone)
        await self.sign_in(readonly,'sara')
        await readonly.goto(path)
        await expect(readonly.get_by_role('button',name='حفظ إعداد الحسابات',exact=True)).to_have_count(0)
        await expect(readonly.get_by_role('main')).to_contain_text('وضع القراءة فقط')
        await expect(readonly.get_by_role('main')).to_contain_text('لم يُعتمد افتتاح التكلفة')
        await self.snapshot(readonly,f'cost-setup-reader-{suffix}.png',phone)
        await owner.close();await reader.close()
    async def test_desktop_owner_configure_block_and_independent_accountant_read(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch();await self.workflow(browser,False);await browser.close()
    async def test_phone_nojs_owner_configure_block_and_independent_accountant_read(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch();await self.workflow(browser,True);await browser.close()
