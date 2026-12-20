import uuid
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright,expect
from inventory.receiving import receive_stock
from sales.taxes import create_tax_quote
from sales.orders import save_order,act_on_order
from sales.documents import prepare_invoice_document
from sales.invoices import post_invoice
from . import test_payment_browser as fixtures
from .test_workspace_browser import ARTIFACTS


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,
                   DEBUG=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SaleDeliveryBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.CashPaymentBrowserTests.sign_in

    def setUp(self):
        fixtures.CashPaymentBrowserTests.setUp(self)
        with tenant_context(self.company):
            owner=get_user_model().objects.get(username='owner')
            receive_stock(owner.pk,branch_id=self.branch_id,variant_id=self.variant.pk,quantity=2,
                operation_key=uuid.uuid4(),reason='Synthetic delivery browser stock')
            quote=create_tax_quote(owner.pk,branch_id=self.branch_id,customer_id=self.customer.pk,as_of=timezone.localdate(),
                lines=[dict(sku='TAX-BROWSER',quantity=2,price_basis='gross',unit_amount='115',discount_kind='amount',discount_value='0')],
                operation_key=uuid.uuid4(),reason='Synthetic delivery browser quote')
            order=save_order(owner.pk,quote_id=quote.pk,shift_id=self.shift.pk,positions=[None],operation_key=uuid.uuid4(),reason='Synthetic delivery order').order
            act_on_order(owner.pk,order_id=order.pk,action='confirm',expected_version=order.version,operation_key=uuid.uuid4(),reason='Synthetic confirm')
            order.refresh_from_db()
            document=prepare_invoice_document(owner.pk,order_id=order.pk,expected_version=0,expected_order_version=order.version,
                kind='simplified',buyer={},operation_key=uuid.uuid4(),reason='Synthetic delivery document')
            # Only existing closed fiscal source fixture boundary is isolated.
            with patch('sales.invoices._require_activation'):
                self.invoice=post_invoice(owner.pk,order_id=order.pk,expected_version=order.version,document_revision_id=document.pk,
                    operation_key=uuid.uuid4(),reason='Synthetic financial delivery source')

    def tearDown(self):
        connection.set_schema_to_public();super().tearDown()

    async def snapshot(self,page,name,width):
        self.assertLessEqual(await page.locator('body').evaluate('el => el.scrollWidth'),width)
        await page.screenshot(path=str(ARTIFACTS/name),full_page=True)

    async def workflow(self,page,phone=False):
        suffix='phone' if phone else 'desktop';width=390 if phone else 1440
        await self.sign_in(page)
        await page.goto(self.live_server_url+f'/sales/invoices/{self.invoice.pk}/')
        await page.get_by_role('link',name='تسليم الطلب وسجله',exact=True).click()
        await expect(page.get_by_role('heading',name='تسليم الطلب',level=1)).to_be_visible()
        await expect(page.get_by_role('main')).to_contain_text('يلزم السداد الكامل')
        await expect(page.get_by_role('button',name='تأكيد التسليم',exact=True)).to_have_count(0)
        await page.get_by_role('link',name='التحصيل وسجل الدفعات',exact=True).click()
        await page.get_by_label('وردية الصندوق',exact=True).select_option(str(self.shift.pk))
        await page.get_by_label('المبلغ النقدي (SAR)',exact=True).fill('230')
        await page.get_by_label('سبب التحصيل',exact=True).fill('Synthetic browser full payment')
        await page.get_by_role('button',name='تسجيل التحصيل',exact=True).click()
        await page.goto(self.live_server_url+f'/sales/invoices/{self.invoice.pk}/deliveries/')
        await page.get_by_label('كمية تسليم TAX-BROWSER (البند 1)',exact=True).fill('1')
        await page.get_by_label('سبب التسليم',exact=True).fill('HIDDEN_BROWSER_DELIVERY_REASON')
        await page.get_by_role('button',name='تأكيد التسليم',exact=True).click()
        await expect(page.get_by_role('heading',name='تفاصيل التسليم',level=1)).to_be_visible()
        await expect(page.get_by_role('main')).not_to_contain_text('HIDDEN_BROWSER_DELIVERY_REASON')
        await page.get_by_role('link',name='تسليم الطلب وسجله',exact=True).click()
        await expect(page.get_by_role('main')).to_contain_text('السداد مكتمل')
        await self.snapshot(page,f'delivery-workspace-{suffix}.png',width)
        await page.get_by_label('كمية تسليم TAX-BROWSER (البند 1)',exact=True).fill('1')
        await page.get_by_label('سبب التسليم',exact=True).fill('Synthetic remaining delivery')
        await page.get_by_role('button',name='تأكيد التسليم',exact=True).click()
        await page.get_by_role('link',name='تصحيح التسليم كاملًا',exact=True).click()
        await expect(page.get_by_role('heading',name='تصحيح التسليم الكامل',level=1)).to_be_visible()
        await self.snapshot(page,f'delivery-confirm-{suffix}.png',width)
        await page.get_by_label('أؤكد إعادة الأصناف وتصحيح التسليم كاملًا دون رد مالي',exact=True).check()
        await page.get_by_label('سبب تصحيح التسليم',exact=True).fill('HIDDEN_BROWSER_CORRECTION_REASON')
        await page.get_by_role('button',name='تأكيد تصحيح التسليم كاملًا',exact=True).click()
        await expect(page.get_by_role('heading',name='تفاصيل تصحيح التسليم',level=1)).to_be_visible()
        await expect(page.get_by_role('main')).not_to_contain_text('HIDDEN_BROWSER_CORRECTION_REASON')
        await page.get_by_role('link',name='التسليم الأصلي',exact=True).click()
        await expect(page.get_by_role('main')).to_contain_text('تسليم مصحح بالكامل')
        await page.get_by_role('link',name='تسليم الطلب وسجله',exact=True).click()
        await expect(page.get_by_role('main')).to_contain_text('لا توجد كميات غير مسلّمة')
        await expect(page.get_by_role('button',name='تأكيد التسليم',exact=True)).to_have_count(0)
        await self.snapshot(page,f'delivery-corrected-{suffix}.png',width)

    async def test_desktop_paid_partial_full_and_correction(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            page=await browser.new_page(viewport={'width':1440,'height':1000})
            await self.workflow(page)
            await browser.close()

    async def test_phone_nojs_paid_partial_full_and_correction(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            page=await browser.new_page(viewport={'width':390,'height':844},java_script_enabled=False)
            await self.workflow(page,True)
            await browser.close()
