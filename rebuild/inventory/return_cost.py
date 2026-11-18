"""Ephemeral original-cost review. Never restores stock, refunds or posts."""
import hashlib
from django.core.exceptions import PermissionDenied,ValidationError,ObjectDoesNotExist
from django.db import connection,transaction,DatabaseError
from django.db.models import Prefetch,Sum,Max
from access.authorization import current_company,require
from access.services import lock_access
from sales.deliveries import _lines
from sales.invoices import invoices_for
from sales.models import SaleDelivery,SaleDeliveryLine,InvoiceReversal,SaleReturn,SaleReturnLine
from sales.returns import active_returns,_source
from .cost_setup import _branch
from .cost_book import _uuid
from .empty_coverage import _canonical
from .costing import returned_value,cents,money,CostError
from .delivery_history import matches
from .models import CostValueEvent


@transaction.atomic
def review_sale_return_cost(actor_id,*,branch_id,delivery_id,lines,expected_snapshot=None):
    lock_access();branch=_branch(actor_id,branch_id)
    for action in ('invoice.read','payment.read'):require(actor_id,action,[branch.pk])
    delivery=SaleDelivery.objects.filter(pk=_uuid(delivery_id),invoice__in=invoices_for(actor_id).filter(branch_id=branch.pk)).select_related('invoice','correction').first()
    if delivery is None:raise PermissionDenied
    snapshot=_plan(actor_id,delivery,lines)
    raw=_canonical(snapshot)
    if expected_snapshot is not None and (type(expected_snapshot) is not dict or _canonical(expected_snapshot)!=raw):
        raise ValidationError('تغير مصدر أو اختيار مراجعة تكلفة المرتجع؛ أعد المراجعة.')
    return dict(snapshot=snapshot,fingerprint=hashlib.sha256(raw.encode()).hexdigest(),**_effects())


@transaction.atomic
def return_cost_readiness(actor_id,*,delivery_id,lines):
    lock_access();delivery=_source(actor_id,delivery_id)
    try:plan=_plan(actor_id,delivery,lines)
    except ValidationError:
        raise ValidationError('مراجعة المرتجع غير متاحة؛ راجع المصدر والكميات.') from None
    return dict(invoice_id=plan['invoice_id'],delivery_id=plan['delivery_id'],branch_id=plan['branch_id'],
        lines=[dict(position=r['position'],quantity=r['quantity']) for r in plan['rows']],**_effects())


def _effects():
    return dict(can_return=False,can_post=False,stock_effects=False,journal_effects=False)


def _plan(actor_id,delivery,lines):
    if not connection.in_atomic_block:raise RuntimeError('Return review requires a fenced transaction.')
    selected=_lines(lines);invoice=delivery.invoice
    if not delivery.sealed or delivery.reverses_id or getattr(delivery,'correction',None) or InvoiceReversal.objects.filter(invoice=invoice).exists():
        raise ValidationError('التسليم أو الفاتورة مصححان؛ المصدر غير متاح للمرتجع.')
    event=CostValueEvent.objects.filter(delivery=delivery,sealed=True,reverses__isnull=True).select_related('delivery').prefetch_related(
        Prefetch('delivery__lines',queryset=SaleDeliveryLine.objects.select_related('cost_allocation__value_line','stock_event__movement').order_by('position'))).first()
    if event is None:raise ValidationError('التسليم بلا تكلفة أصلية محفوظة؛ لا تستخدم تكلفة حالية بديلة.')
    saved=list(event.lines.values('id','pool_id','delivery_id','empty_source_id','source_line__opening_id','reverses_id',
        'before_quantity','after_quantity','before_value','after_value','before_version','after_version'))
    snap=event.delivery_snapshot
    if not matches(event,saved,{event.pk:event},{event.pk:saved}) or snap.get('company_id')!=str(current_company().pk) \
      or snap.get('invoice_id')!=str(invoice.pk) or snap.get('branch_id')!=str(invoice.branch_id):
        raise ValidationError('تكلفة التسليم لا تطابق المصدر الأصلي.')
    try:
        with transaction.atomic(),connection.cursor() as cursor:
            cursor.execute('SELECT inventory_assert_delivery_journal(%s)',[event.pk])
    except DatabaseError:
        raise ValidationError('قيد تكلفة التسليم الأصلي غير مكتمل.') from None
    active=active_returns(invoice.pk)
    used=dict(SaleReturnLine.objects.filter(document__in=active,delivery_line__delivery=delivery).values('delivery_line_id')
        .annotate(n=Sum('quantity')).values_list('delivery_line_id','n'))
    version=SaleReturn.objects.filter(invoice=invoice).aggregate(n=Max('sequence'))['n'] or 0
    sources={r.position:r for r in event.delivery.lines.all()};frozen={r['position']:r for r in snap['rows']}
    verified=set();prior_values={}
    for prior in SaleReturnLine.objects.filter(document__in=active,delivery_line__delivery=delivery,
        delivery_line__stock_event__isnull=False).select_related('cost_allocation__value_line__event'):
        try:allocation=prior.cost_allocation;receipt=allocation.value_line.event
        except ObjectDoesNotExist:
            raise ValidationError('مرتجع سابق بلا مصدر تكلفة مستردة؛ لا تستنتج تكلفته من الكمية.') from None
        if not receipt.sealed or receipt.sale_return_id!=prior.document_id:
            raise ValidationError('مصدر تكلفة المرتجع السابق غير مكتمل.')
        if receipt.pk not in verified:
            try:
                with transaction.atomic(),connection.cursor() as cursor:
                    cursor.execute('SELECT inventory_assert_return_history(%s)',[receipt.pk])
            except DatabaseError:raise ValidationError('تكلفة المرتجع السابق لا تطابق الأصل.') from None
            verified.add(receipt.pk)
        prior_values[prior.delivery_line_id]=prior_values.get(prior.delivery_line_id,0)+cents(format(allocation.value,'.2f'))
    for line in sources.values():
        prior=used.get(line.pk,0)
        if line.stock_event_id and prior:
            expected=returned_value(source_quantity=line.quantity,source_value=format(line.cost_allocation.value,'.2f'),quantity=prior)
            if prior_values.get(line.pk)!=cents(expected):raise ValidationError('استهلاك تكلفة المصدر لا يطابق الكميات السابقة.')
    rows=[];total=0
    for item in selected:
        line=sources.get(item['position']);quantity=item['quantity']
        if line is None or used.get(line.pk,0)+quantity>line.quantity:
            raise ValidationError('كمية المرتجع تتجاوز الباقي من التسليم الأصلي.')
        prior=used.get(line.pk,0);row=frozen[line.position]
        result=dict(position=line.position,delivery_line_id=line.pk,quantity=quantity,source_quantity=line.quantity,
            previously_returned=prior,remaining_quantity=line.quantity-prior-quantity,stock=row['stock'],cost=None,remaining_cost=None)
        if row['stock']:
            allocation=line.cost_allocation;original=format(allocation.value,'.2f')
            try:
                cost=returned_value(source_quantity=line.quantity,source_value=original,quantity=quantity,previously_returned=prior)
                remaining=money(cents(original)-cents(returned_value(source_quantity=line.quantity,source_value=original,quantity=prior+quantity)))
            except CostError:
                raise ValidationError('تعذر توزيع تكلفة التسليم الأصلية.') from None
            result.update(allocation_id=str(allocation.pk),value_line_id=str(allocation.value_line_id),source_cost=original,
                variant_id=row['variant_id'],position_id=row['position_id'],cost=cost,remaining_cost=remaining)
            total+=cents(cost)
        rows.append(result)
    try:total_cost=money(total)
    except CostError:raise ValidationError('تكلفة المرتجع تتجاوز السعة.') from None
    return dict(company_id=str(current_company().pk),actor_id=str(actor_id),branch_id=str(invoice.branch_id),invoice_id=str(invoice.pk),
        delivery_id=str(delivery.pk),source_event_id=str(event.pk),epoch_id=str(event.epoch_id),return_version=version,
        rows=rows,total_cost=total_cost)
