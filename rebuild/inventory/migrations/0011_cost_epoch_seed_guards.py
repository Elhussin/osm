from django.db import migrations


SQL = r'''
CREATE FUNCTION {s}.inventory_guard_epoch_seed() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE h record;o record;l record;b record;v jsonb;
BEGIN
 IF TG_TABLE_NAME='inventory_costepoch' AND TG_OP='UPDATE' THEN
  IF pg_trigger_depth()>1 AND NOT OLD.sealed AND NEW.sealed
  AND (to_jsonb(OLD)-'sealed')=(to_jsonb(NEW)-'sealed') THEN RETURN NEW; END IF;
 END IF;
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'cost seed immutable until operating writer' USING ERRCODE='23514'; END IF;
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF TG_TABLE_NAME='inventory_costepoch' THEN
  SELECT * INTO o FROM {s}.inventory_costopening WHERE id=NEW.opening_id;
  IF o.id IS NULL OR NOT o.sealed OR o.reverses_id IS NOT NULL OR EXISTS(
   SELECT 1 FROM {s}.inventory_costopening WHERE reverses_id=o.id) OR NEW.sealed
   OR NEW.operation_key='00000000-0000-0000-0000-000000000000'::uuid
   OR NEW.payload_digest !~ '^[a-f0-9]{{64}}$' OR length(btrim(NEW.reason))=0 THEN
   RAISE EXCEPTION 'active sealed opening and valid epoch request required' USING ERRCODE='23514'; END IF;
 ELSE
  SELECT * INTO h FROM {s}.inventory_costepoch WHERE id=NEW.epoch_id;
  SELECT * INTO o FROM {s}.inventory_costopening WHERE id=h.opening_id;
  SELECT * INTO l FROM {s}.inventory_costopeningline WHERE id=NEW.opening_line_id;
  SELECT * INTO b FROM {s}.inventory_stockbalance WHERE id=NEW.balance_id;
  SELECT item INTO v FROM jsonb_array_elements(o.snapshot->'snapshot'->'lines') item
    WHERE item->>'variant_id'=l.variant_id::text;
  IF h.id IS NULL OR h.sealed OR l.opening_id IS DISTINCT FROM o.id OR b.id IS NULL
   OR b.branch_id IS DISTINCT FROM o.branch_id OR b.variant_id IS DISTINCT FROM l.variant_id
   OR NEW.quantity IS DISTINCT FROM l.quantity OR NEW.value IS DISTINCT FROM l.value
   OR NEW.quantity IS DISTINCT FROM b.on_hand OR NEW.reserved IS DISTINCT FROM b.reserved
   OR NEW.balance_version IS DISTINCT FROM b.version OR NEW.version IS DISTINCT FROM 1
   OR v IS NULL OR v->>'balance_id' IS DISTINCT FROM b.id::text
   OR (v->>'version')::bigint IS DISTINCT FROM b.version
   OR (v->>'on_hand')::bigint IS DISTINCT FROM b.on_hand OR (v->>'reserved')::bigint IS DISTINCT FROM b.reserved THEN
   RAISE EXCEPTION 'epoch seed must match opening and physical balance' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.inventory_complete_epoch_seed() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE h record;o record;p record;v jsonb;actual jsonb;
BEGIN
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 SELECT * INTO h FROM {s}.inventory_costepoch WHERE id=NEW.id;
 IF h.sealed THEN RETURN NULL; END IF;
 SELECT * INTO o FROM {s}.inventory_costopening WHERE id=h.opening_id;
 IF NOT o.sealed OR EXISTS(SELECT 1 FROM {s}.inventory_costopening WHERE reverses_id=o.id)
 OR (SELECT count(*) FROM {s}.inventory_costpool WHERE epoch_id=h.id)<>
    (SELECT count(*) FROM {s}.inventory_costopeningline WHERE opening_id=o.id)
 OR EXISTS(SELECT 1 FROM {s}.inventory_stockbalance b WHERE b.branch_id=o.branch_id AND b.on_hand>0
    AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costpool seed WHERE seed.epoch_id=h.id AND seed.balance_id=b.id)) THEN
  RAISE EXCEPTION 'epoch opening coverage incomplete' USING ERRCODE='23514'; END IF;
 PERFORM {s}.inventory_assert_opening(o.id);
 FOR p IN SELECT * FROM {s}.inventory_costpool WHERE epoch_id=h.id LOOP
  IF NOT EXISTS(SELECT 1 FROM {s}.inventory_stockbalance live WHERE live.id=p.balance_id
   AND live.on_hand=p.quantity AND live.reserved=p.reserved AND live.version=p.balance_version) THEN
   RAISE EXCEPTION 'epoch physical balance changed' USING ERRCODE='23514'; END IF;
  SELECT item INTO v FROM jsonb_array_elements(o.snapshot->'snapshot'->'lines') item
   JOIN {s}.inventory_stockbalance b ON b.id=p.balance_id WHERE item->>'variant_id'=b.variant_id::text;
  SELECT coalesce(jsonb_agg(jsonb_build_object('id',sp.id::text,'version',sp.version,'on_hand',sp.on_hand,
   'reserved',sp.reserved,'lot_id',sp.lot_id::text,'serial',sp.serial,'expires_on',l.expires_on::text) ORDER BY sp.id),'[]'::jsonb)
   INTO actual FROM {s}.inventory_stockposition sp LEFT JOIN {s}.inventory_stocklot l ON l.id=sp.lot_id
   JOIN {s}.inventory_stockbalance b ON b.id=p.balance_id
   WHERE sp.branch_id=b.branch_id AND sp.variant_id=b.variant_id;
  IF actual IS DISTINCT FROM v->'positions' THEN
   RAISE EXCEPTION 'epoch physical positions changed' USING ERRCODE='23514'; END IF;
 END LOOP;
 UPDATE {s}.inventory_costepoch SET sealed=true WHERE id=h.id;
 RETURN NULL;
END $$;
CREATE TRIGGER inventory_epoch_seed_guard BEFORE INSERT OR UPDATE OR DELETE ON {s}.inventory_costepoch
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_guard_epoch_seed();
CREATE TRIGGER inventory_pool_seed_guard BEFORE INSERT OR UPDATE OR DELETE ON {s}.inventory_costpool
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_guard_epoch_seed();
CREATE CONSTRAINT TRIGGER inventory_epoch_seed_complete AFTER INSERT ON {s}.inventory_costepoch
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.inventory_complete_epoch_seed();
'''


def install(apps, schema_editor):
    s = schema_editor.quote_name(schema_editor.connection.schema_name)
    schema_editor.execute(SQL.format(s=s))
    for fn in ('inventory_guard_epoch_seed()', 'inventory_complete_epoch_seed()'):
        schema_editor.execute(f'REVOKE ALL ON FUNCTION {s}.{fn} FROM PUBLIC')


def uninstall(apps, schema_editor):
    s = schema_editor.quote_name(schema_editor.connection.schema_name)
    schema_editor.execute(f'DROP TRIGGER inventory_epoch_seed_complete ON {s}.inventory_costepoch')
    schema_editor.execute(f'DROP TRIGGER inventory_epoch_seed_guard ON {s}.inventory_costepoch')
    schema_editor.execute(f'DROP TRIGGER inventory_pool_seed_guard ON {s}.inventory_costpool')
    for fn in ('inventory_guard_epoch_seed()', 'inventory_complete_epoch_seed()'):
        schema_editor.execute(f'DROP FUNCTION {s}.{fn}')


class Migration(migrations.Migration):
    dependencies = [('inventory', '0010_cost_epoch_seed'), ('purchasing', '0002_draft_guards')]
    operations = [migrations.RunPython(install, uninstall)]
