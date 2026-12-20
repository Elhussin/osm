from asgiref.sync import sync_to_async
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright,expect
from purchasing.models import PurchaseInvoice
from purchasing.returns import settlement
from inventory.models import CostPool
from . import test_purchase_returns_browser as fixtures


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SupplierRefundsBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.PurchaseReturnsBrowserTests.sign_in
    snapshot=fixtures.PurchaseReturnsBrowserTests.snapshot
    pay=fixtures.PurchaseReturnsBrowserTests.pay
    correct_payment=fixtures.PurchaseReturnsBrowserTests.correct_payment

    def setUp(self):fixtures.PurchaseReturnsBrowserTests.setUp(self)
    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    async def receive(self,page,kind,value,reference):
        await page.goto(self.live_server_url+f'/supplier-refunds/{self.branch_id}/invoice/{self.invoice_id}/')
        await page.get_by_label('وجهة المبلغ المسترد',exact=True).select_option(kind)
        await page.get_by_label('المبلغ المستلم من المورد',exact=True).fill(value)
        await page.get_by_label('مرجع استلام المبلغ',exact=True).fill(reference)
        await page.get_by_label('بيان الاسترداد',exact=True).fill('استلام مبلغ تجريبي من المورد')
        await page.get_by_role('button',name='مراجعة الاسترداد',exact=True).click()
        await page.get_by_label('أؤكد استلام المبلغ فعليًا في الوجهة المحددة وأعتمد سند الاسترداد',exact=True).check()
        await page.get_by_role('button',name='اعتماد استرداد المورد',exact=True).click()
        await expect(page.get_by_role('heading',name='سند استرداد من المورد',exact=True)).to_be_visible()

    async def correct_refund(self,page,reference):
        await page.get_by_label('مرجع تصحيح الاسترداد',exact=True).fill(reference)
        await page.get_by_label('سبب تصحيح الاسترداد',exact=True).fill('تصحيح استلام المبلغ التجريبي')
        await page.get_by_label('أؤكد إلغاء الاسترداد أو إعادة المبلغ فعليًا وأعتمد التصحيح',exact=True).check()
        await page.get_by_role('button',name='اعتماد تصحيح الاسترداد',exact=True).click()
        await expect(page.get_by_role('heading',name='سند تصحيح استرداد المورد',exact=True)).to_be_visible()

    async def test_desktop_phone_nojs_refund_destinations_credit_statement_and_corrections(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            for phone in (False,True):
                context=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},java_script_enabled=not phone)
                page=await context.new_page();await self.sign_in(page);suffix='phone' if phone else 'desktop'
                await self.pay(page,'bank','4.56','REFUND-ORIGINAL-PAY-'+suffix);payment_url=page.url
                await page.goto(self.live_server_url+f'/purchase-returns/{self.branch_id}/line/{self.line_id}/')
                await page.get_by_label('الكمية المعادة بوحدة الاستلام',exact=True).fill('1')
                await page.get_by_label('مرجع إشعار مرتجع المورد',exact=True).fill('REFUND-RETURN-'+suffix)
                await page.get_by_label('سبب المرتجع',exact=True).fill('مرتجع تجريبي قبل استرداد المبلغ')
                await page.get_by_role('button',name='مراجعة المرتجع',exact=True).click()
                await page.get_by_label('راجعت الكمية والقيم وأعتمد المرتجع والرصيد المستحق',exact=True).check()
                await page.get_by_role('button',name='اعتماد مرتجع الشراء',exact=True).click();return_url=page.url
                await self.receive(page,'bank','2.00','REFUND-BANK-'+suffix);bank_url=page.url
                await self.snapshot(page,f'supplier-refund-bank-{suffix}.png',phone)
                await self.receive(page,'treasury','2.56','REFUND-TREASURY-'+suffix);treasury_url=page.url
                await page.goto(self.live_server_url+f'/suppliers/{self.supplier_id}/invoices/')
                await expect(page.get_by_role('main')).to_contain_text('المبالغ المستردة من المورد')
                await expect(page.get_by_role('main')).to_contain_text('4.56 SAR')
                await self.snapshot(page,f'supplier-refund-statement-{suffix}.png',phone)
                await page.goto(bank_url);await self.correct_refund(page,'REFUND-BANK-INVERSE-'+suffix)
                await page.goto(treasury_url);await self.correct_refund(page,'REFUND-TREASURY-INVERSE-'+suffix)
                await self.snapshot(page,f'supplier-refund-correction-{suffix}.png',phone)
                await page.goto(return_url)
                await page.get_by_label('مرجع تصحيح المرتجع',exact=True).fill('REFUND-RETURN-INVERSE-'+suffix)
                await page.get_by_label('سبب التصحيح',exact=True).fill('تصحيح المرتجع بعد تصحيح الاستردادات')
                await page.get_by_label('أعتمد إعادة كمية المرتجع وعكس أثره المالي بالقيم المحفوظة',exact=True).check()
                await page.get_by_role('button',name='تصحيح مرتجع الشراء',exact=True).click()
                await expect(page.get_by_role('heading',name='تصحيح مرتجع شراء',exact=True)).to_be_visible()
                await page.goto(payment_url);await self.correct_payment(page,'REFUND-PAY-INVERSE-'+suffix)
                await context.close()
            await browser.close()
        def verify():
            with tenant_context(self.company):
                position=settlement(PurchaseInvoice.objects.get(pk=self.invoice_id))
                self.assertEqual((position['paid'],position['returned'],position['refunded'],position['supplier_receivable']),(0,0,0,0))
                self.assertEqual(self.values,list(CostPool.objects.order_by('pk').values_list('pk','quantity','value')))
        await sync_to_async(verify,thread_sensitive=True)()
