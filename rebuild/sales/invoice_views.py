from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods
from access.authorization import allowed
from workspace.views import secured, page, listing
from .invoices import invoices_for
from .models import InvoiceReversal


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
    return page(request, "sales/invoice.html", title=invoice.display_number, active_page="billing", invoice=invoice, rows=rows,
        entry=entry, reversal=reversal)
