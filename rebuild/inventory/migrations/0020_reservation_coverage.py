from importlib import import_module
from django.db import migrations, models
import django.db.models.deletion


SQL = r"""
-- Source-history audit lookup must not scan the company's complete audit log per event.
CREATE INDEX inventory_reservation_audit_link ON {s}.access_auditevent(target_id,action,actor_id);
CREATE FUNCTION {s}.inventory_reservation_budget(snap jsonb) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE n bigint;l bigint;p bigint;pending bigint;pl bigint;holds bigint;dh integer;wait bigint;v bigint;
BEGIN
 dh=(CASE WHEN snap->>'kind'='reserve' THEN 1 WHEN (snap->>'held_after')::bigint=0 THEN -1 ELSE 0 END);
 SELECT count(*) INTO n FROM {s}.inventory_costvalueevent WHERE epoch_id=(snap->>'epoch_id')::uuid;
 SELECT count(*) INTO l FROM {s}.inventory_costvalueline vl JOIN {s}.inventory_costvalueevent e ON e.id=vl.event_id WHERE e.epoch_id=(snap->>'epoch_id')::uuid;
 SELECT count(*) INTO p FROM {s}.inventory_costpool WHERE epoch_id=(snap->>'epoch_id')::uuid;
 SELECT count(*) INTO pending FROM {s}.inventory_costvalueevent e WHERE e.epoch_id=(snap->>'epoch_id')::uuid AND e.delivery_id IS NOT NULL AND e.reverses_id IS NULL
  AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
 SELECT count(*) INTO pl FROM {s}.inventory_costvalueline vl JOIN {s}.inventory_costvalueevent e ON e.id=vl.event_id
  WHERE e.epoch_id=(snap->>'epoch_id')::uuid AND e.delivery_id IS NOT NULL AND e.reverses_id IS NULL
  AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
 SELECT count(*) INTO holds FROM {s}.inventory_stockreservation WHERE branch_id=(snap->>'branch_id')::uuid AND held>0;
 IF n+502-p+pending+holds+dh>2000 OR l+1001-p+pl+holds+dh>80000 THEN
  RAISE EXCEPTION 'reservation source correction/release capacity exhausted' USING ERRCODE='23514'; END IF;
 SELECT count(*) INTO holds FROM {s}.inventory_stockreservation WHERE branch_id=(snap->>'branch_id')::uuid AND variant_id=(snap->>'variant_id')::uuid AND held>0;
 SELECT count(*) INTO wait FROM {s}.inventory_costvalueline vl JOIN {s}.inventory_costvalueevent e ON e.id=vl.event_id
  WHERE vl.pool_id=(snap->>'pool_id')::uuid AND e.delivery_id IS NOT NULL AND e.reverses_id IS NULL
  AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
 IF (snap->>'pool_version')::bigint+2+wait+holds+dh>2147483647 THEN
  RAISE EXCEPTION 'pool release/retirement version capacity exhausted' USING ERRCODE='23514'; END IF;
 SELECT count(*) INTO wait FROM {s}.inventory_costdeliveryallocation a JOIN {s}.inventory_costvalueline vl ON vl.id=a.value_line_id
  JOIN {s}.inventory_costvalueevent e ON e.id=vl.event_id WHERE vl.pool_id=(snap->>'pool_id')::uuid AND e.reverses_id IS NULL
  AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
 IF (snap->>'balance_version')::bigint+1+wait+holds+dh>2147483647
  OR (snap->>'reservation_version_after')::bigint+(CASE WHEN (snap->>'held_after')::bigint>0 THEN 1 ELSE 0 END)>2147483647 THEN
  RAISE EXCEPTION 'physical/reservation release version capacity exhausted' USING ERRCODE='23514'; END IF;
 IF snap->'position'<>'null'::jsonb THEN
  SELECT count(*) INTO holds FROM {s}.inventory_stockreservation WHERE position_id=(snap->'position'->>'id')::uuid AND held>0;
  SELECT count(*) INTO wait FROM {s}.inventory_costdeliveryallocation a JOIN {s}.sales_saledeliveryline dl ON dl.id=a.delivery_line_id
   JOIN {s}.inventory_stockmovement m ON m.reservation_event_id=dl.stock_event_id
   JOIN {s}.inventory_costvalueline vl ON vl.id=a.value_line_id JOIN {s}.inventory_costvalueevent e ON e.id=vl.event_id
   WHERE m.position_id=(snap->'position'->>'id')::uuid AND e.reverses_id IS NULL
   AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
  IF (snap->'position'->>'version')::bigint+1+wait+holds+dh>2147483647 THEN
   RAISE EXCEPTION 'position release version capacity exhausted' USING ERRCODE='23514'; END IF;
 END IF;
END $$;

CREATE FUNCTION {s}.inventory_check_reservation_plan(data jsonb) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE snap jsonb;ep record;p record;b record;sr record;sp record;cv record;kind text;amount bigint;sgn integer;wanted jsonb;
BEGIN
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 snap=data->'reservation_snapshot';kind=snap->>'kind';amount=(snap->>'amount')::bigint;sgn=(CASE WHEN kind='reserve' THEN 1 ELSE -1 END);
 SELECT * INTO ep FROM {s}.inventory_costepoch WHERE id=(data->>'epoch_id')::uuid;
 IF jsonb_typeof(snap) IS DISTINCT FROM 'object' OR ep.id IS NULL OR NOT ep.sealed OR (data->>'sealed')::boolean
  OR kind IS NULL OR kind NOT IN('reserve','release') OR amount IS NULL OR amount NOT BETWEEN 1 AND 1000000
  OR data->>'reservation_event_id' IS DISTINCT FROM snap->>'event_id' OR data->>'created_by_id' IS DISTINCT FROM snap->>'actor_id'
  OR data->>'epoch_id' IS DISTINCT FROM snap->>'epoch_id' OR data->>'reverses_id' IS NOT NULL
  OR data->>'delivery_snapshot' IS NOT NULL
  OR (data->>'operation_key')::uuid='00000000-0000-0000-0000-000000000000'::uuid
  OR (snap->>'operation_key')::uuid='00000000-0000-0000-0000-000000000000'::uuid
  OR snap->>'company_id' IS DISTINCT FROM (SELECT id::text FROM public.directory_company WHERE schema_name=TENANT_NAME)
  OR snap->>'branch_id' IS DISTINCT FROM (SELECT branch_id::text FROM {s}.inventory_costopening WHERE id=ep.opening_id)
  OR EXISTS(SELECT 1 FROM {s}.inventory_reservationevent WHERE id=(snap->>'event_id')::uuid)
 THEN RAISE EXCEPTION 'invalid reservation cost source plan' USING ERRCODE='23514'; END IF;
 PERFORM {s}.inventory_assert_current_book(ep.id,NULL,NULL);
 SELECT * INTO p FROM {s}.inventory_costpool WHERE id=(snap->>'pool_id')::uuid;
 SELECT * INTO b FROM {s}.inventory_stockbalance WHERE id=p.balance_id;
 SELECT v.*,pr.kind,pr.name AS product_name,pr.active AS product_active INTO cv FROM {s}.catalog_variant v JOIN {s}.catalog_product pr ON pr.id=v.product_id WHERE v.id=p.variant_id;
 IF p.id IS NULL OR p.epoch_id<>ep.id OR p.variant_id::text IS DISTINCT FROM snap->>'variant_id'
  OR b.id IS NULL OR b.id IS DISTINCT FROM (snap->>'balance_id')::bigint OR b.branch_id::text IS DISTINCT FROM snap->>'branch_id'
  OR p.quantity IS DISTINCT FROM (snap->>'quantity')::bigint OR p.value IS DISTINCT FROM (snap->>'value')::numeric
  OR p.version IS DISTINCT FROM (snap->>'pool_version')::integer OR p.balance_version IS DISTINCT FROM (snap->>'balance_version')::integer
  OR p.reserved IS DISTINCT FROM (snap->>'reserved')::bigint OR p.quantity<>b.on_hand OR p.reserved<>b.reserved OR p.balance_version<>b.version
  OR (snap->>'reserved_after')::bigint IS DISTINCT FROM b.reserved+sgn*amount
  OR (snap->>'reserved_after')::bigint NOT BETWEEN 0 AND b.on_hand
 THEN RAISE EXCEPTION 'reservation current coverage mismatch' USING ERRCODE='23514'; END IF;
 IF kind='reserve' THEN
  IF NOT cv.active OR NOT cv.product_active OR cv.kind NOT IN('stock_lens','frame','accessory','contact_lens','device')
   OR EXISTS(SELECT 1 FROM {s}.inventory_stockreservation WHERE id=(snap->>'reservation_id')::uuid)
   OR snap->'reservation_before' IS DISTINCT FROM 'null'::jsonb
   OR (snap->>'reservation_quantity')::bigint IS DISTINCT FROM amount
   OR (snap->>'held_after')::bigint IS DISTINCT FROM amount OR (snap->>'issued_after')::bigint IS DISTINCT FROM 0
   OR (snap->>'released_after')::bigint IS DISTINCT FROM 0 OR (snap->>'reservation_version_after')::integer IS DISTINCT FROM 1
   OR (snap->'variant_snapshot'->>'sku') IS DISTINCT FROM cv.sku OR snap->'variant_snapshot'->>'product' IS DISTINCT FROM cv.product_name
   OR snap->'variant_snapshot'->>'unit' IS DISTINCT FROM cv.unit OR snap->'variant_snapshot'->'specifications' IS DISTINCT FROM cv.specifications
   OR snap->>'reference' IS NULL OR length(snap->>'reference')>100
  THEN RAISE EXCEPTION 'invalid initial reservation source' USING ERRCODE='23514'; END IF;
 ELSE
  SELECT * INTO sr FROM {s}.inventory_stockreservation WHERE id=(snap->>'reservation_id')::uuid;
  IF sr.id IS NULL OR sr.cancelled OR sr.branch_id<>b.branch_id OR sr.variant_id<>p.variant_id OR sr.held<amount
   OR EXISTS(SELECT 1 FROM {s}.sales_orderhold WHERE reservation_id=sr.id)
   OR snap->'reservation_before' IS DISTINCT FROM jsonb_build_object('version',sr.version,'held',sr.held,'issued',sr.issued,'released',sr.released)
   OR (snap->>'reservation_quantity')::bigint IS DISTINCT FROM sr.quantity
   OR (snap->>'held_after')::bigint IS DISTINCT FROM sr.held-amount OR (snap->>'issued_after')::bigint IS DISTINCT FROM sr.issued
   OR (snap->>'released_after')::bigint IS DISTINCT FROM sr.released+amount
   OR (snap->>'reservation_version_after')::bigint IS DISTINCT FROM sr.version::bigint+1
   OR snap->>'reference' IS DISTINCT FROM sr.reference OR snap->'variant_snapshot' IS DISTINCT FROM sr.variant_snapshot
   OR sr.position_id::text IS DISTINCT FROM snap->'position'->>'id'
  THEN RAISE EXCEPTION 'invalid reservation release source' USING ERRCODE='23514'; END IF;
 END IF;
 IF cv.kind IN('contact_lens','device') THEN
  SELECT * INTO sp FROM {s}.inventory_stockposition WHERE id=(snap->'position'->>'id')::uuid;
  IF sp.id IS NULL OR sp.branch_id<>b.branch_id OR sp.variant_id<>p.variant_id
   OR ((cv.kind='contact_lens')<>(sp.lot_id IS NOT NULL))
   OR EXISTS(SELECT 1 FROM {s}.inventory_stocklot WHERE id=sp.lot_id AND variant_id<>p.variant_id)
   OR snap->'position' IS DISTINCT FROM jsonb_build_object('id',sp.id::text,'version',sp.version,'on_hand',sp.on_hand,'reserved',sp.reserved)
   OR sp.reserved+sgn*amount NOT BETWEEN 0 AND sp.on_hand
   OR (kind='reserve' AND EXISTS(SELECT 1 FROM {s}.inventory_stocklot WHERE id=sp.lot_id AND expires_on<(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Riyadh')::date))
  THEN RAISE EXCEPTION 'reservation tracking coverage mismatch' USING ERRCODE='23514'; END IF;
 ELSE
  IF snap->'position' IS DISTINCT FROM 'null'::jsonb THEN RAISE EXCEPTION 'unexpected reservation identity' USING ERRCODE='23514'; END IF;
 END IF;
 IF kind='reserve' THEN
  wanted=jsonb_build_object('sku',cv.sku,'product',cv.product_name,'unit',cv.unit,'specifications',cv.specifications,
   'unit_label',CASE WHEN cv.unit='piece' AND cv.kind='stock_lens' THEN 'عدسة واحدة' WHEN cv.unit='piece' THEN 'قطعة واحدة'
    WHEN cv.unit='pair' THEN 'زوج عدسات' WHEN cv.unit='box' THEN 'علبة' END);
  IF snap->'position'<>'null'::jsonb THEN
   wanted=wanted||jsonb_build_object('tracking',CASE WHEN sp.lot_id IS NOT NULL THEN
    (SELECT jsonb_build_object('lot',code,'expires_on',expires_on::text) FROM {s}.inventory_stocklot WHERE id=sp.lot_id)
    ELSE jsonb_build_object('serial',sp.serial) END);
  END IF;
  IF snap->'variant_snapshot' IS DISTINCT FROM wanted THEN RAISE EXCEPTION 'reservation catalog snapshot mismatch' USING ERRCODE='23514';END IF;
 END IF;
 PERFORM {s}.inventory_reservation_budget(snap);
END $$;

CREATE FUNCTION {s}.inventory_reservation_allowed(tab text,op text,oldj jsonb,newj jsonb) RETURNS boolean
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE ev record;snap jsonb;sgn integer;amount bigint;
BEGIN
 FOR ev IN SELECT * FROM {s}.inventory_costvalueevent WHERE reservation_event_id IS NOT NULL AND NOT sealed LOOP
  snap=ev.reservation_snapshot;sgn=(CASE WHEN snap->>'kind'='reserve' THEN 1 ELSE -1 END);amount=(snap->>'amount')::bigint;
  IF tab IN('inventory_stockbalance','inventory_stockposition') AND op='UPDATE' THEN
   IF (oldj-ARRAY['reserved','version']) IS DISTINCT FROM (newj-ARRAY['reserved','version']) THEN CONTINUE; END IF;
   IF tab='inventory_stockbalance' THEN
    IF newj->>'id' IS DISTINCT FROM snap->>'balance_id' OR oldj->>'version' IS DISTINCT FROM snap->>'balance_version'
     OR oldj->>'reserved' IS DISTINCT FROM snap->>'reserved' THEN CONTINUE; END IF;
   ELSE
    IF newj->>'id' IS DISTINCT FROM snap->'position'->>'id' OR oldj->>'version' IS DISTINCT FROM snap->'position'->>'version'
     OR oldj->>'reserved' IS DISTINCT FROM snap->'position'->>'reserved' THEN CONTINUE; END IF;
   END IF;
   IF (newj->>'version')::bigint=(oldj->>'version')::bigint+1 AND (newj->>'reserved')::bigint=(oldj->>'reserved')::bigint+sgn*amount THEN RETURN true; END IF;
  ELSIF tab='inventory_stockreservation' AND newj->>'id'=snap->>'reservation_id' THEN
   IF (snap->>'kind'='reserve' AND op='INSERT' AND newj->>'branch_id'=snap->>'branch_id' AND newj->>'variant_id'=snap->>'variant_id'
     AND newj->>'position_id' IS NOT DISTINCT FROM snap->'position'->>'id' AND newj->>'created_by_id'=snap->>'actor_id'
     AND newj->>'reference'=snap->>'reference' AND newj->'variant_snapshot'=snap->'variant_snapshot'
     AND (newj->>'quantity')::bigint=(snap->>'reservation_quantity')::bigint)
    OR (snap->>'kind'='release' AND op='UPDATE'
     AND oldj-ARRAY['held','released','version']=newj-ARRAY['held','released','version']
     AND snap->'reservation_before'=jsonb_build_object('version',(oldj->>'version')::integer,'held',(oldj->>'held')::bigint,'issued',(oldj->>'issued')::bigint,'released',(oldj->>'released')::bigint)) THEN
    IF (newj->>'version')::integer=(snap->>'reservation_version_after')::integer AND NOT (newj->>'cancelled')::boolean
     AND (newj->>'held')::bigint=(snap->>'held_after')::bigint AND (newj->>'issued')::bigint=(snap->>'issued_after')::bigint
     AND (newj->>'released')::bigint=(snap->>'released_after')::bigint THEN RETURN true; END IF;
   END IF;
  ELSIF tab='inventory_reservationevent' AND op='INSERT' AND newj->>'id'=ev.reservation_event_id::text
   AND newj->>'reservation_id'=snap->>'reservation_id' AND newj->>'kind'=snap->>'kind'
   AND (newj->>'quantity')::bigint=amount AND (newj->>'version')::integer=(snap->>'reservation_version_after')::integer
   AND (newj->>'held_after')::bigint=(snap->>'held_after')::bigint AND (newj->>'issued_after')::bigint=(snap->>'issued_after')::bigint
   AND (newj->>'released_after')::bigint=(snap->>'released_after')::bigint AND newj->>'reverses_id' IS NULL
   AND newj->>'operation_key'=snap->>'operation_key' AND newj->>'payload_digest'=snap->>'payload_digest'
   AND newj->>'reason'=snap->>'reason' AND newj->>'created_by_id'=ev.created_by_id::text THEN RETURN true;
  END IF;
 END LOOP;
 RETURN false;
END $$;

CREATE FUNCTION {s}.inventory_assert_reservation_history(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE ev record;src record;vl record;snap jsonb;
BEGIN
 SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=target;
 snap=ev.reservation_snapshot;
 SELECT * INTO src FROM {s}.inventory_reservationevent WHERE id=ev.reservation_event_id;
 SELECT * INTO vl FROM {s}.inventory_costvalueline WHERE event_id=target;
 IF src.id IS NULL OR vl.id IS NULL OR (SELECT count(*) FROM {s}.inventory_costvalueline WHERE event_id=target)<>1
  OR src.id::text IS DISTINCT FROM snap->>'event_id' OR src.reservation_id::text IS DISTINCT FROM snap->>'reservation_id'
  OR src.kind IS DISTINCT FROM snap->>'kind' OR src.quantity IS DISTINCT FROM (snap->>'amount')::bigint
  OR src.created_by_id IS DISTINCT FROM ev.created_by_id OR src.created_by_id::text IS DISTINCT FROM snap->>'actor_id'
  OR src.operation_key::text IS DISTINCT FROM snap->>'operation_key' OR src.payload_digest IS DISTINCT FROM snap->>'payload_digest'
  OR src.reason IS DISTINCT FROM snap->>'reason' OR src.reverses_id IS NOT NULL
  OR src.version IS DISTINCT FROM (snap->>'reservation_version_after')::integer
  OR src.held_after IS DISTINCT FROM (snap->>'held_after')::bigint OR src.issued_after IS DISTINCT FROM (snap->>'issued_after')::bigint
  OR src.released_after IS DISTINCT FROM (snap->>'released_after')::bigint
  OR vl.reservation_event_id IS DISTINCT FROM src.id OR vl.pool_id::text IS DISTINCT FROM snap->>'pool_id'
  OR vl.source_line_id IS NOT NULL OR vl.empty_source_id IS NOT NULL OR vl.delivery_id IS NOT NULL OR vl.reverses_id IS NOT NULL
  OR vl.before_quantity IS DISTINCT FROM (snap->>'quantity')::bigint OR vl.after_quantity IS DISTINCT FROM vl.before_quantity
  OR vl.before_value IS DISTINCT FROM (snap->>'value')::numeric OR vl.after_value IS DISTINCT FROM vl.before_value
  OR vl.before_version IS DISTINCT FROM (snap->>'pool_version')::integer OR vl.after_version::bigint<>vl.before_version::bigint+1
  OR EXISTS(SELECT 1 FROM {s}.inventory_stockmovement WHERE reservation_event_id=src.id)
  OR EXISTS(SELECT 1 FROM {s}.finance_journalentry WHERE cost_delivery_id=ev.id)
  OR NOT EXISTS(SELECT 1 FROM {s}.access_auditevent WHERE actor_id=ev.created_by_id AND target_id=src.id::text AND action='stock.'||src.kind)
 THEN RAISE EXCEPTION 'reservation source history mismatch' USING ERRCODE='23514'; END IF;
END $$;

CREATE FUNCTION {s}.inventory_complete_reservation_value(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE ev record;snap jsonb;sr record;b record;p record;sp record;
BEGIN
 SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=target;
 IF ev.sealed THEN RETURN; END IF;
 PERFORM {s}.inventory_assert_reservation_history(target);snap=ev.reservation_snapshot;
 SELECT * INTO sr FROM {s}.inventory_stockreservation WHERE id=(snap->>'reservation_id')::uuid;
 SELECT * INTO p FROM {s}.inventory_costpool WHERE id=(snap->>'pool_id')::uuid;
 SELECT * INTO b FROM {s}.inventory_stockbalance WHERE id=p.balance_id;
 IF sr.id IS NULL OR sr.cancelled OR sr.quantity IS DISTINCT FROM (snap->>'reservation_quantity')::bigint
  OR sr.branch_id::text IS DISTINCT FROM snap->>'branch_id' OR sr.variant_id IS DISTINCT FROM p.variant_id
  OR sr.position_id::text IS DISTINCT FROM snap->'position'->>'id'
  OR sr.reference IS DISTINCT FROM snap->>'reference' OR sr.variant_snapshot IS DISTINCT FROM snap->'variant_snapshot'
  OR sr.version IS DISTINCT FROM (snap->>'reservation_version_after')::integer OR sr.held IS DISTINCT FROM (snap->>'held_after')::bigint
  OR sr.issued IS DISTINCT FROM (snap->>'issued_after')::bigint OR sr.released IS DISTINCT FROM (snap->>'released_after')::bigint
  OR b.on_hand IS DISTINCT FROM p.quantity OR b.reserved IS DISTINCT FROM (snap->>'reserved_after')::bigint
  OR b.version::bigint IS DISTINCT FROM (snap->>'balance_version')::bigint+1
 THEN RAISE EXCEPTION 'reservation source physical completion mismatch' USING ERRCODE='23514'; END IF;
 IF snap->'position'<>'null'::jsonb THEN
  SELECT * INTO sp FROM {s}.inventory_stockposition WHERE id=(snap->'position'->>'id')::uuid;
  IF sp.id IS NULL OR sp.version::bigint IS DISTINCT FROM (snap->'position'->>'version')::bigint+1
   OR sp.on_hand IS DISTINCT FROM (snap->'position'->>'on_hand')::bigint
   OR sp.reserved IS DISTINCT FROM (snap->'position'->>'reserved')::bigint+(CASE WHEN snap->>'kind'='reserve' THEN 1 ELSE -1 END)*(snap->>'amount')::bigint
  THEN RAISE EXCEPTION 'reservation tracked completion mismatch' USING ERRCODE='23514'; END IF;
 END IF;
 UPDATE {s}.inventory_costpool SET version=version+1,reserved=b.reserved,balance_version=b.version WHERE id=p.id;
 UPDATE {s}.inventory_costvalueevent SET sealed=true WHERE id=target;
END $$;

CREATE FUNCTION {s}.inventory_protect_reservation_history() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 IF TG_TABLE_NAME='inventory_stockmovement' THEN
  IF EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent WHERE reservation_event_id=NEW.reservation_event_id) THEN
   RAISE EXCEPTION 'neutral reservation cannot acquire a late stock movement' USING ERRCODE='23514'; END IF;
  RETURN NEW;
 END IF;
 IF EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent WHERE reservation_event_id=OLD.id) THEN
  RAISE EXCEPTION 'valued reservation source immutable' USING ERRCODE='23514'; END IF;
 IF TG_OP='DELETE' THEN RETURN OLD;END IF;RETURN NEW;
END $$;
CREATE TRIGGER inventory_valued_reservation_history BEFORE UPDATE OR DELETE ON {s}.inventory_reservationevent
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_protect_reservation_history();
CREATE TRIGGER inventory_neutral_movement_fence BEFORE INSERT ON {s}.inventory_stockmovement
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_protect_reservation_history();
"""

EVENT_BRANCH = r"""
 IF TG_TABLE_NAME='inventory_costvalueevent' THEN
  IF NEW.reservation_event_id IS NOT NULL THEN
   PERFORM {s}.inventory_check_reservation_plan(to_jsonb(NEW));RETURN NEW;
  ELSIF NEW.reservation_snapshot IS NOT NULL THEN RAISE EXCEPTION 'unexpected reservation snapshot' USING ERRCODE='23514';END IF;
 ELSE
  SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=NEW.event_id;
  IF ev.reservation_event_id IS NOT NULL THEN
   SELECT * INTO pool_row FROM {s}.inventory_costpool WHERE id=NEW.pool_id;
   IF ev.sealed OR NEW.reservation_event_id IS DISTINCT FROM ev.reservation_event_id OR pool_row.epoch_id<>ev.epoch_id
    OR NEW.pool_id::text IS DISTINCT FROM ev.reservation_snapshot->>'pool_id'
    OR NEW.reverses_id IS NOT NULL OR NEW.source_line_id IS NOT NULL OR NEW.empty_source_id IS NOT NULL OR NEW.delivery_id IS NOT NULL
    OR NEW.before_quantity<>pool_row.quantity OR NEW.after_quantity<>pool_row.quantity
    OR NEW.before_value<>pool_row.value OR NEW.after_value<>pool_row.value
    OR NEW.before_version<>pool_row.version OR NEW.after_version::bigint<>pool_row.version::bigint+1 THEN
    RAISE EXCEPTION 'reservation value line mismatch' USING ERRCODE='23514';END IF;
   RETURN NEW;
  ELSIF NEW.reservation_event_id IS NOT NULL THEN RAISE EXCEPTION 'reservation line has wrong event' USING ERRCODE='23514';END IF;
 END IF;
"""

POOL_BRANCH=r"""
  IF pg_trigger_depth()>1 AND NEW.quantity=OLD.quantity AND NEW.value=OLD.value AND NEW.version::bigint=OLD.version::bigint+1
   AND (to_jsonb(OLD)-ARRAY['version','reserved','balance_version'])=(to_jsonb(NEW)-ARRAY['version','reserved','balance_version'])
   AND EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent e JOIN {s}.inventory_costvalueline l ON l.event_id=e.id
    WHERE NOT e.sealed AND e.reservation_event_id IS NOT NULL AND l.pool_id=OLD.id
     AND l.before_version=OLD.version AND l.after_version=NEW.version AND l.before_quantity=OLD.quantity AND l.before_value=OLD.value
     AND (e.reservation_snapshot->>'reserved_after')::bigint=NEW.reserved
     AND (e.reservation_snapshot->>'balance_version')::bigint+1=NEW.balance_version)
  THEN RETURN NEW;END IF;
"""


def install(apps,editor):
    previous=import_module('inventory.migrations.0019_current_book_lifecycle')
    daily=import_module('inventory.migrations.0018_delivery_source_guards')
    s=editor.quote_name(editor.connection.schema_name)
    editor.execute(SQL.replace('{s}',s).replace('TENANT_NAME',editor.quote_value(editor.connection.schema_name)))
    proof,event,complete,pool=previous.statements()
    marker=" IF NEW.delivery_id IS NOT NULL THEN"
    assert marker in event
    event=event.replace(marker,EVENT_BRANCH+marker,1)
    complete=complete.replace(' IF ev.sealed THEN RETURN NULL; END IF;',' IF ev.sealed THEN RETURN NULL; END IF;\n IF ev.reservation_event_id IS NOT NULL THEN PERFORM {s}.inventory_complete_reservation_value(ev.id);RETURN NULL;END IF;',1)
    pool=pool.replace(" IF TG_OP='UPDATE' THEN"," IF TG_OP='UPDATE' THEN\n"+POOL_BRANCH,1)
    for definition in (event,complete,pool):editor.execute(definition.format(s=s))
    neutral=" IF {s}.inventory_reservation_allowed(TG_TABLE_NAME,TG_OP,to_jsonb(OLD),to_jsonb(NEW)) THEN RETURN NEW; END IF;\n"
    guard=daily.function(daily.SQL,'inventory_guard_delivery_reservation',prefix='CREATE FUNCTION').replace('CREATE FUNCTION','CREATE OR REPLACE FUNCTION',1)
    guard=guard.replace(' oldj=to_jsonb(OLD);newj=to_jsonb(NEW);',neutral+' oldj=to_jsonb(OLD);newj=to_jsonb(NEW);',1)
    editor.execute(guard.format(s=s))
    base=import_module('inventory.migrations.0015_empty_coverage_guards')
    fence=daily.function(base.EVENT_SQL,'inventory_fence_opening_stock')
    marker=' IF EXISTS(SELECT 1 FROM {s}.inventory_costopening original'
    fence=fence.replace(marker,neutral+" IF {s}.inventory_delivery_stock_allowed(TG_TABLE_NAME,TG_OP,to_jsonb(OLD),to_jsonb(NEW)) THEN RETURN NEW; END IF;\n"+marker,1)
    editor.execute(fence.format(s=s))
    current=previous.SQL[previous.SQL.index('CREATE FUNCTION {s}.inventory_assert_current_book'):]
    current=current.replace('CREATE FUNCTION','CREATE OR REPLACE FUNCTION',1)
    current=current.replace(' net=opening.total;'," FOR ev IN SELECT id FROM {s}.inventory_costvalueevent WHERE epoch_id=ep.id AND reservation_event_id IS NOT NULL LOOP\n  PERFORM {s}.inventory_assert_reservation_history(ev.id);\n END LOOP;\n net=opening.total;",1)
    current=current.replace(' IF cnt+501-pools+pending>2000 OR lines+1000-pools+pending_lines>80000 THEN'," SELECT count(*) INTO pending_lines FROM {s}.inventory_stockreservation WHERE branch_id=opening.branch_id AND held>0 AND closing_source IS NULL;\n IF cnt+501-pools+pending+pending_lines>2000 OR lines+1000-pools+(SELECT count(*) FROM {s}.inventory_costvalueline l JOIN {s}.inventory_costvalueevent e ON e.id=l.event_id WHERE e.epoch_id=ep.id AND e.delivery_id IS NOT NULL AND e.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id))+pending_lines>80000 THEN")
    editor.execute(current.replace('{s}',s))
    # Every delivery also retains slots for still-held reservation releases.
    plan=daily.function(daily.SQL,'inventory_check_delivery_plan',prefix='CREATE FUNCTION').replace('CREATE FUNCTION','CREATE OR REPLACE FUNCTION',1)
    plan=plan.replace('TG_SCHEMA_PLACEHOLDER',editor.quote_value(editor.connection.schema_name))
    count='(SELECT count(*) FROM {s}.inventory_stockreservation WHERE branch_id=op.branch_id AND held>0)'
    plan=plan.replace('+501-(SELECT count(*) FROM {s}.inventory_costpool WHERE epoch_id=ep.id)', '+501-(SELECT count(*) FROM {s}.inventory_costpool WHERE epoch_id=ep.id)+'+count)
    # Reserve one value-line per future full release as well.
    plan=plan.replace('+1000-(SELECT count(*) FROM {s}.inventory_costpool WHERE epoch_id=ep.id)', '+1000-(SELECT count(*) FROM {s}.inventory_costpool WHERE epoch_id=ep.id)+'+count)
    editor.execute(plan.format(s=s))
    versions=previous.SQL[previous.SQL.index('CREATE FUNCTION {s}.inventory_check_delivery_versions'):previous.SQL.index('CREATE FUNCTION {s}.inventory_assert_current_book')]
    versions=versions.replace('CREATE FUNCTION','CREATE OR REPLACE FUNCTION',1)
    held="(SELECT count(*) FROM {s}.inventory_stockreservation WHERE branch_id=(snap->>'branch_id')::uuid AND held>0 AND variant_id=(g->>'variant_id')::uuid)-(CASE WHEN direction=-1 THEN (SELECT count(*) FROM jsonb_array_elements(snap->'rows') x WHERE x->>'variant_id'=g->>'variant_id' AND x->>'quantity'=x->>'held') ELSE 0 END)"
    versions=versions.replace('waiting,1,direction,1)', 'waiting,1,direction,1+'+held+')')
    versions=versions.replace("(g->>'stock_line_count')::bigint,direction,0)","(g->>'stock_line_count')::bigint,direction,"+held+')')
    versions=versions.replace("(r->>'reservation_version')::bigint,waiting,1,direction,0)","(r->>'reservation_version')::bigint,waiting,1,direction,(CASE WHEN (r->>'held')::bigint-(CASE WHEN direction=-1 THEN (r->>'quantity')::bigint ELSE 0 END)>0 THEN 1 ELSE 0 END))")
    held_position="(SELECT count(*) FROM {s}.inventory_stockreservation WHERE position_id=position_group.id::uuid AND held>0)-(CASE WHEN direction=-1 THEN (SELECT count(*) FROM jsonb_array_elements(snap->'rows') x WHERE x->>'position_id'=position_group.id AND x->>'quantity'=x->>'held') ELSE 0 END)"
    versions=versions.replace('position_group.steps,direction,0)', 'position_group.steps,direction,'+held_position+')')
    editor.execute(versions.replace('{s}',s))
    for signature in ('inventory_reservation_budget(jsonb)','inventory_check_reservation_plan(jsonb)',
        'inventory_reservation_allowed(text,text,jsonb,jsonb)','inventory_assert_reservation_history(uuid)',
        'inventory_complete_reservation_value(uuid)','inventory_protect_reservation_history()'):
        editor.execute(f'REVOKE ALL ON FUNCTION {s}.{signature} FROM PUBLIC')


def uninstall(apps,editor):
    Event=apps.get_model('inventory','CostValueEvent')
    if (Event.objects.filter(reservation_event_id__isnull=False).exists()
        or Event.objects.filter(delivery_id__isnull=False).exists()
        or apps.get_model('inventory','CostDeliveryAllocation').objects.exists()
        or Event.objects.filter(source__reverses__isnull=False,lines__before_version__gt=1).exists()):
        raise RuntimeError('Refuse lossy lifecycle downgrade with reservation/delivery history')
    previous=import_module('inventory.migrations.0019_current_book_lifecycle')
    daily=import_module('inventory.migrations.0018_delivery_source_guards')
    base=import_module('inventory.migrations.0015_empty_coverage_guards')
    s=editor.quote_name(editor.connection.schema_name)
    proof,event,complete,pool=previous.statements()
    for definition in (event,complete,pool):editor.execute(definition.format(s=s))
    for name in ('inventory_guard_delivery_reservation','inventory_check_delivery_plan'):
        definition=daily.function(daily.SQL,name,prefix='CREATE FUNCTION').replace('CREATE FUNCTION','CREATE OR REPLACE FUNCTION',1)
        definition=definition.replace('TG_SCHEMA_PLACEHOLDER',editor.quote_value(editor.connection.schema_name))
        editor.execute(definition.format(s=s))
    fence=daily.function(base.EVENT_SQL,'inventory_fence_opening_stock')
    marker=' IF EXISTS(SELECT 1 FROM {s}.inventory_costopening original'
    fence=fence.replace(marker," IF {s}.inventory_delivery_stock_allowed(TG_TABLE_NAME,TG_OP,to_jsonb(OLD),to_jsonb(NEW)) THEN RETURN NEW; END IF;\n"+marker,1)
    editor.execute(fence.format(s=s))
    for name in ('inventory_check_delivery_versions','inventory_assert_current_book'):
        definition=daily.function(previous.SQL,name,prefix='CREATE FUNCTION').replace('CREATE FUNCTION','CREATE OR REPLACE FUNCTION',1)
        editor.execute(definition.replace('{s}',s))
    editor.execute(f'DROP TRIGGER inventory_valued_reservation_history ON {s}.inventory_reservationevent')
    editor.execute(f'DROP TRIGGER inventory_neutral_movement_fence ON {s}.inventory_stockmovement')
    editor.execute(f'DROP INDEX {s}.inventory_reservation_audit_link')
    for signature in ('inventory_reservation_budget(jsonb)','inventory_check_reservation_plan(jsonb)',
        'inventory_reservation_allowed(text,text,jsonb,jsonb)','inventory_assert_reservation_history(uuid)',
        'inventory_complete_reservation_value(uuid)','inventory_protect_reservation_history()'):
        editor.execute(f'DROP FUNCTION {s}.{signature}')


class Migration(migrations.Migration):
    dependencies=[('inventory','0019_current_book_lifecycle')]
    operations=[
        migrations.AddField(model_name='costvalueevent',name='reservation_event',field=models.OneToOneField(null=True,on_delete=django.db.models.deletion.PROTECT,related_name='cost_event',to='inventory.reservationevent')),
        migrations.AddField(model_name='costvalueevent',name='reservation_snapshot',field=models.JSONField(null=True)),
        migrations.AddField(model_name='costvalueline',name='reservation_event',field=models.OneToOneField(null=True,on_delete=django.db.models.deletion.PROTECT,related_name='cost_line',to='inventory.reservationevent')),
        migrations.RemoveConstraint(model_name='costvalueevent',name='inventory_value_event_one_source'),
        migrations.AddConstraint(model_name='costvalueevent',constraint=models.CheckConstraint(condition=(models.Q(source__isnull=False,empty_source__isnull=True,delivery__isnull=True)|models.Q(source__isnull=True,empty_source__isnull=False,delivery__isnull=True)|models.Q(source__isnull=True,empty_source__isnull=True,delivery__isnull=False))&models.Q(reservation_event__isnull=True)|models.Q(source__isnull=True,empty_source__isnull=True,delivery__isnull=True,reservation_event__isnull=False),name='inventory_value_event_one_source')),
        migrations.RemoveConstraint(model_name='costvalueline',name='inventory_value_line_one_source'),
        migrations.AddConstraint(model_name='costvalueline',constraint=models.CheckConstraint(condition=(models.Q(source_line__isnull=False,empty_source__isnull=True,delivery__isnull=True)|models.Q(source_line__isnull=True,empty_source__isnull=False,delivery__isnull=True)|models.Q(source_line__isnull=True,empty_source__isnull=True,delivery__isnull=False))&models.Q(reservation_event__isnull=True)|models.Q(source_line__isnull=True,empty_source__isnull=True,delivery__isnull=True,reservation_event__isnull=False),name='inventory_value_line_one_source')),
        migrations.AddConstraint(model_name='costvalueevent',constraint=models.CheckConstraint(condition=models.Q(reservation_event__isnull=True,reservation_snapshot__isnull=True)|models.Q(reservation_event__isnull=False,reservation_snapshot__isnull=False),name='inventory_reservation_snapshot')),
        migrations.AddIndex(model_name='costvalueevent',index=models.Index(fields=['reservation_event'],condition=models.Q(reservation_event__isnull=False,sealed=False),name='inventory_pending_reservation')),
        migrations.RunPython(install,uninstall),
    ]
