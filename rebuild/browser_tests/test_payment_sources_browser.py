import uuid
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright, expect
from access.models import Branch
from finance.setup_services import create_account
from . import test_supplier_invoices_browser as fixtures


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PaymentSourcesBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.SupplierInvoicesBrowserTests.sign_in
    snapshot=fixtures.SupplierInvoicesBrowserTests.snapshot
    def setUp(self):
        fixtures.SupplierInvoicesBrowserTests.setUp(self)
        with tenant_context(self.company):
            owner=get_user_model().objects.get(username='owner');self.branch_id=Branch.objects.get(code='MAIN').pk
            for code,name in [('1600','بنك الموردين التجريبي'),('1601','خزينة الموردين التجريبية')]:
                create_account(owner.pk,code=code,name=name,kind='asset',normal_side='debit',is_group=False,
                    operation_key=uuid.uuid4(),reason='Synthetic browser source account')
        connection.set_schema_to_public()
    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    async def test_desktop_phone_nojs_owner_both_sources_block_and_accountant_read(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            for phone in (False,True):
                context=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},java_script_enabled=not phone)
                page=await context.new_page();await self.sign_in(page);suffix='phone' if phone else 'desktop'
                await page.goto(self.live_server_url+f'/suppliers/{self.supplier_id}/invoices/')
                await page.get_by_role('link',name='إعداد البنك والخزينة المستقلة',exact=True).click()
                for kind,code in [('bank','1600'),('treasury','1601')]:
                    await page.goto(self.live_server_url+f'/supplier-payment-sources/{self.branch_id}/{kind}/')
                    await page.get_by_label('حالة المصدر',exact=True).select_option('configured')
                    await page.get_by_label('رمز حساب المصدر',exact=True).fill(code)
                    await page.get_by_label('سبب حفظ الإعداد',exact=True).fill('تعيين حساب مصدر مستقل تجريبي')
                    await page.get_by_role('button',name='حفظ إعداد المصدر',exact=True).click()
                    await expect(page.get_by_role('main')).to_contain_text(code)
                    await self.snapshot(page,f'payment-source-{kind}-{suffix}.png',phone)
                await page.goto(self.live_server_url+f'/supplier-payment-sources/{self.branch_id}/bank/')
                await page.get_by_label('حالة المصدر',exact=True).select_option('blocked')
                await page.get_by_label('رمز حساب المصدر',exact=True).fill('')
                await page.get_by_label('سبب حفظ الإعداد',exact=True).fill('حظر مصدر تجريبي دون حذف تاريخه')
                await page.get_by_role('button',name='حفظ إعداد المصدر',exact=True).click()
                await expect(page.get_by_role('main')).to_contain_text('محظور')
                await self.snapshot(page,f'payment-source-blocked-{suffix}.png',phone)
                await context.close()
                reader=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},java_script_enabled=not phone)
                readonly=await reader.new_page();await self.sign_in(readonly,'sara')
                await readonly.goto(self.live_server_url+f'/supplier-payment-sources/{self.branch_id}/treasury/')
                await expect(readonly.get_by_role('main')).to_contain_text('عرض فقط')
                await expect(readonly.get_by_role('button',name='حفظ إعداد المصدر',exact=True)).to_have_count(0)
                await reader.close()
            await browser.close()
