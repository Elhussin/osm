import copy
import uuid
from datetime import timedelta
from unittest.mock import patch
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.db.models import F
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.services import assign_role, revoke_branch_access, grant_branch_access
from catalog.services import create_product, create_variant
from finance.setup_services import change_account, change_period
from inventory.models import StockBalance, StockPosition
from inventory.opening_review import opening_snapshot, review_opening
from inventory.receiving import receive_stock
from inventory.reservations import reserve_stock
from inventory_tests import test_cost_setup as fixtures
from workspace_tests.test_workspace import PASSWORD


@override_settings(ALLOWED_HOSTS=['a.r05.test', 'b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class OpeningReviewTests(TransactionTestCase):
    def setUp(self):
        self.core = fixtures.CostSetupTests()
        self.core.client = self.client
        self.addCleanup(self.core.doCleanups)
        self.core.setUp()
        self.f = self.core.f
        with tenant_context(self.f.a):
            self.core.save()

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def snapshot(self, actor=None, **changes):
        return opening_snapshot(actor or self.f.owner.pk, **(dict(branch_id=self.f.branch.pk,
            effective_on=timezone.localdate()) | changes))

    def review(self, snapshot=None, **changes):
        snapshot = self.snapshot() if snapshot is None else snapshot
        values = [dict(variant_id=row['variant_id'], value='10.01', zero_reason='') for row in snapshot['lines']]
        return review_opening(self.f.owner.pk, **(dict(branch_id=self.f.branch.pk,
            effective_on=timezone.localdate(), snapshot=snapshot, values=values, reason='Synthetic proposed opening') | changes))

    def test_current_full_materialized_proposal_exact_totals_no_writes_or_authority(self):
        with tenant_context(self.f.a):
            before = self.core.counts()
            snap = self.snapshot()
            result = self.review(snap)
            self.assertEqual(result['proposal']['total'], '10.01')
            self.assertEqual(snap['lines'][0]['on_hand'], 2)
            self.assertEqual(result['proposal']['snapshot']['accounts'], self.core.status()['configuration']['accounts'])
            self.assertFalse(result['can_post']); self.assertFalse(result['can_value'])
            self.assertTrue(result['approval_required']); self.assertFalse(result['source_persisted'])
            self.assertEqual(result, self.review(copy.deepcopy(snap)))
            self.assertNotEqual(result['digest'], self.review(snap, reason='Another explicit proposal')['digest'])
            with CaptureQueriesContext(connection) as queries:
                repr(result)
            self.assertEqual(len(queries), 0)
            self.assertEqual(self.core.counts(), before)

    def test_missing_duplicate_foreign_noncanonical_zero_and_capacity_values(self):
        with tenant_context(self.f.a):
            snap = self.snapshot(); key = snap['lines'][0]['variant_id']
            valid = dict(variant_id=key, value='10.01', zero_reason='')
            before = self.core.counts()
            for values in ([], [valid, valid], [valid | {'variant_id': str(uuid.uuid4())}],
                           [valid | {'value': None}], [valid | {'value': 10.01}],
                           [valid | {'value': '1e2'}], [valid | {'value': '-1.00'}],
                           [valid | {'value': '0.00'}], [valid | {'zero_reason': 'unexpected'}],
                           [valid | {'actor_id': str(self.f.owner.pk)}]):
                with self.subTest(values=values), self.assertRaises(ValidationError):
                    self.review(snap, values=values)
            zero = self.review(snap, values=[valid | {'value': '0.00', 'zero_reason': 'Explicit synthetic free stock'}])
            self.assertEqual(zero['proposal']['total'], '0.00'); self.assertFalse(zero['can_post'])
            with patch('inventory.opening_review.MAX_LINES', 0), self.assertRaises(ValidationError):
                self.snapshot()
            self.assertEqual(self.core.counts(), before)

    def test_snapshot_content_actor_date_and_live_quantity_version_must_match(self):
        with tenant_context(self.f.a):
            snap = self.snapshot()
            for field, value in (('actor_id', str(self.f.cashier.pk)), ('branch_id', str(uuid.uuid4())),
                                 ('setup_version', True), ('lines', []), ('can_post', True)):
                forged = copy.deepcopy(snap); forged[field] = value
                with self.subTest(field=field), self.assertRaises(ValidationError): self.review(forged)
            for day in (timezone.localdate()-timedelta(days=1), timezone.localdate()+timedelta(days=1)):
                with self.assertRaises(ValidationError): self.snapshot(effective_on=day)
            reserve_stock(self.f.owner.pk, branch_id=self.f.branch.pk, variant_id=self.f.variant.pk,
                quantity=1, operation_key=uuid.uuid4(), reason='Synthetic reservation changes stock version')
            with self.assertRaises(ValidationError): self.review(snap)
            updated = self.snapshot()
            self.assertEqual(updated['lines'][0]['reserved'], 1)
            self.assertNotEqual(snap['lines'][0]['version'], updated['lines'][0]['version'])
            self.review(updated)
            receive_stock(self.f.owner.pk, branch_id=self.f.branch.pk, variant_id=self.f.variant.pk,
                quantity=1, operation_key=uuid.uuid4(), reason='Synthetic quantity change')
            with self.assertRaises(ValidationError): self.review(updated)

    def test_latest_setup_block_future_invalid_accounts_and_closed_period_reject(self):
        with tenant_context(self.f.a):
            snap = self.snapshot()
            self.core.block(1)
            with self.assertRaises(ValidationError): self.review(snap)
            self.core.save(expected_version=2, effective_on=timezone.localdate()+timedelta(days=1))
            with self.assertRaises(ValidationError): self.snapshot()
            self.core.save(expected_version=3)
            with self.assertRaises(ValidationError): self.review(snap)
            change_account(self.f.owner.pk, account_id=self.core.accounts['inventory_asset'].pk,
                expected_version=1, action='disable', operation_key=uuid.uuid4(), reason='Synthetic inactive account')
            with self.assertRaises(ValidationError): self.snapshot()
            change_account(self.f.owner.pk, account_id=self.core.accounts['inventory_asset'].pk,
                expected_version=2, action='activate', operation_key=uuid.uuid4(), reason='Synthetic restore account')
            change_period(self.f.owner.pk, period_id=self.f.period.pk, action='close', expected_version=1,
                operation_key=uuid.uuid4(), reason='Synthetic closed period')
            with self.assertRaises(ValidationError): self.snapshot()

    def test_permissions_and_live_branch_withdrawal_before_stock_or_config_lookup(self):
        with tenant_context(self.f.a):
            snap = self.snapshot()
            self.f.cashier.is_superuser = True; self.f.cashier.save(update_fields=['is_superuser'])
            assign_role(self.f.owner.pk, user_id=self.f.cashier.pk, role_code='accountant')
            for actor, branch in ((self.f.cashier.pk, self.f.branch.pk), (self.f.owner.pk, uuid.uuid4())):
                with CaptureQueriesContext(connection) as queries, self.assertRaises(PermissionDenied):
                    self.snapshot(actor, branch_id=branch)
                self.assertFalse(any('inventory_stock' in q['sql'].lower() or 'inventory_costsetup' in q['sql'].lower() for q in queries))
            revoke_branch_access(self.f.owner.pk, user_id=self.f.owner.pk, branch_id=self.f.branch.pk)
            with CaptureQueriesContext(connection) as queries, self.assertRaises(PermissionDenied): self.review(snap)
            self.assertFalse(any('inventory_stock' in q['sql'].lower() or 'inventory_costsetup' in q['sql'].lower() for q in queries))
            grant_branch_access(self.f.owner.pk, user_id=self.f.owner.pk, branch_id=self.f.branch.pk)
            # Loss of ownership also invalidates an otherwise unchanged proposal.
            from access.services import transfer_ownership
            transfer_ownership(self.f.owner.pk, new_owner_id=self.f.cashier.pk, password=PASSWORD)
            with CaptureQueriesContext(connection) as queries, self.assertRaises(PermissionDenied): self.review(snap)
            self.assertFalse(any('inventory_stock' in q['sql'].lower() or 'inventory_costsetup' in q['sql'].lower() for q in queries))

    def test_cross_tenant_snapshot_never_authorizes_foreign_source(self):
        with tenant_context(self.f.a): snap = self.snapshot()
        with tenant_context(self.f.b):
            with CaptureQueriesContext(connection) as queries, self.assertRaises(PermissionDenied): self.review(snap)
            self.assertFalse(any('inventory_stock' in q['sql'].lower() or 'inventory_costsetup' in q['sql'].lower() for q in queries))

    def test_tracked_identity_totals_and_position_only_changes_invalidate_review(self):
        with tenant_context(self.f.a):
            product = create_product(self.f.owner.pk, code_value='OPEN-DEVICE', name='Synthetic device', kind='device')
            variant = create_variant(self.f.owner.pk, product_id=product.pk, sku='OPEN-DEVICE', unit='piece',
                base_price='999.00', specifications={'specification': 'Synthetic V1'})
            receive_stock(self.f.owner.pk, branch_id=self.f.branch.pk, variant_id=variant.pk, quantity=1,
                serial='SYNTHETIC-OPEN-1', operation_key=uuid.uuid4(), reason='Synthetic tracked receipt')
            snap = self.snapshot(); result = self.review(snap)
            self.assertEqual(result['proposal']['total'], '20.02')
            self.assertEqual(result, self.review(snap, values=list(reversed(result['proposal']['values']))))
            line = next(r for r in snap['lines'] if r['variant_id'] == str(variant.pk))
            self.assertEqual(line['positions'][0]['serial'], 'SYNTHETIC-OPEN-1')
            # A position version can change without changing the aggregate quantity.
            StockPosition.objects.filter(variant=variant).update(version=F('version') + 1)
            with self.assertRaises(ValidationError): self.review(snap)
            self.review(self.snapshot())
            StockPosition.objects.filter(variant=variant).update(on_hand=0)
            with self.assertRaises(ValidationError): self.snapshot()

    def test_complete_coverage_empty_branch_and_aggregate_capacity(self):
        with tenant_context(self.f.a):
            product = create_product(self.f.owner.pk, code_value='OPEN-EXTRA', name='Synthetic accessory', kind='accessory')
            variant = create_variant(self.f.owner.pk, product_id=product.pk, sku='OPEN-EXTRA', unit='piece',
                base_price='999.00', specifications={'size': 'Synthetic'})
            old = self.snapshot()
            receive_stock(self.f.owner.pk, branch_id=self.f.branch.pk, variant_id=variant.pk, quantity=1,
                operation_key=uuid.uuid4(), reason='Synthetic additional stock')
            with self.assertRaises(ValidationError): self.review(old)
            snap = self.snapshot()
            with self.assertRaises(ValidationError):
                self.review(snap, values=[dict(variant_id=r['variant_id'], value='9999999999999999.99', zero_reason='') for r in snap['lines']])
            with self.assertRaises(ValidationError):
                self.review(snap, values=[dict(variant_id=snap['lines'][0]['variant_id'], value='1.00', zero_reason='')])
            StockBalance.objects.filter(branch=self.f.branch).update(on_hand=0)
            empty = self.snapshot()
            self.assertEqual(empty['lines'], [])
            with self.assertRaises(ValidationError): self.review(empty)
