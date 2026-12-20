"""User-facing posted supplier invoices; actual invoice payments, returns and retained supplier credits."""
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count,Q,Sum,OuterRef,Subquery,Value,DecimalField,F,Case,When,ExpressionWrapper
from django.db.models.functions import Coalesce,Greatest
from django.utils import timezone

from access.authorization import authorization_state
from access.models import Branch
from access.policy import permits, ResourceScope
from access.services import lock_access
from suppliers.services import lookup
from .models import PurchaseInvoice,SupplierPayment,PurchaseReturn
from .money import uuid_value


def invoice_branches(actor_id):
    """One fresh policy snapshot, used only within the caller's locked read."""
    state = authorization_state(actor_id)
    if state is None:
        raise PermissionDenied
    principal, context, grants = state
    def has(action, branches=()):
        return permits(principal, context, action,
            ResourceScope(context.company_id, frozenset(str(pk) for pk in branches)), grants)
    if not has('supplier.read'):
        raise PermissionDenied
    ids = [pk for pk in context.active_branches if has('purchase.read', [pk]) and has('ledger.read', [pk])]
    return Branch.objects.filter(pk__in=ids).order_by('code', 'id')


@transaction.atomic
def supplier_invoice_statement(actor_id, *, supplier_id, branch_id=None,
                               state='active', due='', page=1):
    lock_access()
    branches = invoice_branches(actor_id)
    if branch_id is not None:
        try:
            branch_id = uuid_value(branch_id)
        except ValidationError:
            raise PermissionDenied from None
        branch = branches.filter(pk=branch_id).first()
    else:
        branch = branches.first()
    if branch is None:
        raise PermissionDenied
    if state not in ('active', 'reversed', 'all') or due not in ('', 'overdue', 'today', 'future'):
        raise ValidationError('اختيار حالة الفاتورة أو استحقاقها غير صالح.')
    supplier = lookup(supplier_id)
    today = timezone.localdate()
    rows = PurchaseInvoice.objects.filter(supplier=supplier, branch=branch, reverses__isnull=True)
    money_field=DecimalField(max_digits=38,decimal_places=2)
    allocations=SupplierPayment.objects.filter(purpose='payment',invoice_id=OuterRef('pk'),reverses__isnull=True,reversal__isnull=True).order_by().values('invoice_id').annotate(total=Sum('amount')).values('total')
    rows=rows.annotate(paid=Coalesce(Subquery(allocations,output_field=money_field),Value(Decimal('0.00')),output_field=money_field))
    returns=PurchaseReturn.objects.filter(invoice_id=OuterRef('pk'),reverses__isnull=True,reversal__isnull=True).order_by().values('invoice_id').annotate(total=Sum('total')).values('total')
    rows=rows.annotate(returned=Coalesce(Subquery(returns,output_field=money_field),Value(Decimal('0.00')),output_field=money_field))
    refunds=SupplierPayment.objects.filter(purpose='refund',invoice_id=OuterRef('pk'),reverses__isnull=True,reversal__isnull=True).order_by().values('invoice_id').annotate(total=Sum('amount')).values('total')
    rows=rows.annotate(refunded=Coalesce(Subquery(refunds,output_field=money_field),Value(Decimal('0.00')),output_field=money_field))
    rows=rows.annotate(outstanding=Case(When(reversal__isnull=False,then=Value(Decimal('0.00'))),
        default=Greatest(F('total')-F('paid')-F('returned')+F('refunded'),Value(Decimal('0.00')),output_field=money_field),output_field=money_field),
        supplier_receivable=Case(When(reversal__isnull=False,then=Value(Decimal('0.00'))),
        default=Greatest(F('paid')+F('returned')-F('total')-F('refunded'),Value(Decimal('0.00')),output_field=money_field),output_field=money_field))
    if state != 'all':
        rows = rows.filter(reversal__isnull=(state == 'active'))
    if due == 'overdue':
        rows = rows.filter(due_date__lt=today)
    elif due == 'today':
        rows = rows.filter(due_date=today)
    elif due == 'future':
        rows = rows.filter(due_date__gt=today)
    summary = rows.aggregate(count=Count('pk'), invoice_total=Sum('total'),
                             active_total=Sum('total', filter=Q(reversal__isnull=True)),paid_total=Sum('paid'),outstanding_total=Sum('outstanding'),returned_total=Sum('returned'),supplier_receivable_total=Sum('supplier_receivable'),refunded_total=Sum('refunded'))
    for name in ('invoice_total','active_total','paid_total','outstanding_total','returned_total','supplier_receivable_total','refunded_total'):
        if summary[name] is None:
            summary[name] = Decimal('0.00')
    paging = Paginator(rows.order_by('due_date', 'invoice_date', 'id').values(
        'id','reference','invoice_date','due_date','total','currency','reversal__id','paid','outstanding','returned','supplier_receivable','refunded'),20).get_page(page)
    paging.object_list = [dict(id=r['id'], reference=r['reference'], invoice_date=r['invoice_date'],
        due_date=r['due_date'], total=r['total'], currency=r['currency'], reversal_id=r['reversal__id'],
        paid=r['paid'],outstanding=r['outstanding'],returned=r['returned'],refunded=r['refunded'],supplier_receivable=r['supplier_receivable'],overdue=r['due_date']<today and r['outstanding']>0) for r in paging]
    options = list(branches.values('id', 'code', 'name')[:100])
    if branch.pk not in {b['id'] for b in options}:
        options.append(dict(id=branch.pk, code=branch.code, name=branch.name))
    return dict(supplier=supplier, branch=branch, branches=options, summary=summary,
                history=paging, state=state, due=due, today=today)
