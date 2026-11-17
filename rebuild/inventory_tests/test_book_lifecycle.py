"""Actual daily sources followed by current-book admission/retirement, on PostgreSQL."""
import uuid
from decimal import Decimal
from unittest.mock import patch
from psycopg import sql
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction, IntegrityError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from django_tenants.utils import tenant_context
from catalog.services import create_product, create_variant
from directory.db_roles import grant_tenant_runtime
from finance.models import JournalEntry
from inventory.empty_coverage import review_empty_coverage
from inventory.empty_admission import admit_empty_coverage
from inventory.opening_posting import reverse_opening
from inventory.models import CostPool, CostValueLine, StockBalance, StockMovement, StockPosition, StockReservation
from inventory_tests import test_delivery_posting as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CurrentBookLifecycleTests(TransactionTestCase):
    def setUp(self):
        self.core=fixtures.ValuedDeliveryPostingTests();self.core.client=self.client
        self.addCleanup(self.core.doCleanups);self.core.setUp();self.f=self.core.f

    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    def empty(self,epoch):
        code='LIFECYCLE-'+uuid.uuid4().hex[:10]
        product=create_product(self.f.owner.pk,code_value=code,name='Synthetic zero lifecycle',kind='accessory')
        variant=create_variant(self.f.owner.pk,product_id=product.pk,sku=code,unit='piece',base_price='999',specifications={'size':'Synthetic'})
        snapshot=review_empty_coverage(self.f.owner.pk,branch_id=self.f.branch.pk,epoch_id=epoch.pk,variant_id=variant.pk)['snapshot']
        return dict(branch_id=self.f.branch.pk,epoch_id=epoch.pk,variant_id=variant.pk,snapshot=snapshot,
                    operation_key=uuid.uuid4(),reason='Synthetic current-book coverage')

    def retirement(self,opening,actor=None,**changes):
        return reverse_opening(actor or self.f.owner.pk,**(dict(branch_id=self.f.branch.pk,opening_id=opening.pk,
            effective_on=timezone.localdate(),operation_key=uuid.uuid4(),reason='Synthetic current-book retirement')|changes))

    def physical(self):
        return (list(StockBalance.objects.order_by('id').values_list('id','on_hand','reserved','version')),
                list(StockMovement.objects.order_by('id').values_list('id',flat=True)))

    def test_admit_after_actual_issue_then_correct_and_retire_original_sources_once(self):
        with tenant_context(self.f.a):
            opening,epoch=self.core.review.book();delivery=self.core.post();issued=epoch.pools.get()
            values=self.empty(epoch);before=JournalEntry.objects.count();source=admit_empty_coverage(self.f.owner.pk,**values)
            self.assertTrue(source.sealed);issued.refresh_from_db()
            self.assertEqual((issued.quantity,issued.value,issued.version),(1,Decimal('8.51'),2))
            self.assertEqual(JournalEntry.objects.count(),before)
            self.core.reverse(delivery);physical=self.physical();key=uuid.uuid4()
            correction=self.retirement(opening,operation_key=key)
            self.assertEqual(self.retirement(opening,operation_key=key).pk,correction.pk)
            self.assertEqual(admit_empty_coverage(self.f.owner.pk,**values).pk,source.pk)
            self.assertEqual(self.physical(),physical)
            issued.refresh_from_db();source.pool.refresh_from_db()
            self.assertEqual((issued.quantity,issued.value,issued.version),(0,Decimal(0),4))
            self.assertEqual(source.pool.version,2)
            event=correction.costvalueevent
            for line in event.lines.select_related('reverses__event'):
                self.assertEqual(line.reverses.after_version,1)
                self.assertIsNone(line.reverses.event.delivery_id)
                self.assertEqual(line.before_version,3 if line.pool_id==issued.pk else 1)
            self.assertEqual(event.lines.count(),2)
            self.assertEqual(JournalEntry.objects.count(),before+2) # saved COGS inverse + opening inverse
            data=self.core.detail(epoch)
            self.assertFalse(data['active']);self.assertTrue(data['source_match'] and data['pool_match'] and data['ledger_match'])

    def test_zero_value_and_multiple_corrected_versions_retire_without_fake_journal(self):
        with tenant_context(self.f.a):
            opening,epoch=self.core.review.book(value='0.00');delivery=self.core.post();self.core.reverse(delivery)
            before=JournalEntry.objects.count();physical=self.physical();row=self.retirement(opening)
            self.assertEqual(JournalEntry.objects.count(),before);self.assertEqual(self.physical(),physical)
            self.assertEqual(row.costvalueevent.lines.get().before_version,3)
            self.assertTrue(self.core.detail(epoch)['ledger_match'])

    def test_outstanding_source_and_forged_closing_identity_fail_without_writes(self):
        with tenant_context(self.f.a):
            opening,epoch=self.core.review.book();delivery=self.core.post();before=self.core.states()
            with self.assertRaises(IntegrityError):self.retirement(opening)
            with self.assertRaises(IntegrityError),transaction.atomic(),connection.cursor() as cursor:
                cursor.execute('SELECT inventory_assert_current_book(%s,NULL,%s)',[epoch.pk,uuid.uuid4()])
            self.assertEqual(self.core.states(),before)
            self.core.reverse(delivery);self.assertTrue(self.retirement(opening).sealed)

    def test_retirement_after_seal_fault_rolls_back_journal_pool_and_consumption_then_retries(self):
        from inventory import value_events
        with tenant_context(self.f.a):
            opening,epoch=self.core.review.book();delivery=self.core.post();self.core.reverse(delivery)
            before=self.core.states();complete=value_events._complete;observed=[]
            def fail_after_complete():
                complete();observed.append(CostPool.objects.get(epoch=epoch).version)
                raise RuntimeError('Synthetic after-retirement-seal failure')
            with patch('inventory.value_events._complete',side_effect=fail_after_complete),self.assertRaises(RuntimeError):
                self.retirement(opening)
            self.assertEqual(observed,[4]);self.assertEqual(self.core.states(),before)
            self.assertTrue(self.retirement(opening).sealed)

    def test_current_authority_and_tenant_are_required_for_lifecycle_and_replay(self):
        with tenant_context(self.f.a):
            opening,epoch=self.core.review.book();delivery=self.core.post();self.core.reverse(delivery)
            values=self.empty(epoch);before=self.core.states()
            for action in (lambda:self.retirement(opening,actor=self.f.cashier.pk),
                           lambda:admit_empty_coverage(self.f.cashier.pk,**values)):
                with self.assertRaises(PermissionDenied):action()
            self.assertEqual(self.core.states(),before)
            source=admit_empty_coverage(self.f.owner.pk,**values)
        with tenant_context(self.f.b):
            with self.assertRaises((PermissionDenied,ValidationError)):admit_empty_coverage(self.f.owner.pk,**values)
        with tenant_context(self.f.a):
            with self.assertRaises(ValidationError):admit_empty_coverage(self.f.owner.pk,**(values|{'reason':'Changed intent'}))
            self.assertEqual(admit_empty_coverage(self.f.owner.pk,**values).pk,source.pk)

    def test_restricted_runtime_current_admission_retirement_and_direct_pool_edit_denied(self):
        with tenant_context(self.f.a):
            opening,epoch=self.core.review.book();delivery=self.core.post();self.core.reverse(delivery)
            values=self.empty(epoch);role='qa_lifecycle_'+uuid.uuid4().hex[:10]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                grant_tenant_runtime(cursor,self.f.a.schema_name,role)
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    self.assertTrue(admit_empty_coverage(self.f.owner.pk,**values).sealed)
                    self.assertTrue(self.retirement(opening).sealed)
                with self.assertRaises(IntegrityError),transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    CostPool.objects.filter(epoch=epoch).update(version=6)
                self.assertTrue(self.core.detail(epoch)['ledger_match'])
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_current_version_retirement_refuses_lossy_downgrade(self):
        with tenant_context(self.f.a):
            opening,epoch=self.core.review.book();delivery=self.core.post();self.core.reverse(delivery);self.retirement(opening)
            before=self.core.states()
            with self.assertRaisesMessage(RuntimeError,'Refuse lossy lifecycle downgrade'):
                MigrationExecutor(connection).migrate([('inventory','0018_delivery_source_guards')])
            self.assertEqual(self.core.states(),before);self.assertTrue(self.core.detail(epoch)['ledger_match'])

    def test_independent_competing_retirements_consume_initial_sources_once(self):
        with tenant_context(self.f.a):
            opening,epoch=self.core.review.book();delivery=self.core.post();self.core.reverse(delivery)
            def retire():return self.retirement(opening)
            results=self.f.parallel([retire,retire])
            self.assertEqual(sum(x is not None for x in results),1)
            self.assertEqual(CostValueLine.objects.filter(pool__epoch=epoch,reverses__after_version=1).count(),1)
            self.assertTrue(self.core.detail(epoch)['ledger_match'])

    def test_native_version_capacity_reserves_saved_corrections_and_retirement(self):
        with tenant_context(self.f.a),connection.cursor() as cursor:
            for args,expected in (((2147483645,0,1,-1,0),True),((2147483646,0,1,-1,0),False),
                ((2147483646,1,1,1,0),True),((2147483646,1,1,1,1),False),
                ((2147483643,1,1,-1,1),True),((2147483644,1,1,-1,1),False),
                ((1,0,1,1,0),False),((1,-1,1,-1,0),False),((1,0,0,-1,0),False),((1,0,1,0,0),False)):
                cursor.execute('SELECT inventory_version_capacity(%s,%s,%s,%s,%s)',args)
                self.assertIs(cursor.fetchone()[0],expected)

    def test_physical_version_last_reversible_pair_and_retirement_without_physical_increment(self):
        with tenant_context(self.f.a):
            # Synthetic pre-opening boundary; no guard disabled or current book rewritten.
            StockBalance.objects.filter(branch=self.f.branch,variant=self.f.variant).update(version=2147483645)
            opening,epoch=self.core.review.book();delivery=self.core.post();self.core.reverse(delivery)
            self.assertEqual(StockBalance.objects.get(branch=self.f.branch,variant=self.f.variant).version,2147483647)
            self.retirement(opening);self.assertTrue(self.core.detail(epoch)['ledger_match'])

    def test_physical_version_with_no_correction_headroom_rejects_entire_issue(self):
        with tenant_context(self.f.a):
            StockBalance.objects.filter(branch=self.f.branch,variant=self.f.variant).update(version=2147483646)
            self.core.review.book();before=self.core.states()
            with self.assertRaisesMessage(IntegrityError,'balance version correction capacity exhausted'):self.core.post()
            self.assertEqual(self.core.states(),before)

    def test_native_current_book_rejects_physical_version_and_value_chain_drift(self):
        with tenant_context(self.f.a):
            _,epoch=self.core.review.book();self.core.post();before=self.core.states()
            for changes in ({'balance_version':999},{'value':Decimal('9.99')}):
                # Negative corruption probe by migration owner only, rolled back including DDL.
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute('ALTER TABLE inventory_costpool DISABLE TRIGGER inventory_pool_seed_guard')
                    CostPool.objects.filter(epoch=epoch).update(**changes)
                    cursor.execute('ALTER TABLE inventory_costpool ENABLE TRIGGER inventory_pool_seed_guard')
                    with self.assertRaises(IntegrityError),transaction.atomic():
                        cursor.execute('SELECT inventory_assert_current_book(%s,NULL,NULL)',[epoch.pk])
                    transaction.set_rollback(True)
                self.assertEqual(self.core.states(),before)

    def test_tracked_position_and_reservation_last_reversible_pair_then_retirement(self):
        from datetime import timedelta
        from catalog_tests.test_catalog import CONTACT
        from inventory.receiving import receive_stock
        with tenant_context(self.f.a):
            product=create_product(self.f.owner.pk,code_value='LIFECYCLE-CONTACT',name='Synthetic tracked',kind='contact_lens')
            variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='LIFECYCLE-CONTACT',unit='box',base_price='999',specifications=CONTACT)
            receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=variant.pk,quantity=1,lot_code='LIFECYCLE-LOT',
                expires_on=timezone.localdate()+timedelta(days=1),operation_key=uuid.uuid4(),reason='Synthetic tracked boundary')
            position=StockPosition.objects.get(variant=variant);self.f.revision(variant_id=variant.pk)
            self.core.sale.source([self.core.sale.row(variant.sku)],positions=[position.pk])
            StockPosition.objects.filter(pk=position.pk).update(version=2147483645)
            StockReservation.objects.filter(variant=variant).update(version=2147483645)
            opening,epoch=self.core.review.book();delivery=self.core.post();self.core.reverse(delivery)
            position.refresh_from_db();self.assertEqual(position.version,2147483647)
            self.assertEqual(StockReservation.objects.get(variant=variant).version,2147483647)
            self.retirement(opening);self.assertTrue(self.core.detail(epoch)['ledger_match'])

    def test_reservation_without_correction_headroom_rejects_entire_issue(self):
        with tenant_context(self.f.a):
            StockReservation.objects.filter(variant=self.f.variant).update(version=2147483646)
            self.core.review.book();before=self.core.states()
            with self.assertRaisesMessage(IntegrityError,'reservation version correction capacity exhausted'):self.core.post()
            self.assertEqual(self.core.states(),before)

    def test_additive_lifecycle_roundtrip_preserves_opening_then_daily_history_and_public_absence(self):
        with tenant_context(self.f.a):
            opening,epoch=self.core.review.book()
            before=self.core.states()
            try:
                MigrationExecutor(connection).migrate([('inventory','0018_delivery_source_guards')])
                with connection.cursor() as cursor:
                    cursor.execute("SELECT to_regprocedure(current_schema()||'.inventory_assert_current_book(uuid,uuid,uuid)')")
                    self.assertIsNone(cursor.fetchone()[0])
                with self.assertRaises(IntegrityError),transaction.atomic():CostPool.objects.filter(epoch=epoch).update(version=3)
            finally:MigrationExecutor(connection).migrate([('inventory','0019_current_book_lifecycle')])
            self.assertEqual(self.core.states(),before)
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regprocedure('public.inventory_assert_current_book(uuid,uuid,uuid)')")
                self.assertIsNone(cursor.fetchone()[0])
                cursor.execute("SELECT prosecdef FROM pg_proc WHERE oid=to_regprocedure(current_schema()||'.inventory_assert_current_book(uuid,uuid,uuid)')")
                self.assertFalse(cursor.fetchone()[0])
            delivery=self.core.post();self.core.reverse(delivery)
            self.assertTrue(self.retirement(opening).sealed)
