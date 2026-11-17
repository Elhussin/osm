import copy,uuid
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from psycopg import sql
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,connections,transaction,IntegrityError,ProgrammingError,close_old_connections
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase,override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.models import AuditEvent
from access.services import assign_role,revoke_role,revoke_branch_access,transfer_ownership
from directory.db_roles import grant_tenant_runtime
from finance.models import Account,JournalEntry
from finance.setup_services import create_account,change_account,change_period,account_snapshot
from inventory.models import CostSetupRevision,StockMovement,StockBalance
from inventory.cost_setup import revise_cost_setup,cost_setup_status,ROLES
from sales_tests import test_billing as fixtures
from workspace_tests import test_workspace as workspace_fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CostSetupTests(TransactionTestCase):
    def setUp(self):
        self.f=fixtures.BillingPreparationTests();self.f.client=self.client
        self.addCleanup(self.f.doCleanups);self.f.setUp()
        with tenant_context(self.f.a):
            self.accounts={}
            for role,code,kind,side in (
                ('inventory_asset','1300','asset','debit'),('supplier_payable','2200','liability','credit'),
                ('cogs','5100','expense','debit'),('opening_offset','3000','equity','credit'),
                ('input_vat','1400','asset','debit')):
                self.accounts[role]=create_account(self.f.owner.pk,code=code,name='Synthetic cost '+role,kind=kind,
                    normal_side=side,is_group=False,operation_key=uuid.uuid4(),reason='Synthetic cost setup').account
            self.accounts['rounding']=self.f.accounts['rounding']
            self.codes={role:account.code for role,account in self.accounts.items()}

    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def values(self,**changes):
        return dict(branch_id=self.f.branch.pk,expected_version=0,effective_on=timezone.localdate(),state='configured',
            account_codes=self.codes.copy(),operation_key=uuid.uuid4(),reason='HIDDEN_COST_SETUP_REASON')|changes
    def save(self,**changes):return revise_cost_setup(self.f.owner.pk,**self.values(**changes))
    def status(self,actor=None,**changes):
        return cost_setup_status(actor or self.f.owner.pk,**(dict(branch_id=self.f.branch.pk)|changes))
    def counts(self):
        return (CostSetupRevision.objects.count(),AuditEvent.objects.count(),JournalEntry.objects.count(),
                StockMovement.objects.count(),list(StockBalance.objects.order_by('pk').values_list('on_hand','reserved','version')))
    def block(self,version,**changes):
        return self.save(expected_version=version,state='blocked',account_codes=dict.fromkeys(ROLES),**changes)

    def test_explicit_snapshot_optional_tax_mapping_and_no_valuation_or_stock_posting(self):
        with tenant_context(self.f.a):
            self.assertEqual(self.status()['state'],'missing');before=self.counts()
            row=self.save(account_codes=self.codes|{'input_vat':None})
            self.assertEqual((row.method,row.period_id,row.version),('moving_average',self.f.period.pk,1))
            self.assertEqual(row.snapshot['accounts']['inventory_asset']['id'],str(self.accounts['inventory_asset'].pk))
            self.assertIsNone(row.snapshot['accounts']['input_vat'])
            result=self.status()
            self.assertEqual(result['state'],'configured_unposted')
            self.assertEqual((result['can_post'],result['can_value'],result['opening_required']),(False,False,True))
            self.assertEqual(self.counts()[2:],before[2:])

    def test_invalid_account_roles_duplicates_cash_dates_methods_and_strict_input(self):
        with tenant_context(self.f.a):
            before=self.counts()
            for changes in (
                dict(expected_version=True),dict(expected_version=-1),dict(expected_version=2147483647),
                dict(method='fifo'),dict(state='active'),dict(reason=''),dict(effective_on=True),
                dict(effective_on=timezone.now()),dict(effective_on=timezone.localdate()+timedelta(days=20)),
                dict(operation_key=uuid.UUID(int=0)),
                dict(account_codes=self.codes|{'extra':'1300'}),dict(account_codes={}),
                dict(account_codes=self.codes|{'inventory_asset':None}),
                dict(account_codes=self.codes|{'cogs':self.codes['rounding']}),
                dict(account_codes=self.codes|{'supplier_payable':self.f.accounts['receivable'].code}),
                dict(account_codes=self.codes|{'inventory_asset':self.f.shift.register.cash_account.code}),
                dict(account_codes=self.codes|{'input_vat':'MISSING'}),
                dict(account_codes=self.codes|{'input_vat':1.0}),dict(state='blocked')):
                with self.subTest(changes=changes),self.assertRaises(ValidationError):self.save(**changes)
            self.assertEqual(self.counts(),before)

    def test_close_block_schedule_and_historical_replay_never_fall_back_or_activate(self):
        with tenant_context(self.f.a):
            values=self.values();first=revise_cost_setup(self.f.owner.pk,**values)
            change_period(self.f.owner.pk,period_id=self.f.period.pk,action='close',expected_version=1,
                operation_key=uuid.uuid4(),reason='Synthetic close')
            self.assertEqual(self.status()['review_code'],'period_unavailable')
            self.assertEqual(revise_cost_setup(self.f.owner.pk,**values).pk,first.pk)
            self.block(1);self.assertEqual(self.status()['state'],'blocked')
            change_period(self.f.owner.pk,period_id=self.f.period.pk,action='reopen',expected_version=2,
                operation_key=uuid.uuid4(),reason='Synthetic reopen')
            tomorrow=timezone.localdate()+timedelta(days=1)
            self.save(expected_version=2,effective_on=tomorrow)
            self.assertEqual(self.status()['state'],'scheduled')
            self.assertEqual(self.status(as_of=tomorrow)['state'],'configured_unposted')
            self.assertFalse(self.status(as_of=tomorrow)['can_value'])

    def test_account_change_invalidates_readiness_but_saved_names_and_history_remain(self):
        with tenant_context(self.f.a):
            row=self.save();original=copy.deepcopy(row.snapshot)
            account=self.accounts['inventory_asset']
            change_account(self.f.owner.pk,account_id=account.pk,action='rename',name='Changed synthetic account',
                expected_version=1,operation_key=uuid.uuid4(),reason='Synthetic rename')
            self.assertEqual(self.status()['configuration']['accounts']['inventory_asset']['name'],original['accounts']['inventory_asset']['name'])
            change_account(self.f.owner.pk,account_id=account.pk,action='disable',expected_version=2,
                operation_key=uuid.uuid4(),reason='Synthetic disable')
            result=self.status();self.assertEqual((result['state'],result['review_code']),('needs_review','accounts_unavailable'))
            self.assertFalse(result['can_post']);row.refresh_from_db();self.assertEqual(row.snapshot,original)

    def test_group_and_inactive_ancestor_rejected_by_service_and_database(self):
        with tenant_context(self.f.a):
            group=create_account(self.f.owner.pk,code='ASSET-COST',name='Synthetic group',kind='asset',normal_side='debit',
                is_group=True,operation_key=uuid.uuid4(),reason='Synthetic group').account
            child=create_account(self.f.owner.pk,code='ASSET-CHILD',name='Synthetic child',kind='asset',normal_side='debit',
                is_group=False,parent_id=group.pk,operation_key=uuid.uuid4(),reason='Synthetic child').account
            with self.assertRaises(ValidationError):self.save(account_codes=self.codes|{'inventory_asset':group.code})
            row=self.save(account_codes=self.codes|{'inventory_asset':child.code})
            Account.objects.filter(pk=group.pk).update(active=False,version=2)  # deliberately invalid lineage fixture
            self.assertEqual(self.status()['state'],'needs_review')
            with self.assertRaises(ValidationError):
                self.save(expected_version=1,account_codes=self.codes|{'inventory_asset':child.code})
            with self.assertRaises(IntegrityError),transaction.atomic():
                self.raw_copy(row,version=2,snapshot=row.snapshot|{'version':2})

    def test_permissions_branch_withdrawal_unknown_tenant_superuser_and_accountant_readonly(self):
        with tenant_context(self.f.a):
            self.save()
            self.f.cashier.is_superuser=True;self.f.cashier.save(update_fields=['is_superuser'])
            with CaptureQueriesContext(connection) as queries:
                with self.assertRaises(PermissionDenied):self.status(self.f.cashier.pk)
            self.assertFalse(any('inventory_costsetuprevision' in q['sql'] for q in queries))
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='company_admin')
            with self.assertRaises(PermissionDenied):revise_cost_setup(self.f.cashier.pk,**self.values())
            grant=assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
            self.assertEqual(self.status(self.f.cashier.pk)['state'],'configured_unposted')
            with self.assertRaises(PermissionDenied):revise_cost_setup(self.f.cashier.pk,**self.values())
            revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
            with self.assertRaises(PermissionDenied):self.status(self.f.cashier.pk)
            revoke_role(self.f.owner.pk,assignment_id=grant.pk)
            with self.assertRaises(PermissionDenied):self.status(branch_id=uuid.uuid4())
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):self.status()

    def test_stored_recovery_actor_content_stale_version_and_live_owner_withdrawal(self):
        with tenant_context(self.f.a):
            values=self.values();row=revise_cost_setup(self.f.owner.pk,**values)
            self.block(1)
            self.assertEqual(revise_cost_setup(self.f.owner.pk,**values).pk,row.pk)
            with self.assertRaises(ValidationError):revise_cost_setup(self.f.owner.pk,**(values|{'reason':'Changed'}))
            with self.assertRaises(ValidationError):self.save(expected_version=0)
            transfer_ownership(self.f.owner.pk,new_owner_id=self.f.cashier.pk,password=workspace_fixtures.PASSWORD)
            with CaptureQueriesContext(connection) as queries:
                with self.assertRaises(PermissionDenied):revise_cost_setup(self.f.owner.pk,**values)
            self.assertFalse(any('inventory_costsetuprevision' in q['sql'] for q in queries))
            with self.assertRaises(ValidationError):revise_cost_setup(self.f.cashier.pk,**values)

    def test_independent_connection_same_key_and_competing_version(self):
        values=self.values();barrier=Barrier(2)
        def worker(v):
            close_old_connections()
            try:
                with tenant_context(self.f.a):
                    barrier.wait(timeout=20)
                    try:return str(revise_cost_setup(self.f.owner.pk,**v).pk)
                    except ValidationError:return 'stale'
            finally:connections.close_all()
        with ThreadPoolExecutor(2) as pool:results=list(pool.map(worker,[values,values]))
        self.assertEqual(results[0],results[1])
        barrier=Barrier(2)
        edits=[self.values(expected_version=1,reason=reason) for reason in ('A','B')]
        with ThreadPoolExecutor(2) as pool:results=list(pool.map(worker,edits))
        self.assertEqual(results.count('stale'),1)
        with tenant_context(self.f.a):self.assertEqual(CostSetupRevision.objects.count(),2)

    def test_audit_failure_rolls_back_revision_and_all_other_records(self):
        with tenant_context(self.f.a):
            before=self.counts()
            with patch('inventory.cost_setup.audit',side_effect=RuntimeError('Synthetic cost audit failure')):
                with self.assertRaises(RuntimeError):self.save()
            self.assertEqual(self.counts(),before)

    def raw_copy(self,row,**changes):
        fields={field.attname:getattr(row,field.attname) for field in row._meta.concrete_fields if field.name not in ('id','created_at')}
        fields.update(operation_key=uuid.uuid4());fields.update(changes)
        return CostSetupRevision.objects.create(**fields)

    def test_sql_immutability_contiguous_version_snapshot_account_and_period_guards(self):
        with tenant_context(self.f.a):
            row=self.save()
            for operation in (
                lambda:CostSetupRevision.objects.filter(pk=row.pk).update(reason='changed'),
                lambda:CostSetupRevision.objects.filter(pk=row.pk).delete(),
                lambda:self.raw_copy(row,version=3),
                lambda:self.raw_copy(row,version=2),
                lambda:self.raw_copy(row,version=2,snapshot=row.snapshot|{'version':2,'can_value':True}),
                lambda:self.raw_copy(row,version=2,snapshot=row.snapshot|{'version':2},cogs_id=self.f.accounts['receivable'].pk)):
                with self.assertRaises(IntegrityError),transaction.atomic():operation()
            change_period(self.f.owner.pk,period_id=self.f.period.pk,action='close',expected_version=1,
                operation_key=uuid.uuid4(),reason='Synthetic raw close')
            with self.assertRaises(IntegrityError),transaction.atomic():
                self.raw_copy(row,version=2,snapshot=row.snapshot|{'version':2})
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('public.inventory_costsetuprevision')");self.assertIsNone(cursor.fetchone()[0])

    def test_restricted_runtime_positive_configure_block_read_and_immutable_table(self):
        with tenant_context(self.f.a):
            role='qa_cost_'+uuid.uuid4().hex[:12]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                grant_tenant_runtime(cursor,self.f.a.schema_name,role)
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    self.save();self.block(1);self.assertEqual(self.status()['state'],'blocked')
                for statement in ('UPDATE inventory_costsetuprevision SET reason=reason WHERE false','DELETE FROM inventory_costsetuprevision WHERE false'):
                    with self.assertRaises(ProgrammingError),transaction.atomic(),connection.cursor() as cursor:
                        cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)));cursor.execute(statement)
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_additive_guard_migration_and_twenty_row_redacted_read_history(self):
        with tenant_context(self.f.a):
            MigrationExecutor(connection).migrate([('inventory','0006_costsetuprevision')])
            try:row=self.save();snapshot=copy.deepcopy(row.snapshot);before=self.counts()[2:]
            finally:MigrationExecutor(connection).migrate([('inventory','0016_delivery_cost_source_storage')])
            row.refresh_from_db();self.assertEqual(row.snapshot,snapshot)
            for version in range(1,21):self.block(version)
            before_read=self.counts()
            result=self.status();second=self.status(page=2)
            self.assertEqual((result['history'].paginator.count,len(result['history']),len(second['history'])),(21,20,1))
            self.assertNotIn('HIDDEN_COST_SETUP_REASON',str(result))
            self.assertTrue(all(set(record)=={'id','version','state','effective_on'} for record in result['history']))
            self.assertEqual(self.counts(),before_read);self.assertEqual(self.counts()[2:],before)
