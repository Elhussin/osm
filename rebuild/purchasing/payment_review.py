from .returns import settlement
"""Proposed supplier payment entry, never authority or a financial writer."""
from decimal import Decimal, localcontext
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum, Count
from django.utils import timezone
from access.authorization import require
from access.services import lock_access
from finance.models import JournalEntry, JournalLine, AccountingPeriod
from finance.journal_money import amount
from finance.journals import _accounts
from finance.setup_services import _text, account_snapshot
from .models import PurchaseInvoice,SupplierPayment
from .money import uuid_value, optional
from .payment_sources import payment_source_status


def _invoice(actor,branch_id,purchase_id):
    lock_access()
    try:branch_id=uuid_value(branch_id)
    except ValidationError:raise PermissionDenied from None
    require(actor,'supplier.read')
    for action in ('purchase.read','supplier_payment.read','ledger.read'):require(actor,action,[branch_id])
    try:invoice=PurchaseInvoice.objects.select_related('supplier').get(pk=purchase_id,branch_id=branch_id)
    except (PurchaseInvoice.DoesNotExist,ValueError,ValidationError):raise PermissionDenied from None
    if (invoice.reverses_id or PurchaseInvoice.objects.filter(reverses=invoice).exists() or invoice.total<=0
        or not invoice.supplier.data['active'] or invoice.invoice_date>timezone.localdate()):
        raise ValidationError('الفاتورة غير متاحة لتجهيز سداد؛ راجع أصلها وتصحيحها وحالة المورد.')
    return invoice


def _entry(invoice,paid=None):
    from .payments import paid_amount
    if paid is None:paid=paid_amount(invoice.pk)
    position=settlement(invoice,paid)
    outstanding=position['outstanding']
    return dict(id=invoice.pk,branch_id=invoice.branch_id,reference=invoice.reference,total=invoice.total,paid=paid,outstanding=outstanding,
        supplier_name=invoice.data['supplier']['name'],supplier_id=invoice.supplier_id,currency=invoice.currency,returned=position['returned'],refunded=position['refunded'],supplier_receivable=position['supplier_receivable'])


@transaction.atomic
def payment_entry(actor,*,branch_id,purchase_id):
    invoice=_invoice(actor,branch_id,purchase_id)
    return dict(invoice=_entry(invoice),today=timezone.localdate(),can_finalize=False,payments=list(
        SupplierPayment.objects.filter(purpose='payment',invoice=invoice,branch_id=invoice.branch_id).order_by('created_at','pk').values(
            'id','reference','amount','reverses_id','reversal__id')))


@transaction.atomic
def review_supplier_payment(actor,*,branch_id,purchase_id,source_kind,proposed_amount,reference,reason):
    invoice=_invoice(actor,branch_id,purchase_id)
    proposed=amount(proposed_amount)
    from .payments import paid_amount
    paid=paid_amount(invoice.pk)
    with localcontext() as ctx:
        ctx.prec=60;outstanding=settlement(invoice,paid)['outstanding']
    if not 0<proposed<=outstanding:raise ValidationError('المبلغ موجب ولا يتجاوز المتبقي على الفاتورة.')
    reference=optional(reference,100);reason=_text(optional(reason,300),300)
    if not reference:raise ValidationError('مرجع الدفعة المقترحة مطلوب.')
    today=timezone.localdate()
    period=AccountingPeriod.objects.filter(starts_on__lte=today,ends_on__gte=today,state='open').first()
    if period is None:raise ValidationError('تاريخ اليوم يحتاج فترة مالية مفتوحة.')
    source=payment_source_status(actor,branch_id=invoice.branch_id,source_kind=source_kind)
    if source['state']!='configured':raise ValidationError('عيّن حساب المصدر أو راجع إعداده قبل تجهيز السداد.')
    source_account=source['configuration']['account']
    original=JournalEntry.objects.filter(purchase=invoice,branch_id=invoice.branch_id).first()
    if original is None:raise ValidationError('قيد فاتورة المورد غير متاح.')
    credits=list(JournalLine.objects.filter(entry=original,credit__gt=0).select_related('account'))
    if len(credits)!=1 or credits[0].credit!=invoice.total:raise ValidationError('حساب ذمة الفاتورة غير محدد بصورة سليمة.')
    payable=credits[0].account
    _accounts([dict(account_code=payable.code)])
    if (payable.kind,payable.normal_side)!=('liability','credit') or str(payable.pk)==source_account['id']:
        raise ValidationError('حسابا الذمة والمصدر غير صالحين للمراجعة.')
    ledger=JournalLine.objects.filter(account_id=source_account['id'],entry__branch_id=invoice.branch_id,
        entry__entry_date__lte=today).aggregate(debit=Sum('debit'),credit=Sum('credit'),entry_count=Count('entry_id',distinct=True))
    with localcontext() as ctx:
        ctx.prec=60
        balance=(ledger['debit'] or Decimal('0.00'))-(ledger['credit'] or Decimal('0.00'))
        after=balance-proposed
    return dict(invoice=_entry(invoice,paid),today=today,source_kind=source_kind,configuration_version=source['version'],
        source_revision_id=source['configuration_id'],source_snapshot=source['configuration'],paid=paid,outstanding=outstanding,
        source_account=source_account,payable_account=account_snapshot(payable)|{'id':str(payable.pk)},
        proposed_amount=proposed,book_balance=balance,projected_balance=after,entry_count=ledger['entry_count'],
        reference=reference,reason=reason,can_finalize=False)
