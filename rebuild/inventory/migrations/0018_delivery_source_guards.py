from importlib import import_module
from django.db import migrations

STOCK_SQL = r"""
CREATE FUNCTION {s}.inventory_delivery_stock_allowed(tab text,op text,before_row jsonb,after_row jsonb)
RETURNS boolean LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
#variable_conflict use_column
DECLARE leg record;r jsonb;g jsonb;snap jsonb;prior_qty bigint;prior_count integer;sgn integer;q bigint;v bigint;held bigint;
BEGIN
 IF NOT ((tab IN('inventory_stockbalance','inventory_stockposition') AND op='UPDATE') OR (tab='inventory_stockmovement' AND op='INSERT')) THEN RETURN false; END IF;
 FOR leg IN SELECT l.*,e.kind,e.quantity AS event_quantity,e.created_by_id,ev.created_by_id AS actor,ev.delivery_snapshot,
  d.reverses_id FROM {s}.inventory_costvalueevent ev JOIN {s}.sales_saledelivery d ON d.id=ev.delivery_id
  JOIN {s}.sales_saledeliveryline l ON l.delivery_id=d.id JOIN {s}.inventory_costdeliveryallocation a ON a.delivery_line_id=l.id
  JOIN {s}.inventory_reservationevent e ON e.id=l.stock_event_id WHERE NOT ev.sealed AND ev.delivery_id IS NOT NULL LOOP
  snap=leg.delivery_snapshot;sgn=(CASE WHEN leg.reverses_id IS NULL THEN -1 ELSE 1 END);
  SELECT x INTO r FROM jsonb_array_elements(snap->'rows') x WHERE (x->>'position')::integer=leg.position;
  SELECT x INTO g FROM jsonb_array_elements(snap->'pools') x WHERE x->>'variant_id'=r->>'variant_id';
  IF leg.created_by_id<>leg.actor OR leg.event_quantity<>leg.quantity OR leg.kind<>(CASE WHEN sgn=-1 THEN 'issue' ELSE 'reverse_issue' END) THEN CONTINUE; END IF;
  IF after_row->>'branch_id' IS DISTINCT FROM snap->>'branch_id' OR after_row->>'variant_id' IS DISTINCT FROM r->>'variant_id' THEN CONTINUE; END IF;
  IF tab='inventory_stockposition' THEN
   IF after_row->>'id' IS DISTINCT FROM r->>'position_id' THEN CONTINUE; END IF;
   SELECT coalesce(sum((x->>'quantity')::bigint),0),count(*) INTO prior_qty,prior_count FROM jsonb_array_elements(snap->'rows') x
    WHERE x->>'position_id'=r->>'position_id' AND (x->>'position')::integer<leg.position;
   q=(r->>'position_on_hand')::bigint;held=(r->>'position_reserved')::bigint;v=(r->>'position_version')::bigint;
  ELSE
   IF tab='inventory_stockbalance' AND after_row->>'id' IS DISTINCT FROM g->>'balance_id' THEN CONTINUE; END IF;
   IF tab='inventory_stockmovement' AND (after_row->>'reservation_event_id' IS DISTINCT FROM leg.stock_event_id::text
    OR after_row->>'position_id' IS DISTINCT FROM r->>'position_id') THEN CONTINUE; END IF;
   SELECT coalesce(sum((x->>'quantity')::bigint),0),count(*) INTO prior_qty,prior_count FROM jsonb_array_elements(snap->'rows') x
    WHERE x->>'variant_id'=r->>'variant_id' AND (x->>'position')::integer<leg.position;
   q=(g->>'quantity_before')::bigint;held=(g->>'reserved')::bigint;v=(g->>'balance_version')::bigint;
  END IF;
  q=q+sgn*prior_qty;held=held+(CASE WHEN sgn=-1 THEN -prior_qty ELSE 0 END);
  IF tab='inventory_stockmovement' THEN
   IF (after_row->>'delta')::bigint=sgn*leg.quantity AND (after_row->>'before')::bigint=q
    AND (after_row->>'after')::bigint=q+sgn*leg.quantity
    AND (after_row->>'reserved_after')::bigint=held+(CASE WHEN sgn=-1 THEN -leg.quantity ELSE 0 END) THEN RETURN true; END IF;
  ELSE
   IF (before_row-ARRAY['on_hand','reserved','version'])=(after_row-ARRAY['on_hand','reserved','version'])
    AND (before_row->>'on_hand')::bigint=q AND (before_row->>'reserved')::bigint=held AND (before_row->>'version')::bigint=v+prior_count
    AND (after_row->>'on_hand')::bigint=q+sgn*leg.quantity
    AND (after_row->>'reserved')::bigint=held+(CASE WHEN sgn=-1 THEN -leg.quantity ELSE 0 END)
    AND (after_row->>'version')::bigint=v+prior_count+1 THEN RETURN true; END IF;
  END IF;
 END LOOP;
 RETURN false;
END $$;
"""

EVENT_BRANCH = r"""
 IF NEW.delivery_id IS NOT NULL THEN
  IF TG_TABLE_NAME='inventory_costvalueevent' THEN
   IF NEW.sealed OR NEW.operation_key='00000000-0000-0000-0000-000000000000'::uuid THEN
    RAISE EXCEPTION 'invalid delivery value request' USING ERRCODE='23514'; END IF;
   PERFORM {s}.inventory_check_delivery_plan(to_jsonb(NEW));
  ELSE
   SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=NEW.event_id;
   SELECT * INTO pool_row FROM {s}.inventory_costpool WHERE id=NEW.pool_id;
   IF ev.id IS NULL OR ev.sealed OR ev.delivery_id IS DISTINCT FROM NEW.delivery_id OR pool_row.epoch_id IS DISTINCT FROM ev.epoch_id
    OR NOT EXISTS(SELECT 1 FROM jsonb_array_elements(ev.delivery_snapshot->'pools') g
     WHERE g->>'pool_id'=NEW.pool_id::text AND (g->>'pool_version')::integer=NEW.before_version
      AND (g->>'pool_version_after')::integer=NEW.after_version AND (g->>'quantity_before')::bigint=NEW.before_quantity
      AND (g->>'quantity_after')::bigint=NEW.after_quantity AND (g->>'value_before')::numeric=NEW.before_value
      AND (g->>'value_after')::numeric=NEW.after_value AND pool_row.quantity=NEW.before_quantity
      AND pool_row.value=NEW.before_value AND pool_row.version=NEW.before_version)
   THEN RAISE EXCEPTION 'delivery value line mismatch' USING ERRCODE='23514'; END IF;
   IF ev.reverses_id IS NULL THEN
    IF NEW.reverses_id IS NOT NULL THEN RAISE EXCEPTION 'initial issue cannot reverse' USING ERRCODE='23514'; END IF;
   ELSIF NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueline original WHERE original.id=NEW.reverses_id
    AND original.event_id=ev.reverses_id AND original.pool_id=NEW.pool_id)
   THEN RAISE EXCEPTION 'original delivery value line required' USING ERRCODE='23514'; END IF;
  END IF;
  RETURN NEW;
 END IF;
"""

POOL_BRANCH = r"""
  IF pg_trigger_depth()>1 AND NEW.version=OLD.version+1
   AND (to_jsonb(OLD)-ARRAY['quantity','value','version','reserved','balance_version'])=(to_jsonb(NEW)-ARRAY['quantity','value','version','reserved','balance_version'])
   AND EXISTS(SELECT 1 FROM {s}.inventory_costvalueline vl JOIN {s}.inventory_costvalueevent ev ON ev.id=vl.event_id
    JOIN {s}.sales_saledelivery d ON d.id=ev.delivery_id
    WHERE NOT ev.sealed AND d.sealed AND vl.pool_id=OLD.id AND vl.delivery_id=d.id
     AND vl.before_quantity=OLD.quantity AND vl.before_value=OLD.value AND vl.before_version=OLD.version
     AND vl.after_quantity=NEW.quantity AND vl.after_value=NEW.value AND vl.after_version=NEW.version
     AND EXISTS(SELECT 1 FROM jsonb_array_elements(ev.delivery_snapshot->'pools') g WHERE g->>'pool_id'=OLD.id::text
      AND (g->>'reserved_after')::bigint=NEW.reserved AND (g->>'balance_version_after')::integer=NEW.balance_version))
  THEN RETURN NEW; END IF;
"""

SQL = r"""
CREATE FUNCTION {s}.inventory_delivery_capacity(n bigint,l bigint,a bigint,al bigint,g bigint,sgn integer)
RETURNS boolean LANGUAGE sql IMMUTABLE SECURITY INVOKER SET search_path=pg_catalog AS $$
 SELECT n>=0 AND l>=0 AND a>=0 AND al>=0 AND g>=0 AND sgn IN(-1,1)
  AND (sgn=-1 OR (a>=1 AND al>=g))
  AND n+1+a+(CASE WHEN sgn=-1 THEN 1 ELSE -1 END)<=2000
  AND l+g+al+(CASE WHEN sgn=-1 THEN g ELSE -g END)<=80000
$$;
CREATE FUNCTION {s}.inventory_guard_delivery_epoch_retirement() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 IF NEW.reverses_id IS NOT NULL AND EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent ev
  JOIN {s}.inventory_costepoch ep ON ep.id=ev.epoch_id WHERE ep.opening_id=NEW.reverses_id
   AND ev.delivery_id IS NOT NULL AND ev.reverses_id IS NULL AND NOT EXISTS(
    SELECT 1 FROM {s}.inventory_costvalueevent correction WHERE correction.reverses_id=ev.id AND correction.sealed))
 THEN RAISE EXCEPTION 'correct outstanding valued deliveries before epoch retirement' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER inventory_delivery_epoch_retirement BEFORE INSERT ON {s}.inventory_costopening
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_guard_delivery_epoch_retirement();
CREATE FUNCTION {s}.inventory_guard_delivery_reservation() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
#variable_conflict use_column
DECLARE ob uuid;nb uuid;rid uuid;leg record;r jsonb;sgn integer;oldj jsonb;newj jsonb;sr record;
BEGIN
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 oldj=to_jsonb(OLD);newj=to_jsonb(NEW);
 IF TG_TABLE_NAME='inventory_stockreservation' THEN
  ob=(oldj->>'branch_id')::uuid;nb=(newj->>'branch_id')::uuid;rid=(newj->>'id')::uuid;
 ELSE
  SELECT branch_id INTO ob FROM {s}.inventory_stockreservation WHERE id=(oldj->>'reservation_id')::uuid;
  SELECT branch_id INTO nb FROM {s}.inventory_stockreservation WHERE id=(newj->>'reservation_id')::uuid;
  rid=(newj->>'reservation_id')::uuid;
 END IF;
 IF NOT EXISTS(SELECT 1 FROM {s}.inventory_costopening o WHERE o.branch_id IN(ob,nb) AND o.reverses_id IS NULL
  AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costopening c WHERE c.reverses_id=o.id)) THEN
  IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
 END IF;
 IF (TG_TABLE_NAME='inventory_stockreservation' AND TG_OP='UPDATE')
  OR (TG_TABLE_NAME='inventory_reservationevent' AND TG_OP='INSERT') THEN
  FOR leg IN SELECT ev.delivery_snapshot,ev.created_by_id AS actor,d.reverses_id,l.position,l.quantity,l.stock_event_id
   FROM {s}.inventory_costvalueevent ev JOIN {s}.sales_saledelivery d ON d.id=ev.delivery_id
   JOIN {s}.sales_saledeliveryline l ON l.delivery_id=d.id JOIN {s}.inventory_costdeliveryallocation a ON a.delivery_line_id=l.id
   WHERE NOT ev.sealed AND ev.delivery_id IS NOT NULL AND (TG_TABLE_NAME='inventory_stockreservation' OR l.stock_event_id=(newj->>'id')::uuid) LOOP
   SELECT x INTO r FROM jsonb_array_elements(leg.delivery_snapshot->'rows') x WHERE (x->>'position')::integer=leg.position;
   IF r->>'reservation_id' IS DISTINCT FROM rid::text THEN CONTINUE; END IF;
   sgn=(CASE WHEN leg.reverses_id IS NULL THEN -1 ELSE 1 END);
   IF TG_TABLE_NAME='inventory_stockreservation' THEN
    IF (oldj-ARRAY['held','issued','released','version']) IS DISTINCT FROM (newj-ARRAY['held','issued','released','version'])
     OR (oldj->>'version')::integer IS DISTINCT FROM (r->>'reservation_version')::integer
     OR (oldj->>'held')::bigint IS DISTINCT FROM (r->>'held')::bigint
     OR (oldj->>'issued')::bigint IS DISTINCT FROM (r->>'issued')::bigint
     OR (oldj->>'released')::bigint IS DISTINCT FROM (r->>'released')::bigint
     OR (newj->>'version')::integer IS DISTINCT FROM (r->>'reservation_version')::integer+1
     OR (newj->>'held')::bigint IS DISTINCT FROM (r->>'held')::bigint+(CASE WHEN sgn=-1 THEN -leg.quantity ELSE 0 END)
     OR (newj->>'issued')::bigint IS DISTINCT FROM (r->>'issued')::bigint-sgn*leg.quantity
     OR (newj->>'released')::bigint IS DISTINCT FROM (r->>'released')::bigint+(CASE WHEN sgn=1 THEN leg.quantity ELSE 0 END)
    THEN CONTINUE; END IF;
   ELSE
    SELECT * INTO sr FROM {s}.inventory_stockreservation WHERE id=rid;
    IF newj->>'created_by_id' IS DISTINCT FROM leg.actor::text
     OR (newj->>'version')::integer IS DISTINCT FROM (r->>'reservation_version')::integer+1
     OR (newj->>'quantity')::bigint IS DISTINCT FROM leg.quantity
     OR newj->>'kind' IS DISTINCT FROM (CASE WHEN sgn=-1 THEN 'issue' ELSE 'reverse_issue' END)
     OR (newj->>'held_after')::bigint IS DISTINCT FROM sr.held OR (newj->>'issued_after')::bigint IS DISTINCT FROM sr.issued
     OR (newj->>'released_after')::bigint IS DISTINCT FROM sr.released OR sr.version IS DISTINCT FROM (newj->>'version')::integer
     OR (sgn=-1 AND newj->>'reverses_id' IS NOT NULL)
     OR (sgn=1 AND NOT EXISTS(SELECT 1 FROM {s}.sales_saledeliveryline original WHERE original.delivery_id=leg.reverses_id
       AND original.position=leg.position AND original.stock_event_id::text=newj->>'reverses_id'))
    THEN CONTINUE; END IF;
   END IF;
   RETURN NEW;
  END LOOP;
 END IF;
 RAISE EXCEPTION 'valued reservation requires exact planned delivery source' USING ERRCODE='23514';
END $$;
CREATE TRIGGER inventory_delivery_reservation_fence BEFORE INSERT OR UPDATE OR DELETE ON {s}.inventory_stockreservation
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_guard_delivery_reservation();
CREATE TRIGGER inventory_delivery_reservation_fence BEFORE INSERT OR UPDATE OR DELETE ON {s}.inventory_reservationevent
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_guard_delivery_reservation();
CREATE FUNCTION {s}.inventory_check_delivery_plan(data jsonb) RETURNS void LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
#variable_conflict use_column
DECLARE ep record;op record;d record;i record;cfg record;pr record;acc record;h record;cv record;sp record;
 r jsonb;g jsonb;pg jsonb;snap jsonb;qty bigint;cost numeric;prior_qty bigint;sign integer;total numeric:=0;old_alloc record;
BEGIN
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 snap=data->'delivery_snapshot';
 SELECT * INTO ep FROM {s}.inventory_costepoch WHERE id=(data->>'epoch_id')::uuid;
 SELECT * INTO op FROM {s}.inventory_costopening WHERE id=ep.opening_id;
 SELECT * INTO d FROM {s}.sales_saledelivery WHERE id=(data->>'delivery_id')::uuid;
 SELECT * INTO i FROM {s}.sales_invoice WHERE id=d.invoice_id;
 SELECT * INTO cfg FROM {s}.inventory_costsetuprevision WHERE branch_id=op.branch_id ORDER BY version DESC LIMIT 1;
 SELECT * INTO pr FROM {s}.finance_accountingperiod WHERE id=(snap->'period'->>'id')::uuid;
 sign=(CASE WHEN d.reverses_id IS NULL THEN -1 ELSE 1 END);
 IF ep.id IS NULL OR NOT ep.sealed OR NOT op.sealed OR d.id IS NULL OR d.sealed OR i.currency<>'SAR'
 OR d.created_by_id::text IS DISTINCT FROM data->>'created_by_id' OR (data->>'sealed')::boolean
 OR cfg.id IS DISTINCT FROM op.setup_id OR cfg.state<>'configured' OR cfg.method<>'moving_average'
 OR cfg.effective_on>(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Riyadh')::date
 OR EXISTS(SELECT 1 FROM {s}.inventory_costopening WHERE reverses_id=op.id)
 OR i.branch_id IS DISTINCT FROM op.branch_id
 OR snap->>'company_id' IS DISTINCT FROM (SELECT id::text FROM public.directory_company WHERE schema_name=TG_SCHEMA_PLACEHOLDER)
 OR snap->>'actor_id' IS DISTINCT FROM data->>'created_by_id' OR snap->>'branch_id' IS DISTINCT FROM op.branch_id::text
 OR snap->>'invoice_id' IS DISTINCT FROM i.id::text OR snap->>'invoice_digest' IS DISTINCT FROM i.snapshot_digest
 OR snap->>'order_revision_id' IS DISTINCT FROM i.order_revision_id::text OR snap->>'epoch_id' IS DISTINCT FROM ep.id::text
 OR snap->>'opening_id' IS DISTINCT FROM op.id::text OR snap->>'setup_id' IS DISTINCT FROM cfg.id::text
 OR (snap->>'setup_version')::integer IS DISTINCT FROM cfg.version
 OR snap->>'day' IS DISTINCT FROM to_char((CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Riyadh')::date,'YYYY-MM-DD')
 OR snap->>'kind' IS DISTINCT FROM (CASE WHEN sign=-1 THEN 'issue' ELSE 'reverse' END)
 OR jsonb_typeof(snap->'rows') IS DISTINCT FROM 'array' OR jsonb_array_length(snap->'rows') NOT BETWEEN 1 AND 40
 OR jsonb_typeof(snap->'pools') IS DISTINCT FROM 'array' OR jsonb_array_length(snap->'pools')>40
 OR jsonb_typeof(snap->'positions') IS DISTINCT FROM 'array' OR jsonb_array_length(snap->'positions')>40
 OR octet_length(snap::text)>1048576 OR pr.id IS NULL OR pr.state<>'open'
 OR (snap->>'day')::date NOT BETWEEN pr.starts_on AND pr.ends_on OR (snap->'period'->>'version')::integer IS DISTINCT FROM pr.version
 THEN RAISE EXCEPTION 'delivery cost source/current context invalid' USING ERRCODE='23514'; END IF;
 IF NOT (SELECT {s}.inventory_delivery_capacity(
  (SELECT count(*) FROM {s}.inventory_costvalueevent WHERE epoch_id=ep.id)+501-(SELECT count(*) FROM {s}.inventory_costpool WHERE epoch_id=ep.id),
  (SELECT count(*) FROM {s}.inventory_costvalueline vl JOIN {s}.inventory_costvalueevent ev ON ev.id=vl.event_id WHERE ev.epoch_id=ep.id)+1000-(SELECT count(*) FROM {s}.inventory_costpool WHERE epoch_id=ep.id),
  (SELECT count(*) FROM {s}.inventory_costvalueevent ev WHERE ev.epoch_id=ep.id AND ev.delivery_id IS NOT NULL AND ev.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=ev.id)),
  (SELECT count(*) FROM {s}.inventory_costvalueline vl JOIN {s}.inventory_costvalueevent ev ON ev.id=vl.event_id WHERE ev.epoch_id=ep.id AND ev.delivery_id IS NOT NULL AND ev.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=ev.id)),
  jsonb_array_length(snap->'pools')::bigint,sign))
 THEN RAISE EXCEPTION 'cost book capacity must retain correction headroom' USING ERRCODE='23514'; END IF;
 IF sign=-1 THEN
  IF data->>'reverses_id' IS NOT NULL THEN RAISE EXCEPTION 'issue cannot reverse value source' USING ERRCODE='23514'; END IF;
 ELSE
  IF NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent old WHERE old.id=(data->>'reverses_id')::uuid
   AND old.delivery_id=d.reverses_id AND old.epoch_id=ep.id AND old.sealed AND old.reverses_id IS NULL)
  THEN RAISE EXCEPTION 'saved delivery cost source required' USING ERRCODE='23514'; END IF;
 END IF;
 FOR acc IN SELECT a.*,role FROM (VALUES('inventory_asset',cfg.inventory_asset_id),('cogs',cfg.cogs_id)) m(role,id)
  LEFT JOIN {s}.finance_account a ON a.id=m.id LOOP
  IF acc.id IS NULL OR NOT acc.active OR acc.is_group OR acc.normal_side<>'debit'
  OR acc.kind<>(CASE acc.role WHEN 'cogs' THEN 'expense' ELSE 'asset' END)
  OR snap->'accounts'->acc.role IS DISTINCT FROM jsonb_build_object('id',acc.id::text,'code',acc.code,'name',acc.name,
   'kind',acc.kind,'normal_side',acc.normal_side,'is_group',acc.is_group,'path',acc.path,'depth',acc.depth,
   'active',acc.active,'version',acc.version,'parent_id',acc.parent_id::text)
  THEN RAISE EXCEPTION 'delivery cost account snapshot invalid' USING ERRCODE='23514'; END IF;
 END LOOP;
 IF cfg.inventory_asset_id=cfg.cogs_id OR EXISTS(WITH RECURSIVE tree AS (
  SELECT a.id,a.parent_id,a.kind,a.active,a.is_group,1 depth,ARRAY[a.id] path,false cycle FROM {s}.finance_account a
   WHERE a.id IN(cfg.inventory_asset_id,cfg.cogs_id)
  UNION ALL SELECT a.id,a.parent_id,a.kind,a.active,a.is_group,t.depth+1,t.path||a.id,a.id=ANY(t.path)
   FROM tree t JOIN {s}.finance_account a ON a.id=t.parent_id WHERE t.depth<=8 AND NOT t.cycle)
  SELECT 1 FROM tree t LEFT JOIN {s}.finance_account child ON child.parent_id=t.id
   WHERE NOT t.active OR t.cycle OR t.depth>8 OR (t.depth>1 AND NOT t.is_group) OR (child.id IS NOT NULL AND child.kind<>t.kind))
 THEN RAISE EXCEPTION 'delivery cost account tree invalid' USING ERRCODE='23514'; END IF;
 IF (SELECT count(DISTINCT r->>'position') FROM jsonb_array_elements(snap->'rows') r)<>jsonb_array_length(snap->'rows')
 OR (SELECT count(DISTINCT g->>'variant_id') FROM jsonb_array_elements(snap->'pools') g)<>jsonb_array_length(snap->'pools')
 OR (SELECT count(DISTINCT p->>'id') FROM jsonb_array_elements(snap->'positions') p)<>jsonb_array_length(snap->'positions')
 THEN RAISE EXCEPTION 'duplicate source plan identities' USING ERRCODE='23514'; END IF;
 FOR r IN SELECT * FROM jsonb_array_elements(snap->'rows') LOOP
  qty=(r->>'quantity')::bigint;
  SELECT sr.* INTO h FROM {s}.sales_orderhold oh JOIN {s}.inventory_stockreservation sr ON sr.id=oh.reservation_id
   WHERE oh.revision_id=i.order_revision_id AND oh.position=(r->>'position')::integer;
  SELECT v.*,p.kind,p.version AS pv,p.active AS pa,q.payload->'sources'->((r->>'position')::integer-1)->'catalog' AS sold
   INTO cv FROM {s}.sales_orderrevision rev JOIN {s}.sales_taxquote q ON q.id=rev.quote_id
   JOIN {s}.catalog_variant v ON v.id::text=q.payload->'sources'->((r->>'position')::integer-1)->'catalog'->>'variant_id'
   JOIN {s}.catalog_product p ON p.id=v.product_id WHERE rev.id=i.order_revision_id;
  IF cv.id IS NULL OR qty IS NULL OR qty NOT BETWEEN 1 AND 1000000 OR (r->>'position')::integer NOT BETWEEN 1 AND 40
   OR r->>'sku' IS DISTINCT FROM cv.sold->>'sku' OR jsonb_typeof(r->'stock') IS DISTINCT FROM 'boolean'
  THEN RAISE EXCEPTION 'delivery selected row invalid' USING ERRCODE='23514'; END IF;
  IF h.id IS NULL THEN
   IF r->'stock'<>'false'::jsonb OR r->'cost'<>'null'::jsonb OR cv.kind IN('stock_lens','frame','accessory','contact_lens','device')
   THEN RAISE EXCEPTION 'unknown stock is not a service' USING ERRCODE='23514'; END IF;
  ELSE
   IF r->'stock'<>'true'::jsonb OR r->>'variant_id' IS DISTINCT FROM cv.id::text OR h.variant_id<>cv.id OR h.branch_id<>op.branch_id
    OR h.id::text IS DISTINCT FROM r->>'reservation_id' OR h.version IS DISTINCT FROM (r->>'reservation_version')::integer
    OR h.held IS DISTINCT FROM (r->>'held')::bigint OR h.issued IS DISTINCT FROM (r->>'issued')::bigint
    OR h.released IS DISTINCT FROM (r->>'released')::bigint OR h.cancelled IS DISTINCT FROM (r->>'cancelled')::boolean
    OR cv.unit IS DISTINCT FROM r->>'unit' OR cv.unit IS DISTINCT FROM cv.sold->>'unit'
    OR h.position_id::text IS DISTINCT FROM r->>'position_id'
   THEN RAISE EXCEPTION 'delivery reservation identity stale' USING ERRCODE='23514'; END IF;
   IF sign=-1 AND (h.cancelled OR h.held<qty OR NOT cv.active OR NOT cv.pa
    OR cv.version IS DISTINCT FROM (r->>'variant_version')::integer OR cv.pv IS DISTINCT FROM (r->>'product_version')::integer)
   THEN RAISE EXCEPTION 'delivery stock source no longer usable' USING ERRCODE='23514'; END IF;
   IF sign=1 THEN
    SELECT a.* INTO old_alloc FROM {s}.inventory_costdeliveryallocation a JOIN {s}.sales_saledeliveryline l ON l.id=a.delivery_line_id
     WHERE l.delivery_id=d.reverses_id AND l.position=(r->>'position')::integer;
    IF old_alloc.id IS NULL OR old_alloc.quantity<>qty OR old_alloc.value IS DISTINCT FROM (r->>'cost')::numeric OR h.issued<qty
    THEN RAISE EXCEPTION 'correction needs saved line cost' USING ERRCODE='23514'; END IF;
   END IF;
   IF h.position_id IS NOT NULL THEN
    SELECT p.*,l.expires_on,l.variant_id AS lot_variant INTO sp FROM {s}.inventory_stockposition p
     LEFT JOIN {s}.inventory_stocklot l ON l.id=p.lot_id WHERE p.id=h.position_id;
    IF sp.id IS NULL OR sp.branch_id<>op.branch_id OR sp.variant_id<>cv.id
     OR sp.version IS DISTINCT FROM (r->>'position_version')::integer
     OR sp.on_hand IS DISTINCT FROM (r->>'position_on_hand')::bigint OR sp.reserved IS DISTINCT FROM (r->>'position_reserved')::bigint
     OR (cv.kind='contact_lens' AND (sp.lot_id IS NULL OR sp.lot_variant<>cv.id))
     OR (cv.kind='device' AND sp.serial IS NULL)
     OR (sign=-1 AND (sp.on_hand<qty OR sp.reserved<qty OR sp.expires_on<(snap->>'day')::date))
    THEN RAISE EXCEPTION 'delivery tracking source stale' USING ERRCODE='23514'; END IF;
   ELSIF cv.kind IN('contact_lens','device') THEN RAISE EXCEPTION 'tracked identity required' USING ERRCODE='23514'; END IF;
  END IF;
 END LOOP;
 FOR g IN SELECT * FROM jsonb_array_elements(snap->'pools') LOOP
  SELECT p.*,b.on_hand AS physical_quantity,b.reserved AS physical_reserved,b.version AS physical_version INTO h
   FROM {s}.inventory_costpool p JOIN {s}.inventory_stockbalance b ON b.id=p.balance_id
   WHERE p.id=(g->>'pool_id')::uuid AND p.epoch_id=ep.id AND p.variant_id::text=g->>'variant_id';
  SELECT coalesce(sum((r->>'quantity')::bigint),0) INTO qty FROM jsonb_array_elements(snap->'rows') r
   WHERE r->>'variant_id'=g->>'variant_id' AND r->'stock'='true'::jsonb;
  IF h.id IS NULL OR qty<=0 OR qty IS DISTINCT FROM (g->>'quantity')::bigint
   OR h.quantity<>h.physical_quantity OR h.reserved<>h.physical_reserved OR h.balance_version<>h.physical_version
   OR h.quantity IS DISTINCT FROM (g->>'quantity_before')::bigint OR h.value IS DISTINCT FROM (g->>'value_before')::numeric
   OR h.version IS DISTINCT FROM (g->>'pool_version')::integer OR h.reserved IS DISTINCT FROM (g->>'reserved')::bigint
   OR h.balance_id IS DISTINCT FROM (g->>'balance_id')::bigint OR h.balance_version IS DISTINCT FROM (g->>'balance_version')::integer
   OR (sign=-1 AND (qty>h.quantity OR qty>h.reserved))
  THEN RAISE EXCEPTION 'delivery cost pool stale' USING ERRCODE='23514'; END IF;
  IF sign=-1 THEN cost=round(h.value*qty/h.quantity,2);
  ELSE SELECT sum((r->>'cost')::numeric) INTO cost FROM jsonb_array_elements(snap->'rows') r WHERE r->>'variant_id'=g->>'variant_id'; END IF;
  IF cost IS DISTINCT FROM (g->>'cost')::numeric
   OR (g->>'quantity_after')::bigint IS DISTINCT FROM h.quantity+sign*qty
   OR (g->>'value_after')::numeric IS DISTINCT FROM h.value+sign*cost
   OR (g->>'pool_version_after')::integer IS DISTINCT FROM h.version+1
   OR (g->>'reserved_after')::bigint IS DISTINCT FROM h.reserved+(CASE WHEN sign=-1 THEN -qty ELSE 0 END)
   OR (g->>'stock_line_count')::integer IS DISTINCT FROM (SELECT count(*)::integer FROM jsonb_array_elements(snap->'rows') r WHERE r->>'variant_id'=g->>'variant_id')
   OR (g->>'balance_version_after')::integer IS DISTINCT FROM h.balance_version+(g->>'stock_line_count')::integer
  THEN RAISE EXCEPTION 'delivery cost transition mismatch' USING ERRCODE='23514'; END IF;
  total=total+cost;
  FOR r IN SELECT * FROM jsonb_array_elements(snap->'rows') r WHERE r->>'variant_id'=g->>'variant_id' LOOP
   IF sign=-1 THEN
    SELECT coalesce(sum((x->>'quantity')::bigint),0) INTO prior_qty FROM jsonb_array_elements(snap->'rows') x
     WHERE x->>'variant_id'=g->>'variant_id' AND (x->>'position')::integer<(r->>'position')::integer;
    IF (r->>'cost')::numeric IS DISTINCT FROM round(cost*(prior_qty+(r->>'quantity')::bigint)/qty,2)-round(cost*prior_qty/qty,2)
    THEN RAISE EXCEPTION 'delivery residual line allocation mismatch' USING ERRCODE='23514'; END IF;
   END IF;
  END LOOP;
 END LOOP;
 IF total IS DISTINCT FROM (snap->>'total_cost')::numeric OR jsonb_array_length(snap->'pools')<>
  (SELECT count(DISTINCT r->>'variant_id') FROM jsonb_array_elements(snap->'rows') r WHERE r->'stock'='true'::jsonb)
 OR jsonb_array_length(snap->'positions')<>(SELECT count(DISTINCT r->>'position_id') FROM jsonb_array_elements(snap->'rows') r WHERE r->>'position_id' IS NOT NULL)
 THEN RAISE EXCEPTION 'delivery source cost coverage incomplete' USING ERRCODE='23514'; END IF;
 FOR pg IN SELECT * FROM jsonb_array_elements(snap->'positions') LOOP
  SELECT * INTO sp FROM {s}.inventory_stockposition WHERE id=(pg->>'id')::uuid;
  SELECT sum((r->>'quantity')::bigint),count(*) INTO qty,prior_qty FROM jsonb_array_elements(snap->'rows') r WHERE r->>'position_id'=pg->>'id';
  IF sp.id IS NULL OR sp.version IS DISTINCT FROM (pg->>'version')::integer OR sp.on_hand IS DISTINCT FROM (pg->>'on_hand')::bigint
   OR sp.reserved IS DISTINCT FROM (pg->>'reserved')::bigint OR qty IS DISTINCT FROM (pg->>'quantity')::bigint
   OR prior_qty IS DISTINCT FROM (pg->>'line_count')::bigint OR (pg->>'version_after')::integer<>sp.version+prior_qty
   OR (pg->>'on_hand_after')::bigint<>sp.on_hand+sign*qty
   OR (pg->>'reserved_after')::bigint<>sp.reserved+(CASE WHEN sign=-1 THEN -qty ELSE 0 END)
  THEN RAISE EXCEPTION 'delivery tracking total mismatch' USING ERRCODE='23514'; END IF;
 END LOOP;
END $$;

CREATE FUNCTION {s}.inventory_guard_delivery_allocation() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
#variable_conflict use_column
DECLARE ev record;l record;vl record;r jsonb;old record;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'delivery allocation immutable' USING ERRCODE='23514'; END IF;
 SELECT * INTO l FROM {s}.sales_saledeliveryline WHERE id=NEW.delivery_line_id;
 SELECT * INTO vl FROM {s}.inventory_costvalueline WHERE id=NEW.value_line_id;
 SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=vl.event_id;
 SELECT x INTO r FROM jsonb_array_elements(ev.delivery_snapshot->'rows') x WHERE (x->>'position')::integer=l.position;
 IF l.id IS NULL OR vl.id IS NULL OR ev.id IS NULL OR ev.sealed OR ev.delivery_id IS DISTINCT FROM l.delivery_id
  OR vl.delivery_id IS DISTINCT FROM l.delivery_id OR r->'stock' IS DISTINCT FROM 'true'::jsonb
  OR NEW.quantity IS DISTINCT FROM l.quantity OR NEW.quantity IS DISTINCT FROM (r->>'quantity')::bigint
  OR NEW.value IS DISTINCT FROM (r->>'cost')::numeric OR NOT EXISTS(SELECT 1 FROM {s}.inventory_costpool p WHERE p.id=vl.pool_id AND p.variant_id::text=r->>'variant_id')
 THEN RAISE EXCEPTION 'delivery allocation typed source mismatch' USING ERRCODE='23514'; END IF;
 IF ev.reverses_id IS NULL THEN
  IF NEW.reverses_id IS NOT NULL THEN RAISE EXCEPTION 'initial allocation cannot reverse' USING ERRCODE='23514'; END IF;
 ELSE
  SELECT a.* INTO old FROM {s}.inventory_costdeliveryallocation a JOIN {s}.sales_saledeliveryline sl ON sl.id=a.delivery_line_id
   JOIN {s}.inventory_costvalueevent oe ON oe.delivery_id=sl.delivery_id WHERE oe.id=ev.reverses_id AND sl.position=l.position;
  IF old.id IS NULL OR NEW.reverses_id IS DISTINCT FROM old.id OR old.quantity<>NEW.quantity OR old.value<>NEW.value
  THEN RAISE EXCEPTION 'saved original allocation required' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.inventory_assert_delivery_journal(target uuid) RETURNS void LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
#variable_conflict use_column
DECLARE ev record;d record;j record;orig record;snap jsonb;amount numeric;
BEGIN
 SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=target;
 SELECT * INTO d FROM {s}.sales_saledelivery WHERE id=ev.delivery_id;
 snap=ev.delivery_snapshot;amount=(snap->>'total_cost')::numeric;
 IF ev.delivery_id IS NULL OR d.id IS NULL THEN RAISE EXCEPTION 'typed delivery value source required' USING ERRCODE='23514'; END IF;
 SELECT * INTO j FROM {s}.finance_journalentry WHERE cost_delivery_id=ev.id;
 IF amount=0 THEN
  IF j.id IS NOT NULL THEN RAISE EXCEPTION 'zero cost has no fake journal' USING ERRCODE='23514'; END IF;
  RETURN;
 END IF;
 IF j.id IS NULL OR j.total_debit<>amount OR j.total_credit<>amount OR j.branch_id::text IS DISTINCT FROM snap->>'branch_id'
  OR j.period_id::text IS DISTINCT FROM snap->'period'->>'id' OR j.entry_date IS DISTINCT FROM (snap->>'day')::date
  OR j.created_by_id<>ev.created_by_id OR (SELECT count(*) FROM {s}.finance_journalline WHERE entry_id=j.id)<>2
 THEN RAISE EXCEPTION 'delivery COGS journal incomplete' USING ERRCODE='23514'; END IF;
 IF ev.reverses_id IS NULL THEN
  IF j.reverses_id IS NOT NULL OR EXISTS(SELECT 1 FROM {s}.finance_journalline l WHERE l.entry_id=j.id AND NOT (
   (l.position=1 AND l.account_id::text=snap->'accounts'->'cogs'->>'id' AND l.debit=amount AND l.credit=0 AND l.account_snapshot=(snap->'accounts'->'cogs')-'id')
   OR (l.position=2 AND l.account_id::text=snap->'accounts'->'inventory_asset'->>'id' AND l.credit=amount AND l.debit=0 AND l.account_snapshot=(snap->'accounts'->'inventory_asset')-'id')))
  THEN RAISE EXCEPTION 'delivery COGS account mismatch' USING ERRCODE='23514'; END IF;
 ELSE
  SELECT * INTO orig FROM {s}.finance_journalentry WHERE cost_delivery_id=ev.reverses_id;
  IF j.reverses_id IS DISTINCT FROM orig.id OR EXISTS(SELECT 1 FROM {s}.finance_journalline l WHERE l.entry_id=j.id AND NOT EXISTS(
   SELECT 1 FROM {s}.finance_journalline ol WHERE ol.entry_id=orig.id AND ol.position=l.position AND ol.account_id=l.account_id
    AND ol.debit=l.credit AND ol.credit=l.debit AND ol.account_snapshot=l.account_snapshot))
  THEN RAISE EXCEPTION 'delivery correction must reverse saved COGS' USING ERRCODE='23514'; END IF;
 END IF;
END $$;

CREATE FUNCTION {s}.inventory_complete_delivery_value(target uuid) RETURNS void LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
#variable_conflict use_column
DECLARE ev record;vl record;g jsonb;pg jsonb;snap jsonb;
BEGIN
 SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=target;
 IF ev.sealed THEN RETURN; END IF;
 snap=ev.delivery_snapshot;
 IF NOT EXISTS(SELECT 1 FROM {s}.sales_saledelivery WHERE id=ev.delivery_id AND sealed) THEN
  RAISE EXCEPTION 'native delivery completion must precede cost completion' USING ERRCODE='23514'; END IF;
 PERFORM {s}.inventory_assert_delivery_journal(ev.id);
 IF (SELECT count(*) FROM {s}.sales_saledeliveryline WHERE delivery_id=ev.delivery_id)<>jsonb_array_length(snap->'rows')
 OR EXISTS(SELECT 1 FROM {s}.sales_saledeliveryline l WHERE l.delivery_id=ev.delivery_id AND NOT EXISTS(
  SELECT 1 FROM jsonb_array_elements(snap->'rows') r WHERE (r->>'position')::integer=l.position AND (r->>'quantity')::bigint=l.quantity
   AND ((r->'stock'='false'::jsonb AND l.stock_event_id IS NULL) OR EXISTS(SELECT 1 FROM {s}.inventory_costdeliveryallocation a
    JOIN {s}.inventory_costvalueline v ON v.id=a.value_line_id WHERE a.delivery_line_id=l.id AND v.event_id=ev.id AND a.quantity=l.quantity AND a.value=(r->>'cost')::numeric))))
 OR (SELECT count(*) FROM {s}.inventory_costvalueline WHERE event_id=ev.id)<>jsonb_array_length(snap->'pools')
 THEN RAISE EXCEPTION 'delivery physical/value/allocation coverage incomplete' USING ERRCODE='23514'; END IF;
 IF EXISTS(SELECT 1 FROM {s}.sales_saledeliveryline l
  JOIN {s}.inventory_reservationevent re ON re.id=l.stock_event_id
  JOIN {s}.inventory_stockreservation sr ON sr.id=re.reservation_id
  JOIN LATERAL jsonb_array_elements(snap->'rows') r ON (r->>'position')::integer=l.position
  WHERE l.delivery_id=ev.delivery_id AND (
   re.version<>(r->>'reservation_version')::integer+1 OR sr.version<>re.version
   OR re.held_after<>sr.held OR re.issued_after<>sr.issued OR re.released_after<>sr.released
   OR sr.held<>(r->>'held')::bigint+(CASE WHEN ev.reverses_id IS NULL THEN -l.quantity ELSE 0 END)
   OR sr.issued<>(r->>'issued')::bigint+(CASE WHEN ev.reverses_id IS NULL THEN l.quantity ELSE -l.quantity END)
   OR sr.released<>(r->>'released')::bigint+(CASE WHEN ev.reverses_id IS NULL THEN 0 ELSE l.quantity END)
   OR sr.cancelled IS DISTINCT FROM (r->>'cancelled')::boolean
   OR NOT EXISTS(SELECT 1 FROM {s}.inventory_stockmovement m WHERE m.reservation_event_id=re.id
    AND m.branch_id=sr.branch_id AND m.variant_id=sr.variant_id AND m.position_id IS NOT DISTINCT FROM sr.position_id
    AND m.delta=(CASE WHEN ev.reverses_id IS NULL THEN -l.quantity ELSE l.quantity END) AND m.variant_snapshot=sr.variant_snapshot)))
 THEN RAISE EXCEPTION 'delivery reservation/movement effects incomplete' USING ERRCODE='23514'; END IF;
 FOR g IN SELECT * FROM jsonb_array_elements(snap->'pools') LOOP
  SELECT * INTO vl FROM {s}.inventory_costvalueline WHERE event_id=ev.id AND pool_id=(g->>'pool_id')::uuid;
  IF vl.id IS NULL OR NOT EXISTS(SELECT 1 FROM {s}.inventory_stockbalance b WHERE b.id=(g->>'balance_id')::bigint
   AND b.on_hand=(g->>'quantity_after')::bigint AND b.reserved=(g->>'reserved_after')::bigint AND b.version=(g->>'balance_version_after')::integer)
  THEN RAISE EXCEPTION 'delivery physical pool endpoint mismatch' USING ERRCODE='23514'; END IF;
  UPDATE {s}.inventory_costpool SET quantity=vl.after_quantity,value=vl.after_value,version=vl.after_version,
   reserved=(g->>'reserved_after')::bigint,balance_version=(g->>'balance_version_after')::integer WHERE id=vl.pool_id;
 END LOOP;
 FOR pg IN SELECT * FROM jsonb_array_elements(snap->'positions') LOOP
  IF NOT EXISTS(SELECT 1 FROM {s}.inventory_stockposition p WHERE p.id=(pg->>'id')::uuid AND p.version=(pg->>'version_after')::integer
   AND p.on_hand=(pg->>'on_hand_after')::bigint AND p.reserved=(pg->>'reserved_after')::bigint)
  THEN RAISE EXCEPTION 'delivery position endpoint mismatch' USING ERRCODE='23514'; END IF;
 END LOOP;
 UPDATE {s}.inventory_costvalueevent SET sealed=true WHERE id=ev.id;
END $$;
"""


def old_finance():
    base=import_module('sales.migrations.0039_negative_rounding_invoice_guard').FIXED_FINANCE
    base=base.replace('original.invoice_id AS original_invoice,','original.invoice_id AS original_invoice, original.cost_opening_id AS original_cost_opening,')
    base=base.replace("OR (e.sale_return_id IS NOT NULL AND op.kind='sale_return_posted' AND op.draft_id IS NULL)",
        "OR (e.sale_return_id IS NOT NULL AND op.kind='sale_return_posted' AND op.draft_id IS NULL) OR (e.cost_opening_id IS NOT NULL AND op.kind='cost_opening_posted' AND op.draft_id IS NULL)")
    base=base.replace('        IF item.invoice_id IS NOT NULL THEN', '''
        IF item.cost_opening_id IS NOT NULL THEN PERFORM {schema}.inventory_assert_opening(item.cost_opening_id); END IF;
        IF item.original_cost_opening IS NOT NULL AND NOT EXISTS (
         SELECT 1 FROM {schema}.inventory_costopening c WHERE c.id=item.cost_opening_id AND c.reverses_id=item.original_cost_opening) THEN
         RAISE EXCEPTION 'opening correction source required' USING ERRCODE='23514'; END IF;
        IF item.invoice_id IS NOT NULL THEN''')
    return base


def function(text,name,prefix='CREATE OR REPLACE FUNCTION'):
    text=text[text.index(prefix+' {s}.'+name):]
    return text[:text.index('END $$;')+len('END $$;')]


def install(apps,editor):
    s=editor.quote_name(editor.connection.schema_name);previous=import_module('inventory.migrations.0015_empty_coverage_guards')
    own=SQL.replace('TG_SCHEMA_PLACEHOLDER',editor.quote_value(editor.connection.schema_name))
    editor.execute(own.replace('{s}',s));editor.execute(STOCK_SQL.replace('{s}',s))
    event=function(previous.EVENT_SQL,'inventory_guard_value_event')
    marker=" IF TG_TABLE_NAME='inventory_costvalueevent' THEN\n  SELECT * INTO ep"
    assert marker in event
    event=event.replace(marker,EVENT_BRANCH+marker,1);editor.execute(event.format(s=s))
    complete=function(previous.EVENT_SQL,'inventory_complete_value_event')
    complete=complete.replace(' IF ev.sealed THEN RETURN NULL; END IF;', ' IF ev.sealed THEN RETURN NULL; END IF;\n IF ev.delivery_id IS NOT NULL THEN PERFORM {s}.inventory_complete_delivery_value(ev.id);RETURN NULL;END IF;',1)
    editor.execute(complete.format(s=s))
    pool=function(previous.PROOF_SQL,'inventory_guard_cost_pool',prefix='CREATE FUNCTION').replace('CREATE FUNCTION','CREATE OR REPLACE FUNCTION',1)
    pool=pool.replace(" IF TG_OP='UPDATE' THEN", " IF TG_OP='UPDATE' THEN\n"+POOL_BRANCH,1);editor.execute(pool.format(s=s))
    fence=function(previous.EVENT_SQL,'inventory_fence_opening_stock')
    marker=' IF EXISTS(SELECT 1 FROM {s}.inventory_costopening original'
    assert marker in fence
    fence=fence.replace(marker, " IF {s}.inventory_delivery_stock_allowed(TG_TABLE_NAME,TG_OP,to_jsonb(OLD),to_jsonb(NEW)) THEN RETURN NEW; END IF;\n"+marker,1)
    editor.execute(fence.format(s=s))
    for table,trigger in [('inventory_costvalueevent','inventory_delivery_value_gate'),('inventory_costvalueline','inventory_delivery_value_gate'),('inventory_costdeliveryallocation','inventory_delivery_allocation_gate')]:
        editor.execute(f'DROP TRIGGER {trigger} ON {s}.{table}')
    editor.execute(f'CREATE TRIGGER inventory_delivery_allocation_gate BEFORE INSERT OR UPDATE OR DELETE ON {s}.inventory_costdeliveryallocation FOR EACH ROW EXECUTE FUNCTION {s}.inventory_guard_delivery_allocation()')
    base=old_finance();base=base.replace('original.cost_opening_id AS original_cost_opening,','original.cost_opening_id AS original_cost_opening, original.cost_delivery_id AS original_cost_delivery,')
    base=base.replace("OR (e.cost_opening_id IS NOT NULL AND op.kind='cost_opening_posted' AND op.draft_id IS NULL)",
        "OR (e.cost_opening_id IS NOT NULL AND op.kind='cost_opening_posted' AND op.draft_id IS NULL) OR (e.cost_delivery_id IS NOT NULL AND op.kind='delivery_cost_posted' AND op.draft_id IS NULL)")
    base=base.replace('        IF item.invoice_id IS NOT NULL THEN', '''
        IF item.cost_delivery_id IS NOT NULL THEN PERFORM {schema}.inventory_assert_delivery_journal(item.cost_delivery_id); END IF;
        IF item.original_cost_delivery IS NOT NULL AND NOT EXISTS(SELECT 1 FROM {schema}.inventory_costvalueevent ev
         WHERE ev.id=item.cost_delivery_id AND ev.reverses_id=item.original_cost_delivery AND ev.delivery_id IS NOT NULL) THEN
         RAISE EXCEPTION 'delivery COGS reversal requires actual delivery correction' USING ERRCODE='23514'; END IF;
        IF item.invoice_id IS NOT NULL THEN''')
    assert "op.kind='delivery_cost_posted'" in base and 'original_cost_delivery' in base
    editor.execute(base.format(schema=s))
    for fn in ('inventory_guard_delivery_reservation()','inventory_delivery_capacity(bigint,bigint,bigint,bigint,bigint,integer)','inventory_guard_delivery_epoch_retirement()','inventory_check_delivery_plan(jsonb)','inventory_guard_delivery_allocation()','inventory_assert_delivery_journal(uuid)',
               'inventory_complete_delivery_value(uuid)','inventory_delivery_stock_allowed(text,text,jsonb,jsonb)'):
        editor.execute(f'REVOKE ALL ON FUNCTION {s}.{fn} FROM PUBLIC')


def uninstall(apps,editor):
    Event=apps.get_model('inventory','CostValueEvent')
    if Event.objects.filter(delivery_id__isnull=False).exists() or apps.get_model('inventory','CostDeliveryAllocation').objects.exists():raise RuntimeError('Refuse lossy downgrade with valued delivery history')
    s=editor.quote_name(editor.connection.schema_name);previous=import_module('inventory.migrations.0015_empty_coverage_guards')
    editor.execute(f'DROP TRIGGER inventory_delivery_epoch_retirement ON {s}.inventory_costopening')
    for table in ('inventory_stockreservation','inventory_reservationevent'):
        editor.execute(f'DROP TRIGGER inventory_delivery_reservation_fence ON {s}.{table}')
    pool=function(previous.PROOF_SQL,'inventory_guard_cost_pool',prefix='CREATE FUNCTION').replace('CREATE FUNCTION','CREATE OR REPLACE FUNCTION',1)
    editor.execute(pool.format(s=s))
    for name in ('inventory_guard_value_event','inventory_complete_value_event','inventory_fence_opening_stock'):
        editor.execute(function(previous.EVENT_SQL,name).format(s=s))
    editor.execute(f'DROP TRIGGER inventory_delivery_allocation_gate ON {s}.inventory_costdeliveryallocation')
    for table,trigger in [('inventory_costvalueevent','inventory_delivery_value_gate'),('inventory_costvalueline','inventory_delivery_value_gate'),('inventory_costdeliveryallocation','inventory_delivery_allocation_gate')]:
        editor.execute(f'CREATE TRIGGER {trigger} BEFORE INSERT'+(' OR UPDATE OR DELETE' if table.endswith('allocation') else '')+f' ON {s}.{table} FOR EACH ROW EXECUTE FUNCTION {s}.inventory_gate_delivery_cost_storage()')
    editor.execute(old_finance().format(schema=s))
    for fn in ('inventory_guard_delivery_reservation()','inventory_delivery_capacity(bigint,bigint,bigint,bigint,bigint,integer)','inventory_guard_delivery_epoch_retirement()','inventory_check_delivery_plan(jsonb)','inventory_guard_delivery_allocation()','inventory_assert_delivery_journal(uuid)',
               'inventory_complete_delivery_value(uuid)','inventory_delivery_stock_allowed(text,text,jsonb,jsonb)'):
        editor.execute(f'DROP FUNCTION {s}.{fn}')


class Migration(migrations.Migration):
    dependencies=[('inventory','0017_delivery_cost_source'),('finance','0015_delivery_cost_source')]
    operations=[migrations.RunPython(install,uninstall)]
