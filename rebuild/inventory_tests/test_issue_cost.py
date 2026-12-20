import copy
import uuid
from datetime import timedelta
from decimal import localcontext
from psycopg import sql
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction, IntegrityError, ProgrammingError
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.authorization import allowed
from access.services import assign_role, revoke_branch_access
from catalog.services import create_product, create_variant, update_variant
from catalog_tests.test_catalog import CONTACT
from finance.setup_services import change_account, change_period
from inventory.cost_book import seed_epoch
from inventory.issue_cost import review_standalone_issue_cost, standalone_issue_readiness
from inventory.models import CostPool, CostValueEvent, CostValueLine, StockReservation, ReservationEvent, StockPosition
from inventory.receiving import receive_stock
from inventory.reservations import reserve_stock, change_reservation
from inventory.reservation_coverage import _reserve_valued_stock, _release_valued_stock
from inventory_tests import test_opening_posting as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test', 'b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class StandaloneIssueCostReviewTests(TransactionTestCase):
    def setUp(self):
        self.core = fixtures.OpeningPostingTests(); self.core.client = self.client
        self.addCleanup(self.core.doCleanups); self.core.setUp(); self.f = self.core.f

    def tearDown(self):
        connection.set_schema_to_public(); super().tearDown()

    def book(self, value='17.03'):
        values = self.core.values()
        for row in values['values']:
            row.update(value=value, zero_reason='Synthetic approved free stock' if value == '0.00' else '')
        opening = self.core.post(**values)
        epoch = seed_epoch(self.f.owner.pk, branch_id=self.f.branch.pk, opening_id=opening.pk,
            operation_key=uuid.uuid4(), reason='Synthetic issue review epoch')
        return opening, epoch

    def hold(self, **changes):
        return _reserve_valued_stock(self.f.owner.pk, **(dict(branch_id=self.f.branch.pk, variant_id=self.f.variant.pk,
            quantity=2, operation_key=uuid.uuid4(), reason='Synthetic standalone hold') | changes))

    def review(self, epoch, hold, actor=None, **changes):
        return review_standalone_issue_cost(actor or self.f.owner.pk, **(dict(branch_id=self.f.branch.pk,
            epoch_id=epoch.pk, reservation_id=hold.reservation_id, quantity=1, expected_version=hold.version) | changes))

    def ready(self, hold, actor=None, **changes):
        return standalone_issue_readiness(actor or self.f.owner.pk, **(dict(branch_id=self.f.branch.pk,
            reservation_id=hold.reservation_id, quantity=1, expected_version=hold.version) | changes))

    def state(self):
        return (self.core.counts(), CostValueEvent.objects.count(), CostValueLine.objects.count(), ReservationEvent.objects.count(),
            list(CostPool.objects.order_by('id').values_list('quantity', 'value', 'version', 'reserved', 'balance_version')),
            list(StockReservation.objects.order_by('id').values_list('quantity', 'held', 'issued', 'released', 'version', 'cancelled')),
            list(StockPosition.objects.order_by('id').values_list('on_hand', 'reserved', 'version')))

    def test_exact_partial_exhaustion_no_effects_and_public_issue_stays_fenced(self):
        with tenant_context(self.f.a):
            _, epoch = self.book(); hold = self.hold(); before = self.state()
            result = self.review(epoch, hold); plan = result['snapshot']
            self.assertEqual((plan['total_cost'], plan['pool']['value_after'], plan['pool']['quantity_after']), ('8.52', '8.51', 1))
            self.assertEqual((plan['held_after'], plan['issued_after'], plan['pool']['reserved_after']), (1, 1, 1))
            self.assertEqual(self.review(epoch, hold, quantity=2)['snapshot']['total_cost'], '17.03')
            self.assertEqual([r['debit'] for r in plan['journal']], ['8.52', '0.00'])
            self.assertEqual([r['credit'] for r in plan['journal']], ['0.00', '8.52'])
            self.assertEqual(self.review(epoch, hold, expected_snapshot=plan), result)
            self.assertFalse(any(result[k] for k in ('can_issue', 'can_post', 'stock_effects', 'journal_effects')))
            for field in ('base_price', 'reference', 'reason', 'customer', 'prescription', 'phone'):
                self.assertNotIn(field, str(plan))
            with self.assertRaises(IntegrityError):
                change_reservation(self.f.owner.pk, reservation_id=hold.reservation_id, kind='issue', quantity=1,
                    expected_version=hold.version, operation_key=uuid.uuid4(), reason='Public issue still fenced')
            self.assertEqual(self.state(), before)

    def test_explicit_zero_strict_inputs_canonical_tampering_and_decimal_independence(self):
        with tenant_context(self.f.a):
            _, epoch = self.book(value='0.00'); hold = self.hold(); before = self.state()
            plan = self.review(epoch, hold)['snapshot']; self.assertEqual((plan['total_cost'], plan['journal']), ('0.00', []))
            for quantity in (True, 1.0, 0, -1, '01', 3, None):
                with self.assertRaises(ValidationError): self.review(epoch, hold, quantity=quantity)
            for version in (True, 1.0, 0, 2, '01'):
                with self.assertRaises(ValidationError): self.review(epoch, hold, expected_version=version)
            for field, value in [('actor_id', str(uuid.uuid4())), ('company_id', str(uuid.uuid4())),
                                 ('quantity', True), ('total_cost', '1.00'), ('extra', 1)]:
                bad = copy.deepcopy(plan); bad[field] = value
                with self.assertRaises(ValidationError): self.review(epoch, hold, expected_snapshot=bad)
            with self.assertRaises(ValidationError): self.review(epoch, hold, expected_snapshot=[])
            with localcontext() as context:
                context.prec = 2
                self.assertEqual(self.review(epoch, hold)['snapshot'], plan)
            self.assertEqual(before, self.state())

    def test_clerk_redaction_and_live_scope_before_source_cost_or_stale_snapshot(self):
        with tenant_context(self.f.a):
            _, epoch = self.book(); hold = self.hold(); actor = self.f.cashier.pk
            assign_role(self.f.owner.pk, user_id=actor, role_code='inventory_clerk', branch_id=self.f.branch.pk)
            if not allowed(actor, 'catalog.read'): assign_role(self.f.owner.pk, user_id=actor, role_code='catalog_reader')
            result = self.ready(hold, actor)
            self.assertEqual(set(result), {'reservation_id', 'branch_id', 'quantity', 'reservation_version',
                'can_issue', 'can_post', 'stock_effects', 'journal_effects'})
            self.assertFalse(allowed(actor, 'cost.read', [self.f.branch.pk]))
            self.f.cashier.is_superuser = True; self.f.cashier.save(update_fields=['is_superuser'])
            with CaptureQueriesContext(connection) as queries, self.assertRaises(PermissionDenied):
                self.review(epoch, hold, actor, expected_snapshot={'total_cost': '0.00'})
            self.assertFalse(any('inventory_cost' in q['sql'].lower() or 'inventory_stockreservation' in q['sql'].lower() for q in queries))
            revoke_branch_access(self.f.owner.pk, user_id=actor, branch_id=self.f.branch.pk)
            with CaptureQueriesContext(connection) as queries, self.assertRaises(PermissionDenied): self.ready(hold, actor)
            self.assertFalse(any('inventory_cost' in q['sql'].lower() or 'inventory_stockreservation' in q['sql'].lower() for q in queries))
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied): self.review(epoch, hold)
            with self.assertRaises(PermissionDenied): self.ready(hold)

    def test_actual_release_invalidates_snapshot_version_and_remaining_quantity(self):
        with tenant_context(self.f.a):
            _, epoch = self.book(); hold = self.hold(); old = self.review(epoch, hold)['snapshot']
            released = _release_valued_stock(self.f.owner.pk, reservation_id=hold.reservation_id, quantity=1,
                expected_version=hold.version, operation_key=uuid.uuid4(), reason='Synthetic release changes review')
            with self.assertRaises(ValidationError): self.review(epoch, hold)
            with self.assertRaises(ValidationError): self.review(epoch, released, expected_snapshot=old)
            self.assertEqual(self.review(epoch, released)['snapshot']['pool']['reserved_after'], 0)
            _release_valued_stock(self.f.owner.pk, reservation_id=hold.reservation_id, quantity=1,
                expected_version=released.version, operation_key=uuid.uuid4(), reason='Synthetic exhaust hold')
            with self.assertRaises(ValidationError): self.review(epoch, released, expected_version=released.version+1)

    def test_price_is_not_cost_catalog_staleness_and_inactive_source_denial(self):
        with tenant_context(self.f.a):
            _, epoch = self.book(); hold = self.hold(); old = self.review(epoch, hold)['snapshot']
            update_variant(self.f.owner.pk, variant_id=self.f.variant.pk, expected_version=self.f.variant.version,
                base_price='999.00', active=True)
            with self.assertRaises(ValidationError): self.review(epoch, hold, expected_snapshot=old)
            self.assertEqual(self.review(epoch, hold)['snapshot']['total_cost'], '8.52')
            self.f.variant.refresh_from_db()
            update_variant(self.f.owner.pk, variant_id=self.f.variant.pk, expected_version=self.f.variant.version,
                base_price='999.00', active=False)
            with self.assertRaises(ValidationError): self.review(epoch, hold)

    def test_current_accounts_period_and_epoch_required(self):
        with tenant_context(self.f.a):
            _, epoch = self.book(); hold = self.hold(); account = self.core.core.accounts['cogs']
            change_account(self.f.owner.pk, account_id=account.pk, action='disable', expected_version=1,
                operation_key=uuid.uuid4(), reason='Synthetic disabled cost account')
            with self.assertRaises(ValidationError): self.review(epoch, hold)
            change_account(self.f.owner.pk, account_id=account.pk, action='activate', expected_version=2,
                operation_key=uuid.uuid4(), reason='Synthetic enabled cost account')
            self.assertEqual(self.review(epoch, hold)['snapshot']['total_cost'], '8.52')
            change_period(self.f.owner.pk, period_id=self.f.period.pk, action='close', expected_version=1,
                operation_key=uuid.uuid4(), reason='Synthetic closed period')
            with self.assertRaises(ValidationError): self.review(epoch, hold)
            with self.assertRaises(ValidationError) as error: self.ready(hold)
            self.assertNotIn('COGS', str(error.exception))
            with self.assertRaises(PermissionDenied): self.review(epoch, hold, epoch_id=uuid.uuid4())

    def test_actual_stock_version_drift_unknown_pool_and_retirement_refuse_review(self):
        from inventory.models import StockBalance
        with tenant_context(self.f.a):
            opening, epoch = self.book(); hold = self.hold()
            balance = StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant)
            # Owner-only corruption probe; no runtime grant or production guard change.
            with connection.cursor() as cursor:
                cursor.execute('ALTER TABLE inventory_stockbalance DISABLE TRIGGER inventory_opening_balance_fence')
                cursor.execute('UPDATE inventory_stockbalance SET version=version+1 WHERE id=%s', [balance.pk])
            try:
                with self.assertRaises(ValidationError): self.review(epoch, hold)
                with self.assertRaises(ValidationError): self.ready(hold)
            finally:
                with connection.cursor() as cursor:
                    cursor.execute('UPDATE inventory_stockbalance SET version=version-1 WHERE id=%s', [balance.pk])
                    cursor.execute('ALTER TABLE inventory_stockbalance ENABLE TRIGGER inventory_opening_balance_fence')
            self.assertEqual(self.review(epoch, hold)['snapshot']['total_cost'], '8.52')
            released = _release_valued_stock(self.f.owner.pk, reservation_id=hold.reservation_id, quantity=1,
                expected_version=hold.version, operation_key=uuid.uuid4(), reason='Synthetic release before retirement')
            released = _release_valued_stock(self.f.owner.pk, reservation_id=hold.reservation_id, quantity=1,
                expected_version=released.version, operation_key=uuid.uuid4(), reason='Synthetic release all')
            self.core.reverse(opening)
            future = reserve_stock(self.f.owner.pk, branch_id=self.f.branch.pk, variant_id=self.f.variant.pk,
                quantity=1, operation_key=uuid.uuid4(), reason='Synthetic new unvalued hold')
            with self.assertRaises(PermissionDenied): self.review(epoch, future)
            with self.assertRaises(ValidationError): self.ready(future)

    def test_old_unvalued_issue_not_recosted_and_remaining_hold_has_known_forward_cost_only(self):
        with tenant_context(self.f.a):
            held = reserve_stock(self.f.owner.pk, branch_id=self.f.branch.pk, variant_id=self.f.variant.pk,
                quantity=2, operation_key=uuid.uuid4(), reason='Synthetic old hold')
            issued = change_reservation(self.f.owner.pk, reservation_id=held.reservation_id, kind='issue', quantity=1,
                expected_version=held.version, operation_key=uuid.uuid4(), reason='Synthetic old issue')
            before_events = list(ReservationEvent.objects.values_list('id', 'kind', 'quantity'))
            with self.assertRaises(ValidationError): self.ready(issued)
            _, epoch = self.book(); before = self.state(); plan = self.review(epoch, issued)['snapshot']
            self.assertEqual((plan['issued'], plan['held'], plan['total_cost']), (1, 1, '17.03'))
            self.assertFalse(CostValueEvent.objects.filter(reservation_event=issued).exists())
            self.assertEqual(before_events, list(ReservationEvent.objects.values_list('id', 'kind', 'quantity')))
            with self.assertRaises(IntegrityError):
                change_reservation(self.f.owner.pk, reservation_id=held.reservation_id, kind='reverse_issue',
                    issue_id=issued.pk, expected_version=issued.version, operation_key=uuid.uuid4(), reason='No old cost invention')
            self.assertEqual(before, self.state())

    def test_select_only_role_reviews_but_business_writes_remain_denied(self):
        with tenant_context(self.f.a):
            _, epoch = self.book(); hold = self.hold(); before = self.state(); role = 'qa_issue_review_' + uuid.uuid4().hex[:10]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA {},public TO {}').format(sql.Identifier(self.f.a.schema_name), sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}').format(sql.Identifier(self.f.a.schema_name), sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT UPDATE ON access_accesslock TO {}').format(sql.Identifier(role)))
                for helper in ('inventory_assert_delivery_journal', 'inventory_assert_reservation_history', 'inventory_assert_return_history'):
                    cursor.execute(sql.SQL('GRANT EXECUTE ON FUNCTION {}(uuid) TO {}').format(sql.Identifier(helper), sql.Identifier(role)))
            try:
                with transaction.atomic(), connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    self.assertEqual(self.review(epoch, hold)['snapshot']['total_cost'], '8.52')
                    self.assertEqual(self.ready(hold)['quantity'], 1)
                    with self.assertRaises(ProgrammingError), transaction.atomic():
                        StockReservation.objects.filter(pk=hold.reservation_id).update(version=2)
                self.assertEqual(before, self.state())
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('REVOKE EXECUTE ON FUNCTION inventory_assert_reservation_history(uuid) FROM {}').format(sql.Identifier(role)))
                with transaction.atomic(), connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    with self.assertRaises(ValidationError): self.review(epoch, hold)
                self.assertEqual(before, self.state())
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_contact_lot_and_serial_project_exact_identity_and_expiry_denies(self):
        with tenant_context(self.f.a):
            holds = []
            for kind, code, specs, identity in [('contact_lens', 'ISSUE-CONTACT', CONTACT,
                dict(lot_code='SYNTHETIC-ISSUE-LOT', expires_on=timezone.localdate()+timedelta(days=1))),
                ('device', 'ISSUE-DEVICE', {'specification': 'Synthetic'}, dict(serial='SYNTHETIC-ISSUE-SERIAL'))]:
                product = create_product(self.f.owner.pk, code_value=code, name='Synthetic issue tracking', kind=kind)
                variant = create_variant(self.f.owner.pk, product_id=product.pk, sku=code,
                    unit='box' if kind == 'contact_lens' else 'piece', base_price='999', specifications=specs)
                receive_stock(self.f.owner.pk, branch_id=self.f.branch.pk, variant_id=variant.pk, quantity=1,
                    operation_key=uuid.uuid4(), reason='Synthetic tracked receipt', **identity)
                position = StockPosition.objects.get(variant=variant)
                holds.append((variant, position))
            _, epoch = self.book()
            for variant, position in holds:
                hold = self.hold(variant_id=variant.pk, quantity=1, position_id=position.pk); before = self.state()
                plan = self.review(epoch, hold)['snapshot']
                self.assertEqual((plan['position']['id'], plan['position']['on_hand_after'], plan['total_cost']), (str(position.pk), 0, '17.03'))
                self.assertEqual(before, self.state())
                if position.lot_id:
                    # Lot expiry is mutable metadata: test its real persisted current value, restore in finally.
                    from inventory.models import StockLot
                    previous = position.lot.expires_on
                    StockLot.objects.filter(pk=position.lot_id).update(expires_on=timezone.localdate()-timedelta(days=1))
                    try:
                        with self.assertRaises(ValidationError): self.review(epoch, hold)
                    finally:
                        StockLot.objects.filter(pk=position.lot_id).update(expires_on=previous)


@override_settings(ALLOWED_HOSTS=["a.r05.test", "b.r05.test"], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class OwnedIssueCostReviewTests(TransactionTestCase):
    def tearDown(self):
        connection.set_schema_to_public(); super().tearDown()

    def test_owned_sales_hold_is_not_a_standalone_issue_source(self):
        from inventory_tests.test_delivery_cost import DeliveryCostReviewTests
        # Real owning order/hold fixture, no mocked OrderHold lookup or fabricated provider record.
        sale = DeliveryCostReviewTests(); sale.client = self.client
        self.addCleanup(sale.doCleanups); sale.setUp()
        with tenant_context(sale.f.a):
            _, epoch = sale.book(); hold = sale.sale.invoice.order_revision.holds.get().reservation
            with self.assertRaises(ValidationError):
                review_standalone_issue_cost(sale.f.owner.pk, branch_id=sale.f.branch.pk, epoch_id=epoch.pk,
                    reservation_id=hold.pk, quantity=1, expected_version=hold.version)
            with self.assertRaises(ValidationError):
                standalone_issue_readiness(sale.f.owner.pk, branch_id=sale.f.branch.pk,
                    reservation_id=hold.pk, quantity=1, expected_version=hold.version)
