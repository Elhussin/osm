import uuid
from unittest.mock import patch
from django.core.exceptions import ValidationError, PermissionDenied
from access.services import assign_role, revoke_branch_access
from access.authorization import allowed
from django.db import connection, transaction, IntegrityError
from django.test import TransactionTestCase, override_settings
from django_tenants.utils import tenant_context
from inventory.models import CostTransfer, CostPool, StockBalance
from finance.models import JournalEntry
from inventory.transfer_posting import _post_valued_transfer, _reverse_valued_transfer
from inventory_tests import test_transfer_preparation as preparation_fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test', 'b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TransferPostingTests(TransactionTestCase):
    def setUp(self):
        self.h = preparation_fixtures.TransferPreparationTests(); self.h.client = self.client
        self.addCleanup(self.h.doCleanups); self.h.setUp(); self.f = self.h.f

    def tearDown(self):
        connection.set_schema_to_public(); super().tearDown()

    def test_actual_pair_replay_and_saved_cost_correction(self):
        with tenant_context(self.f.a):
            self.h.book()
            values = self.h.values() | dict(operation_key=uuid.uuid4(), reason='Synthetic paired source')
            before = sum(CostPool.objects.values_list('value', flat=True))
            op = _post_valued_transfer(self.f.owner.pk, **values)
            source = CostTransfer.objects.get(stock_operation=op)
            self.assertTrue(source.sealed)
            self.assertEqual(str(source.total_cost), '8.52')
            self.assertEqual(source.legs.count(), 2)
            self.assertEqual(JournalEntry.objects.filter(cost_transfer=source).count(), 2)
            self.assertEqual(sum(CostPool.objects.values_list('value', flat=True)), before)
            self.assertEqual(_post_valued_transfer(self.f.owner.pk, **values).pk, op.pk)
            inverse_values = dict(
                source_branch_id=self.h.h.destination.pk, destination_branch_id=self.f.branch.pk,
                operation_id=op.pk,
                expected_source_version=StockBalance.objects.get(branch=self.h.h.destination, variant=self.f.variant).version,
                expected_destination_version=StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant).version,
                operation_key=uuid.uuid4(), reason='Synthetic saved correction')
            inverse = _reverse_valued_transfer(self.f.owner.pk, **inverse_values)
            after_inverse = self.h.state()
            self.assertEqual(_reverse_valued_transfer(self.f.owner.pk, **inverse_values).pk, inverse.pk)
            self.assertEqual(after_inverse, self.h.state())
            correction = CostTransfer.objects.get(stock_operation=inverse)
            self.assertEqual(correction.reverses_id, source.pk)
            self.assertEqual(correction.total_cost, source.total_cost)
            self.assertTrue(correction.sealed)
            self.assertEqual(sum(CostPool.objects.values_list('value', flat=True)), before)
            from django.db.migrations.executor import MigrationExecutor
            for target in [('inventory', '0026_costtransfer_costtransferleg_and_more'), ('finance', '0017_issue_cost_source')]:
                with self.assertRaisesMessage(RuntimeError, 'retained group/leg history'):
                    MigrationExecutor(connection).migrate([target])
            self.assertEqual(CostTransfer.objects.filter(sealed=True).count(), 2)

    def test_zero_transfer_has_no_journals_and_conflicting_or_stale_requests_do_not_write(self):
        with tenant_context(self.f.a):
            self.h.book(value='0.00')
            values = self.h.values() | dict(operation_key=uuid.uuid4(), reason='Synthetic zero pair')
            op = _post_valued_transfer(self.f.owner.pk, **values)
            group = CostTransfer.objects.get(stock_operation=op)
            self.assertEqual(group.total_cost, 0)
            self.assertFalse(JournalEntry.objects.filter(cost_transfer=group).exists())
            before = self.h.state()
            with self.assertRaises(ValidationError):
                _post_valued_transfer(self.f.owner.pk, **(values | dict(reason='Different intent')))
            with self.assertRaises(ValidationError):
                _post_valued_transfer(self.f.owner.pk, **(values | dict(operation_key=uuid.uuid4())))
            self.assertEqual(before, self.h.state())
            inverse = _reverse_valued_transfer(self.f.owner.pk,
                source_branch_id=self.h.h.destination.pk, destination_branch_id=self.f.branch.pk, operation_id=op.pk,
                expected_source_version=StockBalance.objects.get(branch=self.h.h.destination, variant=self.f.variant).version,
                expected_destination_version=StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant).version,
                operation_key=uuid.uuid4(), reason='Synthetic zero saved correction')
            correction = CostTransfer.objects.get(stock_operation=inverse)
            self.assertEqual(correction.total_cost, 0)
            self.assertFalse(JournalEntry.objects.filter(cost_transfer=correction).exists())

    def test_both_journal_failure_points_roll_back_physical_value_sources_and_audit(self):
        from inventory import transfer_posting
        with tenant_context(self.f.a):
            self.h.book(); before = self.h.state(); real = transfer_posting._journal
            for failing_side in ('source', 'destination'):
                def injected(actor, group, side, original=None):
                    result = real(actor, group, side, original)
                    if side == failing_side: raise RuntimeError('Synthetic injected failure')
                    return result
                with patch.object(transfer_posting, '_journal', side_effect=injected):
                    with self.assertRaisesMessage(RuntimeError, 'Synthetic injected failure'):
                        _post_valued_transfer(self.f.owner.pk, **self.h.values(),
                            operation_key=uuid.uuid4(), reason='Synthetic rollback')
                self.assertEqual(before, self.h.state())

    def test_business_clerk_and_revocation_before_historical_recovery(self):
        with tenant_context(self.f.a):
            self.h.book(); actor = self.f.cashier.pk
            assign_role(self.f.owner.pk, user_id=actor, role_code='catalog_reader')
            for branch in (self.f.branch.pk, self.h.h.destination.pk):
                assign_role(self.f.owner.pk, user_id=actor, role_code='inventory_clerk', branch_id=branch)
            self.assertFalse(allowed(actor, 'cost.read', [self.f.branch.pk]))
            self.assertFalse(allowed(actor, 'ledger.post', [self.f.branch.pk]))
            values = self.h.values() | dict(operation_key=uuid.uuid4(), reason='Synthetic clerk transfer')
            op = _post_valued_transfer(actor, **values)
            self.assertEqual(_post_valued_transfer(actor, **values).pk, op.pk)
            self.assertNotIn('total_cost', op.__dict__)
            from django.test.utils import CaptureQueriesContext
            with CaptureQueriesContext(connection) as queries, self.assertRaises(PermissionDenied):
                _reverse_valued_transfer(actor, source_branch_id=self.h.h.destination.pk, destination_branch_id=self.f.branch.pk,
                    operation_id=op.pk, expected_source_version=3, expected_destination_version=3,
                    operation_key=uuid.uuid4(), reason='Synthetic clerk inverse denied')
            self.assertFalse(any('inventory_cost' in q['sql'].lower() for q in queries))
            revoke_branch_access(self.f.owner.pk, user_id=actor, branch_id=self.h.h.destination.pk)
            before = self.h.state()
            with self.assertRaises(PermissionDenied): _post_valued_transfer(actor, **values)
            self.assertEqual(before, self.h.state())

    def test_native_history_is_immutable_and_retrofit_is_rejected(self):
        from inventory.models import CostTransferLeg
        with tenant_context(self.f.a):
            self.h.book()
            op = _post_valued_transfer(self.f.owner.pk, **self.h.values(),
                operation_key=uuid.uuid4(), reason='Synthetic immutable pair')
            group = CostTransfer.objects.get(stock_operation=op); before = self.h.state()
            for mutation in (lambda: CostTransfer.objects.filter(pk=group.pk).update(total_cost='0.00'),
                             lambda: CostTransferLeg.objects.filter(transfer=group).update(journal_entry=None)):
                with self.assertRaises(IntegrityError), transaction.atomic(): mutation()
            self.assertEqual(before, self.h.state())

    def test_runtime_role_posts_pair_and_inverse_with_column_only_source_seal(self):
        from psycopg import sql
        from directory.db_roles import grant_tenant_runtime
        with tenant_context(self.f.a):
            self.h.book(); role = 'qa_pair_' + uuid.uuid4().hex[:10]
            with connection.cursor() as c:
                c.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                grant_tenant_runtime(c, self.f.a.schema_name, role)
                c.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(), connection.cursor() as c:
                    c.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    op = _post_valued_transfer(self.f.owner.pk, **self.h.values(),
                        operation_key=uuid.uuid4(), reason='Synthetic restricted source')
                    group = CostTransfer.objects.get(stock_operation=op)
                    self.assertTrue(group.sealed)
                    inverse = _reverse_valued_transfer(self.f.owner.pk,
                        source_branch_id=self.h.h.destination.pk, destination_branch_id=self.f.branch.pk,
                        operation_id=op.pk,
                        expected_source_version=StockBalance.objects.get(branch=self.h.h.destination, variant=self.f.variant).version,
                        expected_destination_version=StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant).version,
                        operation_key=uuid.uuid4(), reason='Synthetic restricted inverse')
                    self.assertTrue(CostTransfer.objects.get(stock_operation=inverse).sealed)
            finally:
                with connection.cursor() as c:
                    c.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    c.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_tracking_lot_birth_existing_lot_and_serial_actual_inverse(self):
        from datetime import timedelta
        from django.utils import timezone
        from catalog.services import create_product, create_variant
        from catalog_tests.test_catalog import CONTACT
        from inventory.models import StockPosition
        from inventory.receiving import receive_stock
        with tenant_context(self.f.a):
            cases = []
            for index, kind in enumerate(['contact_lens', 'contact_lens', 'device']):
                code = 'PAIR-TRACK-' + str(index)
                product = create_product(self.f.owner.pk, code_value=code, name='Synthetic tracking', kind=kind)
                variant = create_variant(self.f.owner.pk, product_id=product.pk, sku=code, unit='box' if kind == 'contact_lens' else 'piece', base_price='9',
                    specifications=CONTACT if kind == 'contact_lens' else {'specification': 'Synthetic'})
                for branch, suffix in [(self.f.branch.pk, 'S'), (self.h.h.destination.pk, 'D')]:
                    tracking = dict(serial=code+suffix) if kind == 'device' else dict(lot_code=code+('D' if index == 0 and suffix == 'D' else ''),
                        expires_on=timezone.localdate()+timedelta(days=1))
                    receive_stock(self.f.owner.pk, branch_id=branch, variant_id=variant.pk, quantity=1 if kind == 'device' else 2,
                        operation_key=uuid.uuid4(), reason='Synthetic tracked receipt', **tracking)
                cases.append((variant, kind))
            self.h.book()
            for variant, kind in cases:
                src = StockPosition.objects.get(branch=self.f.branch, variant=variant)
                dst = StockPosition.objects.filter(branch=self.h.h.destination, variant=variant, lot=src.lot).first() if kind != 'device' else None
                op = _post_valued_transfer(self.f.owner.pk, **self.h.values(variant_id=variant.pk, position_id=src.pk,
                    expected_position_version=src.version, expected_destination_position_version=dst.version if dst else None),
                    operation_key=uuid.uuid4(), reason='Synthetic tracked pair')
                group = CostTransfer.objects.get(stock_operation=op)
                outbound = group.legs.get(side='destination').movement.position
                inbound = StockPosition.objects.filter(branch=self.f.branch, variant=variant, lot=src.lot).first() if kind != 'device' else None
                inverse = _reverse_valued_transfer(self.f.owner.pk,
                    source_branch_id=self.h.h.destination.pk, destination_branch_id=self.f.branch.pk,
                    operation_id=op.pk,
                    expected_source_version=StockBalance.objects.get(branch=self.h.h.destination, variant=variant).version,
                    expected_destination_version=StockBalance.objects.get(branch=self.f.branch, variant=variant).version,
                    expected_position_version=outbound.version,
                    expected_destination_position_version=inbound.version if inbound else None,
                    operation_key=uuid.uuid4(), reason='Synthetic tracked inverse')
                self.assertTrue(CostTransfer.objects.get(stock_operation=inverse).sealed)
                src.refresh_from_db(); self.assertEqual(src.branch_id, self.f.branch.pk)
                self.assertEqual(src.on_hand, 1 if kind == 'device' else 2)

    def test_independent_same_key_and_stale_version_races(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import close_old_connections, connections
        with tenant_context(self.f.a):
            self.h.book(); values = self.h.values() | dict(operation_key=uuid.uuid4(), reason='Synthetic race')
        def race(requests):
            barrier = Barrier(2)
            def worker(request):
                close_old_connections()
                try:
                    with tenant_context(self.f.a):
                        barrier.wait(timeout=20)
                        try: return str(_post_valued_transfer(self.f.owner.pk, **request).pk)
                        except ValidationError: return 'stale'
                finally: connections.close_all()
            with ThreadPoolExecutor(2) as pool: return list(pool.map(worker, requests))
        result = race([values, values]); self.assertEqual(result[0], result[1]); self.assertNotEqual(result[0], 'stale')
        with tenant_context(self.f.a):
            values = self.h.values() | dict(operation_key=uuid.uuid4(), reason='Synthetic competing versions')
        result = race([values, values | dict(operation_key=uuid.uuid4())])
        self.assertEqual(result.count('stale'), 1)
        with tenant_context(self.f.a): self.assertEqual(CostTransfer.objects.count(), 2)

    def test_missing_native_audit_or_journal_and_forged_plan_roll_back(self):
        import copy
        from inventory import transfer_posting as writer
        with tenant_context(self.f.a):
            self.h.book(); before = self.h.state()
            values = self.h.values() | dict(operation_key=uuid.uuid4(), reason='Synthetic required pair')
            for target in ('inventory.transfer_posting.audit', 'inventory.operations.audit', 'inventory.transfer_posting._journal'):
                with patch(target, return_value=None), self.assertRaises(IntegrityError):
                    _post_valued_transfer(self.f.owner.pk, **values)
                self.assertEqual(before, self.h.state())
            real = writer._prepare_valued_transfer
            def forged(*args, **kwargs):
                plan = copy.deepcopy(real(*args, **kwargs)); plan['transfer']['destination']['value_after'] = '999.00'; return plan
            with patch.object(writer, '_prepare_valued_transfer', side_effect=forged), self.assertRaises(IntegrityError):
                _post_valued_transfer(self.f.owner.pk, **values)
            self.assertEqual(before, self.h.state())

    def test_saved_inverse_after_average_config_catalog_changes_and_archived_replay(self):
        from django.utils import timezone
        from catalog.services import update_variant
        from finance.setup_services import change_account, change_period
        from inventory.transfer_setup import revise_transfer_accounting
        from inventory.cost_book import epoch_detail
        from inventory.opening_posting import reverse_opening
        with tenant_context(self.f.a):
            source_opening, dest_opening, epochs = self.h.book()
            first_values = self.h.values() | dict(operation_key=uuid.uuid4(), reason='Synthetic first saved transfer')
            first = _post_valued_transfer(self.f.owner.pk, **first_values)
            # A second actual transfer has a different saved residual (8.51).
            second = _post_valued_transfer(self.f.owner.pk, **self.h.values(),
                operation_key=uuid.uuid4(), reason='Synthetic changed average')
            group = CostTransfer.objects.get(stock_operation=first)
            self.assertEqual(str(CostTransfer.objects.get(stock_operation=second).total_cost), '8.51')
            before = self.h.state()
            with self.assertRaises((IntegrityError, ValidationError)):
                reverse_opening(self.f.owner.pk, branch_id=self.f.branch.pk, opening_id=source_opening.pk,
                    effective_on=timezone.localdate(), operation_key=uuid.uuid4(), reason='Synthetic premature retirement')
            self.assertEqual(before, self.h.state())
            revise_transfer_accounting(self.f.owner.pk, expected_version=1, state='blocked', clearing_code=None,
                operation_key=uuid.uuid4(), reason='Synthetic future config blocked')
            change_account(self.f.owner.pk, account_id=self.h.clearing.pk, action='rename', expected_version=1,
                name='Synthetic renamed clearing', operation_key=uuid.uuid4(), reason='Synthetic rename')
            update_variant(self.f.owner.pk, variant_id=self.f.variant.pk, expected_version=self.f.variant.version,
                base_price='999', active=False)
            for op in (first, second):
                inverse = _reverse_valued_transfer(self.f.owner.pk,
                    source_branch_id=self.h.h.destination.pk, destination_branch_id=self.f.branch.pk, operation_id=op.pk,
                    expected_source_version=StockBalance.objects.get(branch=self.h.h.destination, variant=self.f.variant).version,
                    expected_destination_version=StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant).version,
                    operation_key=uuid.uuid4(), reason='Synthetic saved-map correction')
                correction = CostTransfer.objects.get(stock_operation=inverse)
                self.assertEqual(correction.total_cost, CostTransfer.objects.get(stock_operation=op).total_cost)
                self.assertEqual(correction.configuration_id, group.configuration_id)
            for branch, opening in [(self.f.branch, source_opening), (self.h.h.destination, dest_opening)]:
                reverse_opening(self.f.owner.pk, branch_id=branch.pk, opening_id=opening.pk,
                    effective_on=timezone.localdate(), operation_key=uuid.uuid4(), reason='Synthetic settled retirement')
            for branch, epoch in [(self.f.branch, epochs[0]), (self.h.h.destination, epochs[1])]:
                data = epoch_detail(self.f.owner.pk, branch_id=branch.pk, epoch_id=epoch.pk)
                self.assertFalse(data['active'])
                self.assertTrue(all(data[k] for k in ('source_match', 'pool_match', 'ledger_match')))
            from access.services import create_branch
            from inventory.models import StockMovement, StockOperation
            from finance.models import JournalOperation
            third = create_branch(self.f.owner.pk, code='PAIR-ARCHIVE', name='Synthetic unvalued branch')
            original_movement = first.movements.first()
            entry = group.legs.get(side='source').journal_entry
            historical_state = self.h.state()
            for mutation in (
                lambda: StockOperation.objects.filter(pk=first.pk).update(reason='Synthetic late header mutation'),
                lambda: StockMovement.objects.filter(pk=original_movement.pk).update(variant_snapshot={}),
                lambda: StockMovement.objects.create(operation=first, branch=third, variant=self.f.variant, delta=1,
                    before=0, after=1, reserved_after=0, variant_snapshot=first.variant_snapshot),
                lambda: JournalOperation.objects.create(entry=entry, kind='journal_reversed', reason='Synthetic late operation',
                    operation_key=uuid.uuid4(), payload_digest='0'*64, created_by=self.f.owner),
                lambda: JournalOperation.objects.filter(entry=entry).update(kind='journal_reversed')):
                with self.assertRaises(IntegrityError), transaction.atomic(): mutation()
            self.assertEqual(historical_state, self.h.state())
            change_period(self.f.owner.pk, period_id=self.f.period.pk, action='close', expected_version=1,
                operation_key=uuid.uuid4(), reason='Synthetic closed after retirement')
            self.assertEqual(_post_valued_transfer(self.f.owner.pk, **first_values).pk, first.pk)
            from psycopg import sql
            from access.models import RoleAssignment
            from access.services import revoke_role
            assign_role(self.f.owner.pk, user_id=self.f.cashier.pk, role_code='accountant')
            grant = RoleAssignment.objects.get(user=self.f.cashier, role_id='cashier', active=True)
            revoke_role(self.f.owner.pk, assignment_id=grant.pk)
            self.assertFalse(allowed(self.f.cashier.pk, 'stock.read', [self.f.branch.pk]))
            reader_state = self.h.state(); role = 'qa_pair_archive_' + uuid.uuid4().hex[:10]
            with connection.cursor() as c:
                c.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                c.execute(sql.SQL('GRANT USAGE ON SCHEMA {},public TO {}').format(sql.Identifier(self.f.a.schema_name), sql.Identifier(role)))
                c.execute(sql.SQL('GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}').format(sql.Identifier(self.f.a.schema_name), sql.Identifier(role)))
                c.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
                c.execute(sql.SQL('GRANT UPDATE ON access_accesslock TO {}').format(sql.Identifier(role)))
                for function in ('inventory_assert_transfer', 'inventory_transfer_effects', 'inventory_assert_transfer_journal'):
                    args = '(uuid,text)' if function == 'inventory_transfer_effects' else '(uuid)'
                    c.execute(sql.SQL('GRANT EXECUTE ON FUNCTION {}' + args + ' TO {}').format(sql.Identifier(function), sql.Identifier(role)))
                for table in ('inventory_stockbalance', 'inventory_stockposition', 'inventory_stockreservation', 'catalog_variant', 'catalog_product'):
                    c.execute(sql.SQL('REVOKE SELECT ON {} FROM {}').format(sql.Identifier(table), sql.Identifier(role)))
            try:
                with transaction.atomic(), connection.cursor() as c:
                    c.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    data = epoch_detail(self.f.cashier.pk, branch_id=self.f.branch.pk, epoch_id=epochs[0].pk)
                    self.assertTrue(all(data[k] for k in ('source_match', 'pool_match', 'ledger_match')))
                self.assertEqual(reader_state, self.h.state())
            finally:
                with connection.cursor() as c:
                    c.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    c.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_shared_physical_inverse_capacity_cannot_be_consumed_by_new_hold(self):
        from inventory.reservation_coverage import _reserve_valued_stock
        with tenant_context(self.f.a):
            StockBalance.objects.filter(variant=self.f.variant).update(version=2147483645)
            self.h.book()
            op = _post_valued_transfer(self.f.owner.pk, **self.h.values(),
                operation_key=uuid.uuid4(), reason='Synthetic penultimate transfer slots')
            before = self.h.state()
            with self.assertRaises((IntegrityError, ValidationError)):
                _reserve_valued_stock(self.f.owner.pk, branch_id=self.f.branch.pk, variant_id=self.f.variant.pk,
                    quantity=1, operation_key=uuid.uuid4(), reason='Synthetic protected inverse slot')
            self.assertEqual(before, self.h.state())
            _reverse_valued_transfer(self.f.owner.pk,
                source_branch_id=self.h.h.destination.pk, destination_branch_id=self.f.branch.pk, operation_id=op.pk,
                expected_source_version=2147483646, expected_destination_version=2147483646,
                operation_key=uuid.uuid4(), reason='Synthetic final physical inverse slots')
            self.assertEqual(list(StockBalance.objects.filter(variant=self.f.variant).values_list('version', flat=True)), [2147483647, 2147483647])

    def test_full_transfer_different_assets_balances_each_branch_and_generic_reversal_is_denied(self):
        from django.utils import timezone
        from finance.setup_services import create_account
        from finance.reports import trial_balance
        from finance.journals import reverse_journal, _publish, _request, _record
        from inventory.cost_setup import revise_cost_setup
        with tenant_context(self.f.a):
            asset = create_account(self.f.owner.pk, code='PAIR-DEST-ASSET', name='Synthetic destination asset',
                kind='asset', normal_side='debit', is_group=False, operation_key=uuid.uuid4(), reason='Synthetic asset').account
            revise_cost_setup(self.f.owner.pk, branch_id=self.h.h.destination.pk, expected_version=1,
                effective_on=timezone.localdate(), state='configured',
                account_codes=self.h.h.core.core.codes | {'inventory_asset': asset.code},
                operation_key=uuid.uuid4(), reason='Synthetic distinct destination asset')
            self.h.book()
            op = _post_valued_transfer(self.f.owner.pk, **self.h.values(quantity=2),
                operation_key=uuid.uuid4(), reason='Synthetic full different asset transfer')
            group = CostTransfer.objects.get(stock_operation=op)
            self.assertEqual(str(group.total_cost), '17.03')
            self.assertEqual(CostPool.objects.get(epoch=group.source_epoch, variant=self.f.variant).quantity, 0)
            for branch in (self.f.branch.pk, self.h.h.destination.pk):
                report = trial_balance(self.f.owner.pk, starts_on=self.f.period.starts_on, ends_on=self.f.period.ends_on, branch_id=branch)
                self.assertEqual(report['summary']['total_debit'], report['summary']['total_credit'])
            entry = group.legs.get(side='source').journal_entry; before = self.h.state()
            with self.assertRaises(ValidationError):
                reverse_journal(self.f.owner.pk, entry_id=entry.pk, entry_date=group.day,
                    operation_key=uuid.uuid4(), reason='Synthetic generic reversal denied')
            with self.assertRaises(IntegrityError), transaction.atomic():
                rows = [dict(account_id=r.account_id, debit=r.credit, credit=r.debit, account_snapshot=r.account_snapshot)
                    for r in entry.lines.order_by('position')]
                wrong = _publish(self.f.owner.pk, branch_id=entry.branch_id, period=entry.period, entry_date=entry.entry_date,
                    reference='Synthetic bypass', description='Synthetic', debit=entry.total_debit, credit=entry.total_credit,
                    rows=rows, reverses=entry)
                request = _request(self.f.owner.pk, 'journal_reversed', uuid.uuid4(), 'Synthetic', entry=entry.pk)
                _record(self.f.owner.pk, 'journal_reversed', request, entry=wrong)
            self.assertEqual(before, self.h.state())
            from django.urls import reverse
            self.f.login(); response = self.f.get(reverse('journal-entry', args=[entry.pk]))
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, 'قيد تحويل بين الفروع')
            self.assertNotContains(response, reverse('journal-reverse', args=[entry.pk]))

    def test_independent_duplicate_inverse_is_source_once(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import close_old_connections, connections
        with tenant_context(self.f.a):
            self.h.book()
            op = _post_valued_transfer(self.f.owner.pk, **self.h.values(), operation_key=uuid.uuid4(), reason='Synthetic inverse race')
            values = dict(source_branch_id=self.h.h.destination.pk, destination_branch_id=self.f.branch.pk,
                operation_id=op.pk,
                expected_source_version=StockBalance.objects.get(branch=self.h.h.destination, variant=self.f.variant).version,
                expected_destination_version=StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant).version,
                reason='Synthetic distinct correction commands')
        barrier = Barrier(2)
        def worker(index):
            close_old_connections()
            try:
                with tenant_context(self.f.a):
                    barrier.wait(timeout=20)
                    try: return str(_reverse_valued_transfer(self.f.owner.pk, **values, operation_key=uuid.uuid4()).pk)
                    except ValidationError: return 'corrected'
            finally: connections.close_all()
        with ThreadPoolExecutor(2) as pool: result = list(pool.map(worker, range(2)))
        self.assertEqual(result.count('corrected'), 1)
        with tenant_context(self.f.a):
            self.assertEqual(CostTransfer.objects.filter(reverses__stock_operation=op).count(), 1)

    def test_mixed_actual_issue_and_saved_corrections_share_transfer_capacity(self):
        from inventory.reservation_coverage import _reserve_valued_stock, _cancel_valued_stock
        from inventory.issue_posting import _issue_valued_stock, _reverse_valued_issue
        from inventory.cost_book import epoch_detail
        with tenant_context(self.f.a):
            StockBalance.objects.filter(variant=self.f.variant).update(version=2147483641)
            _, _, epochs = self.h.book()
            op = _post_valued_transfer(self.f.owner.pk, **self.h.values(), operation_key=uuid.uuid4(), reason='Synthetic mixed transfer')
            destination = self.h.h.destination.pk
            held = _reserve_valued_stock(self.f.owner.pk, branch_id=destination, variant_id=self.f.variant.pk,
                quantity=1, operation_key=uuid.uuid4(), reason='Synthetic mixed destination hold')
            issued = _issue_valued_stock(self.f.owner.pk, branch_id=destination, reservation_id=held.reservation_id,
                quantity=1, expected_version=held.version, operation_key=uuid.uuid4(), reason='Synthetic mixed destination issue')
            _reverse_valued_transfer(self.f.owner.pk, source_branch_id=destination, destination_branch_id=self.f.branch.pk,
                operation_id=op.pk,
                expected_source_version=StockBalance.objects.get(branch_id=destination, variant=self.f.variant).version,
                expected_destination_version=StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant).version,
                operation_key=uuid.uuid4(), reason='Synthetic mixed transfer inverse')
            restored = _reverse_valued_issue(self.f.owner.pk, branch_id=destination, reservation_id=held.reservation_id,
                issue_id=issued.pk, expected_version=issued.version, operation_key=uuid.uuid4(), reason='Synthetic mixed issue inverse')
            _cancel_valued_stock(self.f.owner.pk, reservation_id=held.reservation_id,
                expected_version=restored.version, operation_key=uuid.uuid4(), reason='Synthetic final zero-held cancellation slot')
            self.assertEqual(StockBalance.objects.get(branch_id=destination, variant=self.f.variant).version, 2147483647)
            for branch, epoch in [(self.f.branch, epochs[0]), (self.h.h.destination, epochs[1])]:
                data = epoch_detail(self.f.owner.pk, branch_id=branch.pk, epoch_id=epoch.pk)
                self.assertTrue(all(data[k] for k in ('source_match', 'pool_match', 'ledger_match')))

    def test_old_unvalued_source_never_gets_retroactive_cost(self):
        from inventory.operations import post_operation
        with tenant_context(self.f.a):
            balance = StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant)
            key = uuid.uuid4()
            old = post_operation(self.f.owner.pk, source_balance_id=balance.pk, kind='transfer', quantity=1,
                expected_version=balance.version, destination_id=self.h.h.destination.pk,
                operation_key=key, reason='Synthetic old unvalued transfer')
            self.h.book(); before = self.h.state()
            with self.assertRaises(ValidationError):
                _post_valued_transfer(self.f.owner.pk, **self.h.values(), operation_key=key, reason='Synthetic old unvalued transfer')
            with self.assertRaises(ValidationError):
                _reverse_valued_transfer(self.f.owner.pk, source_branch_id=self.h.h.destination.pk,
                    destination_branch_id=self.f.branch.pk, operation_id=old.pk,
                    expected_source_version=StockBalance.objects.get(branch=self.h.h.destination, variant=self.f.variant).version,
                    expected_destination_version=StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant).version,
                    operation_key=uuid.uuid4(), reason='Synthetic unknown saved cost')
            self.assertEqual(before, self.h.state())

    def test_no_transfer_inverse_headroom_rejects_whole_command(self):
        with tenant_context(self.f.a):
            StockBalance.objects.filter(variant=self.f.variant).update(version=2147483646)
            self.h.book(); before = self.h.state()
            with self.assertRaises(IntegrityError):
                _post_valued_transfer(self.f.owner.pk, **self.h.values(),
                    operation_key=uuid.uuid4(), reason='Synthetic no saved inverse space')
            self.assertEqual(before, self.h.state())
            self.assertFalse(CostTransfer.objects.exists())
