import uuid
from decimal import Decimal
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,transaction,IntegrityError,connections,close_old_connections
from django.db.models import Sum
from django.test import TransactionTestCase, override_settings,Client
from django.urls import reverse
from django.utils import timezone
from django.db.migrations.executor import MigrationExecutor
from django_tenants.utils import tenant_context
from access.services import assign_role,revoke_branch_access,audit
from finance import journals
from finance.models import JournalEntry,JournalLine,JournalOperation
from finance.setup_services import change_period
from purchasing.payment_sources import revise_payment_source
from purchasing.payments import reverse_supplier_payment,_request
from purchasing.payment_review import review_supplier_payment
from purchasing.posting import reverse_combined_purchase
from inventory.models import CostPool
from inventory.cost_book import epoch_detail
from purchasing.refunds import review_supplier_refund,record_supplier_refund,reverse_supplier_refund
from purchasing.returns import settlement
from purchasing.models import SupplierPayment
from . import test_returns as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SupplierRefundTests(TransactionTestCase):
    def setUp(self):
        self.base=fixtures.PurchaseReturnTests();self.base.client=self.client
        self.addCleanup(self.base.doCleanups);self.base.setUp()
        self.f=self.base.f;self.invoice=self.base.invoice
        with tenant_context(self.f.a):
            if self._testMethodName!='test_historical_payment_preservation_role_revocation_and_closed_period':
                self.payment=self.base.core.pay('11.50');self.purchase_return=self.base.record()

    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    def args(self,value='4.56',kind='bank',**changes):
        r=review_supplier_refund(self.f.owner.pk,branch_id=self.f.branch.pk,purchase_id=self.invoice.pk,
            source_kind=kind,proposed_amount=value)
        return dict(branch_id=self.f.branch.pk,purchase_id=self.invoice.pk,source_kind=kind,proposed_amount=value,
            reference='REFUND-'+uuid.uuid4().hex[:10],reason='Synthetic actual supplier refund',
            expected_source_version=r['source']['version'],expected_credit=format(r['position']['supplier_receivable'],'.2f'),
            expected_funds=format(r['funds'],'.2f'),operation_key=uuid.uuid4())|changes

    def record(self,value='4.56',kind='bank',**changes):
        return record_supplier_refund(self.f.owner.pk,**self.args(value,kind,**changes))

    def correct(self,row,**changes):
        return reverse_supplier_refund(self.f.owner.pk,**(dict(branch_id=self.f.branch.pk,refund_id=row.pk,
            reference='REFUND-CORRECT-'+uuid.uuid4().hex[:8],reason='Synthetic saved receipt correction',operation_key=uuid.uuid4())|changes))

    def effects(self):
        return self.base.effects(),list(SupplierPayment.objects.order_by('pk').values()),list(JournalLine.objects.order_by('pk').values())

    def test_actual_partial_full_bank_treasury_and_saved_corrections(self):
        with tenant_context(self.f.a):
            stock_before=self.base.effects()[1:5]
            first=self.record();self.assertEqual(first.purpose,'refund');self.assertEqual(first.credit_before,Decimal('11.50'))
            self.assertEqual(settlement(self.invoice)['supplier_receivable'],Decimal('6.94'))
            self.assertEqual(settlement(self.invoice)['paid'],Decimal('11.50'))
            second=self.record('6.94','treasury')
            self.assertEqual(settlement(self.invoice)['refunded'],Decimal('11.50'))
            self.assertEqual(settlement(self.invoice)['supplier_receivable'],0)
            self.assertEqual(first.posted_entry.lines.get(position=1).account_id,first.source_account_id)
            self.assertEqual(first.posted_entry.lines.get(position=1).debit,first.amount)
            inverse=self.correct(first);self.correct(second)
            self.assertEqual(inverse.posted_entry.reverses_id,first.posted_entry.pk)
            self.assertEqual(settlement(self.invoice)['supplier_receivable'],Decimal('11.50'))
            self.assertEqual(stock_before,self.base.effects()[1:5])
            self.assertEqual(SupplierPayment.objects.filter(purpose='payment').count(),1)
            # Complete the approved M06 cycle without leaving orphaned credit,
            # a bank effect or an invoice liability after saved corrections.
            self.base.record(correction_id=self.purchase_return.pk)
            reverse_supplier_payment(self.f.owner.pk,branch_id=self.f.branch.pk,payment_id=self.payment.pk,
                reference='COMPOSED-PAYMENT-INVERSE',reason='Synthetic composed M06 correction',operation_key=uuid.uuid4())
            reverse_combined_purchase(self.f.owner.pk,branch_id=self.f.branch.pk,purchase_id=self.invoice.pk,
                operation_key=uuid.uuid4(),reason='Synthetic composed original purchase correction')
            self.assertEqual(settlement(self.invoice)['outstanding'],0)
            ledger=JournalLine.objects.filter(entry__branch=self.f.branch,account_id=first.payable_account_id).aggregate(d=Sum('debit'),c=Sum('credit'))
            self.assertEqual(ledger['d'],ledger['c'])
            self.assertEqual(CostPool.objects.get(epoch=self.base.p.epoch,variant=self.base.line.variant).value,Decimal('20.00'))
            book=epoch_detail(self.f.owner.pk,branch_id=self.f.branch.pk,epoch_id=self.base.p.epoch.pk)
            self.assertTrue(book['source_match']);self.assertTrue(book['pool_match']);self.assertTrue(book['ledger_match'])
        self.f.login()
        closed=reverse('supplier-refund-prepare',args=[self.f.branch.pk,self.invoice.pk])
        self.assertEqual(self.f.client.get(closed,HTTP_HOST='a.r05.test').status_code,422)

    def test_stale_reference_saved_blocked_destination_and_insufficient_correction_funds(self):
        with tenant_context(self.f.a):
            args=self.args();first=record_supplier_refund(self.f.owner.pk,**args)
            before=self.effects();self.assertEqual(record_supplier_refund(self.f.owner.pk,**args).pk,first.pk)
            self.assertEqual(before,self.effects())
            with self.assertRaises(ValidationError):record_supplier_refund(self.f.owner.pk,**(args|{'reason':'changed'}))
            with self.assertRaises(ValidationError):self.record(reference=first.reference)
            stale=self.args('1.00');self.record('1.00')
            with self.assertRaises(ValidationError):record_supplier_refund(self.f.owner.pk,**stale)
            with self.assertRaises(ValidationError):self.record('99.00')
            bank_code=first.snapshot['source']['account']['code']
            with connection.cursor() as cursor:
                cursor.execute('SELECT purchasing_payment_funds(%s,%s,%s)',[self.f.branch.pk,first.source_account_id,timezone.localdate()])
                funds=format(cursor.fetchone()[0],'.2f')
            draft=journals.save_journal_draft(self.f.owner.pk,branch_id=self.f.branch.pk,entry_date=timezone.localdate(),
                reference='SYNTHETIC-DRAIN',description='Synthetic actual destination withdrawal',lines=[
                    dict(account_code='3600',debit=funds,credit='0'),dict(account_code=bank_code,debit='0',credit=funds)],
                operation_key=uuid.uuid4(),reason='Synthetic book funds withdrawal')
            journals.act_on_journal_draft(self.f.owner.pk,draft_id=draft.draft_id,action='post',expected_version=draft.draft_version,
                operation_key=uuid.uuid4(),reason='Synthetic actual withdrawal posting')
            before=self.effects()
            with self.assertRaises(ValidationError):self.correct(first)
            self.assertEqual(before,self.effects())
            revise_payment_source(self.f.owner.pk,branch_id=self.f.branch.pk,source_kind='bank',state='blocked',account_code=None,
                expected_version=1,operation_key=uuid.uuid4(),reason='Synthetic blocked destination')
            self.base.core.core.fund('4.56')
            corrected=self.correct(first)
            self.assertEqual(corrected.source_id,first.source_id)
            self.assertEqual(corrected.snapshot,first.snapshot)

    def test_native_runtime_credit_dependencies_purpose_and_atomic_audit(self):
        with tenant_context(self.f.a):
            with self.base.core.role():row=self.record()
            with self.assertRaises(PermissionDenied):record_supplier_refund(self.f.cashier.pk,**args_foreign(self))
            before=self.effects()
            with self.assertRaises(ValidationError):self.base.record(correction_id=self.purchase_return.pk)
            with self.assertRaises(ValidationError):
                reverse_supplier_payment(self.f.owner.pk,branch_id=self.f.branch.pk,payment_id=self.payment.pk,
                    reference='DEPENDENT-PAYMENT',reason='Synthetic denied credit consumption',operation_key=uuid.uuid4())
            with patch('purchasing.returns.ensure_unrefunded',return_value=None):
                with self.assertRaisesRegex(IntegrityError,'dependent refunds before return correction'):
                    self.base.record(correction_id=self.purchase_return.pk)
                with self.assertRaisesRegex(IntegrityError,'dependent refunds before payment correction'):
                    reverse_supplier_payment(self.f.owner.pk,branch_id=self.f.branch.pk,payment_id=self.payment.pk,
                        reference='NATIVE-DEPENDENT-PAYMENT',reason='Synthetic bypassed service check',operation_key=uuid.uuid4())
            with self.assertRaises(IntegrityError),transaction.atomic():SupplierPayment.objects.filter(pk=row.pk).update(purpose='payment')
            # A new inverse cannot switch the existing source's monetary purpose.
            with self.assertRaisesRegex(IntegrityError,'original correction required'),transaction.atomic():
                values={f.name:getattr(row,f.name) for f in row._meta.fields
                    if f.name not in ('id','created_at','reference','normalized_reference','operation_key')}
                review=review_supplier_refund(self.f.owner.pk,branch_id=self.f.branch.pk,purchase_id=self.invoice.pk,source_kind='bank',proposed_amount='1.00')
                SupplierPayment.objects.create(**(values|dict(purpose='payment',reverses=row,funds_before=review['funds'],
                    reference='FORGED-PURPOSE',normalized_reference='FORGED-PURPOSE',operation_key=uuid.uuid4())))
            with patch('purchasing.refunds.audit',return_value=None):
                with self.assertRaisesRegex(IntegrityError,'operation and audit required'):self.record('1.00')
            self.assertEqual(before,self.effects())
            with self.assertRaises(PermissionDenied):
                reverse_supplier_payment(self.f.owner.pk,branch_id=self.f.branch.pk,payment_id=row.pk,
                    reference='WRONG-PURPOSE',reason='Synthetic denied wrong workflow',operation_key=uuid.uuid4())
            entry=row.posted_entry
            with self.assertRaisesRegex(IntegrityError,'saved supplier payment correction'),transaction.atomic():
                journals._publish(self.f.owner.pk,branch_id=self.f.branch.pk,period=entry.period,entry_date=entry.entry_date,
                    reference='FORGED-REFUND-INVERSE',description='Synthetic forbidden generic inverse',debit=row.amount,credit=row.amount,
                    reverses=entry,rows=[dict(account_id=l.account_id,debit=l.credit,credit=l.debit,
                        description='Synthetic generic inverse',account_snapshot=l.account_snapshot) for l in entry.lines.order_by('position')])
                journals._check_balance()
            with self.assertRaisesRegex(IntegrityError,'current complete source required'),transaction.atomic():
                values={f.name:getattr(row,f.name) for f in row._meta.fields if f.name not in ('id','created_at','reference','normalized_reference','operation_key')}
                review=review_supplier_refund(self.f.owner.pk,branch_id=self.f.branch.pk,purchase_id=self.invoice.pk,source_kind='bank',proposed_amount='1.00')
                SupplierPayment.objects.create(**(values|dict(amount=Decimal('1.00'),funds_before=review['funds'],reference='INCOMPLETE-REFUND',
                    normalized_reference='INCOMPLETE-REFUND',operation_key=uuid.uuid4())))
                with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS purchasing_payment_complete IMMEDIATE')
            self.assertEqual(before,self.effects())
        with tenant_context(self.f.b),self.assertRaises(PermissionDenied):
            record_supplier_refund(self.f.owner.pk,**args_foreign(self))

    def test_independent_same_key_and_competing_credit_receipts(self):
        with tenant_context(self.f.a):args=self.args()
        barrier=Barrier(2)
        def worker(values):
            close_old_connections()
            try:
                with tenant_context(self.f.a):
                    barrier.wait(timeout=30)
                    try:return str(record_supplier_refund(self.f.owner.pk,**values).pk)
                    except ValidationError:return 'denied'
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:result=list(pool.map(worker,[args,args]))
        self.assertEqual(result[0],result[1]);self.assertNotEqual(result[0],'denied')
        with tenant_context(self.f.a):
            self.correct(SupplierPayment.objects.get(pk=result[0]));values=[self.args('6.00'),self.args('6.00')]
        barrier=Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as pool:result=list(pool.map(worker,values))
        self.assertEqual(result.count('denied'),1)
        with tenant_context(self.f.a):self.assertEqual(settlement(self.invoice)['supplier_receivable'],Decimal('5.50'))

    def test_http_csrf_tamper_stale_confirmation_receipt_and_saved_inverse(self):
        self.f.login();client=Client(enforce_csrf_checks=True);client.cookies=self.f.client.cookies.copy()
        entry=reverse('supplier-refund-prepare',args=[self.f.branch.pk,self.invoice.pk])
        confirm=reverse('supplier-refund-confirm',args=[self.f.branch.pk,self.invoice.pk])
        self.assertEqual(client.get(entry,HTTP_HOST='a.r05.test').status_code,200)
        csrf=client.cookies['csrftoken'].value
        values=dict(source_kind='bank',proposed_amount='4.56',reference='<b>REFUND</b>',reason='Synthetic HTTP actual receipt',csrfmiddlewaretoken=csrf)
        review=client.post(entry,values,HTTP_HOST='a.r05.test');self.assertEqual(review.status_code,200)
        token=review.context['confirmation'].initial['token'];body=dict(token=token,confirmed='on',csrfmiddlewaretoken=csrf)
        self.assertEqual(client.post(confirm,dict(token=token,confirmed='on'),HTTP_HOST='a.r05.test').status_code,403)
        self.assertEqual(client.post(confirm,body|{'token':token+'x'},HTTP_HOST='a.r05.test').status_code,422)
        with tenant_context(self.f.a):self.record('1.00')
        self.assertEqual(client.post(confirm,body,HTTP_HOST='a.r05.test').status_code,422)
        review=client.post(entry,values,HTTP_HOST='a.r05.test');body['token']=review.context['confirmation'].initial['token']
        response=client.post(confirm,body|{'actor_id':str(self.f.cashier.pk)},HTTP_HOST='a.r05.test');self.assertEqual(response.status_code,302)
        receipt=client.get(response.url,HTTP_HOST='a.r05.test');self.assertContains(receipt,'&lt;b&gt;REFUND&lt;/b&gt;')
        with tenant_context(self.f.a):row=SupplierPayment.objects.get(purpose='refund',reference='<b>REFUND</b>');self.assertEqual(row.created_by_id,self.f.owner.pk)
        wrong=reverse('supplier-payment-receipt',args=[self.f.branch.pk,row.pk]);self.assertEqual(client.get(wrong,HTTP_HOST='a.r05.test').status_code,403)
        inverse=reverse('supplier-refund-correct',args=[self.f.branch.pk,row.pk]);self.assertEqual(client.get(inverse,HTTP_HOST='a.r05.test').status_code,405)
        response=client.post(inverse,dict(reference='HTTP-REFUND-CORRECT',reason='Synthetic actual receipt cancellation',
            operation_key=uuid.uuid4(),confirmed='on',csrfmiddlewaretoken=csrf),HTTP_HOST='a.r05.test')
        self.assertEqual(response.status_code,302)

    def test_historical_payment_preservation_role_revocation_and_closed_period(self):
        with tenant_context(self.f.a):
            review=review_supplier_payment(self.f.owner.pk,branch_id=self.f.branch.pk,purchase_id=self.invoice.pk,
                source_kind='bank',proposed_amount='4.56',reference='HISTORICAL-PAYMENT',reason='Synthetic genuine pre-purpose source')
            key,reference,normalized,reason,digest,_=_request(self.f.owner.pk,str(self.f.branch.pk),'pay',uuid.uuid4(),
                'HISTORICAL-PAYMENT','Synthetic genuine pre-purpose source',invoice=str(self.invoice.pk),source_kind='bank',
                amount='4.56',source_version=1,outstanding='11.50',funds='100.00')
            executor=MigrationExecutor(connection);targets=[('purchasing','0009_atomic_purchase_returns'),('finance','0024_purchase_returns')]
            executor.migrate(targets)
            historical=executor.loader.project_state(targets).apps.get_model('purchasing','SupplierPayment')
            with transaction.atomic():
                old=historical.objects.create(invoice_id=self.invoice.pk,branch_id=self.f.branch.pk,source_id=review['source_revision_id'],
                    source_account_id=review['source_account']['id'],payable_account_id=review['payable_account']['id'],period_id=self.f.period.pk,
                    entry_date=timezone.localdate(),amount=Decimal('4.56'),funds_before=Decimal('100.00'),outstanding_before=Decimal('11.50'),
                    reference=reference,normalized_reference=normalized,reason=reason,operation_key=key,payload_digest=digest,
                    created_by_id=self.f.owner.pk,snapshot=dict(schema=1,company_id=str(self.f.a.pk),source=review['source_snapshot'],
                        payable=review['payable_account'],invoice_reference=self.invoice.reference,supplier_name=self.invoice.data['supplier']['name']))
                # Current finance field shape is unchanged; this in-memory adapter
                # references a real historical header, never saves missing fields.
                entry=journals._publish(self.f.owner.pk,branch_id=self.f.branch.pk,period=self.f.period,entry_date=timezone.localdate(),
                    reference=reference,description=reason,debit=Decimal('4.56'),credit=Decimal('4.56'),supplier_payment=SupplierPayment(id=old.pk),rows=[
                        dict(account_id=old.payable_account_id,debit=Decimal('4.56'),credit=0,description=reason,account_snapshot=review['payable_account']),
                        dict(account_id=old.source_account_id,debit=0,credit=Decimal('4.56'),description=reason,account_snapshot=review['source_account'])])
                JournalOperation.objects.create(entry=entry,kind='supplier_paid',operation_key=uuid.uuid4(),payload_digest=digest,reason=reason,created_by_id=self.f.owner.pk)
                audit(self.f.owner.pk,'supplier_payment.posted',old.pk)
                from purchasing.payments import _flush
                _flush()
            executor=MigrationExecutor(connection);executor.migrate(executor.loader.graph.leaf_nodes())
            preserved=SupplierPayment.objects.get(pk=old.pk)
            self.assertEqual(preserved.purpose,'payment');self.assertIsNone(preserved.credit_before)
            self.assertEqual(settlement(self.invoice)['outstanding'],Decimal('6.94'))
            self.purchase_return=self.base.record()
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
            args=self.args('1.00');row=record_supplier_refund(self.f.cashier.pk,**args)
            revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
            with self.assertRaises(PermissionDenied):record_supplier_refund(self.f.cashier.pk,**args)
            self.correct(row)
            with self.assertRaisesRegex(RuntimeError,'Retained supplier refunds'):
                MigrationExecutor(connection).migrate([('purchasing','0010_supplier_refunds')])
            change_period(self.f.owner.pk,period_id=self.f.period.pk,action='close',expected_version=1,
                operation_key=uuid.uuid4(),reason='Synthetic closed refund period')
            with self.assertRaises(ValidationError):self.record('1.00')


def args_foreign(test):
    return dict(branch_id=test.f.branch.pk,purchase_id=test.invoice.pk,source_kind='bank',proposed_amount='1.00',
        reference='FOREIGN',reason='Synthetic foreign denial',expected_source_version=1,expected_credit='1.00',expected_funds='1.00',operation_key=uuid.uuid4())
