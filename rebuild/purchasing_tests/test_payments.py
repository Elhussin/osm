import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from decimal import Decimal
from django.core.exceptions import ValidationError,PermissionDenied
from django.db import connection,connections,close_old_connections,transaction,IntegrityError,DatabaseError
from django.db.migrations.executor import MigrationExecutor
from django.db.models import Sum
from django.test import TransactionTestCase,override_settings,Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.models import AuditEvent
from access.services import assign_role,revoke_branch_access
from finance.models import JournalEntry,JournalLine,JournalCounter,JournalOperation
from finance.journals import reverse_journal
from finance import journals
from purchasing.payments import record_supplier_payment,reverse_supplier_payment,paid_amount
from purchasing.models import SupplierPayment,PurchaseInvoice
from purchasing.posting import reverse_combined_purchase
from purchasing.statements import supplier_invoice_statement
from . import test_payment_review as fixtures
from . import test_source_fence as source_fixtures
from .test_posting import purchase_line


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SupplierPaymentTests(TransactionTestCase):
    role=source_fixtures.PurchaseSourceFenceTests.role
    def setUp(self):
        self.core=fixtures.PaymentReviewTests();self.core.client=self.client
        self.addCleanup(self.core.doCleanups);self.core.setUp();self.p=self.core.p;self.f=self.core.f
        with tenant_context(self.f.a):self.core.fund('100.00')
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def args(self,value='4.56',**changes):
        r=self.core.review(proposed_amount=value,source_kind=changes.get('source_kind','bank'))
        return dict(branch_id=self.f.branch.pk,purchase_id=self.core.invoice.pk,source_kind=r['source_kind'],proposed_amount=value,
            reference='PAY-'+uuid.uuid4().hex[:10],reason='Synthetic actual supplier payment',expected_source_version=r['configuration_version'],
            expected_outstanding=format(r['outstanding'],'.2f'),expected_funds=format(r['book_balance'],'.2f'),operation_key=uuid.uuid4())|changes
    def pay(self,value='4.56',**changes):return record_supplier_payment(self.f.owner.pk,**self.args(value,**changes))
    def state(self):
        return (self.core.state(),list(SupplierPayment.objects.order_by('pk').values()),
            list(JournalLine.objects.order_by('pk').values()),list(JournalCounter.objects.order_by('pk').values()),
            list(JournalOperation.objects.order_by('pk').values()))
    def inverse(self,row,**changes):
        return reverse_supplier_payment(self.f.owner.pk,**(dict(branch_id=self.f.branch.pk,payment_id=row.pk,
            reference='CORRECT-'+uuid.uuid4().hex[:10],reason='Synthetic saved correction',operation_key=uuid.uuid4())|changes))
    def test_actual_bank_partial_full_and_saved_inverse(self):
        with tenant_context(self.f.a):
            before_stock=list(self.core.base.p.h.state()[1:])
            first=self.pay();self.assertEqual(paid_amount(self.core.invoice.pk),Decimal('4.56'))
            self.assertEqual(first.posted_entry.total_credit,Decimal('4.56'))
            second=self.pay('6.94');self.assertEqual(paid_amount(self.core.invoice.pk),Decimal('11.50'))
            inverse=reverse_supplier_payment(self.f.owner.pk,branch_id=self.f.branch.pk,payment_id=first.pk,
                reference='CORRECT-ONE',reason='Synthetic recorded correction',operation_key=uuid.uuid4())
            self.assertEqual(inverse.posted_entry.reverses_id,first.posted_entry.pk)
            self.assertEqual(paid_amount(self.core.invoice.pk),Decimal('6.94'))
            self.assertEqual(self.core.review()['book_balance'],Decimal('93.06'))
            self.assertEqual(SupplierPayment.objects.count(),3)
            self.assertEqual(before_stock,list(self.core.base.p.h.state()[1:]))

    def test_native_generic_journal_cannot_undo_payment_allocation(self):
        with tenant_context(self.f.a):
            row=self.pay();entry=row.posted_entry
            ap=JournalLine.objects.filter(entry__branch=self.f.branch,account_id=row.payable_account_id).aggregate(debit=Sum('debit'),credit=Sum('credit'))
            self.assertEqual(ap['credit']-ap['debit'],Decimal('6.94'))
            before=self.state()
            with transaction.atomic():
                try:
                    with self.assertRaisesRegex(IntegrityError,'saved supplier payment correction'),transaction.atomic():
                        fake=journals._publish(self.f.owner.pk,branch_id=self.f.branch.pk,period=entry.period,entry_date=timezone.localdate(),
                            reference='FORGED-GENERIC-INVERSE',description='Synthetic negative direct SQL path',debit=entry.total_debit,credit=entry.total_credit,
                            reverses=entry,rows=[dict(account_id=l.account_id,debit=l.credit,credit=l.debit,
                                description='Synthetic forbidden generic inverse',account_snapshot=l.account_snapshot) for l in entry.lines.order_by('position')])
                        JournalOperation.objects.create(entry=fake,kind='journal_reversed',operation_key=uuid.uuid4(),payload_digest='b'*64,
                            reason='Synthetic forbidden source mismatch',created_by_id=self.f.owner.pk)
                        journals._check_balance()
                finally:transaction.set_rollback(True)
            self.assertEqual(before,self.state())

    def test_replay_remaining_funds_duplicate_reference_and_purchase_inverse_guard(self):
        with tenant_context(self.f.a):
            args=self.args();row=record_supplier_payment(self.f.owner.pk,**args)
            before=self.state();self.assertEqual(record_supplier_payment(self.f.owner.pk,**args).pk,row.pk)
            self.assertEqual(before,self.state())
            with self.assertRaises(ValidationError):record_supplier_payment(self.f.owner.pk,**(args|{'reason':'different'}))
            with self.assertRaises(ValidationError):self.pay(reference=args['reference'])
            with self.assertRaises(ValidationError):self.pay('7.00')
            with self.assertRaises(ValidationError):reverse_combined_purchase(self.f.owner.pk,branch_id=self.f.branch.pk,
                purchase_id=self.core.invoice.pk,operation_key=uuid.uuid4(),reason='Denied paid invoice inverse')
            copied=PurchaseInvoice.objects.filter(pk=self.core.invoice.pk).values().get()
            copied.update(id=uuid.uuid4(),reverses_id=self.core.invoice.pk,operation_key=uuid.uuid4())
            with self.assertRaisesRegex(IntegrityError,'correct supplier payments'),transaction.atomic():PurchaseInvoice.objects.create(**copied)
            empty=self.args('1.00',source_kind='treasury')
            with self.assertRaisesRegex(ValidationError,'لا يكفي'):record_supplier_payment(self.f.owner.pk,**empty)
            before=self.state()
            with self.assertRaises(ValidationError):reverse_journal(self.f.owner.pk,entry_id=row.posted_entry.pk,
                entry_date=timezone.localdate(),operation_key=uuid.uuid4(),reason='Denied generic payment inverse')
            self.assertEqual(before,self.state())
            inv=self.inverse(row)
            self.assertEqual(paid_amount(self.core.invoice.pk),Decimal('0.00'))
            with self.assertRaises(ValidationError):self.inverse(row)
            with self.assertRaises(ValidationError):self.inverse(inv)
            original_inverse=reverse_combined_purchase(self.f.owner.pk,branch_id=self.f.branch.pk,purchase_id=self.core.invoice.pk,
                operation_key=uuid.uuid4(),reason='Purchase inverse after saved payment correction')
            self.assertEqual(original_inverse.reverses_id,self.core.invoice.pk)

    def test_native_runtime_tamper_incomplete_source_and_late_failure_rollback(self):
        with tenant_context(self.f.a):
            with self.role():row=self.pay()
            for table,change in (('purchasing_supplierpayment',"reason=reason||'changed'"),
                ('finance_journalentry',"reference=reference||'changed'"),('finance_journalline','debit=debit+1')):
                with self.subTest(table=table),self.assertRaises(DatabaseError),transaction.atomic(),connection.cursor() as c:
                    c.execute('UPDATE '+table+' SET '+change)
            with self.assertRaises(DatabaseError),transaction.atomic(),connection.cursor() as c:c.execute('TRUNCATE purchasing_supplierpayment')
            before=self.state()
            with patch('purchasing.payments.audit'):
                with self.assertRaisesRegex(IntegrityError,'audit'):self.pay()
            self.assertEqual(before,self.state())
            with patch('purchasing.payments.JournalOperation.objects.create',side_effect=RuntimeError('Synthetic late JE failure')):
                with self.assertRaisesRegex(RuntimeError,'late JE'):self.pay()
            self.assertEqual(before,self.state())
            values=SupplierPayment.objects.filter(pk=row.pk).values().get()
            r=self.core.review(proposed_amount='1.00')
            values.update(id=uuid.uuid4(),operation_key=uuid.uuid4(),reference='INCOMPLETE',normalized_reference='INCOMPLETE',
                amount=Decimal('1.00'),funds_before=r['book_balance'],outstanding_before=r['outstanding'])
            with self.assertRaisesRegex(IntegrityError,'journal missing'),transaction.atomic():
                SupplierPayment.objects.create(**values)
                with connection.cursor() as c:c.execute('SET CONSTRAINTS purchasing_payment_complete IMMEDIATE')
            values['funds_before']=Decimal('0.00')
            with self.assertRaisesRegex(IntegrityError,'stale balances'),transaction.atomic():SupplierPayment.objects.create(**values)
            self.assertEqual(before,self.state())
            # A genuine unrelated bank withdrawal leaves5.44;6 remains within invoice
            # outstanding6.94 but must fail the native funds guard.
            from finance.journals import save_journal_draft,act_on_journal_draft
            saved=save_journal_draft(self.f.owner.pk,branch_id=self.f.branch.pk,entry_date=timezone.localdate(),
                reference='SYNTHETIC-WITHDRAWAL',description='Synthetic unrelated bank movement',
                lines=[dict(account_code=self.core.offset.code,debit='90.00',credit='0'),
                       dict(account_code=self.core.base.bank.code,debit='0',credit='90.00')],
                operation_key=uuid.uuid4(),reason='Synthetic actual balance reduction')
            act_on_journal_draft(self.f.owner.pk,draft_id=saved.draft_id,action='post',expected_version=saved.draft_version,
                operation_key=uuid.uuid4(),reason='Synthetic bank movement posted')
            values.update(amount=Decimal('6.00'),funds_before=Decimal('5.44'))
            before=self.state()
            with self.assertRaisesRegex(IntegrityError,'funds outstanding'),transaction.atomic():SupplierPayment.objects.create(**values)
            self.assertEqual(before,self.state())

    def test_saved_correction_after_blocked_renamed_source_and_statement_totals(self):
        with tenant_context(self.f.a):
            row=self.pay()
            statement=supplier_invoice_statement(self.f.owner.pk,supplier_id=self.p.supplier.pk,branch_id=self.f.branch.pk)
            self.assertEqual((statement['summary']['paid_total'],statement['summary']['outstanding_total']),
                (Decimal('4.56'),Decimal('6.94')))
            from finance.setup_services import change_account
            change_account(self.f.owner.pk,account_id=self.core.base.bank.pk,action='rename',expected_version=1,
                name='Synthetic later bank label',operation_key=uuid.uuid4(),reason='Synthetic source rename')
            self.core.base.save(expected_version=1,state='blocked',account_code=None)
            inverse=self.inverse(row)
            self.assertEqual(inverse.snapshot,row.snapshot)
            for a,b in zip(row.posted_entry.lines.order_by('position'),inverse.posted_entry.lines.order_by('position')):
                self.assertEqual((a.account_id,a.debit,a.credit,a.account_snapshot),(b.account_id,b.credit,b.debit,b.account_snapshot))
            statement=supplier_invoice_statement(self.f.owner.pk,supplier_id=self.p.supplier.pk,branch_id=self.f.branch.pk)
            self.assertEqual((statement['summary']['paid_total'],statement['summary']['outstanding_total']),
                (Decimal('0.00'),Decimal('11.50')))

    def test_independent_same_key_competing_invoice_and_funds_spend(self):
        with tenant_context(self.f.a):
            def parallel(values):
                barrier=Barrier(2)
                def worker(value):
                    close_old_connections()
                    try:
                        with tenant_context(self.f.a):
                            barrier.wait(timeout=30)
                            try:return ('ok',record_supplier_payment(self.f.owner.pk,**value).pk)
                            except ValidationError:return ('conflict',None)
                    finally:connections.close_all()
                with ThreadPoolExecutor(max_workers=2) as pool:return list(pool.map(worker,values))
            a=self.args('5.00');result=parallel([a,a]);self.assertEqual(result[0],result[1])
            a=self.args('6.50');b=self.args('6.50')
            self.assertEqual(sorted(x[0] for x in parallel([a,b])),['conflict','ok'])
            self.assertEqual(paid_amount(self.core.invoice.pk),Decimal('11.50'))
            # Two distinct invoices share the SAME source balance; only one can spend it.
            invoices=[]
            from purchasing.services import save_draft
            from purchasing.posting import post_combined_purchase
            for ref in ('COMPETE-A','COMPETE-B'):
                draft=save_draft(self.f.owner.pk,**self.p.draft_values(reference=ref,lines=[purchase_line(
                    self.f.variant.pk,quantity=1,unit_cost='70.000000',tax_amount='0.00')]))
                invoices.append(post_combined_purchase(self.f.owner.pk,branch_id=self.f.branch.pk,draft_id=draft.draft_id,
                    expected_version=draft.version,operation_key=uuid.uuid4(),reason='Synthetic competing funded invoice'))
            values=[]
            for invoice in invoices:
                r=self.core.review(purchase_id=invoice.pk,proposed_amount='60.00')
                values.append(dict(branch_id=self.f.branch.pk,purchase_id=invoice.pk,source_kind='bank',proposed_amount='60.00',
                    reference='SHARED-'+uuid.uuid4().hex,reason='Synthetic shared balance',expected_source_version=r['configuration_version'],
                    expected_outstanding=format(r['outstanding'],'.2f'),expected_funds=format(r['book_balance'],'.2f'),operation_key=uuid.uuid4()))
            self.assertEqual(sorted(x[0] for x in parallel(values)),['conflict','ok'])

    def test_current_roles_scope_before_replay_and_additive_migration_loss_guard(self):
        with tenant_context(self.f.a):
            args=self.args()
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):record_supplier_payment(self.f.cashier.pk,**args)
            self.assertFalse(any('purchasing_supplierpayment' in q['sql'] for q in queries))
            # Safe upgrade/downgrade preserves genuine original purchase, source setup and funding.
            before=(self.core.invoice.total,JournalEntry.objects.count(),JournalLine.objects.count())
            old=('purchasing','0005_supplier_payment_source');latest=('purchasing','0007_atomic_supplier_payments')
            MigrationExecutor(connection).migrate([old])
            try:
                with connection.cursor() as c:
                    c.execute('SELECT count(*) FROM finance_journalentry');self.assertEqual(c.fetchone()[0],before[1])
            finally:MigrationExecutor(connection).migrate([latest])
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
            args=self.args();row=record_supplier_payment(self.f.cashier.pk,**args)
            self.assertEqual(row.created_by_id,self.f.cashier.pk)
            with self.assertRaisesRegex(RuntimeError,'Retained supplier payments'),transaction.atomic():MigrationExecutor(connection).migrate([old])
            revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):record_supplier_payment(self.f.cashier.pk,**args)
            self.assertFalse(any('purchasing_supplierpayment' in q['sql'] for q in queries))
        with tenant_context(self.f.b),self.assertRaises(PermissionDenied):record_supplier_payment(self.f.owner.pk,**args)
