"""Readonly source-aware sale delivery cost plan; never issues stock or posts."""
import hashlib
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection, transaction
from django.db.models import Sum
from django.utils import timezone
from access.authorization import current_company,require,visible_branches
from access.services import lock_access
from finance.journals import _accounts
from finance.models import AccountingPeriod
from finance.setup_services import account_snapshot,period_snapshot
from sales.deliveries import _lines
from sales.invoices import invoices_for
from sales.models import InvoiceReversal,SaleDeliveryLine
from sales.payments import outstanding
from .cost_book import _uuid,_epoch_detail
from .cost_setup import _branch
from .empty_coverage import _canonical
from .models import CostEpoch,CostPool,CostSetupRevision,StockBalance
from .costing import Pool,issue,money,cents,returned_value,CostError
from .tracking import STOCK_KINDS,position_for


@transaction.atomic
def review_sale_delivery_cost(actor_id,*,branch_id,epoch_id,invoice_id,lines,expected_snapshot=None):
    lock_access();require(actor_id,'catalog.read');branch=_branch(actor_id,branch_id)
    for action in ('invoice.read','invoice.confirm','stock.read','stock.issue','ledger.post'):
        require(actor_id,action,[branch.pk])
    invoice=_invoice_source(actor_id,invoice_id,branch.pk)
    return _review_result(_plan(actor_id,invoice,epoch_id,lines),expected_snapshot)


def _invoice_source(actor_id,invoice_id,branch_id=None):
    """Only visible AND currently confirmable invoice branches before source read."""
    query=invoices_for(actor_id).filter(branch__in=visible_branches(actor_id,'invoice.confirm'))
    if branch_id is not None:query=query.filter(branch_id=branch_id)
    invoice=query.filter(pk=_uuid(invoice_id)).select_related('order','order_revision__quote').only(
        'id','order_id','order_revision_id','branch_id','currency','snapshot_digest','payable',
        'order__state','order__version','order_revision__quote_id','order_revision__quote__payload').first()
    if invoice is None:raise PermissionDenied
    return invoice


@transaction.atomic
def _prepare_sale_delivery_cost(actor_id,*,invoice_id,lines):
    """Private future writer input, freshly business-authorized, never a receipt.

    Contains confidential cost/account data. Keep inside the owning service;
    public business responses must use the redacted readiness shell below.
    Does not authorize a writer or bypass any opening/SQL/fiscal fence.
    """
    lock_access()
    invoice=_invoice_source(actor_id,invoice_id)
    epoch=CostEpoch.objects.filter(opening__branch_id=invoice.branch_id,
        opening__correction__isnull=True,sealed=True).first()
    if epoch is None:raise ValidationError('دفتر تكلفة التسليم غير متاح.')
    return _plan(actor_id,invoice,epoch.pk,lines)


@transaction.atomic
def delivery_cost_readiness(actor_id,*,invoice_id,lines):
    """Business-scoped readonly facts, with no costs, source hash or authority."""
    try:plan=_prepare_sale_delivery_cost(actor_id,invoice_id=invoice_id,lines=lines)
    except ValidationError:
        raise ValidationError('مراجعة التسليم غير متاحة؛ يلزم مراجعة البيانات والإعدادات.') from None
    return dict(invoice_id=plan['invoice_id'],branch_id=plan['branch_id'],
        lines=[dict(position=row['position'],quantity=row['quantity']) for row in plan['rows']],
        can_deliver=False,can_post=False,stock_effects=False,journal_effects=False)


def _plan(actor_id,invoice,epoch_id,lines):
    """Shared exact planner. Caller owns current authorization and AccessLock."""
    if not connection.in_atomic_block:raise RuntimeError('Delivery cost plan requires a fenced transaction.')
    branch_id=invoice.branch_id;epoch_key=_uuid(epoch_id)
    selected=_lines(lines)
    if invoice.currency!='SAR' or invoice.order.state!='confirmed' or InvoiceReversal.objects.filter(invoice=invoice).exists() or outstanding(invoice)!=0:
        raise ValidationError('يلزم مستند مؤكد غير معكوس ومسدد بالكامل قبل مراجعة تكلفة التسليم.')
    epoch,setup,mapped,period,day=_context(branch_id,epoch_key)
    payload=invoice.order_revision.quote.payload
    holds={h.position:h.reservation for h in invoice.order_revision.holds.select_related('reservation__variant__product')
        .defer('reservation__variant__base_price')}
    used=dict(SaleDeliveryLine.objects.filter(delivery__invoice=invoice,delivery__reverses__isnull=True)
        .values('position').annotate(total=Sum('quantity')).values_list('position','total'))
    variant_ids={holds[r['position']].variant_id for r in selected if r['position'] in holds}
    balances={b.variant_id:b for b in StockBalance.objects.filter(branch_id=branch_id,variant_id__in=variant_ids)}
    pools={p.variant_id:p for p in CostPool.objects.filter(epoch=epoch,variant_id__in=variant_ids)}
    rows=[];groups={};physical_groups={};position_cache={}
    for item in selected:
        pos,quantity=item['position'],item['quantity']
        if pos>len(payload['rows']) or quantity+used.get(pos,0)>payload['rows'][pos-1]['quantity']:
            raise ValidationError('كمية التسليم تتجاوز الباقي من البند.')
        catalog=payload['sources'][pos-1]['catalog'];hold=holds.get(pos)
        if hold is None:
            from catalog.models import Variant
            try:variant=Variant.objects.only('product_id','product__kind').select_related('product').get(pk=catalog['variant_id'])
            except Variant.DoesNotExist:raise ValidationError('الصنف غير متاح للمراجعة.') from None
            if variant.product.kind in STOCK_KINDS:raise ValidationError('بند مخزني بلا مصدر حجز مطابق.')
            rows.append(dict(position=pos,quantity=quantity,sku=catalog['sku'],stock=False,cost=None))
            continue
        variant=hold.variant
        if hold.branch_id!=branch_id or str(hold.variant_id)!=catalog['variant_id'] or variant.unit!=catalog['unit'] \
          or hold.cancelled or hold.held<quantity or not variant.active or not variant.product.active:
            raise ValidationError('الحجز أو الصنف أو الوحدة لم تعد صالحة للتسليم.')
        identity=(variant.pk,hold.position_id)
        if identity not in position_cache:
            position_cache[identity]=position_for(variant,branch_id,hold.position_id,for_use=True,lock=False)
        physical=position_cache[identity]
        balance=balances.get(variant.pk);pool=pools.get(variant.pk)
        if balance is None or pool is None or (pool.quantity,pool.reserved,pool.balance_version)!=(balance.on_hand,balance.reserved,balance.version):
            raise ValidationError('الرصيد يحتاج مصدر تكلفة مطابقًا؛ لا تستخدم سعر البيع أو صفرًا بديلًا.')
        if physical and (physical.on_hand<quantity or physical.reserved<quantity):raise ValidationError('كمية هوية التتبع أو حجزها لا تكفي.')
        group=groups.setdefault(str(variant.pk),dict(variant_id=str(variant.pk),pool_id=str(pool.pk),pool_version=pool.version,
            quantity_before=pool.quantity,value_before=format(pool.value,'.2f'),balance_id=balance.pk,balance_version=balance.version,
            reserved=balance.reserved,quantity=0,stock_line_count=0))
        group['quantity']+=quantity;group['stock_line_count']+=1
        if physical:
            pg=physical_groups.setdefault(str(physical.pk),dict(id=str(physical.pk),version=physical.version,
                on_hand=physical.on_hand,reserved=physical.reserved,quantity=0,line_count=0))
            pg['quantity']+=quantity;pg['line_count']+=1
        rows.append(dict(position=pos,quantity=quantity,sku=catalog['sku'],stock=True,variant_id=str(variant.pk),
            variant_version=variant.version,product_version=variant.product.version,unit=variant.unit,
            reservation_id=str(hold.pk),reservation_version=hold.version,held=hold.held,issued=hold.issued,released=hold.released,cancelled=hold.cancelled,
            position_id=str(physical.pk) if physical else None,position_version=physical.version if physical else None,
            position_on_hand=physical.on_hand if physical else None,position_reserved=physical.reserved if physical else None))
    total=0
    for key,group in sorted(groups.items()):
        if group['quantity']>group['reserved']:raise ValidationError('مجموع التسليم يتجاوز الحجز الحالي.')
        try:result=issue(Pool(group['quantity_before'],cents(group['value_before'])),group['quantity'])
        except CostError as error:raise ValidationError('تعذرت مراجعة رصيد التكلفة.') from error
        group.update(cost=result.value,quantity_after=result.after.quantity,value_after=result.after.value,
            reserved_after=group['reserved']-group['quantity'],pool_version_after=group['pool_version']+1,
            balance_version_after=group['balance_version']+group['stock_line_count'])
        total+=result.cents;previous=0
        for row in [r for r in rows if r.get('variant_id')==key]:
            row['cost']=returned_value(source_quantity=group['quantity'],source_value=result.value,
                quantity=row['quantity'],previously_returned=previous);previous+=row['quantity']
    for pg in physical_groups.values():
        if pg['quantity']>min(pg['on_hand'],pg['reserved']):raise ValidationError('مجموع تسليم هوية التتبع يتجاوز الكمية أو الحجز.')
        pg.update(on_hand_after=pg['on_hand']-pg['quantity'],reserved_after=pg['reserved']-pg['quantity'],version_after=pg['version']+pg['line_count'])
    try:total_value=money(total)
    except CostError as error:raise ValidationError('تكلفة التسليم تتجاوز سعة القيد.') from error
    journal=[] if not total else [dict(account_id=str(mapped[role].pk),debit=total_value if side=='debit' else '0.00',
        credit=total_value if side=='credit' else '0.00') for role,side in (('cogs','debit'),('inventory_asset','credit'))]
    snapshot=dict(company_id=str(current_company().pk),actor_id=str(actor_id),branch_id=str(branch_id),epoch_id=str(epoch.pk),
        opening_id=str(epoch.opening_id),invoice_id=str(invoice.pk),invoice_digest=invoice.snapshot_digest,
        order_version=invoice.order.version,order_revision_id=str(invoice.order_revision_id),paid=True,day=day.isoformat(),
        setup_id=str(setup.pk),setup_version=setup.version,period=period_snapshot(period)|{'id':str(period.pk)},
        accounts={role:account_snapshot(account)|{'id':str(account.pk)} for role,account in mapped.items()},
        rows=rows,pools=[groups[k] for k in sorted(groups)],positions=[physical_groups[k] for k in sorted(physical_groups)],
        total_cost=total_value,journal=journal)
    return snapshot


def _review_result(snapshot,expected_snapshot):
    raw=_canonical(snapshot)
    if expected_snapshot is not None and (type(expected_snapshot) is not dict or _canonical(expected_snapshot)!=raw):
        raise ValidationError('تغيرت مصادر أو إصدارات مراجعة التسليم؛ أعد المراجعة.')
    return dict(snapshot=snapshot,fingerprint=hashlib.sha256(raw.encode()).hexdigest(),can_deliver=False,can_post=False,
        stock_effects=False,journal_effects=False)


def _context(branch_id,epoch_id):
    epoch=CostEpoch.objects.filter(pk=epoch_id,opening__branch_id=branch_id,opening__correction__isnull=True,sealed=True).first()
    if epoch is None:raise PermissionDenied
    book=_epoch_detail(branch_id,epoch.pk)
    if not all(book[k] for k in ('source_match','pool_match','ledger_match')):
        raise ValidationError('دفتر التكلفة لا يطابق مصادره وقيوده.')
    day=timezone.localdate()
    setup=CostSetupRevision.objects.filter(branch_id=branch_id).select_related('inventory_asset','cogs').order_by('-version').first()
    if not setup or setup.pk!=epoch.opening.setup_id or setup.method!='moving_average' or setup.state!='configured' or setup.effective_on>day:
        raise ValidationError('يلزم إعداد تكلفة نافذ مطابق للحقبة.')
    codes={role:getattr(setup,role).code if getattr(setup,role) else None for role in ('inventory_asset','cogs')}
    if None in codes.values() or len(set(codes.values()))!=2:raise ValidationError('حسابا المخزون والتكلفة مطلوبان ومستقلان.')
    accounts=_accounts([{'account_code':code} for code in codes.values()])
    mapped={role:accounts[code] for role,code in codes.items()}
    if any((mapped[role].kind,mapped[role].normal_side)!=expected for role,expected in
           (('inventory_asset',('asset','debit')),('cogs',('expense','debit')))):
        raise ValidationError('تصنيف حسابات المخزون والتكلفة غير صالح.')
    period=AccountingPeriod.objects.filter(starts_on__lte=day,ends_on__gte=day).exclude(state='void').first()
    if period is None or period.state!='open':raise ValidationError('تاريخ التسليم يحتاج فترة مالية مفتوحة.')
    return epoch,setup,mapped,period,day
