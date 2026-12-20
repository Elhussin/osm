from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright, expect
from sales_tests.fiscal_fixtures import commercial_buyer
from . import test_billing_browser as fixtures
from . import test_workspace_browser as workspace_fixture


@override_settings(ALLOWED_HOSTS=["localhost", "127.0.0.1", "testserver"], SECURE_SSL_REDIRECT=False, DEBUG=False, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class InvoiceDocumentBrowserTests(StaticLiveServerTestCase):
    sign_in = fixtures.BillingPreparationBrowserTests.sign_in
    setUp = fixtures.BillingPreparationBrowserTests.setUp

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    async def test_desktop_business_buyer_and_switch_to_consumer_without_overwriting_history(self):
        async with async_playwright() as p:
            browser = await p.chromium.launch()
            page = await browser.new_page(viewport={"width": 1440, "height": 1000})
            await self.sign_in(page)
            await page.goto(self.live_server_url+f"/sales/billing/{self.order_id}/document/")
            await page.get_by_role("link", name="ضريبية لمنشأة سعودية مسجلة", exact=True).click()
            for key, value in commercial_buyer().items():
                if key != "country":
                    await page.locator("#id_buyer_"+key).fill(value)
            await page.locator("#id_supply_date").fill("2026-11-11")
            await page.locator("#id_payment_means").select_option("30")
            await page.locator("#id_reason").fill("إعداد منشأة تجريبية")
            await page.get_by_role("button", name="حفظ بيانات المستند", exact=True).click()
            await expect(page.get_by_role("table")).to_contain_text("ضريبية لمنشأة مسجلة")
            await page.screenshot(path=str(workspace_fixture.ARTIFACTS/"invoice-document-business-desktop.png"), full_page=True)
            await page.get_by_role("link", name="مبسطة للأفراد", exact=True).click()
            await expect(page.locator("#id_buyer_legal_name")).to_be_hidden()
            await expect(page.locator("#id_buyer_legal_name")).to_have_value("")
            await page.locator("#id_reason").fill("تغيير تجريبي إلى فرد")
            await page.get_by_role("button", name="حفظ بيانات المستند", exact=True).click()
            await expect(page.get_by_role("table")).to_contain_text("مبسطة للأفراد")
            await expect(page.get_by_role("table")).to_contain_text("ضريبية لمنشأة مسجلة")
            await browser.close()

    async def test_phone_consumer_without_javascript_or_buyer_identifier(self):
        async with async_playwright() as p:
            browser = await p.chromium.launch()
            page = await browser.new_page(viewport={"width": 390, "height": 844}, java_script_enabled=False)
            await self.sign_in(page)
            await page.goto(self.live_server_url+f"/sales/billing/{self.order_id}/document/")
            await page.get_by_role("link", name="مبسطة للأفراد", exact=True).click()
            await expect(page.locator("#id_buyer_vat_number")).to_be_hidden()
            await page.locator("#id_reason").fill("مستند فرد تجريبي دون هوية")
            await page.get_by_role("button", name="حفظ بيانات المستند", exact=True).click()
            await expect(page.get_by_role("table")).to_contain_text("مبسطة للأفراد")
            self.assertLessEqual(await page.locator("body").evaluate("el=>el.scrollWidth"),390)
            await page.screenshot(path=str(workspace_fixture.ARTIFACTS/"invoice-document-consumer-phone.png"), full_page=True)
            await browser.close()
