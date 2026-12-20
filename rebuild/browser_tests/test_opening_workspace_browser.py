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
from inventory.receiving import receive_stock
from playwright.async_api import async_playwright,expect
from . import test_cost_setup_browser as setup_fixtures


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class OpeningWorkspaceBrowserTests(StaticLiveServerTestCase):
    sign_in=setup_fixtures.CostSetupBrowserTests.sign_in
    snapshot=setup_fixtures.CostSetupBrowserTests.snapshot

    def setUp(self):
        setup_fixtures.CostSetupBrowserTests.setUp(self)
        with tenant_context(self.company):
            owner=get_user_model().objects.get(username='owner');branch=Branch.objects.get(code='MAIN')
            revise_cost_setup(owner.pk,branch_id=branch.pk,expected_version=0,effective_on=timezone.localdate(),
                state='configured',account_codes=self.codes,operation_key=uuid.uuid4(),reason='Synthetic reviewed account maps')
            for kind,sku,specs in (('accessory','UI-ONE',{'size':'Synthetic'}),('device','UI-ZERO',{'specification':'Synthetic'})):
                product=create_product(owner.pk,code_value=sku,name='صنف اختبار '+sku,kind=kind)
                variant=create_variant(owner.pk,product_id=product.pk,sku=sku,unit='piece',base_price='999',specifications=specs)
                receive_stock(owner.pk,branch_id=branch.pk,variant_id=variant.pk,quantity=2 if kind=='accessory' else 1,
                    serial='QA-UI-ZERO' if kind=='device' else '',operation_key=uuid.uuid4(),reason='Synthetic UI source stock')
        connection.set_schema_to_public()

    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    async def workflow(self,phone):
        async with async_playwright() as p:
            browser=await p.chromium.launch();viewport={'width':390 if phone else 1440,'height':844 if phone else 1000}
            owner=await browser.new_context(viewport=viewport,java_script_enabled=not phone)
            reader=await browser.new_context(viewport=viewport,java_script_enabled=not phone)
            page=await owner.new_page();readonly=await reader.new_page();suffix='phone' if phone else 'desktop'
            await self.sign_in(page)
            await page.goto(self.live_server_url+'/inventory/cost-setup/')
            await page.get_by_role('link',name='افتتاح التكلفة ومطابقته',exact=True).click()
            await page.get_by_role('link',name='مراجعة افتتاح جديد',exact=True).click()
            await expect(page.get_by_label('إجمالي تكلفة UI-ONE',exact=True)).to_have_value('')
            await page.get_by_label('سبب الافتتاح ومصدر القيم',exact=True).fill('قيم اقتناء تجريبية مراجعة')
            await page.get_by_label('إجمالي تكلفة UI-ONE',exact=True).fill('17.03')
            await page.get_by_label('إجمالي تكلفة UI-ZERO',exact=True).fill('0.00')
            await page.get_by_label('مبرر الصفر UI-ZERO',exact=True).fill('وحدة مجانية تجريبية موثقة')
            await page.get_by_role('button',name='معاينة قيمة الافتتاح',exact=True).click()
            await expect(page.get_by_role('heading',name='تأكيد افتتاح التكلفة',exact=True)).to_be_visible()
            await expect(page.get_by_role('main')).to_contain_text('17.03')
            await self.snapshot(page,f'opening-workspace-preview-{suffix}.png',phone)
            await page.get_by_label('أعتمد القيم وأوافق على إيقاف حركات المخزون والحجز في هذا الفرع',exact=True).check()
            await page.get_by_role('button',name='اعتماد الافتتاح وإيقاف حركات الفرع',exact=True).click()
            await expect(page.get_by_role('heading',name='مطابقة افتتاح التكلفة',exact=True)).to_be_visible()
            await expect(page.get_by_role('main')).to_contain_text('مطابقة الرصيد الحالي ولقطة التتبع: مطابق')
            path=page.url
            await self.snapshot(page,f'opening-workspace-posted-{suffix}.png',phone)
            await self.sign_in(readonly,'sara');await readonly.goto(path)
            await expect(readonly.get_by_role('main')).to_contain_text('تحتاج صلاحية قراءة المخزون')
            await expect(readonly.get_by_role('button',name='اعتماد تصحيح الافتتاح',exact=True)).to_have_count(0)
            await self.snapshot(readonly,f'opening-workspace-reader-{suffix}.png',phone)
            await page.get_by_label('سبب تصحيح الافتتاح',exact=True).fill('إلغاء انتقال تجريبي')
            await page.get_by_label('أؤكد عكس قيمة الافتتاح وقيده واستئناف المخزون غير المقيم',exact=True).check()
            await page.get_by_role('button',name='اعتماد تصحيح الافتتاح',exact=True).click()
            await expect(page.get_by_role('main')).to_contain_text('افتتاح مصحح؛ صافي هذا المصدر صفر')
            await expect(page.get_by_role('main')).to_contain_text('لا يوجد افتتاح نافذ للفرع')
            await expect(page.get_by_role('main')).to_contain_text('صافي قيمة هذا الافتتاح 0.00 SAR')
            await expect(page.get_by_role('link',name='قيد التصحيح',exact=False)).to_have_count(1)
            await self.snapshot(page,f'opening-workspace-corrected-{suffix}.png',phone)
            await owner.close();await reader.close();await browser.close()

    async def test_desktop_review_post_reconcile_reader_and_correct(self):await self.workflow(False)
    async def test_phone_nojs_review_post_reconcile_reader_and_correct(self):await self.workflow(True)
