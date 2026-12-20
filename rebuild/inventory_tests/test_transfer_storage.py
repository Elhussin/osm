"""Retained storage and downgrade controls under the complete paired protocol."""
import copy
import uuid
from contextlib import contextmanager
from psycopg import sql
from django.db import connection, transaction, IntegrityError, ProgrammingError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django.urls import resolve, Resolver404
from django.utils import timezone
from django_tenants.utils import tenant_context
from directory.db_roles import grant_tenant_runtime
from finance.models import JournalEntry, JournalLine
from finance.setup_services import create_account
from inventory.models import CostTransfer, CostTransferLeg, StockBalance, CostValueEvent, CostValueLine
from inventory.operations import post_operation
from inventory.transfer_setup import revise_transfer_accounting
from inventory_tests import test_transfer_cost as fixtures


PREVIOUS = ('inventory', '0025_transfer_accounting_setup')
LATEST = ('inventory', '0026_costtransfer_costtransferleg_and_more')


class RollbackProbe(Exception):
    pass


@override_settings(ALLOWED_HOSTS=['a.r05.test', 'b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TransferStorageTests(TransactionTestCase):
    def setUp(self):
        self.h = fixtures.TransferCostReviewTests(); self.h.client = self.client
        self.addCleanup(self.h.doCleanups); self.h.setUp(); self.f = self.h.f
        with tenant_context(self.f.a):
            balance = StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant)
            self.old = post_operation(self.f.owner.pk, source_balance_id=balance.pk, kind='transfer', quantity=1,
                expected_version=balance.version, destination_id=self.h.destination.pk,
                operation_key=uuid.uuid4(), reason='Synthetic OLD unvalued transfer')
            self.source, self.destination, self.epochs = self.h.books()
            account = create_account(self.f.owner.pk, code='STORAGE-CLEARING', name='Synthetic storage clearing',
                kind='asset', normal_side='debit', is_group=False, operation_key=uuid.uuid4(), reason='Synthetic configuration').account
            self.configuration = revise_transfer_accounting(self.f.owner.pk, expected_version=0, state='configured',
                clearing_code=account.code, operation_key=uuid.uuid4(), reason='Synthetic explicit configuration')

    def tearDown(self):
        connection.set_schema_to_public(); super().tearDown()

    def values(self, **changes):
        return dict(stock_operation=self.old, configuration=self.configuration, source=self.f.branch,
            destination=self.h.destination, source_epoch=self.epochs[0], destination_epoch=self.epochs[1],
            variant=self.f.variant, quantity=1, total_cost='17.03', day=timezone.localdate(), period=self.f.period,
            snapshot={'qa_only_corruption': True}, operation_key=uuid.uuid4(), payload_digest='0'*64,
            reason='Synthetic fixture only, NEVER a valued receipt', created_by=self.f.owner) | changes

    def leg(self, transfer_id, side='source', **changes):
        index = 0 if side == 'source' else 1
        opening = self.source if index == 0 else self.destination
        branch = self.f.branch if index == 0 else self.h.destination
        event = CostValueEvent.objects.get(source=opening)
        return dict(transfer_id=transfer_id, side=side, branch=branch,
            movement=self.old.movements.get(branch=branch), event=event,
            value_line=event.lines.get(), journal_entry=opening.posted_entry) | changes

    def state(self):
        return (self.h.state(), list(CostValueEvent.objects.order_by('id').values()),
            list(CostValueLine.objects.order_by('id').values()), list(JournalEntry.objects.order_by('id').values()),
            list(JournalLine.objects.order_by('id').values()), copy.deepcopy(self.configuration.snapshot))

    def guards(self):
        with connection.cursor() as c:
            c.execute("SELECT count(*) FROM pg_trigger WHERE tgrelid IN('inventory_costtransfer'::regclass,'inventory_costtransferleg'::regclass) AND tgname IN('inventory_transfer_storage_gate','inventory_transfer_storage_truncate') AND tgenabled='O'")
            self.assertEqual(c.fetchone()[0], 4)
            c.execute('SELECT count(*) FROM django_migrations WHERE app=%s AND name=%s', LATEST)
            self.assertEqual(c.fetchone()[0], 1)

    @contextmanager
    def owner_only_corruption(self, table):
        # All call sites are inside an outer transaction forced to roll back.
        with connection.cursor() as c:
            c.execute(sql.SQL('ALTER TABLE {} DISABLE TRIGGER inventory_transfer_storage_gate').format(sql.Identifier(table)))
            if table == 'inventory_costtransfer': c.execute('ALTER TABLE inventory_costtransfer DISABLE TRIGGER inventory_transfer_complete')
        try:
            yield
        finally:
            with connection.cursor() as c:
                c.execute('SET CONSTRAINTS ALL IMMEDIATE')
                c.execute(sql.SQL('ALTER TABLE {} ENABLE TRIGGER inventory_transfer_storage_gate').format(sql.Identifier(table)))
                if table == 'inventory_costtransfer': c.execute('ALTER TABLE inventory_costtransfer ENABLE TRIGGER inventory_transfer_complete')
                c.execute('SET CONSTRAINTS ALL DEFERRED')

    def test_zero_nonzero_json_flags_and_old_source_leg_cannot_authorize_storage(self):
        with tenant_context(self.f.a):
            before = self.state()
            for value in ('0.00', '17.03'):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    CostTransfer.objects.create(**self.values(total_cost=value,
                        snapshot={'can_post': True, 'sealed': True, 'configuration_saved': True}, sealed=True))
            with self.assertRaises(IntegrityError), transaction.atomic():
                CostTransferLeg.objects.create(**self.leg(uuid.uuid4()))
            self.guards(); self.assertEqual(before, self.state())
            self.assertFalse(CostTransfer.objects.exists()); self.assertFalse(CostTransferLeg.objects.exists())
            with self.assertRaises(Resolver404): resolve('/stock/transfers/cost-post/')

    def test_runtime_protocol_only_and_actual_old_sources_remain_readable(self):
        with tenant_context(self.f.a):
            before = self.state(); role = 'qa_transfer_storage_' + uuid.uuid4().hex[:10]
            with connection.cursor() as c:
                c.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                grant_tenant_runtime(c, self.f.a.schema_name, role)
                c.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(), connection.cursor() as c:
                    c.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    self.assertEqual(CostTransfer.objects.count(), 0); self.assertEqual(CostTransferLeg.objects.count(), 0)
                    self.assertEqual(self.h.review(self.epochs)['snapshot']['transferred_cost'], '17.03')
                    for table in ('inventory_costtransfer', 'inventory_costtransferleg'):
                        for privilege in ('UPDATE', 'DELETE', 'TRUNCATE'):
                            c.execute('SELECT has_table_privilege(%s,%s,%s)', [role, table, privilege]); self.assertFalse(c.fetchone()[0])
                        c.execute('SELECT has_any_column_privilege(%s,%s,%s)', [role, table, 'UPDATE']); self.assertEqual(c.fetchone()[0], table == 'inventory_costtransfer')
                        c.execute('SELECT has_table_privilege(%s,%s,%s)', [role, table, 'INSERT']); self.assertTrue(c.fetchone()[0])
                    with self.assertRaises(IntegrityError), transaction.atomic(): CostTransfer.objects.create(**self.values())
                    with self.assertRaises(IntegrityError), transaction.atomic(): CostTransferLeg.objects.create(**self.leg(uuid.uuid4()))
                self.assertEqual(before, self.state())
            finally:
                with connection.cursor() as c:
                    c.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    c.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_additive_roundtrip_preserves_old_unvalued_transfer_opening_value_and_ledger(self):
        with tenant_context(self.f.a):
            before = self.state()
            try:
                MigrationExecutor(connection).migrate([PREVIOUS])
                with connection.cursor() as c:
                    c.execute("SELECT to_regclass('inventory_costtransfer'),to_regclass('inventory_costtransferleg')")
                    self.assertEqual(c.fetchone(), (None, None))
            finally:
                executor = MigrationExecutor(connection); executor.migrate(executor.loader.graph.leaf_nodes())
            self.guards(); self.assertEqual(before, self.state())
            self.assertEqual(self.h.review(self.epochs)['snapshot']['transferred_cost'], '17.03')

    def test_owner_injected_group_refuses_loss_and_mutation_without_posting_acceptance(self):
        with tenant_context(self.f.a):
            before = self.state()
            with self.assertRaises(RollbackProbe), transaction.atomic():
                with self.owner_only_corruption('inventory_costtransfer'):
                    row = CostTransfer.objects.create(**self.values())
                with self.assertRaisesMessage(RuntimeError, 'retained group/leg history'):
                    MigrationExecutor(connection).migrate([PREVIOUS])
                self.guards()
                for mutation in (lambda: CostTransfer.objects.filter(pk=row.pk).update(sealed=True),
                    lambda: CostTransfer.objects.filter(pk=row.pk).delete()):
                    with self.assertRaises(IntegrityError), transaction.atomic(): mutation()
                with self.assertRaises(IntegrityError), transaction.atomic(), connection.cursor() as c:
                    c.execute('TRUNCATE inventory_costtransferleg')
                raise RollbackProbe()
            self.assertFalse(CostTransfer.objects.exists()); self.assertEqual(before, self.state()); self.guards()

    def test_owner_injected_leg_refuses_loss_before_either_gate_or_table_is_removed(self):
        with tenant_context(self.f.a):
            before = self.state()
            with self.assertRaises(RollbackProbe), transaction.atomic():
                with self.owner_only_corruption('inventory_costtransfer'):
                    group = CostTransfer.objects.create(**self.values())
                with self.owner_only_corruption('inventory_costtransferleg'):
                    leg = CostTransferLeg.objects.create(**self.leg(group.pk))
                with self.assertRaisesMessage(RuntimeError, 'retained group/leg history'):
                    MigrationExecutor(connection).migrate([PREVIOUS])
                self.guards()
                with self.assertRaises(IntegrityError), transaction.atomic():
                    CostTransferLeg.objects.filter(pk=leg.pk).update(journal_entry=None)
                self.assertEqual(before, self.state())
                raise RollbackProbe()
            self.assertFalse(CostTransferLeg.objects.exists()); self.assertFalse(CostTransfer.objects.exists()); self.guards()

    def test_typed_unique_operation_side_branch_and_source_links_under_owner_corruption(self):
        with tenant_context(self.f.a):
            before = self.state()
            with self.assertRaises(RollbackProbe), transaction.atomic():
                with self.owner_only_corruption('inventory_costtransfer'):
                    group = CostTransfer.objects.create(**self.values())
                    with self.assertRaises(IntegrityError), transaction.atomic(): CostTransfer.objects.create(**self.values())
                with self.owner_only_corruption('inventory_costtransferleg'):
                    first = CostTransferLeg.objects.create(**self.leg(group.pk))
                    with self.assertRaises(IntegrityError), transaction.atomic():
                        CostTransferLeg.objects.create(**(self.leg(group.pk, 'destination') | {'side': 'source'}))
                    with self.assertRaises(IntegrityError), transaction.atomic():
                        CostTransferLeg.objects.create(**self.leg(group.pk, 'destination', event=first.event))
                    with self.assertRaises(IntegrityError), transaction.atomic():
                        CostTransferLeg.objects.create(**self.leg(group.pk, 'destination', branch=self.f.branch))
                    with self.assertRaises(IntegrityError), transaction.atomic():
                        CostTransferLeg.objects.create(**self.leg(group.pk, 'destination', value_line=first.value_line))
                    with self.assertRaises(IntegrityError), transaction.atomic():
                        CostTransferLeg.objects.create(**self.leg(group.pk, 'destination', journal_entry=first.journal_entry))
                    with self.assertRaises(IntegrityError), transaction.atomic():
                        CostTransferLeg.objects.create(**self.leg(group.pk, 'destination', movement=first.movement))
                raise RollbackProbe()
            self.assertFalse(CostTransfer.objects.exists()); self.assertEqual(before, self.state()); self.guards()
