"""Read-only due invoice/accounting proposal. No debt, journal or fiscal writer."""
from copy import deepcopy
from dataclasses import dataclass
from datetime import date,timedelta
from decimal import Decimal
from uuid import UUID
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import transaction
from django.utils import timezone
from access.authorization import require
from access.services import lock_access
from finance.models import AccountingPeriod
from sales.billing_preview import _financial_source
from sales.billing_setup import validate_accounts,ACCOUNT_ROLES
from sales.models import PostingProfileRevision
from sales.posting_amounts import posting_lines
from .services import customer_detail
from .orders import _row
from .models import CreditCommitment,TradeInvoice


@dataclass(frozen=True)
class _FinancialSource:
    payload:dict
    fiscal_profile_id:UUID
    as_of:date
    net:Decimal
    vat:Decimal
    tax_inclusive:Decimal
    payable_rounding:Decimal
    payable:Decimal


def _source(revision):
    payload=deepcopy(revision.snapshot)
    payload['inputs']=[row|dict(price_basis='catalog_net',unit_amount=None) for row in payload['inputs']]
    return _FinancialSource(payload=payload,fiscal_profile_id=revision.fiscal_profile_id,as_of=date.fromisoformat(payload['as_of']),
        **{key:Decimal(payload['totals'][key]) for key in ('net','vat','tax_inclusive','payable_rounding','payable')})


@transaction.atomic
def preview_invoice(actor,*,branch_id,customer_id,order_id):
    lock_access()
    for action in ('trade_invoice.review','ledger.read','trade_order.read'):require(actor,action,[branch_id])
    profile=customer_detail(actor,branch_id=branch_id,customer_id=customer_id)
    row=_row(branch_id,customer_id,order_id)
    if not profile['data']['active']:raise ValidationError('العميل التجاري معطل.')
    commit=CreditCommitment.objects.select_related('customer_revision').filter(order_id=order_id,release__isnull=True).first()
    if commit is None or commit.revision_id!=row.pk or row.state!='draft':raise ValidationError('يلزم حجز ائتمان قائم على إصدار الطلب نفسه.')
    if TradeInvoice.objects.filter(commitment=commit,reverses__isnull=True).exists():raise ValidationError('توجد فاتورة سابقة لهذا الحجز؛ افتح مستندها المحفوظ.')
    if commit.customer_revision_id!=row.customer_revision_id or commit.amount!=row.payable:raise ValidationError('مصدر الحجز لا يطابق الطلب.')
    terms=commit.customer_revision
    if not terms.credit_enabled or not 1<=terms.payment_days<=3650:raise ValidationError('شروط الحجز المحفوظة غير صالحة.')
    today=timezone.localdate()
    try:
        source=_source(row)
        calculation,registered=_financial_source(source,today)
        if Decimal(calculation['totals']['payable'])!=commit.amount:raise ValidationError('مبالغ المستند لا تطابق الحجز.')
    except (KeyError,TypeError,ValueError,ArithmeticError):raise ValidationError('المصدر المالي المحفوظ غير صالح.') from None
    mapping=PostingProfileRevision.objects.filter(branch_id=branch_id,valid_from__lte=today).order_by('-valid_from','-version').first()
    if mapping is None or mapping.state!='enabled':raise ValidationError('إعداد ترحيل المبيعات مفقود أو محظور في هذا التاريخ.')
    codes={role:getattr(mapping,role).code if getattr(mapping,role+'_id') else None for role in ACCOUNT_ROLES}
    accounts=validate_accounts(codes)
    if registered and accounts['vat_payable'] is None:raise ValidationError('حدد حساب الضريبة المستحقة للمنشأة المسجلة.')
    # Read-only review. The future writer must lock/revalidate the period again.
    period=AccountingPeriod.objects.filter(starts_on__lte=today,ends_on__gte=today).exclude(state='void').first()
    if period is None or period.state!='open':raise ValidationError('تاريخ القيد يحتاج فترة مالية مفتوحة غير ملغاة.')
    lines,debit,credit=posting_lines(calculation['totals'],codes)
    for line in lines:line['account_name']=next(a.name for a in accounts.values() if a and a.code==line['account_code'])
    return dict(order_id=str(row.order_id),branch_id=str(branch_id),customer_id=str(customer_id),customer_name=row.snapshot['customer']['data']['name'],
        as_of=today.isoformat(),proposed_due_on=(today+timedelta(days=terms.payment_days)).isoformat(),payment_days=terms.payment_days,
        terms_version=terms.version,order_version=row.version,mapping_version=mapping.version,period_name=period.name,
        totals=calculation['totals'],lines=lines,debit=format(debit,'.2f'),credit=format(credit,'.2f'),
        can_post=False,can_issue_invoice=False,can_submit_to_zatca=False,can_deliver=False)
