from importlib import import_module
from django.db import migrations, models
import django.db.models.deletion


PROOF_SQL = r'''
CREATE FUNCTION {s}.inventory_assert_empty_proof(ep uuid, vr uuid, actor uuid, payload jsonb, origin uuid)
RETURNS void LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE epoch_row record;opening_row record;catalog_row record;balance_row record;positions jsonb;balance_proof jsonb;wanted jsonb;
BEGIN
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 SELECT * INTO epoch_row FROM {s}.inventory_costepoch WHERE id=ep;
 SELECT * INTO opening_row FROM {s}.inventory_costopening WHERE id=epoch_row.opening_id;
 IF epoch_row.id IS NULL OR NOT epoch_row.sealed OR NOT opening_row.sealed
 OR EXISTS(SELECT 1 FROM {s}.inventory_costopening WHERE reverses_id=opening_row.id)
 OR EXISTS(SELECT 1 FROM {s}.inventory_costpool WHERE epoch_id=ep AND variant_id=vr AND empty_source_id IS DISTINCT FROM origin)
 OR (SELECT count(*) FROM {s}.inventory_costpool WHERE epoch_id=ep AND empty_source_id IS DISTINCT FROM origin)>=500 THEN
  RAISE EXCEPTION 'empty coverage needs active epoch, unclaimed variant and bounded book' USING ERRCODE='23514'; END IF;
 PERFORM {s}.inventory_assert_opening(opening_row.id);
 IF (SELECT coalesce(sum(value),0) FROM {s}.inventory_costpool WHERE epoch_id=ep)<>opening_row.total
 OR EXISTS(SELECT 1 FROM {s}.inventory_costpool p WHERE p.epoch_id=ep AND (p.version<>1 OR NOT EXISTS(
  SELECT 1 FROM {s}.inventory_costvalueline vl JOIN {s}.inventory_costvalueevent ev ON ev.id=vl.event_id
  WHERE vl.pool_id=p.id AND ev.sealed AND ev.reverses_id IS NULL AND vl.after_quantity=p.quantity
   AND vl.after_value=p.value AND vl.after_version=p.version))) THEN
  RAISE EXCEPTION 'empty coverage requires reconciled source book' USING ERRCODE='23514'; END IF;
 SELECT cv.id,cv.product_id,cv.version AS vv,cv.active AS va,cv.sku,cv.unit,cv.specifications,
  cp.name,cp.kind,cp.version AS pv,cp.active AS pa INTO catalog_row
  FROM {s}.catalog_variant cv JOIN {s}.catalog_product cp ON cp.id=cv.product_id WHERE cv.id=vr;
 IF catalog_row.id IS NULL OR NOT catalog_row.va OR NOT catalog_row.pa
 OR catalog_row.kind NOT IN('stock_lens','frame','accessory','contact_lens','device') THEN
  RAISE EXCEPTION 'active stockable variant required' USING ERRCODE='23514'; END IF;
 SELECT * INTO balance_row FROM {s}.inventory_stockbalance WHERE branch_id=opening_row.branch_id AND variant_id=vr;
 IF balance_row.id IS NOT NULL AND (balance_row.on_hand<>0 OR balance_row.reserved<>0 OR balance_row.version<1) THEN
  RAISE EXCEPTION 'positive or invalid stock is not empty coverage' USING ERRCODE='23514'; END IF;
 IF payload->'balance'='null'::jsonb THEN
  IF balance_row.id IS NOT NULL AND (balance_row.cost_admission_id IS DISTINCT FROM origin OR balance_row.version<>1) THEN
   RAISE EXCEPTION 'missing balance proof stale' USING ERRCODE='23514'; END IF;
  balance_proof='null'::jsonb;
 ELSE
  IF balance_row.id IS NULL THEN RAISE EXCEPTION 'zero balance proof missing' USING ERRCODE='23514'; END IF;
  balance_proof=jsonb_build_object('id',balance_row.id,'on_hand',0,'reserved',0,'version',balance_row.version);
 END IF;
 IF (SELECT count(*) FROM (SELECT id FROM {s}.inventory_stockposition WHERE branch_id=opening_row.branch_id AND variant_id=vr LIMIT 2001) bounded)>2000
 OR EXISTS(SELECT 1 FROM {s}.inventory_stockposition sp LEFT JOIN {s}.inventory_stocklot lot ON lot.id=sp.lot_id
  WHERE sp.branch_id=opening_row.branch_id AND sp.variant_id=vr AND (sp.on_hand<>0 OR sp.reserved<>0 OR sp.version<1
   OR catalog_row.kind NOT IN('contact_lens','device')
   OR (catalog_row.kind='contact_lens' AND (lot.id IS NULL OR lot.variant_id<>vr OR sp.serial IS NOT NULL))
   OR (catalog_row.kind='device' AND (sp.lot_id IS NOT NULL OR coalesce(length(sp.serial),0)=0)))) THEN
  RAISE EXCEPTION 'empty identity coverage invalid' USING ERRCODE='23514'; END IF;
 SELECT coalesce(jsonb_agg(jsonb_build_object('id',sp.id::text,'version',sp.version,'on_hand',sp.on_hand,
  'reserved',sp.reserved,'lot_id',sp.lot_id::text,'serial',sp.serial,'expires_on',lot.expires_on::text) ORDER BY sp.id),'[]'::jsonb)
 INTO positions FROM {s}.inventory_stockposition sp LEFT JOIN {s}.inventory_stocklot lot ON lot.id=sp.lot_id
 WHERE sp.branch_id=opening_row.branch_id AND sp.variant_id=vr;
 wanted=jsonb_build_object('company_id',(SELECT id::text FROM public.directory_company WHERE schema_name={tenant}),
  'actor_id',actor::text,'branch_id',opening_row.branch_id::text,'epoch_id',ep::text,'opening_id',opening_row.id::text,
  'variant_id',vr::text,'variant_version',catalog_row.vv,'product_id',catalog_row.product_id::text,'product_version',catalog_row.pv,
  'kind',catalog_row.kind,'variant',jsonb_build_object('sku',catalog_row.sku,'product',catalog_row.name,'unit',catalog_row.unit,
   'unit_label',CASE catalog_row.unit WHEN 'piece' THEN CASE WHEN catalog_row.kind='stock_lens' THEN 'عدسة واحدة' ELSE 'قطعة واحدة' END
    WHEN 'pair' THEN 'زوج عدسات' WHEN 'box' THEN 'علبة' ELSE 'خدمة' END,'specifications',catalog_row.specifications),
  'balance',balance_proof,'positions',positions,'quantity',0,'value','0.00');
 IF payload IS DISTINCT FROM wanted THEN RAISE EXCEPTION 'empty proof facts changed' USING ERRCODE='23514'; END IF;
END $$;

CREATE FUNCTION {s}.inventory_guard_empty_admission() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 IF TG_OP='UPDATE' THEN
  IF pg_trigger_depth()>1 AND NOT OLD.sealed AND NEW.sealed AND (to_jsonb(OLD)-'sealed')=(to_jsonb(NEW)-'sealed') THEN RETURN NEW; END IF;
 END IF;
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'empty admission immutable' USING ERRCODE='23514'; END IF;
 IF NEW.sealed OR NEW.operation_key='00000000-0000-0000-0000-000000000000'::uuid
 OR NEW.payload_digest !~ '^[a-f0-9]{{64}}$' OR length(btrim(NEW.reason))=0 THEN
  RAISE EXCEPTION 'empty admission immutable or invalid request' USING ERRCODE='23514'; END IF;
 PERFORM {s}.inventory_assert_empty_proof(NEW.epoch_id,NEW.variant_id,NEW.created_by_id,NEW.snapshot,NEW.id);
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.inventory_guard_cost_pool() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE epoch_row record;opening_row record;line_row record;balance_row record;empty_row record;fact jsonb;
BEGIN
 IF TG_OP='UPDATE' THEN
  IF pg_trigger_depth()>1 AND OLD.version=1 AND NEW.version=2 AND NEW.quantity=0 AND NEW.value=0 AND NEW.reserved=0
  AND (to_jsonb(OLD)-ARRAY['quantity','value','version','reserved'])=(to_jsonb(NEW)-ARRAY['quantity','value','version','reserved'])
  AND EXISTS(SELECT 1 FROM {s}.inventory_costvalueline vl JOIN {s}.inventory_costvalueevent ev ON ev.id=vl.event_id
   JOIN {s}.inventory_costopening src ON src.id=ev.source_id WHERE vl.pool_id=OLD.id AND NOT ev.sealed
    AND src.sealed AND src.reverses_id IS NOT NULL AND vl.before_quantity=OLD.quantity AND vl.before_value=OLD.value
    AND vl.before_version=OLD.version AND vl.after_quantity=0 AND vl.after_value=0 AND vl.after_version=2 AND vl.reverses_id IS NOT NULL)
  THEN RETURN NEW; END IF;
 END IF;
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'cost pool transition requires exact source' USING ERRCODE='23514'; END IF;
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 SELECT * INTO epoch_row FROM {s}.inventory_costepoch WHERE id=NEW.epoch_id;
 SELECT * INTO opening_row FROM {s}.inventory_costopening WHERE id=epoch_row.opening_id;
 SELECT * INTO balance_row FROM {s}.inventory_stockbalance WHERE id=NEW.balance_id;
 IF epoch_row.id IS NULL OR balance_row.id IS NULL OR NEW.variant_id IS DISTINCT FROM balance_row.variant_id
 OR opening_row.branch_id IS DISTINCT FROM balance_row.branch_id OR NEW.version<>1
 OR NEW.balance_version IS DISTINCT FROM balance_row.version OR NEW.reserved IS DISTINCT FROM balance_row.reserved
 OR NEW.quantity IS DISTINCT FROM balance_row.on_hand THEN RAISE EXCEPTION 'pool physical facts mismatch' USING ERRCODE='23514'; END IF;
 IF NEW.empty_source_id IS NOT NULL THEN
  SELECT * INTO empty_row FROM {s}.inventory_costemptyadmission WHERE id=NEW.empty_source_id;
  IF empty_row.id IS NULL OR empty_row.sealed OR NOT epoch_row.sealed OR empty_row.epoch_id<>epoch_row.id
   OR empty_row.variant_id IS DISTINCT FROM NEW.variant_id OR NEW.opening_line_id IS NOT NULL
   OR NEW.quantity<>0 OR NEW.value<>0 OR NEW.reserved<>0 THEN RAISE EXCEPTION 'empty pool source mismatch' USING ERRCODE='23514'; END IF;
  PERFORM {s}.inventory_assert_empty_proof(empty_row.epoch_id,empty_row.variant_id,empty_row.created_by_id,empty_row.snapshot,empty_row.id);
 ELSE
  SELECT * INTO line_row FROM {s}.inventory_costopeningline WHERE id=NEW.opening_line_id;
  SELECT item INTO fact FROM jsonb_array_elements(opening_row.snapshot->'snapshot'->'lines') item WHERE item->>'variant_id'=NEW.variant_id::text;
  IF epoch_row.sealed OR line_row.opening_id IS DISTINCT FROM opening_row.id OR line_row.variant_id IS DISTINCT FROM NEW.variant_id
   OR NEW.quantity IS DISTINCT FROM line_row.quantity OR NEW.value IS DISTINCT FROM line_row.value
   OR fact IS NULL OR fact->>'balance_id' IS DISTINCT FROM NEW.balance_id::text
   OR (fact->>'version')::bigint IS DISTINCT FROM NEW.balance_version OR (fact->>'reserved')::bigint IS DISTINCT FROM NEW.reserved THEN
   RAISE EXCEPTION 'opening pool source mismatch' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN NEW;
END $$;
'''


EVENT_SQL = r'''
CREATE OR REPLACE FUNCTION {s}.inventory_guard_value_event() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE ev record;ep record;src record;prior record;pool_row record;sl record;origin record;initial record;
BEGIN
 IF TG_TABLE_NAME='inventory_costvalueevent' AND TG_OP='UPDATE' THEN
  IF pg_trigger_depth()>1 AND NOT OLD.sealed AND NEW.sealed AND (to_jsonb(OLD)-'sealed')=(to_jsonb(NEW)-'sealed') THEN RETURN NEW; END IF;
 END IF;
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'value event immutable' USING ERRCODE='23514'; END IF;
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF TG_TABLE_NAME='inventory_costvalueevent' THEN
  SELECT * INTO ep FROM {s}.inventory_costepoch WHERE id=NEW.epoch_id;
  IF ep.id IS NULL OR NOT ep.sealed OR NEW.sealed OR NEW.operation_key='00000000-0000-0000-0000-000000000000'::uuid THEN
   RAISE EXCEPTION 'sealed epoch required' USING ERRCODE='23514'; END IF;
  IF NEW.empty_source_id IS NOT NULL THEN
   SELECT * INTO origin FROM {s}.inventory_costemptyadmission WHERE id=NEW.empty_source_id;
   IF origin.id IS NULL OR origin.sealed OR origin.epoch_id<>ep.id OR NEW.source_id IS NOT NULL OR NEW.reverses_id IS NOT NULL
    OR NEW.created_by_id<>origin.created_by_id THEN RAISE EXCEPTION 'empty event source mismatch' USING ERRCODE='23514'; END IF;
  ELSE
   SELECT * INTO src FROM {s}.inventory_costopening WHERE id=NEW.source_id;
   IF src.id IS NULL OR NOT src.sealed THEN RAISE EXCEPTION 'actual sealed source required' USING ERRCODE='23514'; END IF;
   IF src.reverses_id IS NULL THEN
    IF src.id<>ep.opening_id OR NEW.reverses_id IS NOT NULL OR NEW.created_by_id<>ep.created_by_id THEN
     RAISE EXCEPTION 'opening event mismatch' USING ERRCODE='23514'; END IF;
   ELSE
    SELECT * INTO prior FROM {s}.inventory_costvalueevent WHERE id=NEW.reverses_id;
    IF src.reverses_id<>ep.opening_id OR prior.id IS NULL OR NOT prior.sealed OR prior.epoch_id<>ep.id
     OR prior.source_id IS DISTINCT FROM ep.opening_id OR NEW.created_by_id<>src.created_by_id THEN
     RAISE EXCEPTION 'correction event mismatch' USING ERRCODE='23514'; END IF;
   END IF;
  END IF;
 ELSE
  SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=NEW.event_id;
  SELECT * INTO pool_row FROM {s}.inventory_costpool WHERE id=NEW.pool_id;
  IF ev.id IS NULL OR ev.sealed OR pool_row.epoch_id IS DISTINCT FROM ev.epoch_id OR pool_row.version IS DISTINCT FROM 1 THEN
   RAISE EXCEPTION 'value line pool mismatch' USING ERRCODE='23514'; END IF;
  IF ev.empty_source_id IS NOT NULL THEN
   IF NEW.empty_source_id IS DISTINCT FROM ev.empty_source_id OR pool_row.empty_source_id IS DISTINCT FROM ev.empty_source_id
    OR NEW.source_line_id IS NOT NULL OR NEW.reverses_id IS NOT NULL OR pool_row.quantity<>0 OR pool_row.value<>0
    OR NEW.before_quantity<>0 OR NEW.after_quantity<>0 OR NEW.before_value<>0 OR NEW.after_value<>0
    OR NEW.before_version<>0 OR NEW.after_version<>1 THEN RAISE EXCEPTION 'empty value line mismatch' USING ERRCODE='23514'; END IF;
  ELSE
   SELECT * INTO src FROM {s}.inventory_costopening WHERE id=ev.source_id;
   IF pool_row.empty_source_id IS NOT NULL THEN
    IF src.reverses_id IS NULL OR NEW.empty_source_id IS DISTINCT FROM pool_row.empty_source_id OR NEW.source_line_id IS NOT NULL
     OR pool_row.quantity<>0 OR pool_row.value<>0 THEN RAISE EXCEPTION 'empty retirement source mismatch' USING ERRCODE='23514'; END IF;
   ELSE
    SELECT * INTO sl FROM {s}.inventory_costopeningline WHERE id=NEW.source_line_id;
    IF sl.id IS NULL OR sl.opening_id IS DISTINCT FROM src.id OR sl.variant_id IS DISTINCT FROM pool_row.variant_id
     OR NEW.empty_source_id IS NOT NULL OR pool_row.quantity<>sl.quantity OR pool_row.value<>sl.value THEN
     RAISE EXCEPTION 'opening value line source mismatch' USING ERRCODE='23514'; END IF;
   END IF;
   IF src.reverses_id IS NULL THEN
    IF NEW.before_quantity<>0 OR NEW.before_value<>0 OR NEW.before_version<>0 OR NEW.reverses_id IS NOT NULL
     OR NEW.after_quantity<>pool_row.quantity OR NEW.after_value<>pool_row.value OR NEW.after_version<>1 THEN
     RAISE EXCEPTION 'opening transition mismatch' USING ERRCODE='23514'; END IF;
   ELSE
    SELECT * INTO initial FROM {s}.inventory_costvalueline WHERE id=NEW.reverses_id;
    IF initial.id IS NULL OR initial.pool_id<>pool_row.id OR initial.after_quantity<>pool_row.quantity
     OR initial.after_value<>pool_row.value OR initial.after_version<>pool_row.version
     OR NEW.before_quantity<>pool_row.quantity OR NEW.before_value<>pool_row.value OR NEW.before_version<>1
     OR NEW.after_quantity<>0 OR NEW.after_value<>0 OR NEW.after_version<>2 THEN
     RAISE EXCEPTION 'retirement must consume exact initial line' USING ERRCODE='23514'; END IF;
   END IF;
  END IF;
 END IF;
 RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION {s}.inventory_complete_value_event() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE ev record;src record;item record;expected integer;
BEGIN
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=NEW.id;
 IF ev.sealed THEN RETURN NULL; END IF;
 IF ev.empty_source_id IS NOT NULL THEN
  expected=1;
 ELSE
  SELECT * INTO src FROM {s}.inventory_costopening WHERE id=ev.source_id;
  PERFORM {s}.inventory_assert_opening(src.id);
  IF src.reverses_id IS NULL THEN
   SELECT count(*) INTO expected FROM {s}.inventory_costpool WHERE epoch_id=ev.epoch_id AND opening_line_id IS NOT NULL;
  ELSE
   SELECT count(*) INTO expected FROM {s}.inventory_costpool WHERE epoch_id=ev.epoch_id;
  END IF;
 END IF;
 IF (SELECT count(*) FROM {s}.inventory_costvalueline WHERE event_id=ev.id)<>expected THEN
  RAISE EXCEPTION 'value event coverage incomplete' USING ERRCODE='23514'; END IF;
 IF ev.reverses_id IS NOT NULL THEN
  FOR item IN SELECT * FROM {s}.inventory_costvalueline WHERE event_id=ev.id LOOP
   IF NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueline original JOIN {s}.inventory_costvalueevent original_event ON original_event.id=original.event_id
    WHERE original.id=item.reverses_id AND original_event.sealed AND original_event.reverses_id IS NULL
    AND original_event.epoch_id=ev.epoch_id AND original.pool_id=item.pool_id AND original.after_quantity=item.before_quantity
    AND original.after_value=item.before_value AND original.after_version=item.before_version) THEN
    RAISE EXCEPTION 'original source consumption mismatch' USING ERRCODE='23514'; END IF;
   UPDATE {s}.inventory_costpool SET quantity=item.after_quantity,value=item.after_value,version=item.after_version,reserved=0 WHERE id=item.pool_id;
  END LOOP;
 END IF;
 UPDATE {s}.inventory_costvalueevent SET sealed=true WHERE id=ev.id;
 RETURN NULL;
END $$;

CREATE FUNCTION {s}.inventory_complete_empty_admission() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE src record;p record;ev record;b record;
BEGIN
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 SELECT * INTO src FROM {s}.inventory_costemptyadmission WHERE id=NEW.id;
 IF src.sealed THEN RETURN NULL; END IF;
 PERFORM {s}.inventory_assert_empty_proof(src.epoch_id,src.variant_id,src.created_by_id,src.snapshot,src.id);
 SELECT * INTO p FROM {s}.inventory_costpool WHERE empty_source_id=src.id;
 SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE empty_source_id=src.id;
 SELECT * INTO b FROM {s}.inventory_stockbalance WHERE id=p.balance_id;
 IF p.id IS NULL OR ev.id IS NULL OR NOT ev.sealed OR p.quantity<>0 OR p.value<>0 OR p.version<>1 OR p.reserved<>0
 OR p.variant_id<>src.variant_id OR p.balance_version IS DISTINCT FROM b.version
 OR (SELECT count(*) FROM {s}.inventory_costvalueline WHERE event_id=ev.id AND pool_id=p.id AND empty_source_id=src.id)<>1 THEN
  RAISE EXCEPTION 'empty source/pool/event incomplete' USING ERRCODE='23514'; END IF;
 UPDATE {s}.inventory_costemptyadmission SET sealed=true WHERE id=src.id;
 RETURN NULL;
END $$;

CREATE OR REPLACE FUNCTION {s}.inventory_fence_opening_stock() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE old_branch uuid;new_branch uuid;src record;ep record;o record;
BEGIN
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF TG_TABLE_NAME='inventory_stockbalance' THEN
  IF TG_OP='INSERT' THEN
   IF NEW.cost_admission_id IS NOT NULL THEN
    SELECT * INTO src FROM {s}.inventory_costemptyadmission WHERE id=NEW.cost_admission_id;
    SELECT * INTO ep FROM {s}.inventory_costepoch WHERE id=src.epoch_id;
    SELECT * INTO o FROM {s}.inventory_costopening WHERE id=ep.opening_id;
    IF src.id IS NULL OR src.sealed OR NOT ep.sealed OR o.branch_id IS DISTINCT FROM NEW.branch_id
     OR src.variant_id IS DISTINCT FROM NEW.variant_id OR src.snapshot->'balance' IS DISTINCT FROM 'null'::jsonb
     OR NEW.on_hand<>0 OR NEW.reserved<>0 OR NEW.version<>1 THEN
     RAISE EXCEPTION 'only actual empty admission may create zero balance' USING ERRCODE='23514'; END IF;
    PERFORM {s}.inventory_assert_empty_proof(src.epoch_id,src.variant_id,src.created_by_id,src.snapshot,src.id);
    RETURN NEW;
   END IF;
  ELSIF TG_OP='UPDATE' THEN
   IF OLD.cost_admission_id IS DISTINCT FROM NEW.cost_admission_id THEN RAISE EXCEPTION 'balance birth source immutable' USING ERRCODE='23514'; END IF;
  ELSE
   IF OLD.cost_admission_id IS NOT NULL THEN RAISE EXCEPTION 'admitted balance cannot be deleted' USING ERRCODE='23514'; END IF;
  END IF;
 END IF;
 IF TG_TABLE_NAME='inventory_costsetuprevision' THEN new_branch=NEW.branch_id;
 ELSE
  IF TG_OP<>'INSERT' THEN old_branch=OLD.branch_id; END IF;
  IF TG_OP<>'DELETE' THEN new_branch=NEW.branch_id; END IF;
 END IF;
 IF EXISTS(SELECT 1 FROM {s}.inventory_costopening original WHERE original.branch_id IN(old_branch,new_branch)
  AND original.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costopening correction WHERE correction.reverses_id=original.id)) THEN
  RAISE EXCEPTION 'valued branch frozen until source-aware cost movements; correct opening first' USING ERRCODE='23514'; END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF;RETURN NEW;
END $$;
CREATE TRIGGER inventory_empty_admission_guard BEFORE INSERT OR UPDATE OR DELETE ON {s}.inventory_costemptyadmission
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_guard_empty_admission();
CREATE CONSTRAINT TRIGGER inventory_empty_admission_complete AFTER INSERT ON {s}.inventory_costemptyadmission
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.inventory_complete_empty_admission();
'''


def function(sql, name):
    text = sql[sql.index('CREATE FUNCTION {s}.'+name):]
    return text[:text.index('END $$;')+len('END $$;')].replace('CREATE FUNCTION','CREATE OR REPLACE FUNCTION',1)


def prepare(apps, schema_editor):
    s=schema_editor.quote_name(schema_editor.connection.schema_name)
    schema_editor.execute(f'ALTER TABLE {s}.inventory_costpool DISABLE TRIGGER inventory_pool_seed_guard')
    schema_editor.execute(f'ALTER TABLE {s}.inventory_costvalueline DISABLE TRIGGER inventory_value_line_guard')
    schema_editor.execute(f'UPDATE {s}.inventory_costpool p SET variant_id=l.variant_id FROM {s}.inventory_costopeningline l WHERE p.opening_line_id=l.id')
    schema_editor.execute(f'''UPDATE {s}.inventory_costvalueline vl SET reverses_id=original.id
     FROM {s}.inventory_costvalueevent ev JOIN {s}.inventory_costvalueline original ON original.event_id=ev.reverses_id
     WHERE vl.event_id=ev.id AND original.pool_id=vl.pool_id''')
    # PostgreSQL must finish newly assigned deferred FK checks before ALTER.
    schema_editor.execute('SET CONSTRAINTS ALL IMMEDIATE')
    schema_editor.execute(f'ALTER TABLE {s}.inventory_costpool ENABLE TRIGGER inventory_pool_seed_guard')
    schema_editor.execute(f'ALTER TABLE {s}.inventory_costvalueline ENABLE TRIGGER inventory_value_line_guard')
    schema_editor.execute('SET CONSTRAINTS ALL DEFERRED')


def install(apps,schema_editor):
    s=schema_editor.quote_name(schema_editor.connection.schema_name)
    tenant=schema_editor.quote_value(schema_editor.connection.schema_name)
    schema_editor.execute(PROOF_SQL.format(s=s,tenant=tenant))
    schema_editor.execute(EVENT_SQL.format(s=s))
    schema_editor.execute(f'DROP TRIGGER inventory_pool_seed_guard ON {s}.inventory_costpool')
    schema_editor.execute(f'CREATE TRIGGER inventory_pool_seed_guard BEFORE INSERT OR UPDATE OR DELETE ON {s}.inventory_costpool FOR EACH ROW EXECUTE FUNCTION {s}.inventory_guard_cost_pool()')
    for name in ('inventory_assert_empty_proof(uuid,uuid,uuid,jsonb,uuid)','inventory_guard_empty_admission()',
        'inventory_guard_cost_pool()','inventory_complete_empty_admission()'):
        schema_editor.execute(f'REVOKE ALL ON FUNCTION {s}.{name} FROM PUBLIC')


def uninstall(apps,schema_editor):
    Admission=apps.get_model('inventory','CostEmptyAdmission')
    if Admission.objects.exists():
        raise RuntimeError('Cannot downgrade persisted empty admission history; use forward migrations.')
    s=schema_editor.quote_name(schema_editor.connection.schema_name)
    schema_editor.execute(f'DROP TRIGGER inventory_empty_admission_complete ON {s}.inventory_costemptyadmission')
    schema_editor.execute(f'DROP TRIGGER inventory_empty_admission_guard ON {s}.inventory_costemptyadmission')
    schema_editor.execute(f'DROP TRIGGER inventory_pool_seed_guard ON {s}.inventory_costpool')
    old=import_module('inventory.migrations.0013_opening_value_event_guards')
    schema_editor.execute(old.seed_guard().format(s=s))
    schema_editor.execute(f'CREATE TRIGGER inventory_pool_seed_guard BEFORE INSERT OR UPDATE OR DELETE ON {s}.inventory_costpool FOR EACH ROW EXECUTE FUNCTION {s}.inventory_guard_epoch_seed()')
    for name in ('inventory_guard_value_event()','inventory_complete_value_event()'):
        schema_editor.execute(function(old.SQL,name).format(s=s))
    fence=import_module('inventory.migrations.0009_cost_opening_guards').SQL
    schema_editor.execute(function(fence,'inventory_fence_opening_stock()').format(s=s))
    for name in ('inventory_assert_empty_proof(uuid,uuid,uuid,jsonb,uuid)','inventory_guard_empty_admission()',
        'inventory_guard_cost_pool()','inventory_complete_empty_admission()'):
        schema_editor.execute(f'DROP FUNCTION {s}.{name}')


class Migration(migrations.Migration):
    dependencies=[('inventory','0014_empty_coverage_sources')]
    operations=[migrations.RunPython(prepare,migrations.RunPython.noop),
        migrations.AlterField(model_name='costpool',name='variant',field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='catalog.variant')),
        migrations.RunPython(install,uninstall)]
