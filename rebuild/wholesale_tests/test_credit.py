import copy,uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,connections,transaction,DatabaseError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase,override_settings,Client
from django.urls import reverse
from django_tenants.utils import tenant_context
from access.services import create_branch,grant_branch_access,create_member,assign_role,revoke_branch_access
from access.models import AuditEvent
from catalog.services import update_variant
from wholesale.models import CreditCommitment,CreditRelease,TradeOrderRevision
from wholesale.services import save_customer
from wholesale.orders import save_order,cancel_order,order_detail
from wholesale.credit import reserve_credit,release_credit,review_credit
from . import test_orders as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CreditTests(TransactionTestCase):
    def setUp(self):
        self.t=fixtures.TradeOrderTests();self.t.client=self.client;self.addCleanup(self.t.doCleanups);self.t.setUp();self.f=self.t.f
        with tenant_context(self.f.a):self.t.setup_tax()
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def draft(self,**changes):return self.t.save(**changes)
    def args(self,row,**changes):return dict(branch_id=row.order.branch_id,customer_id=row.order.customer_id,order_id=row.order_id,expected_version=row.version,operation_key=uuid.uuid4(),reason='Synthetic credit approval')|changes
    def reserve(self,row,**changes):return reserve_credit(self.f.owner.pk,**self.args(row,**changes))
    def release(self,row,**changes):return release_credit(self.f.owner.pk,**(dict(branch_id=row.order.branch_id,customer_id=row.order.customer_id,order_id=row.order_id,operation_key=uuid.uuid4(),reason='Synthetic saved credit release')|changes))
    def terms(self,limit,branches=None):
        from wholesale.models import CustomerRevision
        old=CustomerRevision.objects.filter(customer_id=self.t.customer.customer_id).latest('version')
        return save_customer(self.f.owner.pk,**self.t.t.values(customer_id=old.customer_id,code=None,expected_version=old.version,credit_limit=limit,branch_ids=branches or old.branch_ids))

    def test_actual_discounted_reservation_release_replay_and_saved_source(self):
        with tenant_context(self.f.a):
            before=self.t.no_effects();row=self.draft();args=self.args(row)
            commit=reserve_credit(self.f.owner.pk,**args);self.assertEqual(str(commit.amount),'200.00')
            self.assertEqual(reserve_credit(self.f.owner.pk,**args).pk,commit.pk);self.assertEqual(CreditCommitment.objects.count(),1)
            percentage=self.draft(lines=[dict(sku='DRAFT-SKU',quantity=1,discount_kind='percent',discount_value='10')],document_discount_kind='percent',document_discount_value='10')
            self.assertEqual(str(self.reserve(percentage).amount),'93.15')
            self.assertEqual(order_detail(self.f.owner.pk,branch_id=row.order.branch_id,customer_id=row.order.customer_id,order_id=row.order_id)['state'],'credit_reserved')
            with self.assertRaises(ValidationError):self.draft(order_id=row.order_id,expected_version=1)
            with self.assertRaises(ValidationError):cancel_order(self.f.owner.pk,**self.args(row))
            update_variant(self.f.owner.pk,variant_id=self.t.variant.pk,expected_version=1,base_price='120',active=False)
            key=uuid.uuid4();released=self.release(row,operation_key=key)
            self.assertEqual(self.release(row,operation_key=key).pk,released.pk)
            self.assertEqual(TradeOrderRevision.objects.get(order_id=row.order_id,version=2).snapshot,row.snapshot)
            self.assertEqual(CreditRelease.objects.count(),1);self.assertEqual(before,self.t.no_effects())

    def test_current_sources_roles_foreign_revocation_http_and_resubmit(self):
        with tenant_context(self.f.a):
            row=self.draft();self.terms('1000')
            with self.assertRaises(ValidationError):self.reserve(row)
            row=self.draft();update_variant(self.f.owner.pk,variant_id=self.t.variant.pk,expected_version=1,base_price='120',active=True)
            with self.assertRaises(ValidationError):self.reserve(row)
            row=self.draft()
            with self.assertRaises(PermissionDenied):reserve_credit(self.f.cashier.pk,**self.args(row))
            manager=create_member(self.f.owner.pk,username='credit-manager',password='Synthetic-Credit-2026!')
            assign_role(self.f.owner.pk,user_id=manager.pk,role_code='branch_manager',branch_id=self.f.branch.pk)
            assign_role(self.f.owner.pk,user_id=manager.pk,role_code='catalog_reader')
            self.assertNotIn('credit_limit',review_credit(manager.pk,branch_id=self.f.branch.pk,customer_id=row.order.customer_id,order_id=row.order_id))
            revoke_branch_access(self.f.owner.pk,user_id=manager.pk,branch_id=self.f.branch.pk)
            with self.assertRaises(PermissionDenied):reserve_credit(manager.pk,**self.args(row))
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):self.reserve(row)
        self.f.login();client=Client(enforce_csrf_checks=True);client.cookies=self.f.client.cookies.copy()
        url=reverse('trade-order-credit',args=[row.order.branch_id,row.order.customer_id,row.order_id])
        response=client.get(url,HTTP_HOST='a.r05.test');self.assertEqual(response.status_code,200);csrf=client.cookies['csrftoken'].value
        body=dict(action='reserve',operation_key=str(uuid.uuid4()),expected_version=1,reason='Synthetic HTTP approval',amount='0',customer_id=str(uuid.uuid4()),branch_id=str(uuid.uuid4()))
        self.assertEqual(client.post(url,body,HTTP_HOST='a.r05.test').status_code,403)
        body['csrfmiddlewaretoken']=csrf
        self.assertEqual(client.post(url,body,HTTP_HOST='a.r05.test').status_code,302)
        self.assertEqual(client.post(url,body,HTTP_HOST='a.r05.test').status_code,302)
        with tenant_context(self.f.a):self.assertEqual(CreditCommitment.objects.count(),1);self.assertEqual(CreditRelease.objects.count(),0)

    def test_cross_branch_competition_and_released_capacity_exact_limit(self):
        with tenant_context(self.f.a):
            b=create_branch(self.f.owner.pk,code='CREDIT-B',name='Synthetic credit B');grant_branch_access(self.f.owner.pk,user_id=self.f.owner.pk,branch_id=b.pk)
            self.terms('200',[str(self.f.branch.pk),str(b.pk)])
            line=[dict(sku='DRAFT-SKU',quantity=1,discount_kind='amount',discount_value='0')]
            a=self.draft(lines=line,document_discount_value='0');other=self.draft(branch_id=b.pk,lines=line,document_discount_value='0')
        barrier=Barrier(2)
        def worker(row):
            connections.close_all()
            try:
                with tenant_context(self.f.a):
                    barrier.wait(timeout=15)
                    try:self.reserve(row);return str(row.order_id)
                    except ValidationError:return 'limit'
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(worker,[a,other]))
        self.assertEqual(results.count('limit'),1)
        with tenant_context(self.f.a):
            winner=a if str(a.order_id) in results else other;loser=other if winner==a else a
            self.release(winner);self.reserve(loser);self.assertEqual(CreditCommitment.objects.filter(release__isnull=True).count(),1)
            # Refresh after formal terms change; exact equality is allowed across branches.
            self.terms('230',[str(self.f.branch.pk),str(b.pk)])
            # Existing held amount115 plus a new115 equals230; the saved terms change is explicit.
            new=self.draft(lines=line,document_discount_value='0');self.reserve(new)
            self.assertEqual(sum(c.amount for c in CreditCommitment.objects.filter(release__isnull=True)),230)

    def test_native_bypass_amount_limit_audit_order_fence_and_loss(self):
        with tenant_context(self.f.a):
            self.terms('200');row=self.draft()
            with self.t.t.role():commit=self.reserve(row)
            for state in ('draft','cancelled'):
                with self.assertRaises(DatabaseError),transaction.atomic():
                    TradeOrderRevision.objects.create(order=row.order,version=2,state=state,customer_revision=row.customer_revision,fiscal_profile=row.fiscal_profile,
                        snapshot=row.snapshot,payable=row.payable,operation_key=uuid.uuid4(),payload_digest='a'*64,reason='Native bypass',created_by=self.f.owner)
            with self.assertRaises(DatabaseError),transaction.atomic(),connection.cursor() as c:c.execute('UPDATE wholesale_creditcommitment SET id=id')
            # Release has no rows yet: exercise its statement-level guard, not an empty UPDATE.
            with self.assertRaises(DatabaseError),transaction.atomic(),connection.cursor() as c:c.execute('TRUNCATE wholesale_creditrelease')
            nextrow=self.draft()
            with patch('wholesale.credit._current',return_value=(nextrow,nextrow.customer_revision)):
                with self.assertRaises(DatabaseError):self.reserve(nextrow)
            with self.assertRaises(DatabaseError):
                with patch('wholesale.credit.cancel_order',return_value=None):self.release(row)
            self.assertEqual(CreditRelease.objects.count(),0)
            try:
                with self.assertRaises(RuntimeError):MigrationExecutor(connection).migrate([('wholesale','0002_tradeorder_tradeorderrevision')])
            finally:MigrationExecutor(connection).migrate([('wholesale','0012_atomic_trade_refunds')])
            with self.t.t.role():self.release(row)
            original=copy.deepcopy(nextrow.snapshot);forged=copy.deepcopy(original);forged['totals']['payable']='1.00'
            with patch('wholesale.orders._calculate',return_value=(forged,nextrow.fiscal_profile)):bad=self.draft()
            with patch('wholesale.credit._current',return_value=(bad,bad.customer_revision)):
                with self.assertRaises(DatabaseError):self.reserve(bad)
            with self.assertRaises(DatabaseError):
                with patch('wholesale.credit.audit',return_value=None):self.reserve(nextrow)
            self.assertEqual(CreditCommitment.objects.count(),1)

    def test_independent_same_key_approval_one_source(self):
        with tenant_context(self.f.a):row=self.draft();args=self.args(row)
        barrier=Barrier(2)
        def worker(i):
            connections.close_all()
            try:
                with tenant_context(self.f.a):barrier.wait(timeout=15);return str(reserve_credit(self.f.owner.pk,**args).pk)
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:result=list(pool.map(worker,range(2)))
        self.assertEqual(result[0],result[1])
        with tenant_context(self.f.a):self.assertEqual(CreditCommitment.objects.count(),1)
