"""Reconcile immutable reservation coverage without reading current stock."""
from decimal import Decimal


def matches(event,lines):
    try:
        snap=event.reservation_snapshot;source=event.reservation_event
        if len(lines)!=1 or not isinstance(snap,dict):return False
        line=lines[0]
        if event.order_event_id:
            owner=snap['owner'];parent=event.order_event;hold=event.order_hold
            if not (str(parent.pk)==owner['event_id'] and hold.pk==owner['hold_id']
                and str(parent.order_id)==owner['order_id'] and str(hold.revision_id)==owner['revision_id']
                and hold.reservation_id==source.reservation_id and hold.position==owner['position']
                and parent.version==owner['before_version']+1 and parent.created_by_id==event.created_by_id
                and parent.kind==('confirmed' if source.kind=='reserve' else 'cancelled')
                and str(parent.operation_key)==owner['operation_key'] and parent.payload_digest==owner['payload_digest']
                and parent.reason==owner['reason']==source.reason):return False
        elif event.order_hold_id is not None:return False
        return (source.kind in ('reserve','release','cancel') and source.kind==snap['kind']
            and str(source.pk)==snap['event_id'] and str(source.reservation_id)==snap['reservation_id']
            and source.quantity==snap['amount'] and source.version==snap['reservation_version_after']
            and source.held_after==snap['held_after'] and source.issued_after==snap['issued_after'] and source.released_after==snap['released_after']
            and source.created_by_id==event.created_by_id and str(source.created_by_id)==snap['actor_id']
            and str(source.operation_key)==snap['operation_key'] and source.payload_digest==snap['payload_digest'] and source.reason==snap['reason']
            and source.reverses_id is None and event.reverses_id is None and str(event.epoch_id)==snap['epoch_id']
            and line['reservation_event_id']==source.pk and str(line['pool_id'])==snap['pool_id']
            and line['delivery_id'] is None and line['empty_source_id'] is None and line['source_line__opening_id'] is None and line['reverses_id'] is None
            and line['before_quantity']==line['after_quantity']==snap['quantity']
            and line['before_value']==line['after_value']==Decimal(snap['value'])
            and line['before_version']==snap['pool_version'] and line['after_version']==snap['pool_version']+1)
    except (KeyError,TypeError,ValueError,ArithmeticError,AttributeError):return False
