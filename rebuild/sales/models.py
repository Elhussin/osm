import uuid
from django.conf import settings
from django.db import models
from django.db.models import Q, F


class CashRegister(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey("access.Branch", on_delete=models.PROTECT)
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=200)
    cash_account = models.OneToOneField("finance.Account", on_delete=models.PROTECT)
    currency = models.CharField(max_length=3, default="SAR")
    active = models.BooleanField(default=True)
    version = models.PositiveIntegerField(default=1)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["branch", "code"], name="sales_register_branch_code"),
            models.CheckConstraint(condition=Q(version__gte=1, currency="SAR", code__regex=r"^[A-Z0-9][A-Z0-9-]*$"), name="sales_register_valid"),
        ]


class RegisterOperation(models.Model):
    KINDS = [("created", "إنشاء صندوق"), ("renamed", "تغيير اسم الصندوق"), ("activated", "تفعيل صندوق"), ("disabled", "تعطيل صندوق")]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    register = models.ForeignKey(CashRegister, on_delete=models.PROTECT, related_name="operations")
    kind = models.CharField(max_length=12, choices=KINDS)
    before = models.JSONField(default=dict)
    after = models.JSONField()
    reason = models.CharField(max_length=300)
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(kind__in=["created", "renamed", "activated", "disabled"]), name="sales_register_operation_kind")]


class CashShift(models.Model):
    STATES = [("open", "مفتوحة"), ("review", "بانتظار اعتماد فرق الجرد"), ("closed", "مغلقة")]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    register = models.ForeignKey(CashRegister, on_delete=models.PROTECT, related_name="shifts")
    branch = models.ForeignKey("access.Branch", on_delete=models.PROTECT)
    register_snapshot = models.JSONField()
    currency = models.CharField(max_length=3, default="SAR")
    opening_cash = models.DecimalField(max_digits=18, decimal_places=2)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="opened_cash_shifts")
    opened_at = models.DateTimeField(auto_now_add=True)
    custodian = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="held_cash_shifts")
    pending_to = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="incoming_cash_shifts")
    pending_cash = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    state = models.CharField(max_length=8, choices=STATES, default="open")
    version = models.PositiveIntegerField(default=1)
    expected_cash = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    counted_cash = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    difference = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    closed_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["register"], condition=Q(state__in=["open", "review"]), name="sales_one_unclosed_shift"),
            models.CheckConstraint(condition=Q(currency="SAR", version__gte=1, opening_cash__gte=0), name="sales_shift_identity"),
            models.CheckConstraint(condition=Q(pending_to__isnull=True, pending_cash__isnull=True) | (Q(state="open", pending_to__isnull=False, pending_cash__isnull=False, pending_cash__gte=0) & ~Q(pending_to=F("custodian"))), name="sales_shift_pending"),
            models.CheckConstraint(condition=Q(state="open", expected_cash__isnull=True, counted_cash__isnull=True, difference__isnull=True, closed_at__isnull=True) | (Q(expected_cash__isnull=False, expected_cash__gte=0, counted_cash__isnull=False, counted_cash__gte=0, difference__isnull=False, difference=F("counted_cash")-F("expected_cash"), pending_to__isnull=True, pending_cash__isnull=True) & ((Q(state="review", closed_at__isnull=True) & ~Q(difference=0)) | Q(state="closed", closed_at__isnull=False, closed_at__gte=F("opened_at")))), name="sales_shift_count_state"),
        ]

    @property
    def display_code(self):
        return str(self.pk)[:8].upper()


class ShiftEvent(models.Model):
    KINDS = [("opened", "فتح وردية"), ("handover_requested", "طلب تسليم عهدة"), ("handover_cancelled", "إلغاء طلب التسليم"), ("handover_rejected", "رفض استلام العهدة"), ("handover_accepted", "قبول استلام العهدة"), ("count_submitted", "تسجيل جرد الإغلاق"), ("variance_approved", "اعتماد فرق الجرد")]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    shift = models.ForeignKey(CashShift, on_delete=models.PROTECT, related_name="events")
    version = models.PositiveIntegerField()
    kind = models.CharField(max_length=24, choices=KINDS)
    before = models.JSONField(default=dict)
    after = models.JSONField()
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["shift", "version"], name="sales_shift_event_version"), models.CheckConstraint(condition=Q(version__gte=1, kind__in=["opened", "handover_requested", "handover_cancelled", "handover_rejected", "handover_accepted", "count_submitted", "variance_approved"]), name="sales_shift_event_kind")]


class TaxTreatmentRevision(models.Model):
    STATES = [("reviewed", "مراجع داخليًا"), ("blocked", "محظور لحين المراجعة")]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    variant = models.ForeignKey("catalog.Variant", on_delete=models.PROTECT, related_name="tax_revisions")
    version = models.PositiveIntegerField()
    valid_from = models.DateField()
    state = models.CharField(max_length=10, choices=STATES)
    category = models.CharField(max_length=1, blank=True)
    rate = models.DecimalField(max_digits=5, decimal_places=2, null=True)
    reason_code = models.CharField(max_length=32, blank=True)
    reason_text = models.CharField(max_length=300, blank=True)
    basis = models.CharField(max_length=500)
    reason = models.CharField(max_length=300)
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["variant", "version"], name="sales_tax_revision_version"),
            models.CheckConstraint(condition=Q(version__gte=1, valid_from__gte="2020-07-01") & (Q(state="blocked", category="", rate__isnull=True, reason_code="", reason_text="") | (Q(state="reviewed", rate__isnull=False) & (Q(category="S", rate=15, reason_code="", reason_text="") | (Q(category__in=["Z", "E", "O"], rate=0) & ~Q(reason_code="") & ~Q(reason_text=""))))), name="sales_tax_revision_shape")]


class TaxQuote(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey("access.Branch", on_delete=models.PROTECT)
    customer = models.ForeignKey("clinical.Customer", null=True, on_delete=models.PROTECT)
    fiscal_profile = models.ForeignKey("finance.FiscalProfileRevision", on_delete=models.PROTECT)
    as_of = models.DateField()
    currency = models.CharField(max_length=3, default="SAR")
    payload = models.JSONField()
    net = models.DecimalField(max_digits=18, decimal_places=2)
    vat = models.DecimalField(max_digits=18, decimal_places=2)
    tax_inclusive = models.DecimalField(max_digits=18, decimal_places=2)
    payable_rounding = models.DecimalField(max_digits=18, decimal_places=2)
    payable = models.DecimalField(max_digits=18, decimal_places=2)
    reason = models.CharField(max_length=300)
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(currency="SAR", as_of__gte="2020-07-01", net__gte=0, vat__gte=0, tax_inclusive=F("net")+F("vat"), payable=F("tax_inclusive")+F("payable_rounding"), payable__gte=0, payable_rounding__gte="-0.01", payable_rounding__lte="0.01"), name="sales_tax_quote_totals")]


class SaleOrder(models.Model):
    STATES = [("draft", "مسودة"), ("confirmed", "مؤكد"), ("cancelled", "ملغى")]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey("access.Branch", on_delete=models.PROTECT)
    customer = models.ForeignKey("clinical.Customer", on_delete=models.PROTECT)
    shift = models.ForeignKey(CashShift, on_delete=models.PROTECT)
    state = models.CharField(max_length=10, choices=STATES, default="draft")
    version = models.PositiveIntegerField(default=1)
    current_revision = models.ForeignKey("OrderRevision", null=True, on_delete=models.PROTECT, related_name="current_for")
    confirmed_quote = models.OneToOneField(TaxQuote, null=True, on_delete=models.PROTECT, related_name="confirmed_order")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(version__gte=1, state__in=["draft", "confirmed", "cancelled"]) & (Q(state="draft", confirmed_quote__isnull=True) | Q(state="confirmed", confirmed_quote__isnull=False) | Q(state="cancelled")), name="sales_order_state")]


class OrderRevision(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(SaleOrder, on_delete=models.PROTECT, related_name="revisions")
    version = models.PositiveIntegerField()
    quote = models.OneToOneField(TaxQuote, on_delete=models.PROTECT, related_name="order_revision")
    prescription_revision = models.ForeignKey("clinical.PrescriptionRevision", null=True, on_delete=models.PROTECT)
    snapshot = models.JSONField()
    positions = models.JSONField(default=list)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["order", "version"], name="sales_order_revision_version"), models.CheckConstraint(condition=Q(version__gte=1), name="sales_order_revision_positive")]


class OrderEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(SaleOrder, on_delete=models.PROTECT, related_name="events")
    version = models.PositiveIntegerField()
    kind = models.CharField(max_length=12, choices=[("saved", "حفظ مسودة"), ("confirmed", "تأكيد وحجز"), ("cancelled", "إلغاء وتحرير")])
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["order", "version"], name="sales_order_event_version"), models.CheckConstraint(condition=Q(version__gte=1, kind__in=["saved", "confirmed", "cancelled"]), name="sales_order_event_kind")]


class OrderHold(models.Model):
    revision = models.ForeignKey(OrderRevision, on_delete=models.PROTECT, related_name="holds")
    position = models.PositiveSmallIntegerField()
    reservation = models.OneToOneField("inventory.StockReservation", on_delete=models.PROTECT, related_name="sale_hold")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["revision", "position"], name="sales_order_hold_line"), models.CheckConstraint(condition=Q(position__gte=1, position__lte=40), name="sales_order_hold_position")]


class PostingProfileRevision(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey("access.Branch", on_delete=models.PROTECT, related_name="sales_posting_revisions")
    version = models.PositiveIntegerField()
    valid_from = models.DateField()
    state = models.CharField(max_length=8, choices=[("enabled", "مهيأ للمراجعة"), ("blocked", "محظور")])
    receivable = models.ForeignKey("finance.Account", null=True, on_delete=models.PROTECT, related_name="sales_receivable_profiles")
    revenue = models.ForeignKey("finance.Account", null=True, on_delete=models.PROTECT, related_name="sales_revenue_profiles")
    vat_payable = models.ForeignKey("finance.Account", null=True, on_delete=models.PROTECT, related_name="sales_vat_profiles")
    rounding = models.ForeignKey("finance.Account", null=True, on_delete=models.PROTECT, related_name="sales_rounding_profiles")
    snapshot = models.JSONField()
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["branch", "version"], name="sales_posting_profile_version"),
            models.CheckConstraint(condition=Q(version__gte=1, valid_from__gte="2020-07-01") & (
                Q(state="blocked", receivable__isnull=True, revenue__isnull=True, vat_payable__isnull=True, rounding__isnull=True) |
                Q(state="enabled", receivable__isnull=False, revenue__isnull=False, rounding__isnull=False)), name="sales_posting_profile_shape")]


class InvoiceCounter(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    next_number = models.BigIntegerField(default=1)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(id=1, next_number__gte=1), name="sales_invoice_counter_valid")]


class InvoiceDocumentRevision(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(SaleOrder, on_delete=models.PROTECT, related_name="document_revisions")
    version = models.PositiveIntegerField()
    order_version = models.PositiveIntegerField()
    kind = models.CharField(max_length=10, choices=[("simplified", "مبسطة للأفراد"), ("standard", "ضريبية لمنشأة مسجلة")])
    buyer = models.JSONField(default=dict)
    supply_date = models.DateField(null=True)
    payment_means = models.CharField(max_length=2, blank=True)
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["order", "version"], name="sales_document_revision_version"),
            models.CheckConstraint(condition=Q(version__gte=1, order_version__gte=1, payment_means__in=["", "1", "10", "30", "42", "48"]) & (
                Q(kind="simplified", buyer={}, supply_date__isnull=True) |
                (Q(kind="standard", supply_date__isnull=False) & ~Q(buyer={}) & ~Q(payment_means=""))), name="sales_document_revision_shape")]


class Invoice(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    number = models.BigIntegerField(unique=True)
    order = models.OneToOneField(SaleOrder, on_delete=models.PROTECT, related_name="invoice")
    order_revision = models.OneToOneField(OrderRevision, on_delete=models.PROTECT, related_name="invoice")
    order_version = models.PositiveIntegerField()
    document_revision = models.OneToOneField(InvoiceDocumentRevision, null=True, on_delete=models.PROTECT, related_name="invoice")
    quote = models.OneToOneField(TaxQuote, on_delete=models.PROTECT, related_name="invoice")
    branch = models.ForeignKey("access.Branch", on_delete=models.PROTECT)
    customer = models.ForeignKey("clinical.Customer", on_delete=models.PROTECT)
    fiscal_profile = models.ForeignKey("finance.FiscalProfileRevision", on_delete=models.PROTECT)
    posting_profile = models.ForeignKey(PostingProfileRevision, on_delete=models.PROTECT)
    period = models.ForeignKey("finance.AccountingPeriod", on_delete=models.PROTECT)
    issued_on = models.DateField()
    currency = models.CharField(max_length=3, default="SAR")
    net = models.DecimalField(max_digits=18, decimal_places=2)
    vat = models.DecimalField(max_digits=18, decimal_places=2)
    tax_inclusive = models.DecimalField(max_digits=18, decimal_places=2)
    payable_rounding = models.DecimalField(max_digits=18, decimal_places=2)
    payable = models.DecimalField(max_digits=18, decimal_places=2)
    snapshot = models.JSONField()
    snapshot_digest = models.CharField(max_length=64)
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def display_number(self):
        return f"INV-{self.number:08d}"

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(number__gte=1, order_version__gte=1, currency="SAR", issued_on__gte="2020-07-01",
            net__gte=0, vat__gte=0, tax_inclusive=F("net")+F("vat"), payable=F("tax_inclusive")+F("payable_rounding"),
            payable__gt=0, payable_rounding__gte="-0.01", payable_rounding__lte="0.01"), name="sales_invoice_totals")]


class InvoiceReversal(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice = models.OneToOneField(Invoice, on_delete=models.PROTECT, related_name="reversal")
    entry = models.OneToOneField("finance.JournalEntry", on_delete=models.PROTECT, related_name="invoice_reversal")
    entry_date = models.DateField()
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class InvoiceValidationAttempt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="validation_attempts")
    report = models.JSONField()
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class EgsUnitPreparation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_id = models.UUIDField(editable=False)
    branch = models.ForeignKey("access.Branch", on_delete=models.PROTECT)
    code = models.CharField(max_length=40)
    deployment_scope = models.CharField(max_length=10)
    manufacturer = models.CharField(max_length=64)
    model = models.CharField(max_length=64)
    serial_id = models.UUIDField(unique=True, editable=False)
    vat_number = models.CharField(max_length=15)
    fiscal_profile = models.ForeignKey("finance.FiscalProfileRevision", on_delete=models.PROTECT)
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["branch", "deployment_scope", "code"], name="sales_egs_preparation_code"),
            models.CheckConstraint(condition=Q(deployment_scope__in=["test", "production"], code__regex=r"^[A-Z0-9][A-Z0-9_-]{0,39}$", vat_number__regex=r"^3[0-9]{13}3$"), name="sales_egs_preparation_shape")]


class FiscalDocumentPreparation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="fiscal_preparations")
    egs_preparation = models.ForeignKey(EgsUnitPreparation, on_delete=models.PROTECT)
    previous_preparation = models.OneToOneField("self", null=True, on_delete=models.PROTECT, related_name="successor")
    kind = models.CharField(max_length=10)
    source_digest = models.CharField(max_length=64)
    planned_at = models.DateTimeField()
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["invoice"], condition=Q(previous_preparation__isnull=True), name="sales_fiscal_preparation_root"),
            models.CheckConstraint(condition=Q(kind__in=["standard", "simplified"], source_digest__regex=r"^[a-f0-9]{64}$"), name="sales_fiscal_preparation_shape")]


class FiscalPreparationAbandonment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    preparation = models.OneToOneField(FiscalDocumentPreparation, on_delete=models.PROTECT, related_name="abandonment")
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class FiscalGenerationReservation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    preparation = models.OneToOneField(FiscalDocumentPreparation, on_delete=models.PROTECT, related_name="generation_reservation")
    egs_preparation = models.OneToOneField(EgsUnitPreparation, on_delete=models.PROTECT, related_name="generation_reservation")
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class FiscalGenerationClaim(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reservation = models.ForeignKey(FiscalGenerationReservation, on_delete=models.PROTECT, related_name="claims")
    version = models.PositiveIntegerField()
    previous_claim = models.OneToOneField("self", null=True, on_delete=models.PROTECT, related_name="successor")
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["reservation", "version"], name="sales_generation_claim_version"),
            models.CheckConstraint(condition=Q(version=1, previous_claim__isnull=True) | Q(version__gt=1, previous_claim__isnull=False), name="sales_generation_claim_shape")]


class FiscalGenerationInput(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reservation = models.OneToOneField(FiscalGenerationReservation, on_delete=models.PROTECT, related_name="generation_input")
    allocated_claim = models.OneToOneField(FiscalGenerationClaim, on_delete=models.PROTECT, related_name="generation_input")
    counter = models.PositiveBigIntegerField()
    previous_hash = models.CharField(max_length=88)
    unsigned_xml = models.BinaryField()
    source_sha256 = models.CharField(max_length=64)
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class FiscalGenerationHash(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    generation_input = models.OneToOneField(FiscalGenerationInput, on_delete=models.PROTECT, related_name="canonical_result")
    recorded_claim = models.ForeignKey(FiscalGenerationClaim, on_delete=models.PROTECT)
    source_sha256 = models.CharField(max_length=64)
    canonical_sha256 = models.CharField(max_length=64)
    invoice_hash = models.CharField(max_length=44)
    canonical_size = models.PositiveIntegerField()
    engine_version = models.CharField(max_length=8)
    engine_sha256 = models.CharField(max_length=64)
    algorithm = models.CharField(max_length=80)
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class FiscalArtifactCandidate(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    generation_hash = models.ForeignKey(FiscalGenerationHash, on_delete=models.PROTECT, related_name="artifact_candidates")
    recorded_claim = models.ForeignKey(FiscalGenerationClaim, on_delete=models.PROTECT)
    xml = models.BinaryField()
    raw_sha256 = models.CharField(max_length=64)
    canonical_sha256 = models.CharField(max_length=64)
    engine_version = models.CharField(max_length=8)
    engine_sha256 = models.CharField(max_length=64)
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def verification_state(self):
        return "unverified"


class FiscalArtifactValidation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    candidate = models.ForeignKey(FiscalArtifactCandidate, on_delete=models.PROTECT, related_name="validation_attempts")
    recorded_claim = models.ForeignKey(FiscalGenerationClaim, on_delete=models.PROTECT)
    report = models.JSONField()
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class FiscalArtifactProof(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    candidate = models.ForeignKey(FiscalArtifactCandidate, on_delete=models.PROTECT, related_name="local_proofs")
    recorded_claim = models.ForeignKey(FiscalGenerationClaim, on_delete=models.PROTECT)
    report = models.JSONField()
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class CashPayment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="cash_payments")
    shift = models.ForeignKey(CashShift, on_delete=models.PROTECT, related_name="cash_payments")
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    received_on = models.DateField()
    period = models.ForeignKey("finance.AccountingPeriod", on_delete=models.PROTECT)
    cash_account = models.ForeignKey("finance.Account", on_delete=models.PROTECT, related_name="cash_receipts")
    receivable_account = models.ForeignKey("finance.Account", on_delete=models.PROTECT, related_name="settled_receivables")
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0) & ~Q(cash_account=F("receivable_account")), name="sales_cash_payment_valid")]


class CashPaymentReversal(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    payment = models.OneToOneField(CashPayment, on_delete=models.PROTECT, related_name="reversal")
    shift = models.ForeignKey(CashShift, on_delete=models.PROTECT, related_name="cash_refunds")
    entry = models.OneToOneField("finance.JournalEntry", on_delete=models.PROTECT, related_name="cash_payment_reversal")
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class FiscalArchiveHead(models.Model):
    egs_preparation = models.OneToOneField(EgsUnitPreparation, primary_key=True, on_delete=models.PROTECT, related_name="archive_head")
    counter = models.PositiveBigIntegerField(default=0)
    last_archive = models.OneToOneField("FiscalGenerationArchive", null=True, on_delete=models.PROTECT, related_name="current_head")
    canonical_sha256 = models.CharField(max_length=64, null=True)
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=
            Q(counter=0, last_archive__isnull=True, canonical_sha256__isnull=True) |
            Q(counter__gt=0, last_archive__isnull=False, canonical_sha256__regex=r"^[a-f0-9]{64}$", canonical_sha256__isnull=False),
            name="sales_archive_head_shape")]


class FiscalGenerationArchive(models.Model):
    """Future immutable completion receipt. Foundation SQL forbids INSERT."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    head = models.ForeignKey(FiscalArchiveHead, on_delete=models.PROTECT, related_name="archives")
    reservation = models.OneToOneField(FiscalGenerationReservation, on_delete=models.PROTECT, related_name="archive")
    candidate = models.OneToOneField(FiscalArtifactCandidate, on_delete=models.PROTECT, related_name="archive")
    recorded_claim = models.ForeignKey(FiscalGenerationClaim, on_delete=models.PROTECT)
    counter = models.PositiveBigIntegerField()
    previous_hash = models.CharField(max_length=88)
    xml = models.BinaryField()
    raw_sha256 = models.CharField(max_length=64)
    canonical_sha256 = models.CharField(max_length=64)
    unsigned_sha256 = models.CharField(max_length=64)
    financial_sha256 = models.CharField(max_length=64)
    context_sha256 = models.CharField(max_length=64)
    intent_sha256 = models.CharField(max_length=64)
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["head", "counter"], name="sales_archive_unit_counter")]

    @property
    def production_ready(self):
        return False


class SaleDelivery(models.Model):
    """Immutable delivery or full logistical correction; no financial posting."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sealed = models.BooleanField(default=False, editable=False)
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name='deliveries')
    reverses = models.OneToOneField('self', null=True, blank=True, on_delete=models.PROTECT, related_name='correction')
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class SaleDeliveryLine(models.Model):
    delivery = models.ForeignKey(SaleDelivery, on_delete=models.PROTECT, related_name='lines')
    position = models.PositiveSmallIntegerField()
    quantity = models.PositiveIntegerField()
    stock_event = models.OneToOneField('inventory.ReservationEvent', null=True, blank=True, on_delete=models.PROTECT, related_name='delivery_line')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['delivery','position'],name='sales_delivery_line_position'),
            models.CheckConstraint(condition=Q(position__gte=1,position__lte=40,quantity__gte=1,quantity__lte=1000000),name='sales_delivery_line_bounds')]


class SaleReturn(models.Model):
    """Local combined credit/stock/cash operation; not an issued fiscal credit note."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name='returns')
    delivery = models.ForeignKey(SaleDelivery, on_delete=models.PROTECT, related_name='returns')
    shift = models.ForeignKey(CashShift, on_delete=models.PROTECT, related_name='sale_returns')
    reverses = models.OneToOneField('self', null=True, on_delete=models.PROTECT, related_name='correction')
    sequence = models.PositiveIntegerField()
    day = models.DateField()
    net = models.DecimalField(max_digits=18, decimal_places=2)
    vat = models.DecimalField(max_digits=18, decimal_places=2)
    rounding = models.DecimalField(max_digits=18, decimal_places=2)
    credit = models.DecimalField(max_digits=18, decimal_places=2)
    sealed = models.BooleanField(default=False, editable=False)
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['invoice','sequence'],name='sales_return_sequence'),
            models.CheckConstraint(condition=Q(sequence__gte=1,net__gte=0,vat__gte=0,credit__gte=0)&Q(credit=F('net')+F('vat')+F('rounding')),name='sales_return_amounts')]


class SaleReturnLine(models.Model):
    document = models.ForeignKey(SaleReturn, on_delete=models.PROTECT, related_name='lines')
    delivery_line = models.ForeignKey(SaleDeliveryLine, on_delete=models.PROTECT, related_name='returns')
    quantity = models.PositiveIntegerField()
    net = models.DecimalField(max_digits=18, decimal_places=2)
    vat = models.DecimalField(max_digits=18, decimal_places=2)
    rounding = models.DecimalField(max_digits=18, decimal_places=2)
    credit = models.DecimalField(max_digits=18, decimal_places=2)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['document','delivery_line'],name='sales_return_source_line'),
            models.CheckConstraint(condition=Q(quantity__gte=1,quantity__lte=1000000,net__gte=0,vat__gte=0,credit__gte=0)&Q(credit=F('net')+F('vat')+F('rounding')),name='sales_return_line_amounts')]
