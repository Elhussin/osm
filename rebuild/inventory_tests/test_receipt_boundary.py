import uuid
from datetime import timedelta
from unittest.mock import patch
from psycopg import sql
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction, IntegrityError
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.services import create_branch, assign_role, revoke_branch_access
from access.authorization import allowed
from catalog.services import create_product, create_variant
from catalog.models import Variant
from catalog_tests.test_catalog import CONTACT
from directory.db_roles import grant_tenant_runtime
from inventory.receiving import receive_stock
from inventory.services import receive_matrix, reverse_receipt
from inventory.models import StockReceipt, StockMovement, StockLot, StockPosition, CostValueEvent, CostValueLine
from inventory.cost_book import seed_epoch, epoch_detail
from inventory_tests import test_opening_posting as fixtures
from inventory_tests.test_matrix import SPECS


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ReceiptBoundaryTests(TransactionTestCase):
    def setUp(self):
        self.core=fixtures.OpeningPostingTests();self.core.client=self.client
        self.addCleanup(self.core.doCleanups);self.core.setUp();self.f=self.core.f
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def values(self,**changes):
        return dict(branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,quantity=1,
            operation_key=uuid.uuid4(),reason='Synthetic legacy receipt')|changes
    def receive(self,actor=None,**changes):return receive_stock(actor or self.f.owner.pk,**self.values(**changes))
    def inverse(self,document,actor=None,**changes):
        return reverse_receipt(actor or self.f.owner.pk,**(dict(receipt_id=document.pk,operation_key=uuid.uuid4(),reason='Synthetic legacy inverse')|changes))
    def book(self):
        opening=self.core.post();epoch=seed_epoch(self.f.owner.pk,branch_id=self.f.branch.pk,opening_id=opening.pk,
            operation_key=uuid.uuid4(),reason='Synthetic receipt boundary epoch');return opening,epoch
    def state(self):
        return (self.core.counts(),list(StockReceipt.objects.order_by('id').values()),
            list(StockMovement.objects.order_by('id').values()),list(StockLot.objects.order_by('id').values()),
            list(StockPosition.objects.order_by('id').values()),list(Variant.objects.order_by('id').values()),
            CostValueEvent.objects.count(),CostValueLine.objects.count())
    def matrix(self):
        product=create_product(self.f.owner.pk,code_value='BOUND-MATRIX',name='Synthetic matrix',kind='stock_lens')
        template=create_variant(self.f.owner.pk,product_id=product.pk,sku='BOUND-MATRIX',unit='piece',base_price='999',specifications=SPECS)
        return dict(product_id=product.pk,template_id=template.pk,branch_id=self.f.branch.pk,operation_key=uuid.uuid4(),
            template_version=1,create_missing=True,reason='Synthetic new matrix cells',
            cells=[dict(sphere='0',cylinder='0',quantity=1),dict(sphere='0.25',cylinder='0',quantity=1)])
    def good(self,epoch):
        data=epoch_detail(self.f.owner.pk,branch_id=self.f.branch.pk,epoch_id=epoch.pk)
        self.assertTrue(all(data[key] for key in ('source_match','pool_match','ledger_match')));return data

    def test_item_and_full_inverse_denied_without_any_stock_financial_or_history_effect(self):
        with tenant_context(self.f.a):
            old=self.receive();_,epoch=self.book();before=self.state()
            for action in (lambda:self.receive(),lambda:self.inverse(old)):
                with self.assertRaisesMessage(ValidationError,'مسار شراء موثق'):action()
                self.assertEqual(before,self.state())
            self.assertEqual(CostValueEvent.objects.filter(reservation_event_id__isnull=False).count(),0)
            self.assertEqual(epoch.pools.get().quantity,3);self.good(epoch)

    def test_matrix_existing_and_missing_cells_denied_before_catalog_creation_and_mixed_mutation(self):
        from django.core import signing
        from inventory.services import preview_receipt
        from inventory.views import SALT
        with tenant_context(self.f.a):
            values=self.matrix();old=receive_matrix(self.f.owner.pk,**values)
            preview=preview_receipt(self.f.owner.pk,**(values|{'operation_key':uuid.uuid4()}))
            token=signing.dumps(preview['payload'],salt=SALT)
            _,epoch=self.book();before=self.state()
            changed=values|dict(operation_key=uuid.uuid4(),cells=[dict(sphere='0',cylinder='0',quantity=2),dict(sphere='0.50',cylinder='0',quantity=1)])
            with self.assertRaises(ValidationError):receive_matrix(self.f.owner.pk,**changed)
            with self.assertRaises(ValidationError):self.inverse(old)
            self.assertEqual(before,self.state());self.good(epoch)
            self.f.login()
            with tenant_context(self.f.a):http_before=self.state()
            response=self.f.post('/inventory/receipts/confirm/',{'preview_token':token})
            self.assertEqual(response.status_code,422);self.assertContains(response,'مسار شراء موثق',status_code=422)
            with tenant_context(self.f.a):self.assertEqual(http_before,self.state());self.good(epoch)

    def test_native_fences_still_reject_item_matrix_and_inverse_when_service_boundary_is_bypassed(self):
        with tenant_context(self.f.a):
            old=self.receive();values=self.matrix();self.book();before=self.state()
            with patch('inventory.receiving.require_unvalued_receipt_branch'),self.assertRaises(IntegrityError):self.receive()
            self.assertEqual(before,self.state())
            with patch('inventory.services.require_unvalued_receipt_branch'):
                for action in (lambda:receive_matrix(self.f.owner.pk,**values),lambda:self.inverse(old)):
                    with self.assertRaises(IntegrityError):action()
                    self.assertEqual(before,self.state())

    def test_exact_receipt_and_inverse_replays_remain_readonly_during_new_coverage(self):
        with tenant_context(self.f.a):
            values=self.values();old=receive_stock(self.f.owner.pk,**values);key=uuid.uuid4();inverse=self.inverse(old,operation_key=key)
            _,epoch=self.book();before=self.state()
            self.assertEqual(receive_stock(self.f.owner.pk,**values).pk,old.pk)
            self.assertEqual(self.inverse(old,operation_key=key).pk,inverse.pk)
            with self.assertRaises(ValidationError):receive_stock(self.f.owner.pk,**(values|{'reason':'Changed intent'}))
            with self.assertRaises(ValidationError):self.inverse(old,operation_key=key,reason='Changed intent')
            self.assertEqual(before,self.state());self.good(epoch)

    def test_matrix_replay_in_valued_branch_and_unvalued_other_branch_keep_no_cost_source(self):
        with tenant_context(self.f.a):
            values=self.matrix();old=receive_matrix(self.f.owner.pk,**values);_,epoch=self.book();before=self.state()
            self.assertEqual(receive_matrix(self.f.owner.pk,**values).pk,old.pk);self.assertEqual(before,self.state())
            other=create_branch(self.f.owner.pk,code='BOUND-OTHER',name='Synthetic unvalued branch')
            other_doc=receive_matrix(self.f.owner.pk,**(values|{'branch_id':other.pk,'operation_key':uuid.uuid4()}))
            self.inverse(other_doc);self.good(epoch)
            self.assertFalse(StockMovement.objects.filter(receipt=other_doc).filter(branch=self.f.branch).exists())

    def test_live_scope_before_receipt_inverse_lookup_and_replay_no_superuser_or_other_company_bypass(self):
        with tenant_context(self.f.a):
            actor=self.f.cashier.pk
            assign_role(self.f.owner.pk,user_id=actor,role_code='inventory_clerk',branch_id=self.f.branch.pk)
            if not allowed(actor,'catalog.read'):assign_role(self.f.owner.pk,user_id=actor,role_code='catalog_reader')
            values=self.values();old=receive_stock(actor,**values);self.book()
            self.assertEqual(receive_stock(actor,**values).pk,old.pk)
            self.f.cashier.is_superuser=True;self.f.cashier.save(update_fields=['is_superuser'])
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):self.inverse(old,actor)
            self.assertFalse(any('inventory_stockreceipt' in q['sql'].lower() or 'inventory_costopening' in q['sql'].lower() for q in queries))
            revoke_branch_access(self.f.owner.pk,user_id=actor,branch_id=self.f.branch.pk)
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):receive_stock(actor,**values)
            self.assertFalse(any('inventory_costopening' in q['sql'].lower() for q in queries))
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):self.inverse(old)
            with self.assertRaises(PermissionDenied):receive_stock(self.f.owner.pk,**values)

    def test_retired_then_new_epoch_values_forward_only_and_preserves_old_history(self):
        with tenant_context(self.f.a):
            old=self.receive();opening,epoch=self.book();self.core.reverse(opening)
            self.assertFalse(self.good(epoch)['active']);retired=list(epoch.events.order_by('id').values())
            self.inverse(old);fresh=self.receive();self.assertEqual(retired,list(epoch.events.order_by('id').values()))
            _,current=self.book();before=self.state()
            with self.assertRaises(ValidationError):self.inverse(fresh)
            self.assertEqual(before,self.state());self.good(current);self.good(epoch)
            self.assertIsNone(fresh.reverses_id)

    def test_lot_and_serial_denial_creates_no_identity_and_preserves_actual_original_positions(self):
        with tenant_context(self.f.a):
            variants=[]
            for kind,code,specs,unit,tracking in [('contact_lens','BOUND-LOT',CONTACT,'box',dict(lot_code='SYNTHETIC-LOT',expires_on=timezone.localdate()+timedelta(days=3))),
                ('device','BOUND-SERIAL',{'specification':'Synthetic'},'piece',dict(serial='SYNTHETIC-DEVICE'))]:
                product=create_product(self.f.owner.pk,code_value=code,name='Synthetic tracked receipt',kind=kind)
                variant=create_variant(self.f.owner.pk,product_id=product.pk,sku=code,unit=unit,base_price='999',specifications=specs)
                old=self.receive(variant_id=variant.pk,**tracking);variants.append((variant,old,tracking))
            _,epoch=self.book();before=self.state()
            for variant,old,tracking in variants:
                new=dict(tracking)
                if 'serial' in new:new['serial']='SYNTHETIC-NEW-DEVICE'
                else:new['lot_code']='SYNTHETIC-NEW-LOT'
                with self.assertRaises(ValidationError):self.receive(variant_id=variant.pk,**new)
                with self.assertRaises(ValidationError):self.inverse(old)
                with patch('inventory.receiving.require_unvalued_receipt_branch'),self.assertRaises(IntegrityError):self.receive(variant_id=variant.pk,**new)
                self.assertEqual(before,self.state())
            self.good(epoch)

    def test_restricted_runtime_has_positive_unvalued_receipt_inverse_but_cannot_change_valued_branch(self):
        with tenant_context(self.f.a):
            self.book();other=create_branch(self.f.owner.pk,code='BOUND-RUNTIME',name='Synthetic runtime branch');role='qa_receipt_'+uuid.uuid4().hex[:10]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)));grant_tenant_runtime(cursor,self.f.a.schema_name,role)
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    doc=self.receive(branch_id=other.pk);self.inverse(doc)
                    with self.assertRaises(ValidationError):self.receive()
                    with patch('inventory.receiving.require_unvalued_receipt_branch'),self.assertRaises(IntegrityError),transaction.atomic():self.receive()
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)));cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_independent_receipt_and_opening_race_never_changes_stock_after_valued_snapshot(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import close_old_connections,connections
        from inventory.models import CostOpening,StockBalance
        barrier=Barrier(2)
        def worker(kind):
            close_old_connections()
            try:
                with tenant_context(self.f.a):
                    barrier.wait()
                    try:
                        row=self.receive() if kind=='receipt' else self.core.post()
                        return kind,'ok',row.pk
                    except (ValidationError,IntegrityError):return kind,'denied',None
            finally:connections['default'].close()
        with ThreadPoolExecutor(max_workers=2) as executor:results=list(executor.map(worker,['receipt','opening']))
        self.assertIn('ok',[row[1] for row in results])
        with tenant_context(self.f.a):
            opening=CostOpening.objects.filter(reverses__isnull=True,correction__isnull=True).first()
            balance=StockBalance.objects.get(branch=self.f.branch,variant=self.f.variant)
            self.assertEqual(balance.on_hand,2+int(results[0][1]=='ok'))
            if opening:
                self.assertTrue(opening.sealed)
                self.assertEqual(opening.lines.get(variant=self.f.variant).quantity,balance.on_hand)
                self.assertEqual(str(opening.total),'17.03')
            else:self.assertEqual(results[1][1],'denied')
            other=create_branch(self.f.owner.pk,code='BOUND-RACE',name='Synthetic inverse race')
            document=self.receive(branch_id=other.pk);key=uuid.uuid4()
        inverse_barrier=Barrier(2)
        def inverse_worker(index):
            close_old_connections()
            try:
                with tenant_context(self.f.a):
                    inverse_barrier.wait()
                    return self.inverse(document,operation_key=key).pk
            finally:connections['default'].close()
        with ThreadPoolExecutor(max_workers=2) as executor:inverse_ids=list(executor.map(inverse_worker,[0,1]))
        self.assertEqual(len(set(inverse_ids)),1)
        with tenant_context(self.f.a):
            self.assertEqual(StockReceipt.objects.filter(reverses=document).count(),1)
            self.assertEqual(StockBalance.objects.get(branch=other,variant=self.f.variant).on_hand,0)
