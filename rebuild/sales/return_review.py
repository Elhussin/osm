"""Authorized ephemeral return review. Never approves or posts a return."""
from decimal import Decimal,localcontext
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import transaction
from django.db.models import Sum,Max
from .returns import active_returns
from .models import SaleReturnLine,SaleReturn
from access.authorization import visible_branches
from access.services import lock_access
from .delivery_read import _catalog
from .invoices import invoices_for
from .models import SaleDelivery,InvoiceReversal
from .payments import outstanding
from .return_values import value_return,ReturnValueError,cents


@transaction.atomic
def review_return(actor_id,*,delivery_id,selections=None):
    lock_access()
    invoices=invoices_for(actor_id)
    for permission in ('payment.read','invoice.confirm','payment.reverse'):
        invoices=invoices.filter(branch__in=visible_branches(actor_id,permission))
    try:
        delivery=SaleDelivery.objects.filter(invoice__in=invoices).select_related('invoice__order_revision__quote','correction').get(pk=delivery_id)
    except (SaleDelivery.DoesNotExist,ValueError,ValidationError):raise PermissionDenied from None
    invoice=delivery.invoice
    if delivery.reverses_id or getattr(delivery,'correction',None) or InvoiceReversal.objects.filter(invoice=invoice).exists():
        raise ValidationError('التسليم مصحح أو المستند معكوس؛ لا يمكن مراجعته للمرتجع.')
    catalog=_catalog(invoice)
    active=active_returns(invoice.pk)
    consumed=dict(SaleReturnLine.objects.filter(document__in=active).values('delivery_line__position').annotate(n=Sum('quantity')).values_list('delivery_line__position','n'))
    returned=dict(SaleReturnLine.objects.filter(document__in=active,delivery_line__delivery=delivery).values('delivery_line_id').annotate(n=Sum('quantity')).values_list('delivery_line_id','n'))
    rows=[catalog[r.position]|dict(delivered=r.quantity-returned.get(r.pk,0)) for r in delivery.lines.order_by('position')]
    if selections is not None:
        if not isinstance(selections,list):raise ValidationError('اختيار الكميات غير صالح.')
        eligible={r['position']:r['delivered'] for r in rows}
        for row in selections:
            if not isinstance(row,dict) or set(row)!={'position','quantity'} or type(row['position']) is not int or type(row['quantity']) is not int or row['position'] not in eligible or not 1<=row['quantity']<=eligible[row['position']]:
                raise ValidationError('الكمية تتجاوز بنود عملية التسليم المختارة.')
    with localcontext() as ctx:
        ctx.prec=50
        received=invoice.payable-outstanding(invoice)-(active.aggregate(n=Sum('credit'))['n'] or Decimal(0))
    # Prior quantities and net cash are derived from the actual active returns.
    try:
        totals=invoice.snapshot['quote']['totals']
        if any(cents(totals[k],signed=k=='payable_rounding')!=cents(format(getattr(invoice,k),'.2f'),signed=k=='payable_rounding')
            for k in ('net','vat','tax_inclusive','payable_rounding','payable')):raise ReturnValueError('invoice header mismatch')
        result=value_return(invoice.snapshot['quote'],selections,consumed=consumed,paid=format(received,'.2f')) if selections is not None else None
    except (ReturnValueError,KeyError,TypeError):
        raise ValidationError('تعذّر التحقق من مبالغ المرتجع أو اختيار الكميات.') from None
    if result:
        lookup={r['position']:r for r in rows}
        result['lines']=[lookup[r['position']]|r for r in result['lines']]
    return dict(invoice_id=invoice.pk,number=invoice.display_number,delivery_id=delivery.pk,rows=rows,
        received=format(received,'.2f'),result=result,return_version=SaleReturn.objects.filter(invoice=invoice).aggregate(n=Max('sequence'))['n'] or 0)
