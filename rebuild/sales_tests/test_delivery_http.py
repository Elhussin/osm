import uuid
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.test import TransactionTestCase,override_settings,Client
from django.test.utils import CaptureQueriesContext
from django_tenants.utils import tenant_context
from access.models import AuditEvent
from access.services import assign_role,create_member,revoke_branch_access
from finance.models import JournalEntry
from inventory.models import StockBalance,StockMovement
from inventory.receiving import receive_stock
from sales.models import SaleDelivery,SaleDeliveryLine,CashPayment
from sales.delivery_read import delivery_workspace
from workspace_tests.test_workspace import PASSWORD
from . import test_deliveries as fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SaleDeliveryHttpTests(TransactionTestCase):
    def setUp(self):
        self.core=fixtures.SaleDeliveryTests();self.core.client=self.client
        self.addCleanup(self.core.doCleanups);self.core.setUp()
        self.f=self.core.f;self.f.login('cashier')

    def tearDown(self):
        connection.set_schema_to_public();super().tearDown()

    @property
    def path(self):return f'/sales/invoices/{self.core.invoice.pk}/deliveries/'

    def values(self,**changes):
        return dict(quantity_1='1',reason='HIDDEN_DELIVERY_REASON',operation_key=str(uuid.uuid4()))|changes

    def multiple(self,quantity=2):
        receive_stock(self.f.owner.pk,branch_id=self.f.branch.pk,variant_id=self.f.variant.pk,quantity=quantity,
            operation_key=uuid.uuid4(),reason='Synthetic HTTP stock')
        self.core.source([self.core.row(quantity=quantity)])

    def counts(self):return (SaleDelivery.objects.count(),SaleDeliveryLine.objects.count(),StockMovement.objects.count(),JournalEntry.objects.count(),AuditEvent.objects.count())

    def test_unpaid_block_then_paid_delivery_server_selected_source_and_redacted_detail(self):
        response=self.f.get(self.path)
        self.assertContains(response,'يلزم السداد الكامل');self.assertNotContains(response,'data-sale-delivery>')
        self.assertEqual(self.f.post(self.path,self.values()).status_code,422)
        with tenant_context(self.f.a):
            self.assertFalse(SaleDelivery.objects.exists());self.core.pay()
        self.assertContains(self.f.get(f'/sales/invoices/{self.core.invoice.pk}/'),'تسليم الطلب وسجله')
        payload=self.values(invoice_id=str(uuid.uuid4()),actor_id=str(self.f.owner.pk),branch_id=str(self.f.other.pk),position=40,stock_event_id=str(uuid.uuid4()))
        response=self.f.post(self.path,payload);self.assertEqual(response.status_code,302)
        detail=self.f.get(response.url);self.assertContains(detail,'تسليم محفوظ')
        for hidden in ('HIDDEN_DELIVERY_REASON',payload['operation_key'],'Synthetic order customer','prescription','Synthetic receivable','تصحيح التسليم كاملًا'):
            self.assertNotContains(detail,hidden)
        with tenant_context(self.f.a):
            delivery=SaleDelivery.objects.get();self.assertEqual((delivery.invoice_id,delivery.created_by_id),(self.core.invoice.pk,self.f.cashier.pk))
            self.assertEqual(delivery.lines.get().position,1);self.assertEqual(StockBalance.objects.get().on_hand,1)

    def test_partial_full_replay_after_correction_and_refund_does_not_duplicate(self):
        with tenant_context(self.f.a):self.multiple();payment=self.core.pay()
        payload=self.values();first=self.f.post(self.path,payload);self.assertEqual(first.status_code,302)
        report=self.f.get(self.path).context['data'];self.assertEqual(report['rows'][0]['remaining'],1)
        self.assertEqual(self.f.post(self.path,self.values()).status_code,302)
        self.assertRedirects(self.f.post(self.path,payload),first.url,fetch_redirect_response=False)
        with tenant_context(self.f.a):
            delivery=SaleDelivery.objects.get(operation_key=payload['operation_key']);self.core.reverse(delivery)
            self.core.c.manager();self.core.c.refund(payment)
            before=self.counts()
        response=self.f.get(self.path);row=response.context['data']['rows'][0]
        self.assertEqual((row['delivered'],row['corrected'],row['active'],row['remaining']),(2,1,1,0))
        self.assertRedirects(self.f.post(self.path,payload),first.url,fetch_redirect_response=False)
        self.assertEqual(self.f.post(self.path,payload|{'reason':'Different intent'}).status_code,422)
        with tenant_context(self.f.a):self.assertEqual(self.counts(),before)

    def test_strict_invalid_zero_fractional_overremaining_and_unknown_fields(self):
        with tenant_context(self.f.a):self.core.pay();before=self.counts()
        for value in ('','0','-1','1.0','1.5','01','+1','2'):
            data=self.values(quantity_1=value)
            response=self.f.post(self.path,data);self.assertEqual(response.status_code,422,value)
            self.assertContains(response,data['operation_key'],status_code=422)
        self.assertEqual(self.f.post(self.path,self.values(quantity_1='',quantity_40='1')).status_code,422)
        with tenant_context(self.f.a):self.assertEqual(self.counts(),before)

    def test_correction_permission_confirmation_replay_and_source_history(self):
        with tenant_context(self.f.a):self.core.pay();delivery=self.core.deliver()
        path=f'/sales/deliveries/{delivery.pk}/correct/'
        self.assertEqual(self.f.get(path).status_code,403)
        self.f.login('owner');self.assertContains(self.f.get(path),'دون رد مالي')
        values=dict(reason='HIDDEN_CORRECTION_REASON',operation_key=str(uuid.uuid4()))
        self.assertEqual(self.f.post(path,values).status_code,422)
        values['confirmed']='on';response=self.f.post(path,values);self.assertEqual(response.status_code,302)
        self.assertRedirects(self.f.post(path,values),response.url,fetch_redirect_response=False)
        self.assertContains(self.f.get(response.url),'تصحيح لوجستي محفوظ')
        self.assertNotContains(self.f.get(response.url),'HIDDEN_CORRECTION_REASON')
        self.assertContains(self.f.get(f'/sales/deliveries/{delivery.pk}/'),'عرض التصحيح المحفوظ')
        self.assertNotContains(self.f.get(path),'data-sale-delivery-correct')
        self.assertEqual(self.f.get(response.url+'correct/').status_code,403)
        with tenant_context(self.f.a):
            self.assertEqual(SaleDelivery.objects.count(),2);self.assertEqual(StockBalance.objects.get().on_hand,2)

    def test_readonly_role_no_forms_and_get_only_detail_has_no_writes(self):
        with tenant_context(self.f.a):
            self.core.pay();delivery=self.core.deliver()
            reader=create_member(self.f.owner.pk,username='delivery-reader',password=PASSWORD)
            assign_role(self.f.owner.pk,user_id=reader.pk,role_code='accountant')
            from access.services import grant_branch_access
            grant_branch_access(self.f.owner.pk,user_id=reader.pk,branch_id=self.f.branch.pk)
        self.f.login('delivery-reader')
        response=self.f.get(self.path);self.assertContains(response,'صلاحية العرض فقط');self.assertIsNone(response.context['form'])
        self.assertEqual(self.f.post(self.path,self.values()).status_code,403)
        detail=f'/sales/deliveries/{delivery.pk}/'
        with tenant_context(self.f.a):before=self.counts()
        self.assertEqual(self.f.get(detail).status_code,200);self.assertEqual(self.f.post(detail,{}).status_code,405)
        self.assertNotContains(self.f.get(detail),'تصحيح التسليم كاملًا')
        with tenant_context(self.f.a):self.assertEqual(self.counts(),before)

    def test_withdrawal_superuser_tenant_unknown_denied_before_aggregate(self):
        with tenant_context(self.f.a):self.core.pay();delivery=self.core.deliver()
        self.assertEqual(self.f.get(self.path).status_code,200)
        with tenant_context(self.f.a):
            self.f.cashier.is_superuser=True;self.f.cashier.save(update_fields=['is_superuser'])
            revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
        with CaptureQueriesContext(connection) as queries:response=self.f.get(self.path)
        self.assertEqual(response.status_code,403)
        self.assertFalse(any('sales_saledelivery' in q['sql'].lower() or 'sales_cashpayment' in q['sql'].lower() for q in queries))
        self.assertEqual(self.f.post(self.path,self.values()).status_code,403)
        self.assertEqual(self.f.get(f'/sales/deliveries/{delivery.pk}/').status_code,403)
        self.f.login('owner')
        self.assertEqual(self.f.get(f'/sales/deliveries/{uuid.uuid4()}/').status_code,403)
        self.assertEqual(self.f.get(f'/sales/invoices/{uuid.uuid4()}/deliveries/').status_code,403)
        self.assertEqual(self.f.client.get(self.path,HTTP_HOST='b.r05.test').status_code,403)

    def test_scoped_bounded_history_and_plain_independent_pagination(self):
        with tenant_context(self.f.a):
            old=self.core.invoice;self.core.pay();self.core.deliver()
            self.multiple(21);self.core.pay()
            for _ in range(21):self.core.deliver()
            before=self.counts()
        response=self.f.get(self.path);history=response.context['data']['history']
        self.assertEqual((history.paginator.count,len(history)),(21,20))
        self.assertNotContains(response,str(old.pk));self.assertContains(response,'صفحات سجل التسليم')
        response=self.f.get(self.path,{'page':'2'});self.assertEqual(len(response.context['data']['history']),1)
        self.assertNotContains(response,'hx-target="#listing"')
        with tenant_context(self.f.a):
            report=delivery_workspace(self.f.cashier.pk,invoice_id=self.core.invoice.pk,page=2)
            with CaptureQueriesContext(connection) as queries:list(report['history']);str(report['rows'])
            self.assertEqual(len(queries),0);self.assertEqual(self.counts(),before)

    def test_authenticated_csrf_denial_then_positive_delivery_and_correction(self):
        with tenant_context(self.f.a):self.core.pay()
        self.f.login('owner')
        csrf=Client(enforce_csrf_checks=True);csrf.cookies=self.f.client.cookies.copy()
        response=csrf.get(self.path,HTTP_HOST='a.r05.test')
        values=self.values(operation_key=str(response.context['form'].initial['operation_key']))
        self.assertEqual(csrf.post(self.path,values,HTTP_HOST='a.r05.test').status_code,403)
        values['csrfmiddlewaretoken']=csrf.cookies['csrftoken'].value
        response=csrf.post(self.path,values,HTTP_HOST='a.r05.test');self.assertEqual(response.status_code,302)
        path=response.url+'correct/';response=csrf.get(path,HTTP_HOST='a.r05.test')
        values=dict(reason='Synthetic CSRF correction',confirmed='on',operation_key=str(response.context['form'].initial['operation_key']))
        self.assertEqual(csrf.post(path,values,HTTP_HOST='a.r05.test').status_code,403)
        values['csrfmiddlewaretoken']=csrf.cookies['csrftoken'].value
        self.assertEqual(csrf.post(path,values,HTTP_HOST='a.r05.test').status_code,302)

    def test_mixed_service_and_stock_projection_hides_clinical_and_audit_values(self):
        from catalog.services import create_product,create_variant
        with tenant_context(self.f.a):
            product=create_product(self.f.owner.pk,code_value='HTTP-SERVICE',name='Synthetic delivery service',kind='service')
            variant=create_variant(self.f.owner.pk,product_id=product.pk,sku='HTTP-SERVICE',unit='service',base_price='100',specifications={'description':'Synthetic fitting'})
            self.f.revision(variant_id=variant.pk)
            self.core.source([self.core.row(),self.core.row(variant.sku)]);self.core.pay()
        response=self.f.post(self.path,self.values(quantity_2='1'));self.assertEqual(response.status_code,302)
        detail=self.f.get(response.url);self.assertContains(detail,'خدمة أو تصنيع دون رصيد مخزني')
        self.assertEqual(len(detail.context['document']['lines']),2)
        with tenant_context(self.f.a):self.assertEqual(SaleDeliveryLine.objects.filter(stock_event__isnull=False).count(),1)

    def test_reversed_invoice_block_and_recovery_after_correction(self):
        with tenant_context(self.f.a):
            payment=self.core.pay();payload=self.values()
        response=self.f.post(self.path,payload);self.assertEqual(response.status_code,302)
        with tenant_context(self.f.a):
            delivery=SaleDelivery.objects.get();self.core.reverse(delivery);self.core.c.manager();self.core.c.refund(payment)
            self.f.reverse_core(self.core.invoice)
        self.assertContains(self.f.get(self.path),'المستند معكوس محاسبيًا')
        self.assertEqual(self.f.post(self.path,self.values()).status_code,422)
        self.assertRedirects(self.f.post(self.path,payload),response.url,fetch_redirect_response=False)
