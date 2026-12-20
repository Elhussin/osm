import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal, localcontext
from threading import Barrier
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, connections
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django_tenants.utils import tenant_context
from access.models import AuditEvent
from access.services import assign_role, create_member, revoke_branch_access
from finance.journals import act_on_journal_draft
from finance.models import JournalEntry
from sales.models import CashPayment
from sales.reconciliation import shift_reconciliation
from sales.shifts import open_shift, act_on_shift
from . import test_payments as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ShiftReconciliationTests(TransactionTestCase):
    def setUp(self):
        self.core=fixtures.CashPaymentTests(); self.core.client=self.client
        self.addCleanup(self.core.doCleanups); self.core.setUp()
        self.f=self.core.f
        self.path=f'/sales/shifts/{self.f.shift.pk}/reconciliation/'

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def report(self, actor=None, **changes):
        return shift_reconciliation(actor or self.f.owner.pk, **(dict(shift_id=self.f.shift.pk)|changes))

    def manual(self, **changes):
        draft=self.f.manual_draft(lines=[dict(account_code=self.f.shift.register.cash_account.code,debit='5',credit='0'),
            dict(account_code='4000',debit='0',credit='5')], **changes).draft
        return act_on_journal_draft(self.f.owner.pk,draft_id=draft.pk,action='post',expected_version=1,
            operation_key=uuid.uuid4(),reason='HIDDEN_OTHER_JOURNAL')

    def test_empty_collection_refund_and_read_has_no_writes(self):
        with tenant_context(self.f.a):
            empty=self.report(); self.assertEqual(empty['expected'],100); self.assertTrue(empty['ledger']['matched'])
            payment=self.core.collect(); self.core.manager(); self.core.refund(payment)
            self.core.collect(value='15.25')
            before=(AuditEvent.objects.count(),JournalEntry.objects.count(),CashPayment.objects.count())
            report=self.report()
            self.assertEqual((report['received'],report['returned'],report['expected']),(Decimal('45.25'),30,Decimal('115.25')))
            self.assertTrue(report['ledger']['matched']); self.assertEqual(len(report['movements']),3)
            self.assertEqual(before,(AuditEvent.objects.count(),JournalEntry.objects.count(),CashPayment.objects.count()))

    def test_cashier_has_no_ledger_queries_and_grant_is_explicit(self):
        with tenant_context(self.f.a):
            self.core.collect()
            with CaptureQueriesContext(connection) as queries: report=self.report(self.f.cashier.pk)
            self.assertIsNone(report['ledger'])
            self.assertFalse(any('finance_journal' in q['sql'].lower() for q in queries))
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
            self.assertTrue(self.report(self.f.cashier.pk)['ledger']['matched'])

    def test_handover_preserves_cash_and_blocks_pending_collection(self):
        with tenant_context(self.f.a):
            target=create_member(self.f.owner.pk,username='receiver',password='Synthetic-Receiver-Password-2026!')
            assign_role(self.f.owner.pk,user_id=target.pk,role_code='cashier',branch_id=self.f.branch.pk)
            self.core.collect()
            self.core.shift_action('request_handover','130',recipient_username=target.username)
            with self.assertRaises(ValidationError): self.core.collect()
            self.f.shift.refresh_from_db()
            act_on_shift(target.pk,shift_id=self.f.shift.pk,action='accept_handover',expected_version=self.f.shift.version,
                operation_key=uuid.uuid4(),reason='HIDDEN_HANDOVER',counted_cash='130')
            self.core.collect(actor=target.pk,value='10')
            report=self.report(); self.assertEqual(report['expected'],140)
            self.assertEqual(report['custodian'],'receiver'); self.assertTrue(report['ledger']['matched'])
            self.assertNotIn('HIDDEN_HANDOVER',str(report['history'].object_list))

    def test_count_variance_approval_and_frozen_account_window(self):
        with tenant_context(self.f.a):
            self.core.collect(); self.manual()
            self.core.shift_action('submit_count','129')
            first=self.report(); self.assertEqual(first['state'],'review')
            self.assertEqual(first['ledger']['other_entries'].paginator.count,1)
            self.manual()
            before=JournalEntry.objects.count()
            self.core.manager(); self.core.shift_action('approve_variance')
            report=self.report()
            self.assertEqual(report['state'],'closed'); self.assertTrue(report['count_matches'])
            self.assertEqual((report['counted'],report['difference']),(129,-1))
            self.assertEqual(report['cutoff'],first['cutoff'])
            self.assertEqual(report['ledger']['other_entries'].paginator.count,1)
            self.assertEqual(JournalEntry.objects.count(),before)
            self.assertEqual(report['expected'],130)

    def test_later_shift_refund_does_not_rewrite_original_count(self):
        with tenant_context(self.f.a):
            payment=self.core.collect(); self.core.shift_action('submit_count','130'); self.core.manager()
            old=self.f.shift
            new=open_shift(self.f.cashier.pk,register_id=old.register_id,opening_cash='100',operation_key=uuid.uuid4(),reason='Synthetic next shift').shift
            self.core.refund(payment,shift_id=new.pk)
            report=self.report(); later=self.report(shift_id=new.pk)
            self.assertEqual((report['expected'],report['saved_expected'],report['returned']),(130,130,0))
            self.assertEqual((later['expected'],later['net'],later['received']),(70,-30,0))
            self.assertTrue(report['ledger']['matched'] and later['ledger']['matched'])

    def test_other_branch_cash_entries_excluded_and_other_cash_not_expected(self):
        with tenant_context(self.f.a):
            self.manual(); self.manual(branch_id=self.f.other.pk)
            report=self.report()
            self.assertEqual(report['expected'],100)
            self.assertEqual(report['ledger']['other_debit'],5)
            self.assertEqual(report['ledger']['other_entries'].paginator.count,1)
            self.assertTrue(report['ledger']['matched'])

    def test_low_precision_and_bounded_materialized_pages(self):
        with tenant_context(self.f.a):
            for _ in range(21): self.core.collect(value='0.01')
            with localcontext() as ctx:
                ctx.prec=3
                report=self.report(); second=self.report(page=2)
            self.assertEqual(report['expected'],Decimal('100.21')); self.assertTrue(report['ledger']['matched'])
            self.assertEqual((len(report['movements']),len(second['movements'])),(20,1))
            with CaptureQueriesContext(connection) as queries: list(report['movements']); list(report['history'])
            self.assertEqual(len(queries),0)

    def test_unknown_revoked_superuser_and_other_tenant_denied_before_aggregation(self):
        with tenant_context(self.f.a):
            self.f.cashier.is_superuser=True; self.f.cashier.save(update_fields=['is_superuser'])
            revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
            for actor,key in ((self.f.cashier.pk,self.f.shift.pk),(self.f.owner.pk,uuid.uuid4())):
                with CaptureQueriesContext(connection) as queries:
                    with self.assertRaises(PermissionDenied): self.report(actor,shift_id=key)
                self.assertFalse(any('sales_cashpayment' in q['sql'] or 'finance_journal' in q['sql'] for q in queries))
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied): self.report()

    def test_http_get_only_redaction_and_conditional_link(self):
        self.f.login('cashier')
        with tenant_context(self.f.a): self.core.collect(reason='HIDDEN_REPORT_REASON')
        response=self.f.get(self.path)
        self.assertContains(response,'مطابقة الصندوق'); self.assertContains(response,'130.00')
        for hidden in ('HIDDEN_REPORT_REASON','Synthetic order customer','مدين النقدية','JE-00000002'):
            self.assertNotContains(response,hidden)
        self.assertEqual(self.f.post(self.path,{}).status_code,405)
        self.assertContains(self.f.get(f'/sales/shifts/{self.f.shift.pk}/'),'مطابقة حركات الصندوق')
        with tenant_context(self.f.a): revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
        self.assertEqual(self.f.get(self.path).status_code,403)

    def concurrent(self,calls):
        barrier=Barrier(2)
        def run(call):
            connections.close_all()
            try:
                with tenant_context(self.f.a):
                    barrier.wait(timeout=15)
                    try: return call()
                    except ValidationError: return None
            finally: connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool: return list(pool.map(run,calls))

    def test_concurrent_read_and_payment_are_coherent(self):
        read,_=self.concurrent([lambda:self.report(),lambda:self.core.collect()])
        self.assertIn(read['expected'],(100,130)); self.assertTrue(read['ledger']['matched'])
        self.assertEqual(read['receipt_count'],len(read['movements']))
        with tenant_context(self.f.a): self.assertEqual(self.report()['expected'],130)

    def test_concurrent_count_and_collection_leave_valid_saved_count(self):
        self.concurrent([lambda:self.core.shift_action('submit_count','100'),lambda:self.core.collect()])
        with tenant_context(self.f.a):
            report=self.report()
            self.assertTrue(report['count_matches'] and report['ledger']['matched'])
            self.assertIn(report['state'],('closed','review'))
            self.assertEqual(report['expected'],100+30*report['receipt_count'])

    def test_history_and_other_journal_pagination_are_bounded_and_redacted(self):
        with tenant_context(self.f.a):
            target=create_member(self.f.owner.pk,username='page-receiver',password='Synthetic-Pages-Password-2026!')
            assign_role(self.f.owner.pk,user_id=target.pk,role_code='cashier',branch_id=self.f.branch.pk)
            for _ in range(10):
                self.core.shift_action('request_handover','100',recipient_username=target.username)
                self.core.shift_action('cancel_handover')
            for _ in range(21): self.manual()
            first=self.report(); second=self.report(events_page=2,other_page=2)
            self.assertEqual((len(first['history']),len(second['history'])),(20,1))
            self.assertEqual((len(first['ledger']['other_entries']),len(second['ledger']['other_entries'])),(20,1))
            self.assertEqual(first['ledger']['other_debit'],105)
            self.assertNotIn('HIDDEN_OTHER_JOURNAL',str(first))
        self.f.login('owner')
        response=self.f.get(self.path,{'events_page':'2','other_page':'2'})
        self.assertContains(response,'صفحات تاريخ العهدة'); self.assertContains(response,'صفحات الحركات المحاسبية الأخرى')
        self.assertNotContains(response,'hx-target="#listing"')
