import copy, uuid
from datetime import timedelta
from psycopg import sql
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction, IntegrityError, ProgrammingError
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.authorization import allowed
from access.services import create_branch, assign_role, revoke_branch_access
from catalog.services import create_product, create_variant, update_variant
from catalog_tests.test_catalog import CONTACT
from finance.setup_services import change_period
from inventory.models import CostPool, StockBalance, StockPosition, StockOperation, CostValueEvent, CostValueLine
from inventory.receiving import receive_stock
from inventory.cost_setup import revise_cost_setup
from inventory.opening_review import opening_snapshot
from inventory.opening_posting import post_opening, reverse_opening
from inventory.cost_book import seed_epoch
from inventory.reservation_coverage import _reserve_valued_stock
from inventory.issue_posting import _issue_valued_stock
from inventory.operations import post_operation, reverse_operation
from inventory.transfer_cost import review_transfer_cost, transfer_cost_readiness
from inventory_tests import test_opening_posting as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'], SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TransferCostReviewTests(TransactionTestCase):
    def setUp(self):
        self.core=fixtures.OpeningPostingTests(); self.core.client=self.client
        self.addCleanup(self.core.doCleanups);self.core.setUp();self.f=self.core.f
        with tenant_context(self.f.a):
            self.destination=create_branch(self.f.owner.pk,code='COST-DEST',name='Synthetic transfer destination')
            receive_stock(self.f.owner.pk,branch_id=self.destination.pk,variant_id=self.f.variant.pk,quantity=4,
                operation_key=uuid.uuid4(),reason='Synthetic destination quantity')
            revise_cost_setup(self.f.owner.pk,branch_id=self.destination.pk,expected_version=0,state='configured',
                effective_on=timezone.localdate(),account_codes=self.core.core.codes,
                operation_key=uuid.uuid4(),reason='Synthetic destination maps')
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def books(self,source_value='17.03'):
        values=self.core.values()
        for row in values['values']:row.update(value=source_value,zero_reason='Synthetic approved zero' if source_value=='0.00' else '')
        source=self.core.post(**values)
        snapshot=opening_snapshot(self.f.owner.pk,branch_id=self.destination.pk,effective_on=timezone.localdate())
        destination=post_opening(self.f.owner.pk,branch_id=self.destination.pk,effective_on=timezone.localdate(),snapshot=snapshot,
            values=[dict(variant_id=r['variant_id'],value='100.00',zero_reason='') for r in snapshot['lines']],
            operation_key=uuid.uuid4(),reason='Synthetic destination opening')
        epochs=[seed_epoch(self.f.owner.pk,branch_id=branch,opening_id=opening.pk,operation_key=uuid.uuid4(),reason='Synthetic transfer epoch')
            for branch,opening in [(self.f.branch.pk,source),(self.destination.pk,destination)]]
        return source,destination,epochs
    def values(self,epochs,**changes):
        return dict(source_branch_id=self.f.branch.pk,destination_branch_id=self.destination.pk,variant_id=self.f.variant.pk,
            quantity=1,source_epoch_id=epochs[0].pk,destination_epoch_id=epochs[1].pk)|changes
    def review(self,epochs,actor=None,**changes):return review_transfer_cost(actor or self.f.owner.pk,**self.values(epochs,**changes))
    def ready(self,actor=None,**changes):
        return transfer_cost_readiness(actor or self.f.owner.pk,**(dict(source_branch_id=self.f.branch.pk,
            destination_branch_id=self.destination.pk,variant_id=self.f.variant.pk,quantity=1)|changes))
    def state(self):
        return (self.core.counts(),list(CostPool.objects.order_by('id').values()),list(StockOperation.objects.order_by('id').values()),
            list(StockPosition.objects.order_by('id').values()),CostValueEvent.objects.count(),CostValueLine.objects.count())

    def test_unequal_averages_exact_partial_exhaustion_conservation_no_posting_or_effects(self):
        with tenant_context(self.f.a):
            _,_,epochs=self.books();before=self.state();result=self.review(epochs);p=result['snapshot']
            self.assertEqual((p['transferred_cost'],p['source']['value_after'],p['destination']['value_after']),('8.52','8.51','108.52'))
            self.assertEqual((p['source']['quantity_after'],p['destination']['quantity_after']),(1,5))
            full=self.review(epochs,quantity=2)['snapshot']
            self.assertEqual((full['transferred_cost'],full['source']['value_after'],full['destination']['value_after']),('17.03','0.00','117.03'))
            self.assertEqual(self.review(epochs,expected_snapshot=p),result)
            self.assertFalse(any(result[key] for key in ('can_transfer','can_reverse','can_post','stock_effects','journal_effects','journal_policy_ready')))
            self.assertNotIn('journal',p);self.assertEqual(p['accounting_policy'],'branch_attribution_contract_required')
            self.assertEqual(p['source']['inventory_asset']['id'],p['destination']['inventory_asset']['id'])
            for field in ('base_price','customer','prescription','phone'):self.assertNotIn(field,str(p))
            self.assertEqual(before,self.state())

    def test_known_zero_and_actual_empty_destination_never_create_fake_journal(self):
        with tenant_context(self.f.a):
            _,_,epochs=self.books(source_value='0.00')
            hold=_reserve_valued_stock(self.f.owner.pk,branch_id=self.destination.pk,variant_id=self.f.variant.pk,quantity=4,
                operation_key=uuid.uuid4(),reason='Synthetic destination exhaustion')
            _issue_valued_stock(self.f.owner.pk,branch_id=self.destination.pk,reservation_id=hold.reservation_id,
                quantity=4,expected_version=hold.version,operation_key=uuid.uuid4(),reason='Synthetic known-zero destination')
            before=self.state();p=self.review(epochs)['snapshot']
            self.assertEqual((p['transferred_cost'],p['destination']['quantity_before'],p['destination']['value_after']),('0.00',0,'0.00'))
            self.assertEqual(before,self.state())

    def test_strict_inputs_canonical_snapshot_tampering_and_wrong_branch_epoch(self):
        with tenant_context(self.f.a):
            _,_,epochs=self.books();p=self.review(epochs)['snapshot'];before=self.state()
            for quantity in (True,1.0,'01',0,-1,3,None):
                with self.assertRaises(ValidationError):self.review(epochs,quantity=quantity)
            for change in [dict(quantity=True),dict(actor_id=str(uuid.uuid4())),dict(company_id=str(uuid.uuid4())),dict(transferred_cost='0.00'),dict(extra=True)]:
                bad=copy.deepcopy(p);bad.update(change)
                with self.assertRaises(ValidationError):self.review(epochs,expected_snapshot=bad)
            with self.assertRaises(ValidationError):self.review(epochs,destination_branch_id=self.f.branch.pk)
            with self.assertRaises(PermissionDenied):self.review(epochs,destination_epoch_id=epochs[0].pk)
            self.assertEqual(before,self.state())

    def test_both_branch_clerk_readiness_redaction_live_revocation_and_foreign_company(self):
        with tenant_context(self.f.a):
            _,_,epochs=self.books();actor=self.f.cashier.pk
            for branch in [self.f.branch.pk,self.destination.pk]:assign_role(self.f.owner.pk,user_id=actor,role_code='inventory_clerk',branch_id=branch)
            if not allowed(actor,'catalog.read'):assign_role(self.f.owner.pk,user_id=actor,role_code='catalog_reader')
            self.assertEqual(set(self.ready(actor)),{'source_branch_id','destination_branch_id','variant_id','quantity','can_transfer',
                'can_reverse','can_post','stock_effects','journal_effects','journal_policy_ready'})
            self.f.cashier.is_superuser=True;self.f.cashier.save(update_fields=['is_superuser'])
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):self.review(epochs,actor)
            self.assertFalse(any('inventory_cost' in q['sql'].lower() or 'catalog_variant' in q['sql'].lower() for q in queries))
            revoke_branch_access(self.f.owner.pk,user_id=actor,branch_id=self.destination.pk)
            with CaptureQueriesContext(connection) as queries,self.assertRaises(PermissionDenied):self.ready(actor)
            self.assertFalse(any('inventory_cost' in q['sql'].lower() or 'inventory_stock' in q['sql'].lower() for q in queries))
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):self.review(epochs)
            with self.assertRaises(PermissionDenied):self.ready()

    def test_real_reservation_and_catalog_versions_invalidate_snapshot_without_consuming_held(self):
        with tenant_context(self.f.a):
            _,_,epochs=self.books();old=self.review(epochs)['snapshot']
            _reserve_valued_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,quantity=1,
                operation_key=uuid.uuid4(),reason='Synthetic reserved source')
            with self.assertRaises(ValidationError):self.review(epochs,quantity=2)
            with self.assertRaises(ValidationError):self.review(epochs,expected_snapshot=old)
            p=self.review(epochs)['snapshot'];self.assertEqual(p['source']['reserved'],1)
            update_variant(self.f.owner.pk,variant_id=self.f.variant.pk,expected_version=self.f.variant.version,base_price='9999',active=True)
            with self.assertRaises(ValidationError):self.review(epochs,expected_snapshot=p)
            self.assertEqual(self.review(epochs)['snapshot']['transferred_cost'],'8.52')

    def test_unknown_destination_cannot_infer_zero_then_real_empty_admission_can_be_reviewed(self):
        from inventory.empty_coverage import review_empty_coverage
        from inventory.empty_admission import admit_empty_coverage
        with tenant_context(self.f.a):
            product=create_product(self.f.owner.pk,code_value='TRANSFER-UNKNOWN',name='Synthetic new item',kind='accessory')
            variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='TRANSFER-UNKNOWN',unit='piece',base_price='999',specifications={})
            receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=variant.pk,quantity=1,operation_key=uuid.uuid4(),reason='Synthetic origin')
            _,_,epochs=self.books();before=self.state()
            with self.assertRaises(ValidationError):self.review(epochs,variant_id=variant.pk)
            with self.assertRaises(ValidationError):self.ready(variant_id=variant.pk)
            self.assertEqual(before,self.state())
            snapshot=review_empty_coverage(self.f.owner.pk,branch_id=self.destination.pk,epoch_id=epochs[1].pk,variant_id=variant.pk)['snapshot']
            admit_empty_coverage(self.f.owner.pk,branch_id=self.destination.pk,epoch_id=epochs[1].pk,variant_id=variant.pk,snapshot=snapshot,
                operation_key=uuid.uuid4(),reason='Synthetic explicit empty coverage')
            before=self.state();p=self.review(epochs,variant_id=variant.pk)['snapshot']
            self.assertEqual((p['destination']['quantity_before'],p['destination']['value_after']),(0,'17.03'));self.assertEqual(before,self.state())

    def test_lot_existing_missing_destination_and_serial_identity_have_no_births_and_allow_expired_transfer(self):
        with tenant_context(self.f.a):
            cases=[]
            for index in [1,2]:
                product=create_product(self.f.owner.pk,code_value='TC-LOT-'+str(index),name='Synthetic lot transfer',kind='contact_lens')
                variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='TC-LOT-'+str(index),unit='box',base_price='999',specifications=CONTACT)
                expiry=timezone.localdate()+timedelta(days=1);lot='SYNTHETIC-TC-'+str(index)
                for branch,code,amount in [(self.f.branch.pk,lot,2),(self.destination.pk,lot if index==2 else lot+'-OTHER',3)]:
                    receive_stock(self.f.owner.pk,branch_id=branch,variant_id=variant.pk,quantity=amount,lot_code=code,expires_on=expiry,
                        operation_key=uuid.uuid4(),reason='Synthetic tracked transfer quantity')
                cases.append((variant,StockPosition.objects.get(branch=self.f.branch,variant=variant),index==2))
            product=create_product(self.f.owner.pk,code_value='TC-SERIAL',name='Synthetic serial',kind='device')
            serial=create_variant(self.f.owner.pk,product_id=product.pk,sku='TC-SERIAL',unit='piece',base_price='999',specifications={'specification':'Synthetic'})
            for branch,number in [(self.f.branch.pk,'SYNTHETIC-TC-1'),(self.destination.pk,'SYNTHETIC-TC-2')]:
                receive_stock(self.f.owner.pk,branch_id=branch,variant_id=serial.pk,quantity=1,serial=number,operation_key=uuid.uuid4(),reason='Synthetic serial quantity')
            _,_,epochs=self.books();before=self.state()
            for variant,position,present in cases:
                p=self.review(epochs,variant_id=variant.pk,position_id=position.pk)['snapshot']
                self.assertEqual(p['positions']['destination']['present'],present)
                self.assertEqual(p['positions']['destination_birth_required'],not present)
                self.assertEqual(p['transferred_cost'],'8.52')
            position=StockPosition.objects.get(branch=self.f.branch,variant=serial)
            p=self.review(epochs,variant_id=serial.pk,position_id=position.pk)['snapshot']
            self.assertEqual(p['positions']['move_identity_id'],str(position.pk));self.assertEqual(p['transferred_cost'],'17.03')
            self.assertEqual(before,self.state())
            from inventory.models import StockLot
            position=cases[0][1];old=position.lot.expires_on
            StockLot.objects.filter(pk=position.lot_id).update(expires_on=timezone.localdate()-timedelta(days=1))
            try:self.assertEqual(self.review(epochs,variant_id=cases[0][0].pk,position_id=position.pk)['snapshot']['transferred_cost'],'8.52')
            finally:StockLot.objects.filter(pk=position.lot_id).update(expires_on=old)
            with self.assertRaises(ValidationError):self.review(epochs,variant_id=serial.pk)
            with self.assertRaises(ValidationError):self.review(epochs,position_id=position.pk)

    def test_closed_period_and_retired_destination_fail_in_both_directions(self):
        with tenant_context(self.f.a):
            _,destination,epochs=self.books()
            change_period(self.f.owner.pk,period_id=self.f.period.pk,action='close',expected_version=1,operation_key=uuid.uuid4(),reason='Synthetic closed period')
            with self.assertRaises(ValidationError):self.review(epochs)
            change_period(self.f.owner.pk,period_id=self.f.period.pk,action='reopen',expected_version=2,operation_key=uuid.uuid4(),reason='Synthetic reopened period')
            reverse_opening(self.f.owner.pk,branch_id=self.destination.pk,opening_id=destination.pk,effective_on=timezone.localdate(),
                operation_key=uuid.uuid4(),reason='Synthetic retired destination')
            with self.assertRaises(PermissionDenied):self.review(epochs)
            with self.assertRaises(ValidationError):self.ready()
            with self.assertRaises(PermissionDenied):self.review(epochs,source_branch_id=self.destination.pk,destination_branch_id=self.f.branch.pk,
                source_epoch_id=epochs[1].pk,destination_epoch_id=epochs[0].pk)

    def test_stock_version_drift_fails_closed_without_revaluing_current_pool(self):
        with tenant_context(self.f.a):
            _,_,epochs=self.books();balance=StockBalance.objects.get(branch=self.destination,variant=self.f.variant)
            with connection.cursor() as c:
                c.execute('ALTER TABLE inventory_stockbalance DISABLE TRIGGER inventory_opening_balance_fence')
                c.execute('UPDATE inventory_stockbalance SET version=version+1 WHERE id=%s',[balance.pk])
            try:
                with self.assertRaises(ValidationError):self.review(epochs)
            finally:
                with connection.cursor() as c:
                    c.execute('UPDATE inventory_stockbalance SET version=version-1 WHERE id=%s',[balance.pk])
                    c.execute('ALTER TABLE inventory_stockbalance ENABLE TRIGGER inventory_opening_balance_fence')
            self.assertEqual(self.review(epochs)['snapshot']['transferred_cost'],'8.52')

    def test_select_only_sql_role_with_native_history_proof_and_access_fence_can_review(self):
        with tenant_context(self.f.a):
            _,_,epochs=self.books()
            _reserve_valued_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,quantity=1,
                operation_key=uuid.uuid4(),reason='Synthetic source held stock')
            before=self.state();role='qa_transfer_review_'+uuid.uuid4().hex[:10]
            with connection.cursor() as c:
                c.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                c.execute(sql.SQL('GRANT USAGE ON SCHEMA {},public TO {}').format(sql.Identifier(self.f.a.schema_name),sql.Identifier(role)))
                c.execute(sql.SQL('GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}').format(sql.Identifier(self.f.a.schema_name),sql.Identifier(role)))
                c.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
                c.execute(sql.SQL('GRANT UPDATE ON access_accesslock TO {}').format(sql.Identifier(role)))
                c.execute(sql.SQL('GRANT EXECUTE ON FUNCTION inventory_assert_reservation_history(uuid) TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as c:
                    c.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    self.assertEqual(self.review(epochs)['snapshot']['transferred_cost'],'8.52');self.ready()
                    with self.assertRaises(ProgrammingError),transaction.atomic():StockBalance.objects.filter(branch=self.destination).update(version=99)
                self.assertEqual(before,self.state())
                with connection.cursor() as c:c.execute(sql.SQL('REVOKE EXECUTE ON FUNCTION inventory_assert_reservation_history(uuid) FROM {}').format(sql.Identifier(role)))
                with transaction.atomic(),connection.cursor() as c:
                    c.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    with self.assertRaises(ValidationError):self.review(epochs)
            finally:
                with connection.cursor() as c:
                    c.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)));c.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_actual_old_unvalued_transfer_is_not_costed_and_generic_new_transfer_stays_fenced(self):
        with tenant_context(self.f.a):
            balance=StockBalance.objects.get(branch=self.f.branch,variant=self.f.variant)
            old=post_operation(self.f.owner.pk,source_balance_id=balance.pk,kind='transfer',quantity=1,expected_version=balance.version,
                destination_id=self.destination.pk,operation_key=uuid.uuid4(),reason='Synthetic unvalued history')
            _,_,epochs=self.books();before=self.state();p=self.review(epochs)['snapshot']
            self.assertEqual(p['transferred_cost'],'17.03');self.assertEqual(before,self.state())
            balance.refresh_from_db()
            with self.assertRaises(IntegrityError):post_operation(self.f.owner.pk,source_balance_id=balance.pk,kind='transfer',quantity=1,
                expected_version=balance.version,destination_id=self.destination.pk,operation_key=uuid.uuid4(),reason='Generic valued route closed')
            with self.assertRaises(IntegrityError):reverse_operation(self.f.owner.pk,operation_id=old.pk,operation_key=uuid.uuid4(),reason='Old cost unknown')
            self.assertEqual(before,self.state())
