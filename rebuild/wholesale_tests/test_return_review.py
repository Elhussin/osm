import copy,uuid
from decimal import Decimal,localcontext
from contextlib import contextmanager
from django.test import SimpleTestCase,TransactionTestCase,override_settings
from django.db import connection,transaction
from django.core.exceptions import ValidationError,PermissionDenied
from django.urls import reverse
from django.utils import timezone
from django_tenants.utils import tenant_context
from psycopg import sql
from sales.amounts import calculate_document
from sales.tax_codes import treatment
from sales.billing_setup import revise_posting_profile
from catalog.services import update_variant
from access.services import create_member,assign_role,grant_branch_access,revoke_branch_access
from wholesale.return_amounts import review_values
from wholesale.return_review import review_return
from wholesale.collections import record_collection
from wholesale.invoices import credit_status
from .test_collections import configure_sources
from . import test_deliveries as fixtures


def source_quote():
    result=calculate_document([dict(quantity=2,price_basis='catalog_net',unit_amount='100',discount_kind='amount',discount_value='10',tax=treatment('S'))],document_discount_value='20')
    payload=copy.deepcopy(result)|dict(inputs=[dict(sku='SYNTHETIC',quantity=2,discount_kind='amount',discount_value='10')],sources=[dict(catalog=dict(unit_price='100'))],seller=dict(registration_status='registered'),document_discount_input=dict(kind='amount',value='20'))
    return payload,result['totals']


class ReturnAmountTests(SimpleTestCase):
    def test_exact_original_money_cost_prefixes_and_low_precision(self):
        payload,totals=source_quote()
        with localcontext() as context:
            context.prec=2
            first=review_values(payload,totals,line_position=1,delivery_quantity=2,delivery_cost='0.01',quantity=1,paid='160.00')
            second=review_values(payload,totals,line_position=1,delivery_quantity=2,delivery_cost='0.01',quantity=1,paid='160.00',prior_line_quantity=1,prior_delivery_quantity=1)
        self.assertEqual(first['amounts'],dict(position=1,quantity=1,net='86.95',vat='13.04',rounding='0.01',credit='100.00'))
        self.assertEqual(second['amounts']['rounding'],'-0.01');self.assertEqual((first['cost'],second['cost']),('0.01','0.00'))
        for key,source in (('net','net'),('vat','vat'),('credit','payable'),('rounding','payable_rounding')):
            self.assertEqual(Decimal(first['amounts'][key])+Decimal(second['amounts'][key]),Decimal(totals[source]))
        self.assertEqual((first['outstanding_after'],first['customer_credit_after']),('0.00','60.00'))
        self.assertEqual((second['outstanding_after'],second['customer_credit_after']),('0.00','160.00'))

    def test_rejects_invalid_quantity_paid_cost_and_corrupt_frozen_source(self):
        payload,totals=source_quote();base=dict(line_position=1,delivery_quantity=2,delivery_cost='0.00',quantity=1,paid='0.00')
        for bad in (dict(quantity=True),dict(quantity=1.0),dict(quantity=0),dict(quantity=3),dict(delivery_quantity=True),dict(delivery_cost=None),dict(paid='201.00'),dict(prior_line_quantity=0,prior_delivery_quantity=1)):
            with self.assertRaises(ValidationError):review_values(payload,totals,**(base|bad))
        corrupt=copy.deepcopy(payload);corrupt['rows'][0]['taxable_net']='1.00'
        with self.assertRaises(ValidationError):review_values(corrupt,totals,**base)
        with self.assertRaises(ValidationError):review_values(payload,totals|dict(net='1.00'),**base)
        self.assertEqual(review_values(payload,totals,**base)['cost'],'0.00')


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ReturnReviewTests(TransactionTestCase):
    def setUp(self):
        self.d=fixtures.DeliveryTests();self.d.client=self.client;self.addCleanup(self.d.doCleanups);self.d.setUp();self.f=self.d.f;self.t=self.d.t
        with tenant_context(self.f.a):self.delivery=self.d.send(quantity=2);configure_sources(self.f.owner.pk,self.f.branch.pk)
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def review(self,actor=None,**changes):return review_return(actor or self.f.owner.pk,**(dict(branch_id=self.f.branch.pk,customer_id=self.t.r.row.order.customer_id,delivery_id=self.delivery.pk,quantity=1)|changes))
    def paid(self,value):return record_collection(self.f.owner.pk,branch_id=self.f.branch.pk,customer_id=self.t.r.row.order.customer_id,invoice_id=self.d.invoice.pk,source_kind='bank',
        proposed_amount=value,expected_open='200.00',expected_source_version=1,reference='RETURN-REVIEW-PAID',reason='Synthetic real payment for return review',operation_key=uuid.uuid4())

    def test_original_partial_full_credit_frozen_prices_tax_mapping_and_no_changes(self):
        with tenant_context(self.f.a):
            before=self.d.state();unpaid=self.review()
            self.assertEqual(unpaid['values']['outstanding_after'],'100.00');self.assertEqual(unpaid['values']['customer_credit_after'],'0.00')
            self.assertEqual(unpaid['pool_after'],dict(quantity=4,value='40.00'));self.assertEqual(self.d.state(),before)
            self.paid('160.00');before=self.d.state();partial=self.review();full=self.review(quantity=2)
            self.assertEqual(partial['values']['customer_credit_after'],'60.00');self.assertEqual(full['values']['customer_credit_after'],'160.00')
            self.assertEqual(full['pool_after'],dict(quantity=5,value='50.00'))
            self.assertEqual(Decimal(credit_status(self.t.r.row.order.customer_id,timezone.localdate())['used']),40)
            self.assertEqual(self.d.state(),before)
            update_variant(self.f.owner.pk,variant_id=self.d.variant.pk,expected_version=1,base_price='999.00',active=False)
            self.t.r.c.t.tax(expected_version=1,state='blocked',category='')
            revise_posting_profile(self.f.owner.pk,**(self.t.mapping_values|dict(expected_version=1,state='blocked',receivable_code='',revenue_code='',vat_payable_code='',rounding_code='',operation_key=uuid.uuid4())))
            frozen=self.review();self.assertEqual(frozen['values'],partial['values']);self.assertEqual(frozen['financial_lines'],partial['financial_lines'])
            self.assertIn('CI-ROUND',{r['account_code'] for r in frozen['financial_lines']})
            for key in ('can_post','stock_effects','financial_effects'):self.assertFalse(frozen[key])
            for qty in (True,1.5,0,3,'01'):
                with self.assertRaises(ValidationError):self.review(quantity=qty)
            self.d.inverse(self.delivery)
            with self.assertRaises(ValidationError):self.review()

    @contextmanager
    def readonly_role(self):
        # Keep required invoker history functions but remove all write privileges/sequences.
        with self.t.r.c.t.t.role(),connection.cursor() as cursor:
            cursor.execute('SELECT current_user');name=cursor.fetchone()[0]
            schema=sql.Identifier(self.f.a.schema_name);role=sql.Identifier(name)
            cursor.execute('SET LOCAL ROLE NONE')
            cursor.execute(sql.SQL('REVOKE INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA {} FROM {}').format(schema,role))
            cursor.execute(sql.SQL('REVOKE ALL ON ALL SEQUENCES IN SCHEMA {} FROM {}').format(schema,role))
            cursor.execute(sql.SQL('GRANT UPDATE ON {}.access_accesslock TO {}').format(schema,role))
            cursor.execute(sql.SQL('SET LOCAL ROLE {}').format(role))
            cursor.execute('SELECT has_table_privilege(current_user,%s,%s)',[self.f.a.schema_name+'.finance_journalentry','INSERT'])
            self.assertFalse(cursor.fetchone()[0])
            yield

    def test_readonly_sql_current_permissions_http_scope_and_post_closed(self):
        with tenant_context(self.f.a):
            actor=create_member(self.f.owner.pk,username='return-reviewer',password='Synthetic-Return-2026!');assign_role(self.f.owner.pk,user_id=actor.pk,role_code='accountant');grant_branch_access(self.f.owner.pk,user_id=actor.pk,branch_id=self.f.branch.pk)
            with self.assertRaises(PermissionDenied):self.review(actor.pk)
            assign_role(self.f.owner.pk,user_id=actor.pk,role_code='catalog_reader');assign_role(self.f.owner.pk,user_id=actor.pk,role_code='inventory_clerk',branch_id=self.f.branch.pk)
            before=self.d.state()
            with self.readonly_role():result=self.review(actor.pk)
            self.assertEqual(result['values']['amounts']['credit'],'100.00');self.assertEqual(self.d.state(),before)
            self.assertNotIn('snapshot',result);self.assertNotIn('credit_limit',result)
            with self.assertRaises(PermissionDenied):self.review(self.f.cashier.pk)
            with self.assertRaises(PermissionDenied):self.review(branch_id=uuid.uuid4())
            revoke_branch_access(self.f.owner.pk,user_id=actor.pk,branch_id=self.f.branch.pk)
            with self.assertRaises(PermissionDenied):self.review(actor.pk)
        with tenant_context(self.f.b):
            with self.assertRaises(PermissionDenied):self.review()
        self.f.login();url=reverse('trade-return-review',args=[self.f.branch.pk,self.t.r.row.order.customer_id,self.delivery.pk])
        response=self.f.client.get(url,dict(quantity=1,paid='200',cost='999',prior_line_quantity=1,invoice_id=uuid.uuid4(),branch_id=uuid.uuid4()),HTTP_HOST='a.r05.test')
        self.assertEqual(response.status_code,200);self.assertContains(response,'100.00 SAR');self.assertContains(response,'مراجعة المبالغ قبل الاعتماد')
        self.assertEqual(self.f.client.post(url,dict(quantity=1),HTTP_HOST='a.r05.test').status_code,405)
        self.assertEqual(self.f.client.get(url+'?quantity=3',HTTP_HOST='a.r05.test').status_code,422)
