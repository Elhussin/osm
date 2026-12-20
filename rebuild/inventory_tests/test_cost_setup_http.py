import uuid
from datetime import timedelta
from django.db import connection
from django.test import TransactionTestCase,override_settings,Client
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.services import assign_role,revoke_branch_access,transfer_ownership
from finance.setup_services import change_period,change_account
from inventory.models import CostSetupRevision
from . import test_cost_setup as fixtures
from workspace_tests import test_workspace as workspace_fixtures


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CostSetupHttpTests(TransactionTestCase):
    def setUp(self):
        self.core=fixtures.CostSetupTests();self.core.client=self.client
        self.addCleanup(self.core.doCleanups);self.core.setUp();self.f=self.core.f
        self.f.login()
        self.path=f'/inventory/cost-setup/{self.f.branch.pk}/'
    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def setup_values(self,**changes):
        return dict(action='configure',**{'setup-effective_on':timezone.localdate().isoformat(),
            'setup-expected_version':'0','setup-operation_key':str(uuid.uuid4()),'setup-reason':'HIDDEN_HTTP_COST_REASON'},
            **{'setup-'+role:code for role,code in self.core.codes.items()})|changes
    def block_values(self,version):
        return dict(action='block',**{'block-effective_on':timezone.localdate().isoformat(),
            'block-expected_version':str(version),'block-operation_key':str(uuid.uuid4()),'block-reason':'HIDDEN_HTTP_BLOCK_REASON'})

    def test_index_scoped_save_normalization_forged_authority_ignored_and_no_posting(self):
        with tenant_context(self.f.a):before=self.core.counts()
        self.assertRedirects(self.f.get('/inventory/cost-setup/'),self.path,fetch_redirect_response=False)
        with tenant_context(self.f.a):
            session=self.f.client.session;session['selected_branch']=str(self.f.other.pk);session.save()
        self.assertRedirects(self.f.get('/inventory/cost-setup/'),f'/inventory/cost-setup/{self.f.other.pk}/',fetch_redirect_response=False)
        self.assertRedirects(self.f.get('/inventory/cost-setup/',{'branch':self.f.branch.pk}),self.path,fetch_redirect_response=False)
        response=self.f.get(self.path);self.assertContains(response,'لم يُحفظ إعداد بعد')
        with tenant_context(self.f.a):self.assertEqual(self.core.counts(),before)
        data=self.setup_values(**{'setup-inventory_asset':' 1300 ','setup-input_vat':'','branch_id':str(self.f.other.pk),
            'actor_id':str(self.f.cashier.pk),'state':'active','method':'fifo','can_post':'true','opening_value':'999999'})
        response=self.f.post(self.path,data);self.assertEqual(response.status_code,302)
        detail=self.f.get(response.url);self.assertContains(detail,'إعداد محفوظ؛ الافتتاح غير معتمد')
        self.assertContains(detail,'الفترة المحفوظة')
        self.assertNotContains(detail,'HIDDEN_HTTP_COST_REASON')
        with tenant_context(self.f.a):
            row=CostSetupRevision.objects.get()
            self.assertEqual((row.branch_id,row.created_by_id,row.method),(self.f.branch.pk,self.f.owner.pk,'moving_average'))
            self.assertEqual(row.snapshot['accounts']['inventory_asset']['code'],'1300')
            self.assertIsNone(row.snapshot['accounts']['input_vat'])
            self.assertEqual(self.core.counts()[2:],before[2:])
        self.assertFalse(detail.context['data']['can_post'] or detail.context['data']['can_value'])

    def test_invalid_fields_action_stale_intent_and_mismatch_do_not_write(self):
        for changes in ({'setup-cogs':''},{'setup-effective_on':'not-a-date'},{'setup-operation_key':str(uuid.UUID(int=0))},
                        {'setup-cogs':'1300'},{'action':'activate'}):
            self.assertEqual(self.f.post(self.path,self.setup_values(**changes)).status_code,422)
        values=self.setup_values();self.assertEqual(self.f.post(self.path,values).status_code,302)
        with tenant_context(self.f.a):self.core.block(1);before=self.core.counts()
        self.assertEqual(self.f.post(self.path,self.setup_values()).status_code,422)
        self.assertEqual(self.f.post(self.path,values|{'setup-reason':'Changed intent'}).status_code,422)
        with tenant_context(self.f.a):self.assertEqual(self.core.counts(),before)

    def test_closed_period_block_and_historical_replays_preserve_current_configuration(self):
        setup=self.setup_values();self.f.post(self.path,setup)
        with tenant_context(self.f.a):
            change_period(self.f.owner.pk,period_id=self.f.period.pk,action='close',expected_version=1,
                operation_key=uuid.uuid4(),reason='Synthetic HTTP close')
        block=self.block_values(1)|{'setup-inventory_asset':'MISSING'}
        self.assertEqual(self.f.post(self.path,block).status_code,302)
        self.assertContains(self.f.get(self.path),'الإعداد محظور')
        self.assertEqual(self.f.post(self.path,setup).status_code,302)
        self.assertEqual(self.f.get(self.path).context['data']['state'],'blocked')
        with tenant_context(self.f.a):
            change_period(self.f.owner.pk,period_id=self.f.period.pk,action='reopen',expected_version=2,
                operation_key=uuid.uuid4(),reason='Synthetic HTTP reopen')
            self.core.save(expected_version=2);before=self.core.counts()
        self.assertEqual(self.f.post(self.path,block).status_code,302)
        self.assertEqual(self.f.get(self.path).context['data']['state'],'configured_unposted')
        with tenant_context(self.f.a):self.assertEqual(self.core.counts(),before)

    def test_reader_admin_superuser_branch_and_tenant_denial_before_lookup(self):
        self.f.post(self.path,self.setup_values());self.f.login('cashier')
        with tenant_context(self.f.a):
            self.f.cashier.is_superuser=True;self.f.cashier.save(update_fields=['is_superuser'])
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='company_admin')
        with CaptureQueriesContext(connection) as queries:self.assertEqual(self.f.get(self.path).status_code,403)
        self.assertFalse(any('inventory_costsetuprevision' in q['sql'] for q in queries))
        with tenant_context(self.f.a):assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
        detail=self.f.get(self.path)
        self.assertContains(detail,'وضع القراءة فقط')
        self.assertNotContains(detail,'حفظ إعداد الحسابات')
        self.assertNotContains(detail,'cost-suggest-')
        self.assertNotContains(detail,self.f.other.name)
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(self.f.post(self.path,self.setup_values()).status_code,403)
        self.assertFalse(any('inventory_costsetuprevision' in q['sql'] for q in queries))
        for path in (f'/inventory/cost-setup/{self.f.other.pk}/',f'/inventory/cost-setup/{uuid.uuid4()}/',
                     '/inventory/cost-setup/?branch=bad','/inventory/cost-setup/?branch='+str(self.f.other.pk)):
            self.assertEqual(self.f.get(path).status_code,403)
        foreign=Client();foreign.cookies=self.f.client.cookies.copy()
        self.assertEqual(foreign.get(self.path,HTTP_HOST='b.r05.test').status_code,403)
        self.assertEqual(self.f.get(self.path).status_code,200)
        with tenant_context(self.f.a):revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.f.branch.pk)
        self.assertEqual(self.f.get(self.path).status_code,403)
        self.assertNotContains(self.f.get('/account/'),'إعداد حسابات التكلفة')

    def test_completed_intent_owner_withdrawal_and_new_actor_cannot_reuse_key(self):
        values=self.setup_values();self.assertEqual(self.f.post(self.path,values).status_code,302)
        with tenant_context(self.f.a):
            self.f.owner.is_superuser=True;self.f.owner.save(update_fields=['is_superuser'])
            transfer_ownership(self.f.owner.pk,new_owner_id=self.f.cashier.pk,password=workspace_fixtures.PASSWORD)
            before=self.core.counts()
        with CaptureQueriesContext(connection) as queries:self.assertEqual(self.f.post(self.path,values).status_code,403)
        self.assertFalse(any('inventory_costsetuprevision' in q['sql'] for q in queries))
        with tenant_context(self.f.a):self.assertEqual(self.core.counts(),before)
        self.f.login('cashier')
        with tenant_context(self.f.a):before=self.core.counts()  # login has its own legitimate audit event
        self.assertEqual(self.f.post(self.path,values).status_code,422)
        with tenant_context(self.f.a):self.assertEqual(self.core.counts(),before)

    def test_history_selected_branch_twenty_rows_redaction_and_materialized_no_writes(self):
        with tenant_context(self.f.a):
            first=self.core.save()
            for version in range(1,21):self.core.block(version)
            self.core.save(branch_id=self.f.other.pk);before=self.core.counts()
        response=self.f.get(self.path);history=response.context['data']['history']
        self.assertEqual((history.paginator.count,len(history)),(21,20))
        self.assertEqual(len(self.f.get(self.path,{'page':2}).context['data']['history']),1)
        self.assertContains(response,'صفحات تاريخ إعداد التكلفة')
        for hidden in ('HIDDEN_COST_SETUP_REASON',str(first.operation_key),first.payload_digest):
            self.assertNotContains(response,hidden)
        with CaptureQueriesContext(connection) as queries:list(history)
        self.assertEqual(len(queries),0)
        with tenant_context(self.f.a):self.assertEqual(self.core.counts(),before)

    def test_current_health_and_asof_query_cannot_activate_or_select_old_source(self):
        tomorrow=timezone.localdate()+timedelta(days=1)
        data=self.setup_values(**{'setup-effective_on':tomorrow.isoformat()})
        self.assertEqual(self.f.post(self.path,data).status_code,302)
        response=self.f.get(self.path,{'as_of':tomorrow.isoformat()})
        self.assertEqual(response.context['data']['state'],'scheduled')
        self.assertFalse(response.context['data']['can_value'])
        self.assertEqual(self.f.post(self.path,self.setup_values(**{'setup-expected_version':'1'})).status_code,302)
        with tenant_context(self.f.a):
            account=self.core.accounts['inventory_asset']
            change_account(self.f.owner.pk,account_id=account.pk,action='disable',expected_version=1,
                operation_key=uuid.uuid4(),reason='Synthetic HTTP account change')
        response=self.f.get(self.path)
        self.assertEqual(response.context['data']['state'],'needs_review')
        self.assertContains(response,'الإعداد يحتاج مراجعة')
        self.assertFalse(response.context['data']['can_post'])

    def test_csrf_positive_configure_and_block_and_http_methods(self):
        csrf=Client(enforce_csrf_checks=True);csrf.cookies=self.f.client.cookies.copy()
        csrf.get(self.path,HTTP_HOST='a.r05.test');values=self.setup_values()
        self.assertEqual(csrf.post(self.path,values,HTTP_HOST='a.r05.test').status_code,403)
        values['csrfmiddlewaretoken']=csrf.cookies['csrftoken'].value
        self.assertEqual(csrf.post(self.path,values,HTTP_HOST='a.r05.test').status_code,302)
        blocked=self.block_values(1)
        self.assertEqual(csrf.post(self.path,blocked,HTTP_HOST='a.r05.test').status_code,403)
        blocked['csrfmiddlewaretoken']=csrf.cookies['csrftoken'].value
        self.assertEqual(csrf.post(self.path,blocked,HTTP_HOST='a.r05.test').status_code,302)
        self.assertEqual(self.f.post('/inventory/cost-setup/',{}).status_code,405)
        self.assertEqual(self.f.client.delete(self.path,HTTP_HOST='a.r05.test').status_code,405)
        with tenant_context(self.f.a):self.assertEqual(CostSetupRevision.objects.count(),2)
