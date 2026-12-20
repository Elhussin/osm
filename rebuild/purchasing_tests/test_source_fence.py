"""Purchase history must never be a standing physical-write permission."""
import uuid
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from contextlib import contextmanager
from psycopg import sql
from django.core.exceptions import PermissionDenied
from django.db import connection, connections, close_old_connections, transaction, IntegrityError, DatabaseError
from django.db.migrations.executor import MigrationExecutor
from django.db.models import F
from django.test import TransactionTestCase, override_settings
from django_tenants.utils import tenant_context
from directory.db_roles import grant_tenant_runtime
from inventory.models import StockBalance, StockPosition, StockMovement, CostPool, CostValueEvent
from finance.models import JournalEntry, JournalOperation
from purchasing.models import PurchaseInvoice, PurchaseInvoiceLine, PurchasePostingClaim
from purchasing.posting import post_combined_purchase, reverse_combined_purchase
from purchasing.services import save_draft
from purchasing_tests import test_posting as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PurchaseSourceFenceTests(TransactionTestCase):
    def setUp(self):
        self.p=fixtures.CombinedPurchasePostingTests();self.p.client=self.client
        self.addCleanup(self.p.doCleanups);self.p.setUp();self.f=self.p.f

    def tearDown(self):
        connection.set_schema_to_public();super().tearDown()

    def post(self,lines=None):
        draft=save_draft(self.f.owner.pk,**self.p.draft_values(**({'lines':lines} if lines else {})))
        return post_combined_purchase(self.f.owner.pk,branch_id=self.f.branch.pk,draft_id=draft.draft_id,
            expected_version=draft.version,operation_key=uuid.uuid4(),reason='Synthetic purchase source fence')

    @contextmanager
    def role(self):
        name='qa_purchase_fence_'+uuid.uuid4().hex[:8]
        with connection.cursor() as c:
            c.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(name)))
            grant_tenant_runtime(c,self.f.a.schema_name,name)
            c.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(name)))
            c.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(name)))
        try:
            with transaction.atomic(),connection.cursor() as c:
                c.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(name)));yield
        finally:
            with connection.cursor() as c:
                c.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(name)))
                c.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(name)))

    def test_posted_purchase_cannot_authorize_unsourced_balance_change(self):
        with tenant_context(self.f.a):
            self.post([fixtures.purchase_line(self.f.variant.pk,quantity=1,unit_cost='10.000000',tax_amount='1.50')])
            before=list(StockBalance.objects.order_by('pk').values())
            with self.role(),transaction.atomic():
                try:
                    with self.assertRaises(IntegrityError),transaction.atomic():
                        StockBalance.objects.filter(branch=self.f.branch,variant=self.f.variant).update(on_hand=F('on_hand')+1,version=F('version')+1)
                finally:
                    transaction.set_rollback(True)  # unexpected acceptance also leaves no damaged QA source
            self.assertEqual(before,list(StockBalance.objects.order_by('pk').values()))

    def test_cashier_and_foreign_tenant_cannot_post_or_correct_source(self):
        with tenant_context(self.f.a):
            draft=save_draft(self.f.owner.pk,**self.p.draft_values())
            with self.assertRaises(PermissionDenied):
                post_combined_purchase(self.f.cashier.pk,branch_id=self.f.branch.pk,draft_id=draft.draft_id,
                    expected_version=draft.version,operation_key=uuid.uuid4(),reason='Denied cashier purchase')
            self.assertEqual(PurchasePostingClaim.objects.count(),0)
            invoice=post_combined_purchase(self.f.owner.pk,branch_id=self.f.branch.pk,draft_id=draft.draft_id,
                    expected_version=draft.version,operation_key=uuid.uuid4(),reason='Authorized purchase')
            with self.assertRaises(PermissionDenied):
                reverse_combined_purchase(self.f.cashier.pk,branch_id=self.f.branch.pk,purchase_id=invoice.pk,
                    operation_key=uuid.uuid4(),reason='Denied cashier correction')
            self.assertEqual(PurchasePostingClaim.objects.count(),1)
        with tenant_context(self.f.b),self.assertRaises(PermissionDenied):
            post_combined_purchase(self.f.owner.pk,branch_id=self.f.branch.pk,draft_id=draft.draft_id,
                    expected_version=draft.version,operation_key=uuid.uuid4(),reason='Denied cross-company purchase')

    def test_limited_runtime_nested_tracked_receipt_correction_and_late_mutation_denials(self):
        with tenant_context(self.f.a),self.role(),transaction.atomic():
            invoice=self.post()  # actual plain, lot and serial receipt, inside savepoints
            self.assertEqual(invoice.lines.count(),3)
            with connection.cursor() as c:
                c.execute('SELECT pg_current_xact_id()::text');xid=c.fetchone()[0]
            self.assertEqual(PurchasePostingClaim.objects.get(invoice=invoice).transaction_id,xid)
            for model in (StockBalance,StockPosition):
                with self.subTest(model=model.__name__),self.assertRaises(IntegrityError),transaction.atomic():
                    model.objects.filter(branch=self.f.branch,variant=self.p.cl_variant).update(
                        on_hand=F('on_hand')+10,version=F('version')+1)
            line=invoice.lines.order_by('line_number').first()
            values=PurchaseInvoiceLine.objects.filter(pk=line.pk).values().get()
            values.update(id=uuid.uuid4(),line_number=4)
            with self.assertRaises(IntegrityError),transaction.atomic():
                PurchaseInvoiceLine.objects.create(**values)
            movement=StockMovement.objects.filter(purchase_line=line).values().get()
            movement['id']=uuid.uuid4()
            with self.assertRaises(IntegrityError),transaction.atomic():
                StockMovement.objects.create(**movement)
            # Even accidental caller INSERT grants cannot manufacture native provenance.
            with self.assertRaises(IntegrityError),transaction.atomic():
                PurchasePostingClaim.objects.create(invoice_id=uuid.uuid4(),transaction_id=xid)
            for query in (
                'UPDATE purchasing_purchasepostingclaim SET transaction_id=transaction_id',
                'DELETE FROM purchasing_purchasepostingclaim',
                'TRUNCATE purchasing_purchasepostingclaim',
            ):
                with self.subTest(query=query),self.assertRaises(DatabaseError),transaction.atomic(),connection.cursor() as c:
                    c.execute(query)
            inverse=reverse_combined_purchase(self.f.owner.pk,branch_id=self.f.branch.pk,
                purchase_id=invoice.pk,operation_key=uuid.uuid4(),reason='Synthetic saved source correction')
            self.assertEqual(inverse.total,invoice.total)
            self.assertEqual(PurchasePostingClaim.objects.count(),2)
            self.assertEqual(StockBalance.objects.get(branch=self.f.branch,variant=self.p.cl_variant).on_hand,0)

    def test_late_failure_and_incomplete_source_roll_back_every_effect(self):
        with tenant_context(self.f.a):
            models=(PurchaseInvoice,PurchaseInvoiceLine,PurchasePostingClaim,StockBalance,StockPosition,
                    StockMovement,CostPool,CostValueEvent,JournalEntry,JournalOperation)
            def snapshot():
                return [list(m.objects.order_by('pk').values()) for m in models]
            before=snapshot()
            # Fails after value seal, stock and JE, proving the entire service rolls back.
            with patch('purchasing.posting.audit',side_effect=RuntimeError('synthetic late failure')):
                with self.assertRaisesRegex(RuntimeError,'synthetic late failure'):
                    self.post()
            self.assertEqual(before,snapshot())
            invoice=self.post()
            before=snapshot()
            values=PurchaseInvoice.objects.filter(pk=invoice.pk).values().get()
            values.update(id=uuid.uuid4(),reverses_id=invoice.pk,operation_key=uuid.uuid4(),
                          reference='REV-'+invoice.reference,normalized_reference='REV-'+invoice.normalized_reference)
            with self.role(),self.assertRaises(IntegrityError),transaction.atomic():
                PurchaseInvoice.objects.create(**values)
                with connection.cursor() as c:
                    c.execute('SET CONSTRAINTS purchasing_source_complete IMMEDIATE')
            self.assertEqual(before,snapshot())

    def test_independent_duplicate_requests_capture_one_actual_source(self):
        with tenant_context(self.f.a):
            draft=save_draft(self.f.owner.pk,**self.p.draft_values())
            key=uuid.uuid4();barrier=Barrier(2);company=self.f.a
            def worker(_):
                close_old_connections()
                try:
                    with tenant_context(company):
                        barrier.wait(timeout=30)
                        return post_combined_purchase(self.f.owner.pk,branch_id=self.f.branch.pk,
                            draft_id=draft.draft_id,expected_version=draft.version,operation_key=key,
                            reason='Concurrent actual purchase').pk
                finally:
                    connections.close_all()
            with ThreadPoolExecutor(max_workers=2) as pool:
                results=list(pool.map(worker,range(2)))
            self.assertEqual(results[0],results[1])
            self.assertEqual(PurchaseInvoice.objects.count(),1)
            self.assertEqual(PurchasePostingClaim.objects.count(),1)
            self.assertEqual(CostValueEvent.objects.filter(purchase_id=results[0],sealed=True).count(),1)

    def test_additive_migration_preserves_genuine_old_purchase_without_claim_backfill(self):
        from finance_tests.stage import applied_schema_publisher
        previous=('purchasing','0003_purchaseinvoice_purchaseinvoiceline_and_more')
        latest=('purchasing','0004_transaction_bound_source')
        with tenant_context(self.f.a):
            MigrationExecutor(connection).migrate([previous])
            try:
                # Real old financial/physical writer; only the two new absent constraint
                # flushes are disabled, never any existing value or finance guard.
                with applied_schema_publisher(),patch('purchasing.posting._begin_purchase_source'),patch('purchasing.posting._complete_purchase_source'):
                    invoice=self.post([fixtures.purchase_line(self.f.variant.pk,quantity=1)])
                saved=list(PurchaseInvoice.objects.order_by('pk').values())
            finally:
                executor=MigrationExecutor(connection);executor.migrate(executor.loader.graph.leaf_nodes())
            self.assertEqual(saved,list(PurchaseInvoice.objects.order_by('pk').values()))
            self.assertEqual(PurchasePostingClaim.objects.count(),0)
            with self.assertRaisesRegex(RuntimeError,'Refuse lossy'),transaction.atomic():
                MigrationExecutor(connection).migrate([previous])
            inverse=reverse_combined_purchase(self.f.owner.pk,branch_id=self.f.branch.pk,
                purchase_id=invoice.pk,operation_key=uuid.uuid4(),reason='Correct genuine pre-fence receipt')
            self.assertEqual(inverse.reverses_id,invoice.pk)
            self.assertEqual(PurchasePostingClaim.objects.count(),1)
