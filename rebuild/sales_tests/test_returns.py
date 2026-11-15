import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from psycopg import sql
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,connections,transaction,IntegrityError,ProgrammingError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase,override_settings
from django_tenants.utils import tenant_context
from access.models import AuditEvent
from access.services import revoke_branch_access
from directory.db_roles import grant_tenant_runtime
from finance.models import JournalEntry,JournalCounter
from finance.journals import reverse_journal
from inventory.models import StockBalance,StockMovement
from inventory.receiving import receive_stock
from sales.models import SaleReturn,SaleReturnLine
from sales.returns import post_sale_return,reverse_sale_return
from sales.shifts import expected_cash,open_shift
from sales.reconciliation import shift_reconciliation
from . import test_deliveries as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SaleReturnTests(TransactionTestCase):
    def setUp(self):
        self.core=fixtures.SaleDeliveryTests();self.core.client=self.client
        self.addCleanup(self.core.doCleanups);self.core.setUp();self.f=self.core.f
        with tenant_context(self.f.a):
            self.payment=self.core.pay();self.delivery=self.core.deliver();self.core.c.manager()

    def tearDown(self):connection.set_schema_to_public();super().tearDown()

    def post(self,actor=None,**changes):
        return post_sale_return(actor or self.f.cashier.pk,**(dict(delivery_id=self.delivery.pk,shift_id=self.f.shift.pk,
            lines=[dict(position=1,quantity=1)],operation_key=uuid.uuid4(),reason='Synthetic combined return')|changes))

    def reverse(self,source,**changes):
        return reverse_sale_return(self.f.cashier.pk,**(dict(return_id=source.pk,shift_id=self.f.shift.pk,
            operation_key=uuid.uuid4(),reason='Synthetic return correction')|changes))

    def counts(self):return (SaleReturn.objects.count(),SaleReturnLine.objects.count(),StockMovement.objects.count(),JournalEntry.objects.count(),AuditEvent.objects.count(),JournalCounter.objects.get().next_number)

    def test_combined_return_and_full_correction_preserve_originals_and_match_cash(self):
        with tenant_context(self.f.a):
            original=self.payment.posted_entry.pk
            document=self.post();self.assertTrue(document.sealed)
            self.assertEqual((document.net,document.vat,document.credit),(100,15,115))
            self.assertEqual((StockBalance.objects.get().on_hand,StockBalance.objects.get().reserved,expected_cash(self.f.shift)),(2,0,100))
            self.assertEqual(document.posted_entry.sale_return_id,document.pk)
            report=shift_reconciliation(self.f.owner.pk,shift_id=self.f.shift.pk)
            self.assertTrue(report['ledger']['matched']);self.assertEqual((report['received'],report['returned'],report['expected']),(115,115,100))
            correction=self.reverse(document)
            self.assertEqual((StockBalance.objects.get().on_hand,expected_cash(self.f.shift)),(1,215))
            self.assertTrue(shift_reconciliation(self.f.owner.pk,shift_id=self.f.shift.pk)['ledger']['matched'])
            self.assertEqual(self.payment.posted_entry.pk,original);self.assertEqual(self.delivery.lines.get().stock_event.quantity,1)
            self.assertEqual(correction.reverses_id,document.pk)

    def test_partial_multiple_returns_lifo_and_replay_keep_prefix_totals(self):
        with tenant_context(self.f.a):
            receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,quantity=3,operation_key=uuid.uuid4(),reason='Synthetic return stock')
            self.core.source([self.core.row(quantity=3)]);self.core.pay();self.delivery=self.core.deliver(lines=[dict(position=1,quantity=3)])
            key=uuid.uuid4();first=self.post(operation_key=key);second=self.post();third=self.post()
            self.assertEqual(sum(r.credit for r in (first,second,third)),self.core.invoice.payable)
            self.assertEqual(self.post(operation_key=key).pk,first.pk)
            with self.assertRaises(ValidationError):self.post()
            with self.assertRaises(ValidationError):self.reverse(first)
            self.reverse(third);replacement=self.post();self.assertEqual(replacement.credit,third.credit)
            with self.assertRaises(ValidationError):self.post(operation_key=key,reason='Different')

    def test_source_payment_delivery_invoice_and_generic_journal_reversal_fenced(self):
        with tenant_context(self.f.a):
            document=self.post()
            for call in (lambda:self.core.c.refund(self.payment),lambda:self.core.reverse(self.delivery),
                         lambda:self.f.reverse_core(self.core.invoice),lambda:reverse_journal(self.f.owner.pk,entry_id=document.posted_entry.pk,
                         entry_date=document.day,operation_key=uuid.uuid4(),reason='Denied manual reversal')):
                with self.assertRaises(ValidationError):call()
            self.reverse(document);self.core.reverse(self.delivery);self.core.c.refund(self.payment)

    def test_replay_after_closed_shift_and_permissions_rechecked(self):
        with tenant_context(self.f.a):
            key=uuid.uuid4();document=self.post(operation_key=key)
            self.core.c.shift_action('submit_count','100')
            self.assertEqual(self.post(operation_key=key).pk,document.pk)
            revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
            self.f.cashier.is_superuser=True;self.f.cashier.save(update_fields=['is_superuser'])
            with self.assertRaises(PermissionDenied):self.post(operation_key=key)
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):self.post()
            with self.assertRaises(PermissionDenied):self.reverse(document)

    def test_closed_shift_wrong_custody_and_cash_floor_fail_without_writes(self):
        with tenant_context(self.f.a):
            before=self.counts()
            with self.assertRaises(ValidationError):self.post(actor=self.f.owner.pk)
            self.core.c.shift_action('submit_count','215')
            new=open_shift(self.f.cashier.pk,register_id=self.f.shift.register_id,opening_cash='10',operation_key=uuid.uuid4(),reason='Synthetic low cash').shift
            with self.assertRaises(ValidationError):self.post(shift_id=new.pk)
            self.assertEqual(SaleReturn.objects.count(),0)
            self.assertEqual(before[2:4],self.counts()[2:4])

    def test_audit_failure_rolls_back_document_stock_cash_entry_and_counter(self):
        with tenant_context(self.f.a):
            before=self.counts()
            with patch('sales.returns.audit',side_effect=RuntimeError('Synthetic failure')):
                with self.assertRaises(RuntimeError):self.post()
            self.assertEqual(self.counts(),before)
            self.assertEqual((StockBalance.objects.get().on_hand,expected_cash(self.f.shift)),(1,215))
            document=self.post();before=self.counts()
            with patch('inventory.sale_returns.StockMovement.objects.create',side_effect=RuntimeError('Synthetic movement failure')):
                with self.assertRaises(RuntimeError):self.reverse(document)
            self.assertEqual(self.counts(),before)

    def test_correction_cannot_withdraw_stock_consumed_after_return(self):
        with tenant_context(self.f.a):
            document=self.post()
            from inventory.reservations import reserve_stock
            reserve_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,quantity=2,operation_key=uuid.uuid4(),reason='Synthetic held returned stock')
            with self.assertRaises(ValidationError):self.reverse(document)
            self.assertEqual(SaleReturn.objects.count(),1)

    def concurrent(self,calls):
        barrier=Barrier(2)
        def run(call):
            connections.close_all()
            try:
                with tenant_context(self.f.a):
                    barrier.wait(timeout=15)
                    try:return call().pk
                    except ValidationError:return None
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:return list(pool.map(run,calls))

    def test_concurrent_returns_and_corrections_never_double_refund(self):
        result=self.concurrent([lambda:self.post(),lambda:self.post()])
        self.assertEqual(sum(r is not None for r in result),1)
        with tenant_context(self.f.a):document=SaleReturn.objects.get()
        result=self.concurrent([lambda:self.reverse(document),lambda:self.reverse(document)])
        self.assertEqual(sum(r is not None for r in result),1)
        with tenant_context(self.f.a):self.assertEqual(expected_cash(self.f.shift),215)

    def test_sql_orphan_immutable_late_lines_wrong_values_and_source(self):
        with tenant_context(self.f.a):
            kwargs=dict(invoice=self.core.invoice,delivery=self.delivery,shift=self.f.shift,sequence=1,day=self.payment.received_on,
                net=100,vat=15,rounding=0,credit=115,operation_key=uuid.uuid4(),payload_digest='a'*64,reason='Synthetic orphan',created_by=self.f.cashier)
            with self.assertRaises(IntegrityError),transaction.atomic():
                SaleReturn.objects.create(**kwargs)
                with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
            document=self.post()
            for call in (lambda:SaleReturn.objects.filter(pk=document.pk).update(reason='Changed'),
                lambda:SaleReturnLine.objects.filter(document=document).update(credit=115),
                lambda:StockMovement.objects.filter(sale_return_line__document=document).update(delta=1),
                lambda:SaleReturnLine.objects.create(document=document,delivery_line=self.delivery.lines.get(),quantity=1,net=100,vat=15,rounding=0,credit=115)):
                with self.assertRaises(IntegrityError),transaction.atomic():call()

    def test_restricted_runtime_and_additive_migration_preserve_history(self):
        with tenant_context(self.f.a):
            before=(self.payment.pk,self.delivery.pk,StockBalance.objects.get().on_hand)
            executor=MigrationExecutor(connection);executor.migrate([('sales','0036_delivery_guards')])
            executor=MigrationExecutor(connection);executor.migrate(executor.loader.graph.leaf_nodes())
            self.assertEqual(before,(self.payment.pk,self.delivery.pk,StockBalance.objects.get().on_hand))
            role='return_test_'+uuid.uuid4().hex[:14]
            with connection.cursor() as cursor:
                cursor.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
                grant_tenant_runtime(cursor,self.f.a.schema_name,role)
                cursor.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)))
                cursor.execute(sql.SQL('GRANT SELECT ON public.directory_company TO {}').format(sql.Identifier(role)))
            try:
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                    document=self.post();self.reverse(document)
                for table in ('sales_salereturn','sales_salereturnline'):
                    with self.assertRaises(ProgrammingError),transaction.atomic(),connection.cursor() as cursor:
                        cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                        cursor.execute('UPDATE '+table+' SET id=id WHERE false')
            finally:
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)));cursor.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('public.sales_salereturn')");self.assertIsNone(cursor.fetchone()[0])

    def test_zero_stock_return_and_nonstock_paid_return_have_exact_effects(self):
        from catalog.services import create_product,create_variant
        with tenant_context(self.f.a):
            product=create_product(self.f.owner.pk,code_value='RET-SERVICE',name='Synthetic return service',kind='service')
            service=create_variant(self.f.owner.pk,product_id=product.pk,sku='RET-SERVICE',unit='service',base_price='100',specifications={'description':'Synthetic fitting'})
            self.f.revision(variant_id=service.pk)
            self.core.source([self.core.row()|{'unit_amount':'0'},self.core.row(service.sku)])
            self.core.pay();self.delivery=self.core.deliver(lines=[dict(position=1,quantity=1),dict(position=2,quantity=1)])
            entries=JournalEntry.objects.count();cash=expected_cash(self.f.shift)
            zero=self.post();self.assertEqual(zero.credit,0);self.assertIsNone(getattr(zero,'posted_entry',None))
            self.assertEqual((JournalEntry.objects.count(),expected_cash(self.f.shift)),(entries,cash))
            movements=StockMovement.objects.count();paid=self.post(lines=[dict(position=2,quantity=1)])
            self.assertEqual(paid.credit,115);self.assertEqual(StockMovement.objects.count(),movements)
            self.reverse(paid);self.reverse(zero)

    def test_paid_line_values_preserved_with_positive_and_negative_document_rounding(self):
        with tenant_context(self.f.a):
            for unit,rounding in (('0.02','-0.01'),('0.04','0.01')):
                receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,quantity=2,operation_key=uuid.uuid4(),reason='Synthetic rounding stock')
                self.core.source([self.core.row()|{'unit_amount':unit}]*2);self.core.pay()
                self.delivery=self.core.deliver(lines=[dict(position=1,quantity=1),dict(position=2,quantity=1)])
                self.assertEqual(str(self.core.invoice.payable_rounding),rounding)
                a=self.post();b=self.post(lines=[dict(position=2,quantity=1)])
                self.assertEqual((str(a.credit),str(b.credit)),(unit,unit))
                self.assertEqual(a.credit+b.credit,self.core.invoice.payable)
                self.assertEqual(a.rounding+b.rounding,self.core.invoice.payable_rounding)
                self.reverse(b);self.reverse(a)

    def test_tracked_lot_and_serial_restored_exactly_and_expired_stock_denied(self):
        from datetime import timedelta
        from django.utils import timezone
        from catalog.services import create_product,create_variant
        from catalog_tests.test_catalog import CONTACT
        from inventory.models import StockLot
        with tenant_context(self.f.a):
            for kind,specs in (('contact_lens',CONTACT),('device',{'specification':'RET-1'})):
                product=create_product(self.f.owner.pk,code_value='RET-'+kind,name='Synthetic tracked return',kind=kind)
                variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='RET-'+kind,unit='box' if kind=='contact_lens' else 'piece',base_price='100',specifications=specs)
                self.f.revision(variant_id=variant.pk)
                tracking=dict(lot_code='RET-LOT',expires_on=timezone.localdate()+timedelta(days=1)) if kind=='contact_lens' else dict(serial='RET-SERIAL')
                receipt=receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=variant.pk,quantity=1,operation_key=uuid.uuid4(),reason='Synthetic return tracking',**tracking)
                position=receipt.movements.get().position
                self.core.source([self.core.row(variant.sku)],[str(position.pk)]);self.core.pay();self.delivery=self.core.deliver()
                if position.lot_id:
                    StockLot.objects.filter(pk=position.lot_id).update(expires_on=timezone.localdate()-timedelta(days=1))
                    with self.assertRaises(ValidationError):self.post()
                    StockLot.objects.filter(pk=position.lot_id).update(expires_on=tracking['expires_on'])
                document=self.post();self.assertEqual(document.lines.get().movement.position_id,position.pk)
                position.refresh_from_db();self.assertEqual(position.on_hand,1)
                self.reverse(document);position.refresh_from_db();self.assertEqual(position.on_hand,0)

    def test_closed_period_and_refunded_original_payment_denied(self):
        from finance.setup_services import change_period
        with tenant_context(self.f.a):
            self.core.c.refund(self.payment)
            with self.assertRaises(ValidationError):self.post()
            self.core.pay()
            change_period(self.f.owner.pk,period_id=self.f.period.pk,action='close',expected_version=self.f.period.version,operation_key=uuid.uuid4(),reason='Synthetic return period closed')
            with self.assertRaises(ValidationError):self.post()
            self.assertEqual(SaleReturn.objects.count(),0)

    def test_return_and_correction_in_new_shifts_preserve_old_count(self):
        with tenant_context(self.f.a):
            original=self.f.shift;self.core.c.shift_action('submit_count','215')
            refund_shift=open_shift(self.f.cashier.pk,register_id=original.register_id,opening_cash='200',operation_key=uuid.uuid4(),reason='Synthetic refund shift').shift
            document=self.post(shift_id=refund_shift.pk)
            self.f.shift=refund_shift;self.core.c.shift_action('submit_count','85')
            correction_shift=open_shift(self.f.cashier.pk,register_id=original.register_id,opening_cash='10',operation_key=uuid.uuid4(),reason='Synthetic correction shift').shift
            self.reverse(document,shift_id=correction_shift.pk)
            for shift,value in ((original,215),(refund_shift,85),(correction_shift,125)):
                report=shift_reconciliation(self.f.owner.pk,shift_id=shift.pk)
                self.assertEqual(report['expected'],value);self.assertTrue(report['ledger']['matched'])
            original.refresh_from_db();self.assertEqual((original.expected_cash,original.counted_cash),(215,215))

    def test_sql_wrong_valuation_missing_stock_and_raw_source_fence(self):
        from inventory.sale_returns import post_return_line
        from sales.models import SaleDelivery
        with tenant_context(self.f.a):
            common=dict(invoice=self.core.invoice,delivery=self.delivery,shift=self.f.shift,sequence=1,day=self.payment.received_on,
                operation_key=uuid.uuid4(),payload_digest='a'*64,reason='Synthetic SQL source',created_by=self.f.cashier)
            with self.assertRaisesMessage(IntegrityError,'Return value differs'),transaction.atomic():
                fake=SaleReturn.objects.create(**common,net=99,vat=15,rounding=0,credit=114)
                line=SaleReturnLine.objects.create(document=fake,delivery_line=self.delivery.lines.get(),quantity=1,net=99,vat=15,rounding=0,credit=114)
                post_return_line(line)
                with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
            with self.assertRaisesMessage(IntegrityError,'Return stock movement missing'),transaction.atomic():
                fake=SaleReturn.objects.create(**common,net=100,vat=15,rounding=0,credit=115)
                SaleReturnLine.objects.create(document=fake,delivery_line=self.delivery.lines.get(),quantity=1,net=100,vat=15,rounding=0,credit=115)
                with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
            self.post()
            with self.assertRaisesMessage(IntegrityError,'Active return prevents'),transaction.atomic():
                SaleDelivery.objects.create(invoice=self.core.invoice,reverses=self.delivery,operation_key=uuid.uuid4(),payload_digest='b'*64,reason='Synthetic raw duplicate',created_by=self.f.cashier)

    def test_concurrent_same_key_returns_one_result_and_review_reads_actual_prior(self):
        key=uuid.uuid4();result=self.concurrent([lambda:self.post(operation_key=key)]*2)
        self.assertIsNotNone(result[0]);self.assertEqual(result[0],result[1])
        from sales.return_review import review_return
        from sales.delivery_read import delivery_detail,delivery_workspace
        with tenant_context(self.f.a):
            review=review_return(self.f.cashier.pk,delivery_id=self.delivery.pk)
            self.assertEqual(review['rows'][0]['delivered'],0)
            with self.assertRaises(ValidationError):review_return(self.f.cashier.pk,delivery_id=self.delivery.pk,selections=[dict(position=1,quantity=1)])
            detail=delivery_detail(self.f.cashier.pk,delivery_id=self.delivery.pk)
            self.assertFalse(detail['document']['can_correct']);self.assertTrue(detail['document']['can_return'])
            self.assertEqual(delivery_workspace(self.f.cashier.pk,invoice_id=self.core.invoice.pk)['rows'][0]['returned'],1)

    def test_mixed_register_payments_are_denied_without_partial_effect(self):
        from finance.setup_services import create_account
        from sales.registers import create_register
        with tenant_context(self.f.a):
            self.core.c.refund(self.payment)
            self.core.c.collect(value='50')
            account=create_account(self.f.owner.pk,code='1198',name='Synthetic alternate cash',kind='asset',normal_side='debit',is_group=False,
                operation_key=uuid.uuid4(),reason='Synthetic alternate register').account
            register=create_register(self.f.owner.pk,branch_id=self.f.branch.pk,code='RET-ALT',name='Synthetic alternate register',cash_account_code=account.code,
                operation_key=uuid.uuid4(),reason='Synthetic register').register
            shift=open_shift(self.f.cashier.pk,register_id=register.pk,opening_cash='200',operation_key=uuid.uuid4(),reason='Synthetic alternate shift').shift
            self.core.c.collect(value='65',shift_id=shift.pk)
            before=self.counts()
            for chosen in (self.f.shift,shift):
                with self.assertRaises(ValidationError):self.post(shift_id=chosen.pk)
            self.assertEqual(self.counts(),before)

    def test_correction_replay_after_closed_shift_and_child_journal_key_conflict(self):
        with tenant_context(self.f.a):
            key=uuid.uuid4()
            # Real manual journal operation preclaims the deterministic child key.
            self.f.manual_draft(operation_key=uuid.uuid5(key,'sale-return-journal'))
            with self.assertRaises(ValidationError):self.post(operation_key=key)
            self.assertEqual(SaleReturn.objects.count(),0)
            document=self.post();correction_key=uuid.uuid4()
            correction=self.reverse(document,operation_key=correction_key)
            self.core.c.shift_action('submit_count','215')
            before=self.counts()
            self.assertEqual(self.reverse(document,operation_key=correction_key).pk,correction.pk)
            with self.assertRaises(ValidationError):self.reverse(document,operation_key=correction_key,reason='Changed correction')
            self.assertEqual(self.counts(),before)
