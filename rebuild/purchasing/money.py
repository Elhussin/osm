"""Explicit supplier-invoice amounts; proposals are not VAT eligibility approval."""
import re
import uuid
import unicodedata
from django.core.exceptions import ValidationError
from finance.setup_services import _date,_text
from inventory.costing import cents,money,CostError
from catalog.specifications import code

FIELDS={'variant_id','unit','quantity','unit_cost','discount','tax_amount','vat_basis','tax_evidence','zero_reason','lot_code','expires_on','serial'}
BASES={'pending','cost','recoverable'}


def uuid_value(value):
    try:return str(uuid.UUID(str(value)))
    except (ValueError,TypeError,AttributeError):raise ValidationError('هوية المستند أو الصنف غير صالحة.') from None


def optional(value,limit):
    if not isinstance(value,str):raise ValidationError('النص غير صالح.')
    value=unicodedata.normalize('NFKC',value).strip()
    if len(value)>limit or any(ord(c)<32 for c in value):
        raise ValidationError('النص غير صالح أو يتجاوز حده.')
    return unicodedata.normalize('NFKC',value).strip()


def header(reference,invoice_on,due_on,currency):
    reference=' '.join(_text(optional(reference,100),100).upper().split())
    invoice_on=_date(invoice_on);due_on=_date(due_on)
    if due_on<invoice_on or currency!='SAR':raise ValidationError('الاستحقاق لا يسبق الفاتورة؛ العملة المدعومة SAR فقط.')
    return dict(reference=reference,invoice_on=invoice_on.isoformat(),due_on=due_on.isoformat(),currency=currency)


def calculate(lines):
    if not isinstance(lines,list) or not 1<=len(lines)<=40:raise ValidationError('المسودة تحتاج1–40 بندًا.')
    result=[];identities=set();serials=set();totals={k:0 for k in ('gross','discount','net','tax','payable','acquisition','recoverable_vat')}
    unresolved=False
    try:
        for index,row in enumerate(lines,1):
            if not isinstance(row,dict) or set(row)!=FIELDS:raise ValidationError('حقول بند الشراء غير صالحة.')
            quantity=row['quantity'];rate=row['unit_cost']
            if type(quantity) is not int or not 1<=quantity<=1000000:raise ValidationError('الكمية عدد صحيح موجب حتى مليون وحدة الصنف.')
            if not isinstance(rate,str) or not re.fullmatch(r'(0|[1-9][0-9]{0,15})\.[0-9]{6}',rate):
                raise ValidationError('تكلفة الوحدة الصريحة دون الضريبة مطلوبة بست منازل، دون float أو تقريب ضمني.')
            whole,fraction=rate.split('.');micros=int(whole)*1000000+int(fraction)
            gross=(micros*quantity+5000)//10000
            discount=cents(row['discount']);tax=cents(row['tax_amount']);money(gross)
            if discount>gross:raise ValidationError('خصم البند يتجاوز قيمته قبل الضريبة.')
            net=gross-discount;payable=net+tax;money(payable)
            basis=row['vat_basis']
            if not isinstance(basis,str) or basis not in BASES:raise ValidationError('معالجة ضريبة المدخلات المقترحة غير معروفة.')
            evidence=optional(row['tax_evidence'],300);zero=optional(row['zero_reason'],300)
            if tax and not net:raise ValidationError('ضريبة موجبة على بند صفري تحتاج مسار مراجعة مستقلًا.')
            if tax and basis!='pending' and not evidence:raise ValidationError('المعالجة المقترحة تحتاج مرجع مراجعة ضريبة صريحًا.')
            if (net==0 and not zero) or (net>0 and zero):raise ValidationError('القيمة الصفرية تحتاج مبررًا مستقلًا فقط.')
            unknown=bool(tax and basis=='pending');unresolved=unresolved or unknown
            acquisition=None if unknown else net+(tax if basis=='cost' else 0)
            recoverable=None if unknown else tax if basis=='recoverable' else 0
            lot=optional(row['lot_code'],80);serial=optional(row['serial'],80)
            lot=code(lot,80) if lot else ''
            serial=code(serial,80) if serial else ''
            expiry=_date(row['expires_on']).isoformat() if row['expires_on'] is not None else None
            variant=uuid_value(row['variant_id']);unit=optional(row['unit'],12)
            identity=(variant,lot,serial)
            if identity in identities or serial and serial in serials:raise ValidationError('هوية بند أو رقم تسلسلي مكرر في المسودة.')
            identities.add(identity)
            if serial:serials.add(serial)
            clean=dict(variant_id=variant,unit=unit,quantity=quantity,unit_cost=rate,discount=money(discount),
                tax_amount=money(tax),vat_basis=basis,tax_evidence=evidence,zero_reason=zero,lot_code=lot,expires_on=expiry,serial=serial)
            values=dict(gross=gross,discount=discount,net=net,tax=tax,payable=payable,acquisition=acquisition,recoverable_vat=recoverable)
            for key,value in values.items():
                if value is not None:totals[key]+=value;money(totals[key])
            result.append(clean|dict(position=index,amounts={k:money(v) if v is not None else None for k,v in values.items()}))
        if unresolved:totals['acquisition']=None;totals['recoverable_vat']=None
        return result,{k:money(v) if v is not None else None for k,v in totals.items()}
    except CostError as error:raise ValidationError('مبلغ صريح بمنزلتين ضمن سعة SAR مطلوب.') from error
