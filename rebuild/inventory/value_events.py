"""Actual opening source events, shared only by authorized atomic services."""
import uuid
from django.core.exceptions import ValidationError
from django.db import connection
from django.db.models import Q
from .models import CostEpoch, CostValueEvent, CostValueLine


def _complete():
    with connection.cursor() as cursor:
        for name in ('inventory_value_event_complete','inventory_epoch_source_value','inventory_opening_source_value','inventory_empty_admission_complete'):
            cursor.execute(f'SET CONSTRAINTS {name} IMMEDIATE')
            cursor.execute(f'SET CONSTRAINTS {name} DEFERRED')


def _record(epoch, source):
    """No independent request route: caller holds AccessLock and source authority."""
    previous = CostValueEvent.objects.filter(source=source).first()
    if previous: return previous
    original = CostValueEvent.objects.filter(epoch=epoch, source_id=epoch.opening_id).first() if source.reverses_id else None
    if source.reverses_id and original is None: raise ValidationError('حدث قيمة الافتتاح الأصلي غير مكتمل.')
    event = CostValueEvent.objects.create(epoch=epoch, source=source, reverses=original,
        operation_key=uuid.uuid5(epoch.operation_key, str(source.pk)),
        created_by_id=source.created_by_id if source.reverses_id else epoch.created_by_id)
    pools = list(epoch.pools.select_related('opening_line').order_by('variant_id'))
    # Daily unreversed issues are not initial coverage and must never replace its lineage.
    initial = dict(CostValueLine.objects.filter(
        Q(event__source_id=epoch.opening_id) | Q(event__empty_source_id__isnull=False),
        pool__epoch=epoch, event__reverses__isnull=True,
    ).values_list('pool_id', 'id')) if original else {}
    lines = {line.variant_id:line for line in source.lines.all()}
    CostValueLine.objects.bulk_create([CostValueLine(event=event, pool=pool,
        source_line=lines[pool.variant_id] if pool.opening_line_id else None,empty_source_id=pool.empty_source_id,
        reverses_id=initial.get(pool.pk),
        before_quantity=pool.quantity if original else 0, after_quantity=0 if original else pool.quantity,
        before_value=pool.value if original else 0, after_value=0 if original else pool.value,
        before_version=pool.version if original else 0, after_version=pool.version+1 if original else 1) for pool in pools])
    _complete(); event.refresh_from_db()
    return event


def _record_empty(source,pool):
    event=CostValueEvent.objects.create(epoch_id=source.epoch_id,empty_source=source,
        operation_key=uuid.uuid5(source.operation_key,'empty:'+str(source.pk)),created_by_id=source.created_by_id)
    CostValueLine.objects.create(event=event,pool=pool,empty_source=source,before_quantity=0,after_quantity=0,
        before_value=0,after_value=0,before_version=0,after_version=1)
    _complete();event.refresh_from_db()
    return event


def _retire(source):
    epoch = CostEpoch.objects.filter(opening_id=source.reverses_id).first()
    return _record(epoch, source) if epoch else None
