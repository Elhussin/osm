import hashlib,json,uuid
from django.core import signing
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import transaction,IntegrityError
from django.db.models import F,Q
from django.core.paginator import Paginator
from django.contrib import messages
from django.shortcuts import redirect
from django.utils import timezone
from django.views.decorators.http import require_GET,require_POST,require_http_methods
from access.authorization import allowed,require,visible_branches,current_company
from access.services import lock_access
from catalog.models import Variant,UNITS
from catalog.specifications import code
from inventory.tracking import STOCK_KINDS
from suppliers.models import Supplier
from suppliers.services import code_value
from workspace.views import page,secured
from .models import PurchaseDraft,PurchaseRevision,PurchaseInvoice
from .services import _access,save_draft,cancel_draft,draft_detail,preview_purchase
from .posting import post_combined_purchase,reverse_combined_purchase,purchase_detail
from .forms import DraftForm,LineForm,Lines,CancelForm,PreviewForm,PostForm,ReverseForm

SALT='purchasing.preview.consistency.v1'
BLOCKERS={
 'operating_purchase_writer_pending':'مسار ترحيل المشتريات والتكلفة التشغيلية غير مفعّل',
 'supplier_changed':'تغيرت بيانات المورد أو حالته؛ راجع إصدار المسودة',
 'variant_changed':'تغيرت بيانات صنف؛ راجع إصدار المسودة',
 'item_or_tracking_unavailable':'صنف أو هوية دفعة/تسلسل لم تعد متاحة',
 'cost_setup_unavailable':'إعداد حسابات التكلفة يحتاج مراجعة',
 'input_vat_account_required':'اقتراح الاسترداد يحتاج تعيين حساب المدخلات',
 'period_unavailable':'تاريخ الفاتورة لا يطابق فترة مفتوحة',
 'stock_capacity':'الكمية المتوقعة تتجاوز سعة المخزون',
 'tax_basis_unresolved':'معالجة الضريبة غير محسومة؛ قيمة الاقتناء غير محددة',
 'opening_coverage_required':'الرصيد الحالي يحتاج قيمة افتتاح صريحة',
 'value_capacity':'القيمة المتوقعة تتجاوز سعة القيد',
}


def branches_for(actor):
    require(actor,'supplier.read')
    return visible_branches(actor,'purchase.read').order_by('code','id')


def can_write(actor,branch):
    return allowed(actor,'purchase.prepare',[branch]) and allowed(actor,'catalog.read') and allowed(actor,'stock.read',[branch])


def can_preview(actor,branch):
    return can_write(actor,branch) and all(allowed(actor,a,[branch]) for a in ('cost.read','ledger.read'))


def can_post(actor,branch):
    return allowed(actor,'stock.receive',[branch]) and allowed(actor,'ledger.post',[branch])


def can_reverse(actor,branch):
    return allowed(actor,'stock.reverse',[branch]) and allowed(actor,'ledger.post',[branch])


def attempt(form,fn):
    try:return fn()
    except ValidationError as error:
        if hasattr(error,'message_dict'):
            for field,msgs in error.message_dict.items():
                form.add_error(field if field in form.fields else None,' '.join(msgs))
        elif hasattr(error,'messages'):
            form.add_error(None,' '.join(error.messages))
        else:
            form.add_error(None,str(error))
    except IntegrityError:form.add_error(None,'تعذّر إكمال العملية؛ حدّث المصدر وراجع القيم والإصدار.')


@require_GET
@secured()
def index(request):
    with transaction.atomic():
        lock_access();branches=branches_for(request.user.pk)
        if request.GET.get('branch'):
            try:branch=_access(request.user.pk,request.GET['branch'])
            except ValidationError:raise PermissionDenied from None
        else:
            try:branch=branches.filter(pk=request.session.get('selected_branch')).first() if request.session.get('selected_branch') else None
            except (ValidationError,ValueError):branch=None
            branch=branch or branches.first()
            if branch is None:raise PermissionDenied
    return redirect('purchase-list',branch_id=branch.pk)


@require_GET
@secured()
def listing(request,branch_id):
    with transaction.atomic():
        lock_access();branch=_access(request.user.pk,branch_id)
        q=''.join(c for c in request.GET.get('q','') if ord(c)>=32).strip()[:100];state=request.GET.get('state','')
        if state not in ('','draft','cancelled','posted'):state=''
        rows=PurchaseRevision.objects.filter(draft__branch=branch,version=F('draft__version')).order_by('-draft__created_at','-draft_id')
        if q:rows=rows.filter(Q(data__facts__reference__icontains=q)|Q(draft__supplier__code__icontains=q))
        if state=='posted':
            rows=rows.filter(draft__invoices__reverses__isnull=True)
        elif state=='draft':
            rows=rows.filter(state='draft').exclude(draft__invoices__reverses__isnull=True)
        elif state=='cancelled':
            rows=rows.filter(state='cancelled')
        rows=rows.values('draft_id','version','state','data__facts__reference','data__totals__payable','draft__supplier__code')
        history=Paginator(rows,20).get_page(request.GET.get('page'))
        draft_ids=[r['draft_id'] for r in history]
        posted_map={inv.draft_id: inv.pk for inv in PurchaseInvoice.objects.filter(draft_id__in=draft_ids, reverses__isnull=True)}
        history.object_list=[dict(id=r['draft_id'],version=r['version'],
            state='posted' if r['draft_id'] in posted_map else r['state'],
            invoice_id=posted_map.get(r['draft_id']),
            reference=r['data__facts__reference'],
            payable=r['data__totals__payable'],supplier_code=r['draft__supplier__code']) for r in history]
        options=list(branches_for(request.user.pk).values('id','code','name')[:100])
        if branch.pk not in {r['id'] for r in options}:options.append(dict(id=branch.pk,code=branch.code,name=branch.name))
        context=dict(branch_id=branch.pk,branch_name=branch.name,branches=options,history=history,q=q,state=state,
            filter_query='',can_write=can_write(request.user.pk,branch.pk))
        # Preserve filters without reflecting arbitrary query fields/tokens into paging links.
        from urllib.parse import urlencode
        context['filter_query']=urlencode(dict(q=q,state=state))
    return page(request,'purchasing/list.html',title='مسودات المشتريات',active_page='purchases',**context)


def _initial(data):
    header=dict(supplier_code=data['data']['supplier']['code'],**data['data']['facts'],
        expected_version=data['current_version'],operation_key=uuid.uuid4())
    rows=[]
    for row in data['data']['rows']:
        rows.append({key:row[key] for key in LineForm.base_fields if key!='sku'}|{'sku':row['variant']['sku']})
    return header,rows


@require_http_methods(['GET','POST'])
@secured()
def edit(request,branch_id,draft_id=None):
    with transaction.atomic():
        lock_access();branch=_access(request.user.pk,branch_id,writing=True)
        data=draft_detail(request.user.pk,branch_id=branch.pk,draft_id=draft_id) if draft_id else None
        if request.method=='GET' and data and data['current_state']!='draft':return redirect('purchase-detail',branch_id=branch.pk,draft_id=draft_id)
        initial,rows=_initial(data) if data else (dict(invoice_on=timezone.localdate(),expected_version=0,operation_key=uuid.uuid4()),[{}])
        error=None;bound=request.POST if request.method=='POST' else None
        if request.method=='POST' and request.POST.get('action')=='add':
            try:
                total=int(request.POST.get('lines-TOTAL_FORMS',''))
                if not 1<=total<40:raise ValueError
                initial={name:request.POST.get(name,'') for name in DraftForm.base_fields}
                if data:initial['supplier_code']=data['data']['supplier']['code']
                rows=[{name:request.POST.get(f'lines-{i}-{name}','') for name in list(LineForm.base_fields)+['DELETE']} for i in range(total)]+[{}]
                bound=None
            except (ValueError,TypeError):error='أضف البنود ضمن الحد1–40 دون تغيير بيانات إدارة النموذج.'
        form=DraftForm(bound,fixed_supplier=bool(data),initial=initial)
        lines=Lines(bound,initial=rows,prefix='lines')
        if error:form.add_error(None,error)
        action=request.POST.get('action') if request.method=='POST' else None
        if request.method=='POST' and action not in ('save','add'):form.add_error(None,'اختر إجراء مسودة معروفًا.')
        if request.method=='POST' and action=='save' and form.is_valid() and lines.is_valid():
            def perform():
                values=form.cleaned_data
                supplier_id=data['supplier_id'] if data else Supplier.objects.get(code=code_value(values['supplier_code'])).pk
                items=[]
                for row in lines.cleaned_data:
                    if not row or row.get('DELETE'):continue
                    variant=Variant.objects.get(sku=code(row['sku']))
                    items.append(dict(variant_id=str(variant.pk),unit=row['unit'],quantity=row['quantity'],
                        unit_cost=format(row['unit_cost'],'.6f'),discount=format(row['discount'],'.2f'),tax_amount=format(row['tax_amount'],'.2f'),
                        **{name:row[name] for name in ('vat_basis','tax_evidence','zero_reason','lot_code','expires_on','serial')}))
                return save_draft(request.user.pk,branch_id=branch.pk,supplier_id=supplier_id,draft_id=draft_id,
                    expected_version=values['expected_version'],reference=values['reference'],invoice_on=values['invoice_on'],due_on=values['due_on'],
                    lines=items,operation_key=values['operation_key'],reason=values['reason'])
            try:result=attempt(form,perform)
            except (Supplier.DoesNotExist,Variant.DoesNotExist):form.add_error(None,'رمز المورد أو الصنف غير متاح.');result=None
            if result:
                messages.success(request,f'طلب المسودة محفوظ بالإصدار {result.version}؛ الحالة الحالية معروضة أدناه.')
                return redirect('purchase-detail',branch_id=branch.pk,draft_id=result.draft_id)
        suppliers=list(Supplier.objects.filter(data__active=True).order_by('code').values('code','data__name')[:100])
        products=list(Variant.objects.filter(active=True,product__active=True,product__kind__in=STOCK_KINDS).order_by('sku').values('sku','unit','product__name')[:100])
        for product in products:product['unit_label']=dict(UNITS).get(product['unit'],product['unit'])
        invalid=bool(form.errors or bound is not None and (lines.errors or lines.non_form_errors()))
    return page(request,'purchasing/form.html',title='تعديل مسودة شراء' if data else 'مسودة شراء جديدة',active_page='purchases',
        branch_id=branch.pk,branch_name=branch.name,draft_id=draft_id,form=form,lines=lines,suppliers=suppliers,products=products,status=422 if invalid else 200)


@require_GET
@secured()
def detail(request,branch_id,draft_id):
    with transaction.atomic():
        lock_access();_access(request.user.pk,branch_id)
        raw=request.GET.get('version');version=None
        if raw is not None:
            try:version=int(raw)
            except ValueError:raise PermissionDenied from None
        data=draft_detail(request.user.pk,branch_id=branch_id,draft_id=draft_id,version=version,page=request.GET.get('page'))
        for row in data['data']['rows']:row['unit_label']=dict(UNITS).get(row['unit'],row['unit'])
        invoice=PurchaseInvoice.objects.filter(draft_id=draft_id,reverses__isnull=True).first()
        is_posted=invoice is not None
        editable=can_write(request.user.pk,branch_id) and data['current_state']=='draft' and not is_posted
        cancel=CancelForm(initial=dict(expected_version=data['current_version'],operation_key=uuid.uuid4())) if editable and data['version']==data['current_version'] else None
        preview=PreviewForm(initial=dict(expected_version=data['current_version'])) if editable and can_preview(request.user.pk,branch_id) and data['version']==data['current_version'] else None
        post_form=PostForm(initial=dict(expected_version=data['current_version'],operation_key=uuid.uuid4(),reason='اعتماد وترحيل الشراء')) if not is_posted and data['current_state']=='draft' and can_post(request.user.pk,branch_id) and data['version']==data['current_version'] else None
    return page(request,'purchasing/detail.html',title='مسودة شراء محفوظة',active_page='purchases',
        cancel_form=cancel,preview_form=preview,post_form=post_form,editable=editable,is_posted=is_posted,invoice=invoice,**data)


@require_POST
@secured()
def post_purchase(request,branch_id,draft_id):
    with transaction.atomic():
        lock_access();_access(request.user.pk,branch_id,writing=True)
        require(request.user.pk,'stock.receive',[branch_id])
        require(request.user.pk,'ledger.post',[branch_id])
        data=draft_detail(request.user.pk,branch_id=branch_id,draft_id=draft_id)
        form=PostForm(request.POST)
        if form.is_valid():
            row=attempt(form,lambda:post_combined_purchase(
                request.user.pk,
                branch_id=branch_id,
                draft_id=draft_id,
                expected_version=form.cleaned_data['expected_version'],
                operation_key=form.cleaned_data['operation_key'],
                reason=form.cleaned_data['reason'],
            ))
            if row:
                messages.success(request,'تم ترحيل فاتورة واستلام الشراء بنجاح.')
                return redirect('purchase-invoice-detail',branch_id=branch_id,purchase_id=row.pk)
        for row in data['data']['rows']:row['unit_label']=dict(UNITS).get(row['unit'],row['unit'])
        invoice=PurchaseInvoice.objects.filter(draft_id=draft_id,reverses__isnull=True).first()
    return page(request,'purchasing/detail.html',title='مسودة شراء محفوظة',active_page='purchases',
        cancel_form=None,preview_form=None,post_form=form,editable=False,is_posted=bool(invoice),invoice=invoice,status=422,**data)


@require_GET
@secured()
def invoice_detail(request,branch_id,purchase_id):
    with transaction.atomic():
        lock_access();_access(request.user.pk,branch_id)
        require(request.user.pk,'purchase.read',[branch_id])
        data=purchase_detail(request.user.pk,branch_id=branch_id,purchase_id=purchase_id)
        data['payment_receipts']=[]
        data['refund_receipts']=[]
        if allowed(request.user.pk,'supplier_payment.read',[branch_id]) and allowed(request.user.pk,'ledger.read',[branch_id]):
            from .returns import settlement
            from .models import PurchaseInvoice, SupplierPayment
            data['settlement']=settlement(PurchaseInvoice.objects.get(pk=purchase_id,branch_id=branch_id))
            data['refund_receipts']=list(SupplierPayment.objects.filter(purpose='refund',invoice_id=purchase_id,branch_id=branch_id).order_by('created_at','pk').values('id','reference','amount','reverses_id'))
            data['payment_receipts']=list(SupplierPayment.objects.filter(purpose='payment',invoice_id=purchase_id,branch_id=branch_id).order_by('created_at','pk').values('id','reference','amount','reverses_id','reversal__id'))
        data['can_prepare_payment']=(not data['is_reversal'] and not data['reversal_id'] and data['total']!='0.00'
            and allowed(request.user.pk,'supplier_payment.read',[branch_id]) and allowed(request.user.pk,'ledger.read',[branch_id]))
        data['can_return']=(not data['is_reversal'] and not data['reversal_id'] and all(allowed(request.user.pk,a,[branch_id]) for a in ('supplier_return.record','stock.issue','stock.read','catalog.read','ledger.read','ledger.post')))
        for row in data['lines']:row['unit_label']=dict(UNITS).get(row['unit'],row['unit'])
        reverse_form=None
        if data['can_reverse'] and can_reverse(request.user.pk,branch_id):
            reverse_form=ReverseForm(initial=dict(operation_key=uuid.uuid4(),reason='عكس فاتورة الشراء'))
    return page(request,'purchasing/invoice_detail.html',title='فاتورة شراء مرحّلة',active_page='purchases',
        reverse_form=reverse_form,**data)


@require_POST
@secured()
def reverse_purchase(request,branch_id,purchase_id):
    with transaction.atomic():
        lock_access();_access(request.user.pk,branch_id,writing=True)
        require(request.user.pk,'purchase.read',[branch_id])
        require(request.user.pk,'stock.reverse',[branch_id])
        require(request.user.pk,'ledger.post',[branch_id])
        data=purchase_detail(request.user.pk,branch_id=branch_id,purchase_id=purchase_id)
        form=ReverseForm(request.POST)
        if form.is_valid():
            reversal=attempt(form,lambda:reverse_combined_purchase(
                request.user.pk,
                branch_id=branch_id,
                purchase_id=purchase_id,
                operation_key=form.cleaned_data['operation_key'],
                reason=form.cleaned_data['reason'],
            ))
            if reversal:
                messages.success(request,'تم عكس فاتورة الشراء بنجاح.')
                return redirect('purchase-invoice-detail',branch_id=branch_id,purchase_id=reversal.pk)
        data['can_return']=(not data['is_reversal'] and not data['reversal_id'] and all(allowed(request.user.pk,a,[branch_id]) for a in ('supplier_return.record','stock.issue','stock.read','catalog.read','ledger.read','ledger.post')))
        for row in data['lines']:row['unit_label']=dict(UNITS).get(row['unit'],row['unit'])
    return page(request,'purchasing/invoice_detail.html',title='فاتورة شراء مرحّلة',active_page='purchases',
        reverse_form=form,status=422,**data)


@require_POST
@secured()
def cancel(request,branch_id,draft_id):
    with transaction.atomic():
        lock_access();_access(request.user.pk,branch_id,writing=True)
        data=draft_detail(request.user.pk,branch_id=branch_id,draft_id=draft_id)
        form=CancelForm(request.POST)
        if form.is_valid():
            row=attempt(form,lambda:cancel_draft(request.user.pk,branch_id=branch_id,draft_id=draft_id,
                **{k:form.cleaned_data[k] for k in ('expected_version','operation_key','reason')}))
            if row:
                messages.success(request,'طلب الإلغاء محفوظ؛ راجع حالة المسودة الحالية.')
                return redirect('purchase-detail',branch_id=branch_id,draft_id=draft_id)
    return page(request,'purchasing/detail.html',title='مسودة شراء محفوظة',active_page='purchases',cancel_form=form,preview_form=None,editable=False,status=422,**data)


def _digest(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True,default=str,separators=(',',':')).encode()).hexdigest()


@require_POST
@secured()
def preview(request,branch_id,draft_id):
    with transaction.atomic():
        lock_access();_access(request.user.pk,branch_id,writing=True)
        for action in ('cost.read','ledger.read'):require(request.user.pk,action,[branch_id])
        form=PreviewForm(request.POST);result=None;changed=False
        if form.is_valid():
            old=None
            if form.cleaned_data['stamp']:
                try:
                    old=signing.loads(form.cleaned_data['stamp'],salt=SALT,max_age=900)
                    if set(old)!={'actor','company','branch','draft','version','digest'} or type(old['version']) is not int or not isinstance(old['digest'],str) or len(old['digest'])!=64:raise ValueError
                    if (old['actor'],old['company'],old['branch'],old['draft'],old['version'])!=(str(request.user.pk),str(current_company().pk),str(branch_id),str(draft_id),form.cleaned_data['expected_version']):raise ValueError
                except (signing.BadSignature,KeyError,TypeError,ValueError):form.add_error(None,'إيصال المعاينة غير صالح أو انتهت مدته؛ افتح معاينة جديدة.')
            if not form.errors:
                result=attempt(form,lambda:preview_purchase(request.user.pk,branch_id=branch_id,draft_id=draft_id,expected_version=form.cleaned_data['expected_version']))
                if result:
                    digest=_digest(result);changed=bool(old and old['digest']!=digest)
                    token=signing.dumps(dict(actor=str(request.user.pk),company=str(current_company().pk),branch=str(branch_id),draft=str(draft_id),
                        version=result['version'],digest=digest),salt=SALT,compress=True)
                    form=PreviewForm(initial=dict(expected_version=result['version'],stamp=token))
                    result['blocker_labels']=[BLOCKERS.get(key,'يحتاج مراجعة') for key in result['blockers']]
                    for row in result['projections']:
                        source=next(r for r in result['data']['rows'] if r['variant_id']==row['variant_id'])
                        row['sku']=source['variant']['sku'];row['label']=BLOCKERS.get(row['blocker'],'')
    return page(request,'purchasing/preview.html',title='معاينة شراء غير مرحّلة',active_page='purchases',
        branch_id=branch_id,draft_id=draft_id,result=result,form=form,changed=changed,status=422 if form.errors else 200)
