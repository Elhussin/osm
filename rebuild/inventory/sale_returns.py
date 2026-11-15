"""Private exact stock effect, called only by an authorized atomic sale return."""
from django.core.exceptions import ValidationError
from .models import StockBalance,StockMovement
from .tracking import check_stockable,position_for,change_position,MAX_BALANCE


def post_return_line(line,*,reverse=False):
    source=line.delivery_line
    if not source.stock_event_id:return
    reservation=source.stock_event.reservation
    if not reverse:check_stockable(reservation.variant)
    position=position_for(reservation.variant,reservation.branch_id,reservation.position_id,for_use=not reverse)
    balance=StockBalance.objects.select_for_update().get(branch_id=reservation.branch_id,variant_id=reservation.variant_id)
    delta=-line.quantity if reverse else line.quantity
    if reverse and (balance.available<line.quantity or position and position.available<line.quantity):
        raise ValidationError('الأصناف المرتجعة لم تعد متاحة لتصحيح المرتجع.')
    if balance.on_hand+delta>MAX_BALANCE:raise ValidationError('يتجاوز المرتجع سعة المخزون.')
    before=balance.on_hand;balance.on_hand+=delta;balance.version+=1
    balance.save(update_fields=['on_hand','version'])
    change_position(position,delta=delta)
    StockMovement.objects.create(sale_return_line=line,branch_id=reservation.branch_id,variant_id=reservation.variant_id,position=position,
        delta=delta,before=before,after=balance.on_hand,reserved_after=balance.reserved,variant_snapshot=reservation.variant_snapshot)
