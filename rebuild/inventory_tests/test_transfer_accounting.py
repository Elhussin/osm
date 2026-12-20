import uuid
from decimal import Decimal

from psycopg import sql
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django_tenants.utils import tenant_context

from access.services import assign_role, revoke_branch_access
from finance.setup_services import create_account, change_account, change_period
from inventory.cost_setup import revise_cost_setup
from inventory.transfer_accounting import review_transfer_accounting
from inventory_tests import test_transfer_cost as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test', 'b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TransferAccountingContractTests(TransactionTestCase):
    def setUp(self):
        self.h = fixtures.TransferCostReviewTests()
        self.h.client = self.client
        self.addCleanup(self.h.doCleanups)
        self.h.setUp()
        self.f = self.h.f
        with tenant_context(self.f.a):
            self.clearing = self.account('TRANSFER-CLEARING')

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def account(self, code):
        return create_account(self.f.owner.pk, code=code, name='Synthetic '+code,
            kind='asset', normal_side='debit', is_group=False,
            operation_key=uuid.uuid4(), reason='Synthetic transfer contract').account

    def review(self, epochs, actor=None, **changes):
        values = self.h.values(epochs) | dict(proposed_clearing_code=self.clearing.code) | changes
        return review_transfer_accounting(actor or self.f.owner.pk, **values)

    def assert_pair(self, result, amount):
        p = result['snapshot']; source, destination = p['journals']
        self.assertEqual(p['policy'], 'paired_branch_journals_v1')
        self.assertFalse(p['configuration_saved'])
        self.assertEqual(source['branch_id'], str(self.f.branch.pk))
        self.assertEqual(destination['branch_id'], str(self.h.destination.pk))
        self.assertEqual(source['lines'][0]['account']['id'], str(self.clearing.pk))
        self.assertEqual(destination['lines'][1]['account']['id'], str(self.clearing.pk))
        for journal in p['journals']:
            self.assertEqual(journal['total_debit'], amount)
            self.assertEqual(journal['total_credit'], amount)
            self.assertEqual(sum(Decimal(line['debit']) for line in journal['lines']), Decimal(amount))
            self.assertEqual(sum(Decimal(line['credit']) for line in journal['lines']), Decimal(amount))
        self.assertEqual(source['lines'][1]['account'], p['transfer']['source']['inventory_asset'])
        self.assertEqual(destination['lines'][0]['account'], p['transfer']['destination']['inventory_asset'])
        self.assertTrue(result['proposal_only'])
        self.assertFalse(any(result[key] for key in ('journal_policy_ready', 'can_transfer', 'can_reverse',
            'can_post', 'stock_effects', 'journal_effects')))

    def test_actual_same_asset_two_balanced_branch_proposals_no_net_company_change_or_write(self):
        with tenant_context(self.f.a):
            _, _, epochs = self.h.books(); before = self.h.state()
            result = self.review(epochs)
            self.assert_pair(result, '8.52')
            self.assertEqual(result, self.review(epochs, expected_snapshot=result['snapshot']))
            self.assertEqual(result['snapshot']['transfer']['source']['inventory_asset'],
                result['snapshot']['transfer']['destination']['inventory_asset'])
            self.assertEqual(len(result['snapshot']['journals']), 2)
            self.assertEqual(before, self.h.state())

    def test_actual_different_asset_maps_preserve_exact_full_source_value(self):
        with tenant_context(self.f.a):
            asset = self.account('TRANSFER-DEST-ASSET')
            revise_cost_setup(self.f.owner.pk, branch_id=self.h.destination.pk, expected_version=1,
                effective_on=timezone.localdate(), state='configured',
                account_codes=self.h.core.core.codes | {'inventory_asset': asset.code},
                operation_key=uuid.uuid4(), reason='Synthetic destination asset map')
            _, _, epochs = self.h.books(); before = self.h.state()
            result = self.review(epochs, quantity=2)
            self.assert_pair(result, '17.03')
            self.assertEqual(result['snapshot']['journals'][1]['lines'][0]['account']['id'], str(asset.pk))
            self.assertEqual(before, self.h.state())

    def test_actual_zero_value_has_two_branch_effect_descriptors_and_no_zero_journal(self):
        with tenant_context(self.f.a):
            _, _, epochs = self.h.books(source_value='0.00'); before = self.h.state()
            p = self.review(epochs)['snapshot']
            self.assertEqual(len(p['journals']), 2)
            for journal in p['journals']:
                self.assertFalse(journal['journal_required'])
                self.assertEqual(journal['lines'], [])
                self.assertEqual((journal['total_debit'], journal['total_credit']), ('0.00', '0.00'))
            self.assertEqual(before, self.h.state())

    def test_invalid_role_missing_cash_inactive_stale_account_and_closed_period_fail(self):
        with tenant_context(self.f.a):
            _, _, epochs = self.h.books(); before = self.h.state()
            bad_codes = [None, True, '', 'MISSING', self.h.core.core.codes['inventory_asset'],
                self.h.core.core.codes['input_vat'], self.h.core.core.codes['supplier_payable'],
                self.h.core.core.codes['cogs']]
            # Include actual configured register accounts, regardless of role name.
            from sales.models import CashRegister
            bad_codes += list(CashRegister.objects.values_list('cash_account__code', flat=True))
            for code in bad_codes:
                with self.assertRaises(ValidationError): self.review(epochs, proposed_clearing_code=code)
            self.assertEqual(before, self.h.state())
            snapshot = self.review(epochs)['snapshot']
            change_account(self.f.owner.pk, account_id=self.clearing.pk, action='rename', expected_version=1,
                name='Synthetic changed clearing', operation_key=uuid.uuid4(), reason='Synthetic stale account')
            with self.assertRaises(ValidationError): self.review(epochs, expected_snapshot=snapshot)
            self.assertNotEqual(snapshot, self.review(epochs)['snapshot'])
            change_account(self.f.owner.pk, account_id=self.clearing.pk, action='disable', expected_version=2,
                operation_key=uuid.uuid4(), reason='Synthetic disabled clearing')
            with self.assertRaises(ValidationError): self.review(epochs)
            change_period(self.f.owner.pk, period_id=self.f.period.pk, action='close', expected_version=1,
                operation_key=uuid.uuid4(), reason='Synthetic closed period')
            with self.assertRaises(ValidationError): self.review(epochs)

    def test_live_two_branch_scope_and_confidentiality_precede_account_lookup(self):
        with tenant_context(self.f.a):
            _, _, epochs = self.h.books(); actor = self.f.cashier.pk
            for branch in (self.f.branch.pk, self.h.destination.pk):
                assign_role(self.f.owner.pk, user_id=actor, role_code='inventory_clerk', branch_id=branch)
            with CaptureQueriesContext(connection) as queries, self.assertRaises(PermissionDenied):
                self.review(epochs, actor, proposed_clearing_code='MISSING')
            self.assertFalse(any('finance_account' in q['sql'].lower() or 'inventory_cost' in q['sql'].lower() for q in queries))
            revoke_branch_access(self.f.owner.pk, user_id=actor, branch_id=self.h.destination.pk)
            with self.assertRaises(PermissionDenied): self.review(epochs, actor)
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied): self.review(epochs)

    def test_actual_select_only_accounts_and_sources_with_access_fence_no_configuration_write(self):
        with tenant_context(self.f.a):
            _, _, epochs = self.h.books(); before = self.h.state()
            role = 'qa_transfer_contract_' + uuid.uuid4().hex[:10]
            with connection.cursor() as c:
                c.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                c.execute(sql.SQL('GRANT USAGE ON SCHEMA {},public TO {}').format(sql.Identifier(self.f.a.schema_name), sql.Identifier(role)))
                c.execute(sql.SQL('GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}').format(sql.Identifier(self.f.a.schema_name), sql.Identifier(role)))
                c.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
                c.execute(sql.SQL('GRANT UPDATE ON access_accesslock TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(), connection.cursor() as c:
                    c.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    self.assert_pair(self.review(epochs), '8.52')
                self.assertEqual(before, self.h.state())
            finally:
                with connection.cursor() as c:
                    c.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                    c.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))
