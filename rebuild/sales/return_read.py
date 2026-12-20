"""Scoped return records and bounded eligible shift projections."""
from decimal import Decimal
from django.core.exceptions import PermissionDenied,ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Sum
from access.authorization import visible_branches,allowed
from access.services import lock_access
from .invoices import invoices_for
from .models import Invoice,SaleReturn,CashPayment,CashShift
from .returns import _source,active_returns
from .delivery_read import _catalog


def _invoice(actor,invoice_id):
    try:return invoices_for(actor).filter(branch__in=visible_branches(actor,'payment.read')).get(pk=invoice_id)
    except (Invoice.DoesNotExist,ValueError,ValidationError):raise PermissionDenied from None


def _can_write(actor,branch):
    return all(allowed(actor,code,[branch]) for code in ('invoice.confirm','payment.record','payment.reverse'))


def _header(invoice):
    return dict(id=invoice.pk,number=invoice.display_number,branch=invoice.snapshot['branch']['name'])


def _record(row,catalog,latest_id,can_write):
    correction=getattr(row,'correction',None)
    return dict(id=row.pk,sequence=row.sequence,day=row.day,credit=format(row.credit,'.2f'),net=format(row.net,'.2f'),
        vat=format(row.vat,'.2f'),rounding=format(row.rounding,'.2f'),zero_credit=row.credit==0,
        invoice_id=row.invoice_id,delivery_id=row.delivery_id,register=row.shift.register_snapshot['code'],
        original_id=row.reverses_id,corrected_id=correction.pk if correction else None,
        can_correct=can_write and row.pk==latest_id and not row.reverses_id and correction is None,
        nonlatest=not row.reverses_id and correction is None and row.pk!=latest_id,
        lines=[catalog[r.delivery_line.position]|dict(quantity=r.quantity,credit=format(r.credit,'.2f')) for r in row.lines.all()])


def _rows(invoice):
    from django.db.models import Prefetch
    from .models import SaleReturnLine
    return SaleReturn.objects.filter(invoice=invoice).select_related('shift','correction').prefetch_related(
        Prefetch('lines',queryset=SaleReturnLine.objects.select_related('delivery_line').order_by('delivery_line__position')))


@transaction.atomic
def return_history(actor,*,invoice_id,page=1):
    lock_access();invoice=_invoice(actor,invoice_id);catalog=_catalog(invoice)
    latest=active_returns(invoice.pk).order_by('-sequence').values_list('pk',flat=True).first()
    can_write=_can_write(actor,invoice.branch_id)
    history=Paginator(_rows(invoice).order_by('-sequence'),20).get_page(page)
    history.object_list=[_record(row,catalog,latest,can_write) for row in history]
    return dict(invoice=_header(invoice),history=history)


@transaction.atomic
def return_detail(actor,*,return_id,writing=False):
    lock_access()
    invoices=invoices_for(actor).filter(branch__in=visible_branches(actor,'payment.read'))
    if writing:
        for code in ('invoice.confirm','payment.record','payment.reverse'):
            invoices=invoices.filter(branch__in=visible_branches(actor,code))
    try:source=SaleReturn.objects.filter(invoice__in=invoices).only('id','invoice_id','delivery_id').get(pk=return_id)
    except (SaleReturn.DoesNotExist,ValueError,ValidationError):raise PermissionDenied from None
    if writing:_source(actor,source.delivery_id)
    invoice=_invoice(actor,source.invoice_id)
    row=_rows(invoice).get(pk=source.pk)
    latest=active_returns(invoice.pk).order_by('-sequence').values_list('pk',flat=True).first()
    document=_record(row,_catalog(invoice),latest,_can_write(actor,invoice.branch_id))
    entry_id=None
    if allowed(actor,'ledger.read',[invoice.branch_id]):
        from finance.models import JournalEntry
        entry_id=JournalEntry.objects.filter(sale_return=row).values_list('pk',flat=True).first()
    return dict(invoice=_header(invoice),document=document,entry_id=entry_id)


@transaction.atomic
def shift_choices(actor,*,delivery_id,operation_key=None,correction_id=None):
    lock_access();delivery=_source(actor,delivery_id);invoice=delivery.invoice
    previous=SaleReturn.objects.filter(delivery=delivery,created_by_id=actor,operation_key=operation_key).first() if operation_key else None
    if correction_id:
        original=SaleReturn.objects.get(pk=correction_id,delivery=delivery)
        register_id=original.shift.register_id
        if previous and previous.reverses_id!=original.pk:previous=None
    else:
        payments=CashPayment.objects.filter(invoice=invoice,reversal__isnull=True)
        registers=list(payments.values_list('shift__register_id',flat=True).distinct()[:2])
        paid=payments.aggregate(n=Sum('amount'))['n'] or Decimal(0)
        register_id=registers[0] if len(registers)==1 and paid==invoice.payable else None
        if previous and previous.reverses_id:previous=None
    eligible=CashShift.objects.filter(branch_id=invoice.branch_id,register_id=register_id,state='open',pending_to__isnull=True,
        custodian_id=actor,register__active=True).order_by('-opened_at','id') if register_id else CashShift.objects.none()
    ids=list(eligible.values_list('pk',flat=True)[:50])
    if previous:ids.append(previous.shift_id)
    # ModelChoiceField only gets trusted same-branch ids, including exact replay.
    return dict(shifts=CashShift.objects.filter(branch_id=invoice.branch_id,pk__in=ids).order_by('-opened_at','id'),
        previous=previous,register_ok=bool(register_id))
