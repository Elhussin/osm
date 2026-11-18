"""Private quantity-neutral source kernel; ordinary valued routes remain frozen."""
import uuid
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from access.authorization import current_company, require, visible_branches
from access.services import lock_access
from . import reservations
from .models import CostEpoch, CostPool, CostValueEvent, CostValueLine, StockReservation
from .tracking import check_stockable, position_for, snapshot


def _persist(actor, branch, variant, quantity, request, *, reservation=None, position_id=None, reference='', kind=None, reservation_id=None, owner=None):
    epoch=CostEpoch.objects.filter(opening__branch_id=branch,opening__correction__isnull=True,sealed=True).first()
    if epoch is None:raise ValidationError('لا توجد حقبة تكلفة نافذة ومكتملة.')
    with connection.cursor() as cursor:cursor.execute('SELECT inventory_assert_current_book(%s,NULL,NULL)',[epoch.pk])
    pool=CostPool.objects.select_related('balance','variant__product').filter(epoch=epoch,variant_id=variant).first()
    if pool is None:raise ValidationError('لا توجد تغطية تكلفة معلومة للصنف.')
    balance=pool.balance;variant=pool.variant
    if reservation is None:check_stockable(variant)
    position=position_for(variant,branch,position_id,for_use=reservation is None)
    if reservation is None and (quantity>balance.available or (position and quantity>position.available)):
        raise ValidationError('الكمية تتجاوز المتاح.')
    if reservation and (reservation.cancelled or quantity>reservation.held):raise ValidationError('الكمية تتجاوز المتبقي المحجوز.')
    kind=kind or ('release' if reservation else 'reserve')
    before=dict(version=reservation.version,held=reservation.held,issued=reservation.issued,released=reservation.released) if reservation else None
    sign=-1 if reservation else 1
    rid=reservation.pk if reservation else (reservation_id or uuid.uuid4());event_id=uuid.uuid4()
    plan=dict(company_id=str(current_company().pk),actor_id=str(actor),epoch_id=str(epoch.pk),branch_id=str(branch),
        variant_id=str(variant.pk),pool_id=str(pool.pk),balance_id=balance.pk,quantity=pool.quantity,value=format(pool.value,'.2f'),
        pool_version=pool.version,balance_version=balance.version,reserved=balance.reserved,reserved_after=balance.reserved+sign*quantity,
        position=dict(id=str(position.pk),version=position.version,on_hand=position.on_hand,reserved=position.reserved) if position else None,
        reservation_id=str(rid),event_id=str(event_id),kind=kind,amount=quantity,
        reservation_quantity=reservation.quantity if reservation else quantity,reservation_before=before,
        held_after=reservation.held-quantity if reservation else quantity,issued_after=reservation.issued if reservation else 0,
        released_after=reservation.released+quantity if reservation else 0,reservation_version_after=reservation.version+1 if reservation else 1,
        reference=reservation.reference if reservation else reference,
        variant_snapshot=reservation.variant_snapshot if reservation else snapshot(variant,position),
        operation_key=str(request[0]),payload_digest=request[1],reason=request[2],owner=owner)
    event=CostValueEvent.objects.create(epoch=epoch,reservation_event_id=event_id,reservation_snapshot=plan,
        operation_key=uuid.uuid5(request[0],'reservation-cost'),created_by_id=actor,
        order_event_id=owner['event_id'] if owner else None,order_hold_id=owner['hold_id'] if owner else None)
    CostValueLine.objects.create(event=event,pool=pool,reservation_event_id=event_id,before_quantity=pool.quantity,
        after_quantity=pool.quantity,before_value=pool.value,after_value=pool.value,before_version=pool.version,after_version=pool.version+1)
    if reservation:
        result=reservations._change_reservation(actor,reservation_id=rid,kind=kind,quantity=None if kind=='cancel' else quantity,
            expected_version=reservation.version,operation_key=request[0],reason=request[2],event_id=event_id)
    else:
        result=reservations._reserve_stock(actor,branch_id=branch,variant_id=variant.pk,quantity=quantity,
            operation_key=request[0],reason=request[2],reference=reference,position_id=position_id,reservation_id=rid,event_id=event_id)
    _complete()
    return result


def _complete():
    with connection.cursor() as cursor:
        cursor.execute('SET CONSTRAINTS inventory_value_event_complete IMMEDIATE')
        cursor.execute('SET CONSTRAINTS inventory_value_event_complete DEFERRED')


def _replay(previous):
    if previous and not CostValueEvent.objects.filter(reservation_event=previous,sealed=True).exists():
        raise ValidationError('الحجز السابق غير مغطى بهذا المصدر؛ لا يعاد بناء تاريخه.')
    return previous


@transaction.atomic
def _reserve_valued_stock(actor_id,*,branch_id,variant_id,quantity,operation_key,reason,reference='',position_id=None):
    lock_access();reservations._authorize(actor_id,branch_id,'stock.reserve')
    quantity=reservations._integer(quantity,'الكمية غير صالحة.')
    if not isinstance(reference,str) or len(reference.strip())>100:raise ValidationError('المرجع غير صالح.')
    reference=reference.strip();identity={'position':str(position_id)} if position_id else {}
    request=reservations._request(actor_id,operation_key,reason,kind='reserve',branch=branch_id,variant=variant_id,
        quantity=quantity,reference=reference,**identity)
    if not request[0].int:raise ValidationError('مفتاح الطلب غير صالح.')
    if request[3]:return _replay(request[3])
    return _persist(actor_id,branch_id,variant_id,quantity,request,position_id=position_id,reference=reference)


@transaction.atomic
def _release_valued_stock(actor_id,*,reservation_id,quantity,expected_version,operation_key,reason):
    lock_access()
    require(actor_id,'catalog.read')
    try:
        reservation=StockReservation.objects.filter(branch__in=visible_branches(actor_id,'stock.reserve')).get(pk=reservation_id)
    except (StockReservation.DoesNotExist,ValueError,ValidationError):raise PermissionDenied from None
    reservations._authorize(actor_id,reservation.branch_id,'stock.reserve')
    from sales.models import OrderHold
    if OrderHold.objects.filter(reservation=reservation).exists():raise ValidationError('الحجز مرتبط بطلب؛ استخدم مسار المبيعات.')
    quantity=reservations._integer(quantity,'الكمية غير صالحة.')
    version=reservations._integer(expected_version,'الإصدار غير صالح.',maximum=2147483647)
    request=reservations._request(actor_id,operation_key,reason,kind='release',reservation=reservation.pk,version=version,quantity=quantity,issue_id=None)
    if not request[0].int:raise ValidationError('مفتاح الطلب غير صالح.')
    if request[3]:return _replay(request[3])
    if reservation.version!=version:raise ValidationError('تغير إصدار الحجز.')
    return _persist(actor_id,reservation.branch_id,reservation.variant_id,quantity,request,reservation=reservation,position_id=reservation.position_id)


@transaction.atomic
def _cancel_valued_stock(actor_id,*,reservation_id,expected_version,operation_key,reason):
    lock_access();require(actor_id,'catalog.read')
    try:
        reservation=StockReservation.objects.filter(branch__in=visible_branches(actor_id,'stock.reserve')).get(pk=reservation_id)
    except (StockReservation.DoesNotExist,ValueError,ValidationError):raise PermissionDenied from None
    reservations._authorize(actor_id,reservation.branch_id,'stock.reserve')
    from sales.models import OrderHold
    if OrderHold.objects.filter(reservation=reservation).exists():raise ValidationError('الحجز مرتبط بطلب؛ استخدم مسار المبيعات.')
    version=reservations._integer(expected_version,'الإصدار غير صالح.',maximum=2147483647)
    request=reservations._request(actor_id,operation_key,reason,kind='cancel',reservation=reservation.pk,version=version,quantity=None,issue_id=None)
    if not request[0].int:raise ValidationError('مفتاح الطلب غير صالح.')
    if request[3]:return _replay(request[3])
    if reservation.version!=version:raise ValidationError('تغير إصدار الحجز.')
    return _persist(actor_id,reservation.branch_id,reservation.variant_id,reservation.held,request,reservation=reservation,position_id=reservation.position_id,kind='cancel')
