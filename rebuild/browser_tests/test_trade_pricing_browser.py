import uuid
from asgiref.sync import sync_to_async
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright,expect
from access.services import assign_role
from catalog.services import create_product,create_variant
from catalog.models import PriceRule
from wholesale.services import save_customer
from clinical.models import Customer
from finance.models import JournalEntry
from inventory.models import StockMovement
from . import test_workspace_browser as fixtures
from . import test_cost_setup_browser as snapshots


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TradePricingBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.WorkspaceBrowserTests.sign_in
    snapshot=snapshots.CostSetupBrowserTests.snapshot
    def setUp(self):
        fixtures.WorkspaceBrowserTests.setUp(self)
        with tenant_context(self.company):
            owner=get_user_model().objects.get(username='owner')
            assign_role(owner.pk,user_id=get_user_model().objects.get(username='sara').pk,role_code='catalog_reader')
            r=save_customer(owner.pk,code='TRADE-PRICE',data=dict(name='عميل أسعار الجملة التجريبي',phone='',email='',address='',tax_reference='',active=True),
                branch_ids=[self.branch_id],credit_enabled=False,credit_limit='0',payment_days=0,expected_version=0,operation_key=uuid.uuid4(),reason='Synthetic pricing setup')
            self.profile=str(r.customer_id)
            p=create_product(owner.pk,code_value='TRADE-P',name='إكسسوار تجريبي',kind='accessory')
            for suffix in ('DESKTOP','PHONE'):
                create_variant(owner.pk,product_id=p.pk,sku='PRICE-'+suffix,unit='piece',base_price='100',specifications={'size':suffix})
        connection.set_schema_to_public()
    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    async def test_desktop_phone_nojs_create_preview_disable_and_reader(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            for phone in (False,True):
                suffix='phone' if phone else 'desktop';sku='PRICE-'+suffix.upper()
                ctx=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},java_script_enabled=not phone)
                reader=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},java_script_enabled=not phone)
                page=await ctx.new_page();read=await reader.new_page()
                await self.sign_in(page)
                await page.goto(f'{self.live_server_url}/trade-customers/{self.branch_id}/{self.profile}/')
                await page.get_by_role('link',name='أسعار عميل الجملة',exact=True).click()
                url=page.url
                await page.get_by_label('رمز المتغير SKU',exact=True).fill(sku)
                await page.get_by_label('سعر الوحدة قبل الضريبة SAR',exact=True).fill('19.99')
                await page.get_by_label('الحد الأدنى للكمية',exact=True).fill('2')
                await page.get_by_role('button',name='حفظ سعر العميل',exact=True).click()
                await expect(page.get_by_role('heading',name=sku+' · إكسسوار تجريبي',exact=True)).to_be_visible()
                await page.get_by_label('رمز المتغير للمعاينة SKU',exact=True).fill(sku)
                await page.get_by_label('كمية المعاينة',exact=True).fill('3')
                await page.get_by_role('button',name='معاينة السعر',exact=True).click()
                await expect(page.get_by_role('status')).to_contain_text('59.97 SAR')
                await expect(page.get_by_role('status')).to_contain_text('سعر العميل')
                await self.snapshot(page,f'trade-price-owner-{suffix}.png',phone)
                await self.sign_in(read,'sara');await read.goto(url)
                await expect(read.get_by_role('button',name='حفظ سعر العميل',exact=True)).to_have_count(0)
                await read.get_by_label('رمز المتغير للمعاينة SKU',exact=True).fill(sku)
                await read.get_by_label('كمية المعاينة',exact=True).fill('3')
                await read.get_by_role('button',name='معاينة السعر',exact=True).click()
                await expect(read.get_by_role('status')).to_contain_text('59.97 SAR')
                await self.snapshot(read,f'trade-price-reader-{suffix}.png',phone)
                await page.get_by_role('button',name='إيقاف سعر '+sku,exact=True).click()
                await page.get_by_label('رمز المتغير للمعاينة SKU',exact=True).fill(sku)
                await page.get_by_label('كمية المعاينة',exact=True).fill('3')
                await page.get_by_role('button',name='معاينة السعر',exact=True).click()
                await expect(page.get_by_role('status')).to_contain_text('300.00 SAR')
                await self.snapshot(page,f'trade-price-disabled-{suffix}.png',phone)
                await ctx.close();await reader.close()
            await browser.close()
        def verify():
            with tenant_context(self.company):
                self.assertEqual(PriceRule.objects.count(),2);self.assertEqual(PriceRule.objects.filter(active=True).count(),0)
                self.assertEqual(Customer.objects.count(),0);self.assertEqual(JournalEntry.objects.count(),0);self.assertEqual(StockMovement.objects.count(),0)
        await sync_to_async(verify,thread_sensitive=True)()
