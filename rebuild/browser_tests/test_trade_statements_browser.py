from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright,expect
from wholesale.collections import record_collection
from wholesale_tests.test_collections import configure_sources
from . import test_trade_collections_browser as fixtures
import uuid


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TradeStatementsBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.TradeCollectionsBrowserTests.sign_in
    snapshot=fixtures.TradeCollectionsBrowserTests.snapshot
    def setUp(self):
        fixtures.TradeCollectionsBrowserTests.setUp(self)
        with tenant_context(self.company):
            owner=get_user_model().objects.get(username='owner')
            self.receipts=[]
            for i,amount in enumerate(('40.00','115.00')):
                receipt=record_collection(owner.pk,branch_id=self.branch_id,customer_id=self.profile,invoice_id=self.invoices[i],source_kind='bank',proposed_amount=amount,expected_open='115.00',expected_source_version=1,reference=f'STATEMENT-BROWSER-{i}',reason='Synthetic statement collection',operation_key=uuid.uuid4())
                self.receipts.append(str(receipt.pk))
        connection.set_schema_to_public()
    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    async def test_desktop_phone_nojs_profile_filters_invoice_receipt_and_denial(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            for phone in (False,True):
                suffix='phone' if phone else 'desktop'
                context=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},java_script_enabled=not phone)
                page=await context.new_page();await self.sign_in(page,'accountant')
                await page.goto(f'{self.live_server_url}/trade-customers/{self.branch_id}/{self.profile}/')
                await page.get_by_role('link',name='مستحقات عميل الجملة',exact=True).click();statement=page.url
                await expect(page.get_by_role('heading',name='مستحقات عميل الجملة',exact=True)).to_be_visible()
                await page.get_by_label('حالة السداد',exact=True).select_option('partial')
                await page.get_by_role('button',name='عرض المستحقات',exact=True).click()
                await expect(page.get_by_role('main')).to_contain_text('75.00 SAR')
                await expect(page.locator('main article')).to_have_count(1)
                await self.snapshot(page,f'trade-statement-partial-{suffix}.png',phone)
                await page.locator('main article a').click()
                await expect(page.get_by_role('heading',name='فاتورة جملة محاسبية',exact=True)).to_be_visible()
                await page.locator(f'a[href$="/collections/{self.receipts[0]}/"]').click()
                await expect(page.get_by_role('heading',name='سند تحصيل جملة',exact=True)).to_be_visible()
                await page.goto(statement);await page.get_by_label('حالة السداد',exact=True).select_option('paid')
                await page.get_by_role('button',name='عرض المستحقات',exact=True).click()
                await expect(page.locator('main article')).to_have_count(1)
                await expect(page.locator('main article')).to_contain_text('مسددة بالكامل')
                await page.get_by_label('الاستحقاق',exact=True).select_option('overdue')
                await page.get_by_role('button',name='عرض المستحقات',exact=True).click()
                await expect(page.get_by_role('main')).to_contain_text('لا توجد فواتير تطابق التصفية')
                await self.snapshot(page,f'trade-statement-empty-{suffix}.png',phone)
                await self.sign_in(page,'sara');response=await page.goto(statement);self.assertEqual(response.status,403)
                await context.close()
            await browser.close()
