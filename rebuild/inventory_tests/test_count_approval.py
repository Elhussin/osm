import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, connections, close_old_connections, transaction, IntegrityError, DatabaseError
from django.test import TransactionTestCase, override_settings, Client
from django.test.utils import CaptureQueriesContext
from django_tenants.utils import tenant_context
from psycopg import sql
from access.services import revoke_branch_access
from directory.db_roles import grant_tenant_runtime
from access.models import AuditEvent
from finance.models import JournalEntry, JournalCounter
from inventory.count_approval import request_count, approve_count
from inventory.count_posting import post_count_cost
from inventory.models import CountRequest, CostCount, CostPool, StockOperation
from inventory_tests import test_count_posting as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test', 'b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class IndependentCountApprovalTests(TransactionTestCase):
    def setUp(self):
        self.h = fixtures.ValuedCountPostingTests()
        self.h.client = self.client
        self.addCleanup(self.h.doCleanups)
        self.h.setUp()
        self.f = self.h.f
        with tenant_context(self.f.a):
            self.h._setup_accounts()
            _, self.epoch = self.h.h.book()
            self.values = self.h.values(self.epoch, variance_account_id=self.h.loss_account.pk)
            self.request = self.h.request(**self.values)

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def state(self):
        return (list(CostPool.objects.values_list('quantity', 'value', 'version', 'balance__version')),
                StockOperation.objects.count(), CostCount.objects.count(), JournalEntry.objects.count(),
                list(JournalCounter.objects.values_list('next_number', flat=True)), AuditEvent.objects.count())

    def test_unapproved_self_approved_and_tampered_requests_have_no_effect(self):
        with tenant_context(self.f.a):
            before = self.state()
            with self.assertRaises(ValidationError):
                post_count_cost(self.f.owner.pk, **self.values)
            with self.assertRaises(PermissionDenied):
                approve_count(self.f.cashier.pk, request_id=self.request.pk)
            for changes in ({'expected_pool_version': 99}, {'gain_reason': 'changed'}, {'counted_quantity': 0},
                            {'position_id': uuid.uuid4()}, {'reference': 'changed'}):
                with self.assertRaises(ValidationError):
                    post_count_cost(self.f.owner.pk, request_id=self.request.pk, **(self.values | changes))
            self.assertEqual(self.state(), before)
            op = approve_count(self.f.owner.pk, request_id=self.request.pk)
            count = CostCount.objects.get(stock_operation=op)
            self.assertEqual(count.request.created_by_id, self.f.cashier.pk)
            self.assertEqual(count.created_by_id, self.f.owner.pk)
            self.assertEqual(approve_count(self.f.owner.pk, request_id=self.request.pk).pk, op.pk)

    def test_withdrawn_requester_and_unauthorized_reviewer_cannot_post_or_replay(self):
        with tenant_context(self.f.a):
            before = self.state()
            with self.assertRaises(PermissionDenied):
                approve_count(uuid.uuid4(), request_id=self.request.pk)
            revoke_branch_access(self.f.owner.pk, user_id=self.f.cashier.pk, branch_id=self.f.branch.pk)
            before = self.state()
            with self.assertRaises(PermissionDenied):
                approve_count(self.f.owner.pk, request_id=self.request.pk)
            self.assertEqual(self.state(), before)

    def test_stock_only_reviewer_cannot_load_valued_source_or_cost_book(self):
        from access.services import create_member, assign_role
        from workspace_tests.test_workspace import PASSWORD
        with tenant_context(self.f.a):
            clerk = create_member(self.f.owner.pk, username='physical-only-count-reader', password=PASSWORD)
            assign_role(self.f.owner.pk, user_id=clerk.pk, role_code='catalog_reader')
            assign_role(self.f.owner.pk, user_id=clerk.pk, role_code='branch_manager', branch_id=self.f.branch.pk)
            before = self.state()
            with CaptureQueriesContext(connection) as queries:
                with self.assertRaises(PermissionDenied):
                    approve_count(clerk.pk, request_id=self.request.pk)
            for table in ('inventory_costcount', 'inventory_costpool', 'finance_journalentry'):
                self.assertFalse(any('"' + table + '"' in q['sql'] for q in queries))
            self.assertEqual(self.state(), before)
        client = Client()
        self.assertEqual(client.post('/auth/login/', dict(username=clerk.username, password=PASSWORD), HTTP_HOST='a.r05.test').status_code, 302)
        response = client.get('/inventory/operations/', HTTP_HOST='a.r05.test')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(any(balance.can_count for balance in response.context['page_obj']))
        self.assertEqual(len(response.context['count_requests']), 0)
        self.assertEqual(client.get(f'/inventory/count-requests/{self.request.pk}/', HTTP_HOST='a.r05.test').status_code, 404)

    def test_changed_current_version_rejects_previously_reviewed_request(self):
        from inventory.valued_adapters import reserve_valued_stock
        with tenant_context(self.f.a):
            reserve_valued_stock(self.f.owner.pk, branch_id=self.f.branch.pk, variant_id=self.f.variant.pk,
                quantity=1, operation_key=uuid.uuid4(), reason='Synthetic intervening hold')
            before = self.state()
            with self.assertRaises(ValidationError):
                approve_count(self.f.owner.pk, request_id=self.request.pk)
            self.assertEqual(self.state(), before)

    def test_failure_rolls_back_posting_and_leaves_request_available(self):
        with tenant_context(self.f.a):
            before = self.state()
            with patch('inventory.count_posting._journal', side_effect=RuntimeError('Synthetic failure')):
                with self.assertRaises(RuntimeError):
                    approve_count(self.f.owner.pk, request_id=self.request.pk)
            self.assertEqual(self.state(), before)
            self.assertTrue(CountRequest.objects.filter(pk=self.request.pk).exists())
            with patch('inventory.count_posting.audit', side_effect=RuntimeError('Synthetic late audit failure')):
                with self.assertRaises(RuntimeError):
                    approve_count(self.f.owner.pk, request_id=self.request.pk)
            self.assertEqual(self.state(), before)
            approve_count(self.f.owner.pk, request_id=self.request.pk)
            self.assertEqual(CostCount.objects.filter(request=self.request).count(), 1)

    def test_native_request_history_and_missing_request_cannot_be_bypassed(self):
        with tenant_context(self.f.a):
            for mutation in (
                lambda: CountRequest.objects.filter(pk=self.request.pk).update(intent={}),
                lambda: CountRequest.objects.filter(pk=self.request.pk).delete(),
            ):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    mutation()
            with self.assertRaises(IntegrityError), transaction.atomic(), connection.cursor() as cursor:
                cursor.execute('TRUNCATE inventory_countrequest CASCADE')
            # Intercept only the final ORM create; native guard must reject a
            # missing request even though all service checks have succeeded.
            create = CostCount.objects.create
            def without_request(**values):
                values['request'] = None
                return create(**values)
            def forged_approver(**values):
                values['created_by_id'] = self.f.cashier.pk
                return create(**values)
            before = self.state()
            for mutation in (without_request, forged_approver):
                with patch('inventory.count_posting.CostCount.objects.create', side_effect=mutation):
                    with self.assertRaises(IntegrityError):
                        approve_count(self.f.owner.pk, request_id=self.request.pk)
            self.assertEqual(self.state(), before)

    def test_actual_restricted_role_can_approve_but_not_rewrite_history(self):
        with tenant_context(self.f.a):
            role = 'qa_count_' + uuid.uuid4().hex[:10]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                grant_tenant_runtime(cursor, self.f.a.schema_name, role)
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(), connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    op = approve_count(self.f.owner.pk, request_id=self.request.pk)
                    self.assertTrue(CostCount.objects.get(stock_operation=op).sealed)
                    with self.assertRaises(DatabaseError), transaction.atomic():
                        CountRequest.objects.filter(pk=self.request.pk).update(payload_digest='0'*64)
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_independent_connections_post_request_only_once(self):
        barrier = Barrier(2)
        def worker(_):
            close_old_connections()
            try:
                with tenant_context(self.f.a):
                    barrier.wait(timeout=20)
                    return str(approve_count(self.f.owner.pk, request_id=self.request.pk).pk)
            finally:
                connections.close_all()
        with ThreadPoolExecutor(2) as executor:
            result = list(executor.map(worker, range(2)))
        self.assertEqual(result[0], result[1])
        with tenant_context(self.f.a):
            self.assertEqual(CostCount.objects.filter(request=self.request).count(), 1)

    def test_competing_requests_cannot_post_the_same_reviewed_versions(self):
        with tenant_context(self.f.a):
            other = self.h.request(**(self.values | {'operation_key': uuid.uuid4()}))
        barrier = Barrier(2)
        def worker(request_id):
            close_old_connections()
            try:
                with tenant_context(self.f.a):
                    barrier.wait(timeout=20)
                    try:
                        return str(approve_count(self.f.owner.pk, request_id=request_id).pk)
                    except ValidationError:
                        return 'stale'
            finally:
                connections.close_all()
        with ThreadPoolExecutor(2) as executor:
            result = list(executor.map(worker, [self.request.pk, other.pk]))
        self.assertEqual(result.count('stale'), 1)
        with tenant_context(self.f.a):
            self.assertEqual(CostCount.objects.count(), 1)

    def test_matching_count_does_not_require_an_unrequested_second_person(self):
        with tenant_context(self.f.a):
            values = self.h.values(self.epoch, counted_quantity=2)
            row = request_count(self.f.owner.pk, **values)
            op = approve_count(self.f.owner.pk, request_id=row.pk)
            count = CostCount.objects.get(stock_operation=op)
            self.assertEqual((count.kind, count.quantity_delta, count.value_delta), ('unchanged', 0, 0))

    def test_downgrade_refuses_loss_of_request_history(self):
        from django.db.migrations.executor import MigrationExecutor
        with tenant_context(self.f.a):
            before = self.state()
            with self.assertRaisesMessage(RuntimeError, 'Refuse lossy downgrade'):
                MigrationExecutor(connection).migrate([('inventory', '0031_stockmovement_purchase_line_and_more')])
            self.assertTrue(CountRequest.objects.filter(pk=self.request.pk).exists())
            self.assertEqual(self.state(), before)

    def test_pending_unvalued_correction_cannot_cross_a_new_valuation_epoch(self):
        from inventory.opening_posting import reverse_opening
        from inventory.physical_count_approval import request_physical_count
        from inventory.models import StockBalance
        from django.utils import timezone
        with tenant_context(self.f.a):
            reverse_opening(self.f.owner.pk, branch_id=self.f.branch.pk, opening_id=self.epoch.opening_id,
                effective_on=timezone.localdate(), operation_key=uuid.uuid4(), reason='Synthetic retired initial coverage')
            balance = StockBalance.objects.get(branch=self.f.branch, variant=self.f.variant)
            request = request_physical_count(self.f.cashier.pk, source_balance_id=balance.pk, quantity=1,
                expected_version=balance.version, operation_key=uuid.uuid4(), reason='Synthetic historical unvalued count')
            op = approve_count(self.f.owner.pk, request_id=request.pk)
            balance.refresh_from_db()
            correction = request_physical_count(self.f.cashier.pk, operation_id=op.pk, expected_source_version=balance.version,
                operation_key=uuid.uuid4(), reason='Synthetic unvalued correction prepared before opening')
            self.h.h.book()
            before = self.state()
            with self.assertRaisesMessage(ValidationError, 'الحركة السابقة غير مقيمة'):
                approve_count(self.f.owner.pk, request_id=correction.pk)
            self.assertEqual(self.state(), before)
            self.assertEqual(approve_count(self.f.owner.pk, request_id=request.pk).pk, op.pk)
            self.assertFalse(CostCount.objects.exists())

    def test_zero_value_quantity_gain_requires_two_people_and_separate_correction_request(self):
        with tenant_context(self.f.a):
            values = self.h.values(self.epoch, counted_quantity=3, variance_account_id=self.h.gain_account.pk,
                                   gain_value='0.00', gain_reason='Synthetic free sample')
            request = self.h.request(**values)
            with self.assertRaises(PermissionDenied):
                approve_count(self.f.cashier.pk, request_id=request.pk)
            op = approve_count(self.f.owner.pk, request_id=request.pk)
            pool = CostPool.objects.get(epoch=self.epoch, variant=self.f.variant)
            correction = self.h.request(reverse=True, branch_id=self.f.branch.pk, operation_id=op.pk,
                expected_balance_version=pool.balance.version, expected_pool_version=pool.version,
                operation_key=uuid.uuid4(), reason='Synthetic zero value correction')
            inverse = approve_count(self.f.owner.pk, request_id=correction.pk)
            count = CostCount.objects.get(stock_operation=inverse)
            self.assertEqual((count.kind, count.quantity_delta, count.value_delta), ('loss', -1, 0))
            pool.refresh_from_db()
            self.assertEqual(pool.quantity, 2)

    def test_actual_http_request_and_independent_approval_enforce_csrf(self):
        from workspace_tests.test_workspace import PASSWORD
        def client_for(username):
            client = Client(enforce_csrf_checks=True)
            client.get('/auth/login/', HTTP_HOST='a.r05.test')
            response = client.post('/auth/login/', dict(username=username, password=PASSWORD,
                csrfmiddlewaretoken=client.cookies['csrftoken'].value), HTTP_HOST='a.r05.test')
            self.assertEqual(response.status_code, 302)
            return client
        recorder = client_for(self.f.cashier.username)
        approver = client_for(self.f.owner.username)
        with tenant_context(self.f.a):
            pool = CostPool.objects.get(epoch=self.epoch, variant=self.f.variant)
            path = f'/inventory/operations/new/{pool.balance_id}/count/'
            values = dict(quantity=1, expected_version=pool.balance.version, expected_pool_version=pool.version,
                variance_account_id=str(self.h.loss_account.pk), operation_key=str(uuid.uuid4()), reason='Synthetic HTTP count request',
                reference='', gain_value='', gain_reason='')
        page = recorder.get(path, HTTP_HOST='a.r05.test')
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, self.h.loss_account.name)
        self.assertEqual(recorder.post(path, values, HTTP_HOST='a.r05.test').status_code, 403)
        response = recorder.post(path, values | {'csrfmiddlewaretoken': recorder.cookies['csrftoken'].value}, HTTP_HOST='a.r05.test')
        self.assertEqual(response.status_code, 302)
        request_path = response['Location']
        with tenant_context(self.f.a):
            self.assertFalse(CostCount.objects.exists())
        self.assertEqual(recorder.post(request_path, dict(confirm='on', csrfmiddlewaretoken=recorder.cookies['csrftoken'].value), HTTP_HOST='a.r05.test').status_code, 403)
        self.assertEqual(approver.get(request_path, HTTP_HOST='a.r05.test').status_code, 200)
        self.assertEqual(approver.post(request_path, {'confirm': 'on'}, HTTP_HOST='a.r05.test').status_code, 403)
        response = approver.post(request_path, dict(confirm='on', csrfmiddlewaretoken=approver.cookies['csrftoken'].value), HTTP_HOST='a.r05.test')
        self.assertEqual(response.status_code, 302)
        with tenant_context(self.f.a):
            self.assertEqual(CostCount.objects.count(), 1)
            pool = CostPool.objects.get(epoch=self.epoch, variant=self.f.variant)
            gain = dict(quantity=2, expected_version=pool.balance.version, expected_pool_version=pool.version,
                variance_account_id=str(self.h.gain_account.pk), operation_key=str(uuid.uuid4()),
                reason='Synthetic HTTP found free unit', reference='', gain_value='0.00',
                gain_reason='Synthetic reviewed free sample justification')
        response = recorder.post(path, gain | {'csrfmiddlewaretoken': recorder.cookies['csrftoken'].value}, HTTP_HOST='a.r05.test')
        self.assertEqual(response.status_code, 302)
        gain_path = response['Location']
        review = approver.get(gain_path, HTTP_HOST='a.r05.test')
        self.assertContains(review, 'Synthetic reviewed free sample justification')
        self.assertEqual(recorder.post(gain_path, dict(confirm='on', csrfmiddlewaretoken=recorder.cookies['csrftoken'].value), HTTP_HOST='a.r05.test').status_code, 403)
        response = approver.post(gain_path, dict(confirm='on', csrfmiddlewaretoken=approver.cookies['csrftoken'].value), HTTP_HOST='a.r05.test')
        self.assertEqual(response.status_code, 302)
        with tenant_context(self.f.a):
            self.assertEqual(CostCount.objects.count(), 2)
