import uuid
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright, expect
from finance.setup_services import create_account, create_period
from sales.taxes import create_tax_quote
from sales.orders import save_order, act_on_order
from . import test_order_browser as fixtures
from . import test_workspace_browser as workspace_fixture


@override_settings(ALLOWED_HOSTS=["localhost", "127.0.0.1", "testserver"], SECURE_SSL_REDIRECT=False, DEBUG=False, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class BillingPreparationBrowserTests(StaticLiveServerTestCase):
    sign_in = fixtures.CashOrderBrowserTests.sign_in

    def setUp(self):
        fixtures.CashOrderBrowserTests.setUp(self)
        with tenant_context(self.company):
            owner = get_user_model().objects.get(username="owner")
            for code, kind, side in (("1200", "asset", "debit"), ("4000", "revenue", "credit"), ("2100", "liability", "credit"), ("5900", "expense", "debit")):
                create_account(owner.pk, code=code, name="Synthetic billing " + code, kind=kind, normal_side=side, is_group=False, operation_key=uuid.uuid4(), reason="Synthetic setup")
            create_period(owner.pk, code="BILL", name="فترة المراجعة التجريبية", starts_on=timezone.localdate(), ends_on=timezone.localdate(), operation_key=uuid.uuid4(), reason="Synthetic period")
            quote = create_tax_quote(owner.pk, branch_id=self.branch_id, as_of=timezone.localdate(), customer_id=self.customer.pk,
                lines=[dict(sku="TAX-BROWSER", quantity=1, price_basis="gross", unit_amount="115", discount_kind="amount", discount_value="0")], operation_key=uuid.uuid4(), reason="Synthetic quote")
            order = save_order(owner.pk, quote_id=quote.pk, shift_id=self.shift.pk, positions=[None], operation_key=uuid.uuid4(), reason="Synthetic order").order
            act_on_order(owner.pk, order_id=order.pk, action="confirm", expected_version=1, operation_key=uuid.uuid4(), reason="Synthetic confirm")
            self.order_id = order.pk

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    async def workflow(self, page, suffix):
        await self.sign_in(page)
        await page.goto(self.live_server_url + f"/sales/billing/{self.order_id}/")
        await expect(page.get_by_role("alert")).to_contain_text("إعداد ترحيل المبيعات")
        await page.goto(self.live_server_url + "/sales/posting-setup/")
        await page.locator("#posting-branch").select_option(self.branch_id)
        await page.get_by_role("button", name="عرض إعداد الفرع", exact=True).click()
        for role, code in (("receivable", "1200"), ("revenue", "4000"), ("vat_payable", "2100"), ("rounding", "5900")):
            await page.locator(f"#id_{role}_code").fill(code)
        await page.locator("#id_reason").fill("إعداد المراجعة التجريبية")
        await page.get_by_role("button", name="حفظ إصدار الإعداد", exact=True).click()
        await expect(page.get_by_role("table")).to_contain_text("1200")
        await page.goto(self.live_server_url + "/sales/billing/")
        await page.get_by_role("link", name=str(self.order_id), exact=True).click()
        await expect(page.get_by_role("heading", name="القيد المقترح", exact=True)).to_be_visible()
        await expect(page.get_by_role("table")).to_contain_text("100.00")
        await expect(page.get_by_role("table")).to_contain_text("15.00")
        self.assertLessEqual(await page.locator(".billing-journal").evaluate("el => el.scrollWidth"), await page.locator(".billing-journal").evaluate("el => el.clientWidth"))
        await expect(page.locator("html")).to_have_attribute("dir", "rtl")
        self.assertEqual(await page.locator("#main-content form[method='post']").count(), 0)
        await page.screenshot(path=str(workspace_fixture.ARTIFACTS / f"billing-preview-{suffix}.png"), full_page=True)

    async def test_desktop_setup_and_balanced_preview(self):
        async with async_playwright() as p:
            browser = await p.chromium.launch()
            page = await browser.new_page(viewport={"width": 1440, "height": 1000})
            await self.workflow(page, "desktop")
            await browser.close()

    async def test_phone_without_javascript(self):
        async with async_playwright() as p:
            browser = await p.chromium.launch()
            page = await browser.new_page(viewport={"width": 390, "height": 844}, java_script_enabled=False)
            await self.workflow(page, "phone")
            self.assertLessEqual(await page.locator("body").evaluate("el => el.scrollWidth"), 390)
            await browser.close()
