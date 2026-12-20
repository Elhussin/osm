"""Atomic local AR invoice source. Official issuance and stock delivery stay closed."""
import uuid
import json
from datetime import date
from decimal import Decimal
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,transaction
from django.utils import timezone
from access.authorization import require
from access.services import lock_access,audit
from finance import journals
from finance.models import JournalOperation
from finance.setup_services import account_snapshot
from sales.models import PostingProfileRevision
from sales.taxes import _request
from .services import customer_detail
from .models import CreditCommitment,TradeInvoice
from .invoice_review import preview_invoice


def _authorize(actor,branch,customer,action):
    lock_access()
    for permission in (action,'ledger.read','ledger.post','trade_order.read'):require(actor,permission,[branch])
    return customer_detail(actor,branch_id=branch,customer_id=customer)


def credit_status(customer,as_of):
    with connection.cursor() as c:
        c.execute('SELECT trade_credit_status(%s::uuid,%s::date)',[str(customer),as_of]);value=c.fetchone()[0]
        return json.loads(value) if isinstance(value,str) else value


def _flush():
    journals._check_balance()
    with connection.cursor() as c:c.execute('SET CONSTRAINTS trade_invoice_complete IMMEDIATE');c.execute('SET CONSTRAINTS trade_invoice_complete DEFERRED')


def _publish(actor,source,period,*,original=None):
    rows=[]
    for item in source.snapshot['lines']:
        rows.append(dict(account_id=item['account_id'],debit=Decimal(item['credit'] if original else item['debit']),
            credit=Decimal(item['debit'] if original else item['credit']),description=item['description'],account_snapshot=item['account_snapshot']))
    debit=sum(r['debit'] for r in rows);credit=sum(r['credit'] for r in rows)
    entry=journals._publish(actor,branch_id=source.branch_id,period=period,entry_date=source.issued_on,
        reference='TW-'+str(source.pk),description=source.reason,debit=debit,credit=credit,rows=rows,
        trade_invoice=source,reverses=original.posted_entry if original else None)
    JournalOperation.objects.create(entry=entry,kind='trade_invoice_rev' if original else 'trade_invoice',
        operation_key=uuid.uuid5(source.operation_key,'trade-invoice-journal'),payload_digest=source.payload_digest,reason=source.reason,created_by_id=actor)
    audit(actor,'trade_invoice.reversed' if original else 'trade_invoice.posted',source.pk)
    _flush();source.refresh_from_db();return source


@transaction.atomic
def post_invoice(actor,*,branch_id,customer_id,order_id,operation_key,reason):
    profile=_authorize(actor,branch_id,customer_id,'trade_invoice.post')
    commit=CreditCommitment.objects.filter(order_id=order_id,order__branch_id=branch_id,order__customer_id=customer_id).first()
    if commit is None:raise PermissionDenied
    key,digest,reason=_request(actor,operation_key,reason,kind='trade_invoice.post',commitment=str(commit.pk),branch=str(branch_id),customer=str(customer_id))
    if not key.int:raise ValidationError('مفتاح العملية غير صالح.')
    prior=TradeInvoice.objects.filter(operation_key=key).first()
    if prior:
        if prior.payload_digest!=digest:raise ValidationError('مفتاح العملية مستخدم بمحتوى مختلف.')
        return prior
    if TradeInvoice.objects.filter(commitment=commit,reverses__isnull=True).exists():raise ValidationError('رحلت فاتورة لهذا الحجز سابقًا.')
    if not profile['credit_enabled']:raise ValidationError('الآجل موقوف لهذا العميل.')
    plan=preview_invoice(actor,branch_id=branch_id,customer_id=customer_id,order_id=order_id)
    day=date.fromisoformat(plan['as_of']);status=credit_status(customer_id,day)
    from .models import CustomerRevision
    terms=CustomerRevision.objects.filter(customer_id=customer_id).latest('version')
    if status['overdue'] or Decimal(str(status['used']))>terms.credit_limit:raise ValidationError('الائتمان أو المتأخرات لا تسمح بترحيل فاتورة آجلة جديدة.')
    period=journals._open_period(day);accounts=journals._accounts(plan['lines'])
    lines=[dict(account_id=str(accounts[r['account_code']].pk),debit=r['debit'],credit=r['credit'],description=r['description'],
        account_snapshot=account_snapshot(accounts[r['account_code']])) for r in plan['lines']]
    snapshot=dict(lines=lines,totals=plan['totals'],payment_days=plan['payment_days'],terms_version=plan['terms_version'],
        customer_name=plan['customer_name'],mapping_version=plan['mapping_version'])
    mapping=PostingProfileRevision.objects.get(branch_id=branch_id,version=plan['mapping_version'])
    totals=plan['totals']
    source=TradeInvoice.objects.create(commitment=commit,branch_id=branch_id,mapping=mapping,issued_on=day,due_on=plan['proposed_due_on'],
        net=totals['net'],vat=totals['vat'],rounding=totals['payable_rounding'],payable=totals['payable'],snapshot=snapshot,
        operation_key=key,payload_digest=digest,reason=reason,created_by_id=actor)
    return _publish(actor,source,period)


@transaction.atomic
def reverse_invoice(actor,*,branch_id,customer_id,invoice_id,operation_key,reason):
    _authorize(actor,branch_id,customer_id,'trade_invoice.reverse')
    try:original=TradeInvoice.objects.select_related('posted_entry').get(pk=invoice_id,branch_id=branch_id,commitment__order__customer_id=customer_id,reverses__isnull=True)
    except (TradeInvoice.DoesNotExist,ValueError,ValidationError):raise PermissionDenied from None
    key,digest,reason=_request(actor,operation_key,reason,kind='trade_invoice.reverse',invoice=str(original.pk),branch=str(branch_id),customer=str(customer_id))
    if not key.int:raise ValidationError('مفتاح العملية غير صالح.')
    prior=TradeInvoice.objects.filter(operation_key=key).first()
    if prior:
        if prior.payload_digest!=digest:raise ValidationError('مفتاح العملية مستخدم بمحتوى مختلف.')
        return prior
    if TradeInvoice.objects.filter(reverses=original).exists():raise ValidationError('صححت الفاتورة سابقًا.')
    from .models import TradeReturn
    if TradeReturn.objects.filter(invoice=original,reverses__isnull=True,correction__isnull=True).exists():raise ValidationError('صحح المرتجعات النافذة قبل تصحيح الفاتورة.')
    from .models import TradeDelivery
    if TradeDelivery.objects.filter(invoice=original,reverses__isnull=True,correction__isnull=True).exists():raise ValidationError('صحح التسليمات النافذة قبل تصحيح الفاتورة.')
    from .collections import net_collected
    if net_collected(original.pk)>0:raise ValidationError('صحح التحصيلات المخصصة قبل تصحيح الفاتورة.')
    day=timezone.localdate();period=journals._open_period(day)
    if day<original.issued_on:raise ValidationError('تاريخ التصحيح يسبق الأصل.')
    source=TradeInvoice.objects.create(commitment=original.commitment,branch=original.branch,reverses=original,mapping=original.mapping,
        issued_on=day,due_on=original.due_on,net=original.net,vat=original.vat,rounding=original.rounding,payable=original.payable,snapshot=original.snapshot,
        operation_key=key,payload_digest=digest,reason=reason,created_by_id=actor)
    return _publish(actor,source,period,original=original)


@transaction.atomic
def invoice_detail(actor,*,branch_id,customer_id,invoice_id):
    lock_access()
    for permission in ('trade_invoice.review','ledger.read','trade_order.read'):require(actor,permission,[branch_id])
    customer_detail(actor,branch_id=branch_id,customer_id=customer_id)
    try:source=TradeInvoice.objects.select_related('posted_entry').get(pk=invoice_id,branch_id=branch_id,commitment__order__customer_id=customer_id,reverses__isnull=True)
    except (TradeInvoice.DoesNotExist,ValidationError,ValueError):raise PermissionDenied from None
    correction=TradeInvoice.objects.filter(reverses=source).select_related('posted_entry').first()
    from .collections import net_collected
    from .models import TradeCollection,TradeDelivery,TradeRefund
    from .positions import invoice_position
    position=invoice_position(source)
    collected=position['paid']
    return dict(invoice=source,correction=correction,order_id=source.commitment.order_id,collected_amount=collected,
        has_deliveries=TradeDelivery.objects.filter(invoice=source,reverses__isnull=True,correction__isnull=True).exists(),
        collections=list(TradeCollection.objects.filter(invoice=source,reverses__isnull=True).select_related('posted_entry').order_by('-created_at')[:20]),
        refunds=list(TradeRefund.objects.filter(invoice=source,reverses__isnull=True).select_related('posted_entry').order_by('-created_at')[:20]),
        open_amount=position['outstanding'],returned_amount=position['returned'],refunded_amount=position['refunded'],customer_credit=position['customer_credit'])
