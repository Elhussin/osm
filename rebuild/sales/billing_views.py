import uuid
from django import forms
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_http_methods
from django.utils import timezone
from access.authorization import require, allowed
from access.models import Branch
from workspace.forms import StyledForm
from workspace.views import secured, page, listing
from finance.setup_views import attempt
from .models import PostingProfileRevision, Invoice
from .billing_setup import setup_branches, profiles_for, revise_posting_profile
from .billing_preview import billing_orders_for, preview_invoice_posting


class PostingProfileForm(StyledForm):
    branch_id = forms.ModelChoiceField(label="الفرع", queryset=Branch.objects.none())
    valid_from = forms.DateField(label="تاريخ بدء الإعداد", widget=forms.DateInput(attrs={"type": "date"}))
    state = forms.ChoiceField(label="حالة الإعداد", choices=PostingProfileRevision._meta.get_field("state").choices)
    receivable_code = forms.CharField(label="رمز حساب ذمم المبيعات", max_length=30, required=False)
    revenue_code = forms.CharField(label="رمز حساب الإيراد", max_length=30, required=False)
    vat_payable_code = forms.CharField(label="رمز حساب الضريبة المستحقة", max_length=30, required=False)
    rounding_code = forms.CharField(label="رمز حساب فروق التقريب", max_length=30, required=False)
    expected_version = forms.IntegerField(min_value=0, widget=forms.HiddenInput)
    reason = forms.CharField(label="سبب الإعداد", max_length=300)
    operation_key = forms.UUIDField(widget=forms.HiddenInput)

    def __init__(self, *args, actor_id, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["branch_id"].queryset = setup_branches(actor_id)


@require_http_methods(["GET", "POST"])
@secured()
def posting_setup(request):
    branches = setup_branches(request.user.pk)
    try:
        selected = branches.filter(pk=request.GET.get("branch")).first() if request.GET.get("branch") else branches.first()
    except (ValidationError, ValueError):
        selected = None
    if request.method == "POST":
        require(request.user.pk, "company.manage")
        require(request.user.pk, "ledger.post")
    latest = profiles_for(request.user.pk).filter(branch=selected).order_by("-version").first() if selected else None
    initial = {"operation_key": uuid.uuid4(), "expected_version": latest.version if latest else 0, "branch_id": selected,
        "valid_from": max(timezone.localdate(), latest.valid_from) if latest else timezone.localdate(), "state": latest.state if latest else "enabled"}
    if latest and latest.state == "enabled":
        initial.update({role+"_code": getattr(latest, role).code if getattr(latest, role+"_id") else "" for role in ("receivable", "revenue", "vat_payable", "rounding")})
    form = PostingProfileForm(request.POST if request.method == "POST" else None, actor_id=request.user.pk, initial=initial)
    form.fields["branch_id"].widget = forms.HiddenInput()
    if request.method == "POST" and form.is_valid():
        values = form.cleaned_data.copy()
        values["branch_id"] = values["branch_id"].pk
        result = attempt(form, lambda: revise_posting_profile(request.user.pk, **values))
        if result:
            return redirect("/sales/posting-setup/?branch=" + str(result.branch_id))
    rows = profiles_for(request.user.pk).select_related("branch").order_by("branch__code", "-version")
    return page(request, "sales/posting_setup.html", title="إعداد ترحيل المبيعات", active_page="posting_setup", form=form,
        branches=branches, selected_branch=selected, editable=bool(selected and allowed(request.user.pk, "company.manage") and allowed(request.user.pk, "ledger.post", [selected.pk])),
        **listing(request, rows), status=422 if form.errors else 200)


@require_http_methods(["GET"])
@secured()
def billing_list(request):
    rows = billing_orders_for(request.user.pk).filter(invoice__isnull=True).select_related("branch", "confirmed_quote").order_by("-created_at", "id")
    return page(request, "sales/billing_list.html", title="مراجعة الفوترة", active_page="billing", **listing(request, rows))


@require_http_methods(["GET"])
@secured()
def billing_detail(request, order_id):
    order = get_object_or_404(billing_orders_for(request.user.pk).only("id", "branch_id"), pk=order_id)
    invoice = Invoice.objects.filter(order=order).only("id").first()
    if invoice:
        return redirect("sales-invoice", invoice_id=invoice.pk)
    result, errors = None, []
    try:
        result = preview_invoice_posting(request.user.pk, order_id=order.pk)
    except ValidationError as exc:
        errors = exc.messages
    return page(request, "sales/billing_detail.html", title="معاينة ترحيل المبيعات", active_page="billing", order_id=order.pk, result=result, errors=errors)
