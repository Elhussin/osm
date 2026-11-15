"""Signed, short-lived UI consistency proposals, never posting authority."""
import hashlib
import json
import uuid
from django.core import signing
from django.core.exceptions import ValidationError
from access.authorization import current_company
from .deliveries import _lines

SALT='sales.return.approval.v1'
MAX_AGE=900


def value_hash(data):
    result=data['result']
    values=dict(totals=result['totals'],cash=result['cash_refundable'],receivable=result['receivable_after'],
        lines=[{k:r[k] for k in ('position','quantity','net','vat','rounding','credit')} for r in result['lines']])
    return hashlib.sha256(json.dumps(values,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def make_proposal(actor,data,selections):
    return signing.dumps(dict(actor=str(actor),company=str(current_company().pk),delivery=str(data['delivery_id']),
        key=str(uuid.uuid4()),lines=selections,version=data['return_version'],value=value_hash(data)),salt=SALT,compress=True)


def read_proposal(actor,delivery_id,token):
    try:
        if not isinstance(token,str) or len(token)>12000:raise ValueError
        payload=signing.loads(token,salt=SALT)
        if set(payload)!={'actor','company','delivery','key','lines','version','value'}:raise ValueError
        if (payload['actor'],payload['company'],payload['delivery'])!=(str(actor),str(current_company().pk),str(delivery_id)):raise ValueError
        payload['key']=uuid.UUID(payload['key'])
        if payload['key'].int==0 or type(payload['version']) is not int or payload['version']<0:raise ValueError
        payload['lines']=_lines(payload['lines'])
        if not isinstance(payload['value'],str) or len(payload['value'])!=64:raise ValueError
        try:signing.loads(token,salt=SALT,max_age=MAX_AGE);payload['expired']=False
        except signing.SignatureExpired:payload['expired']=True
        return payload
    except (signing.BadSignature,ValueError,TypeError,KeyError,ValidationError):
        raise ValidationError('طلب الاعتماد غير صالح؛ أعد مراجعة المرتجع.') from None
