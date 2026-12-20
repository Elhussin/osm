import uuid
from decimal import Decimal
from decimal import localcontext
from unittest.mock import patch

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction, IntegrityError
from django.db import connections, close_old_connections
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from datetime import timedelta
from django.test import TransactionTestCase, override_settings, Client
from django.urls import reverse
from django_tenants.utils import tenant_context

from access.models import AuditEvent
from inventory.models import StockBalance, CostPool, StockMovement, CostValueEvent
from finance.models import JournalEntry, JournalCounter, JournalOperation
from django.utils import timezone
from finance import journals
from inventory.cost_book import epoch_detail
from purchasing.services import save_draft
from purchasing.posting import post_combined_purchase
from purchasing.payments import reverse_supplier_payment
from access.services import assign_role, revoke_branch_access
from finance.setup_services import change_period
from django.db.migrations.executor import MigrationExecutor
from inventory.valued_adapters import reserve_valued_stock, release_valued_stock, issue_valued_stock
from purchasing.models import PurchaseReturn, PurchaseInvoice
from purchasing.returns import record_purchase_return, return_detail, settlement
from purchasing.posting import reverse_combined_purchase
from . import test_payments as payment_fixtures
from .test_posting import purchase_line


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PurchaseReturnTests(TransactionTestCase):
    def setUp(self):
        self.core = payment_fixtures.SupplierPaymentTests(); self.core.client = self.client
        self.addCleanup(self.core.doCleanups); self.core.setUp()
        self.f = self.core.f; self.invoice = self.core.core.invoice
        self.p = self.core.p
        with tenant_context(self.f.a): self.line = self.invoice.lines.get()

    def tearDown(self):
        connection.set_schema_to_public(); super().tearDown()

    def args(self, **changes):
        return dict(branch_id=self.f.branch.pk, line_id=self.line.pk, quantity=1,
            reference='RETURN-'+uuid.uuid4().hex[:12], reason='Synthetic original supplier return',
            operation_key=uuid.uuid4()) | changes

    def record(self, **changes):
        return record_purchase_return(self.f.owner.pk, **self.args(**changes))

    def effects(self):
        return (list(PurchaseReturn.objects.order_by('pk').values()), list(StockBalance.objects.order_by('pk').values()),
            list(CostPool.objects.order_by('pk').values()), StockMovement.objects.count(), CostValueEvent.objects.count(),
            JournalEntry.objects.count(), AuditEvent.objects.count(),
            list(JournalCounter.objects.order_by('pk').values()), list(JournalOperation.objects.order_by('pk').values()))

    def test_paid_credit_real_stock_cost_ledger_and_saved_correction(self):
        with tenant_context(self.f.a):
            self.core.pay()
            before = self.effects()
            args = self.args()
            row = record_purchase_return(self.f.owner.pk, **args)
            self.assertEqual(row.total, Decimal('11.50'))
            self.assertEqual(row.acquisition, self.line.acquisition)
            self.assertEqual(settlement(self.invoice), dict(paid=Decimal('4.56'), returned=Decimal('11.50'), refunded=Decimal('0.00'),
                outstanding=Decimal('0.00'), supplier_receivable=Decimal('4.56')))
            balance = StockBalance.objects.get(branch=self.f.branch, variant=self.line.variant)
            pool = CostPool.objects.get(pk=row.value_line.pool_id)
            self.assertEqual((pool.quantity,pool.value), (balance.on_hand, Decimal(row.snapshot['pool']['value'])-row.acquisition))
            self.assertEqual(row.posted_entry.total_debit, row.total)
            self.assertEqual(record_purchase_return(self.f.owner.pk, **args).pk, row.pk)
            with self.assertRaises(ValidationError): self.core.pay('0.01')
            with self.assertRaises(ValidationError): self.record()
            with self.assertRaises(ValidationError):
                reverse_combined_purchase(self.f.owner.pk, branch_id=self.f.branch.pk, purchase_id=self.invoice.pk,
                    operation_key=uuid.uuid4(), reason='Synthetic forbidden full invoice correction')
            correction = self.record(correction_id=row.pk)
            self.assertEqual(correction.posted_entry.reverses_id, row.posted_entry.pk)
            self.assertEqual(settlement(self.invoice)['outstanding'], Decimal('6.94'))
            self.assertEqual(settlement(self.invoice)['supplier_receivable'], Decimal('0.00'))
            balance.refresh_from_db(); pool.refresh_from_db()
            self.assertEqual((balance.on_hand,pool.quantity,pool.value),
                (row.snapshot['stock']['on_hand'],row.snapshot['pool']['quantity'],Decimal(row.snapshot['pool']['value'])))
            self.assertEqual(return_detail(self.f.owner.pk, branch_id=self.f.branch.pk, return_id=row.pk)['corrected'].pk, correction.pk)
            self.assertEqual(len(before[0]), 0)

    def post(self, lines):
        draft=save_draft(self.f.owner.pk, **self.p.draft_values(lines=lines, reference='RETURN-SOURCE-'+uuid.uuid4().hex[:8]))
        return post_combined_purchase(self.f.owner.pk, branch_id=self.f.branch.pk, draft_id=draft.draft_id,
            expected_version=draft.version, operation_key=uuid.uuid4(), reason='Synthetic return source')

    def test_partial_tracked_cumulative_rounding_lifo_and_current_book(self):
        with tenant_context(self.f.a):
            source=self.post([purchase_line(self.p.cl_variant.pk, unit='box', quantity=3, unit_cost='1.000000',
                discount='0.02', tax_amount='0.45', vat_basis='recoverable', lot_code='RETURN-LOT',
                expires_on=(timezone.localdate()+timedelta(days=1)).isoformat())])
            line=source.lines.get();position=line.position
            first=self.record(line_id=line.pk);second=self.record(line_id=line.pk)
            self.assertEqual((first.subtotal,second.subtotal),(Decimal('0.99'),Decimal('1.00')))
            self.assertEqual(first.movement.position_id,position.pk)
            self.assertEqual(first.recoverable_vat,Decimal('0.15'))
            with self.assertRaises(ValidationError): self.record(line_id=line.pk, correction_id=first.pk)
            third=self.record(line_id=line.pk)
            self.assertEqual(first.total+second.total+third.total,source.total)
            position.refresh_from_db();self.assertEqual(position.on_hand,0)
            self.record(line_id=line.pk, correction_id=third.pk)
            self.record(line_id=line.pk, correction_id=second.pk)
            self.record(line_id=line.pk, correction_id=first.pk)
            position.refresh_from_db();self.assertEqual(position.on_hand,3)
            # Retained book reader must account for the new typed value family.
            detail=epoch_detail(self.f.owner.pk,branch_id=self.f.branch.pk,epoch_id=self.p.epoch.pk)
            self.assertTrue(detail['source_match']);self.assertTrue(detail['pool_match']);self.assertTrue(detail['ledger_match'])
            with connection.cursor() as cursor:
                cursor.execute('SELECT inventory_assert_current_book(%s,NULL,NULL)',[self.p.epoch.pk])

    def test_native_incomplete_generic_inverse_runtime_and_payment_correction(self):
        with tenant_context(self.f.a):
            payment=self.core.pay()
            with self.core.role(): row=self.record()
            entry=row.posted_entry
            with self.assertRaisesRegex(IntegrityError,'saved purchase return correction'),transaction.atomic():
                journals._publish(self.f.owner.pk,branch_id=self.f.branch.pk,period=entry.period,entry_date=entry.entry_date,
                    reference='FORGED-RETURN-INVERSE',description='Synthetic denied generic inverse',
                    debit=row.total,credit=row.total,reverses=entry,rows=[dict(account_id=l.account_id,
                        debit=l.credit,credit=l.debit,description='Synthetic generic inverse',account_snapshot=l.account_snapshot)
                        for l in entry.lines.order_by('position')])
                journals._check_balance()
            # Correcting a payment after a return consumes its retained credit,
            # without creating a second return or a fictitious supplier refund.
            reverse_supplier_payment(self.f.owner.pk,branch_id=self.f.branch.pk,payment_id=payment.pk,
                reference='PAYMENT-CANCEL-AFTER-RETURN',reason='Synthetic disbursement correction',operation_key=uuid.uuid4())
            self.assertEqual(settlement(self.invoice)['supplier_receivable'],0)
            self.record(correction_id=row.pk)
            before=self.effects()
            with self.assertRaisesRegex(IntegrityError,'complete typed stock'),transaction.atomic():
                values={f.name:getattr(row,f.name) for f in row._meta.fields
                    if f.name not in ('id','created_at','operation_key','reference','normalized_reference')}
                PurchaseReturn.objects.create(**values,operation_key=uuid.uuid4(),reference='INCOMPLETE',normalized_reference='INCOMPLETE')
                with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS purchasing_return_complete IMMEDIATE')
            self.assertEqual(before,self.effects())

    def test_concurrent_quantity_and_same_key_replay(self):
        args=self.args();barrier=Barrier(2)
        def worker(values):
            close_old_connections()
            try:
                with tenant_context(self.f.a):
                    barrier.wait(timeout=30)
                    try:return str(record_purchase_return(self.f.owner.pk,**values).pk)
                    except ValidationError:return 'denied'
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=list(pool.map(worker,[args,args]))
        self.assertEqual(outcomes[0],outcomes[1]);self.assertNotEqual(outcomes[0],'denied')
        with tenant_context(self.f.a):
            self.assertEqual(PurchaseReturn.objects.count(),1)
            self.record(correction_id=outcomes[0])
        barrier=Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=list(pool.map(worker,[self.args(),self.args()]))
        self.assertEqual(outcomes.count('denied'),1)

    def test_permission_native_immutability_and_atomic_failure(self):
        with tenant_context(self.f.a):
            before = self.effects()
            with self.assertRaises(PermissionDenied):
                record_purchase_return(self.f.cashier.pk, **self.args())
            with patch('purchasing.returns.audit', side_effect=RuntimeError('Synthetic audit interruption')):
                with self.assertRaises(RuntimeError): self.record()
            self.assertEqual(before, self.effects())
            with self.assertRaises(IntegrityError), transaction.atomic():
                row = self.record()
                with connection.cursor() as c:
                    c.execute('UPDATE purchasing_purchasereturn SET total=total+1 WHERE id=%s',[row.pk])
            self.assertEqual(before, self.effects())
        with tenant_context(self.f.b),self.assertRaises(PermissionDenied):
            record_purchase_return(self.f.owner.pk,**self.args())

    def test_http_csrf_signed_confirmation_staleness_escaping_and_correction(self):
        self.f.login()
        client=Client(enforce_csrf_checks=True);client.cookies=self.f.client.cookies.copy()
        entry=reverse('purchase-return-prepare',args=[self.f.branch.pk,self.line.pk])
        confirm=reverse('purchase-return-confirm',args=[self.f.branch.pk,self.line.pk])
        response=client.get(entry,HTTP_HOST='a.r05.test');self.assertEqual(response.status_code,200)
        csrf=client.cookies['csrftoken'].value
        response=client.post(entry,dict(quantity=1,reference='<b>RETURN</b>',reason='Synthetic HTTP return',csrfmiddlewaretoken=csrf),HTTP_HOST='a.r05.test')
        self.assertEqual(response.status_code,200);token=response.context['confirmation'].initial['token']
        body=dict(token=token,confirmed='on',csrfmiddlewaretoken=csrf)
        self.assertEqual(client.post(confirm,dict(token=token,confirmed='on'),HTTP_HOST='a.r05.test').status_code,403)
        self.assertEqual(client.post(confirm,body|{'token':token+'x'},HTTP_HOST='a.r05.test').status_code,422)
        with tenant_context(self.f.a): self.core.pay()
        self.assertEqual(client.post(confirm,body,HTTP_HOST='a.r05.test').status_code,422)
        response=client.post(entry,dict(quantity=1,reference='<b>RETURN</b>',reason='Synthetic HTTP return',csrfmiddlewaretoken=csrf),HTTP_HOST='a.r05.test')
        token=response.context['confirmation'].initial['token']
        response=client.post(confirm,body|{'token':token},HTTP_HOST='a.r05.test');self.assertEqual(response.status_code,302)
        receipt=client.get(response.url,HTTP_HOST='a.r05.test');self.assertContains(receipt,'&lt;b&gt;RETURN&lt;/b&gt;')
        self.assertContains(receipt,'4.56');self.assertContains(receipt,'الرصيد المستحق على المورد')
        with tenant_context(self.f.a): row=PurchaseReturn.objects.get(reverses__isnull=True)
        url=reverse('purchase-return-correct',args=[self.f.branch.pk,row.pk])
        self.assertEqual(client.get(url,HTTP_HOST='a.r05.test').status_code,405)
        response=client.post(url,dict(reference='HTTP-RETURN-CORRECTION',reason='Synthetic HTTP inverse',operation_key=uuid.uuid4(),
            confirmed='on',csrfmiddlewaretoken=csrf),HTTP_HOST='a.r05.test');self.assertEqual(response.status_code,302)

    def test_mixed_invoice_sparse_tax_zero_serial_and_native_audit_completion(self):
        with tenant_context(self.f.a):
            source=self.post([
                purchase_line(self.f.variant.pk,quantity=1),
                purchase_line(self.p.cl_variant.pk,unit='box',quantity=2,unit_cost='0.010000',discount='0.01',
                    tax_amount='0.02',vat_basis='recoverable',lot_code='TINY-RETURN-LOT',
                    expires_on=(timezone.localdate()+timedelta(days=1)).isoformat()),
                purchase_line(self.p.dev_variant.pk,quantity=1,unit_cost='0.000000',tax_amount='0.00',
                    zero_reason='Synthetic explicitly free serial',serial='RETURN-FREE-SERIAL'),
            ])
            plain,contact,serial=list(source.lines.order_by('line_number'))
            row=self.record(line_id=plain.pk);self.assertEqual(row.posted_entry.lines.count(),2)
            self.record(line_id=plain.pk,correction_id=row.pk)
            first=self.record(line_id=contact.pk);second=self.record(line_id=contact.pk)
            self.assertEqual((second.acquisition,second.recoverable_vat,second.total),(0,Decimal('0.01'),Decimal('0.01')))
            self.assertEqual(second.posted_entry.lines.count(),2)
            self.record(line_id=contact.pk,correction_id=second.pk);self.record(line_id=contact.pk,correction_id=first.pk)
            count=JournalEntry.objects.count();free=self.record(line_id=serial.pk)
            self.assertEqual(free.total,0);self.assertEqual(JournalEntry.objects.count(),count)
            self.assertEqual(free.movement.position_id,serial.position_id)
            self.record(line_id=serial.pk,correction_id=free.pk);self.assertEqual(JournalEntry.objects.count(),count)
            self.core.pay();credit=self.record()
            with localcontext() as context:
                context.prec=2;self.assertEqual(settlement(self.invoice)['supplier_receivable'],Decimal('4.56'))
            self.record(correction_id=credit.pk)
            before=self.effects()
            with patch('purchasing.returns.audit',return_value=None):
                with self.assertRaisesRegex(IntegrityError,'return audit required'):self.record()
            self.assertEqual(before,self.effects())

    def test_original_acquisition_unavailable_after_real_weighted_average_issue(self):
        with tenant_context(self.f.a):
            row=self.record();self.record(correction_id=row.pk)
            source=self.post([purchase_line(self.f.variant.pk,quantity=1,unit_cost='100.000000',tax_amount='0.00')])
            line=source.lines.get()
            balance=StockBalance.objects.get(branch=self.f.branch,variant=line.variant)
            quantity=balance.available-1
            self.assertGreater(quantity,0)
            hold=reserve_valued_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=line.variant_id,
                quantity=quantity,operation_key=uuid.uuid4(),reason='Synthetic reserve before weighted-average issue')
            issue_valued_stock(self.f.owner.pk,branch_id=self.f.branch.pk,reservation_id=hold.reservation_id,
                quantity=quantity,expected_version=hold.version,operation_key=uuid.uuid4(),reason='Synthetic actual valued issue')
            balance.refresh_from_db();pool=CostPool.objects.get(epoch=self.p.epoch,variant=line.variant)
            self.assertEqual(balance.available,1);self.assertLess(pool.value,line.acquisition)
            before=self.effects()
            with self.assertRaisesRegex(IntegrityError,'acquisition unavailable'):
                self.record(line_id=line.pk)
            self.assertEqual(before,self.effects())

    def test_additive_migration_refused_loss_dual_authority_revocation_and_closed_period(self):
        with tenant_context(self.f.a):
            before=self.effects()
            executor=MigrationExecutor(connection)
            executor.migrate([('purchasing','0007_atomic_supplier_payments'),('finance','0022_supplier_settlement'),('inventory','0033_closed_book_segment_storage')])
            executor=MigrationExecutor(connection);executor.migrate(executor.loader.graph.leaf_nodes())
            self.assertEqual(before,self.effects())
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
            with self.assertRaises(PermissionDenied):record_purchase_return(self.f.cashier.pk,**self.args())
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='catalog_reader')
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='inventory_clerk',branch_id=self.f.branch.pk)
            args=self.args();row=record_purchase_return(self.f.cashier.pk,**args)
            before=self.effects()
            with self.assertRaisesRegex(RuntimeError,'Retained purchase returns'):
                MigrationExecutor(connection).migrate([('purchasing','0008_purchase_returns')])
            self.assertEqual(before,self.effects())
            revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
            with self.assertRaises(PermissionDenied):record_purchase_return(self.f.cashier.pk,**args)
            self.record(correction_id=row.pk)
            change_period(self.f.owner.pk,period_id=self.f.period.pk,action='close',expected_version=1,
                operation_key=uuid.uuid4(),reason='Synthetic closed return period')
            before=self.effects()
            with self.assertRaises(ValidationError):self.record()
            self.assertEqual(before,self.effects())

    def test_full_paid_credit_no_bank_receipt_reserved_denial_and_native_invoice_fence(self):
        with tenant_context(self.f.a):
            balance=StockBalance.objects.get(branch=self.f.branch,variant=self.line.variant)
            hold=reserve_valued_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.line.variant_id,
                quantity=balance.available,operation_key=uuid.uuid4(),reason='Synthetic reserve available return stock')
            before=self.effects()
            with self.assertRaises(ValidationError):self.record()
            self.assertEqual(before,self.effects())
            release_valued_stock(self.f.owner.pk,reservation_id=hold.reservation_id,quantity=balance.available,
                expected_version=hold.version,operation_key=uuid.uuid4(),reason='Synthetic release return stock')
            payment=self.core.pay('11.50')
            def funds():
                with connection.cursor() as cursor:
                    cursor.execute('SELECT purchasing_payment_funds(%s,%s,%s)',
                        [self.f.branch.pk,payment.source_account_id,timezone.localdate()])
                    return cursor.fetchone()[0]
            before_funds=funds();row=self.record()
            self.assertEqual(funds(),before_funds)
            with localcontext() as context:
                context.prec=2
                self.assertEqual(settlement(self.invoice)['supplier_receivable'],Decimal('11.50'))
                self.assertEqual(settlement(self.invoice)['outstanding'],0)
            reverse_supplier_payment(self.f.owner.pk,branch_id=self.f.branch.pk,payment_id=payment.pk,
                reference='FULL-PAYMENT-CORRECTION',reason='Synthetic cancel actual disbursement',operation_key=uuid.uuid4())
            before=self.effects()
            with self.assertRaisesRegex(IntegrityError,'correct effective returns'),transaction.atomic():
                values={f.name:getattr(self.invoice,f.name) for f in self.invoice._meta.fields
                    if f.name not in ('id','created_at','operation_key','reference','normalized_reference','reverses')}
                PurchaseInvoice.objects.create(**values,reverses=self.invoice,operation_key=uuid.uuid4(),
                    reference='REV-'+self.invoice.reference,normalized_reference='REV-'+self.invoice.normalized_reference)
            self.assertEqual(before,self.effects())
            self.record(correction_id=row.pk)
            before=self.effects()
            with patch('purchasing.returns.audit',return_value=None):
                with self.assertRaisesRegex(IntegrityError,'return audit required'):self.record()
            self.assertEqual(before,self.effects())
