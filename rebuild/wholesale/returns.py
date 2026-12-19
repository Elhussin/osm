import uuid,json
from decimal import Decimal
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,transaction
from django.utils import timezone
from access.authorization import require
from access.services import audit
from finance import journals
from finance.models import JournalEntry,JournalOperation
from inventory.models import StockBalance,StockMovement,CostPool,CostValueEvent,CostValueLine
from inventory.tracking import change_position,position_for
from sales.taxes import _request
from .deliveries import _access
from .models import TradeReturn,TradeDelivery
from .positions import returned_quantities,invoice_position


def _authorize(actor,branch,customer,reverse=False):
    _access(actor,branch,customer);require(actor,'trade_return.reverse' if reverse else 'trade_return.record',[branch]);require(actor,'ledger.post',[branch]);require(actor,'stock.reverse' if reverse else 'stock.receive',[branch])


def _complete():
    with connection.cursor() as c:
        c.execute('SET CONSTRAINTS inventory_value_event_complete IMMEDIATE');c.execute('SET CONSTRAINTS inventory_value_event_complete DEFERRED')
    journals._check_balance()
    with connection.cursor() as c:c.execute('SET CONSTRAINTS trade_return_complete IMMEDIATE');c.execute('SET CONSTRAINTS trade_return_complete DEFERRED')
    from .positions import check_credit_fence
    check_credit_fence()


@transaction.atomic
def post_return(actor,*,branch_id,customer_id,delivery_id,quantity,expected_line_before,expected_delivery_before,operation_key,reason,correction_id=None):
    _authorize(actor,branch_id,customer_id,bool(correction_id))
    try:delivery=TradeDelivery.objects.select_related('invoice','variant','stock_event__cost_event').get(pk=delivery_id,branch_id=branch_id,invoice__commitment__order__customer_id=customer_id,reverses__isnull=True)
    except (TradeDelivery.DoesNotExist,ValueError,ValidationError):raise PermissionDenied from None
    from inventory.reservations import _integer
    quantity=_integer(quantity,'كمية المرتجع غير صالحة.')
    if type(expected_line_before) is not int or type(expected_delivery_before) is not int:raise ValidationError('إصدار كميات المرتجع غير صالح.')
    key,digest,reason=_request(actor,operation_key,reason,kind='trade_return.reverse' if correction_id else 'trade_return',delivery=str(delivery.pk),branch=str(branch_id),customer=str(customer_id),quantity=quantity,
        line_before=expected_line_before,delivery_before=expected_delivery_before,correction=str(correction_id) if correction_id else None)
    if not key.int:raise ValidationError('مفتاح العملية غير صالح.')
    prior=TradeReturn.objects.filter(operation_key=key).first()
    if prior:
        if prior.payload_digest!=digest:raise ValidationError('مفتاح العملية مستخدم بمحتوى مختلف.')
        return prior
    from .models import TradeInvoice
    if TradeDelivery.objects.filter(reverses=delivery).exists() or TradeInvoice.objects.filter(reverses_id=delivery.invoice_id).exists():raise ValidationError('التسليم أو الفاتورة مصححان.')
    lp,dp=returned_quantities(delivery)
    if (lp,dp)!=(expected_line_before,expected_delivery_before):raise ValidationError('تغيرت المرتجعات؛ حدّث المراجعة.')
    if not correction_id and quantity>delivery.quantity-dp:raise ValidationError('الكمية تتجاوز المتبقي من التسليم.')
    original=None
    if correction_id:
        try:original=TradeReturn.objects.get(pk=correction_id,delivery=delivery,reverses__isnull=True)
        except (TradeReturn.DoesNotExist,ValidationError,ValueError):raise PermissionDenied from None
        if quantity!=original.quantity or TradeReturn.objects.filter(reverses=original).exists():raise ValidationError('التصحيح غير متاح أو الكمية لا تطابق المصدر.')
        position=invoice_position(delivery.invoice)
        if position['refunded']>0 and position['customer_credit']<original.credit:raise ValidationError('صحح سندات رد رصيد العميل قبل تصحيح المرتجع الذي يغطيها.')
        from .positions import active_returns
        if active_returns().filter(invoice_id=delivery.invoice_id,delivery__line_position=delivery.line_position,line_before__gt=original.line_before).exists():raise ValidationError('صحح المرتجعات الأحدث على البند نفسه أولًا.')
    from inventory.delivery_cost import _context
    _context(branch_id,delivery.stock_event.cost_event.epoch_id)
    period=journals._open_period(timezone.localdate())
    row=TradeReturn.objects.create(delivery=delivery,invoice=delivery.invoice,branch_id=branch_id,period=period,entry_date=timezone.localdate(),quantity=quantity,reverses=original,
        operation_key=key,payload_digest=digest,reason=reason,created_by_id=actor)
    row.refresh_from_db()
    with connection.cursor() as cursor:
        cursor.execute('SELECT snapshot::text FROM wholesale_tradereturn WHERE id=%s',[row.pk]);row.snapshot=json.loads(cursor.fetchone()[0],parse_float=Decimal)
    snap=row.snapshot;sgn=-1 if original else 1
    balance=StockBalance.objects.select_for_update().get(pk=snap['stock']['id'])
    position=position_for(delivery.variant,branch_id,delivery.position_id,lock=True)
    balance.on_hand+=sgn*quantity;balance.version+=1;balance.save(update_fields=['on_hand','version']);change_position(position,delta=sgn*quantity)
    StockMovement.objects.create(trade_return=row,branch_id=branch_id,variant=delivery.variant,position=position,delta=sgn*quantity,before=snap['stock']['on_hand'],after=balance.on_hand,reserved_after=balance.reserved,variant_snapshot=delivery.snapshot)
    event=CostValueEvent.objects.create(trade_return=row,epoch_id=snap['pool']['epoch_id'],operation_key=uuid.uuid5(key,'return-value'),created_by_id=actor,reverses=original.cost_event if original else None)
    from decimal import localcontext
    with localcontext() as ctx:
        ctx.prec=60;after_value=Decimal(snap['pool']['value'])+sgn*row.cost
    CostValueLine.objects.create(trade_return=row,event=event,pool_id=snap['pool']['id'],before_quantity=snap['pool']['quantity'],after_quantity=snap['pool']['quantity']+sgn*quantity,
        before_value=snap['pool']['value'],after_value=after_value,before_version=snap['pool']['version'],after_version=snap['pool']['version']+1,reverses=original.value_line if original else None)
    if snap['journal']:
        rows=[r|dict(debit=Decimal(str(r['debit'])),credit=Decimal(str(r['credit']))) for r in snap['journal']]
        with localcontext() as ctx:
            ctx.prec=60;total=sum((r['debit'] for r in rows),Decimal('0'))
        old=JournalEntry.objects.filter(trade_return=original).first() if original else None
        entry=journals._publish(actor,branch_id=branch_id,period=period,entry_date=row.entry_date,reference=str(row.pk),description=reason,debit=total,credit=total,rows=rows,trade_return=row,reverses=old)
        JournalOperation.objects.create(entry=entry,kind='trade_return_rev' if original else 'trade_return',operation_key=uuid.uuid5(key,'return-journal'),payload_digest=digest,reason=reason,created_by_id=actor)
    audit(actor,'trade_return.reversed' if original else 'trade_return.recorded',row.pk);_complete();return row


@transaction.atomic
def return_detail(actor,*,branch_id,customer_id,return_id):
    _access(actor,branch_id,customer_id);require(actor,'trade_return.review',[branch_id])
    try:row=TradeReturn.objects.select_related('delivery','invoice').get(pk=return_id,branch_id=branch_id,invoice__commitment__order__customer_id=customer_id,reverses__isnull=True)
    except (TradeReturn.DoesNotExist,ValidationError,ValueError):raise PermissionDenied from None
    return dict(receipt=row,correction=TradeReturn.objects.filter(reverses=row).first(),position=invoice_position(row.invoice),prefixes=returned_quantities(row.delivery),journal=JournalEntry.objects.filter(trade_return=row).first())
