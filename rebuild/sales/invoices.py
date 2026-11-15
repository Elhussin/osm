"""Atomic accounting core. Fiscal activation deliberately remains closed."""
from copy import deepcopy
from decimal import Decimal
import hashlib
import json
import uuid
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from access.authorization import require, visible_branches
from access.services import lock_access, audit
from finance.readiness import readiness
from finance.services import latest_profile, PROFILE_FIELDS
from finance.setup_services import _version, _date, account_snapshot
from finance import journals
from finance.models import JournalOperation
from .billing_preview import _posting_plan, billing_orders_for
from .orders import _shift
from .taxes import _request
from .models import Invoice, InvoiceCounter, InvoiceReversal, SaleOrder, InvoiceDocumentRevision
from .documents import document_snapshot


def invoices_for(actor_id):
    # Historical financial records contain no clinical/customer contact snapshot.
    branches = visible_branches(actor_id, "invoice.read")
    if not branches.exists():
        raise PermissionDenied
    return Invoice.objects.filter(branch__in=branches)


def _require_activation():
    if not readiness(latest_profile()).can_issue_tax_invoice:
        raise ValidationError("إصدار الفاتورة وتصحيحها غير مفعلين حتى اكتمال تحقق المستند وXML وSDK وبوابات الربط اللازمة.")


def _require_reversal_activation():
    # Issuance readiness alone cannot authorize correction of a fiscal document.
    raise ValidationError("تصحيح الفاتورة والعكس غير مفعلين حتى اكتمال مسار الإشعار المرتبط والتحقق الضريبي.")


def _number():
    counter, _ = InvoiceCounter.objects.select_for_update().get_or_create(pk=1)
    if counter.next_number > 9223372036854775806:
        raise ValidationError("استنفد تسلسل الفواتير سعته.")
    number = counter.next_number
    counter.next_number += 1
    counter.save(update_fields=["next_number"])
    return number


def _prior(model, request):
    prior = model.objects.filter(operation_key=request[0]).first()
    if prior and prior.payload_digest != request[1]:
        raise ValidationError("مفتاح العملية مستخدم بمحتوى مختلف.")
    return prior


def _check_complete():
    journals._check_balance()
    with connection.cursor() as cursor:
        cursor.execute("SET CONSTRAINTS sales_invoice_complete, sales_invoice_reversal_complete, sales_invoice_document_complete IMMEDIATE")
        cursor.execute("SET CONSTRAINTS sales_invoice_complete, sales_invoice_reversal_complete, sales_invoice_document_complete DEFERRED")


@transaction.atomic
def post_invoice(actor_id, *, order_id, expected_version, operation_key, reason, document_revision_id=None):
    lock_access()
    try:
        order = billing_orders_for(actor_id).get(pk=order_id)
    except (SaleOrder.DoesNotExist, ValueError, ValidationError):
        raise PermissionDenied from None
    for action in ("invoice.confirm", "payment.read", "payment.record"):
        require(actor_id, action, [order.branch_id])
    version = _version(expected_version)
    source = dict(kind="invoice", order_id=str(order.pk), expected_version=version)
    if document_revision_id is not None:
        source["document_revision_id"] = str(document_revision_id)
    request = _request(actor_id, operation_key, reason, **source)
    prior = _prior(Invoice, request)
    if prior:
        return prior
    if order.version != version or Invoice.objects.filter(order=order).exists():
        raise ValidationError("تغير الطلب أو صدرت له فاتورة؛ لا ترحيل مكرر.")
    _shift(actor_id, order.shift_id, order.branch_id)
    plan = _posting_plan(actor_id, order_id=order.pk)
    _require_activation()
    document = InvoiceDocumentRevision.objects.filter(order=order).order_by("-version").first()
    if not document or str(document.pk) != str(document_revision_id) or document.order_version != version:
        raise ValidationError("حدد أحدث إعداد لنوع المستند وبيانات مشتريه بعد مراجعة الطلب.")
    entry_key = uuid.uuid5(request[0], "invoice-journal")
    if JournalOperation.objects.filter(operation_key=entry_key).exists():
        raise ValidationError("مفتاح القيد التابع مستخدم؛ لا تبني لعملية قديمة.")
    quote = plan["quote"]
    snapshot = dict(version=1, order_id=str(order.pk), order_version=version, order_revision_id=str(order.current_revision_id),
        quote=deepcopy(quote.payload), seller={field: getattr(quote.fiscal_profile, field) for field in PROFILE_FIELDS},
        branch={"id": str(order.branch_id), "code": order.branch.code, "name": order.branch.name},
        document=document_snapshot(document),
        issued_on=plan["day"].isoformat(), currency="SAR")
    digest = hashlib.sha256(json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    invoice = Invoice.objects.create(number=_number(), order=order, order_revision_id=order.current_revision_id, order_version=version, document_revision=document,
        quote=quote, branch_id=order.branch_id, customer_id=order.customer_id, fiscal_profile_id=quote.fiscal_profile_id,
        posting_profile=plan["mapping"], period=plan["period"], issued_on=plan["day"],
        **{field: Decimal(plan["totals"][field]) for field in ("net", "vat", "tax_inclusive", "payable_rounding", "payable")},
        snapshot=snapshot, snapshot_digest=digest, operation_key=request[0], payload_digest=request[1], reason=request[2], created_by_id=actor_id)
    accounts = plan["accounts"]
    by_code = {account.code: account for account in accounts.values() if account}
    rows = [{"account": by_code[row["account_code"]], "debit": Decimal(row["debit"]), "credit": Decimal(row["credit"]),
        "description": "", "account_snapshot": account_snapshot(by_code[row["account_code"]])} for row in plan["lines"]]
    entry = journals._publish(actor_id, branch_id=order.branch_id, period=plan["period"], entry_date=plan["day"], reference=invoice.display_number,
        description="ترحيل مبيعات " + invoice.display_number, debit=plan["debit"], credit=plan["credit"], rows=rows, invoice=invoice)
    journal_request = journals._request(actor_id, "invoice_posted", entry_key, request[2], invoice=invoice.pk)
    journals._record(actor_id, "invoice_posted", journal_request, entry=entry)
    audit(actor_id, "sales.invoice.created", invoice.pk)
    _check_complete()
    return invoice


@transaction.atomic
def reverse_invoice_posting(actor_id, *, invoice_id, entry_date, operation_key, reason):
    lock_access()
    try:
        invoice = invoices_for(actor_id).select_related("posted_entry").get(pk=invoice_id)
    except (Invoice.DoesNotExist, ValueError, ValidationError):
        raise PermissionDenied from None
    for action in ("ledger.read", "ledger.post", "payment.reverse"):
        require(actor_id, action, [invoice.branch_id])
    day = _date(entry_date)
    request = _request(actor_id, operation_key, reason, kind="invoice_reversal", invoice_id=str(invoice.pk), entry_date=day.isoformat())
    prior = _prior(InvoiceReversal, request)
    if prior:
        return prior
    if day < invoice.issued_on or InvoiceReversal.objects.filter(invoice=invoice).exists():
        raise ValidationError("تاريخ العكس يسبق الأصل أو سبق عكسه.")
    # Additive migration tests may temporarily precede the delivery tables.
    from django.db import connection
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass(%s)", [connection.schema_name + ".sales_saledelivery"])
        has_deliveries = cursor.fetchone()[0] is not None
    if has_deliveries:
        from .models import SaleDelivery
        if SaleDelivery.objects.filter(invoice=invoice,reverses__isnull=True,correction__isnull=True).exists():
            raise ValidationError("صحح التسليم المرتبط قبل عكس المستند المالي.")
    from .returns import active_returns
    if active_returns(invoice.pk).exists():raise ValidationError('صحح المرتجعات النافذة قبل عكس الفاتورة.')
    _require_reversal_activation()
    period, original = journals._open_period(day), invoice.posted_entry
    entry_key = uuid.uuid5(request[0], "invoice-reversal-journal")
    if JournalOperation.objects.filter(operation_key=entry_key).exists():
        raise ValidationError("مفتاح القيد التابع مستخدم؛ لا تبني لعملية قديمة.")
    rows = [{"account_id": row.account_id, "debit": row.credit, "credit": row.debit, "description": row.description,
        "account_snapshot": row.account_snapshot} for row in original.lines.order_by("position")]
    entry = journals._publish(actor_id, branch_id=invoice.branch_id, period=period, entry_date=day, reference=invoice.display_number,
        description=request[2], debit=original.total_credit, credit=original.total_debit, rows=rows, reverses=original)
    journal_request = journals._request(actor_id, "journal_reversed", entry_key, request[2], original=original.pk, entry_date=day)
    journals._record(actor_id, "journal_reversed", journal_request, entry=entry)
    reversal = InvoiceReversal.objects.create(invoice=invoice, entry=entry, entry_date=day, operation_key=request[0], payload_digest=request[1], reason=request[2], created_by_id=actor_id)
    audit(actor_id, "sales.invoice.reversed", reversal.pk)
    _check_complete()
    return reversal
