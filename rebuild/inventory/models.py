import uuid
from decimal import Decimal
from django.conf import settings
from django.db import models
from django.db.models import Q, F


class CostSetupRevision(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey("access.Branch", on_delete=models.PROTECT)
    version = models.PositiveIntegerField()
    method = models.CharField(max_length=20, default="moving_average")
    effective_on = models.DateField()
    state = models.CharField(max_length=12, choices=[("configured", "إعداد محفوظ"), ("blocked", "محظور")])
    period = models.ForeignKey("finance.AccountingPeriod", null=True, on_delete=models.PROTECT)
    inventory_asset = models.ForeignKey("finance.Account", null=True, on_delete=models.PROTECT, related_name="+")
    supplier_payable = models.ForeignKey("finance.Account", null=True, on_delete=models.PROTECT, related_name="+")
    cogs = models.ForeignKey("finance.Account", null=True, on_delete=models.PROTECT, related_name="+")
    opening_offset = models.ForeignKey("finance.Account", null=True, on_delete=models.PROTECT, related_name="+")
    rounding = models.ForeignKey("finance.Account", null=True, on_delete=models.PROTECT, related_name="+")
    input_vat = models.ForeignKey("finance.Account", null=True, on_delete=models.PROTECT, related_name="+")
    snapshot = models.JSONField()
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["branch", "version"], name="inventory_cost_setup_version"),
            models.CheckConstraint(condition=Q(version__gte=1, method="moving_average") & (
                Q(state="configured", period__isnull=False, inventory_asset__isnull=False,
                  supplier_payable__isnull=False, cogs__isnull=False, opening_offset__isnull=False, rounding__isnull=False) |
                Q(state="blocked", period__isnull=True, inventory_asset__isnull=True, supplier_payable__isnull=True,
                  cogs__isnull=True, opening_offset__isnull=True, rounding__isnull=True, input_vat__isnull=True)),
                name="inventory_cost_setup_state"),
        ]


class TransferAccountingRevision(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    version = models.PositiveIntegerField(unique=True)
    state = models.CharField(max_length=12, choices=[('configured', 'إعداد محفوظ'), ('blocked', 'محظور')])
    clearing = models.ForeignKey('finance.Account', null=True, on_delete=models.PROTECT, related_name='+')
    snapshot = models.JSONField()
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(version__gte=1) & (
            Q(state='configured', clearing__isnull=False) | Q(state='blocked', clearing__isnull=True)),
            name='inventory_transfer_setup_state')]


class StockBalance(models.Model):
    cost_admission = models.OneToOneField("CostEmptyAdmission", null=True, on_delete=models.PROTECT, related_name="created_balance")
    variant = models.ForeignKey("catalog.Variant", on_delete=models.PROTECT)
    branch = models.ForeignKey("access.Branch", on_delete=models.PROTECT)
    on_hand = models.BigIntegerField(default=0)
    reserved = models.BigIntegerField(default=0)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["variant", "branch"], name="inventory_balance_unique"), models.CheckConstraint(condition=Q(on_hand__gte=0, reserved__gte=0) & Q(reserved__lte=F("on_hand")), name="inventory_balance_nonnegative")]

    @property
    def available(self):
        return self.on_hand - self.reserved


class StockReceipt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey("access.Branch", on_delete=models.PROTECT)
    kind = models.CharField(max_length=16, choices=[("receipt", "إضافة مخزون"), ("reversal", "عكس إضافة")])
    reverses = models.OneToOneField("self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversal")
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reference = models.CharField(max_length=100, blank=True)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(kind="receipt", reverses__isnull=True) | Q(kind="reversal", reverses__isnull=False), name="inventory_receipt_kind_valid")]


class StockMovement(models.Model):
    trade_return = models.OneToOneField("wholesale.TradeReturn", null=True, on_delete=models.PROTECT, related_name="movement")
    purchase_return = models.OneToOneField("purchasing.PurchaseReturn", null=True, on_delete=models.PROTECT, related_name="movement")
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    receipt = models.ForeignKey(StockReceipt, null=True, on_delete=models.PROTECT, related_name="movements")
    reservation_event = models.OneToOneField("ReservationEvent", null=True, on_delete=models.PROTECT, related_name="movement")
    sale_return_line = models.OneToOneField("sales.SaleReturnLine", null=True, on_delete=models.PROTECT, related_name="movement")
    operation = models.ForeignKey("StockOperation", null=True, on_delete=models.PROTECT, related_name="movements")
    purchase_line = models.OneToOneField("purchasing.PurchaseInvoiceLine", null=True, on_delete=models.PROTECT, related_name="movement")
    branch = models.ForeignKey("access.Branch", on_delete=models.PROTECT)
    position = models.ForeignKey("StockPosition", null=True, on_delete=models.PROTECT)
    variant = models.ForeignKey("catalog.Variant", on_delete=models.PROTECT)
    delta = models.BigIntegerField()
    before = models.BigIntegerField()
    after = models.BigIntegerField()
    reserved_after = models.BigIntegerField()
    variant_snapshot = models.JSONField()

    class Meta:
        constraints = [models.CheckConstraint(condition=((((Q(receipt__isnull=False, reservation_event__isnull=True, operation__isnull=True, sale_return_line__isnull=True, purchase_line__isnull=True) | Q(receipt__isnull=True, reservation_event__isnull=False, operation__isnull=True, sale_return_line__isnull=True, purchase_line__isnull=True) | Q(receipt__isnull=True, reservation_event__isnull=True, operation__isnull=False, sale_return_line__isnull=True, purchase_line__isnull=True) | Q(receipt__isnull=True, reservation_event__isnull=True, operation__isnull=True, sale_return_line__isnull=False, purchase_line__isnull=True) | Q(receipt__isnull=True, reservation_event__isnull=True, operation__isnull=True, sale_return_line__isnull=True, purchase_line__isnull=False)) & Q(purchase_return__isnull=True)) | (Q(purchase_return__isnull=False,receipt__isnull=True,reservation_event__isnull=True,operation__isnull=True,sale_return_line__isnull=True,purchase_line__isnull=True))) & Q(trade_return__isnull=True)) | Q(trade_return__isnull=False,receipt__isnull=True,reservation_event__isnull=True,sale_return_line__isnull=True,operation__isnull=True,purchase_line__isnull=True,purchase_return__isnull=True), name="inventory_movement_one_source"), models.UniqueConstraint(fields=["operation", "branch", "variant"], name="inventory_operation_branch_variant"), models.UniqueConstraint(fields=["receipt", "variant"], name="inventory_document_variant_unique"), models.CheckConstraint(condition=~Q(delta=0) & Q(before__gte=0, after__gte=0, reserved_after__gte=0) & Q(after=F("before") + F("delta")) & Q(reserved_after__lte=F("after")), name="inventory_movement_consistent")]


class StockOperation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    count_request = models.OneToOneField('CountRequest', null=True, on_delete=models.PROTECT, related_name='stock_posting')
    kind = models.CharField(max_length=16, choices=[("transfer", "تحويل مخزون"), ("count", "جرد مخزون"), ("reversal", "عكس عملية مخزون")])
    source = models.ForeignKey("access.Branch", on_delete=models.PROTECT, related_name="stock_operations_from")
    destination = models.ForeignKey("access.Branch", null=True, on_delete=models.PROTECT, related_name="stock_operations_to")
    variant = models.ForeignKey("catalog.Variant", on_delete=models.PROTECT)
    position = models.ForeignKey("StockPosition", null=True, on_delete=models.PROTECT)
    quantity = models.BigIntegerField()
    reverses = models.OneToOneField("self", null=True, on_delete=models.PROTECT, related_name="reversal")
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reference = models.CharField(max_length=100, blank=True)
    reason = models.CharField(max_length=300)
    before_values = models.JSONField()
    after_values = models.JSONField()
    variant_snapshot = models.JSONField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gte=0) & (Q(destination__isnull=True) | ~Q(source=F("destination"))), name="inventory_operation_quantity_branches"),
            models.CheckConstraint(condition=Q(kind="transfer", quantity__gt=0, destination__isnull=False, reverses__isnull=True) | Q(kind="count", destination__isnull=True, reverses__isnull=True) | Q(kind="reversal", reverses__isnull=False), name="inventory_operation_kind_valid"),
        ]


class StockReservation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey("access.Branch", on_delete=models.PROTECT)
    variant = models.ForeignKey("catalog.Variant", on_delete=models.PROTECT)
    position = models.ForeignKey("StockPosition", null=True, on_delete=models.PROTECT)
    quantity = models.BigIntegerField()
    held = models.BigIntegerField()
    issued = models.BigIntegerField(default=0)
    released = models.BigIntegerField(default=0)
    cancelled = models.BooleanField(default=False)
    version = models.PositiveIntegerField(default=1)
    reference = models.CharField(max_length=100, blank=True)
    variant_snapshot = models.JSONField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(quantity__gt=0, held__gte=0, issued__gte=0, released__gte=0) & Q(quantity=F("held") + F("issued") + F("released")) & (Q(cancelled=False) | Q(held=0)), name="inventory_reservation_consistent")]


class ReservationEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reservation = models.ForeignKey(StockReservation, on_delete=models.PROTECT, related_name="events")
    kind = models.CharField(max_length=16, choices=[("reserve", "حجز"), ("issue", "صرف"), ("release", "تحرير"), ("cancel", "إلغاء المتبقي"), ("reverse_issue", "عكس صرف")])
    quantity = models.BigIntegerField()
    version = models.PositiveIntegerField()
    held_after = models.BigIntegerField()
    issued_after = models.BigIntegerField()
    released_after = models.BigIntegerField()
    reverses = models.OneToOneField("self", null=True, on_delete=models.PROTECT, related_name="reversal")
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["reservation", "version"], name="inventory_reservation_event_version"), models.CheckConstraint(condition=Q(quantity__gte=0, held_after__gte=0, issued_after__gte=0, released_after__gte=0) & (Q(kind="reverse_issue", reverses__isnull=False, quantity__gt=0) | Q(kind__in=["reserve", "issue", "release"], reverses__isnull=True, quantity__gt=0) | Q(kind="cancel", reverses__isnull=True)), name="inventory_reservation_event_valid")]


class StockLot(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    variant = models.ForeignKey("catalog.Variant", on_delete=models.PROTECT)
    code = models.CharField(max_length=80)
    expires_on = models.DateField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["variant", "code"], name="inventory_lot_identity_unique")]


class StockPosition(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    variant = models.ForeignKey("catalog.Variant", on_delete=models.PROTECT)
    branch = models.ForeignKey("access.Branch", on_delete=models.PROTECT)
    lot = models.ForeignKey(StockLot, null=True, on_delete=models.PROTECT)
    serial = models.CharField(max_length=80, null=True, unique=True)
    on_hand = models.BigIntegerField(default=0)
    reserved = models.BigIntegerField(default=0)
    version = models.PositiveIntegerField(default=1)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["lot", "branch"], condition=Q(lot__isnull=False), name="inventory_lot_branch_unique"),
            models.CheckConstraint(condition=Q(lot__isnull=False, serial__isnull=True) | Q(lot__isnull=True, serial__isnull=False), name="inventory_position_identity"),
            models.CheckConstraint(condition=Q(on_hand__gte=0, reserved__gte=0) & Q(reserved__lte=F("on_hand")) & (Q(serial__isnull=True) | Q(on_hand__lte=1)), name="inventory_position_quantities"),
        ]

    @property
    def available(self):
        return self.on_hand - self.reserved


class CostOpening(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey("access.Branch", on_delete=models.PROTECT)
    setup = models.ForeignKey(CostSetupRevision, on_delete=models.PROTECT)
    day = models.DateField()
    period = models.ForeignKey("finance.AccountingPeriod", on_delete=models.PROTECT)
    reverses = models.OneToOneField("self", null=True, on_delete=models.PROTECT, related_name="correction")
    total = models.DecimalField(max_digits=18, decimal_places=2)
    snapshot = models.JSONField()
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    sealed = models.BooleanField(default=False)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(total__gte=0) & (Q(reverses__isnull=True) | ~Q(reverses=F("id"))), name="inventory_opening_valid")]


class CostOpeningLine(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    opening = models.ForeignKey(CostOpening, on_delete=models.PROTECT, related_name="lines")
    variant = models.ForeignKey("catalog.Variant", on_delete=models.PROTECT)
    quantity = models.BigIntegerField()
    value = models.DecimalField(max_digits=18, decimal_places=2)
    zero_reason = models.CharField(max_length=300, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["opening", "variant"], name="inventory_opening_variant"), models.CheckConstraint(condition=Q(quantity__gt=0, value__gte=0) & (Q(value=0) & ~Q(zero_reason="") | Q(value__gt=0, zero_reason="")), name="inventory_opening_line_value")]


class CostEpoch(models.Model):
    """Opening-derived book. General valued cutover remains disabled."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    opening = models.OneToOneField(CostOpening, on_delete=models.PROTECT, related_name="cost_epoch")
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    sealed = models.BooleanField(default=False)


class CostBookSegment(models.Model):
    """Future linked history container; all database writes remain fenced."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    epoch = models.ForeignKey(CostEpoch, on_delete=models.PROTECT, related_name='book_segments')
    ordinal = models.PositiveBigIntegerField()
    predecessor = models.OneToOneField('self', null=True, blank=True, on_delete=models.PROTECT, related_name='successor')
    first_sequence = models.PositiveBigIntegerField()
    last_sequence = models.PositiveBigIntegerField(null=True, blank=True)
    closed = models.BooleanField(default=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['epoch', 'ordinal'], name='inventory_segment_epoch_ordinal'),
            models.CheckConstraint(condition=Q(ordinal__gt=0, first_sequence__gt=0), name='inventory_segment_positive'),
            models.CheckConstraint(condition=~Q(predecessor=F('id')), name='inventory_segment_no_self'),
            models.CheckConstraint(condition=Q(closed=False, last_sequence__isnull=True) |
                Q(closed=True, last_sequence__isnull=False, last_sequence__gte=F('first_sequence')),
                name='inventory_segment_range'),
        ]


class CostBookEventOrder(models.Model):
    """No historic order is inferred or assigned by this storage migration."""
    event = models.OneToOneField('CostValueEvent', primary_key=True, serialize=False, on_delete=models.PROTECT)
    epoch = models.ForeignKey(CostEpoch, on_delete=models.PROTECT, related_name='book_event_order')
    segment = models.ForeignKey(CostBookSegment, on_delete=models.PROTECT, related_name='ordered_events')
    sequence = models.PositiveBigIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['epoch', 'sequence'], name='inventory_event_order_epoch_seq'),
            models.CheckConstraint(condition=Q(sequence__gt=0), name='inventory_event_order_positive'),
        ]


class CostBookProgress(models.Model):
    """Closed storage only; populated metadata never establishes authority."""
    epoch = models.OneToOneField(CostEpoch, primary_key=True, serialize=False, on_delete=models.PROTECT, related_name='book_progress')
    last_order = models.OneToOneField(CostBookEventOrder, null=True, blank=True, on_delete=models.PROTECT, related_name='progress_head')
    last_closed_segment = models.OneToOneField(CostBookSegment, null=True, blank=True, on_delete=models.PROTECT, related_name='progress_head')
    verified_sequence = models.PositiveBigIntegerField(default=0)
    verified_events = models.PositiveBigIntegerField(default=0)
    verified_lines = models.PositiveBigIntegerField(default=0)
    revision = models.PositiveBigIntegerField(default=1)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(revision__gt=0), name='inventory_book_progress_revision'),
            models.CheckConstraint(condition=Q(verified_sequence=F('verified_events')), name='inventory_book_progress_count'),
            models.CheckConstraint(condition=Q(verified_sequence=0, verified_lines=0, last_order__isnull=True,
                last_closed_segment__isnull=True) | Q(verified_sequence__gt=0, last_order__isnull=False),
                name='inventory_book_progress_shape'),
        ]


class CostPool(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    epoch = models.ForeignKey(CostEpoch, on_delete=models.PROTECT, related_name="pools")
    opening_line = models.OneToOneField(CostOpeningLine, null=True, on_delete=models.PROTECT)
    empty_source = models.OneToOneField("CostEmptyAdmission", null=True, on_delete=models.PROTECT, related_name="pool")
    variant = models.ForeignKey("catalog.Variant", on_delete=models.PROTECT)
    balance = models.ForeignKey("StockBalance", on_delete=models.PROTECT)
    quantity = models.BigIntegerField()
    value = models.DecimalField(max_digits=18, decimal_places=2)
    version = models.PositiveIntegerField(default=1)
    balance_version = models.PositiveIntegerField()
    reserved = models.BigIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["epoch", "balance"], name="inventory_pool_epoch_balance"),
            models.UniqueConstraint(fields=["epoch", "variant"], name="inventory_pool_epoch_variant"),
            models.CheckConstraint(condition=Q(opening_line__isnull=False,empty_source__isnull=True)|Q(opening_line__isnull=True,empty_source__isnull=False), name="inventory_pool_one_source"),
            models.CheckConstraint(condition=Q(quantity__gte=0, value__gte=0, version__gte=1, balance_version__gte=1,
                reserved__gte=0, reserved__lte=F("quantity")) & (Q(quantity__gt=0) | Q(value=0)), name="inventory_pool_value_valid")]


class CostValueEvent(models.Model):
    trade_return = models.OneToOneField("wholesale.TradeReturn", null=True, on_delete=models.PROTECT, related_name="cost_event")
    purchase_return = models.OneToOneField("purchasing.PurchaseReturn", null=True, on_delete=models.PROTECT, related_name="cost_event")
    transfer = models.ForeignKey('CostTransfer', null=True, on_delete=models.PROTECT, related_name='events')
    transfer_side = models.CharField(max_length=11, null=True, choices=[('source','المصدر'),('destination','الوجهة')])
    cost_count = models.ForeignKey('CostCount', null=True, on_delete=models.PROTECT, related_name='events')
    purchase = models.OneToOneField('purchasing.PurchaseInvoice', null=True, on_delete=models.PROTECT, related_name='cost_event')
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    epoch = models.ForeignKey(CostEpoch, on_delete=models.PROTECT, related_name="events")
    source = models.OneToOneField(CostOpening, null=True, on_delete=models.PROTECT)
    delivery = models.OneToOneField("sales.SaleDelivery", null=True, on_delete=models.PROTECT, related_name="cost_event")
    sale_return = models.OneToOneField("sales.SaleReturn", null=True, on_delete=models.PROTECT, related_name="cost_event")
    return_snapshot = models.JSONField(null=True)
    empty_source = models.OneToOneField("CostEmptyAdmission", null=True, on_delete=models.PROTECT, related_name="value_event")
    reverses = models.OneToOneField("self", null=True, on_delete=models.PROTECT, related_name="correction")
    reservation_event = models.OneToOneField("ReservationEvent", null=True, on_delete=models.PROTECT, related_name="cost_event")
    order_event = models.ForeignKey("sales.OrderEvent", null=True, db_index=False, on_delete=models.PROTECT, related_name="cost_events")
    order_hold = models.ForeignKey("sales.OrderHold", null=True, on_delete=models.PROTECT, related_name="cost_events")
    reservation_snapshot = models.JSONField(null=True)
    delivery_snapshot = models.JSONField(null=True)
    operation_key = models.UUIDField(unique=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    sealed = models.BooleanField(default=False)

    class Meta:
        indexes = [models.Index(fields=["delivery"],condition=Q(delivery__isnull=False,sealed=False),name="inventory_pending_delivery"), models.Index(fields=["reservation_event"],condition=Q(reservation_event__isnull=False,sealed=False),name="inventory_pending_reservation")]
        constraints = [models.CheckConstraint(condition=((((((Q(source__isnull=False,empty_source__isnull=True,delivery__isnull=True,reservation_event__isnull=True,sale_return__isnull=True,purchase__isnull=True) | Q(source__isnull=True,empty_source__isnull=False,delivery__isnull=True,reservation_event__isnull=True,sale_return__isnull=True,purchase__isnull=True) | Q(source__isnull=True,empty_source__isnull=True,delivery__isnull=False,reservation_event__isnull=True,sale_return__isnull=True,purchase__isnull=True) | Q(source__isnull=True,empty_source__isnull=True,delivery__isnull=True,reservation_event__isnull=False,sale_return__isnull=True,purchase__isnull=True) | Q(source__isnull=True,empty_source__isnull=True,delivery__isnull=True,reservation_event__isnull=True,sale_return__isnull=False,purchase__isnull=True) | Q(source__isnull=True,empty_source__isnull=True,delivery__isnull=True,reservation_event__isnull=True,sale_return__isnull=True,purchase__isnull=False)) & Q(transfer__isnull=True, transfer_side__isnull=True, cost_count__isnull=True)) | (Q(source__isnull=True, empty_source__isnull=True, delivery__isnull=True, reservation_event__isnull=True, sale_return__isnull=True, purchase__isnull=True, transfer__isnull=False, cost_count__isnull=True) & Q(transfer_side__in=['source','destination'])) | (Q(source__isnull=True, empty_source__isnull=True, delivery__isnull=True, reservation_event__isnull=True, sale_return__isnull=True, purchase__isnull=True, transfer__isnull=True, transfer_side__isnull=True, cost_count__isnull=False))) & Q(purchase_return__isnull=True)) | (Q(purchase_return__isnull=False,purchase__isnull=True,source__isnull=True,empty_source__isnull=True,delivery__isnull=True,sale_return__isnull=True,reservation_event__isnull=True,transfer__isnull=True,transfer_side__isnull=True,cost_count__isnull=True))) & Q(trade_return__isnull=True)) | Q(trade_return__isnull=False,source__isnull=True,empty_source__isnull=True,delivery__isnull=True,reservation_event__isnull=True,sale_return__isnull=True,purchase__isnull=True,transfer__isnull=True,transfer_side__isnull=True,cost_count__isnull=True,purchase_return__isnull=True,order_event__isnull=True,order_hold__isnull=True,reservation_snapshot__isnull=True,delivery_snapshot__isnull=True,return_snapshot__isnull=True), name="inventory_value_event_one_source"), models.CheckConstraint(condition=Q(reservation_event__isnull=True,reservation_snapshot__isnull=True)|Q(reservation_event__isnull=False,reservation_snapshot__isnull=False),name="inventory_reservation_snapshot"), models.UniqueConstraint(fields=['transfer','transfer_side'],name='inventory_transfer_event_side'), models.CheckConstraint(condition=Q(order_event__isnull=True,order_hold__isnull=True)|Q(order_event__isnull=False,order_hold__isnull=False,reservation_event__isnull=False),name="inventory_reservation_owner"), models.UniqueConstraint(fields=["order_event","order_hold"],name="inventory_order_hold_source"), models.CheckConstraint(condition=Q(sale_return__isnull=True,return_snapshot__isnull=True)|Q(sale_return__isnull=False,return_snapshot__isnull=False),name="inventory_return_snapshot")]


class CostValueLine(models.Model):
    trade_return = models.OneToOneField("wholesale.TradeReturn", null=True, on_delete=models.PROTECT, related_name="value_line")
    purchase_return = models.OneToOneField("purchasing.PurchaseReturn", null=True, on_delete=models.PROTECT, related_name="value_line")
    transfer = models.ForeignKey('CostTransfer', null=True, on_delete=models.PROTECT, related_name='value_lines')
    cost_count = models.ForeignKey('CostCount', null=True, on_delete=models.PROTECT, related_name='value_lines')
    purchase = models.ForeignKey('purchasing.PurchaseInvoice', null=True, on_delete=models.PROTECT, related_name='cost_value_lines')
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(CostValueEvent, on_delete=models.PROTECT, related_name="lines")
    pool = models.ForeignKey(CostPool, on_delete=models.PROTECT, related_name="events")
    reservation_event = models.OneToOneField("ReservationEvent", null=True, on_delete=models.PROTECT, related_name="cost_line")
    source_line = models.OneToOneField(CostOpeningLine, null=True, on_delete=models.PROTECT)
    delivery = models.ForeignKey("sales.SaleDelivery", null=True, on_delete=models.PROTECT, related_name="cost_value_lines")
    sale_return = models.ForeignKey("sales.SaleReturn", null=True, on_delete=models.PROTECT, related_name="cost_value_lines")
    empty_source = models.ForeignKey("CostEmptyAdmission", null=True, on_delete=models.PROTECT)
    reverses = models.OneToOneField("self", null=True, on_delete=models.PROTECT, related_name="correction")
    before_quantity = models.BigIntegerField()
    after_quantity = models.BigIntegerField()
    before_value = models.DecimalField(max_digits=18, decimal_places=2)
    after_value = models.DecimalField(max_digits=18, decimal_places=2)
    before_version = models.PositiveIntegerField()
    after_version = models.PositiveIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["event", "pool"], name="inventory_value_event_pool"),
            models.CheckConstraint(condition=((((((Q(source_line__isnull=False,empty_source__isnull=True,delivery__isnull=True,reservation_event__isnull=True,sale_return__isnull=True,purchase__isnull=True) | Q(source_line__isnull=True,empty_source__isnull=False,delivery__isnull=True,reservation_event__isnull=True,sale_return__isnull=True,purchase__isnull=True) | Q(source_line__isnull=True,empty_source__isnull=True,delivery__isnull=False,reservation_event__isnull=True,sale_return__isnull=True,purchase__isnull=True) | Q(source_line__isnull=True,empty_source__isnull=True,delivery__isnull=True,reservation_event__isnull=False,sale_return__isnull=True,purchase__isnull=True) | Q(source_line__isnull=True,empty_source__isnull=True,delivery__isnull=True,reservation_event__isnull=True,sale_return__isnull=False,purchase__isnull=True) | Q(source_line__isnull=True,empty_source__isnull=True,delivery__isnull=True,reservation_event__isnull=True,sale_return__isnull=True,purchase__isnull=False)) & Q(transfer__isnull=True, cost_count__isnull=True)) | (Q(source_line__isnull=True, empty_source__isnull=True, delivery__isnull=True, reservation_event__isnull=True, sale_return__isnull=True, purchase__isnull=True, transfer__isnull=False, cost_count__isnull=True)) | (Q(source_line__isnull=True, empty_source__isnull=True, delivery__isnull=True, reservation_event__isnull=True, sale_return__isnull=True, purchase__isnull=True, transfer__isnull=True, cost_count__isnull=False))) & Q(purchase_return__isnull=True)) | (Q(purchase_return__isnull=False,purchase__isnull=True,source_line__isnull=True,empty_source__isnull=True,delivery__isnull=True,sale_return__isnull=True,reservation_event__isnull=True,transfer__isnull=True,cost_count__isnull=True))) & Q(trade_return__isnull=True)) | Q(trade_return__isnull=False,source_line__isnull=True,empty_source__isnull=True,delivery__isnull=True,reservation_event__isnull=True,sale_return__isnull=True,purchase__isnull=True,transfer__isnull=True,cost_count__isnull=True,purchase_return__isnull=True), name="inventory_value_line_one_source"),
            models.CheckConstraint(condition=Q(before_quantity__gte=0, after_quantity__gte=0,
                before_value__gte=0, after_value__gte=0, after_version=F("before_version")+1), name="inventory_value_line_valid")]


class CostEmptyAdmission(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    epoch = models.ForeignKey(CostEpoch, on_delete=models.PROTECT, related_name="empty_admissions")
    variant = models.ForeignKey("catalog.Variant", on_delete=models.PROTECT)
    snapshot = models.JSONField()
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    sealed = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["epoch","variant"], name="inventory_empty_epoch_variant")]


class CostDeliveryAllocation(models.Model):
    """Reserved immutable line-cost lineage; all writes gated pending full writer.

    Stock lines only: absent cost history is unknown, never an implied zero.
    Multiple sold lines may share one aggregate variant value transition.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    delivery_line = models.OneToOneField("sales.SaleDeliveryLine", on_delete=models.PROTECT, related_name="cost_allocation")
    value_line = models.ForeignKey(CostValueLine, on_delete=models.PROTECT, related_name="delivery_allocations")
    reverses = models.OneToOneField("self", null=True, on_delete=models.PROTECT, related_name="correction")
    quantity = models.BigIntegerField()
    value = models.DecimalField(max_digits=18, decimal_places=2)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(quantity__gte=1,quantity__lte=1000000,value__gte=0)
            & (Q(reverses__isnull=True)|~Q(reverses=F("id"))), name="inventory_delivery_allocation_valid")]


class CostReturnAllocation(models.Model):
    """Gated future saved-cost restoration lineage, never a posting capability."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    return_line = models.OneToOneField("sales.SaleReturnLine", on_delete=models.PROTECT, related_name="cost_allocation")
    original_allocation = models.ForeignKey(CostDeliveryAllocation, on_delete=models.PROTECT, related_name="return_allocations")
    value_line = models.ForeignKey(CostValueLine, on_delete=models.PROTECT, related_name="return_allocations")
    reverses = models.OneToOneField("self", null=True, on_delete=models.PROTECT, related_name="correction")
    quantity = models.BigIntegerField()
    value = models.DecimalField(max_digits=18, decimal_places=2)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(quantity__gte=1,quantity__lte=1000000,value__gte=0)
            & (Q(reverses__isnull=True)|~Q(reverses=F("id"))), name="inventory_return_allocation_valid")]


class CostTransfer(models.Model):
    """Immutable stock/value/journal pair completed by the native transfer protocol."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    stock_operation = models.OneToOneField(StockOperation, on_delete=models.PROTECT, related_name='cost_transfer')
    configuration = models.ForeignKey(TransferAccountingRevision, on_delete=models.PROTECT)
    source = models.ForeignKey('access.Branch', on_delete=models.PROTECT, related_name='cost_transfers_from')
    destination = models.ForeignKey('access.Branch', on_delete=models.PROTECT, related_name='cost_transfers_to')
    source_epoch = models.ForeignKey(CostEpoch, on_delete=models.PROTECT, related_name='outgoing_transfers')
    destination_epoch = models.ForeignKey(CostEpoch, on_delete=models.PROTECT, related_name='incoming_transfers')
    variant = models.ForeignKey('catalog.Variant', on_delete=models.PROTECT)
    quantity = models.BigIntegerField()
    total_cost = models.DecimalField(max_digits=18, decimal_places=2)
    day = models.DateField()
    period = models.ForeignKey('finance.AccountingPeriod', on_delete=models.PROTECT)
    reverses = models.OneToOneField('self', null=True, on_delete=models.PROTECT, related_name='correction')
    snapshot = models.JSONField()
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    sealed = models.BooleanField(default=False)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(quantity__gte=1, quantity__lte=1000000, total_cost__gte=0)
            & ~Q(source=F('destination')) & ~Q(source_epoch=F('destination_epoch'))
            & (Q(reverses__isnull=True) | ~Q(reverses=F('id'))), name='inventory_transfer_identity')]


class CostTransferLeg(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    transfer = models.ForeignKey(CostTransfer, on_delete=models.PROTECT, related_name='legs')
    side = models.CharField(max_length=11, choices=[('source', 'المصدر'), ('destination', 'الوجهة')])
    branch = models.ForeignKey('access.Branch', on_delete=models.PROTECT)
    movement = models.OneToOneField(StockMovement, on_delete=models.PROTECT, related_name='transfer_leg')
    event = models.OneToOneField(CostValueEvent, on_delete=models.PROTECT, related_name='transfer_leg')
    value_line = models.OneToOneField(CostValueLine, on_delete=models.PROTECT, related_name='transfer_leg')
    journal_entry = models.OneToOneField('finance.JournalEntry', null=True, on_delete=models.PROTECT, related_name='transfer_leg')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['transfer', 'side'], name='inventory_transfer_side'),
            models.UniqueConstraint(fields=['transfer', 'branch'], name='inventory_transfer_branch'),
            models.CheckConstraint(condition=Q(side__in=['source', 'destination']), name='inventory_transfer_leg_side')]


class CostCount(models.Model):
    """Immutable physical count valuation source linked to stock, cost event, and journal."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    stock_operation = models.OneToOneField(StockOperation, on_delete=models.PROTECT, related_name='cost_count')
    branch = models.ForeignKey('access.Branch', on_delete=models.PROTECT, related_name='cost_counts')
    epoch = models.ForeignKey(CostEpoch, on_delete=models.PROTECT, related_name='cost_counts')
    variant = models.ForeignKey('catalog.Variant', on_delete=models.PROTECT)
    position = models.ForeignKey(StockPosition, null=True, on_delete=models.PROTECT, related_name='cost_counts')
    kind = models.CharField(max_length=12, choices=[('loss', 'عجز'), ('gain', 'زيادة'), ('unchanged', 'مطابق')])
    counted_quantity = models.BigIntegerField()
    quantity_delta = models.BigIntegerField()
    value_delta = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal('0.00'))
    gain_reason = models.CharField(max_length=300, blank=True)
    variance_account = models.ForeignKey('finance.Account', null=True, on_delete=models.PROTECT, related_name='+')
    day = models.DateField()
    period = models.ForeignKey('finance.AccountingPeriod', on_delete=models.PROTECT)
    reverses = models.OneToOneField('self', null=True, on_delete=models.PROTECT, related_name='correction')
    snapshot = models.JSONField()
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    sealed = models.BooleanField(default=False)
    request = models.OneToOneField('CountRequest', null=True, on_delete=models.PROTECT, related_name='posting')

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(counted_quantity__gte=0, counted_quantity__lte=1000000, value_delta__gte=0) & (
                    Q(kind='loss', quantity_delta__lt=0, variance_account__isnull=False) |
                    Q(kind='gain', quantity_delta__gt=0, variance_account__isnull=False) |
                    Q(kind='unchanged', quantity_delta=0, value_delta=0, variance_account__isnull=True)
                ) & (Q(reverses__isnull=True) | ~Q(reverses=F('id'))),
                name='inventory_count_identity'
            )
        ]


class CountRequest(models.Model):
    """Immutable reviewed count intent; its posting records the independent approver.

    Old CostCount rows keep a null request. New rows require one in PostgreSQL.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey('access.Branch', on_delete=models.PROTECT)
    intent = models.JSONField()
    review_snapshot = models.JSONField()
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
