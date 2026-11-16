import uuid
from django.conf import settings
from django.db import models
from django.db.models import Q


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
