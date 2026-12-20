"""Supplier invoice navigation on desktop and phone without JavaScript."""
import uuid

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright, expect

from access.models import Branch
from catalog.models import Variant
from inventory.cost_book import seed_epoch
from inventory.opening_posting import post_opening
from inventory.opening_review import opening_snapshot
from inventory.receiving import receive_stock
from purchasing.posting import post_combined_purchase, reverse_combined_purchase
from purchasing.services import save_draft
from purchasing_tests.test_posting import purchase_line
from suppliers.models import Supplier
from . import test_purchase_workspace_browser as fixtures


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SupplierInvoicesBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.PurchaseWorkspaceBrowserTests.sign_in
    snapshot=fixtures.PurchaseWorkspaceBrowserTests.snapshot

    def setUp(self):
        fixtures.PurchaseWorkspaceBrowserTests.setUp(self)
        with tenant_context(self.company):
            actor=get_user_model().objects.get(username='owner').pk
            branch=Branch.objects.get(code='MAIN');variant=Variant.objects.get(sku='BUY-ONE')
            supplier=Supplier.objects.get(code='UI-SUP');self.supplier_id=supplier.pk
            receive_stock(actor,branch_id=branch.pk,variant_id=variant.pk,quantity=1,
                operation_key=uuid.uuid4(),reason='Synthetic browser opening stock')
            opening=post_opening(actor,branch_id=branch.pk,effective_on=timezone.localdate(),
                snapshot=opening_snapshot(actor,branch_id=branch.pk,effective_on=timezone.localdate()),
                values=[dict(variant_id=str(variant.pk),value='10.00',zero_reason='')],
                operation_key=uuid.uuid4(),reason='Synthetic browser value')
            seed_epoch(actor,branch_id=branch.pk,opening_id=opening.pk,operation_key=uuid.uuid4(),reason='Synthetic browser epoch')
            for ref in ('UI-OPEN','UI-REVERSED'):
                draft=save_draft(actor,branch_id=branch.pk,supplier_id=supplier.pk,expected_version=0,
                    reference=ref,invoice_on=timezone.localdate(),due_on=timezone.localdate(),
                    lines=[purchase_line(variant.pk,quantity=1,unit_cost='10.000000',tax_amount='1.50')],
                    operation_key=uuid.uuid4(),reason='Synthetic browser invoice')
                invoice=post_combined_purchase(actor,branch_id=branch.pk,draft_id=draft.draft_id,
                    expected_version=draft.version,operation_key=uuid.uuid4(),reason='Synthetic browser receipt')
                if ref=='UI-REVERSED':
                    reverse_combined_purchase(actor,branch_id=branch.pk,purchase_id=invoice.pk,
                        operation_key=uuid.uuid4(),reason='Synthetic browser saved correction')
        connection.set_schema_to_public()

    def tearDown(self):
        connection.set_schema_to_public();super().tearDown()

    async def test_desktop_and_phone_nojs_filters_original_and_correction_navigation(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            for phone in (False,True):
                context=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},
                    java_script_enabled=not phone)
                page=await context.new_page();suffix='phone' if phone else 'desktop'
                await self.sign_in(page)
                await page.goto(self.live_server_url+f'/suppliers/{self.supplier_id}/')
                await page.get_by_role('link',name='فواتير المورد واستحقاقاتها',exact=True).click()
                await expect(page.get_by_role('heading',name='فواتير المورد واستحقاقاتها',exact=True)).to_be_visible()
                await expect(page.get_by_role('link',name='UI-OPEN',exact=True)).to_have_count(1)
                await expect(page.get_by_role('link',name='UI-REVERSED',exact=True)).to_have_count(0)
                await self.snapshot(page,f'supplier-invoices-active-{suffix}.png',phone)
                await page.get_by_label('حالة الفاتورة',exact=True).select_option('reversed')
                await page.get_by_label('تاريخ الاستحقاق',exact=True).select_option('today')
                await page.get_by_role('button',name='عرض الفواتير',exact=True).click()
                await expect(page.get_by_role('link',name='UI-REVERSED',exact=True)).to_have_count(1)
                await expect(page.get_by_role('link',name='UI-OPEN',exact=True)).to_have_count(0)
                await self.snapshot(page,f'supplier-invoices-reversed-{suffix}.png',phone)
                await page.get_by_role('link',name='عرض الفاتورة العكسية',exact=True).click()
                await expect(page.get_by_role('heading',name='فاتورة شراء عكسية',exact=True)).to_be_visible()
                await page.get_by_role('link',name='عرض الفاتورة الأصلية',exact=True).click()
                await expect(page.get_by_role('heading',name='فاتورة شراء معكوسة',exact=True)).to_be_visible()
                await context.close()
            await browser.close()
