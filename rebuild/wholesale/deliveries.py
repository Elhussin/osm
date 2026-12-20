"""Invoice-line dispatch using real valued inventory issue sources."""
import uuid
from decimal import Decimal
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import transaction,connection
from django.db.models import Sum
from django.utils import timezone
from access.authorization import require
from access.services import lock_access,audit
from inventory import reservations
from inventory.models import CostValueEvent
from inventory.valued_adapters import is_branch_valued
from sales.taxes import _request
from .models import TradeDelivery,TradeInvoice
from .services import customer_detail


def delivered_quantity(invoice_id,position):
    return TradeDelivery.objects.filter(invoice_id=invoice_id,line_position=position,reverses__isnull=True,correction__isnull=True).aggregate(total=Sum('quantity'))['total'] or 0


def _access(actor,branch,customer,action='trade_delivery.read'):
    lock_access()
    for code in ('trade_delivery.read','trade_order.read','trade_invoice.review','catalog.read','stock.read','cost.read','ledger.read'):
        require(actor,code,[branch])
    if action!='trade_delivery.read':
        require(actor,action,[branch]);require(actor,'ledger.post',[branch])
        if action=='trade_delivery.record':require(actor,'stock.reserve',[branch]);require(actor,'stock.issue',[branch])
        else:require(actor,'stock.reverse',[branch])
    return customer_detail(actor,branch_id=branch,customer_id=customer)


def _invoice(branch,customer,invoice_id):
    try:return TradeInvoice.objects.select_related('commitment__revision').get(pk=invoice_id,branch_id=branch,commitment__order__customer_id=customer,reverses__isnull=True)
    except (TradeInvoice.DoesNotExist,ValueError,ValidationError):raise PermissionDenied from None


def _line(invoice,position):
    if type(position) is not int or not 1<=position<=len(invoice.commitment.revision.snapshot['inputs']):raise ValidationError('بند الفاتورة غير صالح.')
    source=invoice.commitment.revision.snapshot
    return source['inputs'][position-1],source['sources'][position-1]['catalog']


@transaction.atomic
def review_delivery(actor,*,branch_id,customer_id,invoice_id):
    _access(actor,branch_id,customer_id,'trade_delivery.record');invoice=_invoice(branch_id,customer_id,invoice_id)
    if TradeInvoice.objects.filter(reverses=invoice).exists():raise ValidationError('الفاتورة مصححة؛ لا تسليم جديد.')
    if not is_branch_valued(branch_id):raise ValidationError('يلزم افتتاح وحقبة تكلفة مفعلة؛ لا تسليم بتكلفة مفقودة.')
    rows=[]
    for p,line in enumerate(invoice.commitment.revision.snapshot['inputs'],1):
        _,catalog=_line(invoice,p);delivered=delivered_quantity(invoice.pk,p)
        rows.append(dict(position=p,sku=catalog['sku'],name=catalog['product'],ordered=line['quantity'],delivered=delivered,remaining=line['quantity']-delivered))
    return dict(invoice=invoice,lines=rows)


def _flush():
    with connection.cursor() as c:
        c.execute('SET CONSTRAINTS trade_delivery_complete,trade_delivery_cost_inverse IMMEDIATE')
        c.execute('SET CONSTRAINTS trade_delivery_complete,trade_delivery_cost_inverse DEFERRED')


@transaction.atomic
def deliver(actor,*,branch_id,customer_id,invoice_id,line_position,quantity,expected_remaining,position_id=None,operation_key,reason):
    _access(actor,branch_id,customer_id,'trade_delivery.record');invoice=_invoice(branch_id,customer_id,invoice_id)
    line,catalog=_line(invoice,line_position)
    quantity=reservations._integer(quantity,'كمية التسليم غير صالحة.')
    if type(expected_remaining) is not int or expected_remaining<0:raise ValidationError('المتبقي غير صالح.')
    key,digest,reason=_request(actor,operation_key,reason,kind='trade_delivery',invoice=str(invoice.pk),branch=str(branch_id),customer=str(customer_id),
        position=line_position,quantity=quantity,remaining=expected_remaining,stock_position=str(position_id) if position_id else None)
    if not key.int:raise ValidationError('مفتاح العملية غير صالح.')
    prior=TradeDelivery.objects.filter(operation_key=key).first()
    if prior:
        if prior.payload_digest!=digest:raise ValidationError('مفتاح العملية مستخدم بمحتوى مختلف.')
        return prior
    if TradeInvoice.objects.filter(reverses=invoice).exists():raise ValidationError('الفاتورة مصححة؛ لا تسليم جديد.')
    remaining=line['quantity']-delivered_quantity(invoice.pk,line_position)
    if remaining!=expected_remaining or quantity>remaining:raise ValidationError('تغير المتبقي أو تجاوزت الكمية بند الفاتورة.')
    if not is_branch_valued(branch_id):raise ValidationError('يلزم مصدر تكلفة معلوم قبل التسليم.')
    reserved=reservations.reserve_stock(actor,branch_id=branch_id,variant_id=catalog['variant_id'],quantity=quantity,position_id=position_id,
        reference='Trade invoice '+str(invoice.pk),operation_key=uuid.uuid5(key,'reserve'),reason=reason)
    event=reservations.change_reservation(actor,reservation_id=reserved.reservation_id,kind='issue',expected_version=reserved.version,quantity=quantity,
        operation_key=uuid.uuid5(key,'issue'),reason=reason)
    cost=CostValueEvent.objects.get(reservation_event=event,sealed=True)
    row=TradeDelivery.objects.create(invoice=invoice,branch_id=branch_id,line_position=line_position,variant_id=catalog['variant_id'],position_id=position_id,
        stock_event=event,quantity=quantity,total_cost=Decimal(cost.reservation_snapshot['total_cost']),snapshot=event.reservation.variant_snapshot,
        delivered_on=timezone.localdate(),operation_key=key,payload_digest=digest,reason=reason,created_by_id=actor)
    audit(actor,'trade_delivery.recorded',row.pk);_flush();return row


@transaction.atomic
def reverse_delivery(actor,*,branch_id,customer_id,delivery_id,operation_key,reason):
    _access(actor,branch_id,customer_id,'trade_delivery.reverse')
    try:original=TradeDelivery.objects.select_related('stock_event__reservation').get(pk=delivery_id,branch_id=branch_id,invoice__commitment__order__customer_id=customer_id,reverses__isnull=True)
    except (TradeDelivery.DoesNotExist,ValueError,ValidationError):raise PermissionDenied from None
    key,digest,reason=_request(actor,operation_key,reason,kind='trade_delivery.reverse',delivery=str(original.pk),branch=str(branch_id),customer=str(customer_id))
    if not key.int:raise ValidationError('مفتاح العملية غير صالح.')
    prior=TradeDelivery.objects.filter(operation_key=key).first()
    if prior:
        if prior.payload_digest!=digest:raise ValidationError('مفتاح العملية مستخدم بمحتوى مختلف.')
        return prior
    if TradeDelivery.objects.filter(reverses=original).exists():raise ValidationError('صحح التسليم سابقًا.')
    from .positions import active_returns
    if active_returns().filter(delivery=original).exists():raise ValidationError('صحح المرتجعات النافذة قبل تصحيح التسليم.')
    reservation=original.stock_event.reservation
    event=reservations.change_reservation(actor,reservation_id=reservation.pk,kind='reverse_issue',expected_version=reservation.version,issue_id=original.stock_event_id,
        operation_key=uuid.uuid5(key,'issue-inverse'),reason=reason)
    row=TradeDelivery.objects.create(invoice_id=original.invoice_id,branch_id=branch_id,line_position=original.line_position,variant_id=original.variant_id,position_id=original.position_id,
        stock_event=event,quantity=original.quantity,total_cost=original.total_cost,snapshot=original.snapshot,delivered_on=timezone.localdate(),reverses=original,
        operation_key=key,payload_digest=digest,reason=reason,created_by_id=actor)
    audit(actor,'trade_delivery.reversed',row.pk);_flush();return row


@transaction.atomic
def delivery_detail(actor,*,branch_id,customer_id,delivery_id):
    _access(actor,branch_id,customer_id)
    try:row=TradeDelivery.objects.select_related('invoice','stock_event__cost_event').get(pk=delivery_id,branch_id=branch_id,invoice__commitment__order__customer_id=customer_id,reverses__isnull=True)
    except (TradeDelivery.DoesNotExist,ValidationError,ValueError):raise PermissionDenied from None
    from .positions import active_returns,returned_quantities
    return dict(delivery=row,correction=TradeDelivery.objects.filter(reverses=row).first(),has_returns=active_returns().filter(delivery=row).exists(),returned_quantity=returned_quantities(row)[1],returns=list(row.returns.filter(reverses__isnull=True).select_related('correction').order_by('-created_at')[:20]))
