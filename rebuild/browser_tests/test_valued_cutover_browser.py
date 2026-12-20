"""Real Chromium/PG acceptance of ADR0104/0105; no fiscal/provider activation."""
import uuid
from datetime import timedelta
from urllib.parse import urlsplit
from asgiref.sync import sync_to_async
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright, expect
from access.models import Branch
from access.services import assign_role, create_branch
from catalog.services import create_product, create_variant
from catalog_tests.test_catalog import CONTACT
from finance.setup_services import create_account
from inventory.models import CostCount, CostPool, StockBalance, StockPosition, StockOperation
from inventory.receiving import receive_stock
from inventory.cost_setup import revise_cost_setup
from inventory.opening_review import opening_snapshot
from inventory.opening_posting import post_opening
from inventory.cost_book import seed_epoch, epoch_detail
from inventory.transfer_setup import revise_transfer_accounting
from . import test_cost_setup_browser as fixtures
from .test_workspace_browser import ARTIFACTS


@override_settings(ALLOWED_HOSTS=['localhost', '127.0.0.1', 'testserver'], SECURE_SSL_REDIRECT=False,
                   DEBUG=False, PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ValuedCutoverBrowserTests(StaticLiveServerTestCase):
    sign_in = fixtures.CostSetupBrowserTests.sign_in

    def setUp(self):
        fixtures.CostSetupBrowserTests.setUp(self)
        with tenant_context(self.company):
            owner = get_user_model().objects.get(username='owner')
            counter = get_user_model().objects.get(username='sara')
            reader = get_user_model().objects.get(username='ahmed')
            source = Branch.objects.get(code='MAIN')
            destination = create_branch(owner.pk, code='DEST', name='الفرع الوجهة التجريبي')
            assign_role(owner.pk, user_id=counter.pk, role_code='catalog_reader')
            assign_role(owner.pk, user_id=counter.pk, role_code='branch_manager', branch_id=source.pk)
            assign_role(owner.pk, user_id=reader.pk, role_code='catalog_reader')
            assign_role(owner.pk, user_id=reader.pk, role_code='inventory_clerk', branch_id=source.pk)
            self.owner_id, self.counter_id = owner.pk, counter.pk
            self.source_id, self.destination_id = source.pk, destination.pk
            self.loss = create_account(owner.pk, code='5997', name='عجز الجرد التجريبي', kind='expense',
                normal_side='debit', is_group=False, operation_key=uuid.uuid4(), reason='Synthetic browser loss').account.pk
            self.gain = create_account(owner.pk, code='4997', name='زيادة الجرد التجريبية', kind='revenue',
                normal_side='credit', is_group=False, operation_key=uuid.uuid4(), reason='Synthetic browser gain').account.pk
            clearing = create_account(owner.pk, code='1997', name='جاري الفروع التجريبي', kind='asset',
                normal_side='debit', is_group=False, operation_key=uuid.uuid4(), reason='Synthetic browser clearing').account
            self.variants, self.paths = [], []
            for tracked in (False, True):
                code = 'BROWSER-LOT' if tracked else 'BROWSER-PLAIN'
                product = create_product(owner.pk, code_value=code, name='عدسات تجريبية' if tracked else 'صنف تجريبي',
                                         kind='contact_lens' if tracked else 'accessory')
                variant = create_variant(owner.pk, product_id=product.pk, sku=code, unit='box' if tracked else 'piece',
                    base_price='999', specifications=CONTACT if tracked else {})
                self.variants.append(variant.pk)
                for branch in (source, destination):
                    receive_stock(owner.pk, branch_id=branch.pk, variant_id=variant.pk, quantity=4,
                        operation_key=uuid.uuid4(), reason='Synthetic browser stock',
                        **({'lot_code': 'BROWSER-SHARED', 'expires_on': timezone.localdate()+timedelta(days=30)} if tracked else {}))
                balance = StockBalance.objects.get(branch=source, variant=variant)
                prefix = f'/inventory/positions/{StockPosition.objects.get(branch=source, variant=variant).pk}' if tracked else f'/inventory/operations/new/{balance.pk}'
                self.paths.append(dict(count=prefix+'/count/', transfer=prefix+'/transfer/'))
            self.epochs = []
            for branch, value in ((source, '17.03'), (destination, '100.00')):
                revise_cost_setup(owner.pk, branch_id=branch.pk, expected_version=0, state='configured',
                    effective_on=timezone.localdate(), account_codes=self.codes, operation_key=uuid.uuid4(), reason='Synthetic browser maps')
                snapshot = opening_snapshot(owner.pk, branch_id=branch.pk, effective_on=timezone.localdate())
                opening = post_opening(owner.pk, branch_id=branch.pk, effective_on=timezone.localdate(), snapshot=snapshot,
                    values=[dict(variant_id=row['variant_id'], value=value, zero_reason='') for row in snapshot['lines']],
                    operation_key=uuid.uuid4(), reason='Synthetic browser explicit opening')
                epoch = seed_epoch(owner.pk, branch_id=branch.pk, opening_id=opening.pk,
                    operation_key=uuid.uuid4(), reason='Synthetic browser epoch')
                self.epochs.append((branch.pk, epoch.pk))
            revise_transfer_accounting(owner.pk, expected_version=0, state='configured', clearing_code=clearing.code,
                operation_key=uuid.uuid4(), reason='Synthetic browser transfer setup')
        connection.set_schema_to_public()

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    async def screenshot(self, page, name, phone):
        self.assertEqual(await page.locator('html').get_attribute('dir'), 'rtl')
        self.assertLessEqual(await page.locator('body').evaluate('el => el.scrollWidth'), 390 if phone else 1440)
        await page.screenshot(path=str(ARTIFACTS/name), full_page=True)

    async def request_count(self, page, path, quantity, account, reason, *, gain=False):
        await page.goto(self.live_server_url+path)
        await page.get_by_label('الكمية الفعلية المعدودة', exact=True).fill(str(quantity))
        await page.get_by_label('حساب فروقات الجرد', exact=True).select_option(str(account))
        await page.get_by_label('سبب العملية', exact=True).fill(reason)
        if gain:
            await page.get_by_label('قيمة اقتناء الزيادة الإجمالية (ريال)', exact=True).fill('0.00')
            await page.get_by_label('شرح قيمة اقتناء الزيادة، حتى إذا كانت صفرًا', exact=True).fill('عينة مجانية موثقة في اختبار المتصفح')
        await page.get_by_role('button', name='حفظ طلب الجرد', exact=True).click()
        await page.wait_for_url('**/inventory/count-requests/*/')
        await expect(page.get_by_role('button', name='اعتماد الطلب وترحيله', exact=True)).to_have_count(0)
        return page.url

    async def approve(self, page, url):
        await page.goto(url)
        await page.get_by_label('راجعت العدّ والقيمة والإصدارات وأعتمد هذا الطلب', exact=True).check()
        await page.get_by_role('button', name='اعتماد الطلب وترحيله', exact=True).click()

    async def correct_count(self, counter, owner, operation_url):
        await counter.goto(operation_url)
        await counter.get_by_text('عكس العملية', exact=True).click()
        await counter.get_by_label('سبب العكس', exact=True).fill('تصحيح الجرد بالتكلفة المحفوظة')
        await counter.get_by_role('button', name='اعتماد العكس', exact=True).click()
        await counter.wait_for_url('**/inventory/count-requests/*/')
        await self.approve(owner, counter.url)
        await owner.wait_for_url('**/inventory/operations/*/')

    def assert_final_book(self):
        with tenant_context(self.company):
            for branch, epoch in self.epochs:
                result = epoch_detail(self.owner_id, branch_id=branch, epoch_id=epoch)
                self.assertTrue(all(result[key] for key in ('source_match', 'pool_match', 'ledger_match')))
            for pool in CostPool.objects.select_related('balance').filter(variant_id__in=self.variants):
                self.assertEqual((pool.quantity, pool.reserved, pool.balance.on_hand), (4, 0, 4))
                self.assertEqual(str(pool.value), '17.03' if pool.balance.branch_id == self.source_id else '100.00')
            counts = list(CostCount.objects.select_related('request'))
            self.assertEqual(len(counts), 6)
            self.assertTrue(all(row.created_by_id == self.owner_id and row.request.created_by_id == self.counter_id for row in counts))
            self.assertEqual(StockOperation.objects.count(), 10)
            for row in counts:
                if row.value_delta == 0:
                    self.assertFalse(hasattr(row, 'journal_entry'))

    async def workflow(self, phone):
        async with async_playwright() as p:
            browser = await p.chromium.launch()
            contexts = [await browser.new_context(viewport={'width':390 if phone else 1440, 'height':844 if phone else 1000},
                        java_script_enabled=not phone) for _ in range(3)]
            owner, counter, reader = [await context.new_page() for context in contexts]
            external = []
            for page in (owner, counter, reader):
                page.on('request', lambda request: external.append(request.url) if urlsplit(request.url).hostname not in ('localhost','127.0.0.1') else None)
            await self.sign_in(owner)
            await self.sign_in(counter, 'sara')
            await self.sign_in(reader, 'ahmed')
            suffix = 'phone-nojs' if phone else 'desktop'
            stale = await self.request_count(counter, self.paths[0]['count'], 3, self.loss, 'عدّ قبل حركة لاحقة')
            for index, paths in enumerate(self.paths):
                await owner.goto(self.live_server_url+paths['transfer'])
                await owner.get_by_label('الكمية المحولة', exact=True).fill('1')
                await owner.get_by_label('الفرع الوجهة', exact=True).select_option(str(self.destination_id))
                await owner.get_by_label('سبب العملية', exact=True).fill('تحويل تجريبي بين الفرعين')
                await owner.get_by_role('button', name='مراجعة واعتماد العملية', exact=True).click()
                await expect(owner.get_by_text('راجع تحويل', exact=False)).to_be_visible()
                await self.screenshot(owner, f'cutover-transfer-{index}-{suffix}.png', phone)
                await owner.get_by_role('button', name='تأكيد التحويل', exact=True).click()
                await owner.wait_for_url('**/inventory/operations/*/')
                transfer_url = owner.url
                if index == 0:
                    await self.approve(owner, stale)
                    await expect(owner.get_by_role('alert')).to_contain_text('إصدار')
                    await self.screenshot(owner, f'cutover-stale-{suffix}.png', phone)
                request = await self.request_count(counter, paths['count'], 2, self.loss, 'عدّ فعلي مستقل بعد التحويل')
                if index == 1:
                    await expect(counter.get_by_role('main')).to_contain_text('BROWSER-SHARED')
                denied = await reader.goto(request)
                self.assertEqual(denied.status, 404)
                await expect(reader.locator('body')).not_to_contain_text('قيمة المخزون قبل / بعد')
                await owner.goto(request)
                await self.screenshot(owner, f'cutover-count-review-{index}-{suffix}.png', phone)
                await self.approve(owner, request)
                await owner.wait_for_url('**/inventory/operations/*/')
                await self.correct_count(counter, owner, owner.url)
                await self.screenshot(owner, f'cutover-count-corrected-{index}-{suffix}.png', phone)
                await owner.goto(transfer_url)
                await owner.get_by_text('عكس العملية', exact=True).click()
                await owner.get_by_label('سبب العكس', exact=True).fill('إعادة الكمية بتكلفة التحويل الأصلية')
                await owner.get_by_role('button', name='اعتماد العكس', exact=True).click()
                await owner.wait_for_url(lambda url: str(url) != transfer_url and '/inventory/operations/' in str(url))
            zero = await self.request_count(counter, self.paths[1]['count'], 5, self.gain, 'زيادة موثقة بصفر', gain=True)
            await owner.goto(zero)
            await expect(owner.get_by_role('main')).to_contain_text('عينة مجانية موثقة في اختبار المتصفح')
            await self.screenshot(owner, f'cutover-zero-review-{suffix}.png', phone)
            await self.approve(owner, zero)
            await owner.wait_for_url('**/inventory/operations/*/')
            await self.correct_count(counter, owner, owner.url)
            await sync_to_async(self.assert_final_book, thread_sensitive=True)()
            self.assertEqual(external, [])
            for context in contexts:
                await context.close()
            await browser.close()

    async def test_desktop_independent_counts_signed_transfers_and_saved_cost_corrections(self):
        await self.workflow(False)

    async def test_phone390_nojs_independent_counts_and_tracked_transfers(self):
        await self.workflow(True)
