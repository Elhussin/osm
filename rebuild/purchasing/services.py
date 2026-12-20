"""Revisioned combined-invoice/receipt drafts. No stock/JE/payable posting."""
import hashlib,json,uuid
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import transaction,connection
from django.db.models import F
from django.core.paginator import Paginator
from django.utils import timezone
from access.authorization import require,current_company
from access.models import Branch
from access.services import lock_access,audit
from catalog.models import Variant
from finance.setup_services import _text
from finance.journals import _open_period
from inventory.tracking import check_stockable,MAX_BALANCE
from inventory.models import StockLot,StockPosition,StockBalance
from inventory.cost_setup import cost_setup_status
from inventory.opening_posting import active_opening
from inventory.costing import Pool,receive,cents,money,average_display,CostError
from suppliers.models import Supplier
from .models import PurchaseDraft,PurchaseRevision
from .money import header,calculate,uuid_value,optional


def _access(actor,branch_id,*,writing=False):
    branch_id=uuid_value(branch_id)
    require(actor,'purchase.read',[branch_id]);require(actor,'supplier.read')
    if writing:
        require(actor,'purchase.prepare',[branch_id]);require(actor,'catalog.read');require(actor,'stock.read',[branch_id])
    try:return Branch.objects.get(pk=branch_id,active=True)
    except Branch.DoesNotExist:raise PermissionDenied from None


def _draft(branch,draft_id):
    try:return PurchaseDraft.objects.get(pk=draft_id,branch=branch)
    except (PurchaseDraft.DoesNotExist,ValueError,ValidationError):raise PermissionDenied from None


def _supplier(row):
    return dict(id=str(row.pk),code=row.code,version=row.version,name=row.data['name'],
        address=row.data['address'],tax_reference=row.data['tax_reference'])


def _variant(row):
    return dict(id=str(row.pk),sku=row.sku,product=row.product.name,kind=row.product.kind,unit=row.unit,
        specifications=row.specifications,variant_version=row.version,product_version=row.product.version)


def _validate_rows(rows,variants):
    for row in rows:
        variant=variants.get(row['variant_id'])
        if variant is None:raise ValidationError('صنف شراء غير متاح.')
        check_stockable(variant)
        if row['unit']!=variant.unit:raise ValidationError('وحدة البند تطابق وحدة الصنف دون تحويل ضمني.')
        kind=variant.product.kind
        if kind=='contact_lens':
            if not row['lot_code'] or not row['expires_on'] or row['serial'] or row['expires_on']<timezone.localdate().isoformat():
                raise ValidationError('اللاصقة تحتاج دفعة وصلاحية غير منتهية، دون رقم تسلسلي.')
            lot=StockLot.objects.filter(variant=variant,code=row['lot_code']).first()
            if lot and lot.expires_on.isoformat()!=row['expires_on']:raise ValidationError('صلاحية الدفعة المسجلة لا تتغير.')
        elif kind=='device':
            if not row['serial'] or row['quantity']!=1 or row['lot_code'] or row['expires_on']:
                raise ValidationError('الجهاز وحدة واحدة برقم تسلسلي مستقل.')
            if StockPosition.objects.filter(serial=row['serial']).exists():raise ValidationError('هوية تسلسلية مسجلة سابقًا.')
        elif row['lot_code'] or row['serial'] or row['expires_on']:
            raise ValidationError('هذا الصنف لا يحمل تتبع دفعة أو رقم تسلسلي.')


def _seal():
    with connection.cursor() as cursor:
        cursor.execute('SET CONSTRAINTS purchase_header_complete,purchase_revision_complete IMMEDIATE')
        cursor.execute('SET CONSTRAINTS purchase_header_complete,purchase_revision_complete DEFERRED')


@transaction.atomic
def save_draft(actor,*,branch_id,supplier_id,draft_id=None,expected_version,reference,invoice_on,due_on,
               lines,operation_key,reason,currency='SAR'):
    lock_access();branch=_access(actor,branch_id,writing=True)
    supplier_id=uuid_value(supplier_id)
    if type(expected_version) is not int or not 0<=expected_version<2147483647:raise ValidationError('إصدار المسودة غير صالح.')
    facts=header(reference,invoice_on,due_on,currency);rows,totals=calculate(lines)
    reason=_text(optional(reason,300),300)
    try:key=uuid.UUID(str(operation_key))
    except (ValueError,TypeError,AttributeError):raise ValidationError('مفتاح المسودة غير صالح.') from None
    if not key.int:raise ValidationError('مفتاح المسودة غير صالح.')
    draft=_draft(branch,draft_id) if draft_id is not None else None
    if draft and str(draft.supplier_id)!=supplier_id:raise ValidationError('المورد والفرع ثابتان للمسودة؛ أنشئ مسودة أخرى للتغيير.')
    intent=dict(company=str(current_company().pk),actor=str(actor),branch=str(branch.pk),supplier=supplier_id,
        draft=str(draft.pk) if draft else None,expected_version=expected_version,facts=facts,rows=rows,reason=reason)
    digest=hashlib.sha256(json.dumps(intent,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    previous=PurchaseRevision.objects.filter(draft__branch=branch,operation_key=key).first()
    if previous:
        if previous.payload_digest!=digest:raise ValidationError('مفتاح المسودة مستخدم بمحتوى مختلف.')
        return previous
    if (draft and (draft.version!=expected_version or draft.state!='draft')) or (draft is None and expected_version!=0):
        raise ValidationError('تغيرت المسودة أو انتهت؛ حدّث المصدر.')
    try:supplier=Supplier.objects.get(pk=supplier_id)
    except Supplier.DoesNotExist:raise ValidationError('المورد غير متاح.') from None
    if not supplier.data['active']:raise ValidationError('المورد معطل.')
    if facts['invoice_on']>timezone.localdate().isoformat():raise ValidationError('تاريخ فاتورة المورد لا يتجاوز اليوم.')
    variants={str(v.pk):v for v in Variant.objects.filter(pk__in=[r['variant_id'] for r in rows]).select_related('product')}
    _validate_rows(rows,variants)
    data=dict(schema=1,company_id=str(current_company().pk),branch=dict(id=str(branch.pk),code=branch.code,name=branch.name),
        supplier=_supplier(supplier),facts=facts,rows=[r|{'variant':_variant(variants[r['variant_id']])} for r in rows],totals=totals)
    if draft is None:draft=PurchaseDraft.objects.create(branch=branch,supplier=supplier,created_by_id=actor)
    else:
        draft.version+=1;draft.save(update_fields=['version'])
    revision=PurchaseRevision.objects.create(draft=draft,version=draft.version,state='draft',data=data,
        operation_key=key,payload_digest=digest,reason=reason,created_by_id=actor)
    audit(actor,'purchase.draft.saved',revision.pk);_seal()
    return revision


@transaction.atomic
def cancel_draft(actor,*,branch_id,draft_id,expected_version,operation_key,reason):
    lock_access();branch=_access(actor,branch_id,writing=True);draft=_draft(branch,draft_id)
    if type(expected_version) is not int or not 1<=expected_version<2147483647:raise ValidationError('إصدار المسودة غير صالح.')
    reason=_text(optional(reason,300),300)
    try:key=uuid.UUID(str(operation_key))
    except (ValueError,TypeError,AttributeError):raise ValidationError('مفتاح المسودة غير صالح.') from None
    if not key.int:raise ValidationError('مفتاح المسودة غير صالح.')
    digest=hashlib.sha256(json.dumps(dict(company=str(current_company().pk),actor=str(actor),kind='cancel',
        draft=str(draft.pk),branch=str(branch.pk),expected_version=expected_version,reason=reason),sort_keys=True).encode()).hexdigest()
    previous=PurchaseRevision.objects.filter(draft__branch=branch,operation_key=key).first()
    if previous:
        if previous.payload_digest!=digest:raise ValidationError('مفتاح المسودة مستخدم بمحتوى مختلف.')
        return previous
    if draft.version!=expected_version or draft.state!='draft':raise ValidationError('مسودة متغيرة أو ملغاة.')
    original=draft.revisions.get(version=draft.version)
    draft.version+=1;draft.state='cancelled';draft.save(update_fields=['version','state'])
    revision=PurchaseRevision.objects.create(draft=draft,version=draft.version,state='cancelled',data=original.data,
        operation_key=key,payload_digest=digest,reason=reason,created_by_id=actor)
    audit(actor,'purchase.draft.cancelled',revision.pk);_seal();return revision


@transaction.atomic
def draft_detail(actor,*,branch_id,draft_id,version=None,page=1):
    lock_access();branch=_access(actor,branch_id);draft=_draft(branch,draft_id)
    try:revision=draft.revisions.get(version=draft.version if version is None else version)
    except (PurchaseRevision.DoesNotExist,ValueError,ValidationError):raise PermissionDenied from None
    history=Paginator(draft.revisions.order_by('-version').values('id','version','state','created_at'),20).get_page(page)
    history.object_list=list(history)
    return dict(id=draft.pk,branch_id=branch.pk,supplier_id=draft.supplier_id,version=revision.version,
        state=revision.state,current_version=draft.version,current_state=draft.state,data=revision.data,
        history=history,can_post=False)


@transaction.atomic
def preview_purchase(actor,*,branch_id,draft_id,expected_version):
    lock_access();branch=_access(actor,branch_id,writing=True)
    require(actor,'cost.read',[branch.pk]);require(actor,'ledger.read',[branch.pk])
    draft=_draft(branch,draft_id)
    if type(expected_version) is not int or draft.version!=expected_version or draft.state!='draft':raise ValidationError('راجع الإصدار الحالي للمسودة غير الملغاة.')
    revision=draft.revisions.get(version=draft.version);data=revision.data
    blockers=['operating_purchase_writer_pending'];supplier=Supplier.objects.get(pk=draft.supplier_id)
    if not supplier.data['active'] or _supplier(supplier)!=data['supplier']:blockers.append('supplier_changed')
    variants={str(v.pk):v for v in Variant.objects.filter(pk__in=[r['variant_id'] for r in data['rows']]).select_related('product')}
    if any(r['variant_id'] not in variants or _variant(variants[r['variant_id']])!=r['variant'] for r in data['rows']):blockers.append('variant_changed')
    try:_validate_rows(data['rows'],variants)
    except ValidationError:blockers.append('item_or_tracking_unavailable')
    setup=cost_setup_status(actor,branch_id=branch.pk)
    if setup['state'] not in ('configured_unposted','opening_frozen') or setup['review_code']:blockers.append('cost_setup_unavailable')
    recoverable=data['totals']['recoverable_vat']
    if recoverable is not None and cents(recoverable)>0 and (not setup['configuration'] or not setup['configuration']['accounts']['input_vat']):
        blockers.append('input_vat_account_required')
    try:_open_period(data['facts']['invoice_on'])
    except ValidationError:blockers.append('period_unavailable')
    balances={str(b.variant_id):b for b in StockBalance.objects.filter(branch=branch,variant_id__in=variants)}
    opening=active_opening(branch.pk)
    pool_lines={str(r.variant_id):r for r in opening.lines.filter(variant_id__in=variants)} if opening else {}
    original={r['variant_id']:r for r in opening.snapshot['snapshot']['lines']} if opening else {}
    projection=[]
    for variant_id in sorted({r['variant_id'] for r in data['rows']}):
        rows=[r for r in data['rows'] if r['variant_id']==variant_id];balance=balances.get(variant_id)
        qty=sum(r['quantity'] for r in rows);before=balance.on_hand if balance else 0
        issue=None;pool=None;after=None
        if before+qty>MAX_BALANCE:issue='stock_capacity'
        elif any(r['amounts']['acquisition'] is None for r in rows):issue='tax_basis_unresolved'
        elif before:
            line=pool_lines.get(variant_id);saved=original.get(variant_id)
            if not line or not saved or (balance.pk,balance.on_hand,balance.reserved,balance.version)!=(saved['balance_id'],saved['on_hand'],saved['reserved'],saved['version']):issue='opening_coverage_required'
            else:pool=Pool(before,cents(format(line.value,'.2f')))
        else:pool=Pool(0,0) # Empty quantity is known; never assign zero to unknown existing stock.
        if pool is not None and issue is None:
            try:after=receive(pool,qty,money(sum(cents(r['amounts']['acquisition']) for r in rows)))
            except CostError:issue='value_capacity'
        if issue:blockers.append(issue)
        projection.append(dict(variant_id=variant_id,on_hand=before,reserved=balance.reserved if balance else 0,
            stock_version=balance.version if balance else None,receipt_quantity=qty,projected_quantity=after.quantity if after else None,
            projected_value=after.value if after else None,projected_average=average_display(after) if after else None,blocker=issue))
    # Drafts do not reserve supplier invoice references or tracked stock identities.
    siblings=PurchaseRevision.objects.filter(draft__branch=branch,draft__supplier=draft.supplier,
        draft__state='draft',version__isnull=False,data__facts__reference=data['facts']['reference']).exclude(draft=draft).filter(version=F('draft__version')).count()
    return dict(draft_id=draft.pk,version=draft.version,data=data,projections=projection,
        blockers=sorted(set(blockers)),duplicate_branch_drafts=siblings,can_post=False,stock_effects=False,journal_effects=False,
        tax_verified=False,configuration=setup['configuration'])
