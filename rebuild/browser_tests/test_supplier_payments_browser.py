import uuid
from asgiref.sync import sync_to_async
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright,expect
from finance.setup_services import create_account
from finance.journals import save_journal_draft,act_on_journal_draft
from purchasing.payments import paid_amount
from inventory.models import CostPool
from . import test_payment_review_browser as fixtures


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SupplierPaymentsBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.PaymentReviewBrowserTests.sign_in
    snapshot=fixtures.PaymentReviewBrowserTests.snapshot
    def setUp(self):
        fixtures.PaymentReviewBrowserTests.setUp(self)
        with tenant_context(self.company):
            actor=get_user_model().objects.get(username='owner').pk
            create_account(actor,code='3600',name='تمويل تجريبي موثق',kind='equity',normal_side='credit',is_group=False,
                operation_key=uuid.uuid4(),reason='Synthetic browser funding offset')
            for code in ('1600','1601'):
                op=save_journal_draft(actor,branch_id=self.branch_id,entry_date=timezone.localdate(),reference='BROWSER-FUND-'+code,
                    description='تمويل المصدر في الاختبار',lines=[dict(account_code=code,debit='100.00',credit='0'),
                    dict(account_code='3600',debit='0',credit='100.00')],operation_key=uuid.uuid4(),reason='Synthetic real funding')
                act_on_journal_draft(actor,draft_id=op.draft_id,action='post',expected_version=op.draft_version,
                    operation_key=uuid.uuid4(),reason='Synthetic funding posting')
            self.before_pools=list(CostPool.objects.order_by('pk').values())
        connection.set_schema_to_public()
    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    async def pay(self,page,kind,value,reference):
        await page.goto(self.live_server_url+f'/purchases/{self.branch_id}/invoices/{self.invoice_id}/payment/')
        await page.get_by_label('مصدر الدفعة المقترحة',exact=True).select_option(kind)
        await page.get_by_label('مبلغ الدفعة المقترحة',exact=True).fill(value)
        await page.get_by_label('مرجع الدفعة المقترحة',exact=True).fill(reference)
        await page.get_by_label('سبب الدفعة المقترحة',exact=True).fill('سداد تجريبي مرتبط بالفاتورة')
        await page.get_by_role('button',name='مراجعة الدفعة دون ترحيل',exact=True).click()
        await page.get_by_label('راجعت الفاتورة والمصدر والمبلغ وأعتمد تسجيل سند السداد',exact=True).check()
        await page.get_by_role('button',name='اعتماد السداد',exact=True).click()
        await expect(page.get_by_role('heading',name='سند سداد المورد',exact=True)).to_be_visible()

    async def correct(self,page,reference):
        await page.get_by_label('مرجع إلغاء أو استرداد الدفعة',exact=True).fill(reference)
        await page.get_by_label('سبب تصحيح السند',exact=True).fill('تصحيح تجريبي مطابق لاسترداد المبلغ')
        await page.get_by_label('أؤكد أن تصحيح السند يطابق الإلغاء أو الاسترداد الفعلي',exact=True).check()
        await page.get_by_role('button',name='اعتماد تصحيح السند',exact=True).click()
        await expect(page.get_by_role('heading',name='سند تصحيح سداد المورد',exact=True)).to_be_visible()

    async def test_desktop_phone_nojs_actual_bank_treasury_receipt_statement_and_corrections(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            for phone in (False,True):
                context=await browser.new_context(viewport={'width':390 if phone else 1440,'height':844 if phone else 1000},java_script_enabled=not phone)
                page=await context.new_page();await self.sign_in(page);suffix='phone' if phone else 'desktop'
                await self.pay(page,'bank','4.56','BROWSER-'+suffix+'-BANK')
                await self.snapshot(page,f'supplier-payment-bank-receipt-{suffix}.png',phone)
                await self.correct(page,'CANCEL-'+suffix+'-BANK')
                await self.pay(page,'treasury','11.50','BROWSER-'+suffix+'-TREASURY')
                receipt_url=page.url
                await page.goto(self.live_server_url+f'/suppliers/{self.supplier_id}/invoices/')
                await expect(page.get_by_role('main')).to_contain_text('المسدد على الفواتير المطابقة')
                await expect(page.get_by_role('main')).to_contain_text('11.50 SAR')
                await self.snapshot(page,f'supplier-payment-paid-statement-{suffix}.png',phone)
                await page.goto(self.live_server_url+f'/purchases/{self.branch_id}/invoices/{self.invoice_id}/payment/')
                await expect(page.get_by_role('main')).to_contain_text('الفاتورة مسددة بالكامل')
                await expect(page.get_by_role('button',name='مراجعة الدفعة دون ترحيل',exact=True)).to_have_count(0)
                await page.goto(receipt_url);await self.correct(page,'CANCEL-'+suffix+'-TREASURY')
                await self.snapshot(page,f'supplier-payment-saved-correction-{suffix}.png',phone)
                await context.close()
            await browser.close()
        def verify():
            with tenant_context(self.company):
                self.assertEqual(paid_amount(self.invoice_id),0)
                self.assertEqual(list(CostPool.objects.order_by('pk').values()),self.before_pools)
        await sync_to_async(verify,thread_sensitive=True)()
