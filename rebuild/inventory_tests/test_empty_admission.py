import copy,uuid
from datetime import timedelta
from unittest.mock import patch
from psycopg import sql
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,transaction,IntegrityError,ProgrammingError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase,override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.services import assign_role,revoke_branch_access,transfer_ownership
from catalog.services import update_variant
from directory.db_roles import grant_tenant_runtime
from inventory.models import CostEmptyAdmission,CostPool,CostValueEvent,CostValueLine,StockBalance,StockPosition,StockLot
from inventory.empty_admission import admit_empty_coverage
from inventory.empty_coverage import review_empty_coverage
from inventory.cost_book import epoch_detail
from inventory.receiving import receive_stock
from inventory_tests import test_empty_coverage as fixtures
from workspace_tests.test_workspace import PASSWORD


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class EmptyAdmissionTests(TransactionTestCase):
    def setUp(self):
        self.core=fixtures.EmptyCoverageReviewTests();self.core.client=self.client
        self.addCleanup(self.core.doCleanups);self.core.setUp();self.f=self.core.f

    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    def setup_source(self,existing=False,kind='accessory'):
        variant=self.core.variant(kind)
        if existing:StockBalance.objects.create(branch=self.f.branch,variant=variant)
        opening,epoch=self.core.epoch()
        return opening,epoch,variant,self.values(epoch,variant)

    def values(self,epoch,variant):
        snapshot=review_empty_coverage(self.f.owner.pk,branch_id=self.f.branch.pk,epoch_id=epoch.pk,variant_id=variant.pk)['snapshot']
        return dict(branch_id=self.f.branch.pk,epoch_id=epoch.pk,variant_id=variant.pk,snapshot=snapshot,
            operation_key=uuid.uuid4(),reason='Synthetic zero coverage source')

    def counts(self):
        return (self.core.counts(),CostEmptyAdmission.objects.count(),
            list(CostPool.objects.order_by('pk').values_list('id','variant_id','quantity','value','version')),
            list(StockBalance.objects.order_by('id').values_list('id','on_hand','reserved','version','cost_admission_id')))

    def detail(self,epoch,page=1,actor=None):
        return epoch_detail(actor or self.f.owner.pk,branch_id=self.f.branch.pk,epoch_id=epoch.pk,page=page)

    def raw_source(self,values):
        return CostEmptyAdmission.objects.create(epoch_id=values['epoch_id'],variant_id=values['variant_id'],snapshot=values['snapshot'],
            operation_key=uuid.uuid4(),payload_digest='a'*64,reason='Synthetic raw source',created_by=self.f.owner)

    def test_absent_balance_atomic_birth_shared_pool_event_and_no_quantity_or_financial_post(self):
        with tenant_context(self.f.a):
            opening,epoch,variant,values=self.setup_source();before=self.core.core.core.counts()
            source=admit_empty_coverage(self.f.owner.pk,**values);pool=source.pool;balance=pool.balance;event=source.value_event
            self.assertTrue(source.sealed and event.sealed);self.assertIsNone(source.snapshot['balance'])
            self.assertEqual(balance.cost_admission_id,source.pk)
            self.assertEqual((balance.on_hand,balance.reserved,balance.version),(0,0,1))
            self.assertEqual((pool.variant_id,pool.empty_source_id,pool.opening_line_id,pool.quantity,pool.value,pool.version),
                (variant.pk,source.pk,None,0,0,1))
            self.assertIsNone(event.source_id);self.assertEqual(event.lines.get().empty_source_id,source.pk)
            after=self.core.core.core.counts();self.assertEqual(after[3:6],before[3:6]);self.assertEqual(after[-1],before[-1])
            self.assertEqual(after[2],before[2]+1)
            data=self.detail(epoch);self.assertEqual(data['event_count'],2)
            self.assertTrue(data['source_match'] and data['pool_match'] and data['ledger_match']);self.assertFalse(data['can_operate'])
            for action in (lambda:StockBalance.objects.filter(pk=balance.pk).update(on_hand=1),
                lambda:StockBalance.objects.filter(pk=balance.pk).update(cost_admission=None)):
                with self.assertRaises(IntegrityError),transaction.atomic():action()
            with self.assertRaises(ValidationError):
                receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=variant.pk,quantity=1,
                    operation_key=uuid.uuid4(),reason='Still frozen')

    def test_existing_zero_balance_unchanged_and_exact_historical_replay_after_disable_retirement(self):
        with tenant_context(self.f.a):
            opening,epoch,variant,values=self.setup_source(existing=True)
            balance=StockBalance.objects.get(branch=self.f.branch,variant=variant);before=(balance.pk,balance.version)
            source=admit_empty_coverage(self.f.owner.pk,**values);balance.refresh_from_db()
            self.assertEqual((balance.pk,balance.version),before);self.assertIsNone(balance.cost_admission_id)
            update_variant(self.f.owner.pk,variant_id=variant.pk,expected_version=1,base_price='998',active=False)
            self.core.core.core.reverse(opening)
            source.pool.refresh_from_db();self.assertEqual((source.pool.quantity,source.pool.value,source.pool.version),(0,0,2))
            counts=self.counts();self.assertEqual(admit_empty_coverage(self.f.owner.pk,**values).pk,source.pk);self.assertEqual(self.counts(),counts)
            data=self.detail(epoch);self.assertFalse(data['active']);self.assertEqual(data['event_count'],3)
            self.assertTrue(data['source_match'] and data['pool_match'] and data['ledger_match'])

    def test_changed_intent_stale_proof_or_duplicate_source_and_required_snapshot_rejected(self):
        with tenant_context(self.f.a):
            _,epoch,variant,values=self.setup_source();source=admit_empty_coverage(self.f.owner.pk,**values);before=self.counts()
            for changes in ({'reason':'Changed reason'},{'variant_id':uuid.uuid4()}, {'snapshot':{}}, {'operation_key':uuid.uuid4()}):
                with self.assertRaises(ValidationError):admit_empty_coverage(self.f.owner.pk,**(values|changes))
            self.assertEqual(self.counts(),before)
            other=self.core.variant();fresh=self.values(epoch,other)
            update_variant(self.f.owner.pk,variant_id=other.pk,expected_version=1,base_price='998',active=True)
            for bad in (fresh,fresh|{'snapshot':None},fresh|{'snapshot':fresh['snapshot']|{'quantity':False}}):
                with self.assertRaises(ValidationError):admit_empty_coverage(self.f.owner.pk,**bad)

    def test_faults_rollback_source_birth_pool_event_audit_and_retry(self):
        with tenant_context(self.f.a):
            _,epoch,variant,values=self.setup_source()
            for target in ('inventory.empty_admission.audit','inventory.empty_admission._record_empty',
                'inventory.value_events._complete','inventory.empty_admission.CostPool.objects.create'):
                before=self.counts()
                with patch(target,side_effect=RuntimeError('Synthetic admission fault')),self.assertRaises(RuntimeError):
                    admit_empty_coverage(self.f.owner.pk,**values)
                self.assertEqual(self.counts(),before)
            self.assertTrue(admit_empty_coverage(self.f.owner.pk,**values).sealed)

    def test_sql_orphan_birth_positive_insert_and_mismatched_source_pool_denied(self):
        with tenant_context(self.f.a):
            opening,epoch,variant,values=self.setup_source();before=self.counts()
            for action in (lambda:StockBalance.objects.create(branch=self.f.branch,variant=variant),
                lambda:StockBalance.objects.create(branch=self.f.branch,variant=variant,cost_admission_id=uuid.uuid4())):
                with self.assertRaises(IntegrityError),transaction.atomic():action()
            for quantity in (0,1):
                with self.assertRaises(IntegrityError),transaction.atomic():
                    source=self.raw_source(values)
                    StockBalance.objects.create(branch=self.f.branch,variant=variant,cost_admission=source,on_hand=quantity)
                    with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
            for bad in ({'value':'1.00'},{'opening_line':opening.lines.get()}):
                with self.assertRaises(IntegrityError),transaction.atomic():
                    source=self.raw_source(values)
                    balance=StockBalance.objects.create(branch=self.f.branch,variant=variant,cost_admission=source)
                    CostPool.objects.create(**(dict(epoch=epoch,variant=variant,empty_source=source,balance=balance,
                        quantity=0,value=0,balance_version=1,reserved=0)|bad))
            with patch('inventory.empty_admission._record_empty',return_value=None),self.assertRaises(IntegrityError),transaction.atomic():
                admit_empty_coverage(self.f.owner.pk,**values)
            for mutate in (lambda s:s.update(actor_id=str(self.f.cashier.pk)),lambda s:s.update(value='1.00'),
                lambda s:s.update(quantity=True),lambda s:s.update(positions=[{}]),lambda s:s.update(company_id=str(uuid.uuid4()))):
                bad=copy.deepcopy(values);mutate(bad['snapshot'])
                with self.assertRaises(IntegrityError),transaction.atomic():self.raw_source(bad)
            self.assertEqual(self.counts(),before)
            source=admit_empty_coverage(self.f.owner.pk,**values)
            for action in (lambda:CostEmptyAdmission.objects.filter(pk=source.pk).update(reason='Edited'),
                lambda:CostEmptyAdmission.objects.filter(pk=source.pk).delete(),
                lambda:CostPool.objects.filter(pk=source.pool.pk).update(variant_id=self.f.variant.pk),
                lambda:CostValueLine.objects.filter(empty_source=source).update(after_value=1)):
                with self.assertRaises(IntegrityError),transaction.atomic():action()

    def test_restricted_runtime_admit_retire_and_forbidden_direct_source_edit(self):
        with tenant_context(self.f.a):
            opening,epoch,variant,values=self.setup_source();role='qa_admit_'+uuid.uuid4().hex[:12]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                grant_tenant_runtime(cursor,self.f.a.schema_name,role)
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    source=admit_empty_coverage(self.f.owner.pk,**values);self.assertTrue(source.sealed)
                    self.core.core.core.reverse(opening);self.assertTrue(self.detail(epoch)['ledger_match'])
                with self.assertRaises(ProgrammingError),transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    cursor.execute('DELETE FROM inventory_costemptyadmission WHERE false')
                with self.assertRaises(IntegrityError),transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    CostEmptyAdmission.objects.filter(pk=source.pk).update(sealed=False)
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_independent_same_key_competing_keys_and_absent_zero_row_race(self):
        with tenant_context(self.f.a):
            _,epoch,variant,values=self.setup_source()
            parallel=self.core.core.core.parallel
            results=parallel([lambda:admit_empty_coverage(self.f.owner.pk,**values)]*2)
            self.assertEqual([r[0] for r in results],['ok','ok']);self.assertEqual(results[0][1],results[1][1])
            other=self.core.variant();a=self.values(epoch,other);b=a|{'operation_key':uuid.uuid4()}
            results=parallel([lambda:admit_empty_coverage(self.f.owner.pk,**a),lambda:admit_empty_coverage(self.f.owner.pk,**b)])
            self.assertEqual(sorted(r[0] for r in results),['ok','rejected'])
            other=self.core.variant();a=self.values(epoch,other)
            def unauthorized_birth():
                try:
                    with transaction.atomic():return StockBalance.objects.create(branch=self.f.branch,variant=other)
                except IntegrityError:raise ValidationError('Frozen birth rejected') from None
            results=parallel([lambda:admit_empty_coverage(self.f.owner.pk,**a),unauthorized_birth])
            self.assertEqual(sorted(r[0] for r in results),['ok','rejected'])
            self.assertEqual(StockBalance.objects.filter(branch=self.f.branch,variant=other).count(),1)

    def test_live_permissions_before_replay_lookup_and_owner_tenant_binding(self):
        with tenant_context(self.f.a):
            _,epoch,variant,values=self.setup_source();source=admit_empty_coverage(self.f.owner.pk,**values)
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
            self.f.cashier.is_superuser=True;self.f.cashier.save(update_fields=['is_superuser'])
            for actor,branch in ((self.f.cashier.pk,self.f.branch.pk),(self.f.owner.pk,uuid.uuid4())):
                with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):admit_empty_coverage(actor,**(values|{'branch_id':branch}))
                self.assertFalse(any('inventory_costemptyadmission' in q['sql'].lower() for q in queries))
            transfer_ownership(self.f.owner.pk,new_owner_id=self.f.cashier.pk,password=PASSWORD)
            with self.assertRaises(PermissionDenied):admit_empty_coverage(self.f.owner.pk,**values)
            with self.assertRaises(ValidationError):admit_empty_coverage(self.f.cashier.pk,**values)
            transfer_ownership(self.f.cashier.pk,new_owner_id=self.f.owner.pk,password=PASSWORD)
            revoke_branch_access(self.f.owner.pk,user_id=self.f.owner.pk,branch_id=self.f.branch.pk)
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):admit_empty_coverage(self.f.owner.pk,**values)
            self.assertFalse(any('inventory_costemptyadmission' in q['sql'].lower() for q in queries))
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):admit_empty_coverage(self.f.owner.pk,**values)

    def test_reader_paging_redaction_and_full_reconciliation_without_current_stock_queries(self):
        with tenant_context(self.f.a):
            opening,epoch,variant,values=self.setup_source();admit_empty_coverage(self.f.owner.pk,**values)
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
            baseline=len(self._reader_queries(epoch))
            for _ in range(20):
                other=self.core.variant();admit_empty_coverage(self.f.owner.pk,**self.values(epoch,other))
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
            with CaptureQueriesContext(connection) as queries:data=self.detail(epoch,actor=self.f.cashier.pk)
            self.assertEqual((data['event_count'],len(data['events']),data['history'].paginator.num_pages),(22,20,2))
            self.assertTrue(data['source_match'] and data['pool_match'] and data['ledger_match'])
            self.assertFalse(any('inventory_stock' in q['sql'].lower() or 'catalog_variant' in q['sql'].lower() for q in queries))
            self.assertFalse(any(k in str(data['events']) for k in ('operation_key','actor_id','reason','payload_digest')))
            self.assertEqual(len(self.detail(epoch,page=2,actor=self.f.cashier.pk)['events']),2)
            self.assertEqual(len(queries),baseline)
            self.core.core.core.reverse(opening)
            data=self.detail(epoch,actor=self.f.cashier.pk)
            self.assertEqual((data['event_count'],data['total'],len(data['events'])),(23,0,20))
            self.assertTrue(data['source_match'] and data['pool_match'] and data['ledger_match'])
            self.assertNotIn('correction',[event['kind'] for event in data['events']])
            self.assertEqual(self.detail(epoch,page=2,actor=self.f.cashier.pk)['events'][-1]['kind'],'correction')

    def _reader_queries(self,epoch):
        with CaptureQueriesContext(connection) as queries:self.detail(epoch,actor=self.f.cashier.pk)
        return queries

    def test_zero_tracking_admission_and_later_retirement_keep_identity_history(self):
        with tenant_context(self.f.a):
            variant=self.core.variant('device')
            position=StockPosition.objects.create(branch=self.f.branch,variant=variant,serial='ADMIT-ZERO-SERIAL',created_by=self.f.owner)
            contact=self.core.variant('contact_lens')
            lot=StockLot.objects.create(variant=contact,code='ADMIT-ZERO-LOT',expires_on=timezone.localdate()-timedelta(days=1),created_by=self.f.owner)
            contact_position=StockPosition.objects.create(branch=self.f.branch,variant=contact,lot=lot,created_by=self.f.owner)
            opening,epoch=self.core.epoch();source=admit_empty_coverage(self.f.owner.pk,**self.values(epoch,variant))
            contact_source=admit_empty_coverage(self.f.owner.pk,**self.values(epoch,contact))
            self.assertEqual(source.snapshot['positions'][0]['id'],str(position.pk))
            self.assertEqual(contact_source.snapshot['positions'][0]['expires_on'],lot.expires_on.isoformat())
            self.core.core.core.reverse(opening);position.refresh_from_db()
            self.assertEqual((position.on_hand,position.reserved,position.version),(0,0,1))
            contact_position.refresh_from_db();self.assertEqual((contact_position.on_hand,contact_position.reserved,contact_position.version),(0,0,1))
            self.assertTrue(self.detail(epoch)['source_match'])

    def test_source_history_blocks_lossy_downgrade_and_old_book_additive_backfill(self):
        with tenant_context(self.f.a):
            opening,epoch,variant,values=self.setup_source();self.core.core.core.reverse(opening)
            before=self.counts()
            try:MigrationExecutor(connection).migrate([('inventory','0013_opening_value_event_guards')])
            finally:MigrationExecutor(connection).migrate([('inventory','0024_standalone_issue_cost')])
            self.assertEqual(self.counts(),before);self.assertTrue(self.detail(epoch)['source_match'])
            opening,epoch=self.core.epoch();source=admit_empty_coverage(self.f.owner.pk,**self.values(epoch,variant));before=self.counts()
            try:
                with self.assertRaises(RuntimeError):MigrationExecutor(connection).migrate([('inventory','0013_opening_value_event_guards')])
            finally:MigrationExecutor(connection).migrate([('inventory','0024_standalone_issue_cost')])
            self.assertEqual(self.counts(),before);self.assertTrue(source.sealed)
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('public.inventory_costemptyadmission')")
                self.assertEqual(cursor.fetchone(),(None,))
