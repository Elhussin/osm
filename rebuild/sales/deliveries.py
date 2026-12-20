"""Atomic local delivery; fiscal publication and financial returns stay separate."""
import uuid
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.db.models import Sum
from access.authorization import require
from access.services import lock_access, audit
from inventory.models import ReservationEvent, CostValueEvent
from inventory.reservations import _change_reservation, _integer
from .invoices import invoices_for
from .models import Invoice, InvoiceReversal, SaleDelivery, SaleDeliveryLine
from .payments import outstanding
from .taxes import _request


def _invoice(actor_id, invoice_id, reverse=False):
    try:
        invoice=invoices_for(actor_id).select_related('order_revision__quote','order').get(pk=invoice_id)
    except (Invoice.DoesNotExist,ValueError,ValidationError):
        raise PermissionDenied from None
    require(actor_id,'invoice.confirm',[invoice.branch_id])
    if reverse: require(actor_id,'payment.reverse',[invoice.branch_id])
    return invoice


def _prior(request):
    previous=SaleDelivery.objects.filter(operation_key=request[0]).first()
    if previous and previous.payload_digest != request[1]:
        raise ValidationError('مفتاح العملية مستخدم بمحتوى مختلف.')
    return previous


def _complete():
    # Execute the deferred whole-document checks before returning to a caller.
    with connection.cursor() as cursor:
        cursor.execute('SET CONSTRAINTS sales_delivery_complete, sales_delivery_line_complete, sales_delivery_event_complete IMMEDIATE')
        cursor.execute('SET CONSTRAINTS sales_delivery_complete, sales_delivery_line_complete, sales_delivery_event_complete DEFERRED')


def _lines(lines):
    if not isinstance(lines,list) or not 1 <= len(lines) <= 40:
        raise ValidationError('اختر من1 إلى40 بندًا للتسليم.')
    result=[]
    for row in lines:
        if not isinstance(row,dict) or set(row) != {'position','quantity'}:
            raise ValidationError('بنود التسليم غير صالحة.')
        result.append(dict(position=_integer(row['position'],'رقم البند غير صالح.',maximum=40),
                           quantity=_integer(row['quantity'],'كمية التسليم عدد صحيح موجب.')))
    if len({r['position'] for r in result}) != len(result):
        raise ValidationError('لا تكرر بند التسليم.')
    return sorted(result,key=lambda r:r['position'])


@transaction.atomic
def deliver_sale(actor_id, *, invoice_id, lines, operation_key, reason):
    lock_access()
    invoice=_invoice(actor_id,invoice_id)
    from inventory.valued_adapters import is_branch_valued, deliver_valued_sale
    previous = SaleDelivery.objects.filter(operation_key=operation_key, invoice=invoice).first()
    typed = previous and CostValueEvent.objects.filter(delivery=previous, sealed=True).exists()
    if typed or (previous is None and is_branch_valued(invoice.order.branch_id)):
        return deliver_valued_sale(actor_id, invoice_id=invoice_id, lines=lines, operation_key=operation_key, reason=reason)
    lines=_lines(lines)
    request=_request(actor_id,operation_key,reason,kind='sale_delivery',invoice_id=str(invoice.pk),lines=lines)
    if request[0].int==0: raise ValidationError('مفتاح العملية غير صالح.')
    previous=_prior(request)
    if previous: return previous
    if invoice.order.state!='confirmed' or InvoiceReversal.objects.filter(invoice=invoice).exists():
        raise ValidationError('المستند غير متاح للتسليم.')
    if outstanding(invoice) != 0:
        raise ValidationError('يلزم سداد كامل المستند قبل التسليم في المسار النقدي.')
    rows=invoice.order_revision.quote.payload['rows']
    holds={h.position:h.reservation for h in invoice.order_revision.holds.select_related('reservation')}
    used=dict(SaleDeliveryLine.objects.filter(delivery__invoice=invoice,delivery__reverses__isnull=True)
              .values('position').annotate(total=Sum('quantity')).values_list('position','total'))
    for row in lines:
        pos=row['position']
        if pos>len(rows) or row['quantity']+used.get(pos,0)>rows[pos-1]['quantity']:
            raise ValidationError('الكمية تتجاوز المتبقي غير المسلّم من البند.')
    delivery=SaleDelivery.objects.create(invoice=invoice,created_by_id=actor_id,operation_key=request[0],payload_digest=request[1],reason=request[2])
    for row in lines:
        hold=holds.get(row['position']); event=None
        if hold:
            key=uuid.uuid5(request[0],'delivery-line-'+str(row['position']))
            if ReservationEvent.objects.filter(operation_key=key).exists():
                raise ValidationError('مفتاح الصرف التابع مستخدم خارج عملية التسليم.')
            event=_change_reservation(actor_id,reservation_id=hold.pk,kind='issue',expected_version=hold.version,
                quantity=row['quantity'],operation_key=key,reason=request[2])
        SaleDeliveryLine.objects.create(delivery=delivery,stock_event=event,**row)
    audit(actor_id,'sales.delivery.created',delivery.pk)
    _complete()
    delivery.sealed=True
    return delivery


@transaction.atomic
def reverse_delivery(actor_id, *, delivery_id, operation_key, reason):
    lock_access()
    try: original=SaleDelivery.objects.filter(invoice__in=invoices_for(actor_id)).get(pk=delivery_id)
    except (SaleDelivery.DoesNotExist,ValueError,ValidationError): raise PermissionDenied from None
    _invoice(actor_id,original.invoice_id,True)
    from inventory.valued_adapters import is_branch_valued, reverse_valued_delivery
    previous = SaleDelivery.objects.filter(operation_key=operation_key, invoice_id=original.invoice_id).first()
    typed_original = CostValueEvent.objects.filter(delivery=original, sealed=True).exists()
    if typed_original or (previous is None and is_branch_valued(original.invoice.order.branch_id)):
        return reverse_valued_delivery(actor_id, delivery_id=delivery_id, operation_key=operation_key, reason=reason)
    request=_request(actor_id,operation_key,reason,kind='reverse_delivery',delivery_id=str(original.pk))
    if request[0].int==0: raise ValidationError('مفتاح العملية غير صالح.')
    previous=_prior(request)
    if previous: return previous
    if original.reverses_id or SaleDelivery.objects.filter(reverses=original).exists():
        raise ValidationError('لا يمكن عكس عملية مصححة أو عكس التصحيح.')
    from .returns import active_returns
    if active_returns(original.invoice_id).filter(delivery=original).exists():raise ValidationError('صحح المرتجعات النافذة قبل تصحيح التسليم.')
    correction=SaleDelivery.objects.create(invoice_id=original.invoice_id,reverses=original,created_by_id=actor_id,
        operation_key=request[0],payload_digest=request[1],reason=request[2])
    for row in original.lines.select_related('stock_event__reservation').order_by('position'):
        event=None
        if row.stock_event_id:
            source=row.stock_event; reservation=source.reservation
            key=uuid.uuid5(request[0],'delivery-line-'+str(row.position))
            if ReservationEvent.objects.filter(operation_key=key).exists():
                raise ValidationError('مفتاح العكس التابع مستخدم خارج التصحيح.')
            event=_change_reservation(actor_id,reservation_id=reservation.pk,kind='reverse_issue',expected_version=reservation.version,
                issue_id=source.pk,operation_key=key,reason=request[2])
        SaleDeliveryLine.objects.create(delivery=correction,position=row.position,quantity=row.quantity,stock_event=event)
    audit(actor_id,'sales.delivery.reversed',correction.pk)
    _complete()
    correction.sealed=True
    return correction
