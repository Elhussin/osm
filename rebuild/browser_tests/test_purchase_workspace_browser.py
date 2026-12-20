import uuid
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.models import Branch
from catalog.services import create_product,create_variant
from inventory.cost_setup import revise_cost_setup
from suppliers.services import save_supplier
from playwright.async_api import async_playwright,expect
from . import test_cost_setup_browser as setup_fixtures


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PurchaseWorkspaceBrowserTests(StaticLiveServerTestCase):
    sign_in=setup_fixtures.CostSetupBrowserTests.sign_in
    snapshot=setup_fixtures.CostSetupBrowserTests.snapshot

    def setUp(self):
        setup_fixtures.CostSetupBrowserTests.setUp(self)
        with tenant_context(self.company):
            owner=get_user_model().objects.get(username='owner');branch=Branch.objects.get(code='MAIN')
            revise_cost_setup(owner.pk,branch_id=branch.pk,expected_version=0,effective_on=timezone.localdate(),state='configured',
                account_codes=self.codes,operation_key=uuid.uuid4(),reason='Synthetic purchase setup')
            save_supplier(owner.pk,code='UI-SUP',expected_version=0,data=dict(name='مورد مشتريات تجريبي',phone='',email='',address='',tax_reference='',active=True),
                operation_key=uuid.uuid4(),reason='Synthetic supplier')
            for kind,sku,specs in (('accessory','BUY-ONE',{'size':'Synthetic'}),('device','BUY-SERIAL',{'specification':'Synthetic'})):
                product=create_product(owner.pk,code_value=sku,name='صنف شراء '+sku,kind=kind)
                create_variant(owner.pk,product_id=product.pk,sku=sku,unit='piece',base_price='999',specifications=specs)
        connection.set_schema_to_public()

    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    async def workflow(self,phone):
        async with async_playwright() as p:
            browser=await p.chromium.launch();viewport={'width':390 if phone else 1440,'height':844 if phone else 1000}
            owner=await browser.new_context(viewport=viewport,java_script_enabled=not phone)
            reader=await browser.new_context(viewport=viewport,java_script_enabled=not phone)
            page=await owner.new_page();readonly=await reader.new_page();suffix='phone' if phone else 'desktop'
            await self.sign_in(page);await page.goto(self.live_server_url+'/purchases/')
            await page.get_by_role('link',name='مسودة شراء جديدة',exact=True).click()
            await page.get_by_label('رمز المورد',exact=True).fill('UI-SUP')
            await page.get_by_label('مرجع فاتورة المورد',exact=True).fill('BUY-INV-1')
            await page.get_by_label('تاريخ الاستحقاق',exact=True).fill(self.today)
            await page.get_by_label('سبب حفظ المسودة',exact=True).fill('إنشاء مسودة شراء تجريبية')
            await page.get_by_label('رمز الصنف SKU (البند 1)',exact=True).fill('BUY-ONE')
            await page.get_by_label('وحدة الصنف (البند 1)',exact=True).select_option('piece')
            await expect(page.get_by_label('تكلفة الوحدة دون الضريبة (البند 1)',exact=True)).to_have_value('')
            await page.get_by_label('الكمية (البند 1)',exact=True).fill('3')
            await page.get_by_label('تكلفة الوحدة دون الضريبة (البند 1)',exact=True).fill('1.005')
            await page.get_by_label('خصم مبلغ البند (البند 1)',exact=True).fill('0.02')
            await page.get_by_label('ضريبة البند من فاتورة المورد (البند 1)',exact=True).fill('0.45')
            await page.get_by_label('معالجة الضريبة المقترحة (البند 1)',exact=True).select_option('cost')
            await page.get_by_label('مرجع مراجعة الضريبة (البند 1)',exact=True).fill('مرجع تجريبي غير معتمد')
            key=await page.locator('input[name="operation_key"]').input_value()
            await page.get_by_role('button',name='إضافة بند شراء',exact=True).click()
            await expect(page.locator('input[name="operation_key"]')).to_have_value(key)
            await expect(page.get_by_label('تكلفة الوحدة دون الضريبة (البند 1)',exact=True)).to_have_value('1.005')
            await page.get_by_label('رمز الصنف SKU (البند 2)',exact=True).fill('BUY-SERIAL')
            await page.get_by_label('وحدة الصنف (البند 2)',exact=True).select_option('piece')
            await page.get_by_label('تكلفة الوحدة دون الضريبة (البند 2)',exact=True).fill('0')
            await page.get_by_label('ضريبة البند من فاتورة المورد (البند 2)',exact=True).fill('0')
            await page.get_by_label('مبرر البند الصفري (البند 2)',exact=True).fill('وحدة مجانية تجريبية')
            await page.get_by_label('الرقم التسلسلي للجهاز (البند 2)',exact=True).fill('BUY-SER-QA')
            await self.snapshot(page,f'purchase-workspace-form-{suffix}.png',phone)
            await page.get_by_role('button',name='حفظ مسودة الشراء',exact=True).click()
            await expect(page.get_by_role('heading',name='مسودة شراء محفوظة',exact=True)).to_be_visible()
            await expect(page.get_by_role('main')).to_contain_text('3.45 SAR')
            path=page.url
            await self.snapshot(page,f'purchase-workspace-saved-{suffix}.png',phone)
            await page.get_by_role('button',name='معاينة الشراء دون ترحيل',exact=True).click()
            await expect(page.get_by_role('heading',name='معاينة شراء غير مرحّلة',exact=True)).to_be_visible()
            await expect(page.get_by_role('main')).to_contain_text('القيمة المتوقعة 3.45 SAR')
            await page.get_by_role('button',name='إعادة فحص المعاينة',exact=True).click()
            await expect(page.get_by_role('main')).not_to_contain_text('تغيرت بيانات المعاينة')
            await self.snapshot(page,f'purchase-workspace-preview-{suffix}.png',phone)
            await page.goto(path);await page.get_by_role('link',name='تعديل الإصدار الحالي',exact=True).click()
            await expect(page.get_by_label('رمز المورد',exact=True)).to_be_disabled()
            await expect(page.get_by_label('تكلفة الوحدة دون الضريبة (البند 1)',exact=True)).to_have_value('1.005000')
            await page.get_by_label('تكلفة الوحدة دون الضريبة (البند 1)',exact=True).fill('2.005')
            await page.get_by_label('سبب حفظ المسودة',exact=True).fill('تعديل تكلفة تجريبية')
            await page.get_by_role('button',name='حفظ مسودة الشراء',exact=True).click()
            await expect(page.get_by_role('main')).to_contain_text('6.45 SAR')
            await page.get_by_role('link',name='الإصدار 1',exact=True).click()
            await expect(page.get_by_role('main')).to_contain_text('3.45 SAR')
            await expect(page.get_by_role('button',name='إلغاء مسودة الشراء',exact=True)).to_have_count(0)
            await page.goto(path)
            await self.sign_in(readonly,'sara');await readonly.goto(path)
            await expect(readonly.get_by_role('main')).to_contain_text('6.45 SAR')
            await expect(readonly.get_by_role('button',name='معاينة الشراء دون ترحيل',exact=True)).to_have_count(0)
            await expect(readonly.get_by_role('link',name='تعديل الإصدار الحالي',exact=True)).to_have_count(0)
            await self.snapshot(readonly,f'purchase-workspace-reader-{suffix}.png',phone)
            await page.get_by_label('سبب إلغاء المسودة',exact=True).fill('إلغاء تجربة الشراء')
            await page.get_by_label('أؤكد إلغاء المسودة دون حذف سجلها',exact=True).check()
            await page.get_by_role('button',name='إلغاء مسودة الشراء',exact=True).click()
            await expect(page.get_by_role('heading',name='المسودة ملغاة',exact=True)).to_be_visible()
            await expect(page.get_by_role('button',name='إلغاء مسودة الشراء',exact=True)).to_have_count(0)
            await self.snapshot(page,f'purchase-workspace-cancelled-{suffix}.png',phone)
            await owner.close();await reader.close();await browser.close()

    async def test_desktop_create_add_edit_history_preview_reader_cancel(self):await self.workflow(False)
    async def test_phone_nojs_create_add_edit_history_preview_reader_cancel(self):await self.workflow(True)
