"""Private valued-delivery kernel. No HTTP/cutover switch or imported cost proof."""
import copy,uuid
from decimal import Decimal
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,transaction
from access.services import lock_access,audit
from finance import journals
from finance.setup_services import account_snapshot,period_snapshot
from sales import deliveries
from sales.models import SaleDelivery,SaleDeliveryLine
from sales.taxes import _request
from inventory.reservations import _change_reservation
from .models import CostValueEvent,CostValueLine,CostDeliveryAllocation,StockBalance,StockPosition
from .delivery_cost import _prepare_sale_delivery_cost,_context
from .costing import Pool,cents,receive,CostError


def _journal(actor,event,reason):
    snap=event.delivery_snapshot;amount=Decimal(snap['total_cost'])
    if not amount:return
    original=event.reverses.posted_entry if event.reverses_id else None
    if original:
        rows=[dict(account_id=r.account_id,debit=r.credit,credit=r.debit,description=r.description,account_snapshot=r.account_snapshot)
              for r in original.lines.order_by('position')]
    else:
        rows=[dict(account_id=snap['accounts'][role]['id'],debit=amount if side=='debit' else Decimal(0),
            credit=amount if side=='credit' else Decimal(0),account_snapshot={k:v for k,v in snap['accounts'][role].items() if k!='id'})
            for role,side in (('cogs','debit'),('inventory_asset','credit'))]
    period=journals._open_period(snap['day'])
    entry=journals._publish(actor,branch_id=snap['branch_id'],period=period,entry_date=snap['day'],reference=str(event.delivery_id),
        description=reason,debit=amount,credit=amount,rows=rows,cost_delivery=event,reverses=original)
    req=journals._request(actor,'delivery_cost_posted',uuid.uuid5(event.operation_key,'journal'),reason,event=event.pk)
    journals._record(actor,'delivery_cost_posted',req,entry=entry)


def _persist(actor,invoice,request,plan,original=None):
    delivery=SaleDelivery.objects.create(invoice=invoice,reverses=original,created_by_id=actor,operation_key=request[0],
        payload_digest=request[1],reason=request[2])
    event=CostValueEvent.objects.create(epoch_id=plan['epoch_id'],delivery=delivery,
        reverses=original.cost_event if original else None,delivery_snapshot=plan,
        operation_key=uuid.uuid5(request[0],'cost-event'),created_by_id=actor)
    old_lines={str(r.pool_id):r for r in event.reverses.lines.all()} if original else {}
    value_lines={}
    for group in plan['pools']:
        value_lines[group['variant_id']]=CostValueLine.objects.create(event=event,pool_id=group['pool_id'],delivery=delivery,
            reverses=old_lines.get(group['pool_id']),before_quantity=group['quantity_before'],after_quantity=group['quantity_after'],
            before_value=group['value_before'],after_value=group['value_after'],before_version=group['pool_version'],after_version=group['pool_version_after'])
    originals={r.position:r for r in original.lines.select_related('cost_allocation','stock_event').all()} if original else {}
    legs=[]
    for row in plan['rows']:
        event_id=uuid.uuid4() if row['stock'] else None
        line=SaleDeliveryLine.objects.create(delivery=delivery,position=row['position'],quantity=row['quantity'],stock_event_id=event_id)
        if row['stock']:
            CostDeliveryAllocation.objects.create(delivery_line=line,value_line=value_lines[row['variant_id']],quantity=row['quantity'],
                value=row['cost'],reverses=originals[row['position']].cost_allocation if original else None)
            legs.append((row,event_id))
    for row,event_id in legs:
        _change_reservation(actor,reservation_id=row['reservation_id'],kind='reverse_issue' if original else 'issue',
            expected_version=row['reservation_version'],quantity=None if original else row['quantity'],
            issue_id=originals[row['position']].stock_event_id if original else None,event_id=event_id,
            operation_key=uuid.uuid5(request[0],'delivery-line-'+str(row['position'])),reason=request[2])
    _journal(actor,event,request[2]);audit(actor,'sales.delivery.reversed' if original else 'sales.delivery.created',delivery.pk)
    deliveries._complete()
    journals._check_balance()
    with connection.cursor() as cursor:
        cursor.execute('SET CONSTRAINTS inventory_value_event_complete IMMEDIATE')
        cursor.execute('SET CONSTRAINTS inventory_value_event_complete DEFERRED')
    delivery.refresh_from_db();return delivery


@transaction.atomic
def _deliver_valued_sale(actor_id,*,invoice_id,lines,operation_key,reason):
    lock_access();invoice=deliveries._invoice(actor_id,invoice_id);selected=deliveries._lines(lines)
    request=_request(actor_id,operation_key,reason,kind='sale_delivery',invoice_id=str(invoice.pk),lines=selected)
    if request[0].int==0:raise ValidationError('مفتاح العملية غير صالح.')
    previous=deliveries._prior(request)
    if previous:
        if not CostValueEvent.objects.filter(delivery=previous,sealed=True).exists():raise ValidationError('المصدر السابق غير مقيم؛ لا تعاد كتابة تاريخه.')
        return previous
    plan=_prepare_sale_delivery_cost(actor_id,invoice_id=invoice.pk,lines=selected)|{'kind':'issue'}
    return _persist(actor_id,invoice,request,plan)


def _reverse_plan(actor,original,invoice):
    from .models import CostPool
    from sales.returns import active_returns
    if original.reverses_id or SaleDelivery.objects.filter(reverses=original).exists() or active_returns(invoice.pk).filter(delivery=original).exists():
        raise ValidationError('لا يمكن تصحيح مصدر مصحح أو ذي مرتجعات نافذة.')
    source=CostValueEvent.objects.filter(delivery=original,sealed=True).first()
    if source is None:raise ValidationError('التسليم الأصلي بلا تكلفة محفوظة؛ لا تستخدم تكلفة حالية بديلة.')
    epoch,setup,mapped,period,day=_context(invoice.branch_id,source.epoch_id)
    plan=copy.deepcopy(source.delivery_snapshot)
    plan.update(actor_id=str(actor),kind='reverse',day=day.isoformat(),order_version=invoice.order.version,
        accounts={k:account_snapshot(v)|{'id':str(v.pk)} for k,v in mapped.items()},period=period_snapshot(period)|{'id':str(period.pk)})
    holds={h.position:h.reservation for h in invoice.order_revision.holds.select_related('reservation')}
    positions={};groups={}
    for row in plan['rows']:
        if not row['stock']:continue
        hold=holds[row['position']];row.update(reservation_version=hold.version,held=hold.held,issued=hold.issued,released=hold.released,cancelled=hold.cancelled)
        if hold.position_id:
            position=StockPosition.objects.get(pk=hold.position_id)
            row.update(position_version=position.version,position_on_hand=position.on_hand,position_reserved=position.reserved)
            pg=positions.setdefault(str(position.pk),dict(id=str(position.pk),version=position.version,on_hand=position.on_hand,
                reserved=position.reserved,quantity=0,line_count=0));pg['quantity']+=row['quantity'];pg['line_count']+=1
        group=groups.setdefault(row['variant_id'],dict(quantity=0,cost=Decimal(0),stock_line_count=0))
        group['quantity']+=row['quantity'];group['cost']+=Decimal(row['cost']);group['stock_line_count']+=1
    for variant,g in groups.items():
        pool=CostPool.objects.get(epoch=epoch,variant_id=variant);balance=StockBalance.objects.get(pk=pool.balance_id)
        if (pool.quantity,pool.reserved,pool.balance_version)!=(balance.on_hand,balance.reserved,balance.version):raise ValidationError('تغيرت مطابقة الرصيد والتكلفة.')
        try:after=receive(Pool(pool.quantity,cents(format(pool.value,'.2f'))),g['quantity'],format(g['cost'],'.2f'))
        except CostError as error:raise ValidationError('تجاوز تصحيح التكلفة سعة الرصيد.') from error
        g.update(variant_id=variant,pool_id=str(pool.pk),pool_version=pool.version,quantity_before=pool.quantity,value_before=format(pool.value,'.2f'),
            balance_id=balance.pk,balance_version=balance.version,reserved=balance.reserved,cost=format(g['cost'],'.2f'),
            quantity_after=after.quantity,value_after=after.value,reserved_after=balance.reserved,pool_version_after=pool.version+1,
            balance_version_after=balance.version+g['stock_line_count'])
    for pg in positions.values():pg.update(on_hand_after=pg['on_hand']+pg['quantity'],reserved_after=pg['reserved'],version_after=pg['version']+pg['line_count'])
    plan.update(pools=[groups[k] for k in sorted(groups)],positions=[positions[k] for k in sorted(positions)],
        journal=[dict(account_id=r['account_id'],debit=r['credit'],credit=r['debit']) for r in plan['journal']])
    return plan


@transaction.atomic
def _reverse_valued_delivery(actor_id,*,delivery_id,operation_key,reason):
    lock_access()
    try:original=SaleDelivery.objects.filter(invoice__in=deliveries.invoices_for(actor_id)).get(pk=delivery_id)
    except (SaleDelivery.DoesNotExist,ValueError,ValidationError):raise PermissionDenied from None
    invoice=deliveries._invoice(actor_id,original.invoice_id,True)
    request=_request(actor_id,operation_key,reason,kind='reverse_delivery',delivery_id=str(original.pk))
    if request[0].int==0:raise ValidationError('مفتاح العملية غير صالح.')
    previous=deliveries._prior(request)
    if previous:
        if not CostValueEvent.objects.filter(delivery=previous,sealed=True).exists():raise ValidationError('التصحيح السابق غير مقيم.')
        return previous
    return _persist(actor_id,invoice,request,_reverse_plan(actor_id,original,invoice),original)
