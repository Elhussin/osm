from decimal import Decimal,localcontext
from django.db.models import Sum
from django.db import connection
from .models import TradeReturn,TradeInvoice,TradeRefund


def active_returns():return TradeReturn.objects.filter(reverses__isnull=True,correction__isnull=True)
def returned_credit(invoice_id):return active_returns().filter(invoice_id=invoice_id).aggregate(total=Sum('credit'))['total'] or Decimal('0.00')
def refunded_credit(invoice_id):return TradeRefund.objects.filter(invoice_id=invoice_id,reverses__isnull=True,correction__isnull=True).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')


def check_credit_fence():
    with connection.cursor() as cursor:
        cursor.execute('SET CONSTRAINTS trade_refund_credit_fence IMMEDIATE');cursor.execute('SET CONSTRAINTS trade_refund_credit_fence DEFERRED')
def returned_by_line(invoice_id):return {r['delivery__line_position']:r['total'] for r in active_returns().filter(invoice_id=invoice_id).values('delivery__line_position').annotate(total=Sum('quantity'))}
def returned_quantities(delivery):
    rows=active_returns().filter(invoice_id=delivery.invoice_id,delivery__line_position=delivery.line_position)
    return rows.aggregate(total=Sum('quantity'))['total'] or 0,rows.filter(delivery=delivery).aggregate(total=Sum('quantity'))['total'] or 0


def invoice_position(invoice):
    from .collections import net_collected
    paid=net_collected(invoice.pk);returned=returned_credit(invoice.pk);refunded=refunded_credit(invoice.pk)
    with localcontext() as context:
        context.prec=60;remaining=invoice.payable-paid-returned;credit=remaining.copy_negate()-refunded
    if TradeInvoice.objects.filter(reverses=invoice).exists():remaining=credit=Decimal('0')
    return dict(paid=paid,returned=returned,refunded=refunded,outstanding=max(remaining,Decimal('0.00')),customer_credit=max(credit,Decimal('0.00')))
