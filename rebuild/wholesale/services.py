"""Commercial identity/terms only; no patient, price, exposure or posting side effects."""
import hashlib,json,re,uuid,unicodedata
from decimal import Decimal
from django.core.exceptions import PermissionDenied,ValidationError
from django.core.validators import validate_email
from django.core.paginator import Paginator
from django.db import connection,transaction
from django.db.models import OuterRef,Subquery,Q,F
from access.authorization import require,allowed,current_company,authorization_state
from access.policy import permits,ResourceScope
from access.models import Branch
from access.services import lock_access,audit
from finance.journal_money import amount
from .models import TradeCustomer,CustomerRevision

FIELDS={'name':150,'phone':30,'email':254,'address':300,'tax_reference':30}


def _uuid(value):
    try:return str(uuid.UUID(str(value)))
    except (ValueError,TypeError,AttributeError):raise ValidationError('معرف العميل أو الفرع غير صالح.') from None


def _text(value,limit,required=False):
    if not isinstance(value,str):raise ValidationError('النص غير صالح.')
    value=unicodedata.normalize('NFKC',value).strip()
    if len(value)>limit or required and not value or any(ord(c)<32 for c in value):raise ValidationError('تحقق من النص وطوله.')
    return value


def branches_for(actor):
    state=authorization_state(actor)
    if state is None:raise PermissionDenied
    principal,context,grants=state
    ids=[b for b in context.active_branches if permits(principal,context,'trade_customer.read',ResourceScope(context.company_id,frozenset([b])),grants)]
    return Branch.objects.filter(pk__in=ids,active=True).order_by('code')


def _scope(actor,branch_id):
    lock_access()
    try:branch=_uuid(branch_id)
    except ValidationError:raise PermissionDenied from None
    require(actor,'trade_customer.read',[branch])
    return branch


def _latest_rows():
    latest=CustomerRevision.objects.filter(customer_id=OuterRef('customer_id')).order_by('-version').values('id')[:1]
    return CustomerRevision.objects.annotate(current_id=Subquery(latest)).filter(pk=F('current_id')).select_related('customer')


def _visible(actor,branch_id,customer_id):
    branch=_scope(actor,branch_id)
    try:return _latest_rows().get(customer_id=_uuid(customer_id),branch_ids__contains=[branch])
    except (CustomerRevision.DoesNotExist,ValidationError):raise PermissionDenied from None


def _permit(state,action,branches=()):
    if state is None:return False
    principal,context,grants=state
    return permits(principal,context,action,ResourceScope(context.company_id,frozenset(str(b) for b in branches)),grants)


def _manage_scope(actor,branch_ids):
    state=authorization_state(actor)
    if not _permit(state,'trade_customer.manage'):raise PermissionDenied
    active=set(branch_ids)&state[1].active_branches
    if any(not _permit(state,'trade_customer.read',[b]) for b in active):raise PermissionDenied


def _dto(state,branch,row):
    financial=_permit(state,'ledger.read',[branch])
    can_manage=_permit(state,'trade_customer.manage') and all(_permit(state,'trade_customer.read',[b])
        for b in set(row.branch_ids)&state[1].active_branches)
    return dict(id=row.customer_id,code=row.customer.code,version=row.version,data=row.data,
        credit_enabled=row.credit_enabled,payment_days=row.payment_days,credit_limit=row.credit_limit if financial else None,
        can_view_credit=financial,can_manage=can_manage)


@transaction.atomic
def customer_list(actor,*,branch_id,q='',page=1):
    branch=_scope(actor,branch_id);q=_text(q,100)
    rows=_latest_rows().filter(branch_ids__contains=[branch])
    if q:rows=rows.filter(Q(customer__code__icontains=q)|Q(data__name__icontains=q))
    paging=Paginator(rows.order_by('customer__code'),20).get_page(page)
    state=authorization_state(actor)
    paging.object_list=[_dto(state,branch,row) for row in paging]
    return dict(branch_id=branch,paging=paging,q=q,branches=list(branches_for(actor).values('id','code','name')),
        can_create=allowed(actor,'trade_customer.manage'))


@transaction.atomic
def customer_detail(actor,*,branch_id,customer_id):
    row=_visible(actor,branch_id,customer_id);state=authorization_state(actor);data=_dto(state,branch_id,row)
    data['history']=list(row.customer.revisions.filter(branch_ids__contained_by=list(state[0].branch_access & state[1].active_branches)).order_by('-version').values('version','created_at','reason')[:50]) if data['can_manage'] else []
    return data


@transaction.atomic
def edit_customer(actor,*,customer_id=None):
    lock_access();require(actor,'trade_customer.manage')
    if customer_id is None:return None
    try:
        customer=_uuid(customer_id)
        meta=CustomerRevision.objects.filter(customer_id=customer).order_by('-version').values('branch_ids').first()
        if meta is None:raise PermissionDenied
        _manage_scope(actor,meta['branch_ids'])
        return CustomerRevision.objects.select_related('customer').filter(customer_id=customer).latest('version')
    except ValidationError:raise PermissionDenied from None


@transaction.atomic
def save_customer(actor,*,data,branch_ids,credit_enabled,credit_limit,payment_days,expected_version,operation_key,reason,
                  customer_id=None,code=None):
    lock_access();require(actor,'trade_customer.manage')
    if type(expected_version) is not int or expected_version<0:raise ValidationError('إصدار العميل غير صالح.')
    if not isinstance(branch_ids,list) or not 1<=len(branch_ids)<=100:raise ValidationError('حدد فرعًا إلى100 فرع.')
    branches=sorted(_uuid(b) for b in branch_ids)
    if len(set(branches))!=len(branches):raise ValidationError('فرع مكرر.')
    if Branch.objects.filter(pk__in=branches,active=True).count()!=len(branches):raise ValidationError('فرع غير نشط أو غير متاح.')
    _manage_scope(actor,branches)
    old=edit_customer(actor,customer_id=customer_id) if customer_id is not None else None
    if old and code is not None:raise ValidationError('رمز العميل ثابت.')
    normalized=old.customer.code if old else _text(code,30,True).upper()
    if not re.fullmatch(r'[A-Z0-9][A-Z0-9_-]{0,29}',normalized):raise ValidationError('رمز ثابت حتى30 حرفًا إنجليزيًا أو رقمًا مع - أو _.')
    if not isinstance(data,dict) or set(data)!=set(FIELDS)|{'active'} or type(data['active']) is not bool:raise ValidationError('حقول العميل التجاري غير صالحة.')
    clean={k:_text(data[k],limit,k=='name') for k,limit in FIELDS.items()}|{'active':data['active']}
    if clean['email']:validate_email(clean['email'])
    limit=amount(credit_limit)
    if type(credit_enabled) is not bool or type(payment_days) is not int:raise ValidationError('شروط الآجل غير صالحة.')
    if not ((credit_enabled and limit>0 and 1<=payment_days<=3650) or (not credit_enabled and limit==0 and payment_days==0)):
        raise ValidationError('الآجل النشط يحتاج حدًا موجبًا وأيام استحقاق1–3650؛ الموقوف يحتاج صفرًا لكليهما.')
    reason=_text(reason,300,True);key=uuid.UUID(_uuid(operation_key))
    if not key.int:raise ValidationError('مفتاح العملية غير صالح.')
    intent=dict(company=str(current_company().pk),actor=str(actor),customer=str(old.customer_id) if old else None,code=normalized,
        version=expected_version,data=clean,branches=branches,credit_enabled=credit_enabled,credit_limit=format(limit,'.2f'),days=payment_days,reason=reason)
    digest=hashlib.sha256(json.dumps(intent,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    previous=CustomerRevision.objects.filter(operation_key=key).values('id','customer_id','payload_digest').first()
    if previous:
        if previous['payload_digest']!=digest:raise ValidationError('مفتاح العملية مستخدم بمحتوى مختلف.')
        edit_customer(actor,customer_id=previous['customer_id'])
        return CustomerRevision.objects.get(pk=previous['id'])
    if old:
        if old.version!=expected_version:raise ValidationError('تغير ملف العميل؛ حدّث الصفحة قبل الحفظ.')
        customer=old.customer
    else:
        if expected_version!=0 or TradeCustomer.objects.filter(code=normalized).exists():raise ValidationError('رمز مكرر أو إصدار غير صالح.')
        customer=TradeCustomer.objects.create(code=normalized,created_by_id=actor)
    row=CustomerRevision.objects.create(customer=customer,version=expected_version+1,data=clean,branch_ids=branches,
        credit_enabled=credit_enabled,credit_limit=limit,payment_days=payment_days,operation_key=key,payload_digest=digest,reason=reason,created_by_id=actor)
    audit(actor,'trade_customer.created' if row.version==1 else 'trade_customer.revised',row.pk)
    with connection.cursor() as cursor:
        for name in ('trade_master_complete','trade_revision_complete'):
            cursor.execute(f'SET CONSTRAINTS {name} IMMEDIATE');cursor.execute(f'SET CONSTRAINTS {name} DEFERRED')
    return row
