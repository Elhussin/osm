from importlib import import_module
import uuid
from django.db import migrations


POOL_UPDATE = r'''
 IF TG_TABLE_NAME='inventory_costpool' AND TG_OP='UPDATE' THEN
  IF pg_trigger_depth()>1 AND OLD.version=1 AND NEW.version=2 AND NEW.quantity=0 AND NEW.value=0 AND NEW.reserved=0
  AND (to_jsonb(OLD)-ARRAY['quantity','value','version','reserved'])=(to_jsonb(NEW)-ARRAY['quantity','value','version','reserved'])
  AND EXISTS(SELECT 1 FROM {s}.inventory_costvalueline vl JOIN {s}.inventory_costvalueevent ev ON ev.id=vl.event_id
   JOIN {s}.inventory_costopening src ON src.id=ev.source_id
   WHERE vl.pool_id=OLD.id AND NOT ev.sealed AND src.sealed AND src.reverses_id IS NOT NULL
   AND vl.before_quantity=OLD.quantity AND vl.before_value=OLD.value AND vl.before_version=OLD.version
   AND vl.after_quantity=NEW.quantity AND vl.after_value=NEW.value AND vl.after_version=NEW.version) THEN RETURN NEW; END IF;
 END IF;
'''

SQL = r'''
CREATE FUNCTION {s}.inventory_guard_value_event() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE event_row record;source_row record;epoch_row record;pool_row record;source_line record;seed_line record;prior record;
BEGIN
 IF TG_TABLE_NAME='inventory_costvalueevent' AND TG_OP='UPDATE' THEN
  IF pg_trigger_depth()>1 AND NOT OLD.sealed AND NEW.sealed
   AND (to_jsonb(OLD)-'sealed')=(to_jsonb(NEW)-'sealed') THEN RETURN NEW; END IF;
 END IF;
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'value event immutable' USING ERRCODE='23514'; END IF;
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF TG_TABLE_NAME='inventory_costvalueevent' THEN
  SELECT * INTO epoch_row FROM {s}.inventory_costepoch WHERE id=NEW.epoch_id;
  SELECT * INTO source_row FROM {s}.inventory_costopening WHERE id=NEW.source_id;
  IF epoch_row.id IS NULL OR NOT epoch_row.sealed OR source_row.id IS NULL OR NOT source_row.sealed OR NEW.sealed
   OR NEW.operation_key='00000000-0000-0000-0000-000000000000'::uuid THEN
   RAISE EXCEPTION 'sealed epoch and actual posted source required' USING ERRCODE='23514'; END IF;
  IF source_row.reverses_id IS NULL THEN
   IF source_row.id<>epoch_row.opening_id OR NEW.reverses_id IS NOT NULL OR NEW.created_by_id<>epoch_row.created_by_id THEN
    RAISE EXCEPTION 'opening value source mismatch' USING ERRCODE='23514'; END IF;
  ELSE
   SELECT * INTO prior FROM {s}.inventory_costvalueevent WHERE id=NEW.reverses_id;
   IF source_row.reverses_id<>epoch_row.opening_id OR prior.id IS NULL OR NOT prior.sealed
    OR prior.epoch_id<>epoch_row.id OR prior.source_id<>epoch_row.opening_id OR prior.reverses_id IS NOT NULL
    OR NEW.created_by_id<>source_row.created_by_id THEN
    RAISE EXCEPTION 'correction must reverse original value source' USING ERRCODE='23514'; END IF;
  END IF;
 ELSE
  SELECT * INTO event_row FROM {s}.inventory_costvalueevent WHERE id=NEW.event_id;
  SELECT * INTO source_row FROM {s}.inventory_costopening WHERE id=event_row.source_id;
  SELECT * INTO source_line FROM {s}.inventory_costopeningline WHERE id=NEW.source_line_id;
  SELECT * INTO pool_row FROM {s}.inventory_costpool WHERE id=NEW.pool_id;
  SELECT * INTO seed_line FROM {s}.inventory_costopeningline WHERE id=pool_row.opening_line_id;
  IF event_row.id IS NULL OR event_row.sealed OR pool_row.epoch_id IS DISTINCT FROM event_row.epoch_id
   OR source_line.opening_id IS DISTINCT FROM source_row.id OR source_line.variant_id IS DISTINCT FROM seed_line.variant_id
   OR source_line.quantity IS DISTINCT FROM seed_line.quantity OR source_line.value IS DISTINCT FROM seed_line.value
   OR pool_row.version IS DISTINCT FROM 1 OR pool_row.quantity IS DISTINCT FROM seed_line.quantity OR pool_row.value IS DISTINCT FROM seed_line.value THEN
   RAISE EXCEPTION 'value line source/pool mismatch' USING ERRCODE='23514'; END IF;
  IF source_row.reverses_id IS NULL THEN
   IF NEW.before_quantity<>0 OR NEW.before_value<>0 OR NEW.before_version<>0
    OR NEW.after_quantity<>source_line.quantity OR NEW.after_value<>source_line.value OR NEW.after_version<>1 THEN
    RAISE EXCEPTION 'opening value transition mismatch' USING ERRCODE='23514'; END IF;
  ELSE
   IF NEW.before_quantity<>source_line.quantity OR NEW.before_value<>source_line.value OR NEW.before_version<>1
    OR NEW.after_quantity<>0 OR NEW.after_value<>0 OR NEW.after_version<>2 THEN
    RAISE EXCEPTION 'correction value transition mismatch' USING ERRCODE='23514'; END IF;
  END IF;
 END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.inventory_complete_value_event() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE event_row record;source_row record;item record;
BEGIN
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 SELECT * INTO event_row FROM {s}.inventory_costvalueevent WHERE id=NEW.id;
 IF event_row.sealed THEN RETURN NULL; END IF;
 SELECT * INTO source_row FROM {s}.inventory_costopening WHERE id=event_row.source_id;
 PERFORM {s}.inventory_assert_opening(source_row.id);
 IF (SELECT count(*) FROM {s}.inventory_costvalueline WHERE event_id=event_row.id)<>
    (SELECT count(*) FROM {s}.inventory_costpool WHERE epoch_id=event_row.epoch_id)
 OR (SELECT count(*) FROM {s}.inventory_costvalueline WHERE event_id=event_row.id)<>
    (SELECT count(*) FROM {s}.inventory_costopeningline WHERE opening_id=source_row.id) THEN
   RAISE EXCEPTION 'value event coverage incomplete' USING ERRCODE='23514'; END IF;
 IF source_row.reverses_id IS NOT NULL THEN
  FOR item IN SELECT * FROM {s}.inventory_costvalueline WHERE event_id=event_row.id LOOP
   IF NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueline original WHERE original.event_id=event_row.reverses_id
    AND original.pool_id=item.pool_id AND original.after_quantity=item.before_quantity
    AND original.after_value=item.before_value AND original.after_version=item.before_version) THEN
    RAISE EXCEPTION 'original value consumption mismatch' USING ERRCODE='23514'; END IF;
   UPDATE {s}.inventory_costpool SET quantity=item.after_quantity,value=item.after_value,
    version=item.after_version,reserved=0 WHERE id=item.pool_id;
  END LOOP;
 END IF;
 UPDATE {s}.inventory_costvalueevent SET sealed=true WHERE id=event_row.id;
 RETURN NULL;
END $$;

CREATE FUNCTION {s}.inventory_require_source_value() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE wanted_epoch uuid;wanted_source uuid;
BEGIN
 IF TG_TABLE_NAME='inventory_costepoch' THEN
  wanted_epoch=NEW.id;wanted_source=NEW.opening_id;
 ELSE
  IF NEW.reverses_id IS NULL THEN RETURN NULL; END IF;
  SELECT id INTO wanted_epoch FROM {s}.inventory_costepoch WHERE opening_id=NEW.reverses_id;
  IF wanted_epoch IS NULL THEN RETURN NULL; END IF;
  wanted_source=NEW.id;
 END IF;
 IF NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent WHERE epoch_id=wanted_epoch
  AND source_id=wanted_source AND sealed) THEN
  RAISE EXCEPTION 'opening/epoch requires complete source value event' USING ERRCODE='23514'; END IF;
 RETURN NULL;
END $$;
CREATE TRIGGER inventory_value_event_guard BEFORE INSERT OR UPDATE OR DELETE ON {s}.inventory_costvalueevent
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_guard_value_event();
CREATE TRIGGER inventory_value_line_guard BEFORE INSERT OR UPDATE OR DELETE ON {s}.inventory_costvalueline
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_guard_value_event();
CREATE CONSTRAINT TRIGGER inventory_value_event_complete AFTER INSERT ON {s}.inventory_costvalueevent
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.inventory_complete_value_event();
CREATE CONSTRAINT TRIGGER inventory_epoch_source_value AFTER INSERT ON {s}.inventory_costepoch
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.inventory_require_source_value();
CREATE CONSTRAINT TRIGGER inventory_opening_source_value AFTER INSERT ON {s}.inventory_costopening
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.inventory_require_source_value();
'''


def seed_guard():
    base = import_module('inventory.migrations.0011_cost_epoch_seed_guards').SQL
    base = base.split('CREATE FUNCTION {s}.inventory_complete_epoch_seed()')[0].strip()
    return base.replace('CREATE FUNCTION', 'CREATE OR REPLACE FUNCTION', 1).replace(
        "BEGIN\n IF TG_TABLE_NAME='inventory_costepoch'", "BEGIN\n"+POOL_UPDATE+" IF TG_TABLE_NAME='inventory_costepoch'", 1)


def install(apps, schema_editor):
    s = schema_editor.quote_name(schema_editor.connection.schema_name)
    schema_editor.execute(seed_guard().format(s=s))
    schema_editor.execute(SQL.format(s=s))
    for fn in ('inventory_guard_value_event()', 'inventory_complete_value_event()', 'inventory_require_source_value()'):
        schema_editor.execute(f'REVOKE ALL ON FUNCTION {s}.{fn} FROM PUBLIC')
    Epoch = apps.get_model('inventory', 'CostEpoch')
    Event = apps.get_model('inventory', 'CostValueEvent')
    Line = apps.get_model('inventory', 'CostValueLine')
    Opening = apps.get_model('inventory', 'CostOpening')
    for epoch in Epoch.objects.all().iterator():
        original_event = None
        sources = [Opening.objects.get(pk=epoch.opening_id)]
        correction = Opening.objects.filter(reverses_id=epoch.opening_id).first()
        if correction: sources.append(correction)
        for source in sources:
            event = Event.objects.create(epoch_id=epoch.pk, source_id=source.pk,
                reverses_id=original_event.pk if original_event else None,
                operation_key=uuid.uuid5(epoch.operation_key, str(source.pk)),
                created_by_id=source.created_by_id if source.reverses_id else epoch.created_by_id)
            for pool in epoch.pools.all():
                seed = pool.opening_line
                line = source.lines.get(variant_id=seed.variant_id)
                Line.objects.create(event_id=event.pk, pool_id=pool.pk, source_line_id=line.pk,
                    before_quantity=seed.quantity if original_event else 0, after_quantity=0 if original_event else seed.quantity,
                    before_value=seed.value if original_event else 0, after_value=0 if original_event else seed.value,
                    before_version=1 if original_event else 0, after_version=2 if original_event else 1)
            schema_editor.execute('SET CONSTRAINTS inventory_value_event_complete IMMEDIATE')
            schema_editor.execute('SET CONSTRAINTS inventory_value_event_complete DEFERRED')
            original_event = event


def uninstall(apps, schema_editor):
    s = schema_editor.quote_name(schema_editor.connection.schema_name)
    for table, trigger in [('inventory_costepoch','inventory_epoch_source_value'), ('inventory_costopening','inventory_opening_source_value'),
        ('inventory_costvalueevent','inventory_value_event_complete'), ('inventory_costvalueevent','inventory_value_event_guard'),
        ('inventory_costvalueline','inventory_value_line_guard')]:
        schema_editor.execute(f'DROP TRIGGER {trigger} ON {s}.{table}')
    schema_editor.execute(f'DROP TRIGGER inventory_pool_seed_guard ON {s}.inventory_costpool')
    # Restore the old immutable seed representation from its original evidence,
    # never physical stock or financial documents, for an explicit downgrade.
    schema_editor.execute(f'''UPDATE {s}.inventory_costpool p SET quantity=l.quantity,value=l.value,version=1,
     reserved=(v.item->>'reserved')::bigint FROM {s}.inventory_costopeningline l
     JOIN {s}.inventory_costopening o ON o.id=l.opening_id
     CROSS JOIN LATERAL jsonb_array_elements(o.snapshot->'snapshot'->'lines') v(item)
     WHERE p.opening_line_id=l.id AND v.item->>'variant_id'=l.variant_id::text''')
    base = import_module('inventory.migrations.0011_cost_epoch_seed_guards').SQL.split('CREATE FUNCTION {s}.inventory_complete_epoch_seed()')[0]
    schema_editor.execute(base.replace('CREATE FUNCTION','CREATE OR REPLACE FUNCTION',1).format(s=s))
    schema_editor.execute(f'CREATE TRIGGER inventory_pool_seed_guard BEFORE INSERT OR UPDATE OR DELETE ON {s}.inventory_costpool FOR EACH ROW EXECUTE FUNCTION {s}.inventory_guard_epoch_seed()')
    for fn in ('inventory_guard_value_event()', 'inventory_complete_value_event()', 'inventory_require_source_value()'):
        schema_editor.execute(f'DROP FUNCTION {s}.{fn}')


class Migration(migrations.Migration):
    dependencies = [('inventory','0012_opening_source_value_events')]
    operations = [migrations.RunPython(install, uninstall)]
