"""Private stock-neutral order adapter under the existing business authorization."""
import uuid
from django.db import connection,transaction
from access.services import lock_access
from inventory import reservations
from inventory.reservation_coverage import _persist
from . import orders
from .models import OrderHold


class _Coverage:
    def __init__(self):self.event_id=uuid.uuid4()

    def context(self,order,revision,hold,request):
        return dict(event_id=str(self.event_id),hold_id=hold.pk,order_id=str(order.pk),revision_id=str(revision.pk),
            position=hold.position,before_version=order.version,before_state=order.state,
            confirmed_quote_id=str(order.confirmed_quote_id) if order.confirmed_quote_id else None,
            operation_key=str(request[0]),payload_digest=request[1],reason=request[2])

    def reserve(self,actor,order,revision,index,variant,key,request):
        # The ordinary order service already authorized this current business action.
        # Both future stock/event FKs are deferred and required at transaction completion.
        rid=uuid.uuid4();hold=OrderHold.objects.create(revision=revision,position=index+1,reservation_id=rid)
        amount=revision.quote.payload['rows'][index]['quantity'];position=revision.positions[index]
        identity={'position':str(position)} if position else {}
        reference='SALE-'+str(order.pk)
        child=reservations._request(actor,key,request[2],kind='reserve',branch=order.branch_id,
            variant=variant.pk,quantity=amount,reference=reference,**identity)
        _persist(actor,order.branch_id,variant.pk,amount,child,position_id=position,reference=reference,
            reservation_id=rid,owner=self.context(order,revision,hold,request))

    def cancel(self,actor,order,revision,hold,request):
        reservation=hold.reservation;key=uuid.uuid5(request[0],'release-'+str(hold.position))
        child=reservations._request(actor,key,request[2],kind='cancel',reservation=reservation.pk,
            version=reservation.version,quantity=None,issue_id=None)
        _persist(actor,order.branch_id,reservation.variant_id,reservation.held,child,reservation=reservation,
            position_id=reservation.position_id,kind='cancel',owner=self.context(order,revision,hold,request))


@transaction.atomic
def _act_on_valued_order(actor_id,*,order_id,action,expected_version,operation_key,reason):
    lock_access();coverage=_Coverage()
    result=orders._act_on_order(actor_id,order_id=order_id,action=action,expected_version=expected_version,
        operation_key=operation_key,reason=reason,coverage=coverage)
    with connection.cursor() as cursor:
        if result.pk==coverage.event_id:
            for name in ('sales_order_complete','sales_order_hold_scope','inventory_order_source_complete','inventory_order_event_coverage'):
                cursor.execute(f'SET CONSTRAINTS {name} IMMEDIATE')
                cursor.execute(f'SET CONSTRAINTS {name} DEFERRED')
        # Recovery checks immutable facts, not obsolete current order readiness/state.
        cursor.execute('SELECT inventory_assert_order_receipt(%s)',[result.pk])
    return result
