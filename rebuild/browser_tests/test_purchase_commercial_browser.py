from asgiref.sync import sync_to_async
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright,expect
from inventory.models import CostPool
from inventory.cost_book import epoch_detail
from purchasing.models import PurchaseInvoice,PurchaseReturn,SupplierPayment
from purchasing.returns import settlement
from wholesale.models import TradeInvoice,TradeDelivery,TradeRefund
from purchasing_tests.test_commercial_cycle import prepare_supplier_and_funds
from . import test_trade_cycle_browser as commercial
from . import test_supplier_payments_browser as supplier_payments
from . import test_supplier_refunds_browser as supplier_refunds


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PurchaseCommercialBrowserTests(commercial.CommercialCycleBrowserTests):
    # Reuse its workflow helper, without rerunning its separate acceptance case.
    test_desktop_phone_nojs_complete_actual_cycle_and_saved_inverse_chain=None
    pay=supplier_payments.SupplierPaymentsBrowserTests.pay
    correct_payment=supplier_payments.SupplierPaymentsBrowserTests.correct
    receive=supplier_refunds.SupplierRefundsBrowserTests.receive
    correct_refund=supplier_refunds.SupplierRefundsBrowserTests.correct_refund
    def setUp(self):
        super().setUp()
        with tenant_context(self.company):
            self.supplier=prepare_supplier_and_funds(self.owner_id,self.branch_id,'COL-BANK');self.supplier_id=str(self.supplier.pk);self.baseline=self.ledger()
        self.today=timezone.localdate().isoformat();connection.set_schema_to_public()

    async def test_desktop_phone_nojs_purchase_shared_cost_sale_supplier_returns_and_inverses(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            for phone in (False,True):
                suffix='phone' if phone else 'desktop'
                context=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},java_script_enabled=not phone)
                page=await context.new_page();await self.sign_in(page,'owner')
                await page.goto(self.live_server_url+'/purchases/');await page.get_by_role('link',name='مسودة شراء جديدة',exact=True).click()
                await page.get_by_label('رمز المورد',exact=True).fill('COMPOSED-SUP');await page.get_by_label('مرجع فاتورة المورد',exact=True).fill('SYNTHETIC-M09-'+suffix)
                await page.get_by_label('تاريخ فاتورة المورد',exact=True).fill(self.today);await page.get_by_label('تاريخ الاستحقاق',exact=True).fill(self.today);await page.get_by_label('سبب حفظ المسودة',exact=True).fill('شراء لتجربة المتوسط المرجح مع الجملة')
                await page.get_by_label('رمز الصنف SKU (البند 1)',exact=True).fill('PRICE-DESKTOP');await page.get_by_label('وحدة الصنف (البند 1)',exact=True).select_option('piece')
                await page.get_by_label('الكمية (البند 1)',exact=True).fill('3');await page.get_by_label('تكلفة الوحدة دون الضريبة (البند 1)',exact=True).fill('20');await page.get_by_label('خصم مبلغ البند (البند 1)',exact=True).fill('0')
                await page.get_by_label('ضريبة البند من فاتورة المورد (البند 1)',exact=True).fill('0');await page.get_by_label('معالجة الضريبة المقترحة (البند 1)',exact=True).select_option('cost');await page.get_by_label('مرجع مراجعة الضريبة (البند 1)',exact=True).fill('بيانات شراء تجريبية دون اعتماد ضريبي')
                await page.get_by_role('button',name='حفظ مسودة الشراء',exact=True).click();await page.get_by_label('سبب ترحيل الشراء',exact=True).fill('استلام الشراء وترحيله معًا')
                await page.get_by_label('أؤكد استلام البضاعة واعتماد فاتورة المورد وترحيل القيود والمخزون',exact=True).check();await page.get_by_role('button',name='ترحيل الشراء واستلام المخزون',exact=True).click()
                await expect(page.get_by_role('main')).to_contain_text('60.00 SAR');purchase=page.url;self.invoice_id=page.url.rstrip('/').split('/')[-1]
                await self.pay(page,'bank','60','SYNTHETIC-M09-PAY-'+suffix);payment=page.url
                # Existing actual sale helper creates all business vouchers through UI and restores its cost27.50/2 basis.
                await self.run_sale_cycle(page,suffix,phone)
                await self.sign_in(page,'owner');await page.goto(purchase);await page.get_by_role('link',name='مرتجع هذا البند وسنداته',exact=True).click()
                await page.get_by_label('الكمية المعادة بوحدة الاستلام',exact=True).fill('3');await page.get_by_label('مرجع إشعار مرتجع المورد',exact=True).fill('SYNTHETIC-M09-RETURN-'+suffix);await page.get_by_label('سبب المرتجع',exact=True).fill('إعادة تكلفة الشراء الأصلية بعد دورة الجملة')
                await page.get_by_role('button',name='مراجعة المرتجع',exact=True).click();await page.get_by_label('راجعت الكمية والقيم وأعتمد المرتجع والرصيد المستحق',exact=True).check();await page.get_by_role('button',name='اعتماد مرتجع الشراء',exact=True).click();returned=page.url
                await expect(page.get_by_role('main')).to_contain_text('60.00 SAR');await self.receive(page,'bank','60','SYNTHETIC-M09-REFUND-'+suffix)
                await self.snapshot(page,f'purchase-trade-refund-{suffix}.png',phone);await self.correct_refund(page,'SYNTHETIC-M09-REFUND-CORR-'+suffix)
                await page.goto(returned);await page.get_by_label('مرجع تصحيح المرتجع',exact=True).fill('SYNTHETIC-M09-RETURN-CORR-'+suffix);await page.get_by_label('سبب التصحيح',exact=True).fill('استعادة الكمية والقيمة الأصلية للمورد')
                await page.get_by_label('أعتمد إعادة كمية المرتجع وعكس أثره المالي بالقيم المحفوظة',exact=True).check();await page.get_by_role('button',name='تصحيح مرتجع الشراء',exact=True).click();await expect(page.get_by_role('heading',name='تصحيح مرتجع شراء',exact=True)).to_be_visible()
                await page.goto(payment);await self.correct_payment(page,'SYNTHETIC-M09-PAY-CORR-'+suffix)
                await page.goto(purchase);await page.get_by_label('سبب عكس الشراء',exact=True).fill('إعادة دورة المشتريات والجملة إلى أصلها');await page.get_by_label('أؤكد عكس فاتورة الشراء واسترداد المخزون والقيود المحاسبية',exact=True).check()
                await page.get_by_role('button',name='عكس فاتورة الشراء واسترداد المخزون',exact=True).click();await expect(page.get_by_role('main')).to_contain_text('عكس')
                await self.snapshot(page,f'purchase-trade-restored-{suffix}.png',phone);await context.close()
            await browser.close()
        def verify():
            with tenant_context(self.company):
                self.assertEqual((PurchaseInvoice.objects.count(),PurchaseReturn.objects.count(),SupplierPayment.objects.count()),(4,4,8))
                for model in (TradeInvoice,TradeDelivery,TradeRefund):self.assertEqual(model.objects.count(),4)
                for row in TradeDelivery.objects.filter(reverses__isnull=True):self.assertEqual(str(row.total_cost),'13.75')
                pool=CostPool.objects.get(epoch=self.epoch,variant=self.variant);self.assertEqual((pool.quantity,pool.value),(5,50));self.assertEqual(self.ledger(),self.baseline)
                for row in PurchaseInvoice.objects.filter(reverses__isnull=True):self.assertEqual(settlement(row)['outstanding'],0)
                book=epoch_detail(self.owner_id,branch_id=self.branch_id,epoch_id=self.epoch.pk)
                for key in ('source_match','pool_match','ledger_match'):self.assertTrue(book[key],key)
        await sync_to_async(verify,thread_sensitive=True)()
