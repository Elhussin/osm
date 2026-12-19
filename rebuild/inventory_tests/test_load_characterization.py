"""Small synthetic PostgreSQL workload; safety assertions, not a production SLO."""
import json
import math
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from decimal import Decimal
from queue import Queue
from threading import Barrier
from time import perf_counter
import uuid

from django.db import close_old_connections, connection, connections, transaction
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django_tenants.utils import tenant_context

from access.services import lock_access
from finance.models import JournalEntry
from inventory.cost_book import epoch_detail
from inventory.models import CostPool, CostValueEvent, ReservationEvent, StockBalance, StockMovement, StockReservation
from inventory.reservations import change_reservation, reserve_stock
from purchasing.posting import post_combined_purchase
from purchasing.services import save_draft
from purchasing_tests import test_posting as fixtures


def stats(values):
    ordered = sorted(values)
    return {'n': len(values), 'mean_ms': round(sum(values) / len(values) * 1000, 3),
            'p95_ms': round(ordered[math.ceil(len(values) * .95) - 1] * 1000, 3),
            'max_ms': round(ordered[-1] * 1000, 3)}


@override_settings(ALLOWED_HOSTS=['a.r05.test', 'b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class LoadCharacterizationTests(TransactionTestCase):
    def setUp(self):
        self.h = fixtures.CombinedPurchasePostingTests()
        self.h.client = self.client
        self.addCleanup(self.h.doCleanups)
        self.h.setUp()
        self.f = self.h.f
        with tenant_context(self.f.a):
            draft = save_draft(self.f.owner.pk, **self.h.draft_values(lines=[fixtures.purchase_line(
                self.f.variant.pk, quantity=20, unit_cost='10.000000', tax_amount='30.00', vat_basis='cost')]))
            post_combined_purchase(self.f.owner.pk, branch_id=self.f.branch.pk, draft_id=draft.draft_id,
                expected_version=draft.version, operation_key=uuid.uuid4(), reason='Synthetic load seed purchase')

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def book(self):
        start = perf_counter()
        with CaptureQueriesContext(connection) as queries:
            result = epoch_detail(self.f.owner.pk, branch_id=self.f.branch.pk, epoch_id=self.h.epoch.pk)
        self.assertTrue(all(result[k] for k in ('source_match', 'pool_match', 'ledger_match')))
        pool = CostPool.objects.get(epoch=self.h.epoch, variant=self.f.variant)
        balance = StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant)
        self.assertEqual((pool.quantity, pool.value, pool.reserved), (22, Decimal('250.00'), 0))
        self.assertEqual((balance.on_hand, balance.reserved), (22, 0))
        return {'events': CostValueEvent.objects.filter(epoch=self.h.epoch).count(),
                'sql_queries': len(queries), 'elapsed_ms': round((perf_counter() - start) * 1000, 3)}

    def worker(self, barrier, cycles):
        close_old_connections()
        db = connections['default']
        calls, lock_queries = [], []
        def measure(execute, sql, params, many, context):
            start = perf_counter()
            try:
                return execute(sql, params, many, context)
            finally:
                if 'access_accesslock' in sql.lower() and 'for update' in sql.lower():
                    lock_queries.append(perf_counter() - start)
        try:
            with tenant_context(self.f.a):
                with db.cursor() as cursor:
                    cursor.execute("SET lock_timeout='10s'")
                    cursor.execute("SET statement_timeout='30s'")
                    cursor.execute('SELECT pg_backend_pid()')
                    pid = cursor.fetchone()[0]
                barrier.wait(timeout=15)
                with db.execute_wrapper(measure):
                    for _ in range(cycles):
                        start = perf_counter()
                        args = dict(branch_id=self.f.branch.pk, variant_id=self.f.variant.pk, quantity=1,
                                    operation_key=uuid.uuid4(), reason='Synthetic load public hold')
                        held = reserve_stock(self.f.owner.pk, **args)
                        self.assertEqual(reserve_stock(self.f.owner.pk, **args).pk, held.pk)
                        args = dict(reservation_id=held.reservation_id, kind='issue', quantity=1,
                                    expected_version=held.version, operation_key=uuid.uuid4(), reason='Synthetic load issue')
                        issued = change_reservation(self.f.owner.pk, **args)
                        self.assertEqual(change_reservation(self.f.owner.pk, **args).pk, issued.pk)
                        args = dict(reservation_id=held.reservation_id, kind='reverse_issue', issue_id=issued.pk,
                                    expected_version=issued.version, operation_key=uuid.uuid4(), reason='Synthetic load correction')
                        inverse = change_reservation(self.f.owner.pk, **args)
                        self.assertEqual(change_reservation(self.f.owner.pk, **args).pk, inverse.pk)
                        calls.append(perf_counter() - start)
                return pid, calls, lock_queries
        finally:
            db.close()

    def phase(self, workers, cycles):
        barrier = Barrier(workers)
        start = perf_counter()
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [executor.submit(self.worker, barrier, cycles) for _ in range(workers)]
            rows = [future.result(timeout=90) for future in futures]
        elapsed = perf_counter() - start
        self.assertEqual(len({row[0] for row in rows}), workers)
        return {'workers': workers, 'cycles': workers * cycles, 'wall_seconds': round(elapsed, 3),
                'cycles_per_second': round(workers * cycles / elapsed, 3),
                'cycle_including_replays': stats([value for row in rows for value in row[1]]),
                'access_lock_query_including_wait': stats([value for row in rows for value in row[2]])}

    def test_public_value_workload_replays_reconcile_and_observed_lock_wait(self):
        with tenant_context(self.f.a):
            baseline = (ReservationEvent.objects.count(), CostValueEvent.objects.count(),
                        JournalEntry.objects.count(), StockMovement.objects.count())
            samples = [self.book()]
        phases = []
        for workers in (1, 4):
            phases.append(self.phase(workers, cycles=2))
            with tenant_context(self.f.a):
                samples.append(self.book())
        with tenant_context(self.f.a):
            cycles = 10
            self.assertEqual(ReservationEvent.objects.count() - baseline[0], 3 * cycles)
            self.assertEqual(CostValueEvent.objects.count() - baseline[1], 3 * cycles)
            self.assertEqual(JournalEntry.objects.count() - baseline[2], 2 * cycles)
            self.assertEqual(StockMovement.objects.count() - baseline[3], 2 * cycles)
            self.assertFalse(StockReservation.objects.filter(held__gt=0).exists())
            self.assertFalse(StockReservation.objects.filter(issued__gt=0).exists())
            for entry in JournalEntry.objects.all():
                self.assertEqual(entry.total_debit, entry.total_credit)
        # Separate deterministic contention proof, excluded from throughput timing.
        started = Queue()
        def blocked_writer():
            close_old_connections()
            db = connections['default']
            def announce(execute, sql, params, many, context):
                if 'access_accesslock' in sql.lower() and 'for update' in sql.lower():
                    started.put(pid)
                return execute(sql, params, many, context)
            try:
                with tenant_context(self.f.a):
                    with db.cursor() as cursor:
                        cursor.execute("SET lock_timeout='10s'")
                        cursor.execute("SET statement_timeout='30s'")
                        cursor.execute('SELECT pg_backend_pid()'); pid = cursor.fetchone()[0]
                    with db.execute_wrapper(announce):
                        return reserve_stock(self.f.owner.pk, branch_id=self.f.branch.pk, variant_id=self.f.variant.pk,
                                             quantity=1, operation_key=uuid.uuid4(), reason='Synthetic measured lock wait')
            finally:
                db.close()
        with ThreadPoolExecutor(max_workers=1) as executor:
            with tenant_context(self.f.a), transaction.atomic():
                lock_access()
                future = executor.submit(blocked_writer)
                pid = started.get(timeout=10)
                with self.assertRaises(TimeoutError):
                    future.result(timeout=.2)
                with connection.cursor() as cursor:
                    cursor.execute('SELECT wait_event_type FROM pg_stat_activity WHERE pid=%s', [pid])
                    self.assertEqual(cursor.fetchone()[0], 'Lock')
            held = future.result(timeout=30)
        with tenant_context(self.f.a):
            change_reservation(self.f.owner.pk, reservation_id=held.reservation_id, kind='cancel',
                expected_version=held.version, operation_key=uuid.uuid4(), reason='Synthetic lock proof cleanup')
            samples.append(self.book())
        print('LOAD_CHARACTERIZATION=' + json.dumps({'phases': phases, 'book_samples': samples,
              'actual_pg_lock_wait_observed': True, 'production_capacity_proven': False}, sort_keys=True))
