from decimal import Decimal
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,transaction
from django.utils import timezone
from access.authorization import require
from inventory.costing import Pool,cents,receive,CostError
from inventory.models import CostPool
from finance.journal_money import normalize_lines
from sales.posting_amounts import posting_lines
from .deliveries import _access
from .collections import net_collected
from .models import TradeDelivery,TradeInvoice
from .return_amounts import review_values
from .positions import returned_quantities,returned_by_line,refunded_credit


def _inverse_rows(rows):return [dict(account_code=r['account_code'],debit=r['credit'],credit=r['debit']) for r in rows]


@transaction.atomic
def review_return(actor,*,branch_id,customer_id,delivery_id,quantity):
    # Resolve all read privileges before source lookup; no current write privileges needed.
    _access(actor,branch_id,customer_id);require(actor,'trade_return.review',[branch_id])
    try:delivery=TradeDelivery.objects.select_related('invoice__commitment__revision','invoice__mapping','stock_event__cost_event','stock_event__reservation').get(pk=delivery_id,
        branch_id=branch_id,invoice__commitment__order__customer_id=customer_id,reverses__isnull=True)
    except (TradeDelivery.DoesNotExist,ValueError,ValidationError):raise PermissionDenied from None
    if TradeDelivery.objects.filter(reverses=delivery).exists() or TradeInvoice.objects.filter(reverses_id=delivery.invoice_id).exists():raise ValidationError('التسليم أو الفاتورة مصححان؛ لا معاينة مرتجع لهذا المصدر.')
    from inventory.reservations import _integer
    quantity=_integer(quantity,'كمية المرتجع عدد صحيح موجب.')
    invoice=delivery.invoice;source=delivery.stock_event.cost_event
    if not source.sealed:raise ValidationError('التسليم بلا مصدر تكلفة مختوم.')
    with connection.cursor() as cursor:cursor.execute('SELECT inventory_assert_issue_history(%s)',[source.pk])
    prior_line,prior_delivery=returned_quantities(delivery)
    values=review_values(invoice.commitment.revision.snapshot,{key:format(getattr(invoice,field),'.2f') for key,field in (('net','net'),('vat','vat'),('payable','payable'),('payable_rounding','rounding'))},
        line_position=delivery.line_position,delivery_quantity=delivery.quantity,delivery_cost=format(delivery.total_cost,'.2f'),quantity=quantity,paid=format(net_collected(invoice.pk),'.2f'),prior_line_quantity=prior_line,prior_delivery_quantity=prior_delivery,consumed=returned_by_line(invoice.pk),refunded=format(refunded_credit(invoice.pk),'.2f'))
    try:pool=CostPool.objects.select_related('balance').get(epoch=source.epoch,epoch__sealed=True,epoch__opening__correction__isnull=True,variant_id=delivery.variant_id)
    except CostPool.DoesNotExist:raise ValidationError('رصيد التكلفة الحالي غير متاح.') from None
    balance=pool.balance
    if (pool.quantity,pool.reserved,pool.balance_version)!=(balance.on_hand,balance.reserved,balance.version):raise ValidationError('رصيد الكمية لا يطابق دفتر التكلفة.')
    try:after=receive(Pool(pool.quantity,cents(format(pool.value,'.2f'))),quantity,values['cost'])
    except CostError:raise ValidationError('تعذر حساب استعادة التكلفة الأصلية.') from None
    original_lines=list(invoice.posted_entry.lines.order_by('position'))
    accounts={}
    for role in ('receivable','revenue','vat_payable','rounding'):
        account_id=getattr(invoice.mapping,role+'_id')
        saved=next((r.account_snapshot for r in original_lines if r.account_id==account_id),None) or invoice.mapping.snapshot.get(role)
        accounts[role]=saved
    amount=values['amounts'];totals=dict(net=amount['net'],vat=amount['vat'],payable=amount['credit'],payable_rounding=amount['rounding'])
    financial=[];financial_total='0.00'
    if any(Decimal(v) for v in totals.values()):
        codes={key:row['code'] if row else None for key,row in accounts.items()}
        try:financial,debit,credit=posting_lines(totals,codes)
        except (KeyError,TypeError):raise ValidationError('حسابات الفاتورة الأصلية لا تكفي لمراجعة المرتجع.') from None
        financial=_inverse_rows(financial);financial_total=format(debit,'.2f')
    cost_rows=[]
    if Decimal(values['cost']):
        original_cost=source.issue_posted_entry
        cost_rows=[dict(account_code=r.account_snapshot['code'],debit=values['cost'] if r.credit else '0.00',credit=values['cost'] if r.debit else '0.00') for r in original_cost.lines.order_by('position')]
        cost_rows,_,_=normalize_lines(cost_rows)
    # DTO only: selected source identity, amounts and original account codes. No raw snapshots/credit limit.
    return dict(branch_id=branch_id,customer_id=customer_id,delivery_id=delivery.pk,invoice_id=invoice.pk,sku=delivery.snapshot['sku'],product=delivery.snapshot['product'],
        tracking=delivery.snapshot.get('tracking',{}),delivered_quantity=delivery.quantity,quantity=quantity,day=timezone.localdate(),values=values,
        pool_before=dict(quantity=pool.quantity,value=format(pool.value,'.2f')),pool_after=dict(quantity=after.quantity,value=after.value),financial_lines=financial,
        financial_total=financial_total,cost_lines=cost_rows,line_before=prior_line,delivery_before=prior_delivery,can_post=False,stock_effects=False,financial_effects=False)
