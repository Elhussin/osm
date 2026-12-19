import uuid
from decimal import Decimal
from datetime import timedelta
from django.test import TransactionTestCase,override_settings
from django.db import connection
from django.utils import timezone
from django_tenants.utils import tenant_context
from finance.setup_services import create_account
from purchasing.payment_sources import revise_payment_source
from wholesale.collections import record_collection,reverse_collection,net_collected
from wholesale.invoices import credit_status,reverse_invoice,invoice_detail
from wholesale.models import TradeCollection
from . import test_invoices as fixtures
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import transaction,DatabaseError,connections
from django.test import Client
from django.urls import reverse
from finance import journals
from finance.models import JournalEntry,JournalLine,JournalCounter,JournalOperation
from access.models import AuditEvent
from access.services import create_member,assign_role,grant_branch_access,revoke_branch_access


def configure_sources(owner,branch):
    accounts={}
    for kind,code in (('bank','COL-BANK'),('treasury','COL-TREASURY')):
        accounts[kind]=create_account(owner,code=code,name='Synthetic collection '+kind,kind='asset',normal_side='debit',is_group=False,operation_key=uuid.uuid4(),reason='Synthetic collection source').account
        revise_payment_source(owner,branch_id=branch,source_kind=kind,expected_version=0,state='configured',account_code=code,operation_key=uuid.uuid4(),reason='Synthetic collection source setup')
    return accounts


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CollectionTests(TransactionTestCase):
    def setUp(self):
        self.t=fixtures.TradeInvoiceTests();self.t.client=self.client;self.addCleanup(self.t.doCleanups);self.t.setUp();self.f=self.t.f
        with tenant_context(self.f.a):self.invoice=self.t.post();self.accounts=configure_sources(self.f.owner.pk,self.f.branch.pk)
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def args(self,**changes):return dict(branch_id=self.f.branch.pk,customer_id=self.t.r.row.order.customer_id,invoice_id=self.invoice.pk,source_kind='bank',
        proposed_amount='50.00',expected_open='200.00',expected_source_version=1,reference='SYNTHETIC-COLLECT-1',reason='Synthetic allocated collection',operation_key=uuid.uuid4())|changes
    def collect(self,**changes):return record_collection(self.f.owner.pk,**self.args(**changes))
    def inverse(self,receipt,**changes):return reverse_collection(self.f.owner.pk,**(dict(branch_id=self.f.branch.pk,customer_id=self.t.r.row.order.customer_id,receipt_id=receipt.pk,
        operation_key=uuid.uuid4(),reason='Synthetic saved collection correction')|changes))

    def state(self):return tuple(list(m.objects.order_by('pk').values()) for m in (TradeCollection,JournalEntry,JournalLine,JournalCounter,JournalOperation,AuditEvent))

    def test_scope_runtime_replay_stale_reference_and_csrf(self):
        with tenant_context(self.f.a):
            actor=create_member(self.f.owner.pk,username='collection-accountant',password='Synthetic-Collection-2026!')
            assign_role(self.f.owner.pk,user_id=actor.pk,role_code='accountant');grant_branch_access(self.f.owner.pk,user_id=actor.pk,branch_id=self.f.branch.pk)
            args=self.args()
            with self.t.r.c.t.t.role():row=record_collection(actor.pk,**args)
            before=self.state();self.assertEqual(record_collection(actor.pk,**args).pk,row.pk);self.assertEqual(before,self.state())
            for changed in ({'reason':'Changed reason'},{'proposed_amount':'201.00','expected_open':'150.00'},{'expected_open':'200.00'},{'expected_open':'150.00','expected_source_version':2},{'expected_open':'150.00','reference':row.reference}):
                with self.assertRaises(ValidationError):record_collection(actor.pk,**(args|{'operation_key':uuid.uuid4()}|changed))
            with self.assertRaises(PermissionDenied):record_collection(self.f.cashier.pk,**args)
            with self.assertRaises(PermissionDenied):record_collection(actor.pk,**(args|{'branch_id':uuid.uuid4()}))
            revoke_branch_access(self.f.owner.pk,user_id=actor.pk,branch_id=self.f.branch.pk)
            with self.assertRaises(PermissionDenied):record_collection(actor.pk,**args)
            self.assertEqual(TradeCollection.objects.count(),1)
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):self.collect()
        self.f.login();client=Client(enforce_csrf_checks=True);client.cookies=self.f.client.cookies.copy()
        url=reverse('trade-collection-new',args=[self.f.branch.pk,self.t.r.row.order.customer_id,self.invoice.pk,'treasury'])
        self.assertEqual(client.get(url,HTTP_HOST='a.r05.test').status_code,200)
        body=dict(proposed_amount='150.00',expected_open='150.00',expected_source_version=1,operation_key=str(uuid.uuid4()),reference='HTTP-COLLECTION',reason='Synthetic HTTP collection',invoice_id=str(uuid.uuid4()),bank_account='forged')
        self.assertEqual(client.post(url,body,HTTP_HOST='a.r05.test').status_code,403)
        body['csrfmiddlewaretoken']=client.cookies['csrftoken'].value
        result=client.post(url,body,HTTP_HOST='a.r05.test');self.assertEqual(result.status_code,302)
        self.assertEqual(client.post(url,body,HTTP_HOST='a.r05.test').url,result.url)
        self.assertEqual(client.get(result.url,HTTP_HOST='a.r05.test').status_code,200)
        with tenant_context(self.f.a):self.assertEqual(net_collected(self.invoice.pk),200)

    def test_native_atomic_rollback_wrong_journal_immutable_invoice_and_generic_inverse(self):
        with tenant_context(self.f.a):
            before=self.state()
            with self.assertRaises(DatabaseError),patch('wholesale.collections.audit',return_value=None):self.collect()
            self.assertEqual(before,self.state())
            publish=journals._publish
            def corrupt(*args,**kwargs):kwargs['rows'][0]['debit']+=Decimal('.01');return publish(*args,**kwargs)
            with self.assertRaises(DatabaseError),patch('finance.journals._publish',side_effect=corrupt):self.collect()
            self.assertEqual(before,self.state());row=self.collect();posted=self.state()
            with self.assertRaises(DatabaseError),patch('wholesale.collections.net_collected',return_value=Decimal('0')):
                self.collect(proposed_amount='200.00',reference='NATIVE-OVER-COLLECTION')
            with self.assertRaises(DatabaseError),patch('wholesale.collections.net_collected',return_value=Decimal('0')):self.t.inverse(self.invoice)
            with self.assertRaises(DatabaseError),transaction.atomic():TradeCollection.objects.filter(pk=row.pk).update(amount=row.amount)
            with self.assertRaises(DatabaseError),transaction.atomic(),connection.cursor() as c:c.execute('DELETE FROM wholesale_tradecollection')
            with self.assertRaises((ValidationError,DatabaseError)):journals.reverse_journal(self.f.owner.pk,entry_id=row.posted_entry.pk,entry_date=timezone.localdate(),operation_key=uuid.uuid4(),reason='Denied generic collection inverse')
            with self.assertRaises(DatabaseError),transaction.atomic():
                original=row.posted_entry
                entry=journals._publish(self.f.owner.pk,branch_id=self.f.branch.pk,period=self.t.period,entry_date=timezone.localdate(),reference='NATIVE-GENERIC',description='Native generic bypass',debit=row.amount,credit=row.amount,reverses=original,
                    rows=[dict(account_id=l.account_id,debit=l.credit,credit=l.debit,description='',account_snapshot=l.account_snapshot) for l in original.lines.order_by('position')])
                JournalOperation.objects.create(entry=entry,kind='journal_reversed',operation_key=uuid.uuid4(),payload_digest='a'*64,reason='Native generic bypass',created_by=self.f.owner)
                journals._check_balance()
            self.assertEqual(posted,self.state())
            from django.db.migrations.executor import MigrationExecutor
            try:
                with self.assertRaises(RuntimeError):MigrationExecutor(connection).migrate([('wholesale','0006_tradecollection')])
            finally:MigrationExecutor(connection).migrate([('wholesale','0012_atomic_trade_refunds')])
            self.assertEqual(posted,self.state())

    def test_saved_correction_requires_real_book_funds_and_recovers(self):
        with tenant_context(self.f.a):
            row=self.collect();ar=self.invoice.posted_entry.lines.get(account_id=row.receivable_account_id).account.code
            draft=journals.save_journal_draft(self.f.owner.pk,branch_id=self.f.branch.pk,entry_date=timezone.localdate(),reference='COLLECTION-WITHDRAWAL',description='Synthetic actual withdrawal',lines=[dict(account_code=ar,debit='50.00',credit='0'),dict(account_code='COL-BANK',debit='0',credit='50.00')],operation_key=uuid.uuid4(),reason='Synthetic book withdrawal')
            posted=journals.act_on_journal_draft(self.f.owner.pk,draft_id=draft.draft_id,action='post',expected_version=draft.draft_version,operation_key=uuid.uuid4(),reason='Synthetic withdrawal posting')
            before=self.state()
            with self.assertRaises(ValidationError):self.inverse(row)
            with self.assertRaises(DatabaseError),patch('wholesale.collections._funds',return_value=Decimal('999')):self.inverse(row)
            self.assertEqual(before,self.state())
            withdrawal=JournalEntry.objects.get(reference='COLLECTION-WITHDRAWAL')
            journals.reverse_journal(self.f.owner.pk,entry_id=withdrawal.pk,entry_date=timezone.localdate(),operation_key=uuid.uuid4(),reason='Restore synthetic withdrawal')
            self.inverse(row);self.assertEqual(net_collected(self.invoice.pk),0)

    def test_independent_replay_competing_receipts_and_invoice_correction_race(self):
        def parallel(callback):
            barrier=Barrier(2)
            def worker(i):
                connections.close_all()
                try:
                    with tenant_context(self.f.a):
                        barrier.wait(timeout=15)
                        try:return callback(i)
                        except ValidationError:return 'refused'
                finally:connections.close_all()
            with ThreadPoolExecutor(max_workers=2) as pool:return list(pool.map(worker,range(2)))
        args=self.args()
        result=parallel(lambda i:str(record_collection(self.f.owner.pk,**args).pk));self.assertEqual(result[0],result[1])
        args=self.args(proposed_amount='150.00',expected_open='150.00')
        result=parallel(lambda i:str(record_collection(self.f.owner.pk,**(args|{'operation_key':uuid.uuid4(),'reference':f'COMPETE-{i}'})).pk))
        self.assertEqual(result.count('refused'),1)
        with tenant_context(self.f.a):
            self.assertEqual(net_collected(self.invoice.pk),200)
            for row in TradeCollection.objects.filter(reverses__isnull=True):self.inverse(row)
        args=self.args(reference='INVOICE-CORRECTION-RACE')
        result=parallel(lambda i:str(record_collection(self.f.owner.pk,**args).pk) if i==0 else str(self.t.inverse(self.invoice).pk))
        self.assertEqual(result.count('refused'),1)

    def test_actual_partial_full_exposure_due_and_saved_corrections(self):
        from django.core.exceptions import ValidationError
        with tenant_context(self.f.a):
            customer=self.t.r.row.order.customer_id;future=self.invoice.due_on+timedelta(days=1)
            first=self.collect();self.assertEqual(net_collected(self.invoice.pk),Decimal('50.00'))
            self.assertEqual(Decimal(credit_status(customer,timezone.localdate())['used']),150)
            self.assertTrue(credit_status(customer,future)['overdue'])
            full=self.collect(source_kind='treasury',proposed_amount='150.00',expected_open='150.00',reference='SYNTHETIC-TREASURY-1')
            self.assertEqual(net_collected(self.invoice.pk),Decimal('200.00'));self.assertEqual(Decimal(credit_status(customer,future)['used']),0)
            self.assertFalse(credit_status(customer,future)['overdue'])
            with self.assertRaises(ValidationError):self.t.inverse(self.invoice)
            revise_payment_source(self.f.owner.pk,branch_id=self.f.branch.pk,source_kind='treasury',expected_version=1,state='blocked',account_code=None,operation_key=uuid.uuid4(),reason='Synthetic block after collection')
            correction=self.inverse(full);self.assertEqual(correction.snapshot,full.snapshot);self.assertEqual(correction.posted_entry.reverses_id,full.posted_entry.pk)
            self.assertEqual(net_collected(self.invoice.pk),Decimal('50.00'));self.assertTrue(credit_status(customer,future)['overdue'])
            self.inverse(first);self.t.inverse(self.invoice)
            self.assertEqual(TradeCollection.objects.count(),4)
            detail=invoice_detail(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=customer,invoice_id=self.invoice.pk)
            self.assertEqual(detail['open_amount'],0)
