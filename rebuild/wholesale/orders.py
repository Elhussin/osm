"""Commercial drafts only. Confirmation/exposure/stock/debt writers stay closed."""
import uuid
from decimal import Decimal
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,transaction
from django.db.models import OuterRef,Subquery,F,Exists
from django.core.paginator import Paginator
from django.utils import timezone
from access.authorization import require,allowed
from access.services import lock_access,audit
from catalog.models import Variant
from finance.services import latest_profile
from sales.taxes import _inputs,_request,tax_snapshot
from sales.tax_codes import treatment
from sales.amounts import calculate_document
from sales.models import TaxTreatmentRevision
from .models import TradeOrder,TradeOrderRevision,CustomerRevision,CreditCommitment,TradeInvoice
from .services import customer_detail,_uuid
from .pricing import quote_trade_price


def _scope(actor,branch_id,customer_id,write=False):
    lock_access();require(actor,'trade_order.prepare' if write else 'trade_order.read',[branch_id])
    return customer_detail(actor,branch_id=branch_id,customer_id=customer_id)


def _latest():
    latest=TradeOrderRevision.objects.filter(order_id=OuterRef('order_id')).order_by('-version').values('pk')[:1]
    invoices=TradeInvoice.objects.filter(commitment__order_id=OuterRef('order_id'),reverses__isnull=True)
    return TradeOrderRevision.objects.annotate(current=Subquery(latest),invoice_id=Subquery(invoices.values('id')[:1]),invoice_active=Exists(invoices.filter(correction__isnull=True)),credit_held=Exists(CreditCommitment.objects.filter(order_id=OuterRef('order_id'),release__isnull=True))).filter(pk=F('current')).select_related('order')


def _row(branch_id,customer_id,order_id):
    try:return _latest().get(order_id=_uuid(order_id),order__branch_id=branch_id,order__customer_id=customer_id)
    except (TradeOrderRevision.DoesNotExist,ValidationError):raise PermissionDenied from None


def _dto(row):
    return dict(id=row.order_id,invoice_id=row.invoice_id,version=row.version,state='invoiced' if row.invoice_active else ('credit_reserved' if row.credit_held else row.state),snapshot=row.snapshot,payable=row.payable,
        reason=row.reason,created_at=row.created_at)


@transaction.atomic
def orders_list(actor,*,branch_id,customer_id,page=1):
    profile=_scope(actor,branch_id,customer_id)
    paging=Paginator(_latest().filter(order__branch_id=branch_id,order__customer_id=customer_id).order_by('-order__created_at','order_id'),20).get_page(page)
    paging.object_list=[_dto(r) for r in paging]
    return dict(profile=profile,paging=paging,can_prepare=allowed(actor,'trade_order.prepare',[branch_id]))


@transaction.atomic
def order_detail(actor,*,branch_id,customer_id,order_id):
    _scope(actor,branch_id,customer_id);row=_row(branch_id,customer_id,order_id)
    return _dto(row)|dict(history=list(row.order.revisions.order_by('-version').values('version','state','reason','created_at')[:50]),
        can_review_invoice=allowed(actor,'trade_invoice.review',[branch_id]) and allowed(actor,'ledger.read',[branch_id]) and not row.invoice_id,
        can_reserve=allowed(actor,'trade_credit.reserve',[branch_id]),can_release=allowed(actor,'trade_credit.release',[branch_id]),
        can_prepare=allowed(actor,'trade_order.prepare',[branch_id]))


def _normalize(lines):
    if not isinstance(lines,list) or not 1<=len(lines)<=40:raise ValidationError('يلزم1–40 بندًا.')
    full=[]
    for line in lines:
        if not isinstance(line,dict) or set(line)!={'sku','quantity','discount_kind','discount_value'}:raise ValidationError('حقول بند الجملة غير صالحة.')
        full.append(line|dict(price_basis='catalog_net',unit_amount=None))
    return [{k:v for k,v in line.items() if k not in ('price_basis','unit_amount')} for line in _inputs(full)]


def _calculate(actor,branch_id,customer_id,profile,lines,discount_kind,discount_value):
    require(actor,'catalog.read')
    if not profile['data']['active']:raise ValidationError('العميل التجاري معطل.')
    day=timezone.localdate();fiscal=latest_profile()
    if fiscal is None or fiscal.registration_status=='unknown':raise ValidationError('حدد حالة التسجيل الضريبي قبل إعداد الطلب.')
    registered=fiscal.registration_status=='registered'
    calculation=[];sources=[];cache={}
    for line in lines:
        try:variant=Variant.objects.select_related('product').get(sku=line['sku'],active=True,product__active=True)
        except Variant.DoesNotExist:raise ValidationError('أحد المتغيرات غير نشط أو غير موجود.') from None
        if variant.product.kind=='rx_lens':raise ValidationError('عدسات التصنيع تنتظر مسار وصفة تجاريًا مراجعًا.')
        taxrev=TaxTreatmentRevision.objects.filter(variant=variant,valid_from__lte=day).order_by('-valid_from','-version').first()
        tax=None
        if registered:
            if taxrev is None or taxrev.state!='reviewed':raise ValidationError('أحد الأصناف بلا تصنيف ضريبي مراجع.')
            tax=treatment(taxrev.category,taxrev.reason_code,taxrev.reason_text)
            if tax['rate']!=format(taxrev.rate,'.2f'):raise ValidationError('معدل ضريبي غير صالح.')
        key=(variant.pk,line['quantity'])
        if key not in cache:cache[key]=quote_trade_price(actor,branch_id=branch_id,customer_id=customer_id,variant_id=variant.pk,count=line['quantity'],as_of=day)
        price=cache[key]
        calculation.append({k:line[k] for k in ('quantity','discount_kind','discount_value')}|dict(unit_amount=price['unit_price'],price_basis='catalog_net',tax=tax))
        sources.append(dict(catalog=price,tax_revision=tax_snapshot(taxrev) if registered else None))
    result=calculate_document(calculation,document_discount_kind=discount_kind,document_discount_value=discount_value,seller_registered=registered)
    result.update(currency='SAR',as_of=day.isoformat(),inputs=lines,document_discount_input=dict(kind=discount_kind,value=discount_value),sources=sources,
        customer=dict(id=str(profile['id']),code=profile['code'],data=profile['data'],version=profile['version'],payment_days=profile['payment_days'],credit_enabled=profile['credit_enabled']),
        seller=dict(profile_id=str(fiscal.pk),version=fiscal.version,registration_status=fiscal.registration_status,legal_name=fiscal.legal_name,vat_number=fiscal.vat_number))
    return result,fiscal


@transaction.atomic
def save_order(actor,*,branch_id,customer_id,lines,document_discount_kind='amount',document_discount_value='0',order_id=None,
               expected_version=0,operation_key,reason):
    profile=_scope(actor,branch_id,customer_id,True);require(actor,'catalog.read')
    old=_row(branch_id,customer_id,order_id) if order_id is not None else None
    if type(expected_version) is not int or expected_version<0:raise ValidationError('إصدار الطلب غير صالح.')
    inputs=_normalize(lines)
    from finance.journal_money import amount
    value=format(amount(document_discount_value),'.2f')
    if document_discount_kind not in ('amount','percent'):raise ValidationError('نوع الخصم غير صالح.')
    key,digest,reason=_request(actor,operation_key,reason,kind='trade_order.save',branch=str(branch_id),customer=str(customer_id),
        order=str(order_id) if order_id else None,version=expected_version,lines=inputs,discount_kind=document_discount_kind,discount_value=value)
    if not key.int:raise ValidationError('مفتاح العملية غير صالح.')
    prior=TradeOrderRevision.objects.filter(operation_key=key).values('order_id','payload_digest','pk').first()
    if prior:
        if prior['payload_digest']!=digest:raise ValidationError('مفتاح العملية مستخدم بمحتوى مختلف.')
        _row(branch_id,customer_id,prior['order_id'])
        return TradeOrderRevision.objects.get(pk=prior['pk'])
    if old and (old.state!='draft' or old.version!=expected_version) or not old and expected_version!=0:
        raise ValidationError('تغير الطلب أو لم يعد مسودة؛ حدّث الصفحة.')
    if old and CreditCommitment.objects.filter(order=old.order).exists():raise ValidationError('الطلب مرتبط بحجز ائتمان؛ لا يعدل.')
    snapshot,fiscal=_calculate(actor,branch_id,customer_id,profile,inputs,document_discount_kind,value)
    order=old.order if old else TradeOrder.objects.create(branch_id=branch_id,customer_id=customer_id,created_by_id=actor)
    customer_revision=CustomerRevision.objects.get(customer_id=customer_id,version=profile['version'])
    row=TradeOrderRevision.objects.create(order=order,version=expected_version+1,state='draft',customer_revision=customer_revision,fiscal_profile=fiscal,
        snapshot=snapshot,payable=Decimal(snapshot['totals']['payable']),operation_key=key,payload_digest=digest,reason=reason,created_by_id=actor)
    _finish(actor,row,'saved');return row


def _finish(actor,row,kind):
    audit(actor,'trade_order.'+kind,row.pk)
    with connection.cursor() as c:
        for name in ('trade_order_master_complete','trade_order_revision_complete'):
            c.execute(f'SET CONSTRAINTS {name} IMMEDIATE');c.execute(f'SET CONSTRAINTS {name} DEFERRED')


@transaction.atomic
def cancel_order(actor,*,branch_id,customer_id,order_id,expected_version,operation_key,reason):
    _scope(actor,branch_id,customer_id,True);old=_row(branch_id,customer_id,order_id)
    if type(expected_version) is not int or expected_version<1:raise ValidationError('إصدار الطلب غير صالح.')
    key,digest,reason=_request(actor,operation_key,reason,kind='trade_order.cancel',branch=str(branch_id),customer=str(customer_id),order=str(order_id),version=expected_version)
    if not key.int:raise ValidationError('مفتاح العملية غير صالح.')
    prior=TradeOrderRevision.objects.filter(operation_key=key).first()
    if prior:
        if prior.payload_digest!=digest:raise ValidationError('مفتاح العملية مستخدم بمحتوى مختلف.')
        return prior
    if old.state!='draft' or old.version!=expected_version:raise ValidationError('تغير الطلب أو ألغي سابقًا.')
    if CreditCommitment.objects.filter(order_id=order_id,release__isnull=True).exists():raise ValidationError('حرر حجز الائتمان من مساره المخصص قبل الإلغاء.')
    row=TradeOrderRevision.objects.create(order=old.order,version=old.version+1,state='cancelled',customer_revision=old.customer_revision,
        fiscal_profile=old.fiscal_profile,snapshot=old.snapshot,payable=old.payable,operation_key=key,payload_digest=digest,reason=reason,created_by_id=actor)
    _finish(actor,row,'cancelled');return row
