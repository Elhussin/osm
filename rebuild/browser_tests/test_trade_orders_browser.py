import uuid
from asgiref.sync import sync_to_async
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright,expect
from finance.services import save_fiscal_profile
from finance_tests.test_fiscal import data
from sales.taxes import revise_treatment
from catalog.models import Variant
from wholesale.models import TradeOrder,TradeOrderRevision
from clinical.models import Customer
from inventory.models import StockMovement
from finance.models import JournalEntry
from sales.models import CashShift,SaleOrder
from . import test_trade_pricing_browser as fixtures


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TradeOrdersBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.TradePricingBrowserTests.sign_in
    snapshot=fixtures.TradePricingBrowserTests.snapshot
    def setUp(self):
        fixtures.TradePricingBrowserTests.setUp(self)
        with tenant_context(self.company):
            owner=get_user_model().objects.get(username='owner')
            save_fiscal_profile(owner.pk,data=data(),expected_version=0,operation_key=uuid.uuid4(),reason='Synthetic seller')
            for v in Variant.objects.all():
                revise_treatment(owner.pk,variant_id=v.pk,expected_version=0,valid_from=timezone.localdate(),state='reviewed',category='S',basis='Synthetic evidence',operation_key=uuid.uuid4(),reason='Synthetic tax')
        connection.set_schema_to_public()
    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    async def test_desktop_phone_nojs_multiline_save_edit_cancel(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            for phone in (False,True):
                suffix='phone' if phone else 'desktop'
                context=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},java_script_enabled=not phone)
                page=await context.new_page();await self.sign_in(page)
                await page.goto(f'{self.live_server_url}/trade-customers/{self.branch_id}/{self.profile}/')
                await page.get_by_role('link',name='طلبات الجملة الآجلة',exact=True).click()
                await page.get_by_role('link',name='إنشاء مسودة جملة',exact=True).click()
                await page.locator('#id_lines-0-sku').fill('PRICE-DESKTOP')
                await page.locator('#id_lines-0-quantity').fill('2')
                await page.locator('#id_lines-0-discount_kind').select_option('amount')
                await page.locator('#id_lines-0-discount_value').fill('10')
                await page.get_by_label('سبب حفظ المسودة',exact=True).fill('إنشاء طلب جملة تجريبي')
                await page.get_by_label('خصم الإجمالي',exact=True).fill('20')
                await page.get_by_role('button',name='إضافة بند',exact=True).click()
                await page.locator('#id_lines-1-sku').fill('PRICE-PHONE')
                await page.locator('#id_lines-1-quantity').fill('1')
                await page.locator('#id_lines-1-discount_kind').select_option('amount')
                await page.locator('#id_lines-1-discount_value').fill('0')
                await page.get_by_role('button',name='حفظ مسودة الجملة',exact=True).click()
                await expect(page.get_by_role('heading',name='مسودة طلب جملة',exact=True)).to_be_visible()
                await expect(page.get_by_role('main')).to_contain_text('315.00 SAR')
                await self.snapshot(page,f'trade-order-saved-{suffix}.png',phone)
                await page.get_by_role('link',name='تعديل المسودة',exact=True).click()
                await page.get_by_label('خصم الإجمالي',exact=True).fill('30')
                await page.get_by_label('سبب حفظ المسودة',exact=True).fill('تعديل الخصم التجريبي')
                await page.get_by_role('button',name='حفظ مسودة الجملة',exact=True).click()
                await expect(page.get_by_role('main')).to_contain_text('305.00 SAR')
                await self.snapshot(page,f'trade-order-edited-{suffix}.png',phone)
                await page.get_by_label('سبب إلغاء المسودة',exact=True).fill('إلغاء طلب تجريبي')
                await page.get_by_role('button',name='إلغاء المسودة وحفظ سجلها',exact=True).click()
                await expect(page.get_by_role('heading',name='ملغى · الإصدار 3',exact=True)).to_be_visible()
                await expect(page.get_by_role('link',name='تعديل المسودة',exact=True)).to_have_count(0)
                await self.snapshot(page,f'trade-order-cancelled-{suffix}.png',phone)
                await context.close()
            await browser.close()
        def verify():
            with tenant_context(self.company):
                self.assertEqual(TradeOrder.objects.count(),2);self.assertEqual(TradeOrderRevision.objects.count(),6)
                for model in (Customer,StockMovement,JournalEntry,CashShift,SaleOrder):self.assertEqual(model.objects.count(),0)
        await sync_to_async(verify,thread_sensitive=True)()
