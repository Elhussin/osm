"""ADR0107: real PostgreSQL closed storage, not a verified prefix/writer."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Barrier
import uuid

from psycopg import sql
from django.db import close_old_connections, connection, connections, transaction, IntegrityError, ProgrammingError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django.urls import resolve, Resolver404
from django_tenants.utils import tenant_context

from directory.db_roles import grant_tenant_runtime
from finance.models import JournalCounter, JournalEntry, JournalLine
from inventory.cost_book import epoch_detail
from inventory.models import CostBookSegment, CostBookEventOrder, CostBookProgress, CostEpoch, CostValueEvent
from inventory.reservations import reserve_stock, change_reservation
from inventory_tests import test_issue_cost as fixtures

PREVIOUS = ('inventory', '0032_independent_count_request')
LATEST = ('inventory', '0033_closed_book_segment_storage')
TABLES = ('inventory_costbooksegment', 'inventory_costbookeventorder', 'inventory_costbookprogress')


class RollbackProbe(Exception):
    pass


@override_settings(ALLOWED_HOSTS=['a.r05.test', 'b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class BookSegmentStorageTests(TransactionTestCase):
    def setUp(self):
        self.h = fixtures.StandaloneIssueCostReviewTests()
        self.h.client = self.client
        self.addCleanup(self.h.doCleanups)
        self.h.setUp()
        self.f = self.h.f
        with tenant_context(self.f.a):
            self.opening, self.epoch = self.h.book(value='20.00')

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def state(self):
        return (self.h.state(), list(CostEpoch.objects.order_by('pk').values()),
                list(CostValueEvent.objects.order_by('pk').values()),
                list(JournalEntry.objects.order_by('pk').values()),
                list(JournalLine.objects.order_by('pk').values()), list(JournalCounter.objects.order_by('pk').values()))

    def segment_values(self):
        return dict(epoch_id=self.epoch.pk, ordinal=1, first_sequence=1, created_by_id=self.f.owner.pk)

    def guards(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM pg_trigger WHERE tgrelid IN (%s::regclass,%s::regclass,%s::regclass) "
                "AND tgname IN ('inventory_book_storage_gate','inventory_book_storage_truncate') AND tgenabled='O'", TABLES)
            self.assertEqual(cursor.fetchone()[0], 6)
            cursor.execute('SELECT prosecdef FROM pg_proc WHERE oid=%s::regprocedure',
                           [connection.schema_name + '.inventory_gate_book_segment_storage()'])
            self.assertFalse(cursor.fetchone()[0])
            cursor.execute('SELECT count(*) FROM django_migrations WHERE app=%s AND name=%s', LATEST)
            self.assertEqual(cursor.fetchone()[0], 1)

    def good_book(self):
        result = epoch_detail(self.f.owner.pk, branch_id=self.f.branch.pk, epoch_id=self.epoch.pk)
        self.assertTrue(all(result[k] for k in ('source_match', 'pool_match', 'ledger_match')))

    @contextmanager
    def runtime(self):
        role = 'qa_book_' + uuid.uuid4().hex[:10]
        with connection.cursor() as cursor:
            cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
            grant_tenant_runtime(cursor, self.f.a.schema_name, role)
            cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)))
            cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            # Regrant must remove a pre-existing column privilege as well.
            cursor.execute(sql.SQL('GRANT UPDATE (revision) ON inventory_costbookprogress TO {}').format(sql.Identifier(role)))
            grant_tenant_runtime(cursor, self.f.a.schema_name, role)
        try:
            yield role
        finally:
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def issue_cycle(self):
        held = reserve_stock(self.f.owner.pk, branch_id=self.f.branch.pk, variant_id=self.f.variant.pk,
                             quantity=1, operation_key=uuid.uuid4(), reason='Synthetic storage retained hold')
        issued = change_reservation(self.f.owner.pk, reservation_id=held.reservation_id, kind='issue', quantity=1,
                                    expected_version=held.version, operation_key=uuid.uuid4(), reason='Synthetic storage retained issue')
        return change_reservation(self.f.owner.pk, reservation_id=held.reservation_id, kind='reverse_issue',
                                  issue_id=issued.pk, expected_version=issued.version, operation_key=uuid.uuid4(),
                                  reason='Synthetic storage saved-cost correction')

    def test_native_insert_gates_select_only_runtime_and_existing_posting(self):
        with tenant_context(self.f.a):
            self.guards()
            event = CostValueEvent.objects.get(source=self.opening)
            before = self.state()
            attempts = [lambda: CostBookSegment.objects.create(**self.segment_values()),
                        lambda: CostBookEventOrder.objects.create(event=event, epoch=self.epoch, segment_id=uuid.uuid4(), sequence=1),
                        lambda: CostBookProgress.objects.create(epoch=self.epoch),
                        lambda: CostBookProgress.objects.create(epoch=self.epoch, verified_sequence=1, verified_events=1,
                                                                last_order_id=event.pk, verified_lines=1)]
            for attempt in attempts:
                with self.assertRaisesMessage(IntegrityError, 'awaits verified prefix protocol'), transaction.atomic():
                    attempt()
            for table in TABLES:
                with self.assertRaisesMessage(IntegrityError, 'awaits verified prefix protocol'), transaction.atomic(), connection.cursor() as cursor:
                    cursor.execute(sql.SQL('TRUNCATE {} CASCADE').format(sql.Identifier(table)))
            self.assertEqual(before, self.state())
            with self.runtime() as role, transaction.atomic(), connection.cursor() as cursor:
                cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                for table in TABLES:
                    cursor.execute(sql.SQL('SELECT count(*) FROM {}').format(sql.Identifier(table)))
                    self.assertEqual(cursor.fetchone()[0], 0)
                    for privilege in ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER'):
                        cursor.execute('SELECT has_table_privilege(current_user,%s,%s)', [table, privilege])
                        self.assertFalse(cursor.fetchone()[0])
                cursor.execute("SELECT has_column_privilege(current_user,'inventory_costbookprogress','revision','UPDATE')")
                self.assertFalse(cursor.fetchone()[0])
                with self.assertRaises(ProgrammingError), transaction.atomic():
                    CostBookProgress.objects.create(epoch_id=self.epoch.pk)
                with self.assertRaises(ProgrammingError), transaction.atomic():
                    cursor.execute('UPDATE inventory_costbookprogress SET revision=revision+1')
                with self.assertRaises(ProgrammingError), transaction.atomic():
                    cursor.execute('ALTER TABLE inventory_costbooksegment DISABLE TRIGGER inventory_book_storage_gate')
                self.issue_cycle()  # actual old native source path still works with restricted grants
                self.good_book()
            self.assertFalse(CostBookProgress.objects.exists())

    @contextmanager
    def owner_corruption(self, table):
        # Negative controls only, called inside an outer transaction forced to roll back.
        with connection.cursor() as cursor:
            cursor.execute(sql.SQL('ALTER TABLE {} DISABLE TRIGGER inventory_book_storage_gate').format(sql.Identifier(table)))
        try:
            yield
        finally:
            with connection.cursor() as cursor:
                cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
                cursor.execute(sql.SQL('ALTER TABLE {} ENABLE TRIGGER inventory_book_storage_gate').format(sql.Identifier(table)))
                cursor.execute('SET CONSTRAINTS ALL DEFERRED')

    def test_negative_only_rows_cannot_mutate_or_be_lost_by_downgrade(self):
        with tenant_context(self.f.a):
            before = self.state()
            with self.assertRaises(RollbackProbe), transaction.atomic():
                with self.owner_corruption(TABLES[0]):
                    segment = CostBookSegment.objects.create(**self.segment_values(), last_sequence=1, closed=True)
                with self.owner_corruption(TABLES[1]):
                    ordered = CostBookEventOrder.objects.create(event=CostValueEvent.objects.get(source=self.opening),
                                                               epoch=self.epoch, segment=segment, sequence=1)
                with self.owner_corruption(TABLES[2]):
                    CostBookProgress.objects.create(epoch=self.epoch, last_order=ordered, last_closed_segment=segment,
                                                    verified_sequence=1, verified_events=1, verified_lines=1)
                self.guards()
                with connection.cursor() as cursor:
                    cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
                with self.assertRaisesMessage(RuntimeError, 'retained segment/order/progress history'):
                    MigrationExecutor(connection).migrate([PREVIOUS])
                self.guards()
                for table, column in zip(TABLES, ('ordinal', 'sequence', 'revision')):
                    for statement in (sql.SQL('UPDATE {} SET {}={}+1').format(sql.Identifier(table), sql.Identifier(column), sql.Identifier(column)),
                                      sql.SQL('DELETE FROM {}').format(sql.Identifier(table)),
                                      sql.SQL('TRUNCATE {} CASCADE').format(sql.Identifier(table))):
                        with self.assertRaisesMessage(IntegrityError, 'awaits verified prefix protocol'), transaction.atomic(), connection.cursor() as cursor:
                            cursor.execute(statement)
                self.assertEqual(before, self.state())
                raise RollbackProbe()
            self.assertFalse(CostBookSegment.objects.exists())
            self.assertFalse(CostBookEventOrder.objects.exists())
            self.assertFalse(CostBookProgress.objects.exists())
            self.assertEqual(before, self.state())

    def test_empty_additive_roundtrip_preserves_real_sources_and_tenant_scope(self):
        with tenant_context(self.f.a):
            self.issue_cycle()
            before = self.state()
            try:
                MigrationExecutor(connection).migrate([PREVIOUS])
                with connection.cursor() as cursor:
                    for table in TABLES:
                        cursor.execute('SELECT to_regclass(%s)', [connection.schema_name + '.' + table])
                        self.assertIsNone(cursor.fetchone()[0])
                self.assertEqual(before, self.state())
            finally:
                executor = MigrationExecutor(connection)
                executor.migrate(executor.loader.graph.leaf_nodes('inventory'))
            self.guards()
            self.assertEqual(before, self.state())
            self.good_book()
            with connection.cursor() as cursor:
                for table in TABLES:
                    cursor.execute('SELECT to_regclass(%s)', ['public.' + table])
                    self.assertIsNone(cursor.fetchone()[0])
                    cursor.execute('SELECT to_regclass(%s)', [self.f.b.schema_name + '.' + table])
                    self.assertIsNotNone(cursor.fetchone()[0])
            with self.runtime() as role, transaction.atomic(), connection.cursor() as cursor:
                cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                with self.assertRaises(ProgrammingError), transaction.atomic():
                    cursor.execute(sql.SQL('SELECT * FROM {}.inventory_costbookprogress').format(sql.Identifier(self.f.b.schema_name)))
            with self.assertRaises(Resolver404):
                resolve('/inventory/book-segments/')

    def test_independent_connections_cannot_publish_and_late_failure_rolls_back_money_stock(self):
        barrier = Barrier(2)
        def attempt():
            close_old_connections()
            try:
                with tenant_context(self.f.a):
                    with connection.cursor() as cursor:
                        cursor.execute("SET lock_timeout='10s'")
                        cursor.execute('SELECT pg_backend_pid()'); pid = cursor.fetchone()[0]
                    barrier.wait(timeout=15)
                    try:
                        CostBookSegment.objects.create(**self.segment_values())
                    except IntegrityError as exc:
                        return pid, exc.__cause__.sqlstate
                    return pid, 'unexpected success'
            finally:
                connections['default'].close()
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(attempt) for _ in range(2)]
            results = [future.result(timeout=30) for future in futures]
        self.assertEqual(len({row[0] for row in results}), 2)
        self.assertEqual([row[1] for row in results], ['23514', '23514'])
        with tenant_context(self.f.a):
            before = self.state()
            with self.assertRaisesMessage(IntegrityError, 'awaits verified prefix protocol'), transaction.atomic():
                self.issue_cycle()
                CostBookSegment.objects.create(**self.segment_values())
            self.assertEqual(before, self.state())
            self.assertFalse(CostBookSegment.objects.exists())
            self.good_book()
