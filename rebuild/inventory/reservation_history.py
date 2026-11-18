"""Reconcile immutable reservation coverage without reading current stock."""
from decimal import Decimal


def matches(event,lines):
    try:
        snap=event.reservation_snapshot;source=event.reservation_event
        if len(lines)!=1 or not isinstance(snap,dict):return False
        line=lines[0]
        return (source.kind in ('reserve','release') and source.kind==snap['kind']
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
