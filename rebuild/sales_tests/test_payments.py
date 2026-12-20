from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch
import uuid
from psycopg import sql
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, connections, transaction, IntegrityError, ProgrammingError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.models import AuditEvent
from access.services import assign_role, revoke_branch_access
from directory.db_roles import grant_tenant_runtime
from finance.journals import reverse_journal
from finance.models import JournalEntry, JournalLine, JournalCounter
from finance.setup_services import change_period
from inventory.models import StockMovement
from sales.models import CashPayment, CashPaymentReversal, Invoice
from sales.payments import collect_cash, reverse_cash, outstanding, payments_for
from sales.shifts import expected_cash, act_on_shift, open_shift
from . import test_invoices as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CashPaymentTests(TransactionTestCase):
    def setUp(self):
        self.f = fixtures.InvoiceCoreTests()
        self.f.client = self.client
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()
        with tenant_context(self.f.a):
            # Only the existing closed fiscal boundary is isolated for internal
            # accounting fixtures; payment logic/SQL/accounting are not mocked.
            self.invoice = self.f.issue_core()

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def collect(self, actor=None, **changes):
        values = dict(invoice_id=self.invoice.pk, shift_id=self.f.shift.pk, value='30.00',
                      operation_key=uuid.uuid4(), reason='Synthetic cash collection')
        return collect_cash(actor or self.f.cashier.pk, **(values | changes))

    def manager(self):
        assign_role(self.f.owner.pk, user_id=self.f.cashier.pk, role_code='branch_manager', branch_id=self.f.branch.pk)

    def refund(self, payment, **changes):
        return reverse_cash(self.f.cashier.pk, **(dict(payment_id=payment.pk, shift_id=self.f.shift.pk,
            operation_key=uuid.uuid4(), reason='Synthetic cash reversal') | changes))

    def shift_action(self, action, cash=None, **extra):
        self.f.shift.refresh_from_db()
        return act_on_shift(self.f.cashier.pk, shift_id=self.f.shift.pk, action=action,
            expected_version=self.f.shift.version, operation_key=uuid.uuid4(), reason='Synthetic shift action',
            **(dict(counted_cash=cash) if cash is not None else {}), **extra)

    def test_partial_full_collection_posting_and_no_fiscal_stock_side_effect(self):
        with tenant_context(self.f.a):
            stock = StockMovement.objects.count()
            first = self.collect(); second = self.collect(value='85')
            self.assertEqual(outstanding(self.invoice), 0)
            self.assertEqual(expected_cash(self.f.shift), Decimal('215'))
            self.assertEqual(Invoice.objects.count(), 1)
            self.assertEqual(StockMovement.objects.count(), stock)
            for payment in (first, second):
                entry = payment.posted_entry
                self.assertEqual(entry.payment_id, payment.pk)
                self.assertIsNone(entry.invoice_id)
                self.assertEqual(entry.total_debit, payment.amount)
                self.assertEqual(list(entry.lines.order_by('position').values_list('account_id','debit','credit')),
                    [(payment.cash_account_id,payment.amount,Decimal('0')), (payment.receivable_account_id,Decimal('0'),payment.amount)])
            with self.assertRaises(ValidationError): self.collect(value='0.01')

    def test_replay_conflicts_and_closed_shift_replay_remain_authorized(self):
        with tenant_context(self.f.a):
            key = uuid.uuid4(); payment = self.collect(operation_key=key)
            self.shift_action('submit_count', '130')
            self.assertEqual(self.collect(operation_key=key).pk, payment.pk)
            with self.assertRaises(ValidationError): self.collect(operation_key=key, value='31')
            with self.assertRaises(ValidationError): self.collect()
            revoke_branch_access(self.f.owner.pk, user_id=self.f.cashier.pk, branch_id=self.f.branch.pk)
            with self.assertRaises(PermissionDenied): self.collect(operation_key=key)
            with self.assertRaises(PermissionDenied): payments_for(self.f.cashier.pk)

    def test_invalid_amount_closed_period_and_pending_handover(self):
        with tenant_context(self.f.a):
            for value in ('0','-1','116','1.001',1.5,True,'NaN'):
                with self.subTest(value=value), self.assertRaises(ValidationError): self.collect(value=value)
            self.shift_action('request_handover','100',recipient_username=self.f.owner.username)
            with self.assertRaises(ValidationError): self.collect()
            self.shift_action('cancel_handover')
            change_period(self.f.owner.pk, period_id=self.f.period.pk, action='close', expected_version=self.f.period.version,
                          operation_key=uuid.uuid4(), reason='Synthetic closed period')
            with self.assertRaises(ValidationError): self.collect()
            self.assertFalse(CashPayment.objects.exists())

    def test_refund_is_full_immutable_accounting_reversal_and_requires_permission(self):
        with tenant_context(self.f.a):
            payment = self.collect()
            with self.assertRaises(PermissionDenied): self.refund(payment)
            self.manager(); key = uuid.uuid4(); refund = self.refund(payment,operation_key=key)
            self.assertEqual(self.refund(payment,operation_key=key).pk, refund.pk)
            self.assertEqual(outstanding(self.invoice), self.invoice.payable)
            self.assertEqual(expected_cash(self.f.shift), Decimal('100'))
            self.assertEqual(refund.entry.reverses_id, payment.posted_entry.pk)
            with self.assertRaises(ValidationError): self.refund(payment)
            with self.assertRaises(ValidationError):
                reverse_journal(self.f.owner.pk, entry_id=payment.posted_entry.pk, entry_date=timezone.localdate(), operation_key=uuid.uuid4(), reason='Forbidden generic reversal')
            self.collect(value='115')
            self.assertEqual(outstanding(self.invoice), 0)

    def test_refund_in_new_shift_preserves_original_close_and_cash_floor(self):
        with tenant_context(self.f.a):
            payment = self.collect(); self.manager(); self.shift_action('submit_count','130')
            original = self.f.shift
            new = open_shift(self.f.cashier.pk, register_id=original.register_id, opening_cash='10', operation_key=uuid.uuid4(), reason='Synthetic next shift').shift
            with self.assertRaises(ValidationError): self.refund(payment, shift_id=new.pk)
            self.f.shift = new; self.shift_action('submit_count','10')
            new = open_shift(self.f.cashier.pk, register_id=original.register_id, opening_cash='100', operation_key=uuid.uuid4(), reason='Synthetic refund shift').shift
            self.refund(payment, shift_id=new.pk)
            self.assertEqual(expected_cash(new), Decimal('70'))
            original.refresh_from_db()
            self.assertEqual((original.expected_cash, original.counted_cash), (Decimal('130'),Decimal('130')))

    def test_audit_and_line_failure_rollback_records_cash_and_counter(self):
        with tenant_context(self.f.a):
            baseline = (JournalEntry.objects.count(),JournalCounter.objects.get().next_number,AuditEvent.objects.count())
            for target in ('sales.payments.audit','finance.journals.JournalLine.objects.bulk_create'):
                with patch(target, side_effect=RuntimeError('Synthetic rollback')):
                    with self.assertRaises(RuntimeError): self.collect()
                self.assertFalse(CashPayment.objects.exists())
                self.assertEqual((JournalEntry.objects.count(),JournalCounter.objects.get().next_number,AuditEvent.objects.count()), baseline)
                self.assertEqual(expected_cash(self.f.shift), Decimal('100'))
            payment = self.collect(); self.manager()
            count = JournalEntry.objects.count()
            with patch('sales.payments.audit',side_effect=RuntimeError('Synthetic refund rollback')):
                with self.assertRaises(RuntimeError): self.refund(payment)
            self.assertFalse(CashPaymentReversal.objects.exists())
            self.assertEqual(JournalEntry.objects.count(),count)
            self.assertEqual(expected_cash(self.f.shift),Decimal('130'))

    def test_concurrent_same_key_and_competing_payments_never_overcollect(self):
        def parallel(keys, value):
            barrier = Barrier(2)
            def work(key):
                connections.close_all()
                try:
                    with tenant_context(self.f.a):
                        barrier.wait(timeout=20)
                        try: return self.collect(operation_key=key,value=value).pk
                        except ValidationError: return None
                finally: connections.close_all()
            with ThreadPoolExecutor(max_workers=2) as pool: return list(pool.map(work,keys))
        key=uuid.uuid4(); values=parallel([key,key],'30')
        self.assertIsNotNone(values[0]); self.assertEqual(values[0],values[1])
        values=parallel([uuid.uuid4(),uuid.uuid4()],'60')
        self.assertEqual(sum(value is not None for value in values),1)
        with tenant_context(self.f.a):
            self.assertEqual(CashPayment.objects.count(),2)
            self.assertEqual(outstanding(self.invoice),Decimal('25'))

    def test_tenant_unknown_id_superuser_and_paid_invoice_reversal(self):
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied): self.collect()
        with tenant_context(self.f.a):
            with self.assertRaises(PermissionDenied): self.collect(invoice_id=uuid.uuid4())
            self.f.cashier.is_superuser=True; self.f.cashier.save(update_fields=['is_superuser'])
            payment=self.collect()
            with self.assertRaises(PermissionDenied): self.refund(payment)
            with self.assertRaises(IntegrityError): self.f.reverse_core(self.invoice)
            self.manager(); self.refund(payment)
            self.f.reverse_core(self.invoice)
            with self.assertRaises(ValidationError): self.collect()

    def test_concurrent_refund_creates_one_reversal_and_one_cash_reduction(self):
        with tenant_context(self.f.a):
            payment=self.collect(); self.manager()
        barrier=Barrier(2)
        def work(key):
            connections.close_all()
            try:
                with tenant_context(self.f.a):
                    barrier.wait(timeout=20)
                    try: return self.refund(payment,operation_key=key).pk
                    except ValidationError: return None
            finally: connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            values=list(pool.map(work,[uuid.uuid4(),uuid.uuid4()]))
        self.assertEqual(sum(value is not None for value in values),1)
        with tenant_context(self.f.a):
            self.assertEqual(CashPaymentReversal.objects.count(),1)
            self.assertEqual(expected_cash(self.f.shift),Decimal('100'))

    def test_child_key_nil_key_and_shift_capacity_reject_without_collection(self):
        with tenant_context(self.f.a):
            key=uuid.uuid4()
            self.f.manual_draft(operation_key=uuid.uuid5(key,'cash-payment-journal'))
            with self.assertRaises(ValidationError): self.collect(operation_key=key)
            with self.assertRaises(ValidationError): self.collect(operation_key=uuid.UUID(int=0))
            self.shift_action('submit_count','100')
            self.f.shift=open_shift(self.f.cashier.pk,register_id=self.f.shift.register_id,opening_cash='9999999999999999.99',
                operation_key=uuid.uuid4(),reason='Synthetic capacity boundary').shift
            with self.assertRaises(ValidationError): self.collect(value='0.01')
            self.assertFalse(CashPayment.objects.exists())

    def test_sql_immutability_orphan_and_overpayment_guards(self):
        with tenant_context(self.f.a):
            payment=self.collect()
            values=dict(invoice=self.invoice,shift=self.f.shift,amount=Decimal('1'),received_on=payment.received_on,
                period=payment.period,cash_account=payment.cash_account,receivable_account=payment.receivable_account,
                operation_key=uuid.uuid4(),payload_digest='a'*64,reason='Synthetic orphan',created_by_id=self.f.cashier.pk)
            with self.assertRaises(IntegrityError),transaction.atomic():
                CashPayment.objects.create(**values)
                with connection.cursor() as cursor: cursor.execute('SET CONSTRAINTS sales_cash_payment_complete IMMEDIATE')
            with self.assertRaises(IntegrityError),transaction.atomic(): CashPayment.objects.create(**(values|dict(amount=Decimal('100'))))
            with self.assertRaises(IntegrityError),transaction.atomic(): CashPayment.objects.filter(pk=payment.pk).update(amount='31')
            with self.assertRaises(IntegrityError),transaction.atomic(): payment.delete()
            with self.assertRaises(IntegrityError),transaction.atomic():
                JournalLine.objects.filter(entry=payment.posted_entry, account=payment.cash_account).update(account=payment.receivable_account)
            self.manager(); refund=self.refund(payment)
            with self.assertRaises(IntegrityError),transaction.atomic():
                JournalLine.objects.filter(entry=refund.entry, account=payment.cash_account).update(account=payment.receivable_account)

    def test_runtime_grants_and_additive_migration_preserve_invoice(self):
        with tenant_context(self.f.a):
            baseline=(self.invoice.snapshot_digest,JournalEntry.objects.count())
            leaves=MigrationExecutor(connection).loader.graph.leaf_nodes()
            try: MigrationExecutor(connection).migrate([('sales','0031_archive_head_lock_correction'),('finance','0008_invoice_document_guard')])
            finally: MigrationExecutor(connection).migrate(leaves)
            self.invoice.refresh_from_db()
            self.assertEqual((self.invoice.snapshot_digest,JournalEntry.objects.count()),baseline)
            self.manager(); role='cash_test_'+uuid.uuid4().hex[:16]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                grant_tenant_runtime(cursor,self.f.a.schema_name,role)
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    payment=self.collect(); self.refund(payment)
                for statement in ('UPDATE sales_cashpayment SET amount=amount WHERE false','DELETE FROM sales_cashpayment WHERE false',
                                  'UPDATE sales_cashpaymentreversal SET reason=reason WHERE false','DELETE FROM sales_cashpaymentreversal WHERE false'):
                    with self.assertRaises(ProgrammingError),transaction.atomic(),connection.cursor() as cursor:
                        cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                        cursor.execute(statement)
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('public.sales_cashpayment')")
                self.assertIsNone(cursor.fetchone()[0])

    def test_ledger_http_hides_generic_reverse_and_rejects_forged_cash_reverse(self):
        with tenant_context(self.f.a):
            payment=self.collect(); entry_id=payment.posted_entry.pk
        self.assertNotContains(self.f.get(f'/finance/entries/{entry_id}/'),'اعتماد العكس',status_code=200)
        self.assertEqual(self.f.post(f'/finance/entries/{entry_id}/reverse/').status_code,403)
        self.f.login('cashier')
        self.assertEqual(self.f.get(f'/finance/entries/{entry_id}/').status_code,403)
        with tenant_context(self.f.a):
            self.assertFalse(CashPaymentReversal.objects.exists())
            self.assertEqual(expected_cash(self.f.shift),Decimal('130'))

    def test_closed_refund_period_rejected_by_service_and_direct_sql(self):
        from finance import journals
        with tenant_context(self.f.a):
            payment=self.collect(); self.manager()
            change_period(self.f.owner.pk,period_id=self.f.period.pk,action='close',expected_version=self.f.period.version,
                operation_key=uuid.uuid4(),reason='Synthetic refund period close')
            with self.assertRaises(ValidationError): self.refund(payment)
            rows=[dict(account_id=row.account_id,debit=row.credit,credit=row.debit,description=row.description,
                       account_snapshot=row.account_snapshot) for row in payment.posted_entry.lines.order_by('position')]
            with self.assertRaisesMessage(IntegrityError,'Cash refund needs an open posting period'),transaction.atomic():
                entry=journals._publish(self.f.cashier.pk,branch_id=self.f.branch.pk,period=self.f.period,
                    entry_date=payment.received_on,reference='Synthetic direct SQL',description='Synthetic closed-period attempt',
                    debit=payment.amount,credit=payment.amount,rows=rows,reverses=payment.posted_entry)
                CashPaymentReversal.objects.create(payment=payment,shift=self.f.shift,entry=entry,
                    operation_key=uuid.uuid4(),payload_digest='a'*64,reason='Synthetic closed period',created_by_id=self.f.cashier.pk)
            self.assertFalse(CashPaymentReversal.objects.exists())
            self.assertEqual(expected_cash(self.f.shift),Decimal('130'))
