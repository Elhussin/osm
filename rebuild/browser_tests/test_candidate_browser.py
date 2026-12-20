import uuid
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connection
from django.test import override_settings
from django_tenants.utils import tenant_context
from playwright.async_api import async_playwright, expect
from finance.services import latest_profile
from sales.egs_registry import prepare_egs_unit
from sales.fiscal_preparations import prepare_fiscal_document
from sales.generation_reservations import reserve_generation_work,resume_generation_work
from sales.generation_inputs import allocate_generation_input
from sales.generation_hashes import record_generation_hash
from sales.artifact_candidates import stage_artifact_candidate
from sales_tests import test_artifact_proofs as proof_fixtures
from sales_tests import test_candidate_readiness as readiness_fixtures
from . import test_invoice_browser as fixtures
from . import test_workspace_browser as workspace_fixture


@override_settings(ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'],SECURE_SSL_REDIRECT=False,DEBUG=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CandidateDiagnosticBrowserTests(StaticLiveServerTestCase):
    sign_in=fixtures.InvoiceRecordBrowserTests.sign_in

    def setUp(self):
        fixtures.InvoiceRecordBrowserTests.setUp(self)
        with tenant_context(self.company):
            owner=get_user_model().objects.get(username='owner')
            harness=proof_fixtures.ArtifactProofTests();harness.owner=owner
            unit=prepare_egs_unit(owner.pk,branch_id=self.branch_id,code='BROWSER-CANDIDATE',deployment_scope='test',manufacturer='Synthetic',model='QA',expected_profile_version=latest_profile().version,operation_key=uuid.uuid4(),reason='Synthetic browser unit')
            prep=prepare_fiscal_document(owner.pk,invoice_id=self.invoice.pk,egs_preparation_id=unit.pk,expected_source_digest=self.invoice.snapshot_digest,operation_key=uuid.uuid4(),reason='Synthetic browser preparation')
            reservation=reserve_generation_work(owner.pk,preparation_id=prep.pk,operation_key=uuid.uuid4(),reason='Synthetic browser work')
            claim=reservation.claims.get()
            source=allocate_generation_input(owner.pk,reservation_id=reservation.pk,claim_id=claim.pk,operation_key=uuid.uuid4(),reason='Synthetic browser input')
            with patch('sales.generation_hashes.canonical_invoice_hash',side_effect=harness.result):record_generation_hash(owner.pk,reservation_id=reservation.pk,claim_id=claim.pk,operation_key=uuid.uuid4(),reason='Synthetic browser hash')
            with patch('sales.artifact_candidates.canonical_invoice_hash',side_effect=harness.result):self.candidate=stage_artifact_candidate(owner.pk,reservation_id=reservation.pk,claim_id=claim.pk,xml=bytes(source.unsigned_xml),operation_key=uuid.uuid4(),reason='HIDDEN_UI_REASON')
            with patch('sales.artifact_proofs.verify_proof_bundle',side_effect=harness.bundle):harness.verify(reservation,claim,self.candidate,reason='HIDDEN_UI_REASON')
            current=resume_generation_work(owner.pk,reservation_id=reservation.pk,expected_version=1,operation_key=uuid.uuid4(),reason='Synthetic browser recovery')
            with patch('sales.artifact_proofs.verify_proof_bundle',side_effect=harness.bundle):harness.verify(reservation,current,self.candidate,reason='HIDDEN_UI_REASON')
            sdk_harness=readiness_fixtures.CandidateReadinessTests();sdk_harness.owner=owner;sdk_harness.valid_sdk=readiness_fixtures.CandidateReadinessTests.valid_sdk.__get__(sdk_harness)
            for status in ('failed','blocked','passed'):sdk_harness.record_sdk(reservation,current,self.candidate,status)

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    async def review(self,page,suffix):
        await self.sign_in(page)
        await page.goto(self.live_server_url+f'/sales/invoices/{self.invoice.pk}/')
        await page.get_by_role('link',name='ملفات الفحص التشخيصي',exact=True).click()
        await expect(page.get_by_role('heading',name='ملفات الفحص التشخيصي',exact=True)).to_be_visible()
        await page.get_by_role('link',name='عرض الجاهزية والتاريخ',exact=True).click()
        await expect(page.get_by_role('heading',name='جاهزية الملف التشخيصي',exact=True)).to_be_visible()
        for label in ('الإصدار والإرسال غير مفعلين','دليل لجلسة العمل الحالية','دليل محفوظ قبل الاستئناف','اجتاز الفحص المحلي','لم يجتز الفحص المحلي','تعذّر تشغيل الفحص'):
            await expect(page.get_by_role('main')).to_contain_text(label)
        await expect(page.get_by_role('main')).not_to_contain_text('HIDDEN_UI_REASON')
        await expect(page.get_by_role('main')).not_to_contain_text('schema_tree_sha256')
        self.assertEqual(await page.locator('#main-content form,#main-content button').count(),0)
        await page.get_by_text('معرّف الملف وبصمة المحتوى',exact=True).click()
        await expect(page.locator('#candidate-readiness code')).to_be_visible()
        await page.screenshot(path=str(workspace_fixture.ARTIFACTS/f'candidate-diagnostics-{suffix}.png'),full_page=True)
        self.assertLessEqual(await page.locator('body').evaluate('el=>el.scrollWidth'),await page.locator('body').evaluate('el=>el.clientWidth'))

    async def test_candidate_desktop_read_only(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch();page=await browser.new_page(viewport={'width':1440,'height':1000})
            await self.review(page,'desktop');await browser.close()

    async def test_candidate_phone_without_javascript(self):
        async with async_playwright() as p:
            browser=await p.chromium.launch();page=await browser.new_page(viewport={'width':390,'height':844},java_script_enabled=False)
            await self.review(page,'phone');await browser.close()
