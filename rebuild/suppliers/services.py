import hashlib,json,re,uuid
from django.core.exceptions import PermissionDenied,ValidationError
from django.core.validators import validate_email
from django.db import transaction
from access.authorization import require,current_company
from access.services import lock_access,audit
from .models import Supplier,SupplierRevision

FIELDS={'name':150,'phone':30,'email':254,'address':300,'tax_reference':30}

def normalize(data):
    if not isinstance(data,dict) or set(data)!=set(FIELDS)|{'active'}:raise ValidationError('حقول المورد غير صالحة.')
    result={}
    for field,limit in FIELDS.items():
        value=data[field]
        if not isinstance(value,str) or len(value.strip())>limit or any(ord(c)<32 for c in value):raise ValidationError('تحقق من بيانات المورد وحدود طولها.')
        result[field]=value.strip()
    if not result['name'] or type(data['active']) is not bool:raise ValidationError('اسم المورد وحالته مطلوبان.')
    if result['email']:validate_email(result['email'])
    result['active']=data['active']
    return result

def code_value(value):
    if not isinstance(value,str):raise ValidationError('رمز المورد غير صالح.')
    value=value.strip().upper()
    if not re.fullmatch(r'[A-Z0-9][A-Z0-9_-]{0,29}',value):raise ValidationError('استخدم رمزًا حتى30 حرفًا إنجليزيًا أو رقمًا مع - أو _.')
    return value

def lookup(supplier_id):
    try:return Supplier.objects.get(pk=supplier_id)
    except (Supplier.DoesNotExist,ValueError,ValidationError):raise PermissionDenied from None

@transaction.atomic
def save_supplier(actor,*,code=None,supplier_id=None,expected_version=0,data,operation_key,reason):
    lock_access();require(actor,'supplier.read');require(actor,'supplier.manage')
    if type(expected_version) is not int or expected_version<0:raise ValidationError('إصدار المورد غير صالح.')
    data=normalize(data)
    if not isinstance(reason,str) or not reason.strip() or len(reason.strip())>300:raise ValidationError('السبب مطلوب حتى300 حرف.')
    try:key=uuid.UUID(str(operation_key))
    except (ValueError,TypeError,AttributeError):raise ValidationError('مفتاح العملية غير صالح.') from None
    if not key.int:raise ValidationError('مفتاح العملية غير صالح.')
    row=lookup(supplier_id) if supplier_id else None
    normalized=code_value(code) if row is None else row.code
    if row is not None and code is not None:raise ValidationError('رمز المورد ثابت.')
    request=dict(company=str(current_company().pk),actor=str(actor),supplier=str(supplier_id) if supplier_id else None,
                 code=normalized,version=expected_version,data=data,reason=reason.strip())
    digest=hashlib.sha256(json.dumps(request,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    previous=SupplierRevision.objects.filter(operation_key=key).first()
    if previous:
        if previous.payload_digest!=digest:raise ValidationError('مفتاح العملية مستخدم بمحتوى مختلف.')
        return previous
    if row is None:
        if expected_version!=0 or Supplier.objects.filter(code=normalized).exists():raise ValidationError('رمز مكرر أو إصدار غير صالح.')
        row=Supplier.objects.create(code=normalized,data=data,created_by_id=actor)
    else:
        if row.version!=expected_version:raise ValidationError('تغير المورد؛ حدّث الصفحة قبل الحفظ.')
        row.version+=1;row.data=data;row.save(update_fields=['data','version'])
    revision=SupplierRevision.objects.create(supplier=row,version=row.version,snapshot=data,operation_key=key,
        payload_digest=digest,reason=reason.strip(),created_by_id=actor)
    audit(actor,'supplier.created' if row.version==1 else 'supplier.revised',row.pk)
    return revision
