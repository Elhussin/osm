"""Signed UI consistency envelopes; live services retain posting authority."""
import uuid
from django.core import signing
from django.core.exceptions import ValidationError
from access.authorization import current_company

SALT='inventory.opening.workspace.v1'
MAX_AGE=900
MAX_TOKEN=400000


def make_token(actor,branch,kind,data,*,key=None):
    token=signing.dumps(dict(actor=str(actor),company=str(current_company().pk),branch=str(branch),
        kind=kind,key=str(key or uuid.uuid4()),data=data),salt=SALT,compress=True)
    if len(token)>MAX_TOKEN:raise ValidationError('حجم المراجعة يتجاوز حد الشاشة؛ لا تُحفظ بيانات جزئية.')
    return token


def read_token(actor,branch,kind,token):
    try:
        if not isinstance(token,str) or len(token)>MAX_TOKEN:raise ValueError
        data=signing.loads(token,salt=SALT)
        if set(data)!={'actor','company','branch','kind','key','data'}:raise ValueError
        if (data['actor'],data['company'],data['branch'],data['kind'])!=(str(actor),str(current_company().pk),str(branch),kind):raise ValueError
        data['key']=uuid.UUID(data['key'])
        if not data['key'].int or not isinstance(data['data'],dict):raise ValueError
        body=data['data']
        if kind=='reverse':
            if set(body)!={'opening_id','day'} or not uuid.UUID(body['opening_id']).int or not isinstance(body['day'],str):raise ValueError
        elif kind in ('snapshot','post'):
            if kind=='post' and (set(body)!={'snapshot','values','reason','total'} or not isinstance(body['values'],list)
                or not isinstance(body['reason'],str) or not isinstance(body['total'],str)):raise ValueError
            snapshot=body if kind=='snapshot' else body['snapshot']
            if not isinstance(snapshot,dict) or not isinstance(snapshot.get('lines'),list) or len(snapshot['lines'])>500:raise ValueError
            if (snapshot.get('actor_id'),snapshot.get('company_id'),snapshot.get('branch_id'))!=(str(actor),str(current_company().pk),str(branch)):raise ValueError
        else:raise ValueError
        try:signing.loads(token,salt=SALT,max_age=MAX_AGE);data['expired']=False
        except signing.SignatureExpired:data['expired']=True
        return data
    except (signing.BadSignature,ValueError,TypeError,KeyError):
        raise ValidationError('المراجعة غير صالحة؛ افتح مراجعة جديدة.') from None
