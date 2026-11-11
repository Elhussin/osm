"""Financial projection only; never read OrderRevision.snapshot or clinical records."""
from decimal import Decimal, localcontext
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone
from access.authorization import allowed, visible_branches
from access.services import lock_access
from clinical.models import CustomerBranchAccess
from finance.services import latest_profile
from finance.readiness import readiness
from finance.journals import _open_period
from finance.journal_money import normalize_lines
from inventory.tracking import position_for, STOCK_KINDS
from .amounts import calculate_document
from .billing_setup import validate_accounts, ACCOUNT_ROLES
from .models import SaleOrder, PostingProfileRevision, TaxTreatmentRevision, OrderHold
from .taxes import tax_snapshot
from .tax_codes import treatment


def billing_orders_for(actor_id):
    branches = visible_branches(actor_id, "invoice.read")
    if not branches.exists():
        raise PermissionDenied
    links = CustomerBranchAccess.objects.filter(customer_id=OuterRef("customer_id"), branch_id=OuterRef("branch_id"), customer__active=True)
    return SaleOrder.objects.filter(state="confirmed", branch__in=branches).annotate(
        customer_visible=Exists(links)).filter(customer_visible=True)


def _financial_source(quote, today):
    payload = quote.payload
    profile = latest_profile()
    if not profile or profile.pk != quote.fiscal_profile_id or not readiness(profile).seller_data_complete:
        raise ValidationError("تغير ملف البائع أو بياناته ناقصة؛ راجع الطلب قبل الفوترة.")
    if quote.as_of > today:
        raise ValidationError("مصدر الطلب بتاريخ مستقبل؛ لا معاينة ترحيل اليوم.")
    registered = profile.registration_status == "registered"
    inputs, sources, rows = payload["inputs"], payload["sources"], payload["rows"]
    if not len(inputs) == len(sources) == len(rows):
        raise ValidationError("مصادر المعاينة لا تطابق بنودها.")
    calculation = []
    for item, source, row in zip(inputs, sources, rows):
        tax = source["tax_revision"]
        if registered:
            current = TaxTreatmentRevision.objects.filter(variant_id=source["catalog"]["variant_id"], valid_from__lte=today).order_by("-valid_from", "-version").first()
            if not current or current.state != "reviewed" or not tax or tax_snapshot(current) != tax:
                raise ValidationError("تغير التصنيف الضريبي أو حظر؛ راجع الطلب.")
            if row["tax"] != treatment(current.category, current.reason_code, current.reason_text):
                raise ValidationError("ضريبة البند لا تطابق التصنيف المراجع.")
        calculation.append({key: item[key] for key in ("quantity", "price_basis", "discount_kind", "discount_value")} | {
            "unit_amount": item["unit_amount"] if item["price_basis"] == "gross" else source["catalog"]["unit_price"],
            "tax": row["tax"] if registered else None})
    discount = payload["document_discount_input"]
    result = calculate_document(calculation, document_discount_kind=discount["kind"], document_discount_value=discount["value"], seller_registered=registered)
    if any(result[key] != payload[key] for key in result):
        raise ValidationError("مبالغ اللقطة لا تطابق إعادة الحساب.")
    if any(Decimal(result["totals"][key]) != getattr(quote, key) for key in ("net", "vat", "tax_inclusive", "payable_rounding", "payable")):
        raise ValidationError("رؤوس المبالغ لا تطابق اللقطة.")
    return result, registered


@transaction.atomic
def _posting_plan(actor_id, *, order_id):
    lock_access()
    try:
        order = billing_orders_for(actor_id).select_related("confirmed_quote").get(pk=order_id)
    except (SaleOrder.DoesNotExist, ValueError, ValidationError):
        raise PermissionDenied from None
    today = timezone.localdate()
    quote = order.confirmed_quote
    if not quote or quote.branch_id != order.branch_id or quote.customer_id != order.customer_id:
        raise ValidationError("مصدر التأكيد غير صالح.")
    try:
        calculation, registered = _financial_source(quote, today)
    except (KeyError, TypeError, ValueError, ArithmeticError):
        raise ValidationError("مصدر المبالغ المحفوظ غير صالح؛ لا ترحيل.") from None
    mapping = PostingProfileRevision.objects.filter(branch_id=order.branch_id, valid_from__lte=today).order_by("-valid_from", "-version").first()
    if not mapping or mapping.state != "enabled":
        raise ValidationError("إعداد ترحيل المبيعات مفقود أو محظور في هذا التاريخ.")
    codes = {role: getattr(mapping, role).code if getattr(mapping, role + "_id") else None for role in ACCOUNT_ROLES}
    accounts = validate_accounts(codes)
    if registered and not accounts["vat_payable"]:
        raise ValidationError("حدد حساب الضريبة المستحقة للمنشأة المسجلة.")
    period = _open_period(today)
    # Query only financial/stock binding fields, never the clinical revision snapshot.
    holds = {hold.position: hold.reservation for hold in OrderHold.objects.filter(revision_id=order.current_revision_id).select_related("reservation")}
    stock_positions = set()
    from catalog.models import Variant
    for index, (row, source) in enumerate(zip(calculation["rows"], quote.payload["sources"]), 1):
        variant = Variant.objects.select_related("product").get(pk=source["catalog"]["variant_id"])
        if variant.product.kind not in STOCK_KINDS:
            continue
        stock_positions.add(index)
        hold = holds.get(index)
        quantity = int(row["quantity"])
        if not hold or (hold.branch_id, hold.variant_id, hold.held, hold.issued, hold.released, hold.cancelled) != (order.branch_id, variant.pk, quantity, 0, 0, False):
            raise ValidationError("حجز الطلب غير كامل؛ لا معاينة ترحيل.")
        position_for(variant, order.branch_id, str(hold.position_id) if hold.position_id else None, for_use=True)
    if set(holds) != stock_positions:
        raise ValidationError("حجوزات الطلب لا تطابق بنوده المخزنية.")
    totals = calculation["totals"]
    if Decimal(totals["payable"]) <= 0:
        raise ValidationError("المستند الصفري يحتاج مسارًا مستقلًا؛ لا قيد صفري.")
    lines = []
    def line(role, side, value):
        if value:
            lines.append({"account_code": codes[role], "debit": format(value if side == "debit" else 0, ".2f"), "credit": format(value if side == "credit" else 0, ".2f")})
    with localcontext() as context:
        context.prec = 50
        line("receivable", "debit", Decimal(totals["payable"]))
        line("revenue", "credit", Decimal(totals["net"]))
        line("vat_payable", "credit", Decimal(totals["vat"]))
        rounding = Decimal(totals["payable_rounding"])
        line("rounding", "credit" if rounding > 0 else "debit", abs(rounding))
        lines, debit, credit = normalize_lines(lines)
    if debit != credit:
        raise ValidationError("القيد المقترح غير متوازن.")
    return dict(order=order, quote=quote, mapping=mapping, period=period, accounts=accounts, day=today, totals=totals, lines=lines, debit=debit, credit=credit)


@transaction.atomic
def preview_invoice_posting(actor_id, *, order_id):
    plan = _posting_plan(actor_id, order_id=order_id)
    order, mapping, period = plan["order"], plan["mapping"], plan["period"]
    lines, accounts = plan["lines"], plan["accounts"]
    can_read_ledger = allowed(actor_id, "ledger.read", [order.branch_id])
    if can_read_ledger:
        for row in lines:
            row["account_name"] = next(account.name for account in accounts.values() if account and account.code == row["account_code"])
    return dict(order_id=str(order.pk), branch_id=str(order.branch_id), as_of=plan["day"].isoformat(), totals=plan["totals"],
        mapping_version=mapping.version, period_name=period.name if can_read_ledger else None,
        lines=lines if can_read_ledger else None, debit=format(plan["debit"], ".2f") if can_read_ledger else None,
        credit=format(plan["credit"], ".2f") if can_read_ledger else None, can_issue_invoice=False, can_submit_to_zatca=False)
