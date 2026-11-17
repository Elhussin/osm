"""Current empty-variant coverage review only; never creates a pool or source."""
import hashlib
import json
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from access.authorization import current_company, require
from access.services import lock_access
from catalog.models import Variant
from .cost_setup import _branch
from .cost_book import _uuid, epoch_detail
from .models import CostEpoch, CostPool, StockBalance, StockPosition
from .opening_review import MAX_POSITIONS
from .tracking import check_stockable, snapshot as variant_snapshot, PLAIN_KINDS


def _canonical(value):
    try:
        result = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',',':'), allow_nan=False)
        if len(result.encode()) > 1048576: raise ValueError
        return result
    except (TypeError, ValueError, RecursionError):
        raise ValidationError('لقطة مراجعة التغطية الفارغة غير صالحة أو تتجاوز الحد.') from None


@transaction.atomic
def review_empty_coverage(actor_id, *, branch_id, epoch_id, variant_id, expected_snapshot=None):
    lock_access()
    require(actor_id, 'catalog.read')
    branch = _branch(actor_id, branch_id, writing=True)
    epoch_key, variant_key = _uuid(epoch_id), _uuid(variant_id)
    epoch = CostEpoch.objects.filter(pk=epoch_key, opening__branch=branch, sealed=True,
        opening__reverses__isnull=True, opening__correction__isnull=True).first()
    if epoch is None: raise PermissionDenied
    book = epoch_detail(actor_id, branch_id=branch.pk, epoch_id=epoch.pk)
    if not all(book[key] for key in ('source_match','pool_match','ledger_match')):
        raise ValidationError('يلزم تطابق دفتر القيمة ومصدره وقيوده قبل مراجعة تغطية جديدة.')
    try:
        variant = Variant.objects.select_related('product').only('id','product_id','sku','unit','specifications',
            'version','active','product__name','product__kind','product__version','product__active').get(pk=variant_key)
    except Variant.DoesNotExist: raise PermissionDenied from None
    check_stockable(variant)
    if CostPool.objects.filter(epoch=epoch, opening_line__variant_id=variant.pk).exists():
        raise ValidationError('للصنف تغطية محفوظة بالفعل؛ لا ينشأ له رصيد فارغ بديل.')
    balance = StockBalance.objects.filter(branch=branch, variant=variant).first()
    if balance and (balance.on_hand != 0 or balance.reserved != 0 or balance.version < 1):
        raise ValidationError('التغطية الفارغة تتطلب كمية وحجزًا صفريين؛ الرصيد الموجب يحتاج مصدر تكلفة صريحًا.')
    positions = list(StockPosition.objects.filter(branch=branch, variant=variant).select_related('lot').order_by('id')[:MAX_POSITIONS+1])
    if len(positions) > MAX_POSITIONS:
        raise ValidationError('تجاوز عدد هويات التتبع حد المراجعة.')
    if any(p.on_hand != 0 or p.reserved != 0 or p.version < 1 for p in positions):
        raise ValidationError('هويات التتبع تحمل كمية أو حجزًا؛ لا يصح إثبات رصيد فارغ.')
    if variant.product.kind in PLAIN_KINDS and positions:
        raise ValidationError('هوية تتبع غير مناسبة لصنف غير متتبع.')
    for position in positions:
        if variant.product.kind=='contact_lens':
            valid = position.lot_id is not None and position.lot.variant_id==variant.pk and position.serial is None
        else:
            valid = position.lot_id is None and bool(position.serial)
        if not valid: raise ValidationError('هوية التتبع لا تطابق الصنف؛ أصلح المطابقة أولًا.')
    physical = [dict(id=str(p.pk),version=p.version,on_hand=p.on_hand,reserved=p.reserved,
        lot_id=str(p.lot_id) if p.lot_id else None,serial=p.serial,
        expires_on=p.lot.expires_on.isoformat() if p.lot_id else None) for p in positions]
    snapshot = dict(company_id=str(current_company().pk),actor_id=str(actor_id),branch_id=str(branch.pk),
        epoch_id=str(epoch.pk),opening_id=str(epoch.opening_id),variant_id=str(variant.pk),
        variant_version=variant.version,product_id=str(variant.product_id),product_version=variant.product.version,
        kind=variant.product.kind,variant=variant_snapshot(variant),
        balance=None if balance is None else dict(id=balance.pk,on_hand=balance.on_hand,reserved=balance.reserved,version=balance.version),
        positions=physical,quantity=0,value='0.00')
    canonical = _canonical(snapshot)
    if expected_snapshot is not None and (type(expected_snapshot) is not dict or _canonical(expected_snapshot) != canonical):
        raise ValidationError('تغيرت بيانات المراجعة؛ أعد فحص المصدر والصنف والرصيد قبل الحفظ لاحقًا.')
    return dict(snapshot=snapshot,fingerprint=hashlib.sha256(canonical.encode()).hexdigest(),
        empty=True,can_seed=False,can_operate=False,stock_effects=False,journal_effects=False)
