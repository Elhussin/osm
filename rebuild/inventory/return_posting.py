"""Private atomic return strategy; only the existing business service authorizes it."""
import copy,uuid
from decimal import Decimal,localcontext
from django.core.exceptions import ValidationError
from django.db import connection,transaction
from access.services import lock_access
from finance import journals
from finance.setup_services import account_snapshot,period_snapshot
from sales import returns
from .return_cost import _plan
from .delivery_cost import _context
from .costing import Pool,cents,receive,reverse_restoration,CostError
from .models import CostValueEvent,CostValueLine,CostReturnAllocation,CostPool,StockPosition


def _physical_plan(actor,document,lines,original=None):
    if original:
        source=CostValueEvent.objects.filter(sale_return=original,sealed=True).first()
        if source is None:raise ValidationError('المرتجع الأصلي بلا تكلفة مستردة محفوظة.')
        plan=copy.deepcopy(source.return_snapshot)
        allocations={a.return_line.delivery_line.position:a for a in CostReturnAllocation.objects.filter(
            return_line__document=original).select_related('return_line__delivery_line')}
        for row in plan['rows']:
            if row['stock']:row['reverses_allocation_id']=str(allocations[row['position']].pk)
        plan['original_event_id']=str(source.pk)
    else:
        plan=_plan(actor,document.delivery,lines)
        plan['original_event_id']=None
    epoch,setup,mapped,period,day=_context(document.invoice.branch_id,plan['epoch_id'])
    if day!=document.day:raise ValidationError('تغير تاريخ عملية المرتجع.')
    direction=-1 if original else 1;groups={};positions={}
    for row in plan['rows']:
        if not row['stock']:continue
        pool=CostPool.objects.select_related('balance').get(epoch=epoch,variant_id=row['variant_id']);balance=pool.balance
        group=groups.setdefault(row['variant_id'],dict(variant_id=row['variant_id'],pool_id=str(pool.pk),pool_version=pool.version,
            balance_id=balance.pk,balance_version=balance.version,quantity_before=pool.quantity,value_before=format(pool.value,'.2f'),
            reserved=balance.reserved,quantity=0,cost=Decimal(0),stock_line_count=0))
        group['quantity']+=row['quantity'];group['cost']+=Decimal(row['cost']);group['stock_line_count']+=1
        if row['position_id']:
            physical=StockPosition.objects.get(pk=row['position_id'])
            pg=positions.setdefault(str(physical.pk),dict(id=str(physical.pk),version=physical.version,on_hand=physical.on_hand,
                reserved=physical.reserved,quantity=0,line_count=0))
            pg['quantity']+=row['quantity'];pg['line_count']+=1
    for group in groups.values():
        try:
            before=Pool(group['quantity_before'],cents(group['value_before']))
            after=reverse_restoration(before,quantity=group['quantity'],value=format(group['cost'],'.2f')) if original else receive(before,group['quantity'],format(group['cost'],'.2f'))
        except CostError:raise ValidationError('تعذر استرداد أو تصحيح تكلفة المصدر الأصلية.') from None
        if after.quantity<group['reserved']:raise ValidationError('الكمية المرتجعة محجوزة؛ لا تصححها قبل التسوية.')
        group.update(cost=format(group['cost'],'.2f'),quantity_after=after.quantity,value_after=after.value,
            pool_version_after=group['pool_version']+1,balance_version_after=group['balance_version']+group['stock_line_count'])
    for pg in positions.values():
        if pg['on_hand']+direction*pg['quantity']<pg['reserved']:raise ValidationError('هوية المخزون المرتجع غير متاحة للتصحيح.')
        pg.update(on_hand_after=pg['on_hand']+direction*pg['quantity'],version_after=pg['version']+pg['line_count'])
    plan.update(actor_id=str(actor),sale_return_id=str(document.pk),invoice_id=str(document.invoice_id),branch_id=str(document.invoice.branch_id),
        kind='correction' if original else 'return',return_version=document.sequence-1,operation_key=str(document.operation_key),payload_digest=document.payload_digest,
        reason=document.reason,sequence=document.sequence,day=document.day.isoformat(),setup_id=str(setup.pk),setup_version=setup.version,
        period=period_snapshot(period)|{'id':str(period.pk)},accounts={k:account_snapshot(v)|{'id':str(v.pk)} for k,v in mapped.items()},
        pools=[groups[k] for k in sorted(groups)],positions=[positions[k] for k in sorted(positions)])
    return plan


class _Coverage:
    event=None
    def prepare(self,actor,document,lines,original=None):
        plan=_physical_plan(actor,document,lines,original)
        self.event=CostValueEvent.objects.create(epoch_id=plan['epoch_id'],sale_return=document,return_snapshot=plan,
            reverses_id=plan['original_event_id'],operation_key=uuid.uuid5(document.operation_key,'return-cost'),created_by_id=actor)
        old={str(x.pool_id):x for x in self.event.reverses.lines.all()} if original else {}
        self.value_lines={}
        for g in plan['pools']:
            self.value_lines[g['variant_id']]=CostValueLine.objects.create(event=self.event,pool_id=g['pool_id'],sale_return=document,
                reverses=old.get(g['pool_id']),before_quantity=g['quantity_before'],after_quantity=g['quantity_after'],
                before_value=g['value_before'],after_value=g['value_after'],before_version=g['pool_version'],after_version=g['pool_version_after'])
        self.rows={r['position']:r for r in plan['rows']}
    def bind(self,line):
        row=self.rows[line.delivery_line.position]
        if row['stock']:
            CostReturnAllocation.objects.create(return_line=line,original_allocation_id=row['allocation_id'],
                value_line=self.value_lines[row['variant_id']],quantity=row['quantity'],value=row['cost'],reverses_id=row.get('reverses_allocation_id'))
    def journal(self,actor,document,period):
        plan=self.event.return_snapshot;amount=Decimal(plan['total_cost'])
        if amount:
            old=self.event.reverses.return_posted_entry if self.event.reverses_id else None
            rows=[dict(account_id=r.account_id,debit=r.credit,credit=r.debit,description=r.description,account_snapshot=r.account_snapshot)
                  for r in old.lines.order_by('position')] if old else [dict(account_id=plan['accounts'][role]['id'],
                debit=amount if role=='inventory_asset' else Decimal(0),credit=amount if role=='cogs' else Decimal(0),
                account_snapshot={k:v for k,v in plan['accounts'][role].items() if k!='id'}) for role in ('inventory_asset','cogs')]
            entry=journals._publish(actor,branch_id=document.invoice.branch_id,period=period,entry_date=document.day,
                reference=str(document.pk),description=document.reason,debit=amount,credit=amount,rows=rows,cost_return=self.event,reverses=old)
            request=journals._request(actor,'return_cost_posted',uuid.uuid5(document.operation_key,'return-cost-journal'),document.reason,event=self.event.pk)
            journals._record(actor,'return_cost_posted',request,entry=entry)
    def finish(self,actor,document,period):
        self.journal(actor,document,period)
        journals._check_balance()
        with connection.cursor() as cursor:
            cursor.execute('SET CONSTRAINTS inventory_value_event_complete IMMEDIATE')
            cursor.execute('SET CONSTRAINTS inventory_value_event_complete DEFERRED')


def _receipt(document):
    event=CostValueEvent.objects.filter(sale_return=document,sealed=True).first()
    if event is None:raise ValidationError('المصدر السابق غير مقيم؛ لا يعاد بناء تاريخه.')
    with connection.cursor() as cursor:
        cursor.execute('SET CONSTRAINTS inventory_return_parent_complete IMMEDIATE')
        cursor.execute('SET CONSTRAINTS inventory_return_parent_complete DEFERRED')
        cursor.execute('SELECT inventory_assert_return_history(%s)',[event.pk])
    document.refresh_from_db()
    return document


@transaction.atomic
def _post_valued_return(actor_id,**values):
    with localcontext() as context:
        context.prec=50
        lock_access();coverage=_Coverage();return _receipt(returns._post_sale_return(actor_id,coverage=coverage,**values))


@transaction.atomic
def _reverse_valued_return(actor_id,**values):
    with localcontext() as context:
        context.prec=50
        lock_access();coverage=_Coverage();return _receipt(returns._reverse_sale_return(actor_id,coverage=coverage,**values))
