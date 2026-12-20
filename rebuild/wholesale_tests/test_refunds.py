import uuid
from decimal import Decimal,localcontext
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,connections,transaction,DatabaseError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase,override_settings,Client
from django.urls import reverse
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.services import create_member,assign_role,grant_branch_access,revoke_branch_access
from access.models import AuditEvent
from finance import journals
from finance.models import JournalEntry,JournalLine,JournalOperation,JournalCounter
from finance.setup_services import account_snapshot,change_account
from purchasing.payment_sources import revise_payment_source
from wholesale.refunds import review_refund,record_refund,reverse_refund,refund_detail,_funds
from wholesale.positions import invoice_position
from wholesale.models import TradeRefund,TradeCollection,TradeReturn
from wholesale.statements import invoice_statement
from wholesale.collections import reverse_collection
from wholesale.return_review import review_return
from inventory.models import StockBalance,StockMovement,CostPool,CostValueEvent
from . import test_returns as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TradeRefundTests(TransactionTestCase):
    def setUp(self):
        self.t=fixtures.TradeReturnTests();self.t.client=self.client;self.addCleanup(self.t.doCleanups);self.t.setUp();self.f=self.t.f
        with tenant_context(self.f.a):
            self.collection=self.t.r.paid('160.00');self.returned=self.t.post(quantity=2);self.invoice=self.t.d.invoice
            self.customer=self.t.r.t.r.row.order.customer_id
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def args(self,**changes):
        kind=changes.get('source_kind','bank');plan=review_refund(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=self.customer,invoice_id=self.invoice.pk,source_kind=kind)
        return dict(branch_id=self.f.branch.pk,customer_id=self.customer,invoice_id=self.invoice.pk,source_kind=kind,proposed_amount='50.00',expected_credit=format(plan['position']['customer_credit'],'.2f'),
            expected_funds=format(plan['funds'],'.2f'),expected_source_version=plan['source'].version,reference='SYNTHETIC-REFUND-'+uuid.uuid4().hex,reason='Synthetic saved commercial refund',operation_key=uuid.uuid4())|changes
    def refund(self,**changes):return record_refund(self.f.owner.pk,**self.args(**changes))
    def inverse(self,row,**changes):return reverse_refund(self.f.owner.pk,**(dict(branch_id=self.f.branch.pk,customer_id=self.customer,refund_id=row.pk,operation_key=uuid.uuid4(),reason='Synthetic saved refund correction')|changes))
    def state(self):return tuple(list(m.objects.order_by('pk').values()) for m in (TradeRefund,TradeCollection,TradeReturn,StockBalance,StockMovement,CostPool,CostValueEvent,JournalEntry,JournalLine,JournalOperation,JournalCounter,AuditEvent))
    def stock(self):return tuple(list(m.objects.order_by('pk').values()) for m in (StockBalance,StockMovement,CostPool,CostValueEvent))

    def test_actual_partial_full_exact_credit_bank_ar_and_saved_source_correction(self):
        with tenant_context(self.f.a):
            stock=self.stock();args=self.args();before=self.state();review_refund(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=self.customer,invoice_id=self.invoice.pk,source_kind='bank');self.assertEqual(self.state(),before)
            first=record_refund(self.f.owner.pk,**args);second=self.refund(proposed_amount='110.00')
            self.assertEqual(invoice_position(self.invoice),dict(paid=Decimal('160'),returned=Decimal('200'),refunded=Decimal('160'),outstanding=Decimal('0'),customer_credit=Decimal('0')))
            self.assertEqual(_funds(first.bank_account_id,self.f.branch.pk,timezone.localdate()),0)
            rows=list(first.posted_entry.lines.order_by('position'));self.assertEqual((rows[0].debit,rows[0].credit,rows[1].debit,rows[1].credit),(0,50,50,0))
            statement=invoice_statement(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=self.customer)
            self.assertEqual((statement['return_summary']['customer_credit'],statement['refunded_total']),(0,160));self.assertEqual(statement['history'].object_list[0]['refunded'],160)
            with self.assertRaises(ValidationError):self.t.inverse(self.returned)
            with self.assertRaises(ValidationError):reverse_collection(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=self.customer,receipt_id=self.collection.pk,operation_key=uuid.uuid4(),reason='Denied consumed payment')
            self.assertEqual(record_refund(self.f.owner.pk,**args).pk,first.pk)
            revise_payment_source(self.f.owner.pk,branch_id=self.f.branch.pk,source_kind='bank',expected_version=1,state='blocked',account_code=None,operation_key=uuid.uuid4(),reason='Synthetic block current source after refund')
            saved=self.inverse(first);self.assertEqual(saved.posted_entry.reverses_id,first.posted_entry.pk);self.inverse(second)
            self.assertEqual(_funds(first.bank_account_id,self.f.branch.pk,timezone.localdate()),160);self.assertEqual(invoice_position(self.invoice)['customer_credit'],160)
            self.assertEqual(stock,self.stock());self.t.inverse(self.returned);self.assertEqual(invoice_position(self.invoice)['outstanding'],40)

    def test_failure_native_amount_funds_audit_journal_consumption_and_loss(self):
        with tenant_context(self.f.a):
            args=self.args();before=self.state()
            with self.assertRaises(DatabaseError),patch('wholesale.refunds.audit',return_value=None):record_refund(self.f.owner.pk,**args)
            self.assertEqual(before,self.state());publish=journals._publish
            def corrupt(*a,**kw):kw['rows'][0]['credit']+=Decimal('.01');return publish(*a,**kw)
            with self.assertRaises(DatabaseError),patch('finance.journals._publish',side_effect=corrupt):record_refund(self.f.owner.pk,**args)
            self.assertEqual(before,self.state())
            with self.assertRaises(ValidationError):self.refund(proposed_amount='161.00')
            with self.assertRaises(ValidationError):self.refund(source_kind='treasury')
            real=review_refund
            def fake(*a,**kw):p=real(*a,**kw);p['position']['customer_credit']=Decimal('999');p['funds']=Decimal('999');return p
            with self.assertRaises(DatabaseError),patch('wholesale.refunds.review_refund',side_effect=fake):record_refund(self.f.owner.pk,**(args|dict(expected_credit='999',expected_funds='999',proposed_amount='200')))
            self.assertEqual(before,self.state());row=self.refund();posted=self.state()
            header={f.attname:getattr(row,f.attname) for f in TradeRefund._meta.concrete_fields if f.name not in ('id','created_at')}
            header.update(operation_key=uuid.uuid4(),reference='SYNTHETIC-NATIVE-CREDIT-CAP',normalized_reference='SYNTHETIC-NATIVE-CREDIT-CAP',amount=Decimal('111'),credit_before=Decimal('110'),funds_before=Decimal('110'))
            with self.assertRaisesMessage(DatabaseError,'source or amount refused'),transaction.atomic():TradeRefund.objects.create(**header)
            treasury=review_refund(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=self.customer,invoice_id=self.invoice.pk,source_kind='treasury')
            header.update(source_id=treasury['source'].pk,source_kind='treasury',bank_account_id=treasury['bank'].pk,amount=Decimal('1'),funds_before=0,
                snapshot=row.snapshot|dict(bank=account_snapshot(treasury['bank'])|{'id':str(treasury['bank'].pk)}))
            with self.assertRaisesMessage(DatabaseError,'source or amount refused'),transaction.atomic():TradeRefund.objects.create(**header)
            with self.assertRaises(DatabaseError),transaction.atomic():TradeRefund.objects.filter(pk=row.pk).update(amount=row.amount)
            with self.assertRaises(DatabaseError),transaction.atomic(),connection.cursor() as c:c.execute('DELETE FROM wholesale_traderefund')
            with self.assertRaises((DatabaseError,ValidationError)):journals.reverse_journal(self.f.owner.pk,entry_id=row.posted_entry.pk,entry_date=timezone.localdate(),operation_key=uuid.uuid4(),reason='Denied generic refund inverse')
            with self.assertRaises(DatabaseError),transaction.atomic():
                original=row.posted_entry
                generic=journals._publish(self.f.owner.pk,branch_id=self.f.branch.pk,period=original.period,entry_date=timezone.localdate(),reference='NATIVE-REFUND-INVERSE',description='Synthetic generic bypass',debit=row.amount,credit=row.amount,reverses=original,
                    rows=[dict(account_id=l.account_id,debit=l.credit,credit=l.debit,description='',account_snapshot=l.account_snapshot) for l in original.lines.order_by('position')])
                JournalOperation.objects.create(entry=generic,kind='journal_reversed',operation_key=uuid.uuid4(),payload_digest='a'*64,reason='Synthetic bypass',created_by=self.f.owner);journals._check_balance()
            self.assertEqual(posted,self.state())
            # Bypass only the friendly service check. Native deferred consumption must reject the complete stock/JE inverse.
            original_position=fixtures.invoice_position
            def hidden(*a,**kw):return original_position(*a,**kw)|dict(refunded=Decimal('0'))
            with self.assertRaises(DatabaseError),patch('wholesale.returns.invoice_position',side_effect=hidden):self.t.inverse(self.returned)
            self.assertEqual(posted,self.state())
            with self.assertRaises(RuntimeError):MigrationExecutor(connection).migrate([('wholesale','0011_traderefund')])
            self.assertEqual(posted,self.state())
            # Separate actual funding makes collection's old funds guard pass; the new credit fence still refuses.
            draft=journals.save_journal_draft(self.f.owner.pk,branch_id=self.f.branch.pk,entry_date=timezone.localdate(),reference='SYNTHETIC-FUNDING',description='Synthetic funding for consumption boundary',lines=[dict(account_code=row.snapshot['bank']['code'],debit='200',credit='0'),dict(account_code=row.snapshot['receivable']['code'],debit='0',credit='200')],operation_key=uuid.uuid4(),reason='Synthetic funding')
            journals.act_on_journal_draft(self.f.owner.pk,draft_id=draft.draft_id,action='post',expected_version=1,operation_key=uuid.uuid4(),reason='Synthetic funding posting')
            before=self.state()
            def hidden_collection(*a,**kw):return original_position(*a,**kw)|dict(refunded=Decimal('0'))
            with self.assertRaises(DatabaseError),patch('wholesale.collections.invoice_position',side_effect=hidden_collection):reverse_collection(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=self.customer,receipt_id=self.collection.pk,operation_key=uuid.uuid4(),reason='Native consumed collection denied')
            self.assertEqual(before,self.state())
            self.inverse(row)
            treasury_code=treasury['bank'].code
            draft=journals.save_journal_draft(self.f.owner.pk,branch_id=self.f.branch.pk,entry_date=timezone.localdate(),reference='SYNTHETIC-TREASURY-FUNDING',description='Synthetic internal bank to treasury transfer',lines=[dict(account_code=treasury_code,debit='20',credit='0'),dict(account_code=row.snapshot['bank']['code'],debit='0',credit='20')],operation_key=uuid.uuid4(),reason='Synthetic treasury funding')
            journals.act_on_journal_draft(self.f.owner.pk,draft_id=draft.draft_id,action='post',expected_version=1,operation_key=uuid.uuid4(),reason='Synthetic treasury funding posting')
            refunded=self.refund(source_kind='treasury',proposed_amount='20');self.assertEqual(_funds(refunded.bank_account_id,self.f.branch.pk,timezone.localdate()),0);self.inverse(refunded)
            retained=self.refund(proposed_amount='1')
            revise_payment_source(self.f.owner.pk,branch_id=self.f.branch.pk,source_kind='bank',expected_version=1,state='blocked',account_code=None,operation_key=uuid.uuid4(),reason='Synthetic disable original account boundary')
            change_account(self.f.owner.pk,account_id=retained.bank_account_id,action='disable',expected_version=1,operation_key=uuid.uuid4(),reason='Synthetic disabled original refund account')
            with self.assertRaises(ValidationError):self.inverse(retained)
            inverse={f.attname:getattr(retained,f.attname) for f in TradeRefund._meta.concrete_fields if f.name not in ('id','created_at')}
            inverse.update(reverses_id=retained.pk,operation_key=uuid.uuid4(),credit_before=invoice_position(self.invoice)['customer_credit'],funds_before=_funds(retained.bank_account_id,self.f.branch.pk,timezone.localdate()))
            with self.assertRaisesMessage(DatabaseError,'original accounts unavailable'),transaction.atomic():TradeRefund.objects.create(**inverse)
            change_account(self.f.owner.pk,account_id=retained.bank_account_id,action='activate',expected_version=2,operation_key=uuid.uuid4(),reason='Synthetic reenable original refund account')
            self.inverse(retained)

    def test_current_runtime_scope_replay_stale_http_and_partial_return_review(self):
        with tenant_context(self.f.a):
            actor=create_member(self.f.owner.pk,username='refund-accountant',password='Synthetic-Refund-2026!');assign_role(self.f.owner.pk,user_id=actor.pk,role_code='accountant');grant_branch_access(self.f.owner.pk,user_id=actor.pk,branch_id=self.f.branch.pk)
            args=self.args()
            with self.t.r.t.r.c.t.t.role():row=record_refund(actor.pk,**args)
            state=self.state();self.assertEqual(record_refund(actor.pk,**args).pk,row.pk);self.assertEqual(state,self.state())
            for changes in (dict(reason='Changed replay'),dict(expected_credit='160.00',operation_key=uuid.uuid4()),dict(expected_source_version=2,expected_credit='110',operation_key=uuid.uuid4()),dict(expected_funds='159',expected_credit='110',operation_key=uuid.uuid4()),dict(reference=row.reference,expected_credit='110',expected_funds='110',operation_key=uuid.uuid4())):
                with self.assertRaises(ValidationError):record_refund(actor.pk,**(args|changes))
            for who,changes in ((self.f.cashier.pk,{}),(actor.pk,dict(branch_id=uuid.uuid4())),(actor.pk,dict(customer_id=uuid.uuid4()))):
                with self.assertRaises(PermissionDenied):record_refund(who,**(args|changes))
            revoke_branch_access(self.f.owner.pk,user_id=actor.pk,branch_id=self.f.branch.pk)
            with self.assertRaises(PermissionDenied):record_refund(actor.pk,**args)
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):record_refund(self.f.owner.pk,**args)
        self.f.login();client=Client(enforce_csrf_checks=True);client.cookies=self.f.client.cookies.copy()
        url=reverse('trade-refund-new',args=[self.f.branch.pk,self.customer,self.invoice.pk,'bank']);self.assertEqual(client.get(url,HTTP_HOST='a.r05.test').status_code,200)
        body=dict(proposed_amount='110',expected_credit='110',expected_funds='110',expected_source_version=1,reference='SYNTHETIC-HTTP-REFUND',reason='Synthetic HTTP refund',operation_key=str(uuid.uuid4()),invoice_id=str(uuid.uuid4()),bank_account='forged')
        self.assertEqual(client.post(url,body,HTTP_HOST='a.r05.test').status_code,403);body['csrfmiddlewaretoken']=client.cookies['csrftoken'].value
        response=client.post(url,body,HTTP_HOST='a.r05.test');self.assertEqual(response.status_code,302);self.assertEqual(client.post(url,body,HTTP_HOST='a.r05.test').url,response.url)
        self.assertEqual(client.get(response.url,HTTP_HOST='a.r05.test').status_code,200)
        target=reverse('trade-refund-reverse',args=[self.f.branch.pk,self.customer,row.pk]);body=dict(reason='Synthetic HTTP saved inverse',operation_key=str(uuid.uuid4()),proposed_amount='999',csrfmiddlewaretoken=client.cookies['csrftoken'].value)
        self.assertEqual(client.post(target,body,HTTP_HOST='a.r05.test').status_code,302)
        with tenant_context(self.f.a):
            latest=TradeRefund.objects.get(reference='SYNTHETIC-HTTP-REFUND',reverses__isnull=True);self.inverse(latest);self.t.inverse(self.returned)
            first=self.t.post();refund=self.refund(proposed_amount='20')
            review=review_return(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=self.customer,delivery_id=self.t.delivery.pk,quantity=1)
            self.assertEqual(Decimal(review['values']['customer_credit_after']),140)
            self.assertEqual(invoice_position(self.invoice)['customer_credit'],40);self.inverse(refund);self.t.inverse(first)

    def test_independent_same_key_competing_credit_and_source_correction(self):
        def parallel(callback):
            barrier=Barrier(2)
            def work(i):
                connections.close_all()
                try:
                    with tenant_context(self.f.a):
                        barrier.wait(timeout=15)
                        try:return callback(i)
                        except ValidationError:return 'refused'
                finally:connections.close_all()
            with ThreadPoolExecutor(max_workers=2) as pool:return list(pool.map(work,range(2)))
        with tenant_context(self.f.a):args=self.args()
        result=parallel(lambda i:str(record_refund(self.f.owner.pk,**args).pk));self.assertEqual(result[0],result[1])
        with tenant_context(self.f.a):args=self.args(proposed_amount='110')
        result=parallel(lambda i:str(record_refund(self.f.owner.pk,**(args|dict(operation_key=uuid.uuid4(),reference='SYNTHETIC-RACE-'+str(i)))).pk));self.assertEqual(result.count('refused'),1)
        with tenant_context(self.f.a):
            for row in list(TradeRefund.objects.filter(reverses__isnull=True,correction__isnull=True)):self.inverse(row)
            args=self.args(proposed_amount='160')
        result=parallel(lambda i:str(record_refund(self.f.owner.pk,**args).pk) if i==0 else str(self.t.inverse(self.returned).pk));self.assertEqual(result.count('refused'),1)
