import uuid
from django.conf import settings
from django.db import models
from django.db.models import Q

class Supplier(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    code=models.CharField(max_length=30,unique=True)
    data=models.JSONField()
    version=models.PositiveIntegerField(default=1)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.CheckConstraint(condition=Q(version__gte=1),name='supplier_positive_version')]

class SupplierRevision(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    supplier=models.ForeignKey(Supplier,on_delete=models.PROTECT,related_name='revisions')
    version=models.PositiveIntegerField()
    snapshot=models.JSONField()
    operation_key=models.UUIDField(unique=True)
    payload_digest=models.CharField(max_length=64)
    reason=models.CharField(max_length=300)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['supplier','version'],name='supplier_revision_version'),
                     models.CheckConstraint(condition=Q(version__gte=1),name='supplier_revision_positive')]
