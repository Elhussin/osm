from asgiref.sync import sync_to_async
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright,expect
from access.services import create_member,assign_role,grant_branch_access
from wholesale.credit import reserve_credit
from wholesale.models import CreditCommitment,CreditRelease
from wholesale_tests.invoice_review_fixtures import configure_posting
from finance.models import JournalEntry,JournalOperation,JournalCounter
import uuid
from . import test_trade_credit_browser as fixtures


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TradeInvoiceReviewBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.TradeCreditBrowserTests.sign_in
    snapshot=fixtures.TradeCreditBrowserTests.snapshot
    def setUp(self):
        fixtures.TradeCreditBrowserTests.setUp(self)
        with tenant_context(self.company):
            owner=get_user_model().objects.get(username='owner')
            configure_posting(owner.pk,self.branch_id)
            for order in self.orders:reserve_credit(owner.pk,branch_id=self.branch_id,customer_id=self.profile,order_id=order,expected_version=1,operation_key=uuid.uuid4(),reason='Synthetic invoice review commitment')
            from .test_workspace_browser import PASSWORD
            accountant=create_member(owner.pk,username='accountant',password=PASSWORD)
            assign_role(owner.pk,user_id=accountant.pk,role_code='accountant');grant_branch_access(owner.pk,user_id=accountant.pk,branch_id=self.branch_id)
        connection.set_schema_to_public()
    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    async def test_desktop_phone_nojs_owner_accountant_review_cashier_denied(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            for i,phone in enumerate((False,True)):
                suffix='phone' if phone else 'desktop'
                context=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},java_script_enabled=not phone)
                page=await context.new_page()
                path=f'{self.live_server_url}/trade-customers/{self.branch_id}/{self.profile}/orders/{self.orders[i]}/'
                await self.sign_in(page)
                await page.goto(path);await page.get_by_role('link',name='مراجعة فاتورة الجملة الآجلة',exact=True).click()
                url=page.url
                await expect(page.get_by_role('heading',name='مراجعة فاتورة الجملة الآجلة',exact=True)).to_be_visible()
                await expect(page.get_by_role('main')).to_contain_text('115.00 SAR')
                await expect(page.get_by_role('main')).to_contain_text((timezone.localdate()+timedelta(days=30)).isoformat())
                await expect(page.get_by_role('heading',name='القيد المقترح',exact=True)).to_be_visible()
                await self.snapshot(page,f'trade-invoice-review-owner-{suffix}.png',phone)
                await self.sign_in(page,'accountant');await page.goto(url)
                await expect(page.get_by_role('main')).to_contain_text('CI-AR')
                await expect(page.get_by_role('button',name='ترحيل الفاتورة والذمة محليًا',exact=True)).to_have_count(1)
                await self.snapshot(page,f'trade-invoice-review-accountant-{suffix}.png',phone)
                await self.sign_in(page,'sara');response=await page.goto(url);self.assertEqual(response.status,403)
                await self.snapshot(page,f'trade-invoice-review-denied-{suffix}.png',phone)
                await context.close()
            await browser.close()
        def verify():
            with tenant_context(self.company):
                self.assertEqual(CreditCommitment.objects.count(),2);self.assertEqual(CreditRelease.objects.count(),0)
                for m in (JournalEntry,JournalOperation,JournalCounter):self.assertEqual(m.objects.count(),0)
        await sync_to_async(verify,thread_sensitive=True)()
