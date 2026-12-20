"""Current branch commercial balances from immutable invoice/receipt sources."""
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Sum,Count,OuterRef,Subquery,Value,DecimalField,F,Case,When,ExpressionWrapper
from django.db.models.functions import Coalesce,Greatest
from django.utils import timezone
from access.authorization import require
from access.services import lock_access
from .services import customer_detail
from .models import TradeInvoice,TradeCollection,TradeReturn,TradeRefund


@transaction.atomic
def invoice_statement(actor,*,branch_id,customer_id,state='active',settlement='',due='',page=1):
    lock_access()
    for action in ('trade_invoice.review','trade_order.read','trade_collection.read','ledger.read'):
        require(actor,action,[branch_id])
    profile=customer_detail(actor,branch_id=branch_id,customer_id=customer_id)
    if state not in ('active','corrected','all') or settlement not in ('','unpaid','partial','paid') or due not in ('','overdue','today','future'):
        raise ValidationError('اختيار حالة الفاتورة أو السداد أو الاستحقاق غير صالح.')
    money=DecimalField(max_digits=38,decimal_places=2)
    zero=Value(Decimal('0.00'),output_field=money)
    receipts=TradeCollection.objects.filter(invoice_id=OuterRef('pk'),reverses__isnull=True,correction__isnull=True).order_by().values('invoice_id').annotate(total=Sum('amount')).values('total')
    returns=TradeReturn.objects.filter(invoice_id=OuterRef('pk'),reverses__isnull=True,correction__isnull=True).order_by().values('invoice_id').annotate(total=Sum('credit')).values('total')
    refunds=TradeRefund.objects.filter(invoice_id=OuterRef('pk'),reverses__isnull=True,correction__isnull=True).order_by().values('invoice_id').annotate(total=Sum('amount')).values('total')
    rows=TradeInvoice.objects.filter(branch_id=branch_id,commitment__order__customer_id=customer_id,reverses__isnull=True).annotate(
        collected=Case(When(correction__isnull=False,then=zero),default=Coalesce(Subquery(receipts,output_field=money),zero),output_field=money),
        returned=Case(When(correction__isnull=False,then=zero),default=Coalesce(Subquery(returns,output_field=money),zero),output_field=money),
        refunded=Case(When(correction__isnull=False,then=zero),default=Coalesce(Subquery(refunds,output_field=money),zero),output_field=money),
        billed=Case(When(correction__isnull=False,then=zero),default=F('payable'),output_field=money))
    rows=rows.annotate(signed=ExpressionWrapper(F('billed')-F('collected')-F('returned'),output_field=money)).annotate(outstanding=Greatest(F('signed'),zero),customer_credit=Greatest(-F('signed')-F('refunded'),zero))
    if state!='all':rows=rows.filter(correction__isnull=state=='active')
    if settlement=='unpaid':rows=rows.filter(correction__isnull=True,outstanding__gt=0,collected=0)
    elif settlement=='partial':rows=rows.filter(correction__isnull=True,outstanding__gt=0,collected__gt=0)
    elif settlement=='paid':rows=rows.filter(correction__isnull=True,outstanding=0)
    today=timezone.localdate()
    if due:
        rows=rows.filter(outstanding__gt=0)
        rows=rows.filter(**{'due_on'+{'overdue':'__lt','today':'','future':'__gt'}[due]:today})
    totals=rows.aggregate(count=Count('id'),billed_total=Coalesce(Sum('billed',output_field=money),zero),
        collected_total=Coalesce(Sum('collected',output_field=money),zero),outstanding_total=Coalesce(Sum('outstanding',output_field=money),zero),
        refunded_total=Coalesce(Sum('refunded',output_field=money),zero),returned_total=Coalesce(Sum('returned',output_field=money),zero),customer_credit_total=Coalesce(Sum('customer_credit',output_field=money),zero),overdue_total=Coalesce(Sum(Case(When(due_on__lt=today,then=F('outstanding')),default=zero,output_field=money)),zero))
    summary=dict(count=totals['count'],**{key:totals[key+'_total'] for key in ('billed','collected','outstanding','overdue')})
    paging=Paginator(rows.order_by('-issued_on','-created_at','-id').values('id','posted_entry__number','issued_on','due_on','payable','collected','outstanding','returned','refunded','customer_credit','correction__id'),20).get_page(page)
    paging.object_list=[dict(id=r['id'],number=r['posted_entry__number'],issued_on=r['issued_on'],due_on=r['due_on'],payable=r['payable'],
        collected=r['collected'],outstanding=r['outstanding'],returned=r['returned'],refunded=r['refunded'],customer_credit=r['customer_credit'],corrected=r['correction__id'] is not None,overdue=r['outstanding']>0 and r['due_on']<today) for r in paging]
    return dict(customer=dict(id=profile['id'],code=profile['code'],name=profile['data']['name']),branch_id=branch_id,customer_id=customer_id,
        summary=summary,refunded_total=totals['refunded_total'],return_summary=dict(returned=totals['returned_total'],customer_credit=totals['customer_credit_total']),history=paging,state=state,settlement=settlement,due=due,today=today)
