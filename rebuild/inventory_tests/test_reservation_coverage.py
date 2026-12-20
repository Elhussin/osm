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
from access.services import assign_role,revoke_branch_access
from access.authorization import allowed
from finance.models import JournalEntry,JournalCounter
from directory.db_roles import grant_tenant_runtime
from inventory.models import CostPool,CostValueEvent,CostValueLine,StockBalance,StockReservation,ReservationEvent,StockPosition,StockMovement
from inventory.reservation_coverage import _reserve_valued_stock,_release_valued_stock
from inventory.reservations import reserve_stock,change_reservation
from inventory.cost_book import seed_epoch,epoch_detail
from inventory_tests import test_cost_book as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ReservationCoverageTests(TransactionTestCase):
    def setUp(self):
        self.core=fixtures.CostBookSeedTests();self.core.client=self.client
        self.addCleanup(self.core.doCleanups);self.core.setUp();self.f=self.core.f
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def book(self):
        opening=self.core.core.post();epoch=seed_epoch(self.f.owner.pk,**self.core.values(opening));return opening,epoch
    def values(self,**changes):
        return dict(branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,quantity=1,operation_key=uuid.uuid4(),reason='Synthetic valued hold')|changes
    def hold(self,actor=None,**changes):return _reserve_valued_stock(actor or self.f.owner.pk,**self.values(**changes))
    def release(self,event,actor=None,**changes):
        return _release_valued_stock(actor or self.f.owner.pk,**(dict(reservation_id=event.reservation_id,quantity=event.quantity,
            expected_version=event.version,operation_key=uuid.uuid4(),reason='Synthetic valued release')|changes))
    def detail(self,epoch):return epoch_detail(self.f.owner.pk,branch_id=self.f.branch.pk,epoch_id=epoch.pk)
    def states(self):
        return (self.core.counts(),list(CostPool.objects.order_by('id').values_list('id','quantity','value','version','balance_version','reserved')),
            list(StockReservation.objects.order_by('id').values_list('id','held','issued','released','version')),
            ReservationEvent.objects.count(),CostValueEvent.objects.count(),CostValueLine.objects.count(),
            list(StockPosition.objects.order_by('id').values_list('id','on_hand','reserved','version')))

    def test_actual_hold_partial_full_release_no_quantity_value_journal_or_movement(self):
        with tenant_context(self.f.a):
            _,epoch=self.book();pool=epoch.pools.get();initial_value=pool.value;money=(JournalEntry.objects.count(),list(JournalCounter.objects.values_list('next_number',flat=True)),StockMovement.objects.count())
            first=self.hold(quantity=2);self.assertTrue(first.cost_event.sealed);pool.refresh_from_db()
            self.assertEqual((pool.quantity,pool.value,pool.reserved,pool.version),(2,initial_value,2,2))
            self.assertEqual(first.cost_line.before_value,first.cost_line.after_value)
            second=self.release(first,quantity=1);self.assertEqual(second.held_after,1)
            self.release(second,quantity=1);pool.refresh_from_db()
            self.assertEqual((pool.quantity,pool.value,pool.reserved,pool.version),(2,initial_value,0,4))
            self.assertEqual(money,(JournalEntry.objects.count(),list(JournalCounter.objects.values_list('next_number',flat=True)),StockMovement.objects.count()))
            data=self.detail(epoch);self.assertTrue(data['source_match'] and data['pool_match'] and data['ledger_match'])

    def test_replay_intent_stale_release_and_existing_unvalued_not_relabelled(self):
        with tenant_context(self.f.a):
            old=reserve_stock(self.f.owner.pk,**self.values());self.book();key=uuid.uuid4();first=self.hold(operation_key=key)
            before=self.states();self.assertEqual(self.hold(operation_key=key).pk,first.pk);self.assertEqual(before,self.states())
            with self.assertRaises(ValidationError):self.hold(operation_key=key,reason='Changed intent')
            with self.assertRaises(ValidationError):self.hold(operation_key=old.operation_key)
            release_key=uuid.uuid4();released=self.release(first,operation_key=release_key);before=self.states()
            self.assertEqual(self.release(first,operation_key=release_key).pk,released.pk);self.assertEqual(self.states(),before)
            with self.assertRaises(ValidationError):self.release(first)
            # Releasing an existing hold changes no old financial history or cost allocation.
            self.assertTrue(self.release(old).cost_event.sealed)

    def test_faults_missing_audit_actual_event_pool_or_after_seal_roll_back_and_retry(self):
        from inventory import reservation_coverage
        with tenant_context(self.f.a):
            self.book();before=self.states()
            for target in ('inventory.reservations.audit','inventory.reservations.ReservationEvent.objects.create',
                'inventory.reservation_coverage.CostValueLine.objects.create'):
                with patch(target,side_effect=RuntimeError('Synthetic source fault')),self.assertRaises(RuntimeError):self.hold()
                self.assertEqual(before,self.states())
            with patch('inventory.reservations.audit'),self.assertRaises(IntegrityError):self.hold()
            self.assertEqual(before,self.states())
            original=reservation_coverage._complete;seen=[]
            def after_seal():
                original();seen.append(CostValueEvent.objects.filter(reservation_event_id__isnull=False,sealed=True).count())
                raise RuntimeError('Synthetic after seal')
            with patch('inventory.reservation_coverage._complete',side_effect=after_seal),self.assertRaises(RuntimeError):self.hold()
            self.assertEqual(seen,[1]);self.assertEqual(before,self.states());self.assertTrue(self.hold().cost_event.sealed)

    def test_no_general_cost_permission_clerk_and_live_branch_before_replay(self):
        with tenant_context(self.f.a):
            self.book();actor=self.f.cashier.pk
            with self.assertRaises(PermissionDenied):self.hold(actor)
            assign_role(self.f.owner.pk,user_id=actor,role_code='inventory_clerk',branch_id=self.f.branch.pk)
            if not allowed(actor,'catalog.read'):assign_role(self.f.owner.pk,user_id=actor,role_code='catalog_reader')
            self.assertFalse(allowed(actor,'cost.read',[self.f.branch.pk]));key=uuid.uuid4();event=self.hold(actor,operation_key=key)
            self.assertNotIn('value',event.__dict__);self.assertTrue(self.release(event,actor).cost_event.sealed)
            revoke_branch_access(self.f.owner.pk,user_id=actor,branch_id=self.f.branch.pk)
            before=self.states()
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):self.hold(actor,operation_key=key)
            self.assertFalse(any('inventory_cost' in q['sql'].lower() for q in queries));self.assertEqual(before,self.states())
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):self.hold(self.f.owner.pk)

    def test_generic_routes_and_direct_mutation_remain_frozen(self):
        with tenant_context(self.f.a):
            self.book();first=self.hold();before=self.states()
            for action in (lambda:reserve_stock(self.f.owner.pk,**self.values()),
                lambda:change_reservation(self.f.owner.pk,reservation_id=first.reservation_id,kind='release',quantity=1,
                    expected_version=first.version,operation_key=uuid.uuid4(),reason='Still frozen'),
                lambda:StockBalance.objects.filter(branch=self.f.branch).update(reserved=0),
                lambda:StockReservation.objects.filter(pk=first.reservation_id).update(held=0,released=1),
                lambda:CostPool.objects.all().update(reserved=0)):
                with self.assertRaises(IntegrityError),transaction.atomic():action()
            self.assertEqual(before,self.states())

    def test_native_forged_plan_line_and_duplicate_physical_change_rejected(self):
        from inventory import reservations
        with tenant_context(self.f.a):
            self.book();before=self.states();original=CostValueEvent.objects.create
            for changes in ({'amount':2},{'value':'0.00'},{'balance_version':999},{'actor_id':str(self.f.cashier.pk)}, {'held_after':0}):
                def forged(**kwargs):
                    kwargs['reservation_snapshot']=copy.deepcopy(kwargs['reservation_snapshot'])|changes
                    return original(**kwargs)
                with patch('inventory.reservation_coverage.CostValueEvent.objects.create',side_effect=forged),self.assertRaises(IntegrityError):self.hold()
                self.assertEqual(before,self.states())
            real=reservations._event
            def duplicate(*args,**kwargs):
                result=real(*args,**kwargs);balance=StockBalance.objects.get(branch=self.f.branch,variant=self.f.variant)
                balance.version+=1;balance.save(update_fields=['version']);return result
            with patch('inventory.reservations._event',side_effect=duplicate),self.assertRaises(IntegrityError):self.hold()
            self.assertEqual(before,self.states())

    def test_restricted_runtime_positive_and_source_history_immutable_after_retirement(self):
        with tenant_context(self.f.a):
            opening,epoch=self.book();role='qa_hold_'+uuid.uuid4().hex[:10]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)));grant_tenant_runtime(cursor,self.f.a.schema_name,role)
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    first=self.hold();self.release(first);self.core.core.reverse(opening)
                    self.assertTrue(self.detail(epoch)['ledger_match'])
                for action in (lambda:ReservationEvent.objects.filter(pk=first.pk).update(reason='Edited'),
                    lambda:CostValueEvent.objects.filter(pk=first.cost_event.pk).update(reservation_snapshot={}),
                    lambda:CostValueLine.objects.filter(reservation_event=first).update(after_value=0),
                    lambda:StockMovement.objects.create(reservation_event=first,branch=self.f.branch,variant=self.f.variant,
                        delta=-1,before=2,after=1,reserved_after=0,variant_snapshot=first.reservation.variant_snapshot)):
                    with self.assertRaises(IntegrityError),transaction.atomic():action()
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)));cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_integer_release_headroom_and_retirement_preserved(self):
        with tenant_context(self.f.a):
            StockBalance.objects.filter(branch=self.f.branch,variant=self.f.variant).update(version=2147483645)
            opening,epoch=self.book();first=self.hold();self.release(first)
            self.assertEqual(StockBalance.objects.get(branch=self.f.branch,variant=self.f.variant).version,2147483647)
            self.core.core.reverse(opening);self.assertTrue(self.detail(epoch)['ledger_match'])

    def test_no_inverse_headroom_fails_without_writes(self):
        with tenant_context(self.f.a):
            StockBalance.objects.filter(branch=self.f.branch,variant=self.f.variant).update(version=2147483646)
            self.book();before=self.states()
            with self.assertRaises(IntegrityError):self.hold()
            self.assertEqual(before,self.states())

    def test_independent_same_key_and_competing_full_holds_and_releases_once(self):
        with tenant_context(self.f.a):self.book()
        key=uuid.uuid4();results=self.f.parallel([lambda:self.hold(quantity=2,operation_key=key)]*2)
        self.assertEqual(results[0],results[1]);self.assertIsNotNone(results[0])
        with tenant_context(self.f.a):first=ReservationEvent.objects.get(pk=results[0])
        results=self.f.parallel([lambda:self.release(first)]*2)
        self.assertEqual(sum(x is not None for x in results),1)
        with tenant_context(self.f.a):self.assertEqual(CostValueEvent.objects.filter(reservation_event_id__isnull=False).count(),2)
        results=self.f.parallel([lambda:self.hold(quantity=2)]*2)
        self.assertEqual(sum(x is not None for x in results),1)
        with tenant_context(self.f.a):self.release(ReservationEvent.objects.get(pk=next(x for x in results if x)))

    def test_tracked_hold_release_inactive_identity_still_releases(self):
        from catalog.services import create_product,create_variant,update_variant
        from catalog_tests.test_catalog import CONTACT
        from inventory.receiving import receive_stock
        with tenant_context(self.f.a):
            product=create_product(self.f.owner.pk,code_value='HOLD-CONTACT',name='Synthetic tracked hold',kind='contact_lens')
            variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='HOLD-CONTACT',unit='box',base_price='999',specifications=CONTACT)
            receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=variant.pk,quantity=1,lot_code='HOLD-LOT',
                expires_on=timezone.localdate()+timedelta(days=1),operation_key=uuid.uuid4(),reason='Synthetic tracked hold')
            position=StockPosition.objects.get(variant=variant);self.book();before=self.states()
            with patch('inventory.reservations.change_position'),self.assertRaises(IntegrityError):self.hold(variant_id=variant.pk,position_id=position.pk)
            self.assertEqual(self.states(),before)
            first=self.hold(variant_id=variant.pk,position_id=position.pk)
            with self.assertRaises(ValidationError):self.hold(variant_id=variant.pk,position_id=position.pk)
            update_variant(self.f.owner.pk,variant_id=variant.pk,expected_version=1,base_price='998',active=False)
            self.release(first);position.refresh_from_db();self.assertEqual((position.on_hand,position.reserved),(1,0))

    def test_history_refuses_downgrade_before_guard_removal(self):
        with tenant_context(self.f.a):
            self.book();first=self.hold();before=self.states()
            with self.assertRaisesMessage(RuntimeError,'Refuse lossy'):MigrationExecutor(connection).migrate([('inventory','0019_current_book_lifecycle')])
            self.assertEqual(before,self.states())
            with connection.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM django_migrations WHERE app='inventory' AND name='0020_reservation_coverage'")
                self.assertEqual(cursor.fetchone()[0],1)
            self.assertTrue(self.release(first).cost_event.sealed)

    def test_missing_coverage_exhaustion_bad_quantity_identity_and_inactive_fail(self):
        from catalog.services import update_variant
        with tenant_context(self.f.a):
            self.book();before=self.states()
            for changes in ({'variant_id':uuid.uuid4()},{'quantity':3},{'quantity':0},{'quantity':True},{'position_id':uuid.uuid4()}):
                with self.assertRaises(ValidationError):self.hold(**changes)
                self.assertEqual(self.states(),before)
            update_variant(self.f.owner.pk,variant_id=self.f.variant.pk,expected_version=1,base_price='998',active=False)
            before=self.states()
            with self.assertRaises(ValidationError):self.hold()
            self.assertEqual(self.states(),before)

    def test_explicit_known_zero_and_missing_source_or_value_line_cannot_commit(self):
        from inventory.opening_posting import post_opening
        with tenant_context(self.f.a):
            values=self.core.core.values()
            for row in values['values']:row.update(value='0.00',zero_reason='Synthetic explicit free opening')
            opening=post_opening(self.f.owner.pk,**values);epoch=seed_epoch(self.f.owner.pk,**self.core.values(opening))
            before=self.states();money=JournalEntry.objects.count()
            with patch('inventory.reservation_coverage.reservations._reserve_stock'),self.assertRaises(IntegrityError):self.hold()
            self.assertEqual(self.states(),before)
            with patch('inventory.reservation_coverage.CostValueLine.objects.create'),self.assertRaises(IntegrityError):self.hold()
            self.assertEqual(self.states(),before)
            first=self.hold();self.release(first);self.assertEqual(JournalEntry.objects.count(),money)
            self.assertTrue(self.detail(epoch)['ledger_match'])

    def test_archive_under_sql_role_denied_current_stock_catalog_and_constant_queries(self):
        with tenant_context(self.f.a):
            opening,epoch=self.book();first=self.hold()
            with CaptureQueriesContext(connection) as early:self.detail(epoch)
            self.release(first)
            with CaptureQueriesContext(connection) as later:self.detail(epoch)
            self.assertEqual(len(early),len(later));self.core.core.reverse(opening)
            role='qa_hold_read_'+uuid.uuid4().hex[:10]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA {},public TO {}').format(sql.Identifier(self.f.a.schema_name),sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}').format(sql.Identifier(self.f.a.schema_name),sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT UPDATE ON access_accesslock TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT EXECUTE ON FUNCTION inventory_assert_reservation_history(uuid) TO {}').format(sql.Identifier(role)))
                for table in ('inventory_stockbalance','inventory_stockposition','inventory_stockreservation','catalog_variant','catalog_product'):
                    cursor.execute(sql.SQL('REVOKE SELECT ON {} FROM {}').format(sql.Identifier(table),sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    data=self.detail(epoch);self.assertTrue(data['source_match'] and data['pool_match'] and data['ledger_match'])
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)));cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_expired_before_opening_hold_can_release_without_recosting_old_source(self):
        from catalog.services import create_product,create_variant
        from catalog_tests.test_catalog import CONTACT
        from inventory.receiving import receive_stock
        today=timezone.localdate()
        with tenant_context(self.f.a):
            product=create_product(self.f.owner.pk,code_value='EXPIRED-HOLD',name='Synthetic expired hold',kind='contact_lens')
            variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='EXPIRED-HOLD',unit='box',base_price='999',specifications=CONTACT)
            with patch('inventory.tracking.timezone.localdate',return_value=today-timedelta(days=2)):
                receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=variant.pk,quantity=1,lot_code='EXPIRED-HOLD',
                    expires_on=today-timedelta(days=1),operation_key=uuid.uuid4(),reason='Synthetic earlier receipt')
                position=StockPosition.objects.get(variant=variant)
                old=reserve_stock(self.f.owner.pk,**self.values(variant_id=variant.pk,position_id=position.pk))
            _,epoch=self.book();first=self.release(old)
            self.assertFalse(CostValueEvent.objects.filter(reservation_event=old).exists())
            self.assertTrue(first.cost_event.sealed);self.assertTrue(self.detail(epoch)['ledger_match'])


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class MixedReservationDeliveryTests(TransactionTestCase):
    def setUp(self):
        from inventory_tests.test_delivery_posting import ValuedDeliveryPostingTests
        self.core=ValuedDeliveryPostingTests();self.core.client=self.client
        self.addCleanup(self.core.doCleanups);self.core.setUp();self.f=self.core.f
    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    def test_actual_hold_delivery_saved_cost_correction_release_retirement_share_one_chain(self):
        from inventory.opening_posting import reverse_opening
        with tenant_context(self.f.a):
            opening,epoch=self.core.review.book();before_moves=StockMovement.objects.count()
            hold=_reserve_valued_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,
                quantity=1,operation_key=uuid.uuid4(),reason='Synthetic mixed hold')
            delivery=self.core.post();pool=epoch.pools.get();self.assertEqual((pool.quantity,pool.reserved,pool.version),(1,1,3))
            self.core.reverse(delivery)
            _release_valued_stock(self.f.owner.pk,reservation_id=hold.reservation_id,quantity=1,expected_version=hold.version,
                operation_key=uuid.uuid4(),reason='Synthetic mixed release')
            pool.refresh_from_db();self.assertEqual((pool.quantity,pool.reserved,pool.version),(2,0,5))
            self.assertEqual(pool.value,opening.total)
            reverse_opening(self.f.owner.pk,branch_id=self.f.branch.pk,opening_id=opening.pk,effective_on=timezone.localdate(),
                operation_key=uuid.uuid4(),reason='Synthetic mixed retirement')
            self.assertEqual(StockMovement.objects.count(),before_moves+2)
            self.assertEqual(list(CostValueLine.objects.filter(pool=pool).order_by('before_version').values_list('before_version','after_version')),
                [(0,1),(1,2),(2,3),(3,4),(4,5),(5,6)])
            data=self.core.detail(epoch);self.assertTrue(data['source_match'] and data['pool_match'] and data['ledger_match'])
