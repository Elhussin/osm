"""Saved-source reconciliation only: never query current stock/catalog or grant writes."""
from decimal import Decimal
from django.core.exceptions import ObjectDoesNotExist


def matches(event,lines,events_by_id,lines_by_event):
    try:
        delivery=event.delivery;snap=event.delivery_snapshot
        if not delivery.sealed or delivery.created_by_id!=event.created_by_id:return False
        original=events_by_id.get(event.reverses_id) if event.reverses_id else None
        if bool(delivery.reverses_id)!=bool(original) or (original and (not original.sealed or original.delivery_id!=delivery.reverses_id or original.epoch_id!=event.epoch_id)):return False
        rows={r['position']:r for r in snap['rows']};groups={g['pool_id']:g for g in snap['pools']}
        actual=list(delivery.lines.all())
        if len(rows)!=len(actual) or len(groups)!=len(lines):return False
        total=Decimal(0)
        for line in lines:
            group=groups[str(line['pool_id'])]
            if line['delivery_id']!=delivery.pk or line['empty_source_id'] is not None or line['source_line__opening_id'] is not None:return False
            if tuple(line[k] for k in ('before_quantity','after_quantity','before_value','after_value','before_version','after_version'))!=(
                group['quantity_before'],group['quantity_after'],Decimal(group['value_before']),Decimal(group['value_after']),group['pool_version'],group['pool_version_after']):return False
            if original:
                if not any(l['id']==line['reverses_id'] and l['pool_id']==line['pool_id'] for l in lines_by_event.get(original.pk,[])):return False
            elif line['reverses_id'] is not None:return False
            members=[r for r in rows.values() if r.get('variant_id')==group['variant_id']]
            cost=sum((Decimal(r['cost']) for r in members),Decimal(0));qty=sum(r['quantity'] for r in members)
            sign=1 if original else -1
            if line['after_quantity']-line['before_quantity']!=sign*qty or line['after_value']-line['before_value']!=sign*cost:return False
            total+=cost
        if total!=Decimal(snap['total_cost']):return False
        for line in actual:
            r=rows[line.position]
            if line.quantity!=r['quantity']:return False
            if not r['stock']:
                if line.stock_event_id or hasattr(line,'cost_allocation'):return False
                continue
            event_row=line.stock_event;movement=event_row.movement
            sign=1 if original else -1
            if str(event_row.reservation_id)!=r['reservation_id'] or event_row.version!=r['reservation_version']+1 or event_row.quantity!=line.quantity:return False
            if event_row.kind!=('reverse_issue' if original else 'issue') or event_row.created_by_id!=event.created_by_id:return False
            if movement.delta!=sign*line.quantity or str(movement.branch_id)!=snap['branch_id'] or str(movement.variant_id)!=r['variant_id'] or (str(movement.position_id) if movement.position_id else None)!=r['position_id']:return False
            alloc=line.cost_allocation
            group=groups[str(alloc.value_line.pool_id)]
            prior_qty=sum(x['quantity'] for x in rows.values() if x.get('variant_id')==r['variant_id'] and x['position']<line.position)
            expected_before=group['quantity_before']+sign*prior_qty
            if movement.before!=expected_before or movement.after!=expected_before+sign*line.quantity:return False
            if movement.reserved_after!=group['reserved']-(prior_qty+line.quantity if sign==-1 else 0):return False
            if movement.variant_snapshot.get('sku')!=r['sku'] or movement.variant_snapshot.get('unit')!=r['unit']:return False
            if event_row.held_after!=r['held']-(line.quantity if sign==-1 else 0) or event_row.issued_after!=r['issued']-sign*line.quantity or event_row.released_after!=r['released']+(line.quantity if sign==1 else 0):return False
            if alloc.value_line.event_id!=event.pk or alloc.quantity!=line.quantity or alloc.value!=Decimal(r['cost']):return False
            if original:
                original_line=next(l for l in original.delivery.lines.all() if l.position==line.position)
                old=original_line.cost_allocation
                if event_row.reverses_id!=original_line.stock_event_id:return False
                if alloc.reverses_id!=old.pk or old.value!=alloc.value or old.quantity!=alloc.quantity:return False
            elif alloc.reverses_id or event_row.reverses_id:return False
        return True
    except (KeyError,TypeError,ValueError,AttributeError,ObjectDoesNotExist,StopIteration,ArithmeticError):return False
