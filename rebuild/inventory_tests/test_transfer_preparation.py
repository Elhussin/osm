import copy
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from psycopg import sql
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, connections, transaction, DatabaseError, ProgrammingError, IntegrityError, close_old_connections
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.authorization import allowed
from access.services import assign_role, revoke_branch_access
from catalog.services import create_product, create_variant
from catalog_tests.test_catalog import CONTACT
from finance.models import JournalCounter
from finance.setup_services import create_account, change_account
from directory.db_roles import grant_tenant_runtime
from inventory.models import StockBalance, StockPosition, CostPool, CostEpoch, CostTransfer, CostTransferLeg
from inventory.receiving import receive_stock
from inventory.reservation_coverage import _reserve_valued_stock
from inventory.transfer_setup import revise_transfer_accounting
from inventory.transfer_preparation import _prepare_valued_transfer
from inventory_tests import test_transfer_cost as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test', 'b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TransferPreparationTests(TransactionTestCase):
    def setUp(self):
        self.h = fixtures.TransferCostReviewTests(); self.h.client = self.client
        self.addCleanup(self.h.doCleanups); self.h.setUp(); self.f = self.h.f
        with tenant_context(self.f.a):
            self.clearing = create_account(self.f.owner.pk, code='PREPARE-CLEARING', name='Synthetic private clearing',
                kind='asset', normal_side='debit', is_group=False, operation_key=uuid.uuid4(), reason='Synthetic setup').account

    def tearDown(self): connection.set_schema_to_public(); super().tearDown()

    def configure(self, version=0, **changes):
        return revise_transfer_accounting(self.f.owner.pk, **(dict(expected_version=version, state='configured',
            clearing_code=self.clearing.code, operation_key=uuid.uuid4(), reason='Synthetic saved config') | changes))

    def book(self, configured=True, value='17.03'):
        result = self.h.books(source_value=value)
        if configured: self.configure()
        return result

    def values(self, **changes):
        variant = changes.get('variant_id', self.f.variant.pk)
        return dict(source_branch_id=self.f.branch.pk, destination_branch_id=self.h.destination.pk,
            variant_id=variant, quantity=1,
            expected_source_version=StockBalance.objects.get(branch=self.f.branch, variant_id=variant).version,
            expected_destination_version=StockBalance.objects.get(branch=self.h.destination, variant_id=variant).version) | changes

    def call(self, actor=None, **changes):
        values = self.values(**changes)
        with transaction.atomic(): return _prepare_valued_transfer(actor or self.f.owner.pk, **values)

    def state(self):
        return self.h.state(), list(JournalCounter.objects.values()), CostTransfer.objects.count(), CostTransferLeg.objects.count()

    def locked_elsewhere(self, model, pk):
        def worker():
            close_old_connections()
            try:
                with tenant_context(self.f.a):
                    try:
                        with transaction.atomic(): list(model.objects.select_for_update(nowait=True).filter(pk=pk))
                    except DatabaseError as error:
                        if getattr(error.__cause__, 'sqlstate', None) == '55P03': return True
                        raise
                    return False
            finally: connections.close_all()
        with ThreadPoolExecutor(1) as pool: return pool.submit(worker).result(timeout=20)

    def test_real_saved_config_exact_paired_plan_no_writes_and_transaction_boundary(self):
        with tenant_context(self.f.a):
            self.book(); values = self.values(); before = self.state()
            with self.assertRaises(RuntimeError): _prepare_valued_transfer(self.f.owner.pk, **values)
            plan = self.call()
            self.assertEqual(plan['transfer']['transferred_cost'], '8.52')
            self.assertEqual(plan['configuration_version'], 1)
            self.assertEqual([row['branch_id'] for row in plan['journals']], [str(self.f.branch.pk), str(self.h.destination.pk)])
            self.assertEqual([row['total_debit'] for row in plan['journals']], ['8.52', '8.52'])
            self.assertEqual(plan['physical_changes'], [])
            self.assertEqual(plan['journal_counter']['forward_entries'], 2)
            self.assertEqual(plan['journal_counter']['correction_entries'], 2)
            self.assertFalse(plan['posting_enabled']); self.assertFalse(plan['full_inverse_capacity_verified'])
            self.assertEqual(self.call(expected_snapshot=plan), plan)
            self.assertEqual(before, self.state())

    def test_saved_missing_blocked_renamed_mapping_and_old_snapshot_cannot_be_used(self):
        with tenant_context(self.f.a):
            self.book(configured=False)
            with self.assertRaises(ValidationError): self.call()
            self.configure(); plan = self.call()
            change_account(self.f.owner.pk, account_id=self.clearing.pk, action='rename', expected_version=1,
                name='Synthetic changed mapping', operation_key=uuid.uuid4(), reason='Synthetic stale account')
            with self.assertRaises(ValidationError): self.call()
            self.configure(1)
            with self.assertRaises(ValidationError): self.call(expected_snapshot=plan)
            self.assertEqual(self.call()['configuration_version'], 2)
            self.configure(2, state='blocked', clearing_code=None)
            before = self.state()
            with self.assertRaises(ValidationError): self.call()
            self.assertEqual(before, self.state())

    def test_strict_stale_stock_snapshot_and_actual_hold_never_consumed(self):
        with tenant_context(self.f.a):
            self.book(); old = self.call(); values = self.values(); before = self.state()
            for changes in [dict(expected_source_version=True), dict(expected_source_version=1.0),
                dict(expected_destination_version=0), dict(expected_position_version=1),
                dict(expected_destination_position_version=1), dict(quantity=True), dict(quantity=0)]:
                with self.assertRaises(ValidationError): self.call(**changes)
            for changes in [dict(posting_enabled=True), dict(configuration_version=True), dict(configuration_id=str(uuid.uuid4()))]:
                bad = copy.deepcopy(old); bad.update(changes)
                with self.assertRaises(ValidationError): self.call(expected_snapshot=bad)
            self.assertEqual(before, self.state())
            _reserve_valued_stock(self.f.owner.pk, branch_id=self.f.branch.pk, variant_id=self.f.variant.pk,
                quantity=1, operation_key=uuid.uuid4(), reason='Synthetic held source')
            with self.assertRaises(ValidationError), transaction.atomic(): _prepare_valued_transfer(self.f.owner.pk, **values)
            with self.assertRaises(ValidationError): self.call(expected_snapshot=old)
            with self.assertRaises(ValidationError): self.call(quantity=2)
            before = self.state(); plan = self.call()
            self.assertEqual(plan['transfer']['source']['reserved'], 1)
            self.assertEqual(plan['transfer']['transferred_cost'], '8.52'); self.assertEqual(before, self.state())

    def test_business_clerk_both_branches_without_financial_grants_and_live_denial_before_source(self):
        with tenant_context(self.f.a):
            self.book(); actor = self.f.cashier.pk; values = self.values()
            self.f.cashier.is_superuser = True; self.f.cashier.save(update_fields=['is_superuser'])
            assign_role(self.f.owner.pk, user_id=actor, role_code='inventory_clerk', branch_id=self.f.branch.pk)
            if not allowed(actor, 'catalog.read'): assign_role(self.f.owner.pk, user_id=actor, role_code='catalog_reader')
            with CaptureQueriesContext(connection) as queries, self.assertRaises(PermissionDenied), transaction.atomic():
                _prepare_valued_transfer(actor, **values)
            self.assertFalse(any('inventory_transferaccountingrevision' in q['sql'].lower() or 'inventory_cost' in q['sql'].lower() for q in queries))
            assign_role(self.f.owner.pk, user_id=actor, role_code='inventory_clerk', branch_id=self.h.destination.pk)
            self.assertFalse(allowed(actor, 'cost.read', [self.f.branch.pk, self.h.destination.pk]))
            self.assertFalse(allowed(actor, 'ledger.read', [self.f.branch.pk, self.h.destination.pk]))
            before = self.state()
            # Confidential return is private backend input, never a business DTO.
            self.assertEqual(self.call(actor)['transfer']['actor_id'], str(actor)); self.assertEqual(before, self.state())
            revoke_branch_access(self.f.owner.pk, user_id=actor, branch_id=self.h.destination.pk)
            with CaptureQueriesContext(connection) as queries, self.assertRaises(PermissionDenied), transaction.atomic():
                _prepare_valued_transfer(actor, **values)
            self.assertFalse(any('inventory_transferaccountingrevision' in q['sql'].lower() for q in queries))
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied), transaction.atomic(): _prepare_valued_transfer(self.f.owner.pk, **values)

    def test_serial_same_identity_and_existing_or_absent_lot_positions_no_births(self):
        with tenant_context(self.f.a):
            cases = []
            for index in [1, 2]:
                product = create_product(self.f.owner.pk, code_value='PREP-LOT-'+str(index), name='Synthetic lot', kind='contact_lens')
                variant = create_variant(self.f.owner.pk, product_id=product.pk, sku='PREP-LOT-'+str(index), unit='box', base_price='999', specifications=CONTACT)
                lot = 'SYNTHETIC-PREP-'+str(index)
                for branch, code, quantity in [(self.f.branch.pk, lot, 2), (self.h.destination.pk, lot if index == 2 else lot+'-OTHER', 3)]:
                    receive_stock(self.f.owner.pk, branch_id=branch, variant_id=variant.pk, quantity=quantity,
                        lot_code=code, expires_on=timezone.localdate()+timedelta(days=1), operation_key=uuid.uuid4(), reason='Synthetic lot quantity')
                cases.append((variant, StockPosition.objects.get(branch=self.f.branch, variant=variant), index == 2))
            product = create_product(self.f.owner.pk, code_value='PREP-SERIAL', name='Synthetic serial', kind='device')
            serial = create_variant(self.f.owner.pk, product_id=product.pk, sku='PREP-SERIAL', unit='piece', base_price='999', specifications={'specification': 'Synthetic'})
            for branch, number in [(self.f.branch.pk, 'SYNTHETIC-PREP-1'), (self.h.destination.pk, 'SYNTHETIC-PREP-2')]:
                receive_stock(self.f.owner.pk, branch_id=branch, variant_id=serial.pk, quantity=1, serial=number,
                    operation_key=uuid.uuid4(), reason='Synthetic serial quantity')
            self.book(); before = self.state()
            for variant, source, present in cases:
                target = StockPosition.objects.filter(branch=self.h.destination, variant=variant, lot=source.lot).first()
                values = self.values(variant_id=variant.pk, position_id=source.pk, expected_position_version=source.version,
                    expected_destination_position_version=target.version if target else None)
                with transaction.atomic():
                    plan = _prepare_valued_transfer(self.f.owner.pk, **values)
                    self.assertEqual(plan['physical_changes'][1]['birth_required'], not present)
                    self.assertEqual(plan['physical_changes'][1]['id'], str(target.pk) if target else None)
                    self.assertTrue(self.locked_elsewhere(StockPosition, source.pk))
                    if target: self.assertTrue(self.locked_elsewhere(StockPosition, target.pk))
                with self.assertRaises(ValidationError), transaction.atomic():
                    _prepare_valued_transfer(self.f.owner.pk, **(values | {'expected_position_version': True}))
            source = StockPosition.objects.get(branch=self.f.branch, variant=serial)
            plan = self.call(variant_id=serial.pk, position_id=source.pk, expected_position_version=source.version)
            self.assertEqual(len(plan['physical_changes']), 1); change = plan['physical_changes'][0]
            self.assertEqual((change['id'], change['on_hand_before'], change['on_hand_after']), (str(source.pk), 1, 1))
            self.assertEqual(change['branch_after'], str(self.h.destination.pk)); self.assertFalse(change['birth_required'])
            self.assertEqual(before, self.state())

    def test_positive_cost_counter_local_forward_plus_correction_boundary_is_readonly(self):
        with tenant_context(self.f.a):
            self.book(); original = JournalCounter.objects.get(pk=1).next_number; before = self.state()
            try:
                JournalCounter.objects.filter(pk=1).update(next_number=9223372036854775807-3)
                with self.assertRaises(ValidationError): self.call()
                JournalCounter.objects.filter(pk=1).update(next_number=9223372036854775807-4)
                plan = self.call(); self.assertEqual(plan['journal_counter']['next_number'], 9223372036854775807-4)
                self.assertFalse(plan['full_inverse_capacity_verified'])
            finally: JournalCounter.objects.filter(pk=1).update(next_number=original)
            self.assertEqual(before, self.state())

    def test_zero_cost_has_no_journal_counter_reservation_or_business_effect(self):
        with tenant_context(self.f.a):
            self.book(value='0.00'); before = self.state(); plan = self.call()
            self.assertIsNone(plan['journal_counter'])
            self.assertTrue(all(not j['journal_required'] and not j['lines'] for j in plan['journals']))
            self.assertEqual(before, self.state())

    def test_independent_epoch_balance_pool_and_counter_locks_cover_both_sides(self):
        with tenant_context(self.f.a):
            self.book(); before = self.state(); values = self.values()
            resources = [(StockBalance, list(StockBalance.objects.filter(variant=self.f.variant).values_list('pk', flat=True))),
                (CostPool, list(CostPool.objects.filter(variant=self.f.variant).values_list('pk', flat=True))),
                (CostEpoch, list(CostEpoch.objects.values_list('pk', flat=True))), (JournalCounter, [1])]
            with transaction.atomic():
                _prepare_valued_transfer(self.f.owner.pk, **values)
                for model, ids in resources:
                    for pk in ids: self.assertTrue(self.locked_elsewhere(model, pk), (model.__name__, str(pk)))
            self.assertEqual(before, self.state())

    def test_production_sql_grants_can_prepare_but_cannot_forge_source(self):
        with tenant_context(self.f.a):
            self.book(); before = self.state(); role = 'qa_transfer_prepare_' + uuid.uuid4().hex[:10]
            with connection.cursor() as c:
                c.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                grant_tenant_runtime(c, self.f.a.schema_name, role)
                c.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(), connection.cursor() as c:
                    c.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    plan = self.call(); self.assertEqual(plan['transfer']['transferred_cost'], '8.52')
                    self.assertFalse(plan['posting_enabled'])
                    c.execute('SELECT has_table_privilege(%s,%s,%s)', [role, 'inventory_costtransfer', 'INSERT'])
                    self.assertTrue(c.fetchone()[0])
                    with self.assertRaises(IntegrityError), transaction.atomic():
                        CostTransfer.objects.create(snapshot={'posting_enabled': True})
                self.assertEqual(before, self.state())
            finally:
                with connection.cursor() as c:
                    c.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    c.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))
