import uuid
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright, expect
from sales.models import SaleOrder
from sales.billing_setup import revise_posting_profile
from sales.invoices import post_invoice
from sales.documents import prepare_invoice_document
from sales.validation_attempts import record_invoice_validation
from sales.sdk_validation import SDKResult, SDKUnavailable
from sales.fiscal_xml import FIRST_PIH
from . import test_billing_browser as fixtures
from . import test_workspace_browser as workspace_fixture
from . import test_tax_browser as tax_fixture
from finance_tests.test_fiscal import data


@override_settings(ALLOWED_HOSTS=["localhost", "127.0.0.1", "testserver"], SECURE_SSL_REDIRECT=False, DEBUG=False, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class InvoiceRecordBrowserTests(StaticLiveServerTestCase):
    sign_in = fixtures.BillingPreparationBrowserTests.sign_in

    def setUp(self):
        # Use a valid synthetic CRN before the quote is frozen; never rewrite invoice history.
        with patch.object(tax_fixture, "data", return_value=data(commercial_registration="1010101010")):
            fixtures.BillingPreparationBrowserTests.setUp(self)
        with tenant_context(self.company):
            owner = get_user_model().objects.get(username="owner")
            revise_posting_profile(owner.pk, branch_id=self.branch_id, expected_version=0, valid_from=timezone.localdate(), state="enabled",
                receivable_code="1200", revenue_code="4000", vat_payable_code="2100", rounding_code="5900", operation_key=uuid.uuid4(), reason="Synthetic setup")
            order = SaleOrder.objects.get(pk=self.order_id)
            document = prepare_invoice_document(owner.pk, order_id=order.pk, expected_version=0, expected_order_version=order.version, kind="simplified", buyer={}, operation_key=uuid.uuid4(), reason="Synthetic document")
            # Test fixture for the financial core; production fiscal gate stays closed.
            with patch("sales.invoices._require_activation"):
                self.invoice = post_invoice(owner.pk, order_id=order.pk, expected_version=order.version, document_revision_id=document.pk, operation_key=uuid.uuid4(), reason="Synthetic browser core")
            for status in ("passed", "failed", "blocked"):
                result = SDKResult(0, "FAILED" if status == "failed" else "PASSED", dict.fromkeys(("XSD", "EN", "KSA", "PIH"), "PASSED"), ("BR-KSA-F-04",) if status == "failed" else (), True)
                with patch("sales.document_validation.validate_xml", side_effect=SDKUnavailable("synthetic missing tool") if status == "blocked" else None,
                           return_value=(result, dict(version="3.0.8", sha256={"cli": "a"*64}))):
                    record_invoice_validation(owner.pk, invoice_id=self.invoice.pk, counter=1, previous_hash=FIRST_PIH, sdk_root="synthetic", java="synthetic",
                        operation_key=uuid.uuid4(), reason="HIDDEN_BROWSER_REASON")

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    async def review(self, page, suffix):
        await self.sign_in(page)
        await page.goto(self.live_server_url + "/sales/invoices/")
        await page.get_by_role("link", name=self.invoice.display_number, exact=True).click()
        await expect(page.get_by_role("heading", name=self.invoice.display_number, exact=True)).to_be_visible()
        await expect(page.get_by_role("table")).to_contain_text("TAX-BROWSER")
        await expect(page.get_by_role("main")).to_contain_text("115.00")
        await expect(page.get_by_role("main")).not_to_contain_text("عميل طلب تجريبي")
        await expect(page.get_by_role("main")).not_to_contain_text("Synthetic billing 1200")
        await expect(page.get_by_role("link", name="عرض القيد المحاسبي", exact=True)).to_be_visible()
        self.assertEqual(await page.locator("#main-content form[method='post']").count(), 0)
        history = page.locator("#validation-history")
        for label in ("اجتاز الفحص المحلي", "لم يجتز الفحص المحلي", "تعذّر تشغيل الفحص", "ليست اعتمادًا ضريبيًا"):
            await expect(history).to_contain_text(label)
        await history.get_by_text("تفاصيل المحتوى المفحوص", exact=True).first.click()
        await expect(history.locator("code").first).to_be_visible()
        await expect(history).not_to_contain_text("HIDDEN_BROWSER_REASON")
        self.assertEqual(await history.locator("button,form").count(), 0)
        self.assertLessEqual(await page.locator(".billing-journal").evaluate("el => el.scrollWidth"), await page.locator(".billing-journal").evaluate("el => el.clientWidth"))
        await page.evaluate("window.scrollTo(0, 0)")
        await page.screenshot(path=str(workspace_fixture.ARTIFACTS / f"invoice-record-{suffix}.png"), full_page=True)

    async def test_desktop_read_only_financial_record(self):
        async with async_playwright() as p:
            browser = await p.chromium.launch()
            page = await browser.new_page(viewport={"width": 1440, "height": 1000})
            await self.review(page, "desktop")
            await page.get_by_role("link", name="عرض القيد المحاسبي", exact=True).click()
            await expect(page.get_by_role("heading", name="JE-00000001", exact=True)).to_be_visible()
            self.assertEqual(await page.get_by_role("button", name="اعتماد العكس", exact=True).count(), 0)
            await browser.close()

    async def test_phone_without_javascript(self):
        async with async_playwright() as p:
            browser = await p.chromium.launch()
            page = await browser.new_page(viewport={"width": 390, "height": 844}, java_script_enabled=False)
            await self.review(page, "phone")
            self.assertLessEqual(await page.locator("body").evaluate("el => el.scrollWidth"), 390)
            await browser.close()
