import uuid,time,copy
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from django.core import signing
from django.db import connection
from django.test import TransactionTestCase,Client,override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django_tenants.utils import tenant_context
from access.services import assign_role,revoke_branch_access,transfer_ownership
from catalog.services import create_product, create_variant
from inventory.models import StockBalance
from inventory.valued_adapters import reserve_valued_stock
from inventory_tests import test_issue_cost as issue_fixtures
from suppliers.services import save_supplier
from inventory.receiving import receive_stock
from purchasing.models import PurchaseDraft,PurchaseRevision,PurchaseInvoice
from purchasing.services import save_draft,cancel_draft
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


@override_settings(ALLOWED_HOSTS=['a.r05.test','b.r05.test'],SECURE_SSL_REDIRECT=False,
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PurchasePostingWorkspaceTests(TransactionTestCase):
    def setUp(self):
        self.h = issue_fixtures.StandaloneIssueCostReviewTests()
        self.h.client = self.client
        self.addCleanup(self.h.doCleanups)
        self.h.setUp()
        self.f = self.h.f
        self.f.login()
        self.client = self.f.client
        self.branch = self.f.branch.pk

        with tenant_context(self.f.a):
            self.opening, self.epoch = self.h.book(value='20.00')
            self.supplier = save_supplier(
                self.f.owner.pk,
                code='SUP-001',
                expected_version=0,
                data=dict(
                    name='Al-Futtaim Optics Supply',
                    phone='',
                    email='',
                    address='Riyadh Commercial District',
                    tax_reference='300000000000003',
                    active=True,
                ),
                operation_key=uuid.uuid4(),
                reason='Synthetic supplier setup',
            ).supplier

            from catalog_tests.test_catalog import CONTACT

            p_cl = create_product(self.f.owner.pk, code_value='CL-PROD', name='Acuvue Oasys', kind='contact_lens')
            self.cl_variant = create_variant(self.f.owner.pk, product_id=p_cl.pk, sku='CL-OASYS-01', unit='box', base_price='100.00', specifications=CONTACT)
            p_dev = create_product(self.f.owner.pk, code_value='DEV-PROD', name='Autorefractor AR-1', kind='device')
            self.dev_variant = create_variant(self.f.owner.pk, product_id=p_dev.pk, sku='DEV-AR1-01', unit='piece', base_price='5000.00', specifications={'specification': 'Standard AR-1'})

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def url(self, name, draft=None, branch=None, purchase_id=None):
        if purchase_id:
            return reverse(name, args=[branch or self.branch, purchase_id])
        return reverse(name, args=[branch or self.branch] + ([draft] if draft else []))

    def get(self, name, draft=None, purchase_id=None, **params):
        return self.client.get(self.url(name, draft=draft, purchase_id=purchase_id), params, HTTP_HOST='a.r05.test')

    def post(self, name, body, draft=None, purchase_id=None):
        return self.client.post(self.url(name, draft=draft, purchase_id=purchase_id), body, HTTP_HOST='a.r05.test')

    def draft_lines(self):
        return [
            dict(
                variant_id=str(self.f.variant.pk),
                unit='piece',
                quantity=4,
                unit_cost='10.000000',
                discount='0.00',
                tax_amount='6.00',
                vat_basis='cost',
                tax_evidence='Commercial invoice cost basis',
                zero_reason='',
                lot_code='',
                expires_on=None,
                serial='',
            ),
            dict(
                variant_id=str(self.cl_variant.pk),
                unit='box',
                quantity=5,
                unit_cost='20.000000',
                discount='0.00',
                tax_amount='15.00',
                vat_basis='recoverable',
                tax_evidence='Commercial contact lens invoice',
                zero_reason='',
                lot_code='LOT-POST-01',
                expires_on=(timezone.localdate() + timedelta(days=365)).isoformat(),
                serial='',
            ),
            dict(
                variant_id=str(self.dev_variant.pk),
                unit='piece',
                quantity=1,
                unit_cost='500.000000',
                discount='50.00',
                tax_amount='67.50',
                vat_basis='cost',
                tax_evidence='Commercial device invoice',
                zero_reason='',
                lot_code='',
                expires_on=None,
                serial='SN-POST-001',
            ),
        ]

    def make_draft(self, **changes):
        kwargs = dict(
            branch_id=self.branch,
            supplier_id=self.supplier.pk,
            expected_version=0,
            reference='INV-WORKSPACE-01',
            invoice_on=timezone.localdate(),
            due_on=timezone.localdate() + timedelta(days=30),
            lines=self.draft_lines(),
            operation_key=uuid.uuid4(),
            reason='Commercial stock purchase for workspace test',
        ) | changes
        with tenant_context(self.f.a):
            return save_draft(self.f.owner.pk, **kwargs)

    def test_post_purchase_positive_and_invoice_detail_view(self):
        draft = self.make_draft()
        detail_before = self.get('purchase-detail', draft.draft_id)
        self.assertEqual(detail_before.status_code, 200)
        self.assertIsNotNone(detail_before.context['post_form'])
        self.assertFalse(detail_before.context['is_posted'])

        op_key = uuid.uuid4()
        post_data = dict(
            expected_version=draft.version,
            operation_key=str(op_key),
            reason='Approved commercial posting in workspace',
            confirmed='on',
        )
        response = self.post('purchase-post', post_data, draft=draft.draft_id)
        self.assertEqual(response.status_code, 302)

        with tenant_context(self.f.a):
            inv = PurchaseInvoice.objects.get(draft_id=draft.draft_id)
            self.assertEqual(inv.reference, 'INV-WORKSPACE-01')
        self.assertIn(str(inv.pk), response.url)

        # GET invoice detail
        inv_page = self.get('purchase-invoice-detail', purchase_id=inv.pk)
        self.assertEqual(inv_page.status_code, 200)
        self.assertContains(inv_page, 'INV-WORKSPACE-01')
        self.assertContains(inv_page, 'Al-Futtaim Optics Supply')
        self.assertContains(inv_page, 'قيد اليومية المالي')
        self.assertIsNotNone(inv_page.context['reverse_form'])
        self.assertFalse(inv_page.context['is_reversal'])

        # GET draft detail after posting
        detail_after = self.get('purchase-detail', draft.draft_id)
        self.assertEqual(detail_after.status_code, 200)
        self.assertTrue(detail_after.context['is_posted'])
        self.assertIsNone(detail_after.context['post_form'])
        self.assertFalse(detail_after.context['editable'])
        self.assertIsNone(detail_after.context['cancel_form'])
        self.assertContains(detail_after, 'المسودة مرحّلة')

        # GET listing with posted state
        list_page = self.get('purchase-list')
        self.assertEqual(list_page.status_code, 200)
        self.assertContains(list_page, 'مرحّلة')
        posted_list = self.get('purchase-list', state='posted')
        self.assertEqual(posted_list.context['history'].paginator.count, 1)

    def test_idempotent_post_replay_and_changed_reason_rejected(self):
        draft = self.make_draft(reference='INV-IDEMP-01')
        op_key = uuid.uuid4()
        post_data = dict(
            expected_version=draft.version,
            operation_key=str(op_key),
            reason='Idempotent post test',
            confirmed='on',
        )
        res1 = self.post('purchase-post', post_data, draft=draft.draft_id)
        self.assertEqual(res1.status_code, 302)

        # Replay identical key
        res2 = self.post('purchase-post', post_data, draft=draft.draft_id)
        self.assertEqual(res2.status_code, 302)
        self.assertEqual(res1.url, res2.url)

        # Replay same key with altered reason -> 422
        res3 = self.post('purchase-post', dict(post_data, reason='Altered reason'), draft=draft.draft_id)
        self.assertEqual(res3.status_code, 422)
        self.assertContains(res3, 'مفتاح عملية الشراء مستخدم بمحتوى مختلف', status_code=422)

    def test_stale_expected_version_and_cancelled_draft_rejected(self):
        draft = self.make_draft(reference='INV-STALE-01')
        # Mismatched expected version -> 422
        res_stale = self.post('purchase-post', dict(
            expected_version=99,
            operation_key=str(uuid.uuid4()),
            reason='Post with wrong version',
            confirmed='on',
        ), draft=draft.draft_id)
        self.assertEqual(res_stale.status_code, 422)
        self.assertContains(res_stale, 'مسودة متغيرة أو ملغاة', status_code=422)

        # Cancel draft then try to post -> 422
        with tenant_context(self.f.a):
            cancel_draft(
                self.f.owner.pk,
                branch_id=self.branch,
                draft_id=draft.draft_id,
                expected_version=draft.version,
                operation_key=uuid.uuid4(),
                reason='Cancel draft before post',
            )
        res_cancel = self.post('purchase-post', dict(
            expected_version=draft.version,
            operation_key=str(uuid.uuid4()),
            reason='Post cancelled draft',
            confirmed='on',
        ), draft=draft.draft_id)
        self.assertEqual(res_cancel.status_code, 422)
        self.assertContains(res_cancel, 'مسودة متغيرة أو ملغاة', status_code=422)

    def test_reverse_purchase_and_reversal_invoice_detail(self):
        draft = self.make_draft(reference='INV-REV-01')
        self.post('purchase-post', dict(
            expected_version=draft.version,
            operation_key=str(uuid.uuid4()),
            reason='Post before reversal',
            confirmed='on',
        ), draft=draft.draft_id)

        with tenant_context(self.f.a):
            inv = PurchaseInvoice.objects.get(draft_id=draft.draft_id)

        # Reverse invoice
        rev_op = uuid.uuid4()
        rev_data = dict(
            operation_key=str(rev_op),
            reason='Vendor return reversal',
            confirmed='on',
        )
        rev_res = self.post('purchase-reverse', rev_data, purchase_id=inv.pk)
        self.assertEqual(rev_res.status_code, 302)

        with tenant_context(self.f.a):
            reversal = PurchaseInvoice.objects.get(reverses=inv)
        self.assertIn(str(reversal.pk), rev_res.url)

        # View reversal invoice detail
        rev_page = self.get('purchase-invoice-detail', purchase_id=reversal.pk)
        self.assertEqual(rev_page.status_code, 200)
        self.assertContains(rev_page, 'فاتورة شراء عكسية')
        self.assertTrue(rev_page.context['is_reversal'])
        self.assertIsNone(rev_page.context['reverse_form'])

        # View original invoice detail
        orig_page = self.get('purchase-invoice-detail', purchase_id=inv.pk)
        self.assertEqual(orig_page.status_code, 200)
        self.assertContains(orig_page, 'فاتورة شراء معكوسة')
        self.assertIsNone(orig_page.context['reverse_form'])

        # Double reverse attempt -> 422
        double_res = self.post('purchase-reverse', dict(
            operation_key=str(uuid.uuid4()),
            reason='Double rev attempt',
            confirmed='on',
        ), purchase_id=inv.pk)
        self.assertEqual(double_res.status_code, 422)
        self.assertContains(double_res, 'فاتورة الشراء معكوسة بالفعل', status_code=422)

        # Reversing a reversal attempt -> 422
        rev_of_rev = self.post('purchase-reverse', dict(
            operation_key=str(uuid.uuid4()),
            reason='Rev of rev attempt',
            confirmed='on',
        ), purchase_id=reversal.pk)
        self.assertEqual(rev_of_rev.status_code, 422)
        self.assertContains(rev_of_rev, 'لا يمكن عكس فاتورة عكسية', status_code=422)

    def test_reversal_rejected_when_stock_insufficient(self):
        draft = self.make_draft(reference='INV-INSUFF-01')
        self.post('purchase-post', dict(
            expected_version=draft.version,
            operation_key=str(uuid.uuid4()),
            reason='Post for insuff test',
            confirmed='on',
        ), draft=draft.draft_id)

        with tenant_context(self.f.a):
            inv = PurchaseInvoice.objects.get(draft_id=draft.draft_id)
            b = StockBalance.objects.get(branch_id=self.branch, variant=self.f.variant)
            reserve_valued_stock(
                self.f.owner.pk,
                branch_id=self.branch,
                variant_id=self.f.variant.pk,
                quantity=b.on_hand,
                operation_key=uuid.uuid4(),
                reason='Hold all available stock',
            )

        rev_res = self.post('purchase-reverse', dict(
            operation_key=str(uuid.uuid4()),
            reason='Attempt reversal with held stock',
            confirmed='on',
        ), purchase_id=inv.pk)
        self.assertEqual(rev_res.status_code, 422)
        self.assertContains(rev_res, 'كمية المخزون المتاحة لا تكفي لعكس الشراء', status_code=422)

    def test_permissions_and_unauthorized_access_denials(self):
        draft = self.make_draft(reference='INV-PERM-01')

        # Cashier cannot post
        self.f.login('cashier')
        self.client = self.f.client
        cashier_post = self.post('purchase-post', dict(
            expected_version=draft.version,
            operation_key=str(uuid.uuid4()),
            reason='Cashier attempt',
            confirmed='on',
        ), draft=draft.draft_id)
        self.assertEqual(cashier_post.status_code, 403)

        # Owner posts invoice
        self.f.login()
        self.client = self.f.client
        self.post('purchase-post', dict(
            expected_version=draft.version,
            operation_key=str(uuid.uuid4()),
            reason='Owner post',
            confirmed='on',
        ), draft=draft.draft_id)
        with tenant_context(self.f.a):
            inv = PurchaseInvoice.objects.get(draft_id=draft.draft_id)

        # Cashier cannot reverse
        self.f.login('cashier')
        self.client = self.f.client
        cashier_rev = self.post('purchase-reverse', dict(
            operation_key=str(uuid.uuid4()),
            reason='Cashier rev attempt',
            confirmed='on',
        ), purchase_id=inv.pk)
        self.assertEqual(cashier_rev.status_code, 403)

        # Cross-branch denial
        self.f.login()
        self.client = self.f.client
        other_branch_detail = self.client.get(
            reverse('purchase-invoice-detail', args=[self.f.other.pk, inv.pk]),
            HTTP_HOST='a.r05.test',
        )
        self.assertEqual(other_branch_detail.status_code, 403)

    def test_authenticated_csrf_for_post_and_reverse(self):
        strict = Client(enforce_csrf_checks=True)
        strict.cookies = self.client.cookies.copy()
        self.client = strict

        draft = self.make_draft(reference='INV-CSRF-01')
        post_data = dict(
            expected_version=draft.version,
            operation_key=str(uuid.uuid4()),
            reason='CSRF post test',
            confirmed='on',
        )
        # Without CSRF -> 403
        self.assertEqual(self.post('purchase-post', post_data, draft=draft.draft_id).status_code, 403)

        # With CSRF
        self.get('purchase-detail', draft.draft_id)
        csrf = self.client.cookies['csrftoken'].value
        res = self.post('purchase-post', dict(post_data, csrfmiddlewaretoken=csrf), draft=draft.draft_id)
        self.assertEqual(res.status_code, 302)

        with tenant_context(self.f.a):
            inv = PurchaseInvoice.objects.get(draft_id=draft.draft_id)

        rev_data = dict(
            operation_key=str(uuid.uuid4()),
            reason='CSRF rev test',
            confirmed='on',
        )
        # Without CSRF -> 403
        self.assertEqual(self.post('purchase-reverse', rev_data, purchase_id=inv.pk).status_code, 403)

        # With CSRF
        self.get('purchase-invoice-detail', purchase_id=inv.pk)
        csrf = self.client.cookies['csrftoken'].value
        rev_res = self.post('purchase-reverse', dict(rev_data, csrfmiddlewaretoken=csrf), purchase_id=inv.pk)
        self.assertEqual(rev_res.status_code, 302)

