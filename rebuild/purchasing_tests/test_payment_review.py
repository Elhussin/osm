import uuid
from datetime import timedelta
from decimal import Decimal, localcontext
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.test import TransactionTestCase, Client, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.models import AuditEvent
from access.services import create_branch, assign_role, revoke_branch_access
from finance.models import JournalDraft, JournalRevision
from finance.setup_services import create_account, change_account, change_period
from finance.journals import save_journal_draft, act_on_journal_draft
from purchasing.models import SupplierPaymentSourceRevision
from purchasing.payment_review import payment_entry, review_supplier_payment
from purchasing.posting import reverse_combined_purchase,post_combined_purchase
from purchasing.services import save_draft
from . import test_payment_sources as fixtures
from . import test_source_fence as source_fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PaymentReviewTests(TransactionTestCase):
    def setUp(self):
        self.base=fixtures.PaymentSourceTests();self.base.client=self.client
        self.addCleanup(self.base.doCleanups);self.base.setUp();self.p=self.base.p;self.f=self.base.f
        with tenant_context(self.f.a):
            self.invoice=source_fixtures.PurchaseSourceFenceTests.post(self,[fixtures.fixtures.purchase_line(self.f.variant.pk,quantity=1)])
            self.base.save();self.base.save(source_kind='treasury',account_code=self.base.treasury.code)
            self.offset=create_account(self.f.owner.pk,code='3600',name='Synthetic explicit funding offset',kind='equity',
                normal_side='credit',is_group=False,operation_key=uuid.uuid4(),reason='Synthetic funding account').account
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def review(self,actor=None,**changes):
        return review_supplier_payment(actor or self.f.owner.pk,**(dict(branch_id=self.f.branch.pk,purchase_id=self.invoice.pk,
            source_kind='bank',proposed_amount='4.56',reference='Synthetic bank reference',reason='Synthetic partial payment')|changes))
    def fund(self,value,branch=None,day=None):
        saved=save_journal_draft(self.f.owner.pk,branch_id=branch or self.f.branch.pk,entry_date=day or timezone.localdate(),
            reference='SYNTHETIC-FUNDING',description='Synthetic recorded funding',
            lines=[dict(account_code=self.base.bank.code,debit=value,credit='0'),dict(account_code=self.offset.code,debit='0',credit=value)],
            operation_key=uuid.uuid4(),reason='Synthetic explicit funding')
        return act_on_journal_draft(self.f.owner.pk,draft_id=saved.draft_id,action='post',expected_version=saved.draft_version,
            operation_key=uuid.uuid4(),reason='Synthetic real funding journal')
    def state(self):
        return (self.base.effects(),list(SupplierPaymentSourceRevision.objects.order_by('pk').values()),
            list(AuditEvent.objects.order_by('pk').values()),JournalDraft.objects.count(),JournalRevision.objects.count())
    def url(self):return reverse('supplier-payment-prepare',args=[self.f.branch.pk,self.invoice.pk])

    def test_real_book_balance_scope_partial_full_and_low_precision_no_effects(self):
        with tenant_context(self.f.a):
            self.fund('100.00');other=create_branch(self.f.owner.pk,code='REVIEW-OTHER',name='Synthetic other branch')
            self.fund('55.00',other.pk);self.fund('77.00',day=timezone.localdate()+timedelta(days=1))
            before=self.state()
            with localcontext() as ctx:
                ctx.prec=2;review=self.review()
            self.assertEqual((review['book_balance'],review['projected_balance'],review['entry_count']),
                (Decimal('100.00'),Decimal('95.44'),1))
            self.assertEqual(review['payable_account']['id'],str(self.p.h.core.core.accounts['supplier_payable'].pk))
            self.assertFalse(review['can_finalize'])
            self.assertEqual(self.review(proposed_amount='11.50')['projected_balance'],Decimal('88.50'))
            empty=self.review(source_kind='treasury')
            self.assertEqual((empty['entry_count'],empty['book_balance'],empty['projected_balance']),
                (0,Decimal('0.00'),Decimal('-4.56')))
            self.assertEqual(before,self.state())
            draft=save_draft(self.f.owner.pk,**self.p.draft_values(reference='REVIEW-ZERO',lines=[
                fixtures.fixtures.purchase_line(self.f.variant.pk,quantity=1,unit_cost='0.000000',tax_amount='0.00',zero_reason='Synthetic free sample')]))
            zero=post_combined_purchase(self.f.owner.pk,branch_id=self.f.branch.pk,draft_id=draft.draft_id,
                expected_version=draft.version,operation_key=uuid.uuid4(),reason='Synthetic zero purchase')
            with self.assertRaises(ValidationError):self.review(purchase_id=zero.pk,proposed_amount='0.01')

    def test_invalid_amount_source_changes_period_and_saved_inverse_denials(self):
        with tenant_context(self.f.a):
            before=self.state()
            for value in ('0','-1','11.51','1.001','NaN','Infinity',1.2,True):
                with self.subTest(value=str(value)),self.assertRaises(ValidationError):self.review(proposed_amount=value)
            self.assertEqual(before,self.state())
            self.base.save(expected_version=1,state='blocked',account_code=None)
            with self.assertRaises(ValidationError):self.review()
            self.base.save(expected_version=2)
            self.assertEqual(self.review()['configuration_version'],3)
            change_account(self.f.owner.pk,account_id=self.base.bank.pk,action='rename',expected_version=1,
                name='Synthetic changed bank',operation_key=uuid.uuid4(),reason='Synthetic source drift')
            with self.assertRaises(ValidationError):self.review()
            self.base.save(expected_version=3)
            change_period(self.f.owner.pk,period_id=self.f.period.pk,action='close',expected_version=1,
                operation_key=uuid.uuid4(),reason='Synthetic closed payment period')
            with self.assertRaises(ValidationError):self.review()
            change_period(self.f.owner.pk,period_id=self.f.period.pk,action='reopen',expected_version=2,
                operation_key=uuid.uuid4(),reason='Synthetic reopen payment period')
            inverse=reverse_combined_purchase(self.f.owner.pk,branch_id=self.f.branch.pk,purchase_id=self.invoice.pk,
                operation_key=uuid.uuid4(),reason='Synthetic actual invoice inverse')
            for pk in (self.invoice.pk,inverse.pk):
                with self.assertRaises(ValidationError):self.review(purchase_id=pk)

    def test_live_scope_before_payload_and_authenticated_csrf_escaped_review(self):
        with tenant_context(self.f.a):
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):self.review(self.f.cashier.pk)
            self.assertFalse(any('purchasing_purchaseinvoice' in q['sql'] or 'finance_journalline' in q['sql'] for q in queries))
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
            self.assertFalse(self.review(self.f.cashier.pk)['can_finalize'])
            other=create_branch(self.f.owner.pk,code='REVIEW-DENIED',name='Synthetic inaccessible branch')
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):self.review(self.f.cashier.pk,branch_id=other.pk)
            self.assertFalse(any('purchasing_purchaseinvoice' in q['sql'] for q in queries))
            revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
            with self.assertRaises(PermissionDenied):self.review(self.f.cashier.pk)
        with tenant_context(self.f.b),self.assertRaises(PermissionDenied):self.review()
        self.f.login();client=Client(enforce_csrf_checks=True);client.cookies=self.f.client.cookies.copy()
        response=client.get(self.url(),HTTP_HOST='a.r05.test');self.assertEqual(response.status_code,200)
        body=dict(source_kind='bank',proposed_amount='0.01',reference='<script>bad</script>',reason='Synthetic review')
        self.assertEqual(client.post(self.url(),body,HTTP_HOST='a.r05.test').status_code,403)
        body['csrfmiddlewaretoken']=client.cookies['csrftoken'].value
        with tenant_context(self.f.a):before=self.state()
        response=client.post(self.url(),body,HTTP_HOST='a.r05.test')
        self.assertEqual(response.status_code,200)
        self.assertContains(response,'&lt;script&gt;bad&lt;/script&gt;',html=False)
        self.assertContains(response,'0.01 SAR');self.assertNotContains(response,'<script>bad</script>')
        self.assertEqual(client.post(self.url(),body|{'proposed_amount':'99.00'},HTTP_HOST='a.r05.test').status_code,422)
        with tenant_context(self.f.a):self.assertEqual(before,self.state())
