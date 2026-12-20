import uuid
import re
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from django.urls import reverse
from django_tenants.utils import tenant_context
from access.models import Branch
from catalog.services import create_product,create_variant
from inventory.cost_setup import revise_cost_setup
from inventory.opening_review import opening_snapshot
from inventory.opening_posting import post_opening
from inventory.receiving import receive_stock
from playwright.async_api import async_playwright,expect
from . import test_cost_setup_browser as setup_fixtures


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CostOpeningBrowserTests(StaticLiveServerTestCase):
    sign_in=setup_fixtures.CostSetupBrowserTests.sign_in
    snapshot=setup_fixtures.CostSetupBrowserTests.snapshot

    def setUp(self):
        setup_fixtures.CostSetupBrowserTests.setUp(self)
        with tenant_context(self.company):
            owner=get_user_model().objects.get(username='owner');branch=Branch.objects.get(code='MAIN')
            revise_cost_setup(owner.pk,branch_id=branch.pk,expected_version=0,effective_on=timezone.localdate(),
                state='configured',account_codes=self.codes,operation_key=uuid.uuid4(),reason='Synthetic cost opening setup')
            product=create_product(owner.pk,code_value='QA-OPEN',name='صنف افتتاح تجريبي',kind='accessory')
            variant=create_variant(owner.pk,product_id=product.pk,sku='QA-OPEN',unit='piece',base_price='999',specifications={'size':'Synthetic'})
            receive_stock(owner.pk,branch_id=branch.pk,variant_id=variant.pk,quantity=2,
                operation_key=uuid.uuid4(),reason='Synthetic opening browser stock')
            snap=opening_snapshot(owner.pk,branch_id=branch.pk,effective_on=timezone.localdate())
            row=post_opening(owner.pk,branch_id=branch.pk,effective_on=timezone.localdate(),snapshot=snap,
                values=[dict(variant_id=str(variant.pk),value='17.03',zero_reason='')],
                operation_key=uuid.uuid4(),reason='Synthetic approved browser opening')
            self.entry_path=reverse('journal-entry',args=[row.posted_entry.pk])
        connection.set_schema_to_public()

    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    async def workflow(self,phone):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            for username in ('owner','sara'):
                context=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},
                    java_script_enabled=not phone)
                page=await context.new_page();await self.sign_in(page,username)
                await page.goto(self.live_server_url+'/inventory/cost-setup/')
                await expect(page.get_by_role('main')).to_contain_text('حركات المخزون والحجز')
                await expect(page.get_by_role('button',name='حفظ إعداد الحسابات',exact=True)).to_have_count(0)
                await expect(page.get_by_role('button',name='حظر الإعداد',exact=True)).to_have_count(0)
                await self.snapshot(page,f'cost-opening-frozen-{username}-'+('phone.png' if phone else 'desktop.png'),phone)
                if username=='owner':
                    await page.goto(self.live_server_url+self.entry_path)
                    await expect(page.get_by_role('main')).to_contain_text(re.compile(r'17[.,]03'))
                    await expect(page.get_by_role('button',name='اعتماد العكس',exact=True)).to_have_count(0)
                    await self.snapshot(page,'cost-opening-journal-'+('phone.png' if phone else 'desktop.png'),phone)
                await context.close()
            await browser.close()

    async def test_desktop_frozen_owner_reader_and_source_journal(self):await self.workflow(False)
    async def test_phone_nojs_frozen_owner_reader_and_source_journal(self):await self.workflow(True)
