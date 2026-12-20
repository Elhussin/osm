import uuid
from asgiref.sync import sync_to_async
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.db.models import Sum
from django.test import override_settings
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright,expect
from wholesale.returns import post_return
from wholesale.models import TradeRefund,TradeReturn
from wholesale.positions import invoice_position
from inventory.models import CostPool
from finance.models import JournalLine
from . import test_trade_return_review_browser as fixtures


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TradeRefundsBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.TradeReturnReviewBrowserTests.sign_in
    snapshot=fixtures.TradeReturnReviewBrowserTests.snapshot
    def setUp(self):
        fixtures.TradeReturnReviewBrowserTests.setUp(self)
        with tenant_context(self.company):
            owner=get_user_model().objects.get(username='owner');self.returns=[]
            for delivery in self.deliveries:
                row=post_return(owner.pk,branch_id=self.branch_id,customer_id=self.profile,delivery_id=delivery,quantity=1,expected_line_before=0,expected_delivery_before=0,operation_key=uuid.uuid4(),reason='Synthetic original return before refund')
                self.returns.append(str(row.pk))
            self.pool_before=list(CostPool.objects.values('quantity','value','version'))
        connection.set_schema_to_public()
    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    async def test_desktop_phone_nojs_refund_credit_consumption_and_saved_inverse(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            for i,phone in enumerate((False,True)):
                suffix='phone' if phone else 'desktop'
                context=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},java_script_enabled=not phone)
                page=await context.new_page();await self.sign_in(page,'owner')
                invoice=f'{self.live_server_url}/trade-customers/{self.branch_id}/{self.profile}/invoices/{self.invoices[i]}/'
                await page.goto(invoice);await page.get_by_role('link',name='رد الرصيد من البنك',exact=True).click()
                await page.get_by_label('مرجع الرد',exact=True).fill('SYNTHETIC-BROWSER-REFUND-'+suffix)
                await page.get_by_label('سبب تسجيل الرد',exact=True).fill('رد رصيد عميل الجملة التجريبي')
                await page.get_by_role('button',name='تسجيل رد الرصيد والقيد',exact=True).click()
                await expect(page.get_by_role('heading',name='سند رد رصيد جملة',exact=True)).to_be_visible();receipt=page.url
                await expect(page.get_by_role('main')).to_contain_text('80.00 SAR' if not phone else '115.00 SAR')
                await expect(page.get_by_role('main')).to_contain_text('0.00 SAR')
                await self.snapshot(page,f'trade-refund-posted-{suffix}.png',phone)
                await page.get_by_role('link',name='قيد سند الرد',exact=True).click();await expect(page.get_by_text('عكس القيد',exact=True)).to_have_count(0)
                await page.goto(invoice);await expect(page.get_by_role('link',name='رد الرصيد من البنك',exact=True)).to_have_count(0)
                source=f'{self.live_server_url}/trade-customers/{self.branch_id}/{self.profile}/returns/{self.returns[i]}/'
                await page.goto(source);await page.get_by_label('سبب المرتجع أو تصحيحه',exact=True).fill('محاولة تصحيح رصيد مستهلك')
                await page.get_by_role('button',name='تصحيح المرتجع بالمصدر الأصلي',exact=True).click();await expect(page.get_by_role('main')).to_contain_text('صحح سندات رد رصيد العميل')
                await page.goto(receipt);await page.get_by_label('سبب العملية المحاسبية',exact=True).fill('تصحيح سند الرد بالمبالغ والحسابات الأصلية')
                await page.get_by_role('button',name='تصحيح سند الرد',exact=True).click();await expect(page.get_by_role('main')).to_contain_text('صحح سند الرد بقيد عكسي محفوظ')
                await self.snapshot(page,f'trade-refund-corrected-{suffix}.png',phone)
                await page.goto(invoice);await expect(page.get_by_role('link',name='رد الرصيد من البنك',exact=True)).to_be_visible()
                await self.sign_in(page,'sara');response=await page.goto(receipt);self.assertEqual(response.status,403)
                await context.close()
            await browser.close()
        def verify():
            with tenant_context(self.company):
                self.assertEqual(TradeRefund.objects.count(),4);self.assertEqual(TradeReturn.objects.count(),2)
                self.assertEqual(self.pool_before,list(CostPool.objects.values('quantity','value','version')))
                bank=JournalLine.objects.filter(account__code='COL-BANK').aggregate(d=Sum('debit'),c=Sum('credit'));self.assertEqual(bank['d']-bank['c'],195)
                for row in TradeReturn.objects.select_related('invoice'):self.assertEqual(invoice_position(row.invoice)['refunded'],0)
        await sync_to_async(verify,thread_sensitive=True)()
