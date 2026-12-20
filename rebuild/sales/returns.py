"""Atomic immutable local return/stock/refund, no fiscal publication authority."""
import uuid
from decimal import Decimal,localcontext
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import connection,transaction
from django.db.models import Sum,Max
from django.utils import timezone
from access.authorization import require,visible_branches
from access.services import lock_access,audit
from finance import journals
from finance.setup_services import account_snapshot
from finance.models import JournalOperation
from finance.journal_money import MAX_MONEY
from inventory.sale_returns import post_return_line
from .invoices import invoices_for
from .orders import _shift
from .models import SaleDelivery,SaleReturn,SaleReturnLine,CashPayment,InvoiceReversal
from .return_values import value_return,ReturnValueError
from .taxes import _request
from .deliveries import _lines
from .shifts import expected_cash


def active_returns(invoice_id):
    with connection.cursor() as cursor:
        cursor.execute('SELECT to_regclass(%s)',[connection.schema_name+'.sales_salereturn'])
        if cursor.fetchone()[0] is None:return SaleReturn.objects.none()
    return SaleReturn.objects.filter(invoice_id=invoice_id,reverses__isnull=True,correction__isnull=True)


def _source(actor_id,delivery_id):
    invoices=invoices_for(actor_id)
    for code in ('invoice.confirm','payment.read','payment.record','payment.reverse'):
        invoices=invoices.filter(branch__in=visible_branches(actor_id,code))
    try:return SaleDelivery.objects.filter(invoice__in=invoices).select_related('invoice__posting_profile','correction').get(pk=delivery_id)
    except (SaleDelivery.DoesNotExist,ValueError,ValidationError):raise PermissionDenied from None


def _prior(request):
    if request[0].int==0:raise ValidationError('مفتاح العملية غير صالح.')
    previous=SaleReturn.objects.filter(operation_key=request[0]).first()
    if previous and previous.payload_digest!=request[1]:raise ValidationError('مفتاح العملية مستخدم بمحتوى مختلف.')
    return previous


def _complete():
    journals._check_balance()
    with connection.cursor() as cursor:
        cursor.execute('SET CONSTRAINTS sales_return_complete, sales_return_line_complete, sales_return_movement_complete IMMEDIATE')
        cursor.execute('SET CONSTRAINTS sales_return_complete, sales_return_line_complete, sales_return_movement_complete DEFERRED')


def _publish(actor,document,period,original=None):
    key=uuid.uuid5(document.operation_key,'sale-return-journal')
    if JournalOperation.objects.filter(operation_key=key).exists():raise ValidationError('مفتاح القيد التابع مستخدم.')
    if original:
        rows=[dict(account_id=r.account_id,debit=r.credit,credit=r.debit,description=r.description,account_snapshot=r.account_snapshot)
              for r in original.lines.order_by('position')]
    else:
        mapping=document.invoice.posting_profile
        amounts=[(mapping.revenue,document.net),(mapping.vat_payable,document.vat),(mapping.rounding,document.rounding)]
        rows=[]
        for account,value in amounts:
            if not value:continue
            if account is None:raise ValidationError('حساب ترحيل المرتجع مفقود.')
            journals._accounts([dict(account_code=account.code)])
            rows.append(dict(account_id=account.pk,debit=max(value,Decimal(0)),credit=max(-value,Decimal(0)),description='',account_snapshot=account_snapshot(account)))
        if document.credit:
            account=document.shift.register.cash_account
            journals._accounts([dict(account_code=account.code)])
            if account.pk in [r['account_id'] for r in rows]:raise ValidationError('حساب النقدية مستقل عن حسابات المبيعات.')
            rows.append(dict(account_id=account.pk,debit=Decimal(0),credit=document.credit,description='',account_snapshot=account_snapshot(account)))
    if not rows:return
    with localcontext() as ctx:
        ctx.prec=50;debit=sum(r['debit'] for r in rows);credit=sum(r['credit'] for r in rows)
    entry=journals._publish(actor,branch_id=document.invoice.branch_id,period=period,entry_date=document.day,reference=str(document.pk),
        description=document.reason,debit=debit,credit=credit,rows=rows,sale_return=document)
    request=journals._request(actor,'sale_return_posted',key,document.reason,sale_return=document.pk)
    journals._record(actor,'sale_return_posted',request,entry=entry)


@transaction.atomic
def _post_sale_return(actor_id,*,delivery_id,shift_id,lines,operation_key,reason,expected_version=None,coverage=None):
    lock_access();delivery=_source(actor_id,delivery_id);invoice=delivery.invoice;lines=_lines(lines)
    if expected_version is not None and (type(expected_version) is not int or expected_version<0):
        raise ValidationError('إصدار مراجعة المرتجع غير صالح.')
    extra={} if expected_version is None else {'expected_version':expected_version}
    request=_request(actor_id,operation_key,reason,kind='sale_return',delivery_id=str(delivery.pk),shift_id=str(shift_id),lines=lines,**extra)
    previous=_prior(request)
    if previous:return previous
    version=SaleReturn.objects.filter(invoice=invoice).aggregate(n=Max('sequence'))['n'] or 0
    if expected_version is not None and expected_version!=version:raise ValidationError('تغيرت المرتجعات منذ المراجعة؛ أعد المعاينة.')
    if delivery.reverses_id or getattr(delivery,'correction',None) or InvoiceReversal.objects.filter(invoice=invoice).exists():
        raise ValidationError('التسليم أو الفاتورة غير متاحين للمرتجع.')
    shift=_shift(actor_id,shift_id,invoice.branch_id)
    payments=CashPayment.objects.filter(invoice=invoice,reversal__isnull=True)
    paid=payments.aggregate(total=Sum('amount'))['total'] or Decimal(0)
    if paid!=invoice.payable or payments.exclude(shift__register_id=shift.register_id).exists():
        raise ValidationError('يلزم تحصيل نقدي كامل من صندوق واحد؛ اختر الصندوق الأصلي.')
    active=active_returns(invoice.pk)
    consumed=dict(SaleReturnLine.objects.filter(document__in=active).values('delivery_line__position').annotate(n=Sum('quantity')).values_list('delivery_line__position','n'))
    sources={r.position:r for r in delivery.lines.select_related('stock_event__reservation__variant__product')}
    for row in lines:
        source=sources.get(row['position'])
        used=SaleReturnLine.objects.filter(document__in=active,delivery_line=source).aggregate(n=Sum('quantity'))['n'] or 0
        if source is None or row['quantity']+used>source.quantity:raise ValidationError('الكمية تتجاوز المتبقي المسلم القابل للإرجاع.')
    try:values=value_return(invoice.snapshot['quote'],lines,consumed=consumed,paid=format(paid,'.2f'))
    except ReturnValueError:raise ValidationError('مبالغ مصدر المرتجع غير صالحة.') from None
    total={k:Decimal(v) for k,v in values['totals'].items()}
    if expected_cash(shift)<total['credit']:raise ValidationError('عهدة الصندوق لا تكفي لرد المرتجع كاملًا.')
    day=timezone.localdate()
    if day<invoice.issued_on:raise ValidationError('تاريخ المرتجع يسبق الفاتورة.')
    period=journals._open_period(day)
    sequence=(SaleReturn.objects.filter(invoice=invoice).aggregate(n=Max('sequence'))['n'] or 0)+1
    document=SaleReturn.objects.create(invoice=invoice,delivery=delivery,shift=shift,sequence=sequence,day=day,
        **total,operation_key=request[0],payload_digest=request[1],reason=request[2],created_by_id=actor_id)
    if coverage is not None:coverage.prepare(actor_id,document,lines)
    for row in values['lines']:
        line=SaleReturnLine.objects.create(document=document,delivery_line=sources[row['position']],
            **{k:v for k,v in row.items() if k!='position'})
        if coverage is not None:coverage.bind(line)
        post_return_line(line)
    _publish(actor_id,document,period)
    audit(actor_id,'sales.return.posted',document.pk);_complete();document.sealed=True
    if coverage is not None:coverage.finish(actor_id,document,period)
    return document


@transaction.atomic
def _reverse_sale_return(actor_id,*,return_id,shift_id,operation_key,reason,coverage=None):
    lock_access()
    try:original=SaleReturn.objects.filter(invoice__in=invoices_for(actor_id)).select_related('delivery','invoice','shift__register').get(pk=return_id)
    except (SaleReturn.DoesNotExist,ValueError,ValidationError):raise PermissionDenied from None
    _source(actor_id,original.delivery_id)
    request=_request(actor_id,operation_key,reason,kind='sale_return_correction',return_id=str(original.pk),shift_id=str(shift_id))
    previous=_prior(request)
    if previous:return previous
    latest=active_returns(original.invoice_id).order_by('-sequence').first()
    if original.reverses_id or latest is None or latest.pk!=original.pk:raise ValidationError('صحح آخر مرتجع نافذ أولًا؛ لا عكس مكرر أو عكس تصحيح.')
    shift=_shift(actor_id,shift_id,original.invoice.branch_id)
    if shift.register_id!=original.shift.register_id:raise ValidationError('يلزم الصندوق الأصلي.')
    with localcontext() as ctx:
        ctx.prec=50
        if expected_cash(shift)+original.credit>MAX_MONEY:raise ValidationError('سعة نقدية الوردية لا تكفي.')
    day=timezone.localdate()
    if day<original.day:raise ValidationError('تاريخ التصحيح يسبق الأصل.')
    period=journals._open_period(day)
    document=SaleReturn.objects.create(invoice=original.invoice,delivery=original.delivery,shift=shift,reverses=original,
        sequence=SaleReturn.objects.filter(invoice=original.invoice).aggregate(n=Max('sequence'))['n']+1,day=day,
        **{k:getattr(original,k) for k in ('net','vat','rounding','credit')},operation_key=request[0],payload_digest=request[1],reason=request[2],created_by_id=actor_id)
    if coverage is not None:coverage.prepare(actor_id,document,None,original)
    for source in original.lines.select_related('delivery_line__stock_event__reservation__variant__product').order_by('delivery_line__position'):
        row=SaleReturnLine.objects.create(document=document,delivery_line=source.delivery_line,
            **{k:getattr(source,k) for k in ('quantity','net','vat','rounding','credit')})
        if coverage is not None:coverage.bind(row)
        post_return_line(row,reverse=True)
    entry=getattr(original,'posted_entry',None)
    if entry:_publish(actor_id,document,period,entry)
    audit(actor_id,'sales.return.corrected',document.pk);_complete();document.sealed=True
    if coverage is not None:coverage.finish(actor_id,document,period)
    return document


@transaction.atomic
def post_sale_return(actor_id,*,delivery_id,shift_id,lines,operation_key,reason,expected_version=None):
    lock_access()
    delivery=_source(actor_id,delivery_id)
    from inventory.valued_adapters import is_branch_valued, post_valued_return
    from inventory.models import CostValueEvent
    previous = SaleReturn.objects.filter(operation_key=operation_key, delivery=delivery).first()
    typed = previous and CostValueEvent.objects.filter(sale_return=previous, sealed=True).exists()
    if typed or (previous is None and is_branch_valued(delivery.invoice.order.branch_id)):
        return post_valued_return(actor_id, delivery_id=delivery_id, shift_id=shift_id, lines=lines,
            operation_key=operation_key, reason=reason, expected_version=expected_version)
    return _post_sale_return(actor_id,delivery_id=delivery_id,shift_id=shift_id,lines=lines,
        operation_key=operation_key,reason=reason,expected_version=expected_version)


@transaction.atomic
def reverse_sale_return(actor_id,*,return_id,shift_id,operation_key,reason):
    lock_access()
    try: original=SaleReturn.objects.filter(invoice__in=invoices_for(actor_id)).select_related('delivery','invoice').get(pk=return_id)
    except (SaleReturn.DoesNotExist,ValueError,ValidationError): raise PermissionDenied from None
    from inventory.valued_adapters import is_branch_valued, reverse_valued_return
    from inventory.models import CostValueEvent
    previous = SaleReturn.objects.filter(operation_key=operation_key, invoice_id=original.invoice_id).first()
    typed_original = CostValueEvent.objects.filter(sale_return=original, sealed=True).exists()
    if typed_original or (previous is None and is_branch_valued(original.invoice.branch_id)):
        return reverse_valued_return(actor_id, return_id=return_id, shift_id=shift_id,
            operation_key=operation_key, reason=reason)
    return _reverse_sale_return(actor_id,return_id=return_id,shift_id=shift_id,operation_key=operation_key,reason=reason)
