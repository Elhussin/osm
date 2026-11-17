import copy,uuid
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from psycopg import sql
from django.core.exceptions import ValidationError,PermissionDenied
from django.db import connection,connections,transaction,IntegrityError,ProgrammingError,close_old_connections
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase,SimpleTestCase,override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.models import AuditEvent
from access.services import assign_role,revoke_branch_access,transfer_ownership
from catalog.services import create_product,create_variant
from directory.db_roles import grant_tenant_runtime
from finance.models import JournalEntry,JournalCounter
from inventory.models import StockBalance,StockMovement,StockPosition,StockLot
from inventory.opening_posting import post_opening
from inventory.opening_review import opening_snapshot
from inventory.receiving import receive_stock
from inventory_tests import test_cost_setup as fixtures
from suppliers.services import save_supplier
from purchasing.models import PurchaseDraft,PurchaseRevision
from purchasing.services import save_draft,cancel_draft,draft_detail,preview_purchase
from purchasing.money import calculate
from workspace_tests.test_workspace import PASSWORD


def line(variant=None,**changes):
    return dict(variant_id=str(variant or uuid.uuid4()),unit='piece',quantity=3,unit_cost='1.005000',discount='0.02',
        tax_amount='0.45',vat_basis='cost',tax_evidence='Synthetic proposed evidence, not verification',zero_reason='',
        lot_code='',expires_on=None,serial='')|changes


class PurchaseMoneyTests(SimpleTestCase):
    def test_exact_rounding_discount_tax_cost_recoverable_and_pending(self):
        for basis,acquisition in (('cost','3.45'),('recoverable','3.00'),('pending',None)):
            rows,totals=calculate([line(vat_basis=basis)])
            self.assertEqual(rows[0]['amounts']['gross'],'3.02');self.assertEqual(totals['net'],'3.00')
            self.assertEqual(totals['payable'],'3.45');self.assertEqual(totals['acquisition'],acquisition)
        from decimal import localcontext
        with localcontext() as ctx:
            ctx.prec=2
            _,totals=calculate([line(quantity=1000000,unit_cost='0.000001',discount='0.00',tax_amount='0.00')])
            self.assertEqual(totals['net'],'1.00')

    def test_explicit_zero_unknown_rate_types_excess_discount_tax_and_capacity(self):
        for changes in ({'quantity':True},{'unit_cost':1.005},{'unit_cost':'1.005'},{'unit_cost':'NaN'},
            {'discount':'9.00'},{'tax_amount':None},{'vat_basis':[]},{'tax_evidence':'','vat_basis':'recoverable'},
            {'quantity':1000000,'unit_cost':'9999999999999999.999999'},
            {'unit_cost':'0.000000','discount':'0.00','tax_amount':'0.00'}, {'serial':True}):
            with self.subTest(changes=changes),self.assertRaises(ValidationError):calculate([line(**changes)])
        _,totals=calculate([line(unit_cost='0.000000',discount='0.00',tax_amount='0.00',zero_reason='Explicit free sample')])
        self.assertEqual(totals['payable'],'0.00')

    def test_duplicates_line_capacity_and_total_conservation(self):
        row=line()
        with self.assertRaises(ValidationError):calculate([row,row])
        with self.assertRaises(ValidationError):calculate([line() for _ in range(41)])
        rows,totals=calculate([line() for _ in range(40)])
        self.assertEqual(totals['payable'],'138.00');self.assertEqual(totals['acquisition'],'138.00')


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PurchaseDraftTests(TransactionTestCase):
    def setUp(self):
        self.core=fixtures.CostSetupTests();self.core.client=self.client
        self.addCleanup(self.core.doCleanups);self.core.setUp();self.f=self.core.f
        with tenant_context(self.f.a):
            self.supplier=save_supplier(self.f.owner.pk,code='PUR-SUP',expected_version=0,
                data=dict(name='Synthetic purchase supplier',phone='',email='',address='Synthetic commercial address',tax_reference='',active=True),
                operation_key=uuid.uuid4(),reason='Synthetic supplier setup').supplier

    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def values(self,**changes):
        return dict(branch_id=self.f.branch.pk,supplier_id=self.supplier.pk,expected_version=0,reference=' inv  001 ',
            invoice_on=timezone.localdate(),due_on=timezone.localdate()+timedelta(days=30),
            lines=[line(self.f.variant.pk)],operation_key=uuid.uuid4(),reason='HIDDEN_PURCHASE_REASON')|changes
    def save(self,**changes):return save_draft(self.f.owner.pk,**self.values(**changes))
    def cancel(self,row,**changes):
        row.draft.refresh_from_db()
        return cancel_draft(self.f.owner.pk,**(dict(branch_id=self.f.branch.pk,draft_id=row.draft_id,
            expected_version=row.draft.version,operation_key=uuid.uuid4(),reason='Synthetic cancellation')|changes))
    def effects(self):
        return (list(StockBalance.objects.order_by('pk').values_list('on_hand','reserved','version')),StockMovement.objects.count(),
            StockPosition.objects.count(),StockLot.objects.count(),JournalEntry.objects.count(),list(JournalCounter.objects.values_list('next_number',flat=True)))
    def counts(self):return (PurchaseDraft.objects.count(),PurchaseRevision.objects.count(),AuditEvent.objects.count(),self.effects())

    def test_saved_snapshot_revisions_cancel_replay_and_no_stock_or_financial_effects(self):
        with tenant_context(self.f.a):
            before=self.effects();values=self.values();first=save_draft(self.f.owner.pk,**values)
            self.assertEqual(first.data['facts']['reference'],'INV 001');self.assertEqual(first.data['totals']['acquisition'],'3.45')
            self.assertNotIn('base_price',str(first.data));self.assertEqual(first.data['rows'][0]['variant']['sku'],self.f.variant.sku)
            before_retry=self.counts()
            for changes in ({'reason':'Different intent'},{'reference':'DIFFERENT'},
                {'lines':[line(self.f.variant.pk,unit_cost='2.000000')]}):
                with self.assertRaises(ValidationError):save_draft(self.f.owner.pk,**(values|changes))
                self.assertEqual(self.counts(),before_retry)
            second=self.save(draft_id=first.draft_id,expected_version=1,reference='INV/002')
            cancelled=self.cancel(second);self.assertEqual(cancelled.state,'cancelled')
            self.assertEqual(save_draft(self.f.owner.pk,**values).pk,first.pk)
            with self.assertRaises(ValidationError):self.save(draft_id=first.draft_id,expected_version=3)
            detail=draft_detail(self.f.owner.pk,branch_id=self.f.branch.pk,draft_id=first.draft_id,version=1)
            self.assertEqual(detail['data']['facts']['reference'],'INV 001');self.assertEqual(detail['current_state'],'cancelled')
            self.assertNotIn('operation_key',str(detail));self.assertNotIn('HIDDEN_PURCHASE_REASON',str(detail))
            self.assertEqual(self.effects(),before)

    def test_invalid_stale_parent_unit_tracking_and_transaction_rollback(self):
        with tenant_context(self.f.a):
            first=self.save();before=self.counts()
            for changes in ({'expected_version':True},{'due_on':timezone.localdate()-timedelta(days=1)},
                {'currency':'USD'},{'lines':[line(self.f.variant.pk,unit='box')]},
                {'lines':[line(self.f.variant.pk,serial='ILLEGAL')]},{'reference':''},
                {'draft_id':first.draft_id,'expected_version':0},{'reason':'bad\x00reason'}):
                with self.subTest(changes=changes),self.assertRaises(ValidationError):self.save(**changes)
                self.assertEqual(self.counts(),before)
            with patch('purchasing.services.audit',side_effect=RuntimeError('Synthetic audit failure')),self.assertRaises(RuntimeError):
                self.save(reference='ROLLBACK')
            self.assertEqual(self.counts(),before)
            with patch('purchasing.services._seal',side_effect=RuntimeError('Synthetic completion failure')),self.assertRaises(RuntimeError):
                self.save(draft_id=first.draft_id,expected_version=1)
            self.assertEqual(self.counts(),before)
            for target in ('purchasing.services.audit','purchasing.services._seal'):
                with patch(target,side_effect=RuntimeError('Synthetic cancellation failure')),self.assertRaises(RuntimeError):self.cancel(first)
                self.assertEqual(self.counts(),before);first.draft.refresh_from_db()
                self.assertEqual((first.draft.state,first.draft.version),('draft',1))

    def test_supplier_disable_historical_replay_cancellation_and_stale_preview(self):
        with tenant_context(self.f.a):
            values=self.values();first=save_draft(self.f.owner.pk,**values)
            save_supplier(self.f.owner.pk,supplier_id=self.supplier.pk,expected_version=1,
                data=self.supplier.data|{'active':False},operation_key=uuid.uuid4(),reason='Synthetic inactive supplier')
            self.assertEqual(save_draft(self.f.owner.pk,**values).pk,first.pk)
            with self.assertRaises(ValidationError):self.save()
            result=preview_purchase(self.f.owner.pk,branch_id=self.f.branch.pk,draft_id=first.draft_id,expected_version=1)
            self.assertIn('supplier_changed',result['blockers']);self.assertFalse(result['can_post'])
            self.cancel(first)

    def test_owner_accountant_superuser_branch_tenant_and_withdrawal_before_lookup(self):
        with tenant_context(self.f.a):
            values=self.values();first=save_draft(self.f.owner.pk,**values)
            self.f.cashier.is_superuser=True;self.f.cashier.save(update_fields=['is_superuser'])
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):
                save_draft(self.f.cashier.pk,**values)
            self.assertFalse(any('purchasing_purchase' in q['sql'] for q in queries))
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
            detail=draft_detail(self.f.cashier.pk,branch_id=self.f.branch.pk,draft_id=first.draft_id)
            self.assertEqual(detail['version'],1)
            with self.assertRaises(PermissionDenied):save_draft(self.f.cashier.pk,**values)
            revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):
                draft_detail(self.f.cashier.pk,branch_id=self.f.branch.pk,draft_id=first.draft_id)
            self.assertFalse(any('purchasing_purchase' in q['sql'] for q in queries))
            transfer_ownership(self.f.owner.pk,new_owner_id=self.f.cashier.pk,password=PASSWORD)
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):save_draft(self.f.owner.pk,**values)
            self.assertFalse(any('purchasing_purchase' in q['sql'] for q in queries))
            with self.assertRaises(ValidationError):save_draft(self.f.cashier.pk,**values)
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):save_draft(self.f.owner.pk,**values)

    def test_preview_unknown_opening_pending_tax_then_known_moving_average_without_writes(self):
        with tenant_context(self.f.a):
            first=self.save();before=self.counts()
            result=preview_purchase(self.f.owner.pk,branch_id=self.f.branch.pk,draft_id=first.draft_id,expected_version=1)
            self.assertIn('opening_coverage_required',result['blockers']);self.assertIsNone(result['projections'][0]['projected_value'])
            self.assertEqual(self.counts(),before)
            self.core.save(account_codes=self.core.codes|{'input_vat':None});snap=opening_snapshot(self.f.owner.pk,branch_id=self.f.branch.pk,effective_on=timezone.localdate())
            post_opening(self.f.owner.pk,branch_id=self.f.branch.pk,effective_on=timezone.localdate(),snapshot=snap,
                values=[dict(variant_id=str(self.f.variant.pk),value='17.03',zero_reason='')],operation_key=uuid.uuid4(),reason='Synthetic approved pool')
            before=self.counts();result=preview_purchase(self.f.owner.pk,branch_id=self.f.branch.pk,draft_id=first.draft_id,expected_version=1)
            self.assertEqual((result['projections'][0]['projected_quantity'],result['projections'][0]['projected_value'],result['projections'][0]['projected_average']),(5,'20.48','4.096000'))
            self.assertEqual(result['blockers'],['operating_purchase_writer_pending']);self.assertFalse(result['can_post']);self.assertFalse(result['tax_verified'])
            self.assertEqual(self.counts(),before)
            second=self.save(draft_id=first.draft_id,expected_version=1,lines=[line(self.f.variant.pk,vat_basis='pending')])
            result=preview_purchase(self.f.owner.pk,branch_id=self.f.branch.pk,draft_id=second.draft_id,expected_version=2)
            self.assertIsNone(result['data']['totals']['acquisition']);self.assertIn('tax_basis_unresolved',result['blockers'])
            with self.assertRaises(ValidationError):preview_purchase(self.f.owner.pk,branch_id=self.f.branch.pk,draft_id=second.draft_id,expected_version=1)
            third=self.save(draft_id=first.draft_id,expected_version=2,lines=[line(self.f.variant.pk,vat_basis='recoverable')])
            result=preview_purchase(self.f.owner.pk,branch_id=self.f.branch.pk,draft_id=third.draft_id,expected_version=3)
            self.assertIn('input_vat_account_required',result['blockers']);self.assertEqual(result['projections'][0]['projected_value'],'20.03')

    def test_serials_not_reserved_by_drafts_live_conflicts_and_empty_stock_projection(self):
        with tenant_context(self.f.a):
            product=create_product(self.f.owner.pk,code_value='PUR-DEVICE',name='Synthetic device',kind='device')
            variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='PUR-DEVICE',unit='piece',base_price='999',specifications={'specification':'Synthetic'})
            rows=[line(variant.pk,quantity=1,serial='PUR-SN1'),line(variant.pk,quantity=1,serial='PUR-SN2')]
            values=self.values(lines=rows);first=save_draft(self.f.owner.pk,**values);second=self.save(lines=rows)
            self.assertFalse(StockPosition.objects.filter(variant=variant).exists())
            preview=preview_purchase(self.f.owner.pk,branch_id=self.f.branch.pk,draft_id=first.draft_id,expected_version=1)
            self.assertEqual(preview['projections'][0]['projected_quantity'],2);self.assertEqual(preview['duplicate_branch_drafts'],1)
            receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=variant.pk,quantity=1,serial='PUR-SN1',
                operation_key=uuid.uuid4(),reason='Synthetic identity consumed elsewhere')
            before=self.counts();self.assertEqual(save_draft(self.f.owner.pk,**values).pk,first.pk)
            preview=preview_purchase(self.f.owner.pk,branch_id=self.f.branch.pk,draft_id=first.draft_id,expected_version=1)
            self.assertIn('item_or_tracking_unavailable',preview['blockers']);self.assertEqual(self.counts(),before)
            with self.assertRaises(ValidationError):self.save(lines=rows)
            self.cancel(second)

    def parallel(self,functions):
        barrier=Barrier(len(functions));company=self.f.a
        def worker(fn):
            close_old_connections()
            try:
                with tenant_context(company):
                    barrier.wait(timeout=30)
                    try:return ('ok',fn().pk)
                    except ValidationError:return ('conflict',None)
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=len(functions)) as executor:return list(executor.map(worker,functions))

    def test_independent_same_key_competing_revisions_and_cancel_replay(self):
        with tenant_context(self.f.a):
            values=self.values();results=self.parallel([lambda:save_draft(self.f.owner.pk,**values)]*2)
            self.assertEqual(results[0],results[1]);self.assertEqual(PurchaseDraft.objects.count(),1)
            first=PurchaseRevision.objects.get();a=self.values(draft_id=first.draft_id,expected_version=1);b=a|{'operation_key':uuid.uuid4(),'reference':'OTHER'}
            results=self.parallel([lambda:save_draft(self.f.owner.pk,**a),lambda:save_draft(self.f.owner.pk,**b)])
            self.assertEqual(sorted(r[0] for r in results),['conflict','ok'])
            first.draft.refresh_from_db();key=uuid.uuid4();version=first.draft.version
            cancelled=self.cancel(first,operation_key=key)
            replay=cancel_draft(self.f.owner.pk,branch_id=self.f.branch.pk,draft_id=first.draft_id,expected_version=version,operation_key=key,reason='Synthetic cancellation')
            self.assertEqual(replay.pk,cancelled.pk)

    def test_sql_immutability_orphan_revision_null_and_total_snapshot_controls(self):
        with tenant_context(self.f.a):
            first=self.save();before=self.counts()
            for action in (lambda:PurchaseRevision.objects.filter(pk=first.pk).update(reason='forged'),
                lambda:PurchaseDraft.objects.filter(pk=first.draft_id).update(version=3),
                lambda:PurchaseRevision.objects.filter(pk=first.pk).delete()):
                with self.assertRaises(IntegrityError),transaction.atomic():action()
            for mutate in (lambda d:d['totals'].update(payable='0.00'),lambda d:d['rows'][0].update(unit_cost=None),
                lambda d:d['supplier'].update(name='forged'),lambda d:d['rows'][0]['variant'].update(sku='FORGED')):
                data=copy.deepcopy(first.data);mutate(data)
                with self.assertRaises(IntegrityError),transaction.atomic():
                    PurchaseDraft.objects.filter(pk=first.draft_id).update(version=2)
                    PurchaseRevision.objects.create(draft_id=first.draft_id,version=2,state='draft',data=data,
                        operation_key=uuid.uuid4(),payload_digest='a'*64,reason='Raw invalid',created_by_id=self.f.owner.pk)
            with self.assertRaises(IntegrityError),transaction.atomic():
                PurchaseDraft.objects.create(branch_id=self.f.branch.pk,supplier=self.supplier,created_by_id=self.f.owner.pk)
                with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
            self.assertEqual(self.counts(),before)

    def test_restricted_runtime_positive_create_update_cancel_and_forbidden_history_edits(self):
        with tenant_context(self.f.a):
            role='qa_purchase_'+uuid.uuid4().hex[:12]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)));grant_tenant_runtime(cursor,self.f.a.schema_name,role)
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    first=self.save();second=self.save(draft_id=first.draft_id,expected_version=1);self.cancel(second)
                for statement in ('DELETE FROM purchasing_purchasedraft WHERE false','UPDATE purchasing_purchaserevision SET reason=reason WHERE false'):
                    with self.assertRaises(ProgrammingError),transaction.atomic(),connection.cursor() as cursor:
                        cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)));cursor.execute(statement)
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)));cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_additive_guards_preserve_existing_revision_and_materialized_history(self):
        with tenant_context(self.f.a):
            first=self.save();before=self.counts();data=copy.deepcopy(first.data)
            MigrationExecutor(connection).migrate([('purchasing','0001_initial')])
            try:self.assertEqual(self.counts(),before)
            finally:MigrationExecutor(connection).migrate([('inventory','0013_opening_value_event_guards')])
            self.assertEqual(self.counts(),before);first.refresh_from_db();self.assertEqual(first.data,data)
            for version in range(1,21):self.save(draft_id=first.draft_id,expected_version=version,reference=f'REV-{version}')
            before=self.counts();one=draft_detail(self.f.owner.pk,branch_id=self.f.branch.pk,draft_id=first.draft_id)
            two=draft_detail(self.f.owner.pk,branch_id=self.f.branch.pk,draft_id=first.draft_id,page=2)
            self.assertEqual((len(one['history']),len(two['history'])),(20,1))
            with CaptureQueriesContext(connection) as queries:repr(one);repr(two)
            self.assertEqual(len(queries),0);self.assertEqual(self.counts(),before)
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('public.purchasing_purchasedraft')");self.assertIsNone(cursor.fetchone()[0])
