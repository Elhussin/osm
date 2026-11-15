"""Integer-halalah allocation of frozen discounted invoice values; no posting."""
import re


class ReturnValueError(ValueError):
    pass


def cents(value, *, signed=False):
    if not isinstance(value,str) or not re.fullmatch(r'-?(0|[1-9][0-9]{0,15})\.[0-9]{2}',value):
        raise ReturnValueError('invalid money')
    negative=value.startswith('-');value=value.lstrip('-');whole,fraction=value.split('.')
    result=int(whole)*100+int(fraction)
    if negative and not signed:raise ReturnValueError('negative money')
    return -result if negative else result


def money(value):
    return ('-' if value<0 else '')+f'{abs(value)//100}.{abs(value)%100:02d}'


def _integer(value,maximum=1000000):
    if isinstance(value,bool) or not isinstance(value,int) or not 0<=value<=maximum:raise ReturnValueError('invalid quantity')
    return value


def _allocate(total,weights):
    divisor=sum(weights)
    if not divisor:
        if total:raise ReturnValueError('nonzero amount without basis')
        return [0]*len(weights)
    rows=[total*w//divisor for w in weights]
    order=sorted(range(len(weights)),key=lambda i:(-(total*weights[i]%divisor),i))
    for i in order[:total-sum(rows)]:rows[i]+=1
    return rows


def line_values(quote):
    try:
        rows=quote['rows'];totals=quote['totals'];groups=quote['vat_breakdown']
        if not isinstance(rows,list) or not 1<=len(rows)<=40:raise ReturnValueError('invalid rows')
        net=[cents(row['taxable_net']) for row in rows]
        quantities=[_integer(row['quantity']) for row in rows]
        if not all(quantities):raise ReturnValueError('zero sold quantity')
        vat=[0]*len(rows);seen=set()
        for group in groups:
            key=(group['category'],group['rate'])
            if key in seen:raise ReturnValueError('duplicate tax group')
            seen.add(key)
            indices=[i for i,row in enumerate(rows) if (row['tax']['category'],row['tax']['rate'])==key]
            if not indices or sum(net[i] for i in indices)!=cents(group['taxable']):raise ReturnValueError('tax basis mismatch')
            portions=_allocate(cents(group['tax']),[net[i] for i in indices])
            for i,value in zip(indices,portions):vat[i]=value
        if groups and any((r['tax']['category'],r['tax']['rate']) not in seen for r in rows):raise ReturnValueError('missing group')
        rounding=cents(totals['payable_rounding'],signed=True)
        if abs(rounding)>1:raise ReturnValueError('rounding outside supported source')
        inclusive=[n+v for n,v in zip(net,vat)]
        cash=[cents(row['requested_gross']) for row in rows]
        portions=[c-n-v for c,n,v in zip(cash,net,vat)]
        if (sum(net)!=cents(totals['net']) or sum(vat)!=cents(totals['vat'])
            or sum(inclusive)!=cents(totals['tax_inclusive']) or sum(portions)!=rounding or sum(cash)!=cents(totals['payable'])):
            raise ReturnValueError('source totals mismatch')
        return [dict(position=i+1,quantity=q,net=n,vat=v,rounding=r,cash=c) for i,(q,n,v,r,c) in enumerate(zip(quantities,net,vat,portions,cash))]
    except (KeyError,TypeError,IndexError) as error:raise ReturnValueError('invalid source') from error


def value_return(quote,selections,*,consumed=None,paid):
    """consumed must be server-derived active return quantities when posting exists."""
    source=line_values(quote);consumed={} if consumed is None else consumed
    if not isinstance(consumed,dict) or any(type(k) is not int or not 1<=k<=len(source) for k in consumed):raise ReturnValueError('invalid prior quantities')
    for p,q in consumed.items():
        if _integer(q)>source[p-1]['quantity']:raise ReturnValueError('invalid prior quantity')
    if not isinstance(selections,list) or not 1<=len(selections)<=40:raise ReturnValueError('invalid selection')
    result=[];seen=set()
    for selection in selections:
        if not isinstance(selection,dict) or set(selection)!={'position','quantity'}:raise ReturnValueError('invalid selection')
        p=selection['position'];q=selection['quantity']
        _integer(p,40);_integer(q)
        if not p or p>len(source) or p in seen or not q:raise ReturnValueError('invalid position or quantity')
        seen.add(p);row=source[p-1];before=_integer(consumed.get(p,0))
        if before+q>row['quantity']:raise ReturnValueError('quantity exceeds source')
        values={}
        for field in ('net','vat'):
            amount=row[field]
            values[field]=amount*(before+q)//row['quantity']-amount*before//row['quantity']
        values['credit']=row['cash']*(before+q)//row['quantity']-row['cash']*before//row['quantity']
        values['rounding']=values['credit']-values['net']-values['vat']
        if values['credit']<0:raise ReturnValueError('negative allocation')
        result.append(dict(position=p,quantity=q,**{k:money(v) for k,v in values.items()}))
    totals={k:sum(cents(r[k],signed=k=='rounding') for r in result) for k in ('net','vat','rounding','credit')}
    gross=cents(quote['totals']['payable']);received=cents(paid)
    if received>gross:raise ReturnValueError('payment exceeds source')
    # Prior prefixes must reflect server-derived active approved returns, and
    # paid must be net of all actual cash refunds when a posting store exists.
    prior=sum(row['cash']*consumed.get(row['position'],0)//row['quantity'] for row in source)
    balance=gross-received-prior-totals['credit']
    return dict(lines=sorted(result,key=lambda r:r['position']),totals={k:money(v) for k,v in totals.items()},
        cash_refundable=money(max(0,-balance)),receivable_after=money(max(0,balance)))
