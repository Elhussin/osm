"""Frozen invoice money and original delivery cost; no posting authority."""
from django.core.exceptions import ValidationError
from sales.amounts import calculate_document
from sales.return_values import value_return,line_values,cents,money,ReturnValueError
from inventory.costing import returned_value,CostError


def original_quote(payload,invoice_totals):
    try:
        inputs=payload['inputs'];sources=payload['sources'];rows=payload['rows']
        if not 1<=len(inputs)<=40 or not len(inputs)==len(sources)==len(rows):raise ValueError
        registered=payload['seller']['registration_status']=='registered'
        if payload['seller']['registration_status'] not in ('registered','not_registered'):raise ValueError
        lines=[dict(quantity=i['quantity'],price_basis='catalog_net',unit_amount=s['catalog']['unit_price'],discount_kind=i['discount_kind'],discount_value=i['discount_value'],tax=r['tax'] if registered else None)
            for i,s,r in zip(inputs,sources,rows)]
        result=calculate_document(lines,document_discount_kind=payload['document_discount_input']['kind'],document_discount_value=payload['document_discount_input']['value'],seller_registered=registered)
        if any(result[k]!=payload[k] for k in ('rows','totals','vat_breakdown')):raise ValueError
        if any(result['totals'][key]!=invoice_totals[key] for key in ('net','vat','payable','payable_rounding')):raise ValueError
        return result
    except (KeyError,TypeError,IndexError,ValueError,ArithmeticError) as exc:
        raise ValidationError('مبالغ الفاتورة الأصلية أو مصادرها المحفوظة غير متطابقة.') from exc


def review_values(payload,invoice_totals,*,line_position,delivery_quantity,delivery_cost,quantity,paid,prior_line_quantity=0,prior_delivery_quantity=0,consumed=None,refunded='0.00'):
    quote=original_quote(payload,invoice_totals)
    try:
        if type(line_position) is not int or not 1<=line_position<=len(quote['rows']):raise ValueError
        if type(delivery_quantity) is not int or not 1<=delivery_quantity<=quote['rows'][line_position-1]['quantity']:raise ValueError
        if type(prior_line_quantity) is not int or type(prior_delivery_quantity) is not int or prior_line_quantity<prior_delivery_quantity:raise ValueError
        cost=returned_value(source_quantity=delivery_quantity,source_value=delivery_cost,quantity=quantity,previously_returned=prior_delivery_quantity)
        consumed={line_position:prior_line_quantity} if consumed is None else consumed
        if consumed.get(line_position,0)!=prior_line_quantity:raise ValueError
        values=value_return(quote,[dict(position=line_position,quantity=quantity)],consumed=consumed,paid=paid)
        previous=sum(row['cash']*consumed.get(row['position'],0)//row['quantity'] for row in line_values(quote))
        if cents(refunded)<0:raise ValueError
        return dict(amounts=values['lines'][0],cost=cost,outstanding_before=money(max(0,cents(quote['totals']['payable'])-cents(paid)-previous)),
            outstanding_after=values['receivable_after'],customer_credit_after=money(max(0,cents(values['cash_refundable'])-cents(refunded))))
    except (ReturnValueError,CostError,KeyError,TypeError,IndexError,ValueError,ArithmeticError) as exc:
        raise ValidationError('كمية المرتجع أو تحصيلاته أو تكلفته الأصلية غير صالحة.') from exc
