from asgiref.sync import sync_to_async
from decimal import Decimal
from django.db import connection
from django.test import override_settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright, expect
from purchasing.models import PurchaseInvoiceLine
from purchasing.returns import settlement
from inventory.models import CostPool
from . import test_supplier_payments_browser as fixtures


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PurchaseReturnsBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.SupplierPaymentsBrowserTests.sign_in
    snapshot=fixtures.SupplierPaymentsBrowserTests.snapshot
    pay=fixtures.SupplierPaymentsBrowserTests.pay
    correct_payment=fixtures.SupplierPaymentsBrowserTests.correct

    def setUp(self):
        fixtures.SupplierPaymentsBrowserTests.setUp(self)
        with tenant_context(self.company):
            self.line_id=PurchaseInvoiceLine.objects.get(invoice_id=self.invoice_id).pk
            self.values=list(CostPool.objects.order_by('pk').values_list('pk','quantity','value'))
        connection.set_schema_to_public()

    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    async def test_desktop_phone_nojs_return_credit_statement_and_saved_correction(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            for phone in (False,True):
                context=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},java_script_enabled=not phone)
                page=await context.new_page();await self.sign_in(page);suffix='phone' if phone else 'desktop'
                await self.pay(page,'bank','4.56','RETURN-BANK-'+suffix);payment_url=page.url
                await page.goto(self.live_server_url+f'/purchases/{self.branch_id}/invoices/{self.invoice_id}/')
                await page.get_by_role('link',name='مرتجع هذا البند وسنداته',exact=True).click()
                await page.get_by_label('الكمية المعادة بوحدة الاستلام',exact=True).fill('1')
                await page.get_by_label('مرجع إشعار مرتجع المورد',exact=True).fill('RETURN-'+suffix)
                await page.get_by_label('سبب المرتجع',exact=True).fill('إعادة بند الاستلام التجريبي إلى المورد')
                await page.get_by_role('button',name='مراجعة المرتجع',exact=True).click()
                await expect(page.get_by_role('heading',name='مراجعة القيم الأصلية',exact=True)).to_be_visible()
                await self.snapshot(page,f'purchase-return-review-{suffix}.png',phone)
                await page.get_by_label('راجعت الكمية والقيم وأعتمد المرتجع والرصيد المستحق',exact=True).check()
                await page.get_by_role('button',name='اعتماد مرتجع الشراء',exact=True).click()
                await expect(page.get_by_role('heading',name='سند مرتجع شراء',exact=True)).to_be_visible()
                await expect(page.get_by_role('main')).to_contain_text('4.56 SAR');return_url=page.url
                await self.snapshot(page,f'purchase-return-credit-{suffix}.png',phone)
                await page.goto(self.live_server_url+f'/suppliers/{self.supplier_id}/invoices/')
                await expect(page.get_by_role('main')).to_contain_text('الرصيد المستحق على المورد')
                await self.snapshot(page,f'purchase-return-statement-{suffix}.png',phone)
                await page.goto(return_url)
                await page.get_by_label('مرجع تصحيح المرتجع',exact=True).fill('RETURN-CORRECT-'+suffix)
                await page.get_by_label('سبب التصحيح',exact=True).fill('إلغاء مرتجع البند التجريبي')
                await page.get_by_label('أعتمد إعادة كمية المرتجع وعكس أثره المالي بالقيم المحفوظة',exact=True).check()
                await page.get_by_role('button',name='تصحيح مرتجع الشراء',exact=True).click()
                await expect(page.get_by_role('heading',name='تصحيح مرتجع شراء',exact=True)).to_be_visible()
                await page.goto(payment_url);await self.correct_payment(page,'RETURN-PAYMENT-CORRECT-'+suffix)
                await context.close()
            await browser.close()
        def verify():
            with tenant_context(self.company):
                from purchasing.models import PurchaseInvoice
                self.assertEqual(settlement(PurchaseInvoice.objects.get(pk=self.invoice_id))['supplier_receivable'],Decimal('0.00'))
                self.assertEqual(self.values,list(CostPool.objects.order_by('pk').values_list('pk','quantity','value')))
        await sync_to_async(verify,thread_sensitive=True)()
