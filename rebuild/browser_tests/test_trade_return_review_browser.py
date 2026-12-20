import uuid
from asgiref.sync import sync_to_async
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright,expect
from wholesale.deliveries import deliver
from wholesale.collections import record_collection
from wholesale.models import TradeDelivery,TradeCollection
from inventory.models import CostPool,StockMovement
from finance.models import JournalEntry
from . import test_trade_deliveries_browser as fixtures


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TradeReturnReviewBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.TradeDeliveriesBrowserTests.sign_in
    snapshot=fixtures.TradeDeliveriesBrowserTests.snapshot
    def setUp(self):
        fixtures.TradeDeliveriesBrowserTests.setUp(self)
        with tenant_context(self.company):
            owner=get_user_model().objects.get(username='owner');self.deliveries=[]
            for invoice in self.invoices:
                row=deliver(owner.pk,branch_id=self.branch_id,customer_id=self.profile,invoice_id=invoice,line_position=1,quantity=1,expected_remaining=1,operation_key=uuid.uuid4(),reason='Synthetic return-review original delivery')
                self.deliveries.append(str(row.pk))
            for i,amount in enumerate(('80.00','115.00')):
                record_collection(owner.pk,branch_id=self.branch_id,customer_id=self.profile,invoice_id=self.invoices[i],source_kind='bank',proposed_amount=amount,expected_open='115.00',expected_source_version=1,
                    reference=f'RETURN-REVIEW-BROWSER-PAID-{i}',reason='Synthetic actual collection before return review',operation_key=uuid.uuid4())
            self.before=(TradeDelivery.objects.count(),TradeCollection.objects.count(),StockMovement.objects.count(),JournalEntry.objects.count(),list(CostPool.objects.values('quantity','value','version')))
        connection.set_schema_to_public()
    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    async def test_desktop_phone_nojs_original_delivery_credit_proposal_and_denial(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            for i,phone in enumerate((False,True)):
                suffix='phone' if phone else 'desktop'
                context=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},java_script_enabled=not phone)
                page=await context.new_page();await self.sign_in(page,'owner')
                delivery=f'{self.live_server_url}/trade-customers/{self.branch_id}/{self.profile}/deliveries/{self.deliveries[i]}/'
                await page.goto(delivery);await page.get_by_role('link',name='مراجعة مرتجع هذا التسليم',exact=True).click();url=page.url
                await expect(page.get_by_role('heading',name='مراجعة مرتجع الجملة',exact=True)).to_be_visible()
                await expect(page.get_by_role('main')).to_contain_text('مراجعة المبالغ قبل الاعتماد')
                await expect(page.get_by_role('main')).to_contain_text('115.00 SAR')
                await expect(page.get_by_role('main')).to_contain_text('10.00 SAR')
                position=page.get_by_role('heading',name='أثر المرتجع المقترح على العميل',exact=True).locator('..')
                await expect(position).to_contain_text('80.00 SAR' if not phone else '115.00 SAR')
                await expect(page.get_by_role('button',name='اعتماد المرتجع',exact=True)).to_have_count(0)
                await self.snapshot(page,f'trade-return-review-{suffix}.png',phone)
                await page.get_by_label('كمية المرتجع المقترحة',exact=True).fill('2');await page.get_by_role('button',name='مراجعة المبالغ والتكلفة',exact=True).click()
                await expect(page.get_by_role('alert')).to_be_visible()
                await self.snapshot(page,f'trade-return-review-invalid-{suffix}.png',phone)
                await self.sign_in(page,'sara');response=await page.goto(url);self.assertEqual(response.status,403)
                await context.close()
            await browser.close()
        def verify():
            with tenant_context(self.company):
                self.assertEqual(self.before,(TradeDelivery.objects.count(),TradeCollection.objects.count(),StockMovement.objects.count(),JournalEntry.objects.count(),list(CostPool.objects.values('quantity','value','version'))))
        await sync_to_async(verify,thread_sensitive=True)()
