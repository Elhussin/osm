"""Actual PG readonly proof controls; pure graph examples are not postings."""
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from contextlib import contextmanager
from queue import Queue
from threading import Event
import uuid

from psycopg import sql
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, connections, transaction, close_old_connections, ProgrammingError
from django.test import SimpleTestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django_tenants.utils import tenant_context
from access.services import assign_role, revoke_role
from inventory.cost_book import seed_epoch
from inventory.models import CostValueEvent, CostValueLine, CostBookProgress, CostBookSegment, CostBookEventOrder
from inventory.reservations import reserve_stock, change_reservation
from inventory.retained_graph import dependency_graph, inspect_retained_cost_graph
from inventory_tests import test_issue_cost as fixtures
from purchasing.posting import post_combined_purchase
from purchasing.services import save_draft
from purchasing_tests.test_posting import purchase_line
from suppliers.services import save_supplier
from django.utils import timezone


class DependencyGraphTests(SimpleTestCase):
    def example(self):
        events = [dict(id='root', source_id='opening', sealed=True),
                  dict(id='a', reservation_event_id='hold-a', sealed=True),
                  dict(id='b', reservation_event_id='hold-b', sealed=True)]
        def line(key, event, pool, before, after):
            return dict(id=key, event_id=event, pool_id=pool, before_version=before, after_version=after,
                        before_quantity=0 if before == 0 else 1, after_quantity=1,
                        before_value=0 if before == 0 else 10, after_value=10)
        lines = [line('r-p', 'root', 'p', 0, 1), line('r-q', 'root', 'q', 0, 1),
                 line('a-p', 'a', 'p', 1, 2), line('b-q', 'b', 'q', 1, 2)]
        pools = [dict(id=key, quantity=1, value=10, version=2, reserved=0) for key in ('p', 'q')]
        return events, lines, pools, line

    def test_independent_frontier_is_not_a_total_order(self):
        events, lines, pools, _ = self.example()
        result = dependency_graph(events, lines, pools, 'opening')
        self.assertEqual(result['independent_frontiers'], 1)
        self.assertNotIn('order', result)
        self.assertEqual(result, dependency_graph(list(reversed(events)), list(reversed(lines)), pools, 'opening'))

    def test_multi_pool_cycle_despite_locally_contiguous_chains(self):
        events, lines, pools, line = self.example()
        lines += [line('b-p', 'b', 'p', 2, 3), line('a-q', 'a', 'q', 2, 3)]
        for pool in pools: pool['version'] = 3
        self.assertIsNone(dependency_graph(events, lines, pools, 'opening'))

    def test_missing_parent_fork_gap_and_wrong_quantity_are_invalid(self):
        for mutation in ('parent', 'fork', 'gap', 'quantity', 'foreign_pool'):
            events, lines, pools, _ = self.example()
            if mutation == 'parent': events[1]['reverses_id'] = 'missing'
            if mutation == 'fork': lines.append(dict(lines[2], id='fork'))
            if mutation == 'gap': lines[2].update(before_version=2, after_version=3)
            if mutation == 'quantity': lines[2]['before_quantity'] = 2
            if mutation == 'foreign_pool': lines[2]['pool_id'] = 'foreign'
            with self.subTest(mutation=mutation):
                self.assertIsNone(dependency_graph(events, lines, pools, 'opening'))


@override_settings(ALLOWED_HOSTS=['a.r05.test', 'b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class RetainedGraphTests(TransactionTestCase):
    def setUp(self):
        self.h = fixtures.StandaloneIssueCostReviewTests(); self.h.client = self.client
        self.addCleanup(self.h.doCleanups); self.h.setUp(); self.f = self.h.f
        with tenant_context(self.f.a):
            self.opening, self.epoch = self.h.book(value='20.00')

    def tearDown(self):
        connection.set_schema_to_public(); super().tearDown()

    def inspect(self, actor=None, **changes):
        return inspect_retained_cost_graph(actor or self.f.owner.pk, branch_id=self.f.branch.pk,
                                          epoch_id=self.epoch.pk, **changes)

    def state(self):
        return (self.h.state(), list(CostValueEvent.objects.order_by('pk').values()),
                list(CostValueLine.objects.order_by('pk').values()), CostBookProgress.objects.count(),
                CostBookSegment.objects.count(), CostBookEventOrder.objects.count())

    def cycle(self):
        held = reserve_stock(self.f.owner.pk, branch_id=self.f.branch.pk, variant_id=self.f.variant.pk,
                             quantity=1, operation_key=uuid.uuid4(), reason='Synthetic graph hold')
        issued = change_reservation(self.f.owner.pk, reservation_id=held.reservation_id, kind='issue', quantity=1,
                                    expected_version=held.version, operation_key=uuid.uuid4(), reason='Synthetic graph issue')
        change_reservation(self.f.owner.pk, reservation_id=held.reservation_id, kind='reverse_issue', issue_id=issued.pk,
                           expected_version=issued.version, operation_key=uuid.uuid4(), reason='Synthetic graph correction')

    @contextmanager
    def read_role(self, *, archive=False, missing_native=False):
        role = 'qa_graph_' + uuid.uuid4().hex[:10]
        with connection.cursor() as cursor:
            cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
            cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA {},public TO {}').format(sql.Identifier(self.f.a.schema_name), sql.Identifier(role)))
            cursor.execute(sql.SQL('GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}').format(sql.Identifier(self.f.a.schema_name), sql.Identifier(role)))
            cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            cursor.execute(sql.SQL('GRANT UPDATE ON access_accesslock TO {}').format(sql.Identifier(role)))
            cursor.execute(sql.SQL('GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA {} TO {}').format(sql.Identifier(self.f.a.schema_name), sql.Identifier(role)))
            if archive:
                cursor.execute(sql.SQL('REVOKE SELECT ON inventory_stockbalance,inventory_stockposition,inventory_stockreservation,catalog_variant,catalog_product FROM {}').format(sql.Identifier(role)))
            if missing_native:
                cursor.execute(sql.SQL('REVOKE EXECUTE ON FUNCTION inventory_assert_reservation_history(uuid) FROM {}').format(sql.Identifier(role)))
        try:
            with transaction.atomic(), connection.cursor() as cursor:
                cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                yield
        finally:
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_actual_sources_readonly_role_native_unavailable_and_budget(self):
        with tenant_context(self.f.a):
            self.cycle(); before = self.state()
            with CaptureQueriesContext(connection) as queries:
                result = self.inspect()
            self.assertEqual(result['status'], 'consistent_readonly')
            self.assertEqual(result['counts']['events'], 4)
            self.assertFalse(result['can_publish']); self.assertFalse(result['global_order_assigned'])
            self.assertFalse(any('inventory_costbook' in q['sql'].lower() for q in queries))
            self.assertEqual(self.inspect(expected_fingerprint=result['fingerprint']), result)
            self.assertEqual(before, self.state())
            with self.read_role():
                self.assertEqual(self.inspect(), result)
                with self.assertRaises(ProgrammingError), transaction.atomic(), connection.cursor() as cursor:
                    cursor.execute('UPDATE inventory_costpool SET value=value')
            with self.read_role(missing_native=True):
                unavailable = self.inspect()
                self.assertEqual((unavailable['status'], unavailable['reason']), ('incomplete', 'native_verification_unavailable'))
            self.assertEqual(self.inspect(event_budget=1)['reason'], 'read_budget_exceeded')
            for values in ({'event_budget': True}, {'event_budget': 2001}, {'expected_fingerprint': False},
                           {'expected_fingerprint': '0' * 64}):
                with self.assertRaises(ValidationError): self.inspect(**values)
            self.assertEqual(before, self.state())

    def test_live_permission_superuser_foreign_tenant_and_withdrawal_before_source_sql(self):
        with tenant_context(self.f.a):
            self.f.cashier.is_superuser = True; self.f.cashier.save(update_fields=['is_superuser'])
            for _ in range(2):
                with CaptureQueriesContext(connection) as queries:
                    with self.assertRaises(PermissionDenied): self.inspect(self.f.cashier.pk)
                self.assertFalse(any('inventory_cost' in q['sql'].lower() for q in queries))
            grant = assign_role(self.f.owner.pk, user_id=self.f.cashier.pk, role_code='accountant')
            # assign_role returns the actual immutable grant; no raw role CRUD.
            allowed = self.inspect(self.f.cashier.pk)
            self.assertEqual(allowed['status'], 'consistent_readonly')
            self.assertNotEqual(allowed['fingerprint'], self.inspect()['fingerprint'])
            revoke_role(self.f.owner.pk, assignment_id=grant.pk)
            with CaptureQueriesContext(connection) as queries:
                with self.assertRaises(PermissionDenied):
                    self.inspect(self.f.cashier.pk, expected_fingerprint=allowed['fingerprint'])
            self.assertFalse(any('inventory_cost' in q['sql'].lower() for q in queries))
        with tenant_context(self.f.b), CaptureQueriesContext(connection) as queries:
            with self.assertRaises(PermissionDenied): self.inspect()
        self.assertFalse(any('inventory_cost' in q['sql'].lower() for q in queries))

    def test_retired_saved_history_ignores_new_epoch_and_current_stock_permissions(self):
        with tenant_context(self.f.a):
            self.cycle(); self.h.core.reverse(self.opening)
            old = self.inspect(); self.assertFalse(old['active'])
            fresh_opening = self.h.core.post(values=[dict(variant_id=str(self.f.variant.pk), value='30.00', zero_reason='')])
            seed_epoch(self.f.owner.pk, branch_id=self.f.branch.pk, opening_id=fresh_opening.pk,
                       operation_key=uuid.uuid4(), reason='Synthetic fresh graph epoch')
            before = self.state()
            with self.read_role(archive=True):
                archived = self.inspect(expected_fingerprint=old['fingerprint'])
            self.assertEqual(archived, old)
            self.assertEqual(archived['status'], 'consistent_readonly')
            self.assertEqual(before, self.state())

    def test_real_purchase_history_is_verified_without_completion(self):
        with tenant_context(self.f.a):
            supplier = save_supplier(self.f.owner.pk, code='GRAPH-SUP', expected_version=0,
                data=dict(name='Synthetic graph supplier', phone='', email='', address='', tax_reference='', active=True),
                operation_key=uuid.uuid4(), reason='Synthetic graph supplier').supplier
            draft = save_draft(self.f.owner.pk, branch_id=self.f.branch.pk, supplier_id=supplier.pk,
                expected_version=0, reference='GRAPH-PURCHASE', invoice_on=timezone.localdate(), due_on=timezone.localdate(),
                lines=[purchase_line(self.f.variant.pk, quantity=1, unit_cost='10.000000', tax_amount='1.50', vat_basis='cost')],
                operation_key=uuid.uuid4(), reason='Synthetic graph purchase draft')
            post_combined_purchase(self.f.owner.pk, branch_id=self.f.branch.pk, draft_id=draft.draft_id,
                expected_version=draft.version, operation_key=uuid.uuid4(), reason='Synthetic graph purchase')
            before = self.state(); result = self.inspect()
            self.assertEqual((result['status'], result['reason']), ('consistent_readonly', None))
            self.assertEqual(result['purchase_history'], 'consistent_readonly')
            self.assertEqual(result['source_families']['purchase'], 1)
            self.assertFalse(result['can_publish']); self.assertEqual(before, self.state())

    def test_real_writer_waits_for_inspection_snapshot_and_old_fingerprint_is_stale(self):
        entered, resume = Event(), Event(); writer_pid = Queue()
        def reader():
            close_old_connections()
            intercepted = False
            def pause(execute, query, params, many, context):
                nonlocal intercepted
                if not intercepted and 'inventory_costepoch' in query.lower():
                    intercepted = True; entered.set()
                    if not resume.wait(timeout=10): raise RuntimeError('Reader coordination timeout')
                return execute(query, params, many, context)
            try:
                with tenant_context(self.f.a), connection.execute_wrapper(pause): return self.inspect()
            finally: connections['default'].close()
        def writer():
            close_old_connections()
            try:
                with tenant_context(self.f.a):
                    with connection.cursor() as cursor:
                        cursor.execute("SET lock_timeout='10s'")
                        cursor.execute('SELECT pg_backend_pid()'); writer_pid.put(cursor.fetchone()[0])
                    return reserve_stock(self.f.owner.pk, branch_id=self.f.branch.pk, variant_id=self.f.variant.pk,
                                         quantity=1, operation_key=uuid.uuid4(), reason='Synthetic graph concurrent writer')
            finally: connections['default'].close()
        with ThreadPoolExecutor(max_workers=2) as executor:
            read_future = executor.submit(reader)
            try:
                self.assertTrue(entered.wait(timeout=10))
                write_future = executor.submit(writer); pid = writer_pid.get(timeout=10)
                with self.assertRaises(TimeoutError): write_future.result(timeout=.2)
                with connection.cursor() as cursor:
                    cursor.execute('SELECT wait_event_type FROM pg_stat_activity WHERE pid=%s', [pid])
                    self.assertEqual(cursor.fetchone()[0], 'Lock')
            finally: resume.set()
            old = read_future.result(timeout=30); held = write_future.result(timeout=30)
        self.assertEqual(old['status'], 'consistent_readonly')
        with tenant_context(self.f.a):
            before = self.state()
            with self.assertRaises(ValidationError): self.inspect(expected_fingerprint=old['fingerprint'])
            self.assertEqual(before, self.state())
            change_reservation(self.f.owner.pk, reservation_id=held.reservation_id, kind='cancel', expected_version=held.version,
                               operation_key=uuid.uuid4(), reason='Synthetic graph hold cleanup')
            self.assertEqual(self.inspect()['status'], 'consistent_readonly')
