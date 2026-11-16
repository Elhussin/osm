"""Real UI cycle with one explicit test-only financial source bridge."""
import uuid
from unittest.mock import patch
from asgiref.sync import sync_to_async
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright,expect
from finance.setup_services import create_account,create_period
from sales.billing_setup import revise_posting_profile
from sales.documents import prepare_invoice_document
from sales.invoices import post_invoice
from sales.models import SaleOrder
from . import test_order_browser as fixtures
from .test_workspace_browser import ARTIFACTS


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class LocalCashSaleBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.CashOrderBrowserTests.sign_in
    def setUp(self):
        fixtures.CashOrderBrowserTests.setUp(self)
        with tenant_context(self.company):
            owner=get_user_model().objects.get(username='owner');self.actor=owner.pk
            codes={}
            for role,code,kind,side in (('receivable','1200','asset','debit'),('revenue','4000','revenue','credit'),
                                      ('vat_payable','2100','liability','credit'),('rounding','5900','expense','debit')):
                create_account(owner.pk,code=code,name='Synthetic local '+role,kind=kind,normal_side=side,is_group=False,
                    operation_key=uuid.uuid4(),reason='Synthetic acceptance setup');codes[role+'_code']=code
            create_period(owner.pk,code='LOCAL',name='Synthetic local period',starts_on=timezone.localdate(),ends_on=timezone.localdate(),
                operation_key=uuid.uuid4(),reason='Synthetic acceptance setup')
            revise_posting_profile(owner.pk,branch_id=self.branch_id,expected_version=0,valid_from=timezone.localdate(),state='enabled',
                **codes,operation_key=uuid.uuid4(),reason='Synthetic acceptance setup')
    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    @sync_to_async
    def financial_fixture_bridge(self,order_id):
        with tenant_context(self.company):
            order=SaleOrder.objects.get(pk=order_id);self.assertEqual(order.state,'confirmed')
            document=prepare_invoice_document(self.actor,order_id=order.pk,expected_version=0,expected_order_version=order.version,
                kind='simplified',buyer={},operation_key=uuid.uuid4(),reason='Synthetic test-only source')
            values=dict(order_id=order.pk,expected_version=order.version,document_revision_id=document.pk,
                operation_key=uuid.uuid4(),reason='Synthetic test-only source')
            with self.assertRaises(ValidationError):post_invoice(self.actor,**values)
            # The only isolated boundary. No HTTP route or runtime bypass is added.
            with patch('sales.invoices._require_activation'):invoice=post_invoice(self.actor,**values)
            self.assertEqual(str(invoice.payable),'186.30')
            return str(invoice.pk)

    async def snapshot(self,page,name,phone):
        self.assertLessEqual(await page.locator('body').evaluate('el => el.scrollWidth'),390 if phone else 1440)
        await page.screenshot(path=str(ARTIFACTS/name),full_page=True)

    async def workflow(self,page,phone):
        suffix='phone' if phone else 'desktop'
        await self.sign_in(page)
        await page.goto(self.live_server_url+f'/customers/{self.customer.pk}/')
        await page.get_by_role('link',name='تسعير طلب بيع',exact=True).click()
        await page.locator('#id_branch_id').select_option(self.branch_id)
        for field,value in (('reason','Synthetic composed UI'),('lines-0-sku','TAX-BROWSER'),('lines-0-quantity','2'),
                            ('lines-0-unit_amount','115'),('lines-0-discount_value','10'),('document_discount_value','10')):
            await page.locator('#id_'+field).fill(value)
        await page.locator('#id_lines-0-discount_kind').select_option('percent')
        await page.locator('#id_document_discount_kind').select_option('percent')
        await page.get_by_role('button',name='حساب وحفظ المعاينة',exact=True).click()
        await page.get_by_role('link',name='إنشاء طلب من المعاينة',exact=True).click()
        await page.locator('#id_shift_id').select_option(str(self.shift.pk))
        await page.locator('#id_reason').fill('Synthetic composed order')
        await page.get_by_role('button',name='حفظ مسودة الطلب',exact=True).click()
        await page.locator('#id_reason').fill('Synthetic confirm')
        await page.get_by_role('button',name='تنفيذ الإجراء',exact=True).click()
        await expect(page.get_by_text('مؤكد',exact=True)).to_be_visible()
        await self.snapshot(page,f'local-sale-order-{suffix}.png',phone)
        order_id=page.url.rstrip('/').split('/')[-1]
        invoice_id=await self.financial_fixture_bridge(order_id)
        await page.goto(self.live_server_url+f'/sales/invoices/{invoice_id}/deliveries/')
        await expect(page.get_by_role('button',name='تأكيد التسليم',exact=True)).to_have_count(0)
        await page.get_by_role('link',name='التحصيل وسجل الدفعات',exact=True).click()
        for amount in ('50','136.30'):
            await page.get_by_label('وردية الصندوق',exact=True).select_option(str(self.shift.pk))
            await page.get_by_label('المبلغ النقدي (SAR)',exact=True).fill(amount)
            await page.get_by_label('سبب التحصيل',exact=True).fill('Synthetic composed collection')
            await page.get_by_role('button',name='تسجيل التحصيل',exact=True).click()
            await page.goto(self.live_server_url+f'/sales/invoices/{invoice_id}/cash/')
        await page.goto(self.live_server_url+f'/sales/invoices/{invoice_id}/deliveries/')
        await page.get_by_label('كمية تسليم TAX-BROWSER (البند 1)',exact=True).fill('2')
        await page.get_by_label('سبب التسليم',exact=True).fill('Synthetic composed delivery')
        await page.get_by_role('button',name='تأكيد التسليم',exact=True).click()
        await page.get_by_role('link',name='مراجعة مرتجع جزئي',exact=True).click()
        await page.get_by_label('كمية إرجاع TAX-BROWSER (البند 1)',exact=True).fill('1')
        await page.get_by_role('button',name='معاينة قيمة المرتجع',exact=True).click()
        await expect(page.get_by_role('main')).to_contain_text('93.15')
        await page.get_by_label('وردية رد النقد',exact=True).select_option(str(self.shift.pk))
        await page.get_by_label('أؤكد صلاحية الأصناف للبيع وإعادتها ورد المبلغ المعروض معًا',exact=True).check()
        await page.get_by_label('سبب المرتجع ورد النقد',exact=True).fill('Synthetic composed return')
        await page.get_by_role('button',name='اعتماد المرتجع ورد النقد',exact=True).click()
        await expect(page.get_by_role('heading',name='تفاصيل المرتجع ورد النقد',level=1)).to_be_visible()
        await page.goto(self.live_server_url+f'/sales/shifts/{self.shift.pk}/')
        await page.get_by_label('إجراء الوردية',exact=True).select_option('submit_count')
        await page.get_by_label('المبلغ المعدود',exact=True).fill('193.15')
        await page.get_by_label('سبب العملية',exact=True).fill('Synthetic composed close')
        await page.get_by_role('button',name='تنفيذ إجراء الوردية',exact=True).click()
        await expect(page.get_by_role('heading',name='مغلقة',exact=True)).to_be_visible()
        await page.goto(self.live_server_url+f'/sales/shifts/{self.shift.pk}/reconciliation/')
        await expect(page.get_by_role('main')).to_contain_text('193.15')
        await expect(page.get_by_role('main')).to_contain_text('الحركات المرتبطة متطابقة مع قيودها.')
        await self.snapshot(page,f'local-sale-closed-{suffix}.png',phone)

    async def test_desktop_local_cycle_with_explicit_fiscal_fixture_gap(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch();page=await browser.new_page(viewport={'width':1440,'height':1000})
            await self.workflow(page,False);await browser.close()
    async def test_phone_nojs_local_cycle_with_explicit_fiscal_fixture_gap(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch();page=await browser.new_page(viewport={'width':390,'height':844},java_script_enabled=False)
            await self.workflow(page,True);await browser.close()
