"""Actual typed standalone issues, exact saved corrections and native completion."""
from importlib import import_module
from django.db import migrations


SQL = r"""
CREATE FUNCTION {s}.inventory_issue_wait_reservation(target uuid) RETURNS bigint
LANGUAGE sql SECURITY INVOKER SET search_path=pg_catalog AS $$
 SELECT count(*) FROM {s}.inventory_costvalueevent e JOIN {s}.inventory_reservationevent r ON r.id=e.reservation_event_id
 WHERE r.reservation_id=target AND e.reservation_snapshot->>'kind'='issue' AND e.reverses_id IS NULL
 AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id)
$$;

CREATE FUNCTION {s}.inventory_issue_budget(snap jsonb) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE n bigint;l bigint;pc bigint;waiting bigint;pool_wait bigint;pending bigint;holds bigint;direction integer;
BEGIN
 direction=CASE WHEN snap->>'kind'='issue' THEN -1 ELSE 1 END;
 SELECT count(*) INTO n FROM {s}.inventory_costvalueevent WHERE epoch_id=(snap->>'epoch_id')::uuid;
 SELECT count(*) INTO l FROM {s}.inventory_costvalueline vl JOIN {s}.inventory_costvalueevent e ON e.id=vl.event_id WHERE e.epoch_id=(snap->>'epoch_id')::uuid;
 SELECT count(*) INTO pc FROM {s}.inventory_costpool WHERE epoch_id=(snap->>'epoch_id')::uuid;
 SELECT count(*) INTO pending FROM {s}.inventory_costvalueevent e WHERE e.epoch_id=(snap->>'epoch_id')::uuid
  AND (e.delivery_id IS NOT NULL OR e.sale_return_id IS NOT NULL OR e.reservation_snapshot->>'kind'='issue') AND e.reverses_id IS NULL
  AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
 SELECT count(*) INTO holds FROM {s}.inventory_stockreservation WHERE branch_id=(snap->>'branch_id')::uuid AND held>0;
 holds=holds-CASE WHEN direction=-1 AND (snap->>'held_after')::bigint=0 THEN 1 ELSE 0 END;
 IF n+1+501-pc+pending-direction+holds>2000 THEN RAISE EXCEPTION 'issue event inverse capacity' USING ERRCODE='23514';END IF;
 SELECT coalesce(sum((SELECT count(*) FROM {s}.inventory_costvalueline vl WHERE vl.event_id=e.id)),0) INTO pending
 FROM {s}.inventory_costvalueevent e WHERE e.epoch_id=(snap->>'epoch_id')::uuid
  AND (e.delivery_id IS NOT NULL OR e.sale_return_id IS NOT NULL OR e.reservation_snapshot->>'kind'='issue') AND e.reverses_id IS NULL
  AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
 IF l+1+1000-pc+pending-direction+holds>80000 THEN RAISE EXCEPTION 'issue line inverse capacity' USING ERRCODE='23514';END IF;
 SELECT count(*) INTO waiting FROM {s}.inventory_costdeliveryallocation a JOIN {s}.inventory_costvalueline vl ON vl.id=a.value_line_id
 JOIN {s}.inventory_costvalueevent e ON e.id=vl.event_id WHERE vl.pool_id=(snap->>'pool_id')::uuid AND e.reverses_id IS NULL
 AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
 waiting=waiting+{s}.inventory_return_wait((snap->>'pool_id')::uuid,NULL,'physical');
 SELECT count(*) INTO holds FROM {s}.inventory_stockreservation WHERE branch_id=(snap->>'branch_id')::uuid AND variant_id=(snap->>'variant_id')::uuid AND held>0;
 holds=holds-CASE WHEN direction=-1 AND (snap->>'held_after')::bigint=0 THEN 1 ELSE 0 END;
 SELECT count(*) INTO pool_wait FROM {s}.inventory_costvalueline vl JOIN {s}.inventory_costvalueevent e ON e.id=vl.event_id WHERE vl.pool_id=(snap->>'pool_id')::uuid AND e.delivery_id IS NOT NULL AND e.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
 pool_wait=pool_wait+{s}.inventory_return_wait((snap->>'pool_id')::uuid,NULL,'pool');
 IF NOT {s}.inventory_version_capacity((snap->>'pool_version')::bigint,pool_wait,1,direction,1+holds)
 OR NOT {s}.inventory_version_capacity((snap->>'balance_version')::bigint,waiting,1,direction,holds)
 THEN RAISE EXCEPTION 'issue pool/physical inverse headroom' USING ERRCODE='23514';END IF;
 waiting={s}.inventory_issue_wait_reservation((snap->>'reservation_id')::uuid);
 IF NOT {s}.inventory_version_capacity((snap->'reservation_before'->>'version')::bigint,waiting,1,direction,
 CASE WHEN (snap->>'held_after')::bigint>0 THEN 1 ELSE 0 END) THEN RAISE EXCEPTION 'issue reservation inverse headroom' USING ERRCODE='23514';END IF;
 IF snap->'position'<>'null'::jsonb THEN
  SELECT count(*) INTO waiting FROM {s}.inventory_costdeliveryallocation a JOIN {s}.sales_saledeliveryline dl ON dl.id=a.delivery_line_id
   JOIN {s}.inventory_stockmovement m ON m.reservation_event_id=dl.stock_event_id JOIN {s}.inventory_costvalueline vl ON vl.id=a.value_line_id
   JOIN {s}.inventory_costvalueevent e ON e.id=vl.event_id WHERE m.position_id=(snap->'position'->>'id')::uuid AND e.reverses_id IS NULL
   AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
  waiting=waiting+{s}.inventory_return_wait(NULL,(snap->'position'->>'id')::uuid,'physical');
  SELECT count(*) INTO holds FROM {s}.inventory_stockreservation WHERE position_id=(snap->'position'->>'id')::uuid AND held>0;
  holds=holds-CASE WHEN direction=-1 AND (snap->>'held_after')::bigint=0 THEN 1 ELSE 0 END;
  IF NOT {s}.inventory_version_capacity((snap->'position'->>'version')::bigint,waiting,1,direction,holds) THEN RAISE EXCEPTION 'issue tracked inverse headroom' USING ERRCODE='23514';END IF;
 END IF;
END $$;

CREATE FUNCTION {s}.inventory_check_issue_plan(data jsonb) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE snap jsonb;ep record;p record;b record;sr record;sp record;v record;cfg record;period record;acc record;orig record;sgn integer;qty bigint;cost numeric;
BEGIN
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 snap=data->'reservation_snapshot';sgn=CASE WHEN snap->>'kind'='issue' THEN -1 ELSE 1 END;qty=(snap->>'amount')::bigint;
 SELECT * INTO ep FROM {s}.inventory_costepoch WHERE id=(data->>'epoch_id')::uuid;
 SELECT * INTO sr FROM {s}.inventory_stockreservation WHERE id=(snap->>'reservation_id')::uuid;
 SELECT * INTO p FROM {s}.inventory_costpool WHERE id=(snap->>'pool_id')::uuid;
 SELECT * INTO b FROM {s}.inventory_stockbalance WHERE id=p.balance_id;
 SELECT cv.*,pr.kind,pr.active AS product_active INTO v FROM {s}.catalog_variant cv JOIN {s}.catalog_product pr ON pr.id=cv.product_id WHERE cv.id=sr.variant_id;
 SELECT * INTO cfg FROM {s}.inventory_costsetuprevision WHERE branch_id=sr.branch_id ORDER BY version DESC LIMIT 1;
 SELECT * INTO period FROM {s}.finance_accountingperiod WHERE id=(snap->'period'->>'id')::uuid;
 IF jsonb_typeof(snap) IS DISTINCT FROM 'object' OR octet_length(snap::text)>1048576 OR ep.id IS NULL OR NOT ep.sealed
 OR sr.id IS NULL OR p.id IS NULL OR b.id IS NULL OR p.epoch_id<>ep.id OR p.variant_id<>sr.variant_id OR b.branch_id<>sr.branch_id
 OR (data->>'sealed')::boolean OR data->>'source_id' IS NOT NULL OR data->>'empty_source_id' IS NOT NULL OR data->>'delivery_id' IS NOT NULL OR data->>'sale_return_id' IS NOT NULL
 OR data->>'order_event_id' IS NOT NULL OR data->>'order_hold_id' IS NOT NULL OR data->>'delivery_snapshot' IS NOT NULL OR data->>'return_snapshot' IS NOT NULL
 OR snap->>'kind' NOT IN('issue','reverse_issue') OR qty IS NULL OR qty NOT BETWEEN 1 AND 1000000
 OR data->>'reservation_event_id' IS DISTINCT FROM snap->>'event_id' OR data->>'created_by_id' IS DISTINCT FROM snap->>'actor_id'
 OR data->>'epoch_id' IS DISTINCT FROM snap->>'epoch_id' OR snap->>'variant_id' IS DISTINCT FROM sr.variant_id::text
 OR snap->>'branch_id' IS DISTINCT FROM sr.branch_id::text OR snap->>'company_id' IS DISTINCT FROM (SELECT id::text FROM public.directory_company WHERE schema_name=TENANT_NAME)
 OR data->>'operation_key'='00000000-0000-0000-0000-000000000000' OR snap->>'operation_key'='00000000-0000-0000-0000-000000000000'
 OR EXISTS(SELECT 1 FROM {s}.sales_orderhold WHERE reservation_id=sr.id) OR EXISTS(SELECT 1 FROM {s}.inventory_reservationevent WHERE id=(snap->>'event_id')::uuid)
 OR NOT EXISTS(SELECT 1 FROM {s}.access_branch WHERE id=sr.branch_id AND active)
 OR NOT EXISTS(SELECT 1 FROM {s}.inventory_costopening op WHERE op.id=ep.opening_id AND op.branch_id=sr.branch_id AND op.setup_id=cfg.id)
 OR snap->'reservation_before' IS DISTINCT FROM jsonb_build_object('version',sr.version,'held',sr.held,'issued',sr.issued,'released',sr.released)
 OR snap->'variant_snapshot' IS DISTINCT FROM sr.variant_snapshot OR (snap->>'reservation_version_after')::bigint<>sr.version::bigint+1
 OR p.quantity IS DISTINCT FROM (snap->>'quantity')::bigint OR p.value IS DISTINCT FROM (snap->>'value')::numeric OR p.version IS DISTINCT FROM (snap->>'pool_version')::integer
 OR p.reserved IS DISTINCT FROM b.reserved OR p.quantity IS DISTINCT FROM b.on_hand OR p.balance_version IS DISTINCT FROM b.version
 OR b.id IS DISTINCT FROM (snap->>'balance_id')::bigint OR b.version IS DISTINCT FROM (snap->>'balance_version')::integer OR b.reserved IS DISTINCT FROM (snap->>'reserved')::bigint
 OR snap->>'day' IS DISTINCT FROM (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Riyadh')::date::text
 OR cfg.id IS NULL OR cfg.state<>'configured' OR cfg.method<>'moving_average' OR cfg.effective_on>(snap->>'day')::date
 OR snap->>'setup_id' IS DISTINCT FROM cfg.id::text OR (snap->>'setup_version')::integer IS DISTINCT FROM cfg.version
 OR period.id IS NULL OR period.state<>'open' OR (snap->>'day')::date NOT BETWEEN period.starts_on AND period.ends_on
 OR snap->'period' IS DISTINCT FROM jsonb_build_object('id',period.id::text,'code',period.code,'name',period.name,'starts_on',period.starts_on::text,'ends_on',period.ends_on::text,'state',period.state,'version',period.version)
 THEN RAISE EXCEPTION 'invalid actual standalone issue plan' USING ERRCODE='23514';END IF;
 PERFORM {s}.inventory_assert_current_book(ep.id,NULL,NULL);
 IF sgn=-1 THEN
  IF sr.cancelled OR qty>sr.held OR NOT v.active OR NOT v.product_active OR v.kind NOT IN('stock_lens','frame','accessory','contact_lens','device')
   OR v.unit IS DISTINCT FROM sr.variant_snapshot->>'unit' OR data->>'reverses_id' IS NOT NULL OR snap->>'original_event_id' IS NOT NULL
  THEN RAISE EXCEPTION 'issue exceeds active held stock' USING ERRCODE='23514';END IF;
  cost=round(p.value*qty/p.quantity,2);
 ELSE
  SELECT * INTO orig FROM {s}.inventory_costvalueevent WHERE id=(data->>'reverses_id')::uuid;
  IF orig.id IS NULL OR NOT orig.sealed OR orig.epoch_id<>ep.id OR orig.reverses_id IS NOT NULL OR orig.reservation_snapshot->>'kind'<>'issue'
   OR snap->>'original_source_id' IS DISTINCT FROM orig.id::text OR snap->>'original_event_id' IS DISTINCT FROM orig.reservation_event_id::text
   OR orig.reservation_snapshot->>'reservation_id' IS DISTINCT FROM sr.id::text OR orig.reservation_snapshot->>'pool_id' IS DISTINCT FROM p.id::text
   OR (orig.reservation_snapshot->>'amount')::bigint<>qty OR qty>sr.issued
   OR EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent WHERE reverses_id=orig.id)
  THEN RAISE EXCEPTION 'saved actual issue correction required' USING ERRCODE='23514';END IF;
  PERFORM {s}.inventory_assert_issue_history(orig.id);cost=(orig.reservation_snapshot->>'total_cost')::numeric;
 END IF;
 IF cost IS NULL OR cost<0 OR cost IS DISTINCT FROM (snap->>'total_cost')::numeric
 OR (snap->>'quantity_after')::bigint IS DISTINCT FROM p.quantity+sgn*qty OR (snap->>'value_after')::numeric IS DISTINCT FROM p.value+sgn*cost
 OR (snap->>'reserved_after')::bigint IS DISTINCT FROM b.reserved+(CASE WHEN sgn=-1 THEN -qty ELSE 0 END)
 OR (snap->>'held_after')::bigint IS DISTINCT FROM sr.held+(CASE WHEN sgn=-1 THEN -qty ELSE 0 END)
 OR (snap->>'issued_after')::bigint IS DISTINCT FROM sr.issued-sgn*qty
 OR (snap->>'released_after')::bigint IS DISTINCT FROM sr.released+(CASE WHEN sgn=1 THEN qty ELSE 0 END)
 THEN RAISE EXCEPTION 'issue exact cost or quantity mismatch' USING ERRCODE='23514';END IF;
 IF sr.position_id IS NULL THEN
  IF snap->'position' IS DISTINCT FROM 'null'::jsonb OR v.kind IN('contact_lens','device') THEN RAISE EXCEPTION 'issue tracking required' USING ERRCODE='23514';END IF;
 ELSE
  SELECT * INTO sp FROM {s}.inventory_stockposition WHERE id=sr.position_id;
  IF sp.id IS NULL OR sp.branch_id<>sr.branch_id OR sp.variant_id<>sr.variant_id
   OR snap->'position'->>'id' IS DISTINCT FROM sp.id::text OR (snap->'position'->>'version')::integer IS DISTINCT FROM sp.version
   OR (snap->'position'->>'on_hand')::bigint IS DISTINCT FROM sp.on_hand OR (snap->'position'->>'reserved')::bigint IS DISTINCT FROM sp.reserved
   OR (sgn=-1 AND (sp.on_hand<qty OR sp.reserved<qty OR EXISTS(SELECT 1 FROM {s}.inventory_stocklot lot WHERE lot.id=sp.lot_id AND lot.expires_on<(snap->>'day')::date)))
   OR (sp.serial<>'' AND sp.on_hand+sgn*qty>1)
  THEN RAISE EXCEPTION 'issue selected tracking mismatch' USING ERRCODE='23514';END IF;
 END IF;
 FOR acc IN SELECT a.*,role FROM (VALUES('inventory_asset',cfg.inventory_asset_id),('cogs',cfg.cogs_id)) map(role,id) LEFT JOIN {s}.finance_account a ON a.id=map.id LOOP
  IF acc.id IS NULL OR NOT acc.active OR acc.is_group OR acc.normal_side<>'debit' OR acc.kind<>(CASE acc.role WHEN 'cogs' THEN 'expense' ELSE 'asset' END)
   OR snap->'accounts'->acc.role IS DISTINCT FROM jsonb_build_object('id',acc.id::text,'code',acc.code,'name',acc.name,'kind',acc.kind,'normal_side',acc.normal_side,'is_group',acc.is_group,'path',acc.path,'depth',acc.depth,'active',acc.active,'version',acc.version,'parent_id',acc.parent_id::text)
   OR EXISTS(WITH RECURSIVE parents AS (SELECT a.id,a.parent_id,a.active,a.is_group,1 depth,ARRAY[a.id] path,false cycle FROM {s}.finance_account a WHERE a.id=acc.id UNION ALL SELECT a.id,a.parent_id,a.active,a.is_group,ancestor.depth+1,ancestor.path||a.id,a.id=ANY(ancestor.path) FROM {s}.finance_account a JOIN parents ancestor ON a.id=ancestor.parent_id WHERE ancestor.depth<=8 AND NOT ancestor.cycle) SELECT 1 FROM parents WHERE NOT active OR cycle OR depth>8 OR (depth>1 AND NOT is_group))
  THEN RAISE EXCEPTION 'issue account mapping mismatch' USING ERRCODE='23514';END IF;
 END LOOP;
 IF cfg.inventory_asset_id=cfg.cogs_id THEN RAISE EXCEPTION 'issue maps must differ' USING ERRCODE='23514';END IF;
 PERFORM {s}.inventory_issue_budget(snap);
END $$;

CREATE FUNCTION {s}.inventory_issue_stock_allowed(tab text,op text,oldj jsonb,newj jsonb) RETURNS boolean
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE ev record;snap jsonb;sgn integer;qty bigint;
BEGIN
 FOR ev IN SELECT * FROM {s}.inventory_costvalueevent WHERE NOT sealed AND reservation_snapshot->>'kind' IN('issue','reverse_issue') LOOP
  snap=ev.reservation_snapshot;sgn=CASE WHEN snap->>'kind'='issue' THEN -1 ELSE 1 END;qty=(snap->>'amount')::bigint;
  IF tab IN('inventory_stockbalance','inventory_stockposition') AND op='UPDATE' THEN
   IF oldj-ARRAY['on_hand','reserved','version'] IS DISTINCT FROM newj-ARRAY['on_hand','reserved','version'] THEN CONTINUE;END IF;
   IF tab='inventory_stockbalance' THEN
    IF newj->>'id' IS DISTINCT FROM snap->>'balance_id' OR oldj->>'on_hand' IS DISTINCT FROM snap->>'quantity'
     OR oldj->>'reserved' IS DISTINCT FROM snap->>'reserved' OR oldj->>'version' IS DISTINCT FROM snap->>'balance_version' THEN CONTINUE;END IF;
   ELSE
    IF newj->>'id' IS DISTINCT FROM snap->'position'->>'id' OR oldj->>'on_hand' IS DISTINCT FROM snap->'position'->>'on_hand'
     OR oldj->>'reserved' IS DISTINCT FROM snap->'position'->>'reserved' OR oldj->>'version' IS DISTINCT FROM snap->'position'->>'version' THEN CONTINUE;END IF;
   END IF;
   IF (newj->>'on_hand')::bigint=(oldj->>'on_hand')::bigint+sgn*qty AND (newj->>'reserved')::bigint=(oldj->>'reserved')::bigint+(CASE WHEN sgn=-1 THEN -qty ELSE 0 END)
    AND (newj->>'version')::bigint=(oldj->>'version')::bigint+1 THEN RETURN true;END IF;
  ELSIF tab='inventory_stockreservation' AND op='UPDATE' AND newj->>'id'=snap->>'reservation_id'
   AND oldj-ARRAY['held','issued','released','version']=newj-ARRAY['held','issued','released','version']
   AND snap->'reservation_before'=jsonb_build_object('version',(oldj->>'version')::integer,'held',(oldj->>'held')::bigint,'issued',(oldj->>'issued')::bigint,'released',(oldj->>'released')::bigint)
   AND (newj->>'version')::integer=(snap->>'reservation_version_after')::integer AND (newj->>'held')::bigint=(snap->>'held_after')::bigint
   AND (newj->>'issued')::bigint=(snap->>'issued_after')::bigint AND (newj->>'released')::bigint=(snap->>'released_after')::bigint THEN RETURN true;
  ELSIF tab='inventory_reservationevent' AND op='INSERT' AND newj->>'id'=snap->>'event_id'
   AND newj->>'reservation_id'=snap->>'reservation_id' AND newj->>'kind'=snap->>'kind' AND (newj->>'quantity')::bigint=qty
   AND (newj->>'version')::integer=(snap->>'reservation_version_after')::integer AND (newj->>'held_after')::bigint=(snap->>'held_after')::bigint
   AND (newj->>'issued_after')::bigint=(snap->>'issued_after')::bigint AND (newj->>'released_after')::bigint=(snap->>'released_after')::bigint
   AND newj->>'reverses_id' IS NOT DISTINCT FROM snap->>'original_event_id' AND newj->>'created_by_id'=ev.created_by_id::text
   AND newj->>'operation_key'=snap->>'operation_key' AND newj->>'payload_digest'=snap->>'payload_digest' AND newj->>'reason'=snap->>'reason' THEN RETURN true;
  ELSIF tab='inventory_stockmovement' AND op='INSERT' AND newj->>'reservation_event_id'=snap->>'event_id'
   AND newj->>'branch_id'=snap->>'branch_id' AND newj->>'variant_id'=snap->>'variant_id'
   AND newj->>'position_id' IS NOT DISTINCT FROM snap->'position'->>'id' AND newj->'variant_snapshot'=snap->'variant_snapshot'
   AND (newj->>'delta')::bigint=sgn*qty AND (newj->>'before')::bigint=(snap->>'quantity')::bigint AND (newj->>'after')::bigint=(snap->>'quantity_after')::bigint
   AND (newj->>'reserved_after')::bigint=(snap->>'reserved_after')::bigint AND newj->>'revision_id' IS NULL AND newj->>'operation_id' IS NULL AND newj->>'return_line_id' IS NULL
   AND EXISTS(SELECT 1 FROM {s}.inventory_reservationevent WHERE id=ev.reservation_event_id) THEN RETURN true;
  END IF;
 END LOOP;
 RETURN false;
END $$;

CREATE FUNCTION {s}.inventory_assert_issue_journal(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE ev record;j record;original record;snap jsonb;amount numeric;
BEGIN
 SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=target;snap=ev.reservation_snapshot;amount=(snap->>'total_cost')::numeric;
 IF ev.id IS NULL OR snap->>'kind' NOT IN('issue','reverse_issue') THEN RAISE EXCEPTION 'typed issue required' USING ERRCODE='23514';END IF;
 SELECT * INTO j FROM {s}.finance_journalentry WHERE cost_issue_id=ev.id;
 IF amount=0 THEN IF j.id IS NOT NULL THEN RAISE EXCEPTION 'zero issue has no fake JE' USING ERRCODE='23514';END IF;RETURN;END IF;
 IF amount IS NULL OR amount<0 OR j.id IS NULL OR j.branch_id::text IS DISTINCT FROM snap->>'branch_id' OR j.currency<>'SAR'
 OR j.created_by_id<>ev.created_by_id OR j.entry_date::text IS DISTINCT FROM snap->>'day' OR j.period_id::text IS DISTINCT FROM snap->'period'->>'id'
 OR j.total_debit<>amount OR j.total_credit<>amount OR (SELECT count(*) FROM {s}.finance_journalline WHERE entry_id=j.id)<>2
 OR NOT EXISTS(SELECT 1 FROM {s}.finance_journaloperation WHERE entry_id=j.id AND kind='issue_cost_posted' AND created_by_id=ev.created_by_id)
 THEN RAISE EXCEPTION 'issue COGS journal incomplete' USING ERRCODE='23514';END IF;
 IF ev.reverses_id IS NULL THEN
  IF j.reverses_id IS NOT NULL OR EXISTS(SELECT 1 FROM {s}.finance_journalline l WHERE l.entry_id=j.id AND NOT (
   (l.position=1 AND l.account_id::text=snap->'accounts'->'cogs'->>'id' AND l.debit=amount AND l.credit=0 AND l.account_snapshot=(snap->'accounts'->'cogs')-'id')
   OR (l.position=2 AND l.account_id::text=snap->'accounts'->'inventory_asset'->>'id' AND l.credit=amount AND l.debit=0 AND l.account_snapshot=(snap->'accounts'->'inventory_asset')-'id')))
  THEN RAISE EXCEPTION 'issue original asset/COGS lines mismatch' USING ERRCODE='23514';END IF;
 ELSE
  SELECT * INTO original FROM {s}.finance_journalentry WHERE cost_issue_id=ev.reverses_id;
  IF original.id IS NULL OR j.reverses_id IS DISTINCT FROM original.id OR EXISTS(SELECT 1 FROM {s}.finance_journalline l WHERE l.entry_id=j.id AND NOT EXISTS(
   SELECT 1 FROM {s}.finance_journalline o WHERE o.entry_id=original.id AND o.position=l.position AND o.account_id=l.account_id AND o.debit=l.credit AND o.credit=l.debit AND o.account_snapshot=l.account_snapshot))
  THEN RAISE EXCEPTION 'issue correction must reverse saved JE' USING ERRCODE='23514';END IF;
 END IF;
END $$;

CREATE FUNCTION {s}.inventory_assert_issue_history(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE ev record;src record;vl record;m record;orig record;snap jsonb;sgn integer;qty bigint;cost numeric;
BEGIN
 SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=target;snap=ev.reservation_snapshot;
 SELECT * INTO src FROM {s}.inventory_reservationevent WHERE id=ev.reservation_event_id;
 SELECT * INTO vl FROM {s}.inventory_costvalueline WHERE event_id=ev.id;
 SELECT * INTO m FROM {s}.inventory_stockmovement WHERE reservation_event_id=src.id;
 sgn=CASE WHEN snap->>'kind'='issue' THEN -1 ELSE 1 END;qty=(snap->>'amount')::bigint;cost=(snap->>'total_cost')::numeric;
 IF ev.id IS NULL OR NOT ev.sealed OR src.id IS NULL OR vl.id IS NULL OR m.id IS NULL OR qty IS NULL OR qty<=0 OR cost IS NULL OR cost<0
 OR ev.order_event_id IS NOT NULL OR ev.order_hold_id IS NOT NULL OR (SELECT count(*) FROM {s}.inventory_costvalueline WHERE event_id=ev.id)<>1
 OR src.id::text IS DISTINCT FROM snap->>'event_id' OR src.reservation_id::text IS DISTINCT FROM snap->>'reservation_id' OR src.kind IS DISTINCT FROM snap->>'kind'
 OR src.quantity<>qty OR src.created_by_id<>ev.created_by_id OR src.created_by_id::text IS DISTINCT FROM snap->>'actor_id'
 OR src.operation_key::text IS DISTINCT FROM snap->>'operation_key' OR src.payload_digest IS DISTINCT FROM snap->>'payload_digest' OR src.reason IS DISTINCT FROM snap->>'reason'
 OR src.version IS DISTINCT FROM (snap->>'reservation_version_after')::integer OR src.held_after IS DISTINCT FROM (snap->>'held_after')::bigint
 OR src.issued_after IS DISTINCT FROM (snap->>'issued_after')::bigint OR src.released_after IS DISTINCT FROM (snap->>'released_after')::bigint
 OR vl.reservation_event_id IS DISTINCT FROM src.id OR vl.pool_id::text IS DISTINCT FROM snap->>'pool_id'
 OR vl.source_line_id IS NOT NULL OR vl.empty_source_id IS NOT NULL OR vl.delivery_id IS NOT NULL OR vl.sale_return_id IS NOT NULL
 OR vl.before_quantity IS DISTINCT FROM (snap->>'quantity')::bigint OR vl.after_quantity IS DISTINCT FROM (snap->>'quantity_after')::bigint
 OR vl.before_value IS DISTINCT FROM (snap->>'value')::numeric OR vl.after_value IS DISTINCT FROM (snap->>'value_after')::numeric
 OR vl.before_version IS DISTINCT FROM (snap->>'pool_version')::integer OR vl.after_version::bigint<>vl.before_version::bigint+1
 OR vl.after_quantity-vl.before_quantity<>sgn*qty OR vl.after_value-vl.before_value<>sgn*cost
 OR m.branch_id::text IS DISTINCT FROM snap->>'branch_id' OR m.variant_id::text IS DISTINCT FROM snap->>'variant_id'
 OR m.position_id::text IS DISTINCT FROM snap->'position'->>'id' OR m.delta<>sgn*qty OR m.before<>vl.before_quantity OR m.after<>vl.after_quantity
 OR m.reserved_after IS DISTINCT FROM (snap->>'reserved_after')::bigint OR m.variant_snapshot IS DISTINCT FROM snap->'variant_snapshot'
 OR snap->>'epoch_id' IS DISTINCT FROM ev.epoch_id::text OR snap->>'company_id' IS DISTINCT FROM (SELECT id::text FROM public.directory_company WHERE schema_name=TENANT_NAME)
 OR NOT EXISTS(SELECT 1 FROM {s}.access_auditevent WHERE actor_id=ev.created_by_id AND target_id=src.id::text AND action='stock.'||src.kind)
 THEN RAISE EXCEPTION 'actual immutable issue history mismatch' USING ERRCODE='23514';END IF;
 IF sgn=-1 THEN
  IF ev.reverses_id IS NOT NULL OR src.reverses_id IS NOT NULL OR vl.reverses_id IS NOT NULL OR cost<>round(vl.before_value*qty/vl.before_quantity,2)
  THEN RAISE EXCEPTION 'saved original issue cost mismatch' USING ERRCODE='23514';END IF;
 ELSE
  SELECT * INTO orig FROM {s}.inventory_costvalueevent WHERE id=ev.reverses_id;
  IF orig.id IS NULL OR NOT orig.sealed OR orig.reservation_snapshot->>'kind'<>'issue' OR orig.reservation_event_id IS DISTINCT FROM src.reverses_id
   OR orig.epoch_id<>ev.epoch_id OR orig.reservation_snapshot->>'pool_id' IS DISTINCT FROM snap->>'pool_id'
   OR orig.reservation_snapshot->>'reservation_id' IS DISTINCT FROM snap->>'reservation_id'
   OR (orig.reservation_snapshot->>'amount')::bigint<>qty OR (orig.reservation_snapshot->>'total_cost')::numeric<>cost
   OR NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueline o WHERE o.id=vl.reverses_id AND o.event_id=orig.id AND o.pool_id=vl.pool_id)
  THEN RAISE EXCEPTION 'saved issue correction lineage mismatch' USING ERRCODE='23514';END IF;
 END IF;
 PERFORM {s}.inventory_assert_issue_journal(target);
END $$;

CREATE FUNCTION {s}.inventory_complete_issue_value(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE ev record;snap jsonb;sgn integer;
BEGIN
 IF pg_trigger_depth()<1 THEN RAISE EXCEPTION 'issue completion requires native deferred trigger' USING ERRCODE='23514';END IF;
 SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=target;IF ev.sealed THEN RETURN;END IF;
 snap=ev.reservation_snapshot;sgn=CASE WHEN snap->>'kind'='issue' THEN -1 ELSE 1 END;
 IF NOT EXISTS(SELECT 1 FROM {s}.inventory_stockreservation r WHERE r.id=(snap->>'reservation_id')::uuid AND r.branch_id::text=snap->>'branch_id'
 AND r.variant_id::text=snap->>'variant_id' AND r.position_id::text IS NOT DISTINCT FROM snap->'position'->>'id'
 AND r.version=(snap->>'reservation_version_after')::integer AND r.held=(snap->>'held_after')::bigint AND r.issued=(snap->>'issued_after')::bigint AND r.released=(snap->>'released_after')::bigint)
 OR NOT EXISTS(SELECT 1 FROM {s}.inventory_stockbalance b WHERE b.id=(snap->>'balance_id')::bigint AND b.on_hand=(snap->>'quantity_after')::bigint AND b.reserved=(snap->>'reserved_after')::bigint AND b.version::bigint=(snap->>'balance_version')::bigint+1)
 OR (snap->'position'<>'null'::jsonb AND NOT EXISTS(SELECT 1 FROM {s}.inventory_stockposition p WHERE p.id=(snap->'position'->>'id')::uuid
 AND p.on_hand=(snap->'position'->>'on_hand')::bigint+sgn*(snap->>'amount')::bigint
 AND p.reserved=(snap->'position'->>'reserved')::bigint+(CASE WHEN sgn=-1 THEN -(snap->>'amount')::bigint ELSE 0 END)
 AND p.version::bigint=(snap->'position'->>'version')::bigint+1))
 THEN RAISE EXCEPTION 'issue physical source incomplete' USING ERRCODE='23514';END IF;
 UPDATE {s}.inventory_costvalueevent SET sealed=true WHERE id=ev.id;
 PERFORM {s}.inventory_assert_issue_history(target);
 UPDATE {s}.inventory_costpool SET quantity=(snap->>'quantity_after')::bigint,value=(snap->>'value_after')::numeric,
 reserved=(snap->>'reserved_after')::bigint,version=(snap->>'pool_version')::integer+1,balance_version=(snap->>'balance_version')::integer+1 WHERE id=(snap->>'pool_id')::uuid;
 PERFORM {s}.inventory_assert_current_book(ev.epoch_id,NULL,NULL);
END $$;

CREATE FUNCTION {s}.inventory_check_issue_line(data jsonb) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE ev record;snap jsonb;
BEGIN
 SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=(data->>'event_id')::uuid;snap=ev.reservation_snapshot;
 IF ev.id IS NULL OR ev.sealed OR snap->>'kind' NOT IN('issue','reverse_issue')
 OR data->>'reservation_event_id' IS DISTINCT FROM ev.reservation_event_id::text OR data->>'pool_id' IS DISTINCT FROM snap->>'pool_id'
 OR data->>'source_line_id' IS NOT NULL OR data->>'empty_source_id' IS NOT NULL OR data->>'delivery_id' IS NOT NULL OR data->>'sale_return_id' IS NOT NULL
 OR (data->>'before_quantity')::bigint IS DISTINCT FROM (snap->>'quantity')::bigint OR (data->>'after_quantity')::bigint IS DISTINCT FROM (snap->>'quantity_after')::bigint
 OR (data->>'before_value')::numeric IS DISTINCT FROM (snap->>'value')::numeric OR (data->>'after_value')::numeric IS DISTINCT FROM (snap->>'value_after')::numeric
 OR (data->>'before_version')::integer IS DISTINCT FROM (snap->>'pool_version')::integer OR (data->>'after_version')::bigint<>(snap->>'pool_version')::bigint+1
 OR (ev.reverses_id IS NULL AND data->>'reverses_id' IS NOT NULL)
 OR (ev.reverses_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueline o WHERE o.id=(data->>'reverses_id')::uuid AND o.event_id=ev.reverses_id AND o.pool_id=(snap->>'pool_id')::uuid))
 THEN RAISE EXCEPTION 'issue exact value line mismatch' USING ERRCODE='23514';END IF;
END $$;
"""


SIGNATURES=('inventory_issue_wait_reservation(uuid)','inventory_issue_budget(jsonb)','inventory_check_issue_plan(jsonb)',
    'inventory_issue_stock_allowed(text,text,jsonb,jsonb)','inventory_assert_issue_journal(uuid)',
    'inventory_assert_issue_history(uuid)','inventory_complete_issue_value(uuid)','inventory_check_issue_line(jsonb)')


def patches(s):
    def block(name,text):return '\n -- ISSUE_COST_BEGIN_'+name+'\n'+text.replace('{s}',s)+'\n -- ISSUE_COST_END_'+name+'\n'
    begin='BEGIN\n'
    source=" IF ev.sealed THEN RETURN NULL; END IF;"
    rules={
      'inventory_check_reservation_plan(jsonb)':[(begin,begin+block('plan'," IF data->'reservation_snapshot'->>'kind' IN('issue','reverse_issue') THEN PERFORM {s}.inventory_check_issue_plan(data);RETURN;END IF;"))],
      'inventory_reservation_allowed(text,text,jsonb,jsonb)':[(begin,begin+block('stock'," IF {s}.inventory_issue_stock_allowed(tab,op,oldj,newj) THEN RETURN true;END IF;")),
        ('snap=ev.reservation_snapshot;','snap=ev.reservation_snapshot; IF snap->>\'kind\' IN(\'issue\',\'reverse_issue\') THEN CONTINUE;END IF;')],
      'inventory_assert_reservation_history(uuid)':[(" snap=ev.reservation_snapshot;"," snap=ev.reservation_snapshot;"+block('history'," IF snap->>'kind' IN('issue','reverse_issue') THEN PERFORM {s}.inventory_assert_issue_history(target);RETURN;END IF;"))],
      'inventory_protect_reservation_history()':[(begin,begin+block('movement'," IF TG_TABLE_NAME='inventory_stockmovement' AND {s}.inventory_issue_stock_allowed(TG_TABLE_NAME,TG_OP,NULL,to_jsonb(NEW)) THEN RETURN NEW;END IF;"))],
      'inventory_guard_value_event()':[("  IF ev.reservation_event_id IS NOT NULL THEN",block('line',"  IF ev.reservation_snapshot->>'kind' IN('issue','reverse_issue') THEN PERFORM {s}.inventory_check_issue_line(to_jsonb(NEW));RETURN NEW;END IF;")+"  IF ev.reservation_event_id IS NOT NULL THEN")],
      'inventory_complete_value_event()':[(source,source+block('complete'," IF ev.reservation_snapshot->>'kind' IN('issue','reverse_issue') THEN PERFORM {s}.inventory_complete_issue_value(ev.id);RETURN NULL;END IF;"))],
      'inventory_guard_cost_pool()':[(" IF TG_OP='UPDATE' THEN"," IF TG_OP='UPDATE' THEN"+block('pool',r'''
 IF pg_trigger_depth()>1 AND (to_jsonb(OLD)-ARRAY['quantity','value','version','balance_version','reserved'])=(to_jsonb(NEW)-ARRAY['quantity','value','version','balance_version','reserved'])
 AND EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent e JOIN {s}.inventory_costvalueline l ON l.event_id=e.id WHERE e.sealed
 AND e.reservation_snapshot->>'kind' IN('issue','reverse_issue') AND l.pool_id=OLD.id AND l.before_quantity=OLD.quantity AND l.before_value=OLD.value AND l.before_version=OLD.version
 AND l.after_quantity=NEW.quantity AND l.after_value=NEW.value AND l.after_version=NEW.version
 AND NEW.reserved=(e.reservation_snapshot->>'reserved_after')::bigint AND NEW.balance_version::bigint=(e.reservation_snapshot->>'balance_version')::bigint+1) THEN RETURN NEW;END IF;
'''))],
      'inventory_assert_current_book(uuid,uuid,uuid)':[(" IF net<>amount THEN",block('net',r'''
 FOR ev IN SELECT * FROM {s}.inventory_costvalueevent WHERE epoch_id=ep.id AND reservation_snapshot->>'kind' IN('issue','reverse_issue') LOOP
  PERFORM {s}.inventory_assert_issue_history(ev.id);
  net=net+(CASE WHEN ev.reverses_id IS NULL THEN -1 ELSE 1 END)*(ev.reservation_snapshot->>'total_cost')::numeric;
  IF closing_source IS NOT NULL AND ev.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=ev.id) THEN RAISE EXCEPTION 'pending issue prevents retirement' USING ERRCODE='23514';END IF;
 END LOOP;
''')+" IF net<>amount THEN"),
        (' IF cnt+501-pools+pending',block('budget',r'''
 SELECT pending+count(*) INTO pending FROM {s}.inventory_costvalueevent e WHERE e.epoch_id=ep.id AND e.reservation_snapshot->>'kind'='issue' AND e.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
 SELECT lines+count(*) INTO lines FROM {s}.inventory_costvalueevent e WHERE e.epoch_id=ep.id AND e.reservation_snapshot->>'kind'='issue' AND e.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
''')+' IF cnt+501-pools+pending')],
      'inventory_reservation_budget(jsonb)':[
       (' IF n+502-p+pending+holds+dh>2000',block('hold_budget',r'''
 SELECT n+count(*) INTO n FROM {s}.inventory_costvalueevent e WHERE e.epoch_id=(snap->>'epoch_id')::uuid AND e.reservation_snapshot->>'kind'='issue' AND e.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
 SELECT l+count(*) INTO l FROM {s}.inventory_costvalueevent e WHERE e.epoch_id=(snap->>'epoch_id')::uuid AND e.reservation_snapshot->>'kind'='issue' AND e.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
''')+' IF n+502-p+pending+holds+dh>2000'),
       ("(snap->>'reservation_version_after')::bigint+(CASE", "(snap->>'reservation_version_after')::bigint+"+s+".inventory_issue_wait_reservation((snap->>'reservation_id')::uuid)+(CASE")],
      'inventory_check_delivery_versions(jsonb)':[("  IF NOT "+s+".inventory_version_capacity((r->>'reservation_version')::bigint,waiting,",block('delivery_reservation'," waiting=waiting+{s}.inventory_issue_wait_reservation((r->>'reservation_id')::uuid);")+"  IF NOT "+s+".inventory_version_capacity((r->>'reservation_version')::bigint,waiting,")],
      'finance_validate_journal()':[
       ('original.cost_return_id AS original_cost_return,','original.cost_return_id AS original_cost_return, original.cost_issue_id AS original_cost_issue,'),
       ("OR (e.cost_return_id IS NOT NULL AND op.kind='return_cost_posted' AND op.draft_id IS NULL)","OR (e.cost_return_id IS NOT NULL AND op.kind='return_cost_posted' AND op.draft_id IS NULL) OR (e.cost_issue_id IS NOT NULL AND op.kind='issue_cost_posted' AND op.draft_id IS NULL)"),
       ('        IF item.cost_return_id IS NOT NULL THEN',block('finance',r'''
 IF item.cost_issue_id IS NOT NULL THEN PERFORM {s}.inventory_assert_issue_journal(item.cost_issue_id);END IF;
 IF item.original_cost_issue IS NOT NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent e WHERE e.id=item.cost_issue_id AND e.reverses_id=item.original_cost_issue AND e.reservation_snapshot->>'kind'='reverse_issue') THEN RAISE EXCEPTION 'generic issue cost reversal denied' USING ERRCODE='23514';END IF;
''')+'        IF item.cost_return_id IS NOT NULL THEN')]
    }
    # Shared pending-return counter includes standalone issue inverse slots.
    # Its pool/physical callers already protect return/delivery/hold paths.
    rules['inventory_return_wait(uuid,uuid,text)']=[(' END\n'," END + (SELECT count(*) FROM "+s+".inventory_costvalueevent e JOIN "+s+".inventory_costvalueline l ON l.event_id=e.id JOIN "+s+".inventory_stockmovement m ON m.reservation_event_id=e.reservation_event_id WHERE e.reservation_snapshot->>'kind'='issue' AND e.reverses_id IS NULL AND (pool IS NULL OR l.pool_id=pool) AND (pos IS NULL OR m.position_id=pos) AND NOT EXISTS(SELECT 1 FROM "+s+".inventory_costvalueevent c WHERE c.reverses_id=e.id))\n")]
    for name in ('inventory_check_delivery_plan(jsonb)','inventory_check_return_plan(jsonb)'):
        # Applied to exact pending-source predicates in install, stored here for symmetric reversal.
        rules[name]=[("(ev.delivery_id IS NOT NULL OR ev.sale_return_id IS NOT NULL) AND ev.reverses_id IS NULL","(ev.delivery_id IS NOT NULL OR ev.sale_return_id IS NOT NULL OR ev.reservation_snapshot->>'kind'='issue') AND ev.reverses_id IS NULL")] if name.startswith('inventory_check_delivery') else [("(e.delivery_id IS NOT NULL OR e.sale_return_id IS NOT NULL) AND e.reverses_id IS NULL","(e.delivery_id IS NOT NULL OR e.sale_return_id IS NOT NULL OR e.reservation_snapshot->>'kind'='issue') AND e.reverses_id IS NULL")]
    return rules


def definition(editor,signature):
    with editor.connection.cursor() as cursor:
        cursor.execute('SELECT pg_get_functiondef(to_regprocedure(%s))',[editor.connection.schema_name+'.'+signature]);row=cursor.fetchone()
    if row is None or row[0] is None:raise RuntimeError('Missing installed issue dependency '+signature)
    return row[0]


def install(apps,editor):
    s=editor.quote_name(editor.connection.schema_name)
    editor.execute(SQL.replace('{s}',s).replace('TENANT_NAME',editor.quote_value(editor.connection.schema_name)))
    for signature,changes in patches(s).items():
        text=definition(editor,signature)
        for old,new in changes:
            if text.count(old)!=(3 if signature=='inventory_check_return_plan(jsonb)' else 2 if signature=='inventory_check_delivery_plan(jsonb)' else 1):raise RuntimeError('Unexpected installed issue guard '+signature+' '+old[:60])
            text=text.replace(old,new)
        editor.execute(text)
    for signature in SIGNATURES:editor.execute(f'REVOKE ALL ON FUNCTION {s}.{signature} FROM PUBLIC')


def uninstall(apps,editor):
    Event=apps.get_model('inventory','CostValueEvent').objects.using(editor.connection.alias)
    if (Event.filter(reservation_snapshot__kind__in=['issue','reverse_issue']).exists()
        or apps.get_model('finance','JournalEntry').objects.using(editor.connection.alias).filter(cost_issue_id__isnull=False).exists()
        or apps.get_model('finance','JournalOperation').objects.using(editor.connection.alias).filter(kind='issue_cost_posted').exists()):
        raise RuntimeError('Refuse lossy standalone issue history downgrade')
    s=editor.quote_name(editor.connection.schema_name)
    for signature,changes in reversed(list(patches(s).items())):
        text=definition(editor,signature)
        for old,new in reversed(changes):
            if text.count(new)!=(3 if signature=='inventory_check_return_plan(jsonb)' else 2 if signature=='inventory_check_delivery_plan(jsonb)' else 1):raise RuntimeError('Unexpected protected issue guard '+signature)
            text=text.replace(new,old)
        editor.execute(text)
    for signature in reversed(SIGNATURES):editor.execute(f'DROP FUNCTION {s}.{signature}')


class Migration(migrations.Migration):
    dependencies=[('inventory','0023_atomic_return_cost'),('finance','0017_issue_cost_source')]
    operations=[migrations.RunPython(install,uninstall)]
