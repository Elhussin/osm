from unittest.mock import patch
import uuid
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import TransactionTestCase, override_settings, Client
from django_tenants.utils import tenant_context
from access.models import AuditEvent
from access.services import assign_role, revoke_branch_access
from sales.models import FiscalArtifactCandidate, FiscalArtifactProof, FiscalArtifactValidation
from . import test_candidate_readiness as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CandidateDiagnosticViewTests(TransactionTestCase):
    # Reuse fixture helpers, not older test cases.
    setUp=fixtures.CandidateReadinessTests.setUp
    login=fixtures.CandidateReadinessTests.login
    get=fixtures.CandidateReadinessTests.get
    post=fixtures.CandidateReadinessTests.post
    profile=fixtures.CandidateReadinessTests.profile
    revision=fixtures.CandidateReadinessTests.revision
    quote=fixtures.CandidateReadinessTests.quote
    save=fixtures.CandidateReadinessTests.save
    action=fixtures.CandidateReadinessTests.action
    parallel=fixtures.CandidateReadinessTests.parallel
    setup_values=fixtures.CandidateReadinessTests.setup_values
    mapping=fixtures.CandidateReadinessTests.mapping
    confirmed=fixtures.CandidateReadinessTests.confirmed
    values=fixtures.CandidateReadinessTests.values
    prepare=fixtures.CandidateReadinessTests.prepare
    issue=fixtures.CandidateReadinessTests.issue
    make_unit=fixtures.CandidateReadinessTests.make_unit
    inputs=fixtures.CandidateReadinessTests.inputs
    effects=fixtures.CandidateReadinessTests.effects
    abandon=fixtures.CandidateReadinessTests.abandon
    source=fixtures.CandidateReadinessTests.source
    reservation_values=fixtures.CandidateReadinessTests.reservation_values
    resume=fixtures.CandidateReadinessTests.resume
    slot=fixtures.CandidateReadinessTests.slot
    allocate=fixtures.CandidateReadinessTests.allocate
    prepared_input=fixtures.CandidateReadinessTests.prepared_input
    result=fixtures.CandidateReadinessTests.result
    record=fixtures.CandidateReadinessTests.record
    hashed=fixtures.CandidateReadinessTests.hashed
    stage=fixtures.CandidateReadinessTests.stage
    candidate=fixtures.CandidateReadinessTests.candidate
    actual_engine=fixtures.CandidateReadinessTests.actual_engine
    bundle=fixtures.CandidateReadinessTests.bundle
    verify=fixtures.CandidateReadinessTests.verify
    record_sdk=fixtures.CandidateReadinessTests.record_sdk
    valid_sdk=fixtures.CandidateReadinessTests.valid_sdk

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def fixture(self,history=1):
        reservation,claim,candidate=self.candidate()
        with patch('sales.artifact_proofs.verify_proof_bundle',side_effect=self.bundle):
            for _ in range(history):self.verify(reservation,claim,candidate,reason='HIDDEN_UI_REASON')
        newer=self.resume(reservation)
        with patch('sales.artifact_proofs.verify_proof_bundle',side_effect=self.bundle):self.verify(reservation,newer,candidate,reason='HIDDEN_UI_REASON')
        for status in ('failed','blocked','passed'):self.record_sdk(reservation,newer,candidate,status)
        invoice_id=reservation.preparation.invoice_id
        return reservation,claim,newer,candidate,f'/sales/invoices/{invoice_id}/candidates/',f'/sales/invoices/{invoice_id}/work/{reservation.pk}/candidates/{candidate.pk}/'

    def counts(self):
        return (self.effects(),AuditEvent.objects.count(),FiscalArtifactCandidate.objects.count(),FiscalArtifactProof.objects.count(),FiscalArtifactValidation.objects.count())

    def test_get_only_redacted_pages_history_and_server_selected_claim(self):
        with tenant_context(self.a):
            reservation,old,current,candidate,listing,detail=self.fixture(11)
        self.login()
        with tenant_context(self.a):before=self.counts()
        with patch('sales.sdk_validation.validate_xml') as sdk,patch('sales.protected_signing.sign_protected_digest') as signer:
            result=self.get(detail,{'claim_id':str(old.pk)})
            sdk.assert_not_called();signer.assert_not_called()
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.context['summary'].current_claim_id,str(current.pk))
        self.assertEqual((len(result.context['proofs']),len(result.context['sdk'])),(10,3))
        html=result.content.decode()
        for text in ('الإصدار والإرسال غير مفعلين','دليل لجلسة العمل الحالية','دليل محفوظ قبل الاستئناف','اجتاز الفحص المحلي','لم يجتز الفحص المحلي','تعذّر تشغيل الفحص'):
            self.assertIn(text,html)
        for hidden in ('HIDDEN_UI_REASON','sdk_hashes','certificate_sha256','operation_key','Synthetic_failure','<Invoice','schema_tree_sha256'):
            self.assertNotIn(hidden,html)
        main=html.split('<main',1)[1].split('</main>',1)[0]
        self.assertNotIn('<form',main);self.assertNotIn('<button',main)
        self.assertEqual(len(self.get(detail,{'local_page':2}).context['proofs']),2)
        self.assertEqual(self.get(detail,{'local_page':'bad','sdk_page':'bad'}).context['proofs'].number,1)
        self.assertEqual(self.get(detail,{'local_page':'999'}).context['proofs'].number,2)
        self.assertEqual(self.get(listing).context['candidates'].paginator.count,1)
        self.assertEqual(self.post(detail,{}).status_code,405);self.assertEqual(self.post(listing,{}).status_code,405)
        with tenant_context(self.a):self.assertEqual(self.counts(),before)

    def test_scope_links_withdrawal_unknown_ids_and_sanitized_conflict(self):
        with tenant_context(self.a):reservation,_,_,candidate,listing,detail=self.fixture()
        self.login()
        with patch('sales.candidate_views.candidate_readiness_for',side_effect=ValidationError('HIDDEN_RAW_ERROR')):
            response=self.get(detail);self.assertEqual(response.status_code,409);self.assertNotContains(response,'HIDDEN_RAW_ERROR',status_code=409)
        self.assertContains(self.get(f'/sales/invoices/{reservation.preparation.invoice_id}/'),'ملفات الفحص التشخيصي')
        self.login(self.cashier.username)
        self.assertNotContains(self.get(f'/sales/invoices/{reservation.preparation.invoice_id}/'),'ملفات الفحص التشخيصي')
        self.assertEqual(self.get(listing).status_code,403);self.assertEqual(self.get(detail).status_code,403)
        with tenant_context(self.a):assign_role(self.owner.pk,user_id=self.cashier.pk,role_code='integration_admin')
        self.assertEqual(self.get(detail).status_code,200)
        with tenant_context(self.a):revoke_branch_access(self.owner.pk,user_id=self.cashier.pk,branch_id=self.branch.pk)
        self.assertIn(self.get(detail).status_code,(403,404))
        self.login()
        self.assertEqual(self.get(f'/sales/invoices/{uuid.uuid4()}/candidates/').status_code,404)
        other=Client()
        from workspace_tests.test_workspace import PASSWORD
        self.assertEqual(other.post('/auth/login/',{'username':'owner','password':PASSWORD},HTTP_HOST='b.r05.test').status_code,302)
        self.assertEqual(other.get(detail,HTTP_HOST='b.r05.test').status_code,404)

    def test_empty_and_obsolete_source_filtered_before_counts(self):
        with tenant_context(self.a):
            reservation,claim,candidate=self.candidate();invoice_id=reservation.preparation.invoice_id
        self.login();listing=f'/sales/invoices/{invoice_id}/candidates/'
        self.assertEqual(self.get(listing).context['candidates'].paginator.count,1)
        with tenant_context(self.a):
            from finance.services import save_fiscal_profile,latest_profile
            from finance_tests.test_fiscal import data
            save_fiscal_profile(self.owner.pk,data=data(commercial_registration='1010101010'),expected_version=latest_profile().version,operation_key=uuid.uuid4(),reason='New profile')
        response=self.get(listing);self.assertEqual(response.context['candidates'].paginator.count,0)
        self.assertContains(response,'لا توجد ملفات تشخيصية متاحة')
        self.assertEqual(self.get(f'/sales/invoices/{invoice_id}/work/{reservation.pk}/candidates/{candidate.pk}/').status_code,404)
