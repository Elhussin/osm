import uuid
from django.conf import settings
from django.db import models
from django.db.models import Q


class TradeCustomer(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    code=models.CharField(max_length=30,unique=True)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    created_at=models.DateTimeField(auto_now_add=True)


class CustomerRevision(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    customer=models.ForeignKey(TradeCustomer,on_delete=models.PROTECT,related_name='revisions')
    version=models.PositiveIntegerField()
    data=models.JSONField()
    branch_ids=models.JSONField()
    credit_enabled=models.BooleanField(default=False)
    credit_limit=models.DecimalField(max_digits=18,decimal_places=2)
    payment_days=models.PositiveSmallIntegerField()
    operation_key=models.UUIDField(unique=True)
    payload_digest=models.CharField(max_length=64)
    reason=models.CharField(max_length=300)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    created_at=models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.UniqueConstraint(fields=['customer','version'],name='trade_customer_version'),
            models.CheckConstraint(condition=Q(version__gte=1)&(
                Q(credit_enabled=False,credit_limit=0,payment_days=0)|
                Q(credit_enabled=True,credit_limit__gt=0,payment_days__gte=1,payment_days__lte=3650)),name='trade_customer_terms')]


class TradeOrder(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    branch=models.ForeignKey('access.Branch',on_delete=models.PROTECT)
    customer=models.ForeignKey(TradeCustomer,on_delete=models.PROTECT)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    created_at=models.DateTimeField(auto_now_add=True)


class TradeOrderRevision(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    order=models.ForeignKey(TradeOrder,on_delete=models.PROTECT,related_name='revisions')
    version=models.PositiveIntegerField()
    state=models.CharField(max_length=10,choices=[('draft','مسودة'),('cancelled','ملغى')])
    customer_revision=models.ForeignKey(CustomerRevision,on_delete=models.PROTECT)
    fiscal_profile=models.ForeignKey('finance.FiscalProfileRevision',on_delete=models.PROTECT)
    snapshot=models.JSONField()
    payable=models.DecimalField(max_digits=18,decimal_places=2)
    operation_key=models.UUIDField(unique=True)
    payload_digest=models.CharField(max_length=64)
    reason=models.CharField(max_length=300)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    created_at=models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.UniqueConstraint(fields=['order','version'],name='trade_order_version'),
            models.CheckConstraint(condition=Q(version__gte=1,payable__gte=0,state__in=['draft','cancelled']),name='trade_order_draft_shape')]


class CreditCommitment(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    order=models.OneToOneField(TradeOrder,on_delete=models.PROTECT,related_name='credit_commitment')
    revision=models.OneToOneField(TradeOrderRevision,on_delete=models.PROTECT)
    customer_revision=models.ForeignKey(CustomerRevision,on_delete=models.PROTECT)
    amount=models.DecimalField(max_digits=18,decimal_places=2)
    operation_key=models.UUIDField(unique=True)
    payload_digest=models.CharField(max_length=64)
    reason=models.CharField(max_length=300)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    created_at=models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.CheckConstraint(condition=Q(amount__gt=0),name='trade_credit_amount_positive')]


class CreditRelease(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    commitment=models.OneToOneField(CreditCommitment,on_delete=models.PROTECT,related_name='release')
    operation_key=models.UUIDField(unique=True)
    payload_digest=models.CharField(max_length=64)
    reason=models.CharField(max_length=300)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    created_at=models.DateTimeField(auto_now_add=True)


class TradeInvoice(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    commitment=models.ForeignKey(CreditCommitment,on_delete=models.PROTECT,related_name='invoices')
    branch=models.ForeignKey('access.Branch',on_delete=models.PROTECT)
    reverses=models.OneToOneField('self',null=True,on_delete=models.PROTECT,related_name='correction')
    mapping=models.ForeignKey('sales.PostingProfileRevision',on_delete=models.PROTECT)
    issued_on=models.DateField()
    due_on=models.DateField()
    net=models.DecimalField(max_digits=18,decimal_places=2)
    vat=models.DecimalField(max_digits=18,decimal_places=2)
    rounding=models.DecimalField(max_digits=18,decimal_places=2)
    payable=models.DecimalField(max_digits=18,decimal_places=2)
    snapshot=models.JSONField()
    operation_key=models.UUIDField(unique=True)
    payload_digest=models.CharField(max_length=64)
    reason=models.CharField(max_length=300)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    created_at=models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.UniqueConstraint(fields=['commitment'],condition=Q(reverses__isnull=True),name='trade_invoice_forward_unique'),
            models.CheckConstraint(condition=Q(net__gte=0,vat__gte=0,payable__gt=0,rounding__gte='-0.01',rounding__lte='0.01') &
                Q(payable=models.F('net')+models.F('vat')+models.F('rounding')) & (Q(reverses__isnull=False)|Q(due_on__gte=models.F('issued_on'))),name='trade_invoice_totals')]


class TradeDelivery(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    invoice=models.ForeignKey(TradeInvoice,on_delete=models.PROTECT,related_name='deliveries')
    branch=models.ForeignKey('access.Branch',on_delete=models.PROTECT)
    line_position=models.PositiveIntegerField()
    variant=models.ForeignKey('catalog.Variant',on_delete=models.PROTECT)
    position=models.ForeignKey('inventory.StockPosition',null=True,on_delete=models.PROTECT)
    stock_event=models.OneToOneField('inventory.ReservationEvent',on_delete=models.PROTECT,related_name='trade_delivery')
    quantity=models.PositiveIntegerField()
    total_cost=models.DecimalField(max_digits=18,decimal_places=2)
    snapshot=models.JSONField()
    delivered_on=models.DateField()
    reverses=models.OneToOneField('self',null=True,on_delete=models.PROTECT,related_name='correction')
    operation_key=models.UUIDField(unique=True)
    payload_digest=models.CharField(max_length=64)
    reason=models.CharField(max_length=300)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.CheckConstraint(condition=Q(quantity__gte=1,quantity__lte=1000000,line_position__gte=1,line_position__lte=40,total_cost__gte=0),name='trade_delivery_shape')]


class TradeReturn(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    delivery=models.ForeignKey(TradeDelivery,on_delete=models.PROTECT,related_name='returns')
    invoice=models.ForeignKey(TradeInvoice,on_delete=models.PROTECT,related_name='returns')
    branch=models.ForeignKey('access.Branch',on_delete=models.PROTECT)
    period=models.ForeignKey('finance.AccountingPeriod',on_delete=models.PROTECT)
    entry_date=models.DateField()
    quantity=models.PositiveIntegerField()
    line_before=models.PositiveIntegerField(default=0)
    delivery_before=models.PositiveIntegerField(default=0)
    net=models.DecimalField(max_digits=18,decimal_places=2,default=0)
    vat=models.DecimalField(max_digits=18,decimal_places=2,default=0)
    rounding=models.DecimalField(max_digits=18,decimal_places=2,default=0)
    credit=models.DecimalField(max_digits=18,decimal_places=2,default=0)
    cost=models.DecimalField(max_digits=18,decimal_places=2,default=0)
    snapshot=models.JSONField(default=dict)
    transaction_id=models.CharField(max_length=20,default='',editable=False)
    reverses=models.OneToOneField('self',null=True,on_delete=models.PROTECT,related_name='correction')
    operation_key=models.UUIDField(unique=True)
    payload_digest=models.CharField(max_length=64)
    reason=models.CharField(max_length=300)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.CheckConstraint(condition=Q(quantity__gte=1,quantity__lte=1000000,net__gte=0,vat__gte=0,credit__gte=0,cost__gte=0)&Q(credit=models.F('net')+models.F('vat')+models.F('rounding')),name='trade_return_shape')]


class TradeCollection(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    invoice=models.ForeignKey(TradeInvoice,on_delete=models.PROTECT,related_name='collections')
    branch=models.ForeignKey('access.Branch',on_delete=models.PROTECT)
    source=models.ForeignKey('purchasing.SupplierPaymentSourceRevision',on_delete=models.PROTECT)
    source_kind=models.CharField(max_length=8,choices=[('bank','بنك'),('treasury','خزينة مستقلة')])
    bank_account=models.ForeignKey('finance.Account',on_delete=models.PROTECT,related_name='+')
    receivable_account=models.ForeignKey('finance.Account',on_delete=models.PROTECT,related_name='+')
    reverses=models.OneToOneField('self',null=True,on_delete=models.PROTECT,related_name='correction')
    collected_on=models.DateField()
    amount=models.DecimalField(max_digits=18,decimal_places=2)
    outstanding_before=models.DecimalField(max_digits=18,decimal_places=2)
    reference=models.CharField(max_length=100)
    normalized_reference=models.CharField(max_length=100)
    snapshot=models.JSONField()
    operation_key=models.UUIDField(unique=True)
    payload_digest=models.CharField(max_length=64)
    reason=models.CharField(max_length=300)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    created_at=models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.CheckConstraint(condition=Q(amount__gt=0,outstanding_before__gte=0,source_kind__in=['bank','treasury']) & ~Q(bank_account=models.F('receivable_account')),name='trade_collection_shape'),
            models.UniqueConstraint(fields=['branch','source_kind','normalized_reference'],condition=Q(reverses__isnull=True),name='trade_collection_reference')]


class TradeRefund(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    invoice=models.ForeignKey(TradeInvoice,on_delete=models.PROTECT,related_name='refunds')
    branch=models.ForeignKey('access.Branch',on_delete=models.PROTECT)
    source=models.ForeignKey('purchasing.SupplierPaymentSourceRevision',on_delete=models.PROTECT)
    source_kind=models.CharField(max_length=8,choices=[('bank','بنك'),('treasury','خزينة مستقلة')])
    bank_account=models.ForeignKey('finance.Account',on_delete=models.PROTECT,related_name='+')
    receivable_account=models.ForeignKey('finance.Account',on_delete=models.PROTECT,related_name='+')
    reverses=models.OneToOneField('self',null=True,on_delete=models.PROTECT,related_name='correction')
    refunded_on=models.DateField()
    amount=models.DecimalField(max_digits=18,decimal_places=2)
    credit_before=models.DecimalField(max_digits=18,decimal_places=2)
    funds_before=models.DecimalField(max_digits=38,decimal_places=2)
    reference=models.CharField(max_length=100)
    normalized_reference=models.CharField(max_length=100)
    snapshot=models.JSONField()
    operation_key=models.UUIDField(unique=True)
    payload_digest=models.CharField(max_length=64)
    reason=models.CharField(max_length=300)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    created_at=models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.CheckConstraint(condition=Q(amount__gt=0,credit_before__gte=0,source_kind__in=['bank','treasury']) & ~Q(bank_account=models.F('receivable_account')),name='trade_refund_shape'),
            models.UniqueConstraint(fields=['branch','source_kind','normalized_reference'],condition=Q(reverses__isnull=True),name='trade_refund_reference')]
