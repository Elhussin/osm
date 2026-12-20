import copy
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from psycopg import sql
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, connections, transaction, IntegrityError, ProgrammingError, close_old_connections
from django.db.models import F
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.models import AuditEvent
from access.services import assign_role, revoke_branch_access, create_branch, transfer_ownership
from catalog.services import create_product,create_variant
from directory.db_roles import grant_tenant_runtime
from finance.models import JournalEntry, JournalLine, JournalCounter
from finance.journals import reverse_journal
from finance.setup_services import change_account, change_period
from inventory.models import CostOpening, CostOpeningLine, StockBalance, StockPosition, StockMovement
from inventory.opening_posting import post_opening, reverse_opening, active_opening
from inventory.opening_review import opening_snapshot
from inventory.receiving import receive_stock
from inventory.reservations import reserve_stock
from inventory_tests import test_cost_setup as fixtures
from workspace_tests.test_workspace import PASSWORD


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class OpeningPostingTests(TransactionTestCase):
    def setUp(self):
        self.core=fixtures.CostSetupTests();self.core.client=self.client
        self.addCleanup(self.core.doCleanups);self.core.setUp();self.f=self.core.f
        with tenant_context(self.f.a):self.core.save()

    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    def values(self,**changes):
        snap=opening_snapshot(self.f.owner.pk,branch_id=self.f.branch.pk,effective_on=timezone.localdate())
        return dict(branch_id=self.f.branch.pk,effective_on=timezone.localdate(),snapshot=snap,
            values=[dict(variant_id=r['variant_id'],value='17.03',zero_reason='') for r in snap['lines']],
            operation_key=uuid.uuid4(),reason='Synthetic approved opening')|changes

    def post(self,**changes):return post_opening(self.f.owner.pk,**self.values(**changes))

    def reverse(self,row,**changes):
        return reverse_opening(self.f.owner.pk,**(dict(branch_id=self.f.branch.pk,opening_id=row.pk,
            effective_on=timezone.localdate(),operation_key=uuid.uuid4(),reason='Synthetic correction')|changes))

    def counts(self):
        return (CostOpening.objects.count(),CostOpeningLine.objects.count(),AuditEvent.objects.count(),
            JournalEntry.objects.count(),JournalLine.objects.count(),list(JournalCounter.objects.values_list('next_number',flat=True)),
            list(StockBalance.objects.order_by('pk').values_list('on_hand','reserved','version')),StockMovement.objects.count())

    def test_atomic_source_value_journal_seal_replay_correction_and_resume(self):
        with tenant_context(self.f.a):
            values=self.values();stock=self.counts()[-2:];row=post_opening(self.f.owner.pk,**values)
            self.assertTrue(row.sealed);self.assertEqual(row.total,row.posted_entry.total_debit)
            self.assertEqual(str(row.total),'17.03');self.assertEqual(row.lines.get().quantity,2)
            entry=row.posted_entry
            self.assertEqual(list(entry.lines.order_by('position').values_list('debit','credit')),
                [(row.total,0),(0,row.total)])
            self.assertEqual(self.counts()[-2:],stock)
            before=self.counts();self.assertEqual(post_opening(self.f.owner.pk,**values).pk,row.pk);self.assertEqual(self.counts(),before)
            with self.assertRaises(ValidationError):self.post()
            with self.assertRaises(ValidationError):post_opening(self.f.owner.pk,**(values|{'reason':'Changed intent'}))
            with self.assertRaises(ValidationError):reverse_journal(self.f.owner.pk,entry_id=entry.pk,
                entry_date=timezone.localdate(),operation_key=uuid.uuid4(),reason='Denied generic reverse')
            correction_values=dict(operation_key=uuid.uuid4())
            correction=self.reverse(row,**correction_values);self.assertTrue(correction.sealed)
            self.assertEqual(correction.posted_entry.reverses_id,entry.pk);self.assertIsNone(active_opening(row.branch_id))
            before=self.counts();self.assertEqual(self.reverse(row,**correction_values).pk,correction.pk);self.assertEqual(self.counts(),before)
            self.assertEqual(post_opening(self.f.owner.pk,**values).pk,row.pk)
            with self.assertRaises(ValidationError):self.reverse(row)
            receive_stock(self.f.owner.pk,branch_id=row.branch_id,variant_id=self.f.variant.pk,quantity=1,
                operation_key=uuid.uuid4(),reason='Synthetic stock resumed')
            self.assertEqual(StockBalance.objects.get(branch_id=row.branch_id).on_hand,3)
            new=self.post();self.assertNotEqual(new.pk,row.pk)

    def test_tracked_pool_freezes_positions_and_movement_but_other_branch_stays_operational(self):
        with tenant_context(self.f.a):
            product=create_product(self.f.owner.pk,code_value='OPEN-SERIAL',name='Synthetic device',kind='device')
            variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='OPEN-SERIAL',unit='piece',
                base_price='999',specifications={'specification':'Synthetic'})
            receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=variant.pk,quantity=1,serial='QA-OPEN-SERIAL',
                operation_key=uuid.uuid4(),reason='Synthetic tracked stock')
            other=create_branch(self.f.owner.pk,code='OPEN-OTHER',name='Synthetic unvalued branch')
            row=self.post();self.assertEqual(row.lines.count(),2)
            for action in (lambda:StockPosition.objects.filter(branch=self.f.branch).update(version=F('version')+1),
                lambda:StockMovement.objects.filter(branch=self.f.branch).update(delta=F('delta'))):
                with self.assertRaises(IntegrityError),transaction.atomic():action()
            receive_stock(self.f.owner.pk,branch_id=other.pk,variant_id=self.f.variant.pk,quantity=1,
                operation_key=uuid.uuid4(),reason='Synthetic unvalued branch still works')
            self.assertEqual(StockBalance.objects.get(branch=other).on_hand,1)
            self.reverse(row)

    def test_zero_opening_and_correction_are_sources_without_fake_journal(self):
        with tenant_context(self.f.a):
            values=self.values();values['values'][0].update(value='0.00',zero_reason='Explicit approved synthetic free stock')
            before=JournalEntry.objects.count();row=post_opening(self.f.owner.pk,**values)
            self.assertEqual(row.total,0);self.assertTrue(row.sealed);self.assertFalse(JournalEntry.objects.filter(cost_opening=row).exists())
            with self.assertRaises(IntegrityError),transaction.atomic():
                type(self.f.period).objects.filter(pk=self.f.period.pk).update(state='void')
            correction=self.reverse(row);self.assertTrue(correction.sealed);self.assertEqual(JournalEntry.objects.count(),before)
            with self.assertRaises(IntegrityError),transaction.atomic():
                type(self.f.period).objects.filter(pk=self.f.period.pk).update(state='void')

    def test_faults_rollback_source_lines_journal_counter_audit_and_fence(self):
        with tenant_context(self.f.a):
            for target in ('inventory.opening_posting.audit','inventory.opening_posting._journal','inventory.opening_posting._complete'):
                before=self.counts();values=self.values()
                with patch(target,side_effect=RuntimeError('Synthetic fault')),self.assertRaises(RuntimeError):
                    post_opening(self.f.owner.pk,**values)
                self.assertEqual(self.counts(),before);self.assertIsNone(active_opening(self.f.branch.pk))
                row=post_opening(self.f.owner.pk,**values);before=self.counts()
                with patch(target,side_effect=RuntimeError('Synthetic correction fault')),self.assertRaises(RuntimeError):self.reverse(row)
                self.assertEqual(self.counts(),before);self.assertEqual(active_opening(row.branch_id).pk,row.pk)
                self.reverse(row)

    def test_active_stock_raw_and_service_paths_and_setup_are_fenced(self):
        with tenant_context(self.f.a):
            row=self.post();before=self.counts()
            actions=[lambda:StockBalance.objects.filter(branch_id=row.branch_id).update(version=F('version')+1),
                lambda:StockBalance.objects.filter(branch_id=row.branch_id).delete(),
                lambda:reserve_stock(self.f.owner.pk,branch_id=row.branch_id,variant_id=self.f.variant.pk,quantity=1,
                    operation_key=uuid.uuid4(),reason='Denied valued reservation'),lambda:self.core.block(1)]
            for action in actions:
                with self.assertRaises(IntegrityError),transaction.atomic():action()
                self.assertEqual(self.counts(),before)
            with self.assertRaises(ValidationError):
                receive_stock(self.f.owner.pk,branch_id=row.branch_id,variant_id=self.f.variant.pk,quantity=1,
                    operation_key=uuid.uuid4(),reason='Denied valued receipt')
            self.assertEqual(self.counts(),before)
            self.reverse(row);self.core.block(1)

    def test_scope_stale_source_and_ownership_replay_denied_before_lookup(self):
        with tenant_context(self.f.a):
            values=self.values();row=post_opening(self.f.owner.pk,**values)
            self.f.cashier.is_superuser=True;self.f.cashier.save(update_fields=['is_superuser'])
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
            for actor,branch in ((self.f.cashier.pk,self.f.branch.pk),(self.f.owner.pk,uuid.uuid4())):
                with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):
                    post_opening(actor,**(values|{'branch_id':branch}))
                self.assertFalse(any('inventory_costopening' in q['sql'].lower() for q in queries))
            transfer_ownership(self.f.owner.pk,new_owner_id=self.f.cashier.pk,password=PASSWORD)
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):post_opening(self.f.owner.pk,**values)
            self.assertFalse(any('inventory_costopening' in q['sql'].lower() for q in queries))
            with self.assertRaises(ValidationError):post_opening(self.f.cashier.pk,**values)
            transfer_ownership(self.f.cashier.pk,new_owner_id=self.f.owner.pk,password=PASSWORD)
            revoke_branch_access(self.f.owner.pk,user_id=self.f.owner.pk,branch_id=self.f.branch.pk)
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):post_opening(self.f.owner.pk,**values)
            self.assertFalse(any('inventory_costopening' in q['sql'].lower() for q in queries))
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):post_opening(self.f.owner.pk,**values)

    def test_correction_preserves_original_cost_and_disabled_accounts(self):
        with tenant_context(self.f.a):
            row=self.post()
            change_account(self.f.owner.pk,account_id=self.core.accounts['inventory_asset'].pk,action='disable',
                expected_version=1,operation_key=uuid.uuid4(),reason='Synthetic inactive original')
            correction=self.reverse(row)
            self.assertEqual(correction.posted_entry.lines.get(position=1).account_id,self.core.accounts['inventory_asset'].pk)
            self.assertEqual(correction.lines.get().value,row.lines.get().value)

    def test_http_readiness_frozen_and_generic_journal_reverse_denied(self):
        self.f.login()
        with tenant_context(self.f.a):row=self.post();entry_id=row.posted_entry.pk
        page=self.f.client.get('/inventory/cost-setup/'+str(self.f.branch.pk)+'/',HTTP_HOST='a.r05.test')
        self.assertEqual(page.status_code,200);self.assertContains(page,'حركات المخزون والحجز')
        self.assertIsNone(page.context['setup_form']);self.assertFalse(page.context['data']['opening_required'])
        self.assertFalse(page.context['data']['can_value'])
        # Resolve the real named routes so this test is independent of URL spelling.
        from django.urls import reverse
        page=self.f.client.get(reverse('journal-entry',args=[entry_id]),HTTP_HOST='a.r05.test')
        self.assertEqual(page.status_code,200);self.assertFalse(page.context['can_reverse'])
        denied=self.f.client.post(reverse('journal-reverse',args=[entry_id]),{},HTTP_HOST='a.r05.test')
        self.assertEqual(denied.status_code,403)
        with tenant_context(self.f.a):self.reverse(row)
        page=self.f.client.get('/inventory/cost-setup/'+str(self.f.branch.pk)+'/',HTTP_HOST='a.r05.test')
        self.assertIsNotNone(page.context['setup_form']);self.assertTrue(page.context['data']['opening_required'])

    def test_additive_guards_preserve_existing_stock_setup_and_public_absence(self):
        with tenant_context(self.f.a):
            before=self.core.counts();snapshot=copy.deepcopy(self.core.status()['configuration'])
            MigrationExecutor(connection).migrate([('inventory','0008_costopening_costopeningline_and_more'),
                ('finance','0014_journalentry_cost_opening_and_more'),('sales','0039_negative_rounding_invoice_guard')])
            try:self.assertEqual(self.core.counts(),before)
            finally:MigrationExecutor(connection).migrate([('inventory','0024_standalone_issue_cost')])
            self.assertEqual(self.core.counts(),before);self.assertEqual(self.core.status()['configuration'],snapshot)
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('public.inventory_costopening')");self.assertIsNone(cursor.fetchone()[0])
            row=self.post();self.assertTrue(row.sealed);self.reverse(row)

    def test_sql_immutable_orphans_mismatches_and_late_lines(self):
        with tenant_context(self.f.a):
            row=self.post();line=row.lines.get()
            for action in (lambda:CostOpening.objects.filter(pk=row.pk).update(reason='forged'),
                lambda:CostOpeningLine.objects.filter(pk=line.pk).update(value='1.00'),
                lambda:CostOpening.objects.filter(pk=row.pk).delete(),
                lambda:CostOpeningLine.objects.create(opening=row,variant_id=line.variant_id,quantity=2,value='17.03')):
                with self.assertRaises(IntegrityError),transaction.atomic():action()
            self.reverse(row)
            values=self.values();proposal=copy.deepcopy(row.snapshot)
            proposal['snapshot']=values['snapshot'];proposal['reason']=values['reason']
            before=self.counts()
            for mutate in (
                lambda s:s['snapshot'].update(actor_id=str(self.f.cashier.pk)),
                lambda s:s['snapshot'].update(setup_version=999),
                lambda s:s['snapshot']['lines'][0].update(on_hand=999),
                lambda s:s.update(total='1.00')):
                forged=copy.deepcopy(proposal);mutate(forged)
                with self.assertRaises(IntegrityError),transaction.atomic():
                    CostOpening.objects.create(branch=row.branch,setup=row.setup,day=row.day,period=row.period,total=row.total,
                        snapshot=forged,operation_key=uuid.uuid4(),payload_digest='a'*64,reason=values['reason'],created_by_id=self.f.owner.pk)
                self.assertEqual(self.counts(),before)
            with self.assertRaises(IntegrityError),transaction.atomic():
                CostOpening.objects.create(branch=row.branch,setup=row.setup,day=row.day,period=row.period,total=row.total,
                    snapshot=proposal,operation_key=uuid.uuid4(),payload_digest='a'*64,reason=values['reason'],created_by_id=self.f.owner.pk)
                with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
            self.assertEqual(self.counts(),before)

    def parallel(self,functions):
        barrier=Barrier(len(functions));company=self.f.a
        def worker(fn):
            close_old_connections()
            try:
                with tenant_context(company):
                    barrier.wait(timeout=30)
                    try:return ('ok',fn().pk)
                    except ValidationError:return ('rejected',None)
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=len(functions)) as executor:return list(executor.map(worker,functions))

    def test_independent_connection_same_key_and_competing_openings(self):
        with tenant_context(self.f.a):
            values=self.values()
            results=self.parallel([lambda:post_opening(self.f.owner.pk,**values)]*2)
            self.assertEqual([x[0] for x in results],['ok','ok']);self.assertEqual(results[0][1],results[1][1])
            self.assertEqual(CostOpening.objects.count(),1);self.reverse(CostOpening.objects.get())
            a=self.values();b=a|{'operation_key':uuid.uuid4()}
            results=self.parallel([lambda:post_opening(self.f.owner.pk,**a),lambda:post_opening(self.f.owner.pk,**b)])
            self.assertEqual(sorted(x[0] for x in results),['ok','rejected'])

    def test_concurrent_correction_single_receipt_and_single_effect(self):
        with tenant_context(self.f.a):
            row=self.post();key=uuid.uuid4()
            results=self.parallel([lambda:self.reverse(row,operation_key=key)]*2)
            self.assertEqual([r[0] for r in results],['ok','ok']);self.assertEqual(results[0][1],results[1][1])
            self.assertEqual(CostOpening.objects.filter(reverses=row).count(),1)
            self.assertEqual(JournalEntry.objects.filter(reverses=row.posted_entry).count(),1)

    def test_restricted_runtime_can_post_correct_but_not_edit_sources(self):
        with tenant_context(self.f.a):
            role='qa_open_'+uuid.uuid4().hex[:12]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                grant_tenant_runtime(cursor,self.f.a.schema_name,role)
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    row=self.post();self.assertTrue(row.sealed);self.reverse(row)
                for table in ('inventory_costopening','inventory_costopeningline'):
                    with self.assertRaises(ProgrammingError),transaction.atomic(),connection.cursor() as cursor:
                        cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                        cursor.execute(sql.SQL('DELETE FROM {} WHERE false').format(sql.Identifier(table)))
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))
