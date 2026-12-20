from django.shortcuts import get_object_or_404
from django.core.paginator import Paginator
import re
from django.views.decorators.http import require_http_methods
from access.authorization import allowed
from workspace.views import secured, page, listing
from .invoices import invoices_for
from .models import InvoiceReversal
from .validation_attempts import validation_attempts_for


def _diagnostic_row(attempt):
    report = attempt.report
    labels = {"passed": "اجتاز الفحص المحلي", "failed": "لم يجتز الفحص المحلي", "blocked": "تعذّر تشغيل الفحص"}
    codes = report.get("codes", [])
    codes = [code for code in codes if isinstance(code, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,79}", code)] if isinstance(codes, list) else []
    version = report.get("sdk_version")
    version = version if isinstance(version, str) and re.fullmatch(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", version) else "غير متاح"
    # Only a bounded financial diagnostic projection reaches HTML, never the raw report.
    return dict(id=attempt.pk, created_at=attempt.created_at, label=labels.get(report.get("status"), "نتيجة غير معروفة"),
        sdk_version=version, xml_sha256=report["xml_sha256"], xml_bytes=report["xml_bytes"], codes=codes[:128])


@require_http_methods(["GET"])
@secured()
def invoice_list(request):
    rows = invoices_for(request.user.pk).select_related("branch").order_by("-number")
    return page(request, "sales/invoices.html", title="سجل الفواتير", active_page="billing", **listing(request, rows))


@require_http_methods(["GET"])
@secured()
def invoice_detail(request, invoice_id):
    invoice = get_object_or_404(invoices_for(request.user.pk).select_related("branch"), pk=invoice_id)
    rows = [{"sku": source["catalog"]["sku"], "product": source["catalog"]["product"], "quantity": row["quantity"],
        "unit": source["catalog"]["unit_label"], "net": row["taxable_net"]} for row, source in zip(invoice.snapshot["quote"]["rows"], invoice.snapshot["quote"]["sources"])]
    entry = invoice.posted_entry if allowed(request.user.pk, "ledger.read", [invoice.branch_id]) else None
    reversal = InvoiceReversal.objects.filter(invoice=invoice).only("entry_date").first()
    history = Paginator(validation_attempts_for(request.user.pk, invoice_id=invoice.pk).only("id", "created_at", "report"), 10).get_page(request.GET.get("history_page"))
    history_rows = [_diagnostic_row(attempt) for attempt in history]
    return page(request, "sales/invoice.html", title=invoice.display_number, active_page="billing", invoice=invoice, rows=rows,
        entry=entry, reversal=reversal, validation_history=history, validation_rows=history_rows,
        show_candidates=allowed(request.user.pk,'provider.configure') and allowed(request.user.pk,'invoice.confirm',[invoice.branch_id]),
        show_cash=allowed(request.user.pk,'payment.read',[invoice.branch_id]),
        show_delivery=allowed(request.user.pk,'payment.read',[invoice.branch_id]))
