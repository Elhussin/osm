"""Scoped, redacted delivery projections, materialized under the shared access fence."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, Sum, Prefetch, Exists, OuterRef
from access.authorization import require, allowed, visible_branches
from access.services import lock_access
from .invoices import invoices_for
from .models import Invoice, InvoiceReversal, SaleDelivery, SaleDeliveryLine, SaleReturn, SaleReturnLine
from .payments import outstanding


def _invoice(actor_id, invoice_id):
    try:
        invoice=invoices_for(actor_id).filter(branch__in=visible_branches(actor_id,'payment.read')).select_related('order_revision__quote','order').get(pk=invoice_id)
    except (Invoice.DoesNotExist,ValueError,ValidationError):
        raise PermissionDenied from None
    require(actor_id,'payment.read',[invoice.branch_id])
    return invoice


def _catalog(invoice):
    payload=invoice.order_revision.quote.payload
    tracking={h.position:h.reservation.variant_snapshot.get('tracking',{})
              for h in invoice.order_revision.holds.select_related('reservation')}
    result={}
    for position,(row,source) in enumerate(zip(payload['rows'],payload['sources']),1):
        catalog=source['catalog']; tracked=tracking.get(position,{})
        result[position]=dict(position=position,sku=catalog['sku'],product=catalog['product'],unit=catalog['unit_label'],sold=row['quantity'],
            stock=position in tracking,lot=tracked.get('lot'),expires_on=tracked.get('expires_on'),serial=tracked.get('serial'))
    return result


def _header(actor_id, invoice):
    reversed_invoice=InvoiceReversal.objects.filter(invoice=invoice).exists()
    due=outstanding(invoice)
    return dict(id=invoice.pk,number=invoice.display_number,branch=invoice.snapshot['branch']['name'],
        due=due,reversed=reversed_invoice,paid=not reversed_invoice and due==0,
        can_record=allowed(actor_id,'invoice.confirm',[invoice.branch_id]),
        can_correct=all(allowed(actor_id,code,[invoice.branch_id]) for code in ('invoice.confirm','payment.reverse')))


def _document(row,catalog,can_correct):
    has_returns=row.has_returns
    correction=getattr(row,'correction',None)
    return dict(id=row.pk,at=row.created_at,correction=bool(row.reverses_id),original_id=row.reverses_id,
        corrected_id=correction.pk if correction else None,can_return=can_correct and not row.reverses_id and correction is None,
        can_correct=can_correct and not row.reverses_id and correction is None and not has_returns,
        lines=[catalog[line.position]|dict(quantity=line.quantity) for line in row.lines.all()])


@transaction.atomic
def delivery_workspace(actor_id, *,invoice_id, page=1):
    lock_access()
    invoice=_invoice(actor_id,invoice_id); header=_header(actor_id,invoice); catalog=_catalog(invoice)
    totals={r['position']:r for r in SaleDeliveryLine.objects.filter(delivery__invoice=invoice).values('position').annotate(
        delivered=Sum('quantity',filter=Q(delivery__reverses__isnull=True)),corrected=Sum('quantity',filter=Q(delivery__reverses__isnull=False)))}
    returned=dict(SaleReturnLine.objects.filter(document__invoice=invoice,document__reverses__isnull=True,document__correction__isnull=True)
        .values('delivery_line__position').annotate(n=Sum('quantity')).values_list('delivery_line__position','n'))
    rows=[]
    for pos,item in catalog.items():
        total=totals.get(pos,{})
        delivered,corrected=total.get('delivered') or 0,total.get('corrected') or 0
        rows.append(item|dict(delivered=delivered,corrected=corrected,active=delivered-corrected-returned.get(pos,0),returned=returned.get(pos,0),remaining=item['sold']-delivered))
    history=Paginator(SaleDelivery.objects.filter(invoice=invoice).annotate(has_returns=Exists(SaleReturn.objects.filter(delivery_id=OuterRef('pk'),reverses__isnull=True,correction__isnull=True))).select_related('correction')
        .prefetch_related(Prefetch('lines',queryset=SaleDeliveryLine.objects.order_by('position'))).order_by('-created_at','id'),20).get_page(page)
    history.object_list=[_document(row,catalog,header['can_correct']) for row in history]
    return dict(invoice=header,rows=rows,history=history,can_deliver=header['can_record'] and header['paid']
                and invoice.order.state=='confirmed' and any(r['remaining']>0 for r in rows))


@transaction.atomic
def delivery_detail(actor_id, *,delivery_id):
    lock_access()
    # Read scope must be checked before looking up the requested document.
    scope=invoices_for(actor_id).filter(branch__in=visible_branches(actor_id,'payment.read'))
    try:
        row=SaleDelivery.objects.filter(invoice__in=scope).annotate(has_returns=Exists(SaleReturn.objects.filter(delivery_id=OuterRef('pk'),reverses__isnull=True,correction__isnull=True))).select_related('correction').get(pk=delivery_id)
    except (SaleDelivery.DoesNotExist,ValueError,ValidationError):
        raise PermissionDenied from None
    invoice=_invoice(actor_id,row.invoice_id)
    header=_header(actor_id,invoice)
    return dict(invoice=header,document=_document(row,_catalog(invoice),header['can_correct']))
