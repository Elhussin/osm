import uuid
from django.conf import settings
from django.db import models
from django.db.models import Q


class SupplierPaymentSourceRevision(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    branch=models.ForeignKey('access.Branch',on_delete=models.PROTECT)
    source_kind=models.CharField(max_length=8,choices=[('bank','بنك'),('treasury','خزينة مستقلة')])
    version=models.PositiveIntegerField()
    state=models.CharField(max_length=10,choices=[('configured','محفوظ'),('blocked','محظور')])
    account=models.ForeignKey('finance.Account',null=True,on_delete=models.PROTECT)
    snapshot=models.JSONField()
    operation_key=models.UUIDField(unique=True)
    payload_digest=models.CharField(max_length=64)
    reason=models.CharField(max_length=300)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    created_at=models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.UniqueConstraint(fields=['branch','source_kind','version'],name='supplier_source_version'),
            models.CheckConstraint(condition=Q(version__gte=1,source_kind__in=['bank','treasury']) & (
                Q(state='configured',account__isnull=False)|Q(state='blocked',account__isnull=True)),name='supplier_source_state')]


class SupplierPayment(models.Model):
    purpose=models.CharField(max_length=7,choices=[('payment','سداد مورد'),('refund','استرداد من المورد')],default='payment')
    credit_before=models.DecimalField(max_digits=18,decimal_places=2,null=True)
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    invoice=models.ForeignKey('PurchaseInvoice',on_delete=models.PROTECT,related_name='supplier_payments')
    branch=models.ForeignKey('access.Branch',on_delete=models.PROTECT)
    source=models.ForeignKey(SupplierPaymentSourceRevision,on_delete=models.PROTECT,related_name='payments')
    source_account=models.ForeignKey('finance.Account',on_delete=models.PROTECT,related_name='+')
    payable_account=models.ForeignKey('finance.Account',on_delete=models.PROTECT,related_name='+')
    period=models.ForeignKey('finance.AccountingPeriod',on_delete=models.PROTECT)
    entry_date=models.DateField()
    amount=models.DecimalField(max_digits=18,decimal_places=2)
    funds_before=models.DecimalField(max_digits=38,decimal_places=2)
    outstanding_before=models.DecimalField(max_digits=18,decimal_places=2)
    reference=models.CharField(max_length=100)
    normalized_reference=models.CharField(max_length=100)
    reason=models.CharField(max_length=300)
    snapshot=models.JSONField()
    operation_key=models.UUIDField(unique=True)
    payload_digest=models.CharField(max_length=64)
    transaction_id=models.CharField(max_length=20,default='',editable=False)
    reverses=models.OneToOneField('self',null=True,on_delete=models.PROTECT,related_name='reversal')
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    created_at=models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.CheckConstraint(condition=Q(purpose='payment') | Q(purpose='refund',credit_before__isnull=False),name='supplier_settlement_purpose'),
            models.CheckConstraint(condition=Q(credit_before__isnull=True)|Q(credit_before__gte=0),name='supplier_settlement_credit'),
            models.CheckConstraint(condition=Q(amount__gt=0,outstanding_before__gte=0)
            & ~Q(source_account=models.F('payable_account'))
            & (Q(reverses__isnull=True)|~Q(reverses=models.F('id'))),name='supplier_payment_valid'),
            models.UniqueConstraint(fields=['source_account','normalized_reference'],condition=Q(reverses__isnull=True),
                                    name='supplier_payment_reference_unique')]


class PurchaseReturn(models.Model):
    """One original receipt line per immutable return/correction voucher."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice = models.ForeignKey('PurchaseInvoice', on_delete=models.PROTECT, related_name='purchase_returns')
    original_line = models.ForeignKey('PurchaseInvoiceLine', on_delete=models.PROTECT, related_name='returns')
    branch = models.ForeignKey('access.Branch', on_delete=models.PROTECT)
    period = models.ForeignKey('finance.AccountingPeriod', on_delete=models.PROTECT)
    entry_date = models.DateField()
    quantity = models.BigIntegerField()
    returned_quantity_before = models.BigIntegerField()
    subtotal = models.DecimalField(max_digits=18, decimal_places=2)
    tax_amount = models.DecimalField(max_digits=18, decimal_places=2)
    total = models.DecimalField(max_digits=18, decimal_places=2)
    acquisition = models.DecimalField(max_digits=18, decimal_places=2)
    recoverable_vat = models.DecimalField(max_digits=18, decimal_places=2)
    paid_before = models.DecimalField(max_digits=18, decimal_places=2)
    returned_before = models.DecimalField(max_digits=18, decimal_places=2)
    reference = models.CharField(max_length=100)
    normalized_reference = models.CharField(max_length=100)
    reason = models.CharField(max_length=300)
    snapshot = models.JSONField()
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    transaction_id = models.CharField(max_length=20, default='', editable=False)
    reverses = models.OneToOneField('self', null=True, on_delete=models.PROTECT, related_name='reversal')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gte=1, returned_quantity_before__gte=0,
                subtotal__gte=0, tax_amount__gte=0, total__gte=0, acquisition__gte=0,
                recoverable_vat__gte=0, paid_before__gte=0, returned_before__gte=0)
                & Q(total=models.F('subtotal')+models.F('tax_amount'))
                & Q(total=models.F('acquisition')+models.F('recoverable_vat'))
                & (Q(reverses__isnull=True) | ~Q(reverses=models.F('id'))), name='purchase_return_valid'),
            models.UniqueConstraint(fields=['invoice', 'normalized_reference'], condition=Q(reverses__isnull=True),
                name='purchase_return_reference_unique'),
        ]


class PurchaseDraft(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    branch=models.ForeignKey('access.Branch',on_delete=models.PROTECT)
    supplier=models.ForeignKey('suppliers.Supplier',on_delete=models.PROTECT)
    version=models.PositiveIntegerField(default=1)
    state=models.CharField(max_length=10,default='draft')
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    created_at=models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.CheckConstraint(condition=Q(version__gte=1,state__in=['draft','cancelled']),name='purchase_draft_state')]


class PurchaseRevision(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    draft=models.ForeignKey(PurchaseDraft,on_delete=models.PROTECT,related_name='revisions')
    version=models.PositiveIntegerField()
    state=models.CharField(max_length=10)
    data=models.JSONField()
    operation_key=models.UUIDField(unique=True)
    payload_digest=models.CharField(max_length=64)
    reason=models.CharField(max_length=300)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    created_at=models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.UniqueConstraint(fields=['draft','version'],name='purchase_revision_version'),
            models.CheckConstraint(condition=Q(version__gte=1,state__in=['draft','cancelled']),name='purchase_revision_state')]


class PurchaseInvoice(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    draft = models.ForeignKey(PurchaseDraft, on_delete=models.PROTECT, related_name='invoices')
    revision = models.ForeignKey(PurchaseRevision, on_delete=models.PROTECT, related_name='invoices')
    branch = models.ForeignKey('access.Branch', on_delete=models.PROTECT, related_name='purchase_invoices')
    supplier = models.ForeignKey('suppliers.Supplier', on_delete=models.PROTECT, related_name='purchase_invoices')
    period = models.ForeignKey('finance.AccountingPeriod', on_delete=models.PROTECT, related_name='purchase_invoices')
    reference = models.CharField(max_length=100)
    normalized_reference = models.CharField(max_length=100)
    invoice_date = models.DateField()
    due_date = models.DateField()
    subtotal = models.DecimalField(max_digits=18, decimal_places=2)
    tax_total = models.DecimalField(max_digits=18, decimal_places=2)
    total = models.DecimalField(max_digits=18, decimal_places=2)
    acquisition_total = models.DecimalField(max_digits=18, decimal_places=2)
    recoverable_vat = models.DecimalField(max_digits=18, decimal_places=2)
    currency = models.CharField(max_length=3, default='SAR')
    reverses = models.OneToOneField('self', null=True, blank=True, on_delete=models.PROTECT, related_name='reversal')
    operation_key = models.UUIDField(unique=True)
    payload_digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    data = models.JSONField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['supplier', 'normalized_reference'],
                condition=Q(reverses__isnull=True),
                name='purchase_supplier_reference_unique',
            ),
            models.UniqueConstraint(
                fields=['draft'],
                condition=Q(reverses__isnull=True),
                name='purchase_draft_single_posting',
            ),
            models.CheckConstraint(
                condition=Q(
                    total__gte=0,
                    acquisition_total__gte=0,
                    recoverable_vat__gte=0,
                    tax_total__gte=0,
                    subtotal__gte=0,
                    currency='SAR',
                    invoice_date__lte=models.F('due_date'),
                )
                & (Q(reverses__isnull=True) | ~Q(reverses=models.F('id'))),
                name='purchase_invoice_valid',
            ),
        ]


class PurchasePostingClaim(models.Model):
    """Native transaction provenance only, never a financial permission by itself."""
    invoice = models.OneToOneField(PurchaseInvoice, primary_key=True, serialize=False,
                                  on_delete=models.PROTECT, related_name='posting_claim')
    transaction_id = models.CharField(max_length=20)
    created_at = models.DateTimeField(auto_now_add=True)


class PurchaseInvoiceLine(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice = models.ForeignKey(PurchaseInvoice, on_delete=models.PROTECT, related_name='lines')
    line_number = models.PositiveSmallIntegerField()
    variant = models.ForeignKey('catalog.Variant', on_delete=models.PROTECT)
    quantity = models.BigIntegerField()
    unit = models.CharField(max_length=20)
    unit_cost = models.DecimalField(max_digits=18, decimal_places=6)
    discount = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    vat_basis = models.CharField(max_length=11, choices=[('cost', 'تكلفة'), ('recoverable', 'مسترد')])
    subtotal = models.DecimalField(max_digits=18, decimal_places=2)
    tax_amount = models.DecimalField(max_digits=18, decimal_places=2)
    payable = models.DecimalField(max_digits=18, decimal_places=2)
    acquisition = models.DecimalField(max_digits=18, decimal_places=2)
    recoverable_vat = models.DecimalField(max_digits=18, decimal_places=2)
    lot = models.ForeignKey('inventory.StockLot', null=True, blank=True, on_delete=models.PROTECT)
    position = models.ForeignKey('inventory.StockPosition', null=True, blank=True, on_delete=models.PROTECT)
    lot_code = models.CharField(max_length=80, blank=True)
    expires_on = models.DateField(null=True, blank=True)
    serial = models.CharField(max_length=80, blank=True)
    variant_snapshot = models.JSONField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['invoice', 'line_number'], name='purchase_line_number_unique'),
            models.CheckConstraint(
                condition=Q(
                    quantity__gte=1,
                    unit_cost__gte=0,
                    discount__gte=0,
                    subtotal__gte=0,
                    tax_amount__gte=0,
                    payable__gte=0,
                    acquisition__gte=0,
                    recoverable_vat__gte=0,
                    vat_basis__in=['cost', 'recoverable'],
                ),
                name='purchase_line_valid',
            ),
        ]
