import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, connections, close_old_connections, transaction, IntegrityError, DatabaseError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, Client, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django_tenants.utils import tenant_context
from access.models import AuditEvent
from access.services import assign_role, revoke_branch_access
from finance.models import Account, JournalEntry
from finance.setup_services import create_account, change_account, account_snapshot
from sales.models import CashRegister, PostingProfileRevision
from purchasing.models import SupplierPaymentSourceRevision as Revision
from purchasing.payment_sources import revise_payment_source, payment_source_status
from . import test_posting as fixtures
from .test_source_fence import PurchaseSourceFenceTests


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PaymentSourceTests(TransactionTestCase):
    role=PurchaseSourceFenceTests.role
    def setUp(self):
        self.p=fixtures.CombinedPurchasePostingTests();self.p.client=self.client
        self.addCleanup(self.p.doCleanups);self.p.setUp();self.f=self.p.f
        with tenant_context(self.f.a):
            self.bank=create_account(self.f.owner.pk,code='1600',name='Synthetic bank',kind='asset',normal_side='debit',
                is_group=False,operation_key=uuid.uuid4(),reason='Synthetic source account').account
            self.treasury=create_account(self.f.owner.pk,code='1601',name='Synthetic treasury',kind='asset',normal_side='debit',
                is_group=False,operation_key=uuid.uuid4(),reason='Synthetic source account').account
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def values(self,**changes):
        return dict(branch_id=self.f.branch.pk,source_kind='bank',expected_version=0,state='configured',
            account_code=self.bank.code,operation_key=uuid.uuid4(),reason='Synthetic bank source')|changes
    def save(self,**changes):return revise_payment_source(self.f.owner.pk,**self.values(**changes))
    def read(self,actor=None,**changes):
        return payment_source_status(actor or self.f.owner.pk,branch_id=self.f.branch.pk,source_kind='bank',**changes)
    def effects(self):
        state=self.p.h.state()
        # Configuration/account setup deliberately adds audit events, but no money/stock.
        counts=state[0]
        return ((counts[:2]+counts[3:],)+state[1:],list(JournalEntry.objects.order_by('pk').values()))

    def test_owner_both_sources_history_replay_stale_account_and_blocking(self):
        with tenant_context(self.f.a):
            before=self.effects();values=self.values();first=revise_payment_source(self.f.owner.pk,**values)
            self.assertEqual(revise_payment_source(self.f.owner.pk,**values).pk,first.pk)
            self.save(source_kind='treasury',account_code=self.treasury.code)
            self.assertEqual(self.read()['state'],'configured');self.assertFalse(self.read()['can_pay'])
            self.assertEqual(first.snapshot['account']['id'],str(self.bank.pk))
            for changes in ({'expected_version':0},{'operation_key':values['operation_key'],'reason':'different'},
                            {'source_kind':'treasury','expected_version':1,'account_code':self.bank.code},
                            {'expected_version':1,'account_code':self.f.shift.register.cash_account.code}):
                with self.assertRaises(ValidationError):self.save(**changes)
            with self.assertRaises(ValidationError):
                change_account(self.f.owner.pk,account_id=self.bank.pk,action='disable',expected_version=1,
                    operation_key=uuid.uuid4(),reason='Denied active source account disable')
            change_account(self.f.owner.pk,account_id=self.bank.pk,action='rename',expected_version=1,
                name='Synthetic bank renamed',operation_key=uuid.uuid4(),reason='Synthetic rename')
            self.assertEqual(self.read()['state'],'needs_review')
            self.save(expected_version=1);self.assertEqual(self.read()['state'],'configured')
            self.save(expected_version=2,state='blocked',account_code=None)
            change_account(self.f.owner.pk,account_id=self.bank.pk,action='disable',expected_version=2,
                operation_key=uuid.uuid4(),reason='Synthetic blocked source account disable')
            self.assertEqual(self.read()['state'],'blocked')
            self.assertEqual([r['version'] for r in self.read()['history']],[3,2,1])
            self.assertEqual(before,self.effects())

    def test_native_runtime_history_account_separation_and_audit_rollback(self):
        with tenant_context(self.f.a):
            with self.role():row=self.save()
            for query in ('UPDATE purchasing_supplierpaymentsourcerevision SET reason=reason',
                          'DELETE FROM purchasing_supplierpaymentsourcerevision','TRUNCATE purchasing_supplierpaymentsourcerevision'):
                with self.assertRaises(IntegrityError),transaction.atomic(),connection.cursor() as c:c.execute(query)
            with self.role(),self.assertRaises(DatabaseError),transaction.atomic():Revision.objects.filter(pk=row.pk).update(reason='bad')
            with self.assertRaisesRegex(IntegrityError,'supplier source account reserved'),transaction.atomic():
                CashRegister.objects.create(branch=self.f.branch,code='SOURCE-CLASH',name='Synthetic clash',cash_account=self.bank,created_by_id=self.f.owner.pk)
            with self.assertRaisesRegex(IntegrityError,'block or replace source'),transaction.atomic():
                Account.objects.filter(pk=self.bank.pk).update(active=False,version=2)
            copied=Revision.objects.filter(pk=row.pk).values().get()
            copied.update(id=uuid.uuid4(),version=2,operation_key=uuid.uuid4())
            with self.assertRaisesRegex(IntegrityError,'exact snapshot'),transaction.atomic():Revision.objects.create(**copied)
            before=(list(Revision.objects.values()),AuditEvent.objects.count(),self.effects())
            with patch('purchasing.payment_sources.audit'):
                with self.assertRaisesRegex(IntegrityError,'source audit required'):
                    self.save(expected_version=1,state='blocked',account_code=None)
            self.assertEqual(before,(list(Revision.objects.values()),AuditEvent.objects.count(),self.effects()))
            # Opposite direction: existing retail/cost roles cannot become payment sources.
            for code in (self.f.shift.register.cash_account.code,self.p.h.core.core.accounts['inventory_asset'].code):
                with self.assertRaises(ValidationError):self.save(source_kind='treasury',account_code=code)
            group=create_account(self.f.owner.pk,code='1690',name='Synthetic asset group',kind='asset',normal_side='debit',
                is_group=True,operation_key=uuid.uuid4(),reason='Synthetic invalid posting group').account
            for code in (group.code,self.p.h.core.core.accounts['supplier_payable'].code):
                with self.assertRaises(ValidationError):self.save(source_kind='treasury',account_code=code)
            change_account(self.f.owner.pk,account_id=self.treasury.pk,action='disable',expected_version=1,
                operation_key=uuid.uuid4(),reason='Synthetic disabled unused account')
            with self.assertRaises(ValidationError):self.save(source_kind='treasury',account_code=self.treasury.code)
            self.treasury.refresh_from_db()
            bad=Revision.objects.filter(pk=row.pk).values().get()
            bad.update(id=uuid.uuid4(),source_kind='treasury',version=1,operation_key=uuid.uuid4(),account_id=self.treasury.pk,
                snapshot=row.snapshot|dict(source_kind='treasury',account=account_snapshot(self.treasury)|{'id':str(self.treasury.pk)}))
            with self.assertRaisesRegex(IntegrityError,'active debit leaf'),transaction.atomic():Revision.objects.create(**bad)
            profile=self.f.mapping()
            with self.assertRaises(ValidationError):self.save(source_kind='treasury',account_code=self.f.accounts['receivable'].code)
            copied=PostingProfileRevision.objects.get(pk=profile.pk).__dict__.copy();copied.pop('_state')
            copied.update(id=uuid.uuid4(),version=profile.version+1,operation_key=uuid.uuid4(),receivable_id=self.bank.pk)
            with self.assertRaisesRegex(IntegrityError,'supplier source account reserved'),transaction.atomic():
                PostingProfileRevision.objects.create(**copied)

    def test_independent_same_and_competing_requests_and_live_permissions(self):
        with tenant_context(self.f.a):
            def parallel(values):
                barrier=Barrier(2)
                def worker(value):
                    close_old_connections()
                    try:
                        with tenant_context(self.f.a):
                            barrier.wait(timeout=30)
                            try:return ('ok',revise_payment_source(self.f.owner.pk,**value).pk)
                            except ValidationError:return ('conflict',None)
                    finally:connections.close_all()
                with ThreadPoolExecutor(max_workers=2) as pool:return list(pool.map(worker,values))
            values=self.values();results=parallel([values,values]);self.assertEqual(results[0],results[1])
            self.assertEqual(Revision.objects.count(),1)
            a=self.values(expected_version=1,state='blocked',account_code=None)
            b=self.values(expected_version=1)
            self.assertEqual(sorted(r[0] for r in parallel([a,b])),['conflict','ok'])
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
            self.assertEqual(self.read(self.f.cashier.pk)['version'],2)
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):
                revise_payment_source(self.f.cashier.pk,**self.values(expected_version=2))
            self.assertFalse(any('purchasing_supplierpaymentsourcerevision' in q['sql'] for q in queries))
            revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):self.read(self.f.cashier.pk)
            self.assertFalse(any('purchasing_supplierpaymentsourcerevision' in q['sql'] for q in queries))
        with tenant_context(self.f.b),self.assertRaises(PermissionDenied):self.read()

    def test_additive_migration_preserves_book_and_refuses_retained_source_loss(self):
        with tenant_context(self.f.a):
            original=PurchaseSourceFenceTests.post(self,[fixtures.purchase_line(self.f.variant.pk,quantity=1)])
            before=self.effects();old=('purchasing','0004_transaction_bound_source');latest=('purchasing','0005_supplier_payment_source')
            MigrationExecutor(connection).migrate([old])
            try:
                with connection.cursor() as c:
                    c.execute('SELECT count(*) FROM finance_journalentry')
                    self.assertEqual(c.fetchone()[0],len(before[1]))
            finally:
                executor=MigrationExecutor(connection);executor.migrate(executor.loader.graph.leaf_nodes())
            self.assertEqual(before,self.effects());self.save()
            self.assertEqual(original.lines.count(),1)
            with self.assertRaisesRegex(RuntimeError,'Retained supplier payment source'),transaction.atomic():MigrationExecutor(connection).migrate([old])
            self.assertEqual(self.read()['version'],1)

    def test_http_owner_csrf_accountant_read_and_denied_write(self):
        self.f.login();self.client=Client(enforce_csrf_checks=True);self.client.cookies=self.f.client.cookies.copy()
        url=reverse('supplier-payment-source',args=[self.f.branch.pk,'bank'])
        response=self.client.get(url,HTTP_HOST='a.r05.test');self.assertEqual(response.status_code,200)
        body=dict(state='configured',account_code=self.bank.code,expected_version=0,operation_key=str(uuid.uuid4()),reason='Synthetic HTTP setup')
        self.assertEqual(self.client.post(url,body,HTTP_HOST='a.r05.test').status_code,403)
        body['csrfmiddlewaretoken']=self.client.cookies['csrftoken'].value
        self.assertEqual(self.client.post(url,body,HTTP_HOST='a.r05.test').status_code,302)
        self.assertContains(self.client.get(url,HTTP_HOST='a.r05.test'),self.bank.code)
        self.assertEqual(self.client.post(url,body|{'operation_key':str(uuid.uuid4())},HTTP_HOST='a.r05.test').status_code,422)
        with tenant_context(self.f.a):assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
        self.f.login('cashier');reader=self.f.client
        response=reader.get(url,HTTP_HOST='a.r05.test');self.assertContains(response,'عرض فقط')
        self.assertNotContains(response,'حفظ إعداد المصدر')
        self.assertEqual(reader.post(url,body,HTTP_HOST='a.r05.test').status_code,403)
