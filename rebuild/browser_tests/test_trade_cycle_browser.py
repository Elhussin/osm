import uuid
from decimal import Decimal
from asgiref.sync import sync_to_async
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.db.models import Sum,F
from django.test import override_settings
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright,expect
from wholesale.services import save_customer
from wholesale.models import CustomerRevision,TradeOrderRevision,TradeInvoice,TradeCollection,TradeDelivery,TradeReturn,TradeRefund
from wholesale.invoices import credit_status
from inventory.models import CostPool
from inventory.cost_book import epoch_detail
from catalog.models import Variant
from finance.models import JournalLine
from wholesale_tests.invoice_review_fixtures import configure_posting
from wholesale_tests.test_deliveries import configure_book
from wholesale_tests.test_collections import configure_sources
from . import test_trade_orders_browser as fixtures


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CommercialCycleBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.TradeOrdersBrowserTests.sign_in
    snapshot=fixtures.TradeOrdersBrowserTests.snapshot
    def setUp(self):
        fixtures.TradeOrdersBrowserTests.setUp(self)
        with tenant_context(self.company):
            owner=get_user_model().objects.get(username='owner');profile=CustomerRevision.objects.latest('version')
            save_customer(owner.pk,customer_id=profile.customer_id,data=profile.data,branch_ids=profile.branch_ids,credit_enabled=True,credit_limit='1000',payment_days=30,expected_version=profile.version,operation_key=uuid.uuid4(),reason='Synthetic composed browser terms')
            configure_posting(owner.pk,self.branch_id);configure_sources(owner.pk,self.branch_id)
            self.variant=Variant.objects.get(sku='PRICE-DESKTOP');self.epoch=configure_book(owner.pk,self.branch_id,self.variant.pk);self.owner_id=owner.pk
            self.assertFalse(TradeInvoice.objects.exists());self.assertFalse(TradeOrderRevision.objects.exists());self.baseline=self.ledger()
        connection.set_schema_to_public()
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def ledger(self):return {r['account_id']:r['balance'] for r in JournalLine.objects.values('account_id').annotate(balance=Sum(F('debit')-F('credit'))) if r['balance']}

    async def run_sale_cycle(self,page,suffix,phone):
        await page.goto(f'{self.live_server_url}/trade-customers/{self.branch_id}/{self.profile}/')
        await page.get_by_role('link',name='طلبات الجملة الآجلة',exact=True).click();await page.get_by_role('link',name='إنشاء مسودة جملة',exact=True).click()
        await page.locator('#id_lines-0-sku').fill('PRICE-DESKTOP');await page.locator('#id_lines-0-quantity').fill('1')
        await page.locator('#id_lines-0-discount_kind').select_option('amount');await page.locator('#id_lines-0-discount_value').fill('0')
        await page.get_by_label('خصم الإجمالي',exact=True).fill('0');await page.get_by_label('سبب حفظ المسودة',exact=True).fill('إنشاء دورة الجملة التجريبية')
        await page.get_by_role('button',name='حفظ مسودة الجملة',exact=True).click();order=page.url
        await page.get_by_role('link',name='مراجعة حجز الائتمان',exact=True).click();await page.get_by_label('سبب الإجراء الائتماني',exact=True).fill('حجز ائتمان الدورة التجريبية')
        await page.get_by_role('button',name='اعتماد وحجز الائتمان',exact=True).click()
        await page.get_by_role('link',name='مراجعة فاتورة الجملة الآجلة',exact=True).click();await page.get_by_label('سبب العملية المحاسبية',exact=True).fill('ترحيل فاتورة الدورة التجريبية')
        await page.get_by_role('button',name='ترحيل الفاتورة والذمة محليًا',exact=True).click();invoice=page.url
        await page.get_by_role('link',name='تسليم البند 1',exact=True).click();await page.get_by_label('كمية التسليم',exact=True).fill('1');await page.get_by_label('سبب التسليم',exact=True).fill('تسليم الآجل قبل التحصيل')
        await page.get_by_role('button',name='تسجيل التسليم والمخزون والتكلفة',exact=True).click();delivery=page.url
        await page.get_by_role('link',name='العودة إلى الفاتورة',exact=True).click();await page.get_by_role('link',name='تحصيل إلى البنك',exact=True).click()
        await page.get_by_label('مبلغ التحصيل SAR',exact=True).fill('80');await page.get_by_label('مرجع التحصيل',exact=True).fill('SYNTHETIC-CYCLE-'+suffix);await page.get_by_label('سبب تسجيل التحصيل',exact=True).fill('تحصيل جزئي للدورة التجريبية')
        await page.get_by_role('button',name='تسجيل التحصيل والقيد',exact=True).click();collection=page.url
        await page.goto(delivery);await page.get_by_role('link',name='مراجعة مرتجع هذا التسليم',exact=True).click();await page.get_by_label('سبب المرتجع أو تصحيحه',exact=True).fill('مرتجع أصلي للدورة التجريبية')
        await page.get_by_role('button',name='اعتماد المرتجع والمخزون والقيود',exact=True).click();returned=page.url
        await expect(page.get_by_role('main')).to_contain_text('80.00 SAR')
        await page.get_by_role('link',name='التسليم الأصلي',exact=True).click();await page.get_by_role('link',name='العودة إلى الفاتورة',exact=True).click()
        await page.get_by_role('link',name='رد الرصيد من البنك',exact=True).click();await page.get_by_label('مرجع الرد',exact=True).fill('SYNTHETIC-CYCLE-REFUND-'+suffix);await page.get_by_label('سبب تسجيل الرد',exact=True).fill('رد رصيد الدورة التجريبية')
        await page.get_by_role('button',name='تسجيل رد الرصيد والقيد',exact=True).click();refund=page.url
        await expect(page.get_by_role('main')).to_contain_text('0.00 SAR');await self.snapshot(page,f'trade-cycle-refund-{suffix}.png',phone)
        await page.goto(returned);await page.get_by_label('سبب المرتجع أو تصحيحه',exact=True).fill('منع تصحيح الرصيد المردود')
        await page.get_by_role('button',name='تصحيح المرتجع بالمصدر الأصلي',exact=True).click();await expect(page.get_by_role('main')).to_contain_text('صحح سندات رد رصيد العميل')
        await page.goto(refund);await page.get_by_label('سبب العملية المحاسبية',exact=True).fill('تصحيح رد الدورة التجريبية');await page.get_by_role('button',name='تصحيح سند الرد',exact=True).click()
        await expect(page.get_by_role('main')).to_contain_text('صحح سند الرد')
        await page.goto(returned);await page.get_by_label('سبب المرتجع أو تصحيحه',exact=True).fill('تصحيح مرتجع الدورة التجريبية');await page.get_by_role('button',name='تصحيح المرتجع بالمصدر الأصلي',exact=True).click()
        await expect(page.get_by_role('main')).to_contain_text('صحح المرتجع بالكمية والتكلفة والمبالغ الأصلية')
        await page.goto(collection);await page.get_by_label('سبب العملية المحاسبية',exact=True).fill('تصحيح تحصيل الدورة التجريبية');await page.get_by_role('button',name='تصحيح سند التحصيل',exact=True).click()
        await expect(page.get_by_role('main')).to_contain_text('صحح سند التحصيل')
        await page.goto(delivery);await page.get_by_label('سبب العملية المحاسبية',exact=True).fill('تصحيح تسليم الدورة التجريبية');await page.get_by_role('button',name='تصحيح التسليم بالكمية والتكلفة الأصلية',exact=True).click()
        await expect(page.get_by_role('main')).to_contain_text('استعيدت الكمية والتكلفة الأصلية')
        await page.goto(invoice);await page.get_by_label('سبب العملية المحاسبية',exact=True).fill('تصحيح فاتورة الدورة التجريبية');await page.get_by_role('button',name='تصحيح الفاتورة بالقيد الأصلي',exact=True).click()
        await expect(page.get_by_role('main')).to_contain_text('صححت الفاتورة');await page.goto(order);await page.get_by_role('link',name='تحرير حجز الائتمان',exact=True).click()
        await page.get_by_label('سبب الإجراء الائتماني',exact=True).fill('تحرير ائتمان الدورة المصححة');await page.get_by_role('button',name='تحرير الحجز وإلغاء الطلب',exact=True).click()
        await expect(page.get_by_role('link',name='تعديل المسودة',exact=True)).to_have_count(0);await self.snapshot(page,f'trade-cycle-restored-{suffix}.png',phone)
        await self.sign_in(page,'sara');response=await page.goto(refund);self.assertEqual(response.status,403)

    async def test_desktop_phone_nojs_complete_actual_cycle_and_saved_inverse_chain(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            for phone in (False,True):
                suffix='phone' if phone else 'desktop'
                context=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},java_script_enabled=not phone)
                page=await context.new_page();await self.sign_in(page,'owner')
                await self.run_sale_cycle(page,suffix,phone)
                await context.close()
            await browser.close()
        def verify():
            with tenant_context(self.company):
                for model in (TradeInvoice,TradeCollection,TradeDelivery,TradeReturn,TradeRefund):self.assertEqual(model.objects.count(),4)
                pool=CostPool.objects.get(epoch=self.epoch,variant=self.variant);self.assertEqual((pool.quantity,pool.value),(5,50));self.assertEqual(self.ledger(),self.baseline)
                book=epoch_detail(self.owner_id,branch_id=self.branch_id,epoch_id=self.epoch.pk)
                for key in ('source_match','pool_match','ledger_match'):self.assertTrue(book[key],key)
                from django.utils import timezone
                self.assertEqual(Decimal(credit_status(self.profile,timezone.localdate())['used']),0)
        await sync_to_async(verify,thread_sensitive=True)()
