import uuid
from django import forms
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_http_methods
from access.authorization import allowed, require
from finance.setup_views import attempt
from workspace.forms import StyledForm
from workspace.views import secured, page
from .billing_preview import billing_orders_for
from .documents import prepare_invoice_document
from .models import Invoice

BUYER_FIELDS = {"legal_name": "الاسم القانوني للمنشأة المشترية", "vat_number": "رقم ضريبة المنشأة المشترية", "street": "شارع المشتري", "building_number": "رقم مبنى المشتري", "additional_number": "الرقم الإضافي للمشتري", "country_subentity": "منطقة المشتري", "district": "حي المشتري", "city": "مدينة المشتري", "postal_code": "الرمز البريدي للمشتري"}


class DocumentForm(StyledForm):
    kind = forms.ChoiceField(label="نوع المستند", choices=[("", "اختر نوع المستند"), ("simplified", "مبسطة للأفراد"), ("standard", "ضريبية لمنشأة سعودية مسجلة")])
    supply_date = forms.DateField(label="تاريخ التوريد الفعلي للفاتورة الضريبية", required=False, widget=forms.DateInput(attrs={"type": "date"}), help_text="لا يسجل هذا الحقل تسليمًا مخزنيًا.")
    payment_means = forms.ChoiceField(label="وسيلة السداد المتفق عليها", required=False, choices=[("", "لم تحدد (اختيارية للمبسطة)"), ("1", "وسيلة غير محددة / أخرى"), ("10", "نقدًا"), ("30", "تحويل"), ("42", "حساب بنكي"), ("48", "بطاقة")], help_text="بيان الفاتورة فقط؛ لا يسجل دفعة أو تحصيلًا.")
    reason = forms.CharField(label="سبب الإعداد أو التعديل", max_length=300)
    expected_version = forms.IntegerField(min_value=0, widget=forms.HiddenInput)
    expected_order_version = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    operation_key = forms.UUIDField(widget=forms.HiddenInput)

    def __init__(self, *args, selected_kind=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["kind"].widget = forms.HiddenInput()
        for key, label in BUYER_FIELDS.items():
            widget = forms.TextInput(attrs={"class": "control"}) if selected_kind == "standard" else forms.HiddenInput()
            self.fields["buyer_"+key] = forms.CharField(label=label, max_length=500 if key != "vat_number" else 15, required=selected_kind == "standard", widget=widget)
        self.fields["supply_date"].required = selected_kind == "standard"
        self.fields["payment_means"].required = selected_kind == "standard"
        if selected_kind != "standard":
            self.fields["supply_date"].widget = forms.HiddenInput()
        self.order_fields(["kind", *["buyer_"+key for key in BUYER_FIELDS], "supply_date", "payment_means", "reason", "expected_version", "expected_order_version", "operation_key"])


@require_http_methods(["GET", "POST"])
@secured()
def document_setup(request, order_id):
    order = get_object_or_404(billing_orders_for(request.user.pk), pk=order_id)
    invoice = Invoice.objects.filter(order=order).only("id").first()
    if invoice:
        return redirect("sales-invoice", invoice_id=invoice.pk)
    if request.method == "POST":
        require(request.user.pk, "invoice.create", [order.branch_id])
    latest = order.document_revisions.order_by("-version").first()
    selected_kind = request.POST.get("kind") if request.method == "POST" else request.GET.get("kind", latest.kind if latest else "")
    if selected_kind not in ("simplified", "standard"):
        selected_kind = ""
    initial = dict(operation_key=uuid.uuid4(), expected_version=latest.version if latest else 0, expected_order_version=order.version,
        kind=selected_kind, supply_date=latest.supply_date if latest and selected_kind == "standard" else None, payment_means=latest.payment_means if latest else "")
    if latest and selected_kind == "standard":
        initial.update({"buyer_"+key: latest.buyer.get(key, "") for key in BUYER_FIELDS})
    form = DocumentForm(request.POST if request.method == "POST" else None, initial=initial, selected_kind=selected_kind)
    if request.method == "POST" and form.is_valid():
        values = form.cleaned_data.copy()
        buyer = {key: values.pop("buyer_"+key) for key in BUYER_FIELDS}
        values["buyer"] = (buyer | {"country": "SA"}) if values["kind"] == "standard" or any(buyer.values()) else {}
        if attempt(form, lambda: prepare_invoice_document(request.user.pk, order_id=order.pk, **values)):
            return redirect("sales-document", order_id=order.pk)
    return page(request, "sales/document.html", title="بيانات الفاتورة والمشتري", active_page="billing", order=order, latest=latest,
        form=form, selected_kind=selected_kind, editable=allowed(request.user.pk, "invoice.create", [order.branch_id]), history=order.document_revisions.order_by("-version")[:20], status=422 if form.errors else 200)
