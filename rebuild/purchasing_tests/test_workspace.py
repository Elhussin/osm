import uuid,time,copy
from unittest.mock import patch
from django.core import signing
from django.db import connection
from django.test import TransactionTestCase,Client,override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.services import assign_role,revoke_branch_access,transfer_ownership
from suppliers.services import save_supplier
from inventory.receiving import receive_stock
from purchasing.models import PurchaseDraft,PurchaseRevision
from purchasing.views import SALT
from . import test_drafts as fixtures
from workspace_tests.test_workspace import PASSWORD


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PurchaseWorkspaceTests(TransactionTestCase):
    def setUp(self):
        self.core=fixtures.PurchaseDraftTests();self.core.client=self.client
        self.addCleanup(self.core.doCleanups);self.core.setUp();self.f=self.core.f
        self.f.login();self.client=self.f.client;self.branch=self.f.branch.pk

    def tearDown(self):connection.set_schema_to_public();super().tearDown()
    def url(self,name,draft=None,branch=None):return reverse(name,args=[branch or self.branch]+([draft] if draft else []))
    def get(self,name,draft=None,**params):return self.client.get(self.url(name,draft),params,HTTP_HOST='a.r05.test')
    def post(self,name,body,draft=None):return self.client.post(self.url(name,draft),body,HTTP_HOST='a.r05.test')
    def body(self,**changes):
        return dict(supplier_code=self.core.supplier.code,reference='HTTP-PUR-1',invoice_on=timezone.localdate().isoformat(),
            due_on=timezone.localdate().isoformat(),reason='HIDDEN_HTTP_PURCHASE_REASON',expected_version='0',operation_key=str(uuid.uuid4()),action='save',
            **{'lines-TOTAL_FORMS':'1','lines-INITIAL_FORMS':'1','lines-MIN_NUM_FORMS':'1','lines-MAX_NUM_FORMS':'40',
            'lines-0-sku':self.f.variant.sku,'lines-0-unit':self.f.variant.unit,'lines-0-quantity':'3','lines-0-unit_cost':'1.005',
            'lines-0-discount':'0.02','lines-0-tax_amount':'0.45','lines-0-vat_basis':'cost',
            'lines-0-tax_evidence':'Synthetic proposed evidence','lines-0-zero_reason':'','lines-0-lot_code':'',
            'lines-0-expires_on':'','lines-0-serial':''})|changes
    def create(self,body=None):
        response=self.post('purchase-new',body or self.body());self.assertEqual(response.status_code,302)
        with tenant_context(self.f.a):return PurchaseDraft.objects.filter(branch_id=self.branch).latest('created_at')

    def test_create_add_preserves_inputs_edit_archived_read_and_authority_not_from_body(self):
        with tenant_context(self.f.a):before=self.core.counts();effects=self.core.effects()
        self.assertEqual(self.get('purchase-new').status_code,200)
        body=self.body();added=self.post('purchase-new',body|{'action':'add'})
        self.assertEqual(added.status_code,200);self.assertEqual(len(added.context['lines']),2)
        self.assertEqual(str(added.context['form']['operation_key'].value()),body['operation_key'])
        self.assertEqual(added.context['lines'][0]['unit_cost'].value(),'1.005')
        with tenant_context(self.f.a):self.assertEqual(self.core.counts(),before)
        row=self.create(body|{'actor_id':str(self.f.cashier.pk),'branch_id':str(self.f.other.pk),'currency':'USD','state':'posted','total':'0.00'})
        with tenant_context(self.f.a):
            source=row.revisions.get();self.assertEqual(row.created_by_id,self.f.owner.pk);self.assertEqual(row.branch_id,self.branch)
            self.assertEqual(source.data['facts']['currency'],'SAR');self.assertEqual(source.data['rows'][0]['unit_cost'],'1.005000')
            self.assertEqual(source.data['totals']['payable'],'3.45');self.assertEqual(self.core.effects(),effects)
        edit=self.body(expected_version='1',reference='HTTP-PUR-2',supplier_code='FORGED-UNAVAILABLE')
        self.assertEqual(self.post('purchase-edit',edit,row.pk).status_code,302)
        old=self.get('purchase-detail',row.pk,version='1')
        self.assertEqual(old.context['data']['facts']['reference'],'HTTP-PUR-1');self.assertEqual(old.context['current_version'],2)
        self.assertIsNone(old.context['cancel_form']);self.assertIsNone(old.context['preview_form'])
        self.assertNotContains(old,'HIDDEN_HTTP_PURCHASE_REASON')

    def test_cancel_required_confirmation_replay_after_disable_and_changed_intent_rejected(self):
        body=self.body();row=self.create(body);cancel=dict(expected_version='1',operation_key=str(uuid.uuid4()),reason='Synthetic cancel')
        self.assertEqual(self.post('purchase-cancel',cancel,row.pk).status_code,422)
        cancel['confirmed']='on';self.assertEqual(self.post('purchase-cancel',cancel,row.pk).status_code,302)
        with tenant_context(self.f.a):
            supplier=self.core.supplier
            save_supplier(self.f.owner.pk,supplier_id=supplier.pk,expected_version=1,data=supplier.data|{'active':False},
                operation_key=uuid.uuid4(),reason='Synthetic disable after cancellation');before=self.core.counts()
        self.assertEqual(self.post('purchase-new',body).status_code,302)
        self.assertEqual(self.post('purchase-cancel',cancel,row.pk).status_code,302)
        self.assertEqual(self.post('purchase-new',body|{'reason':'Changed intent'}).status_code,422)
        self.assertEqual(self.post('purchase-edit',self.body(expected_version='0'),row.pk).status_code,422)
        self.assertEqual(self.get('purchase-cancel',row.pk).status_code,405)
        with tenant_context(self.f.a):self.assertEqual(self.core.counts(),before)
        page=self.get('purchase-detail',row.pk);self.assertContains(page,'المسودة ملغاة');self.assertIsNone(page.context['cancel_form'])

    def test_invalid_amount_tracking_management_action_and_required_fields_never_save(self):
        body=self.body()
        with tenant_context(self.f.a):before=self.core.counts()
        for changes in ({'lines-0-unit_cost':'1.0000001'},{'lines-0-unit_cost':'NaN'},{'lines-0-tax_amount':''},
            {'lines-0-sku':'UNKNOWN'},{'lines-0-unit':'box'},{'lines-0-serial':'WRONG-FOR-FRAME'},
            {'supplier_code':'UNKNOWN'},{'action':'post'},{'action':'add','lines-TOTAL_FORMS':'41'},
            {'lines-TOTAL_FORMS':'41'},{'lines-0-DELETE':'on'},
            {'lines-0-unit_cost':'0','lines-0-discount':'0','lines-0-tax_amount':'0','lines-0-zero_reason':''}):
            with self.subTest(changes=changes):self.assertEqual(self.post('purchase-new',body|changes).status_code,422)
            with tenant_context(self.f.a):self.assertEqual(self.core.counts(),before)

    def test_live_preview_stamp_detects_stock_change_and_never_posts_or_reserves(self):
        row=self.create()
        with tenant_context(self.f.a):before=self.core.counts()
        page=self.post('purchase-preview',{'expected_version':'1'},row.pk)
        self.assertEqual(page.status_code,200);result=page.context['result'];self.assertFalse(result['can_post'])
        self.assertIsNone(result['projections'][0]['projected_value']);self.assertContains(page,'القيمة المتوقعة غير محددة')
        stamp=page.context['form']['stamp'].value()
        repeat=self.post('purchase-preview',dict(expected_version='1',stamp=stamp),row.pk)
        self.assertEqual(repeat.status_code,200);self.assertFalse(repeat.context['changed'])
        with tenant_context(self.f.a):
            self.assertEqual(self.core.counts(),before)
            receive_stock(self.f.owner.pk,branch_id=self.branch,variant_id=self.f.variant.pk,quantity=1,
                operation_key=uuid.uuid4(),reason='Synthetic change after preview');before=self.core.counts()
        changed=self.post('purchase-preview',dict(expected_version='1',stamp=stamp),row.pk)
        self.assertEqual(changed.status_code,200);self.assertTrue(changed.context['changed'])
        self.assertEqual(changed.context['result']['projections'][0]['on_hand'],3)
        with tenant_context(self.f.a):self.assertEqual(self.core.counts(),before)

    def test_preview_expired_tampered_other_source_and_old_revision_stamps_rejected(self):
        row=self.create();page=self.post('purchase-preview',{'expected_version':'1'},row.pk);stamp=page.context['form']['stamp'].value()
        payload=signing.loads(stamp,salt=SALT)
        with patch('django.core.signing.time.time',return_value=time.time()-901):expired=signing.dumps(payload,salt=SALT,compress=True)
        with tenant_context(self.f.a):before=self.core.counts()
        for token in (stamp+'x',expired):self.assertEqual(self.post('purchase-preview',dict(expected_version='1',stamp=token),row.pk).status_code,422)
        other=self.create(self.body(reference='OTHER'))
        self.assertEqual(self.post('purchase-preview',dict(expected_version='1',stamp=stamp),other.pk).status_code,422)
        self.assertEqual(self.post('purchase-edit',self.body(expected_version='1',reference='CHANGED'),row.pk).status_code,302)
        with tenant_context(self.f.a):before=self.core.counts()
        self.assertEqual(self.post('purchase-preview',dict(expected_version='1',stamp=stamp),row.pk).status_code,422)
        with tenant_context(self.f.a):self.assertEqual(self.core.counts(),before)
        self.assertEqual(self.get('purchase-preview',row.pk).status_code,405)

    def test_live_permissions_reader_no_stock_or_choices_tenant_and_owner_withdrawal(self):
        body=self.body();row=self.create(body)
        with tenant_context(self.f.a):
            self.f.cashier.is_superuser=True;self.f.cashier.save(update_fields=['is_superuser'])
            assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='company_admin')
        self.f.login('cashier');self.client=self.f.client
        self.assertEqual(self.get('purchase-list').status_code,403)
        with tenant_context(self.f.a):assign_role(self.f.owner.pk,user_id=self.f.cashier.pk,role_code='accountant')
        with CaptureQueriesContext(connection) as queries:page=self.get('purchase-detail',row.pk)
        self.assertEqual(page.status_code,200);self.assertIsNone(page.context['cancel_form']);self.assertIsNone(page.context['preview_form'])
        self.assertFalse(any('inventory_stock' in q['sql'].lower() or 'catalog_variant' in q['sql'].lower() for q in queries))
        for name in ('purchase-edit','purchase-preview','purchase-cancel'):
            with CaptureQueriesContext(connection) as queries:page=self.post(name,body,row.pk)
            self.assertEqual(page.status_code,403);self.assertFalse(any('purchasing_purchase' in q['sql'] for q in queries))
        with tenant_context(self.f.a):revoke_branch_access(self.f.owner.pk,user_id=self.f.cashier.pk,branch_id=self.branch)
        with CaptureQueriesContext(connection) as queries:page=self.get('purchase-list')
        self.assertEqual(page.status_code,403);self.assertFalse(any('purchasing_purchase' in q['sql'] for q in queries))
        foreign=Client();foreign.cookies=self.client.cookies.copy()
        self.assertEqual(foreign.get(self.url('purchase-detail',row.pk),HTTP_HOST='b.r05.test').status_code,403)
        self.f.login();self.client=self.f.client
        for branch in ('not-a-uuid',str(uuid.uuid4())):
            with CaptureQueriesContext(connection) as queries:
                denied=self.client.get(reverse('purchases'),{'branch':branch},HTTP_HOST='a.r05.test')
            self.assertEqual(denied.status_code,403);self.assertFalse(any('purchasing_purchase' in q['sql'] for q in queries))
        self.assertEqual(self.client.get(self.url('purchase-detail',row.pk,branch=self.f.other.pk),HTTP_HOST='a.r05.test').status_code,403)
        with tenant_context(self.f.a):transfer_ownership(self.f.owner.pk,new_owner_id=self.f.cashier.pk,password=PASSWORD)
        with CaptureQueriesContext(connection) as queries:page=self.post('purchase-new',body)
        self.assertEqual(page.status_code,403);self.assertFalse(any('purchasing_purchase' in q['sql'] for q in queries))
        self.f.login('cashier');self.client=self.f.client
        self.assertEqual(self.post('purchase-new',body).status_code,422)

    def test_authenticated_csrf_for_save_add_preview_cancel_and_no_extra_effects(self):
        strict=Client(enforce_csrf_checks=True);strict.cookies=self.client.cookies.copy();self.client=strict
        self.get('purchase-new');csrf=self.client.cookies['csrftoken'].value;body=self.body()
        with tenant_context(self.f.a):before=self.core.counts();effects=self.core.effects()
        self.assertEqual(self.post('purchase-new',body).status_code,403)
        self.assertEqual(self.post('purchase-new',body|{'action':'add'}).status_code,403)
        with tenant_context(self.f.a):self.assertEqual(self.core.counts(),before)
        row=self.create(body|{'csrfmiddlewaretoken':csrf})
        self.assertEqual(self.post('purchase-preview',{'expected_version':'1'},row.pk).status_code,403)
        self.assertEqual(self.post('purchase-preview',dict(expected_version='1',csrfmiddlewaretoken=csrf),row.pk).status_code,200)
        cancel=dict(expected_version='1',operation_key=str(uuid.uuid4()),reason='Synthetic cancellation',confirmed='on')
        self.assertEqual(self.post('purchase-cancel',cancel,row.pk).status_code,403)
        self.assertEqual(self.post('purchase-cancel',cancel|{'csrfmiddlewaretoken':csrf},row.pk).status_code,302)
        with tenant_context(self.f.a):self.assertEqual(self.core.effects(),effects)

    def test_list_filters_paging_redaction_history_and_unknown_sources(self):
        with tenant_context(self.f.a):
            first=None
            for i in range(21):
                source=self.core.save(reference=f'LIST-{i:02d}');first=first or source
            self.core.save(branch_id=self.f.other.pk,reference='OTHER-BRANCH-HIDDEN')
            for version in range(1,21):self.core.save(draft_id=first.draft_id,expected_version=version,reference=f'HISTORY-{version}')
            before=self.core.counts()
        page=self.get('purchase-list');second=self.get('purchase-list',page='2')
        self.assertEqual((page.context['history'].paginator.count,len(page.context['history']),len(second.context['history'])),(21,20,1))
        self.assertNotContains(page,'OTHER-BRANCH-HIDDEN')
        filtered=self.get('purchase-list',q='HISTORY-20',secret='DO-NOT-ECHO')
        self.assertEqual(filtered.context['history'].paginator.count,1);self.assertNotContains(filtered,'DO-NOT-ECHO')
        detail=self.get('purchase-detail',first.draft_id);old=self.get('purchase-detail',first.draft_id,page='2')
        self.assertEqual((len(detail.context['history']),len(old.context['history'])),(20,1))
        self.assertNotContains(detail,'HIDDEN_PURCHASE_REASON');self.assertNotContains(detail,'payload_digest')
        self.assertEqual(self.get('purchase-detail',uuid.uuid4()).status_code,403)
        with tenant_context(self.f.a):self.assertEqual(self.core.counts(),before)
