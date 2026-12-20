"""Atomic typed admission of verified zero stock into the shared cost book."""
import hashlib
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import transaction
from access.authorization import current_company,require
from access.services import lock_access,audit
from finance.setup_services import _text
from .cost_setup import _branch
from .cost_book import _uuid
from .empty_coverage import review_empty_coverage,_canonical
from .models import CostEmptyAdmission,CostPool,StockBalance
from .value_events import _record_empty


@transaction.atomic
def admit_empty_coverage(actor_id,*,branch_id,epoch_id,variant_id,snapshot,operation_key,reason):
    lock_access();require(actor_id,'catalog.read');branch=_branch(actor_id,branch_id,writing=True)
    epoch,variant,key=_uuid(epoch_id),_uuid(variant_id),_uuid(operation_key)
    reason=_text(reason,300)
    if type(snapshot) is not dict:raise ValidationError('يلزم تقديم لقطة مراجعة التغطية الفارغة.')
    digest=hashlib.sha256(_canonical(dict(company=str(current_company().pk),actor=str(actor_id),branch=str(branch.pk),
        epoch=str(epoch),variant=str(variant),snapshot=snapshot,reason=reason)).encode()).hexdigest()
    previous=CostEmptyAdmission.objects.filter(operation_key=key).first()
    if previous:
        if previous.payload_digest!=digest:raise ValidationError('مفتاح الطلب مستخدم بمحتوى مختلف.')
        return previous
    reviewed=review_empty_coverage(actor_id,branch_id=branch.pk,epoch_id=epoch,variant_id=variant,expected_snapshot=snapshot)
    source=CostEmptyAdmission.objects.create(epoch_id=epoch,variant_id=variant,snapshot=reviewed['snapshot'],
        operation_key=key,payload_digest=digest,reason=reason,created_by_id=actor_id)
    balance=StockBalance.objects.select_for_update().filter(branch=branch,variant_id=variant).first()
    if balance is None:
        balance=StockBalance.objects.create(branch=branch,variant_id=variant,cost_admission=source)
    pool=CostPool.objects.create(epoch_id=epoch,variant_id=variant,empty_source=source,balance=balance,
        quantity=0,value=Decimal(0),reserved=0,balance_version=balance.version)
    audit(actor_id,'inventory.empty_coverage.admitted',source.pk)
    _record_empty(source,pool);source.refresh_from_db()
    return source
