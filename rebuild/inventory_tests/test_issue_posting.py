import copy
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from decimal import localcontext
from psycopg import sql
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, connections, transaction, IntegrityError, ProgrammingError, close_old_connections
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django_tenants.utils import tenant_context
from access.services import assign_role, revoke_branch_access
from access.authorization import allowed
from directory.db_roles import grant_tenant_runtime
from finance.models import JournalEntry
from finance.journals import reverse_journal
from finance.setup_services import change_account, change_period
from django.utils import timezone
from inventory import issue_posting as writer
from inventory.cost_book import epoch_detail
from inventory.models import CostValueEvent, CostValueLine, StockBalance, StockPosition, ReservationEvent
from inventory.reservation_coverage import _release_valued_stock
from inventory.reservations import reserve_stock, change_reservation
from inventory_tests import test_issue_cost as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ValuedIssuePostingTests(TransactionTestCase):
    def setUp(self):
        self.core=fixtures.StandaloneIssueCostReviewTests(); self.core.client=self.client
        self.addCleanup(self.core.doCleanups);self.core.setUp();self.f=self.core.f
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def issue_values(self,event,**changes):
        return dict(branch_id=self.f.branch.pk,reservation_id=event.reservation_id,quantity=1,
            expected_version=event.version,operation_key=uuid.uuid4(),reason='Synthetic actual standalone issue')|changes
    def issue(self,event,actor=None,**changes):return writer._issue_valued_stock(actor or self.f.owner.pk,**self.issue_values(event,**changes))
    def reverse(self,event,actor=None,**changes):
        return writer._reverse_valued_issue(actor or self.f.owner.pk,**(dict(branch_id=self.f.branch.pk,
            reservation_id=event.reservation_id,issue_id=event.pk,expected_version=event.version,
            operation_key=uuid.uuid4(),reason='Synthetic saved issue correction')|changes))
    def detail(self,epoch):return epoch_detail(self.f.owner.pk,branch_id=self.f.branch.pk,epoch_id=epoch.pk)
    def good(self,epoch):
        data=self.detail(epoch);self.assertTrue(all(data[k] for k in ('source_match','pool_match','ledger_match')));return data

    def test_actual_issue_cogs_correction_replay_and_retirement(self):
        with tenant_context(self.f.a):
            opening,epoch=self.core.book();held=self.core.hold();values=self.issue_values(held)
            first=writer._issue_valued_stock(self.f.owner.pk,**values)
            self.assertTrue(first.cost_event.sealed);self.assertEqual(str(first.cost_event.issue_posted_entry.total_debit),'8.52')
            self.assertEqual((first.movement.delta,first.movement.after),(-1,1))
            self.good(epoch);before=self.core.state()
            self.assertEqual(writer._issue_valued_stock(self.f.owner.pk,**values).pk,first.pk);self.assertEqual(before,self.core.state())
            with self.assertRaises(ValidationError):writer._issue_valued_stock(self.f.owner.pk,**(values|{'reason':'Changed intent'}))
            correction_values=dict(operation_key=uuid.uuid4(),issue_id=str(first.pk).upper());corrected=self.reverse(first,**correction_values)
            self.assertTrue(corrected.cost_event.sealed)
            self.assertEqual(corrected.cost_event.issue_posted_entry.reverses_id,first.cost_event.issue_posted_entry.pk)
            self.assertEqual(str(epoch.pools.get().value),'17.03');self.good(epoch)
            self.assertEqual(self.reverse(first,**(correction_values|{'issue_id':first.pk})).pk,corrected.pk)
            with self.assertRaises(ValidationError):self.reverse(first,expected_version=corrected.version)
            released=_release_valued_stock(self.f.owner.pk,reservation_id=held.reservation_id,quantity=1,expected_version=corrected.version,
                operation_key=uuid.uuid4(),reason='Synthetic release remainder')
            self.core.core.reverse(opening);self.assertFalse(self.good(epoch)['active'])
            self.assertEqual(writer._issue_valued_stock(self.f.owner.pk,**values).pk,first.pk)

    def test_two_actual_partial_issues_exhaust_and_restore_saved_different_averages(self):
        with tenant_context(self.f.a):
            _,epoch=self.core.book();held=self.core.hold();first=self.issue(held);second=self.issue(first)
            self.assertEqual([str(e.cost_event.issue_posted_entry.total_debit) for e in (first,second)],['8.52','8.51'])
            pool=epoch.pools.get();self.assertEqual((pool.quantity,str(pool.value)),(0,'0.00'));self.good(epoch)
            restored=self.reverse(first,expected_version=second.version);pool.refresh_from_db()
            self.assertEqual((pool.quantity,str(pool.value)),(1,'8.52'))
            self.reverse(second,expected_version=restored.version);pool.refresh_from_db()
            self.assertEqual((pool.quantity,str(pool.value)),(2,'17.03'));self.good(epoch)

    def test_known_zero_source_movement_without_fake_journal(self):
        with tenant_context(self.f.a):
            _,epoch=self.core.book(value='0.00');held=self.core.hold();before=JournalEntry.objects.count()
            event=self.issue(held,quantity=2);self.assertTrue(event.cost_event.sealed)
            self.assertFalse(JournalEntry.objects.filter(cost_issue=event.cost_event).exists());self.reverse(event)
            self.assertEqual(JournalEntry.objects.count(),before);self.good(epoch)

    def test_clerk_no_financial_grants_live_scope_before_recovery_and_company(self):
        with tenant_context(self.f.a):
            _,epoch=self.core.book();held=self.core.hold();actor=self.f.cashier.pk
            assign_role(self.f.owner.pk,user_id=actor,role_code='inventory_clerk',branch_id=self.f.branch.pk)
            if not allowed(actor,'catalog.read'):assign_role(self.f.owner.pk,user_id=actor,role_code='catalog_reader')
            self.assertFalse(allowed(actor,'ledger.post',[self.f.branch.pk]));self.assertFalse(allowed(actor,'cost.read',[self.f.branch.pk]))
            values=self.issue_values(held);first=writer._issue_valued_stock(actor,**values);self.good(epoch)
            self.assertNotIn('total_cost',first.__dict__)
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):self.reverse(first,actor)
            self.assertFalse(any('inventory_cost' in q['sql'].lower() for q in queries))
            revoke_branch_access(self.f.owner.pk,user_id=actor,branch_id=self.f.branch.pk)
            self.f.cashier.is_superuser=True;self.f.cashier.save(update_fields=['is_superuser'])
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):writer._issue_valued_stock(actor,**values)
            self.assertFalse(any('inventory_cost' in q['sql'].lower() for q in queries))
            self.reverse(first)
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):writer._issue_valued_stock(self.f.owner.pk,**values)

    def test_faults_missing_journal_native_after_seal_rollback_and_same_key_retry(self):
        with tenant_context(self.f.a):
            _,epoch=self.core.book();held=self.core.hold();before=self.core.state();values=self.issue_values(held)
            for target in ('inventory.issue_posting._journal','inventory.reservations.audit'):
                with patch(target),self.assertRaises(IntegrityError):writer._issue_valued_stock(self.f.owner.pk,**values)
                self.assertEqual(self.core.state(),before)
            original=writer._complete;seen=[]
            def fault():
                original();seen.append(CostValueEvent.objects.filter(reservation_snapshot__kind='issue',sealed=True).count())
                raise RuntimeError('Synthetic after native source seal')
            with patch.object(writer,'_complete',side_effect=fault),self.assertRaises(RuntimeError):writer._issue_valued_stock(self.f.owner.pk,**values)
            self.assertEqual(seen,[1]);self.assertEqual(self.core.state(),before)
            first=writer._issue_valued_stock(self.f.owner.pk,**values);self.reverse(first);self.good(epoch)

    def test_native_forged_plan_line_and_direct_pool_or_source_mutation_denied(self):
        with tenant_context(self.f.a):
            _,epoch=self.core.book();held=self.core.hold();before=self.core.state();create=CostValueEvent.objects.create
            for field,value in [('total_cost','0.00'),('amount',2),('actor_id',str(uuid.uuid4())),('company_id',str(uuid.uuid4())),('balance_version',999)]:
                def forge(**kwargs):
                    kwargs['reservation_snapshot']=copy.deepcopy(kwargs['reservation_snapshot']);kwargs['reservation_snapshot'][field]=value
                    return create(**kwargs)
                with patch.object(CostValueEvent.objects,'create',side_effect=forge),self.assertRaises(IntegrityError):self.issue(held)
                self.assertEqual(self.core.state(),before)
            with patch.object(CostValueLine.objects,'create'),self.assertRaises(IntegrityError):self.issue(held)
            self.assertEqual(self.core.state(),before)
            first=self.issue(held)
            for action in (lambda:CostValueEvent.objects.filter(pk=first.cost_event.pk).update(reservation_snapshot={}),
                lambda:epoch.pools.update(value=0),lambda:ReservationEvent.objects.filter(pk=first.pk).update(reason='Changed')):
                with self.assertRaises(IntegrityError),transaction.atomic():action()
            self.reverse(first);self.good(epoch)

    def test_generic_journal_reversal_and_public_issue_are_denied(self):
        with tenant_context(self.f.a):
            _,epoch=self.core.book();held=self.core.hold();before=self.core.state()
            with self.assertRaises(IntegrityError):change_reservation(self.f.owner.pk,reservation_id=held.reservation_id,kind='issue',quantity=1,
                expected_version=held.version,operation_key=uuid.uuid4(),reason='Public route fenced')
            self.assertEqual(before,self.core.state());first=self.issue(held)
            with self.assertRaises(ValidationError):reverse_journal(self.f.owner.pk,entry_id=first.cost_event.issue_posted_entry.pk,
                entry_date=timezone.localdate(),operation_key=uuid.uuid4(),reason='Generic reversal denied')
            self.reverse(first);self.good(epoch)

    def test_current_period_account_and_stale_reservation_denial(self):
        with tenant_context(self.f.a):
            _,epoch=self.core.book();held=self.core.hold();before=self.core.state()
            with self.assertRaises(ValidationError):self.issue(held,expected_version=2)
            account=self.core.core.core.accounts['cogs']
            change_account(self.f.owner.pk,account_id=account.pk,action='disable',expected_version=1,operation_key=uuid.uuid4(),reason='Synthetic disabled COGS')
            with self.assertRaises(ValidationError):self.issue(held)
            change_account(self.f.owner.pk,account_id=account.pk,action='activate',expected_version=2,operation_key=uuid.uuid4(),reason='Synthetic active COGS')
            first=self.issue(held)
            change_period(self.f.owner.pk,period_id=self.f.period.pk,action='close',expected_version=1,operation_key=uuid.uuid4(),reason='Synthetic closed period')
            with self.assertRaises(ValidationError):self.reverse(first)
            self.assertEqual(ReservationEvent.objects.filter(kind='reverse_issue').count(),0)

    def test_restricted_runtime_positive_issue_correction_and_immutable_history(self):
        with tenant_context(self.f.a):
            _,epoch=self.core.book();held=self.core.hold();role='qa_issue_'+uuid.uuid4().hex[:10]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)));grant_tenant_runtime(cursor,self.f.a.schema_name,role)
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)));first=self.issue(held);self.reverse(first);self.good(epoch)
                    with self.assertRaises(ProgrammingError),transaction.atomic():JournalEntry.objects.filter(cost_issue=first.cost_event).update(cost_issue=None)
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)));cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def race(self,functions):
        barrier=Barrier(len(functions));schema=self.f.a
        def run(fn):
            close_old_connections()
            try:
                with tenant_context(schema):
                    barrier.wait()
                    try:return ('ok',str(fn().pk))
                    except (ValidationError,IntegrityError):return ('denied',None)
            finally:connections['default'].close()
        with ThreadPoolExecutor(max_workers=len(functions)) as executor:return list(executor.map(run,functions))

    def test_independent_same_key_competing_version_and_correction_exactly_once(self):
        with tenant_context(self.f.a):
            _,epoch=self.core.book();held=self.core.hold();values=self.issue_values(held)
        results=self.race([lambda:writer._issue_valued_stock(self.f.owner.pk,**values)]*2)
        self.assertEqual(len({r[1] for r in results}),1);self.assertTrue(all(r[0]=='ok' for r in results))
        with tenant_context(self.f.a):first=ReservationEvent.objects.get(pk=results[0][1])
        results=self.race([lambda:self.reverse(first),lambda:self.reverse(first)])
        self.assertEqual(sorted(r[0] for r in results),['denied','ok'])
        with tenant_context(self.f.a):
            latest=ReservationEvent.objects.get(pk=next(r[1] for r in results if r[0]=='ok'));self.good(epoch)
        results=self.race([lambda:self.issue(latest),lambda:self.issue(latest)])
        self.assertEqual(sorted(r[0] for r in results),['denied','ok'])
        with tenant_context(self.f.a):self.good(epoch)

    def test_lossy_issue_and_financial_downgrade_refused_before_guard_removal(self):
        with tenant_context(self.f.a):
            _,epoch=self.core.book();held=self.core.hold();first=self.issue(held)
            try:
                executor=MigrationExecutor(connection)
                with self.assertRaisesRegex(RuntimeError,'Refuse lossy standalone issue'):executor.migrate([('inventory','0023_atomic_return_cost')])
                with connection.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM django_migrations WHERE app='inventory' AND name='0024_standalone_issue_cost'")
                    self.assertEqual(cursor.fetchone()[0],1)
                from importlib import import_module
                with self.assertRaisesRegex(RuntimeError,'Refuse lossy issue-cost financial'):
                    import_module('finance.migrations.0017_issue_cost_source').preserve_history(MigrationExecutor(connection).loader.project_state().apps,connection.schema_editor())
            finally:
                executor=MigrationExecutor(connection);executor.migrate(executor.loader.graph.leaf_nodes())
            self.assertTrue(first.cost_event.sealed);self.reverse(first);self.good(epoch)

    def test_decimal_context_and_archive_without_current_stock_catalog_queries(self):
        with tenant_context(self.f.a):
            opening,epoch=self.core.book();held=self.core.hold()
            with localcontext() as context:
                context.prec=2;first=self.issue(held,quantity=2);self.reverse(first);self.assertEqual(context.prec,2)
            self.core.core.reverse(opening)
            with CaptureQueriesContext(connection) as queries:self.good(epoch)
            self.assertFalse(any(('inventory_stockbalance' in q['sql'].lower() or 'catalog_variant' in q['sql'].lower() or 'inventory_stockposition' in q['sql'].lower()) for q in queries))
            role='qa_issue_archive_'+uuid.uuid4().hex[:10]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA {},public TO {}').format(sql.Identifier(self.f.a.schema_name),sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}').format(sql.Identifier(self.f.a.schema_name),sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT UPDATE ON access_accesslock TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('REVOKE SELECT ON inventory_stockbalance,inventory_stockposition,inventory_stockreservation,catalog_variant,catalog_product FROM {}').format(sql.Identifier(role)))
                for helper in ('inventory_assert_reservation_history','inventory_assert_issue_history','inventory_assert_issue_journal'):
                    cursor.execute(sql.SQL('GRANT EXECUTE ON FUNCTION {}(uuid) TO {}').format(sql.Identifier(helper),sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)));self.assertFalse(self.good(epoch)['active'])
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)));cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_actual_lot_serial_expiry_and_inactive_saved_correction(self):
        from datetime import timedelta
        from catalog.services import create_product,create_variant,update_variant
        from catalog_tests.test_catalog import CONTACT
        from inventory.receiving import receive_stock
        from inventory.models import StockLot
        from inventory.tracking import position_for
        with tenant_context(self.f.a):
            sources=[]
            for kind,code,specs,identity in [('contact_lens','ISSUE-LOT',CONTACT,dict(lot_code='SYNTHETIC-ISSUE',expires_on=timezone.localdate()+timedelta(days=1))),
                ('device','ISSUE-SERIAL',{'specification':'Synthetic'},dict(serial='SYNTHETIC-ISSUE'))]:
                product=create_product(self.f.owner.pk,code_value=code,name='Synthetic issue',kind=kind)
                variant=create_variant(self.f.owner.pk,product_id=product.pk,sku=code,unit='box' if kind=='contact_lens' else 'piece',base_price='999',specifications=specs)
                receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=variant.pk,quantity=1,operation_key=uuid.uuid4(),reason='Synthetic tracking',**identity)
                sources.append((variant,StockPosition.objects.get(variant=variant)))
            _,epoch=self.core.book()
            for variant,position in sources:
                held=self.core.hold(variant_id=variant.pk,quantity=1,position_id=position.pk)
                if position.lot_id:
                    expiry=position.lot.expires_on
                    StockLot.objects.filter(pk=position.lot_id).update(expires_on=timezone.localdate()-timedelta(days=1))
                    try:
                        with self.assertRaises(ValidationError):self.issue(held)
                        def unchecked(v,b,p,**kwargs):return position_for(v,b,p,lock=False)
                        with patch('inventory.issue_cost.position_for',side_effect=unchecked),self.assertRaises(IntegrityError):self.issue(held)
                    finally:StockLot.objects.filter(pk=position.lot_id).update(expires_on=expiry)
                first=self.issue(held);position.refresh_from_db();self.assertEqual((position.on_hand,position.reserved),(0,0))
                self.assertEqual(str(first.cost_event.issue_posted_entry.total_debit),'17.03')
                update_variant(self.f.owner.pk,variant_id=variant.pk,expected_version=variant.version,base_price='999',active=False)
                self.reverse(first);position.refresh_from_db();self.assertEqual((position.on_hand,position.reserved),(1,0));self.good(epoch)

    def test_actual_old_unvalued_issue_cannot_acquire_saved_cost_or_be_replayed(self):
        with tenant_context(self.f.a):
            hold=reserve_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,quantity=2,operation_key=uuid.uuid4(),reason='Synthetic historical hold')
            values=self.issue_values(hold);old=change_reservation(self.f.owner.pk,reservation_id=hold.reservation_id,kind='issue',quantity=1,
                expected_version=hold.version,operation_key=values['operation_key'],reason=values['reason'])
            _,epoch=self.core.book();before=self.core.state()
            with self.assertRaises(ValidationError):writer._issue_valued_stock(self.f.owner.pk,**values)
            with self.assertRaises(ValidationError):self.reverse(old)
            self.assertEqual(before,self.core.state());self.assertFalse(CostValueEvent.objects.filter(reservation_event=old).exists())
            fresh=self.issue(old);self.reverse(fresh);self.good(epoch)

    def test_safe_upgrade_roundtrip_preserves_existing_neutral_source_and_public_absence(self):
        with tenant_context(self.f.a):
            _,epoch=self.core.book();held=self.core.hold();before=self.core.state()
            try:MigrationExecutor(connection).migrate([('inventory','0023_atomic_return_cost')])
            finally:
                executor=MigrationExecutor(connection)
                executor.migrate(executor.loader.graph.leaf_nodes())
            self.assertEqual(before,self.core.state());self.good(epoch)
            with connection.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='public' AND p.proname='inventory_assert_issue_history'")
                self.assertEqual(cursor.fetchone()[0],0)
                cursor.execute("SELECT prosecdef,NOT EXISTS(SELECT 1 FROM aclexplode(coalesce(proacl,acldefault('f',proowner))) a WHERE a.grantee=0 AND a.privilege_type='EXECUTE') FROM pg_proc WHERE oid=to_regprocedure(%s)",[connection.schema_name+'.inventory_assert_issue_history(uuid)'])
                self.assertEqual(cursor.fetchone(),(False,True))
            first=self.issue(held);self.reverse(first);self.good(epoch)

    def test_actual_final_physical_version_preserves_inverse_and_blocks_new_hold(self):
        with tenant_context(self.f.a):
            StockBalance.objects.filter(branch=self.f.branch,variant=self.f.variant).update(version=2147483644)
            opening,epoch=self.core.book();held=self.core.hold(quantity=1);first=self.issue(held)
            balance=StockBalance.objects.get(branch=self.f.branch,variant=self.f.variant)
            self.assertEqual(balance.version,2147483646);before=self.core.state()
            with self.assertRaises(IntegrityError):self.core.hold(quantity=1)
            self.assertEqual(before,self.core.state());self.reverse(first);balance.refresh_from_db()
            self.assertEqual((balance.version,balance.on_hand),(2147483647,2));self.good(epoch)
            self.core.core.reverse(opening);self.good(epoch)

    def test_missing_inverse_headroom_rejects_issue_atomically(self):
        with tenant_context(self.f.a):
            StockBalance.objects.filter(branch=self.f.branch,variant=self.f.variant).update(version=2147483645)
            _,epoch=self.core.book();held=self.core.hold(quantity=1);before=self.core.state()
            with self.assertRaises(IntegrityError):self.issue(held)
            self.assertEqual(before,self.core.state());self.good(epoch)

    def test_native_generic_financial_reverse_and_typed_notice(self):
        from finance import journals
        from django.urls import reverse
        with tenant_context(self.f.a):
            _,epoch=self.core.book();held=self.core.hold();first=self.issue(held);entry=first.cost_event.issue_posted_entry;before=self.core.state()
            with self.assertRaises(IntegrityError),transaction.atomic():
                rows=[dict(account_id=r.account_id,debit=r.credit,credit=r.debit,account_snapshot=r.account_snapshot) for r in entry.lines.order_by('position')]
                wrong=journals._publish(self.f.owner.pk,branch_id=self.f.branch.pk,period=entry.period,entry_date=entry.entry_date,
                    reference='Synthetic generic bypass',description='Synthetic',debit=entry.total_debit,credit=entry.total_credit,rows=rows,reverses=entry)
                request=journals._request(self.f.owner.pk,'journal_reversed',uuid.uuid4(),'Synthetic',entry=entry.pk)
                journals._record(self.f.owner.pk,'journal_reversed',request,entry=wrong)
            self.assertEqual(before,self.core.state())
            self.f.login();response=self.f.get(reverse('journal-entry',args=[entry.pk]))
            self.assertEqual(response.status_code,200);self.assertContains(response,'قيد تكلفة صرف')
            self.assertNotContains(response,reverse('journal-reverse',args=[entry.pk]))
            with tenant_context(self.f.a):self.reverse(first);self.good(epoch)


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class MixedIssueDeliveryReturnTests(TransactionTestCase):
    def setUp(self):
        from inventory_tests.test_return_posting import ValuedReturnPostingTests
        self.base=ValuedReturnPostingTests();self.base.client=self.client
        self.addCleanup(self.base.doCleanups);self.base.setUp();self.f=self.base.f
    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    def test_issue_delivery_return_and_all_saved_corrections_use_last_physical_slots(self):
        from inventory.reservation_coverage import _reserve_valued_stock,_cancel_valued_stock
        from inventory.opening_posting import reverse_opening
        with tenant_context(self.f.a):
            # Owner boundary fixture before valued coverage; all subsequent eight
            # physical steps are actual native-validated sources, not fake versions.
            StockBalance.objects.filter(branch=self.f.branch,variant=self.f.variant).update(version=2147483639)
            opening,epoch=self.base.core.review.book()
            held=_reserve_valued_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,
                quantity=1,operation_key=uuid.uuid4(),reason='Synthetic shared-boundary hold')
            issued=writer._issue_valued_stock(self.f.owner.pk,branch_id=self.f.branch.pk,reservation_id=held.reservation_id,
                quantity=1,expected_version=held.version,operation_key=uuid.uuid4(),reason='Synthetic mixed issue')
            cancelled=_cancel_valued_stock(self.f.owner.pk,reservation_id=held.reservation_id,expected_version=issued.version,
                operation_key=uuid.uuid4(),reason='Synthetic zero-held cancellation preserves issue inverse')
            delivery=self.base.core.post();returned=self.base.post(delivery)
            data=lambda:epoch_detail(self.f.owner.pk,branch_id=self.f.branch.pk,epoch_id=epoch.pk)
            self.assertTrue(all(data()[key] for key in ('source_match','pool_match','ledger_match')))
            self.assertEqual((str(issued.cost_event.issue_posted_entry.total_debit),str(delivery.cost_event.posted_entry.total_debit)),('8.52','8.51'))
            writer._reverse_valued_issue(self.f.owner.pk,branch_id=self.f.branch.pk,reservation_id=held.reservation_id,
                issue_id=issued.pk,expected_version=cancelled.version,operation_key=uuid.uuid4(),reason='Synthetic mixed original-cost correction')
            self.base.reverse(returned);self.base.core.reverse(delivery)
            balance=StockBalance.objects.get(branch=self.f.branch,variant=self.f.variant);pool=epoch.pools.get()
            self.assertEqual((balance.version,balance.on_hand,balance.reserved,str(pool.value)),(2147483647,2,0,'17.03'))
            self.assertTrue(all(data()[key] for key in ('source_match','pool_match','ledger_match')))
            reverse_opening(self.f.owner.pk,branch_id=self.f.branch.pk,opening_id=opening.pk,effective_on=timezone.localdate(),
                operation_key=uuid.uuid4(),reason='Synthetic mixed settled retirement')
            self.assertFalse(data()['active']);self.assertTrue(data()['ledger_match'])
