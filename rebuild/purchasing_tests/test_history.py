"""Actual readonly purchase evidence; adversarial packets are pure controls."""
import copy
from contextlib import contextmanager
import uuid

from psycopg import sql
from django.core.exceptions import PermissionDenied
from django.db import connection, transaction, ProgrammingError
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.authorization import require, current_company
from access.services import lock_access, assign_role, revoke_role, create_branch
from inventory.cost_setup import revise_cost_setup
from inventory.opening_posting import post_opening
from inventory.opening_review import opening_snapshot
from inventory.cost_book import seed_epoch
from inventory.receiving import receive_stock
from inventory.cost_setup import _branch
from inventory.models import CostBookProgress, CostBookSegment, CostBookEventOrder, CostValueEvent, CostValueLine
from inventory.retained_graph import inspect_retained_cost_graph
from inventory.reservations import reserve_stock, change_reservation
from finance.models import JournalEntry, JournalLine
from purchasing.history import collect_purchase_evidence, _audit, InvalidHistory, UnboundHistory
from purchasing.posting import post_combined_purchase, reverse_combined_purchase
from purchasing.models import PurchaseInvoice, PurchaseInvoiceLine
from purchasing.services import save_draft
from purchasing_tests import test_posting as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PurchaseHistoryTests(TransactionTestCase):
    def setUp(self):
        self.p = fixtures.CombinedPurchasePostingTests(); self.p.client = self.client
        self.addCleanup(self.p.doCleanups); self.p.setUp(); self.f = self.p.f

    def tearDown(self):
        connection.set_schema_to_public(); super().tearDown()

    def make(self, reference, lines):
        draft = save_draft(self.f.owner.pk, **self.p.draft_values(reference=reference, lines=lines))
        return post_combined_purchase(self.f.owner.pk, branch_id=self.f.branch.pk, draft_id=draft.draft_id,
            expected_version=draft.version, operation_key=uuid.uuid4(), reason='Synthetic historical purchase')

    def inspect(self, actor=None):
        return inspect_retained_cost_graph(actor or self.f.owner.pk, branch_id=self.f.branch.pk, epoch_id=self.p.epoch.pk)

    def state(self):
        return (self.p.h.state(), list(PurchaseInvoice.objects.order_by('pk').values()),
            list(PurchaseInvoiceLine.objects.order_by('pk').values()), list(CostValueEvent.objects.order_by('pk').values()),
            list(CostValueLine.objects.order_by('pk').values()), list(JournalEntry.objects.order_by('pk').values()),
            list(JournalLine.objects.order_by('pk').values()), CostBookProgress.objects.count(),
            CostBookSegment.objects.count(), CostBookEventOrder.objects.count())

    @contextmanager
    def role(self, *, archive=False, missing_native=False):
        role = 'qa_purchase_history_' + uuid.uuid4().hex[:8]
        with connection.cursor() as cursor:
            cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
            cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA {},public TO {}').format(sql.Identifier(self.f.a.schema_name),sql.Identifier(role)))
            cursor.execute(sql.SQL('GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}').format(sql.Identifier(self.f.a.schema_name),sql.Identifier(role)))
            cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            cursor.execute(sql.SQL('GRANT UPDATE ON access_accesslock TO {}').format(sql.Identifier(role)))
            cursor.execute(sql.SQL('GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA {} TO {}').format(sql.Identifier(self.f.a.schema_name),sql.Identifier(role)))
            if archive:
                cursor.execute(sql.SQL('REVOKE SELECT ON inventory_stockbalance,inventory_stockposition,inventory_stockreservation,catalog_variant,catalog_product,finance_account,suppliers_supplier FROM {}').format(sql.Identifier(role)))
            if missing_native:
                cursor.execute(sql.SQL('REVOKE EXECUTE ON FUNCTION purchasing_assert_purchase_journal(uuid) FROM {}').format(sql.Identifier(role)))
        try:
            with transaction.atomic(),connection.cursor() as cursor:
                cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                yield
        finally:
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_saved_cost_after_average_change_corrections_archive_and_readonly_role(self):
        with tenant_context(self.f.a):
            first = self.make('HISTORY-1',[fixtures.purchase_line(self.f.variant.pk,quantity=3,unit_cost='10.000000',tax_amount='4.50')])
            held = reserve_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,quantity=1,
                                 operation_key=uuid.uuid4(),reason='Synthetic historical issue hold')
            issued = change_reservation(self.f.owner.pk,reservation_id=held.reservation_id,kind='issue',quantity=1,
                expected_version=held.version,operation_key=uuid.uuid4(),reason='Synthetic historical issue')
            second = self.make('HISTORY-2',[fixtures.purchase_line(self.f.variant.pk,quantity=1,unit_cost='20.000000',tax_amount='3.00')])
            before = self.state(); result = self.inspect()
            self.assertEqual(result['status'],'consistent_readonly'); self.assertEqual(result['purchase_history'],'consistent_readonly')
            with self.role():
                self.assertEqual(self.inspect(),result)
                with self.assertRaises(ProgrammingError),transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute('UPDATE purchasing_purchaseinvoice SET total=total')
            self.assertEqual(before,self.state())
            change_reservation(self.f.owner.pk,reservation_id=held.reservation_id,kind='reverse_issue',issue_id=issued.pk,
                expected_version=issued.version,operation_key=uuid.uuid4(),reason='Synthetic historical issue correction')
            for invoice in (second,first):
                reverse_combined_purchase(self.f.owner.pk,branch_id=self.f.branch.pk,purchase_id=invoice.pk,
                    operation_key=uuid.uuid4(),reason='Synthetic saved acquisition correction')
                self.assertEqual(self.inspect()['status'],'consistent_readonly')
            self.p.h.core.reverse(self.p.opening)
            before = self.state(); archived = self.inspect()
            self.assertFalse(archived['active'])
            with self.role(archive=True): self.assertEqual(self.inspect(),archived)
            self.assertEqual(archived['status'],'consistent_readonly'); self.assertEqual(before,self.state())
            self.assertFalse(archived['can_publish'])
            # Real second branch/epoch: a foreign purchase ID must not load its payload.
            other = create_branch(self.f.owner.pk, code='HISTORY-OTHER', name='Synthetic history other branch')
            receive_stock(self.f.owner.pk, branch_id=other.pk, variant_id=self.f.variant.pk, quantity=1,
                          operation_key=uuid.uuid4(), reason='Synthetic other-branch opening stock')
            revise_cost_setup(self.f.owner.pk, branch_id=other.pk, expected_version=0,
                effective_on=timezone.localdate(), state='configured', account_codes=self.p.h.core.core.codes,
                operation_key=uuid.uuid4(), reason='Synthetic other-branch maps')
            snapshot = opening_snapshot(self.f.owner.pk, branch_id=other.pk, effective_on=timezone.localdate())
            opening = post_opening(self.f.owner.pk, branch_id=other.pk, effective_on=timezone.localdate(), snapshot=snapshot,
                values=[dict(variant_id=str(self.f.variant.pk), value='10.00', zero_reason='')],
                operation_key=uuid.uuid4(), reason='Synthetic other-branch source')
            other_epoch = seed_epoch(self.f.owner.pk, branch_id=other.pk, opening_id=opening.pk,
                operation_key=uuid.uuid4(), reason='Synthetic other-branch epoch')
            before = self.state()
            with transaction.atomic():
                lock_access(); _branch(self.f.owner.pk, other.pk)
                require(self.f.owner.pk,'purchase.read',[other.pk]); require(self.f.owner.pk,'supplier.read')
                packet,status,_ = collect_purchase_evidence(other_epoch,[first.pk])
            self.assertEqual(status,'invalid')
            for name in ('invoices','revisions','lines','movements','entries','journal_lines'):
                self.assertEqual(packet[name],[])
            self.assertEqual(before,self.state())

    def test_real_tracked_and_tax_packet_checks_remain_non_authoritative(self):
        with tenant_context(self.f.a):
            self.make('HISTORY-TRACK',self.p.draft_values()['lines'])
            before = self.state(); result = self.inspect()
            self.assertEqual(result['purchase_history'],'consistent_readonly')
            self.assertEqual((result['status'],result['reason']),('incomplete','source_family_not_yet_verified'))  # empty admissions pending
            self.assertFalse(result['can_publish'])
            with transaction.atomic():
                lock_access(); _branch(self.f.owner.pk,self.f.branch.pk)
                require(self.f.owner.pk,'purchase.read',[self.f.branch.pk]);require(self.f.owner.pk,'supplier.read')
                ids=list(PurchaseInvoice.objects.values_list('pk',flat=True))
                packet,status,_=collect_purchase_evidence(self.p.epoch,ids)
            self.assertEqual(status,'consistent_readonly')
            # Actual packet copied in memory: no disabled SQL guards or fake successful posting.
            for mutation in ('missing_movement','wrong_movement','wrong_cost','wrong_amount','missing_journal','wrong_journal','wrong_reverse','wrong_snapshot'):
                altered=copy.deepcopy(packet)
                if mutation=='missing_movement':altered['movements'].pop()
                if mutation=='wrong_movement':altered['movements'][0]['delta']+=1
                if mutation=='wrong_cost':altered['value_lines'][0]['after_value']+=1
                if mutation=='wrong_amount':altered['lines'][0]['acquisition']+=1
                if mutation=='missing_journal':altered['entries']=[]
                if mutation=='wrong_journal':altered['journal_lines'][0]['debit']+=1
                if mutation=='wrong_reverse':altered['events'][0]['reverses_id']=uuid.uuid4()
                if mutation=='wrong_snapshot':altered['lines'][0]['variant_snapshot']['sku']='ALTERED'
                with self.subTest(mutation=mutation),self.assertRaises(InvalidHistory):
                    _audit(altered,self.p.epoch.pk,current_company().pk)
            unbound=copy.deepcopy(packet);unbound['account_map']['inventory_asset']=None
            with self.assertRaises(UnboundHistory):_audit(unbound,self.p.epoch.pk,current_company().pk)
            self.assertEqual(before,self.state())

    def test_zero_native_unavailable_and_live_scope_before_purchase_reads(self):
        with tenant_context(self.f.a):
            free = self.make('HISTORY-FREE',[fixtures.purchase_line(self.f.variant.pk,quantity=1,unit_cost='0.000000',tax_amount='0.00',zero_reason='Synthetic approved free acquisition')])
            self.assertFalse(JournalEntry.objects.filter(purchase=free).exists())
            self.assertEqual(self.inspect()['status'],'consistent_readonly')
            self.make('HISTORY-NATIVE',[fixtures.purchase_line(self.f.variant.pk,quantity=1,unit_cost='10.000000',tax_amount='1.50')])
            before=self.state()
            with self.role(missing_native=True):
                unavailable=self.inspect()
                self.assertEqual((unavailable['status'],unavailable['reason']),('incomplete','native_verification_unavailable'))
            self.f.cashier.is_superuser=True;self.f.cashier.save(update_fields=['is_superuser'])
            with CaptureQueriesContext(connection) as queries:
                with self.assertRaises(PermissionDenied):self.inspect(self.f.cashier.pk)
            self.assertFalse(any('purchasing_' in q['sql'].lower() for q in queries))
            grant=assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
            self.assertEqual(self.inspect(self.f.cashier.pk)['status'],'consistent_readonly')
            revoke_role(self.f.owner.pk,assignment_id=grant.pk)
            with CaptureQueriesContext(connection) as queries:
                with self.assertRaises(PermissionDenied):self.inspect(self.f.cashier.pk)
            self.assertFalse(any('purchasing_' in q['sql'].lower() for q in queries))
            # Membership audit changes are intentional; purchases/stock/JEs stay unchanged.
            after=self.state()
            self.assertEqual(before[1:],after[1:])
        with tenant_context(self.f.b),CaptureQueriesContext(connection) as queries:
            with self.assertRaises(PermissionDenied):self.inspect()
        self.assertFalse(any('purchasing_' in q['sql'].lower() for q in queries))
