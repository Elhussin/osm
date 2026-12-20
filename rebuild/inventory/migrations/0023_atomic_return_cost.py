"""Actual saved-cost return completion; no public cutover switch."""
from importlib import import_module
from django.db import migrations


SQL=r"""
CREATE FUNCTION {s}.inventory_return_wait(pool uuid,pos uuid,mode text) RETURNS bigint
LANGUAGE sql SECURITY INVOKER SET search_path=pg_catalog AS $$
 SELECT CASE WHEN mode='pool' THEN (
  SELECT count(*) FROM {s}.inventory_costvalueline l JOIN {s}.inventory_costvalueevent e ON e.id=l.event_id
   WHERE l.pool_id=pool AND e.sale_return_id IS NOT NULL AND e.reverses_id IS NULL
    AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id)) ELSE (
  SELECT count(*) FROM {s}.inventory_costreturnallocation a JOIN {s}.inventory_costvalueline l ON l.id=a.value_line_id
   JOIN {s}.inventory_costvalueevent e ON e.id=l.event_id JOIN {s}.sales_salereturnline rl ON rl.id=a.return_line_id
   JOIN {s}.sales_saledeliveryline dl ON dl.id=rl.delivery_line_id JOIN {s}.inventory_stockmovement m ON m.reservation_event_id=dl.stock_event_id
   WHERE (pool IS NULL OR l.pool_id=pool) AND (pos IS NULL OR m.position_id=pos) AND e.reverses_id IS NULL
    AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id)) END
$$;

CREATE FUNCTION {s}.inventory_check_return_plan(data jsonb) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
#variable_conflict use_column
DECLARE snap jsonb;d record;inv record;ep record;cfg record;period record;acc record;r jsonb;g jsonb;pg jsonb;
 orig record;dl record;m record;cv record;sp record;b record;p record;old record;oldalloc record;
 used bigint;used_value numeric;expected numeric;qty bigint;cost numeric;cnt bigint;total numeric=0;sgn integer;
 n bigint;ln bigint;pc bigint;pending bigint;pending_lines bigint;holds bigint;wait bigint;step bigint;
BEGIN
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 snap=data->'return_snapshot';
 SELECT * INTO d FROM {s}.sales_salereturn WHERE id=(data->>'sale_return_id')::uuid;
 SELECT * INTO inv FROM {s}.sales_invoice WHERE id=d.invoice_id;
 SELECT * INTO ep FROM {s}.inventory_costepoch WHERE id=(data->>'epoch_id')::uuid;
 SELECT setup.* INTO cfg FROM {s}.inventory_costsetuprevision setup WHERE branch_id=inv.branch_id ORDER BY version DESC LIMIT 1;
 SELECT * INTO period FROM {s}.finance_accountingperiod WHERE id=(snap->'period'->>'id')::uuid;
 sgn=CASE WHEN d.reverses_id IS NULL THEN 1 ELSE -1 END;
 IF jsonb_typeof(snap) IS DISTINCT FROM 'object' OR octet_length(snap::text)>1048576
  OR d.id IS NULL OR d.sealed OR inv.id IS NULL OR ep.id IS NULL OR NOT ep.sealed
  OR (data->>'sealed')::boolean OR data->>'created_by_id' IS DISTINCT FROM d.created_by_id::text
  OR data->>'source_id' IS NOT NULL OR data->>'delivery_id' IS NOT NULL OR data->>'reservation_event_id' IS NOT NULL OR data->>'empty_source_id' IS NOT NULL
  OR data->>'operation_key'='00000000-0000-0000-0000-000000000000'
  OR snap->>'company_id' IS DISTINCT FROM (SELECT id::text FROM public.directory_company WHERE schema_name=TENANT_NAME)
  OR snap->>'actor_id' IS DISTINCT FROM d.created_by_id::text OR snap->>'sale_return_id' IS DISTINCT FROM d.id::text
  OR snap->>'invoice_id' IS DISTINCT FROM d.invoice_id::text OR snap->>'delivery_id' IS DISTINCT FROM d.delivery_id::text
  OR snap->>'branch_id' IS DISTINCT FROM inv.branch_id::text OR snap->>'epoch_id' IS DISTINCT FROM ep.id::text
  OR NOT EXISTS(SELECT 1 FROM {s}.access_branch WHERE id=inv.branch_id AND active)
  OR NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent source WHERE source.id=(snap->>'source_event_id')::uuid AND source.delivery_id=d.delivery_id AND source.epoch_id=ep.id AND source.sealed AND source.reverses_id IS NULL)
  OR (snap->>'return_version')::integer IS DISTINCT FROM d.sequence-1
  OR snap->>'operation_key' IS DISTINCT FROM d.operation_key::text OR snap->>'payload_digest' IS DISTINCT FROM d.payload_digest
  OR snap->>'reason' IS DISTINCT FROM d.reason OR (snap->>'sequence')::integer IS DISTINCT FROM d.sequence
  OR snap->>'day' IS DISTINCT FROM d.day::text OR snap->>'kind' IS DISTINCT FROM (CASE WHEN sgn=1 THEN 'return' ELSE 'correction' END)
  OR cfg.id IS NULL OR cfg.state<>'configured' OR cfg.method<>'moving_average' OR cfg.effective_on>d.day
  OR cfg.id::text IS DISTINCT FROM snap->>'setup_id' OR cfg.version IS DISTINCT FROM (snap->>'setup_version')::integer
  OR NOT EXISTS(SELECT 1 FROM {s}.inventory_costopening op WHERE op.id=ep.opening_id AND op.branch_id=inv.branch_id AND op.setup_id=cfg.id)
  OR period.id IS NULL OR period.state<>'open' OR d.day NOT BETWEEN period.starts_on AND period.ends_on
  OR period.version IS DISTINCT FROM (snap->'period'->>'version')::integer
  OR jsonb_typeof(snap->'rows') IS DISTINCT FROM 'array' OR jsonb_array_length(snap->'rows') NOT BETWEEN 1 AND 40
  OR jsonb_typeof(snap->'pools') IS DISTINCT FROM 'array' OR jsonb_array_length(snap->'pools')>40
  OR jsonb_typeof(snap->'positions') IS DISTINCT FROM 'array' OR jsonb_array_length(snap->'positions')>40
  OR EXISTS(SELECT 1 FROM {s}.sales_saledelivery c WHERE c.reverses_id=d.delivery_id)
  OR EXISTS(SELECT 1 FROM {s}.sales_invoicereversal WHERE invoice_id=inv.id)
 THEN RAISE EXCEPTION 'invalid actual return source/context' USING ERRCODE='23514';END IF;
 PERFORM {s}.inventory_assert_current_book(ep.id,NULL,NULL);
 IF sgn=1 THEN
  IF data->>'reverses_id' IS NOT NULL OR snap->>'original_event_id' IS NOT NULL THEN RAISE EXCEPTION 'initial return cannot reverse source' USING ERRCODE='23514';END IF;
 ELSE
  SELECT * INTO old FROM {s}.inventory_costvalueevent WHERE id=(data->>'reverses_id')::uuid;
  IF old.id IS NULL OR NOT old.sealed OR old.sale_return_id IS DISTINCT FROM d.reverses_id OR old.epoch_id<>ep.id OR old.reverses_id IS NOT NULL
   OR snap->>'original_event_id' IS DISTINCT FROM old.id::text
  THEN RAISE EXCEPTION 'actual saved return correction required' USING ERRCODE='23514';END IF;
  PERFORM {s}.inventory_assert_return_history(old.id);
 END IF;
 FOR acc IN SELECT a.*,role FROM (VALUES('inventory_asset',cfg.inventory_asset_id),('cogs',cfg.cogs_id)) map(role,id)
  LEFT JOIN {s}.finance_account a ON a.id=map.id LOOP
  IF acc.id IS NULL OR NOT acc.active OR acc.is_group OR acc.normal_side<>'debit' OR acc.kind<>(CASE acc.role WHEN 'cogs' THEN 'expense' ELSE 'asset' END)
   OR snap->'accounts'->acc.role IS DISTINCT FROM jsonb_build_object('id',acc.id::text,'code',acc.code,'name',acc.name,
    'kind',acc.kind,'normal_side',acc.normal_side,'is_group',acc.is_group,'path',acc.path,'depth',acc.depth,'active',acc.active,'version',acc.version,'parent_id',acc.parent_id::text)
  THEN RAISE EXCEPTION 'return cost account snapshot mismatch' USING ERRCODE='23514';END IF;
 END LOOP;
 IF cfg.inventory_asset_id=cfg.cogs_id OR EXISTS(WITH RECURSIVE tree AS (
  SELECT a.id,a.parent_id,a.kind,a.active,a.is_group,1 depth,ARRAY[a.id] path,false cycle FROM {s}.finance_account a WHERE a.id IN(cfg.inventory_asset_id,cfg.cogs_id)
  UNION ALL SELECT a.id,a.parent_id,a.kind,a.active,a.is_group,t.depth+1,t.path||a.id,a.id=ANY(t.path) FROM tree t JOIN {s}.finance_account a ON a.id=t.parent_id WHERE t.depth<=8 AND NOT t.cycle)
  SELECT 1 FROM tree t LEFT JOIN {s}.finance_account child ON child.parent_id=t.id WHERE NOT t.active OR t.cycle OR t.depth>8 OR (t.depth>1 AND NOT t.is_group) OR (child.id IS NOT NULL AND child.kind<>t.kind))
 THEN RAISE EXCEPTION 'return cost account tree invalid' USING ERRCODE='23514';END IF;
 IF (SELECT count(DISTINCT x->>'position') FROM jsonb_array_elements(snap->'rows') x)<>jsonb_array_length(snap->'rows')
  OR (SELECT count(DISTINCT x->>'pool_id') FROM jsonb_array_elements(snap->'pools') x)<>jsonb_array_length(snap->'pools')
  OR (SELECT count(DISTINCT x->>'id') FROM jsonb_array_elements(snap->'positions') x)<>jsonb_array_length(snap->'positions')
 THEN RAISE EXCEPTION 'duplicate return plan identity' USING ERRCODE='23514';END IF;
 FOR r IN SELECT * FROM jsonb_array_elements(snap->'rows') LOOP
  SELECT * INTO dl FROM {s}.sales_saledeliveryline WHERE id=(r->>'delivery_line_id')::bigint;
  IF dl.id IS NULL OR dl.delivery_id<>d.delivery_id OR dl.position IS DISTINCT FROM (r->>'position')::integer
   OR (r->>'quantity')::bigint NOT BETWEEN 1 AND dl.quantity
  THEN RAISE EXCEPTION 'actual delivered return quantity required' USING ERRCODE='23514';END IF;
  SELECT coalesce(sum(rl.quantity),0) INTO used FROM {s}.sales_salereturnline rl JOIN {s}.sales_salereturn doc ON doc.id=rl.document_id
   WHERE rl.delivery_line_id=dl.id AND doc.sequence<d.sequence AND doc.reverses_id IS NULL
    AND NOT EXISTS(SELECT 1 FROM {s}.sales_salereturn c WHERE c.reverses_id=doc.id AND c.sequence<d.sequence);
  IF dl.stock_event_id IS NULL THEN
   IF r->'stock' IS DISTINCT FROM 'false'::jsonb OR r->'cost' IS DISTINCT FROM 'null'::jsonb OR (sgn=1 AND (used+(r->>'quantity')::bigint>dl.quantity OR used IS DISTINCT FROM (r->>'previously_returned')::bigint)) THEN RAISE EXCEPTION 'service has no stock cost' USING ERRCODE='23514';END IF;
   CONTINUE;
  END IF;
  SELECT a.*,ev.id AS event,ev.epoch_id,ev.sealed INTO orig FROM {s}.inventory_costdeliveryallocation a JOIN {s}.inventory_costvalueline vl ON vl.id=a.value_line_id
   JOIN {s}.inventory_costvalueevent ev ON ev.id=vl.event_id WHERE a.delivery_line_id=dl.id AND ev.delivery_id=dl.delivery_id;
  SELECT * INTO m FROM {s}.inventory_stockmovement WHERE reservation_event_id=dl.stock_event_id;
  IF orig.id IS NULL OR NOT orig.sealed OR orig.epoch_id<>ep.id OR orig.reverses_id IS NOT NULL OR orig.quantity<>dl.quantity OR orig.event::text IS DISTINCT FROM snap->>'source_event_id'
   OR r->'stock' IS DISTINCT FROM 'true'::jsonb OR orig.id::text IS DISTINCT FROM r->>'allocation_id'
   OR orig.value_line_id::text IS DISTINCT FROM r->>'value_line_id' OR orig.value IS DISTINCT FROM (r->>'source_cost')::numeric
   OR m.id IS NULL OR m.variant_id::text IS DISTINCT FROM r->>'variant_id' OR m.position_id::text IS DISTINCT FROM r->>'position_id'
  THEN RAISE EXCEPTION 'original delivered allocation required' USING ERRCODE='23514';END IF;
  PERFORM {s}.inventory_assert_delivery_journal(orig.event);
  IF sgn=1 THEN
   IF used+(r->>'quantity')::bigint>dl.quantity OR used IS DISTINCT FROM (r->>'previously_returned')::bigint
    OR EXISTS(SELECT 1 FROM {s}.sales_salereturnline rl JOIN {s}.sales_salereturn doc ON doc.id=rl.document_id
      LEFT JOIN {s}.inventory_costreturnallocation a ON a.return_line_id=rl.id LEFT JOIN {s}.inventory_costvalueline vl ON vl.id=a.value_line_id
      LEFT JOIN {s}.inventory_costvalueevent e ON e.id=vl.event_id WHERE rl.delivery_line_id=dl.id AND doc.sequence<d.sequence AND doc.reverses_id IS NULL
       AND NOT EXISTS(SELECT 1 FROM {s}.sales_salereturn c WHERE c.reverses_id=doc.id AND c.sequence<d.sequence)
       AND (a.id IS NULL OR a.original_allocation_id<>orig.id OR e.sale_return_id IS DISTINCT FROM doc.id OR NOT e.sealed))
   THEN RAISE EXCEPTION 'unproved or exhausted original return consumption' USING ERRCODE='23514';END IF;
   SELECT coalesce(sum(a.value),0) INTO used_value FROM {s}.inventory_costreturnallocation a JOIN {s}.sales_salereturnline rl ON rl.id=a.return_line_id
    JOIN {s}.sales_salereturn doc ON doc.id=rl.document_id WHERE a.original_allocation_id=orig.id AND doc.sequence<d.sequence AND doc.reverses_id IS NULL
     AND NOT EXISTS(SELECT 1 FROM {s}.sales_salereturn c WHERE c.reverses_id=doc.id AND c.sequence<d.sequence);
   expected=round(orig.value*(used+(r->>'quantity')::bigint)/orig.quantity,2)-round(orig.value*used/orig.quantity,2);
   IF used_value<>round(orig.value*used/orig.quantity,2) OR r->>'reverses_allocation_id' IS NOT NULL THEN RAISE EXCEPTION 'saved source prefix mismatch' USING ERRCODE='23514';END IF;
  ELSE
   SELECT a.* INTO oldalloc FROM {s}.inventory_costreturnallocation a JOIN {s}.sales_salereturnline rl ON rl.id=a.return_line_id
    WHERE rl.document_id=d.reverses_id AND rl.delivery_line_id=dl.id;
   IF oldalloc.id IS NULL OR oldalloc.original_allocation_id<>orig.id OR oldalloc.quantity<>(r->>'quantity')::bigint
    OR oldalloc.id::text IS DISTINCT FROM r->>'reverses_allocation_id' THEN RAISE EXCEPTION 'saved restored allocation required' USING ERRCODE='23514';END IF;
   expected=oldalloc.value;
  END IF;
  IF expected IS DISTINCT FROM (r->>'cost')::numeric THEN RAISE EXCEPTION 'return saved cost amount mismatch' USING ERRCODE='23514';END IF;
  SELECT v.*,pr.active AS product_active,pr.kind INTO cv FROM {s}.catalog_variant v JOIN {s}.catalog_product pr ON pr.id=v.product_id WHERE v.id=m.variant_id;
  IF sgn=1 AND (NOT cv.active OR NOT cv.product_active) THEN RAISE EXCEPTION 'inactive return stock' USING ERRCODE='23514';END IF;
  IF m.position_id IS NOT NULL THEN
   SELECT spx.*,lot.expires_on INTO sp FROM {s}.inventory_stockposition spx LEFT JOIN {s}.inventory_stocklot lot ON lot.id=spx.lot_id WHERE spx.id=m.position_id;
   IF sp.id IS NULL OR sp.branch_id<>inv.branch_id OR sp.variant_id<>m.variant_id OR (sgn=1 AND sp.expires_on<d.day)
    THEN RAISE EXCEPTION 'return selected identity invalid' USING ERRCODE='23514';END IF;
  END IF;
 END LOOP;
 FOR g IN SELECT * FROM jsonb_array_elements(snap->'pools') LOOP
  SELECT * INTO p FROM {s}.inventory_costpool WHERE id=(g->>'pool_id')::uuid;
  SELECT * INTO b FROM {s}.inventory_stockbalance WHERE id=p.balance_id;
  SELECT sum((x->>'quantity')::bigint),sum((x->>'cost')::numeric),count(*) INTO qty,cost,cnt FROM jsonb_array_elements(snap->'rows') x WHERE x->>'variant_id'=g->>'variant_id' AND x->'stock'='true'::jsonb;
  IF p.id IS NULL OR p.epoch_id<>ep.id OR p.variant_id::text IS DISTINCT FROM g->>'variant_id' OR b.id IS NULL OR b.branch_id<>inv.branch_id
   OR b.id IS DISTINCT FROM (g->>'balance_id')::bigint OR p.quantity<>b.on_hand OR p.reserved<>b.reserved OR p.balance_version<>b.version
   OR p.quantity IS DISTINCT FROM (g->>'quantity_before')::bigint OR p.value IS DISTINCT FROM (g->>'value_before')::numeric
   OR p.version IS DISTINCT FROM (g->>'pool_version')::integer OR b.version IS DISTINCT FROM (g->>'balance_version')::integer OR p.reserved IS DISTINCT FROM (g->>'reserved')::bigint
   OR qty IS DISTINCT FROM (g->>'quantity')::bigint OR cost IS DISTINCT FROM (g->>'cost')::numeric OR cnt IS DISTINCT FROM (g->>'stock_line_count')::bigint
   OR (g->>'quantity_after')::numeric IS DISTINCT FROM p.quantity::numeric+sgn*qty OR (g->>'value_after')::numeric IS DISTINCT FROM p.value+sgn*cost
   OR (g->>'quantity_after')::numeric NOT BETWEEN b.reserved AND 9223372036854775807 OR (g->>'value_after')::numeric NOT BETWEEN 0 AND 9999999999999999.99
   OR ((g->>'quantity_after')::bigint=0 AND (g->>'value_after')::numeric<>0)
   OR (g->>'pool_version_after')::bigint<>p.version::bigint+1 OR (g->>'balance_version_after')::bigint<>b.version::bigint+cnt
  THEN RAISE EXCEPTION 'return current value/physical transition mismatch' USING ERRCODE='23514';END IF;
  total=total+cost;
 END LOOP;
 IF total IS DISTINCT FROM (snap->>'total_cost')::numeric OR jsonb_array_length(snap->'pools')<>(SELECT count(DISTINCT x->>'variant_id') FROM jsonb_array_elements(snap->'rows') x WHERE x->'stock'='true'::jsonb)
  OR jsonb_array_length(snap->'positions')<>(SELECT count(DISTINCT x->>'position_id') FROM jsonb_array_elements(snap->'rows') x WHERE x->>'position_id' IS NOT NULL)
 THEN RAISE EXCEPTION 'return cost group coverage mismatch' USING ERRCODE='23514';END IF;
 FOR pg IN SELECT * FROM jsonb_array_elements(snap->'positions') LOOP
  SELECT * INTO sp FROM {s}.inventory_stockposition WHERE id=(pg->>'id')::uuid;
  SELECT sum((x->>'quantity')::bigint),count(*) INTO qty,cnt FROM jsonb_array_elements(snap->'rows') x WHERE x->>'position_id'=pg->>'id';
  IF sp.id IS NULL OR sp.on_hand IS DISTINCT FROM (pg->>'on_hand')::bigint OR sp.reserved IS DISTINCT FROM (pg->>'reserved')::bigint OR sp.version IS DISTINCT FROM (pg->>'version')::integer
   OR qty IS DISTINCT FROM (pg->>'quantity')::bigint OR cnt IS DISTINCT FROM (pg->>'line_count')::bigint OR (pg->>'version_after')::bigint<>sp.version::bigint+cnt
   OR (pg->>'on_hand_after')::numeric IS DISTINCT FROM sp.on_hand::numeric+sgn*qty OR (pg->>'on_hand_after')::numeric NOT BETWEEN sp.reserved AND 9223372036854775807
   OR (sp.serial IS NOT NULL AND (pg->>'on_hand_after')::bigint>1)
  THEN RAISE EXCEPTION 'return tracked transition mismatch' USING ERRCODE='23514';END IF;
 END LOOP;
 SELECT count(*) INTO n FROM {s}.inventory_costvalueevent WHERE epoch_id=ep.id;
 SELECT count(*) INTO ln FROM {s}.inventory_costvalueline l JOIN {s}.inventory_costvalueevent e ON e.id=l.event_id WHERE e.epoch_id=ep.id;
 SELECT count(*) INTO pc FROM {s}.inventory_costpool WHERE epoch_id=ep.id;
 SELECT count(*) INTO pending FROM {s}.inventory_costvalueevent e WHERE e.epoch_id=ep.id AND (e.delivery_id IS NOT NULL OR e.sale_return_id IS NOT NULL) AND e.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
 SELECT count(*) INTO pending_lines FROM {s}.inventory_costvalueline l JOIN {s}.inventory_costvalueevent e ON e.id=l.event_id WHERE e.epoch_id=ep.id AND (e.delivery_id IS NOT NULL OR e.sale_return_id IS NOT NULL) AND e.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
 SELECT count(*) INTO holds FROM {s}.inventory_stockreservation WHERE branch_id=inv.branch_id AND held>0;
 cnt=jsonb_array_length(snap->'pools');
 IF n+1+501-pc+pending+sgn+holds>2000 OR ln+cnt+1000-pc+pending_lines+sgn*cnt+holds>80000 THEN RAISE EXCEPTION 'return correction/event capacity exhausted' USING ERRCODE='23514';END IF;
 FOR g IN SELECT * FROM jsonb_array_elements(snap->'pools') LOOP
  SELECT count(*) INTO wait FROM {s}.inventory_costvalueline l JOIN {s}.inventory_costvalueevent e ON e.id=l.event_id WHERE l.pool_id=(g->>'pool_id')::uuid AND (e.delivery_id IS NOT NULL OR e.sale_return_id IS NOT NULL) AND e.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
  SELECT count(*) INTO holds FROM {s}.inventory_stockreservation WHERE branch_id=inv.branch_id AND variant_id=(g->>'variant_id')::uuid AND held>0;
  IF (g->>'pool_version')::bigint+1+wait+sgn+holds+1>2147483647 THEN RAISE EXCEPTION 'return pool correction/retirement headroom exhausted' USING ERRCODE='23514';END IF;
  SELECT count(*) INTO wait FROM {s}.inventory_costdeliveryallocation a JOIN {s}.inventory_costvalueline l ON l.id=a.value_line_id JOIN {s}.inventory_costvalueevent e ON e.id=l.event_id WHERE l.pool_id=(g->>'pool_id')::uuid AND e.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
  wait=wait+{s}.inventory_return_wait((g->>'pool_id')::uuid,NULL,'physical');step=(g->>'stock_line_count')::bigint;
  IF (g->>'balance_version')::bigint+step+wait+sgn*step+holds>2147483647 THEN RAISE EXCEPTION 'return physical correction headroom exhausted' USING ERRCODE='23514';END IF;
 END LOOP;
 FOR pg IN SELECT * FROM jsonb_array_elements(snap->'positions') LOOP
  SELECT count(*) INTO wait FROM {s}.inventory_costdeliveryallocation a JOIN {s}.inventory_costvalueline l ON l.id=a.value_line_id JOIN {s}.inventory_costvalueevent e ON e.id=l.event_id JOIN {s}.sales_saledeliveryline dl ON dl.id=a.delivery_line_id JOIN {s}.inventory_stockmovement m ON m.reservation_event_id=dl.stock_event_id WHERE m.position_id=(pg->>'id')::uuid AND e.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
  wait=wait+{s}.inventory_return_wait(NULL,(pg->>'id')::uuid,'physical');step=(pg->>'line_count')::bigint;
  SELECT count(*) INTO holds FROM {s}.inventory_stockreservation WHERE position_id=(pg->>'id')::uuid AND held>0;
  IF (pg->>'version')::bigint+step+wait+sgn*step+holds>2147483647 THEN RAISE EXCEPTION 'return identity correction headroom exhausted' USING ERRCODE='23514';END IF;
 END LOOP;
END $$;
"""

SQL+=r"""
CREATE FUNCTION {s}.inventory_return_stock_allowed(tab text,op text,before_row jsonb,after_row jsonb) RETURNS boolean
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE leg record;r jsonb;g jsonb;pg jsonb;snap jsonb;sgn integer;q bigint;held bigint;v bigint;prior_qty bigint;prior_count bigint;
BEGIN
 IF tab NOT IN('inventory_stockbalance','inventory_stockposition','inventory_stockmovement')
  OR (tab='inventory_stockmovement' AND op<>'INSERT') OR (tab<>'inventory_stockmovement' AND op<>'UPDATE') THEN RETURN false;END IF;
 FOR leg IN SELECT a.*,rl.document_id,dl.position,ev.return_snapshot,d.reverses_id AS document_reverses,ev.created_by_id AS actor,d.created_by_id,
   m.variant_snapshot AS original_snapshot
  FROM {s}.inventory_costreturnallocation a JOIN {s}.sales_salereturnline rl ON rl.id=a.return_line_id
  JOIN {s}.sales_saledeliveryline dl ON dl.id=rl.delivery_line_id JOIN {s}.sales_salereturn d ON d.id=rl.document_id
  JOIN {s}.inventory_costvalueline vl ON vl.id=a.value_line_id JOIN {s}.inventory_costvalueevent ev ON ev.id=vl.event_id
  JOIN {s}.inventory_stockmovement m ON m.reservation_event_id=dl.stock_event_id
  WHERE NOT ev.sealed AND ev.sale_return_id=d.id LOOP
  snap=leg.return_snapshot;sgn=CASE WHEN leg.document_reverses IS NULL THEN 1 ELSE -1 END;
  SELECT x INTO r FROM jsonb_array_elements(snap->'rows') x WHERE (x->>'position')::integer=leg.position;
  SELECT x INTO g FROM jsonb_array_elements(snap->'pools') x WHERE x->>'variant_id'=r->>'variant_id';
  IF leg.actor<>leg.created_by_id OR after_row->>'branch_id' IS DISTINCT FROM snap->>'branch_id'
   OR after_row->>'variant_id' IS DISTINCT FROM r->>'variant_id' THEN CONTINUE;END IF;
  IF tab='inventory_stockposition' THEN
   IF after_row->>'id' IS DISTINCT FROM r->>'position_id' THEN CONTINUE;END IF;
   SELECT x INTO pg FROM jsonb_array_elements(snap->'positions') x WHERE x->>'id'=r->>'position_id';
   SELECT coalesce(sum((x->>'quantity')::bigint),0),count(*) INTO prior_qty,prior_count FROM jsonb_array_elements(snap->'rows') x WHERE x->>'position_id'=r->>'position_id' AND (x->>'position')::integer<leg.position;
   q=(pg->>'on_hand')::bigint;held=(pg->>'reserved')::bigint;v=(pg->>'version')::bigint;
  ELSE
   IF tab='inventory_stockbalance' AND after_row->>'id' IS DISTINCT FROM g->>'balance_id' THEN CONTINUE;END IF;
   IF tab='inventory_stockmovement' AND (after_row->>'sale_return_line_id' IS DISTINCT FROM leg.return_line_id::text
    OR after_row->>'position_id' IS DISTINCT FROM r->>'position_id' OR after_row->'variant_snapshot' IS DISTINCT FROM leg.original_snapshot
    OR after_row->>'reservation_event_id' IS NOT NULL OR after_row->>'receipt_id' IS NOT NULL OR after_row->>'operation_id' IS NOT NULL) THEN CONTINUE;END IF;
   SELECT coalesce(sum((x->>'quantity')::bigint),0),count(*) INTO prior_qty,prior_count FROM jsonb_array_elements(snap->'rows') x WHERE x->>'variant_id'=r->>'variant_id' AND (x->>'position')::integer<leg.position;
   q=(g->>'quantity_before')::bigint;held=(g->>'reserved')::bigint;v=(g->>'balance_version')::bigint;
  END IF;
  q=q+sgn*prior_qty;
  IF tab='inventory_stockmovement' THEN
   IF (after_row->>'delta')::bigint=sgn*leg.quantity AND (after_row->>'before')::bigint=q
    AND (after_row->>'after')::bigint=q+sgn*leg.quantity AND (after_row->>'reserved_after')::bigint=held THEN RETURN true;END IF;
  ELSE
   IF (before_row-ARRAY['on_hand','version'])=(after_row-ARRAY['on_hand','version'])
    AND (before_row->>'on_hand')::bigint=q AND (before_row->>'reserved')::bigint=held AND (before_row->>'version')::bigint=v+prior_count
    AND (after_row->>'on_hand')::bigint=q+sgn*leg.quantity AND (after_row->>'version')::bigint=v+prior_count+1 THEN RETURN true;END IF;
  END IF;
 END LOOP;
 RETURN false;
END $$;

CREATE OR REPLACE FUNCTION {s}.inventory_gate_return_cost_storage() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
#variable_conflict use_column
DECLARE ev record;vl record;rl record;dl record;p record;r jsonb;saved_alloc record;
BEGIN
 IF TG_TABLE_NAME='inventory_costreturnallocation' THEN
  IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'saved return allocation immutable' USING ERRCODE='23514';END IF;
  SELECT * INTO rl FROM {s}.sales_salereturnline WHERE id=NEW.return_line_id;
  SELECT * INTO dl FROM {s}.sales_saledeliveryline WHERE id=rl.delivery_line_id;
  SELECT * INTO vl FROM {s}.inventory_costvalueline WHERE id=NEW.value_line_id;
  SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=vl.event_id;
  SELECT x INTO r FROM jsonb_array_elements(ev.return_snapshot->'rows') x WHERE (x->>'position')::integer=dl.position;
  IF ev.id IS NULL OR ev.sealed OR ev.sale_return_id IS DISTINCT FROM rl.document_id OR vl.sale_return_id IS DISTINCT FROM rl.document_id
   OR r->'stock' IS DISTINCT FROM 'true'::jsonb OR NEW.original_allocation_id::text IS DISTINCT FROM r->>'allocation_id'
   OR NEW.quantity IS DISTINCT FROM rl.quantity OR NEW.quantity IS DISTINCT FROM (r->>'quantity')::bigint
   OR NEW.value IS DISTINCT FROM (r->>'cost')::numeric OR NOT EXISTS(SELECT 1 FROM {s}.inventory_costpool p WHERE p.id=vl.pool_id AND p.variant_id::text=r->>'variant_id')
  THEN RAISE EXCEPTION 'actual return allocation/source mismatch' USING ERRCODE='23514';END IF;
  IF ev.reverses_id IS NULL THEN
   IF NEW.reverses_id IS NOT NULL THEN RAISE EXCEPTION 'initial return cannot reverse allocation' USING ERRCODE='23514';END IF;
  ELSE
   SELECT a.* INTO saved_alloc FROM {s}.inventory_costreturnallocation a JOIN {s}.sales_salereturnline l ON l.id=a.return_line_id
    JOIN {s}.inventory_costvalueevent e ON e.sale_return_id=l.document_id WHERE e.id=ev.reverses_id AND l.delivery_line_id=dl.id;
   IF saved_alloc.id IS NULL OR NEW.reverses_id IS DISTINCT FROM saved_alloc.id OR NEW.quantity<>saved_alloc.quantity OR NEW.value<>saved_alloc.value OR NEW.original_allocation_id<>saved_alloc.original_allocation_id
   THEN RAISE EXCEPTION 'actual restored allocation correction required' USING ERRCODE='23514';END IF;
  END IF;
  RETURN NEW;
 END IF;
 IF TG_OP<>'INSERT' THEN
  IF OLD.sale_return_id IS NULL AND (TG_OP='DELETE' OR NEW.sale_return_id IS NULL) THEN
   IF TG_OP='DELETE' THEN RETURN OLD;END IF;
   IF to_jsonb(NEW)->>'return_snapshot' IS NOT NULL THEN RAISE EXCEPTION 'return metadata without actual source' USING ERRCODE='23514';END IF;
   RETURN NEW;
  END IF;
  IF TG_TABLE_NAME='inventory_costvalueevent' THEN
   IF TG_OP='UPDATE' AND pg_trigger_depth()>1 AND NOT OLD.sealed AND NEW.sealed
    AND (to_jsonb(OLD)-'sealed')=(to_jsonb(NEW)-'sealed') THEN RETURN NEW;END IF;
  END IF;
  RAISE EXCEPTION 'return source is immutable' USING ERRCODE='23514';
 END IF;
 IF NEW.sale_return_id IS NULL THEN
  IF to_jsonb(NEW)->>'return_snapshot' IS NOT NULL THEN RAISE EXCEPTION 'return metadata without actual source' USING ERRCODE='23514';END IF;
  RETURN NEW;
 END IF;
 IF TG_TABLE_NAME='inventory_costvalueevent' THEN
  PERFORM {s}.inventory_check_return_plan(to_jsonb(NEW));RETURN NEW;
 END IF;
 SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=NEW.event_id;
 SELECT * INTO p FROM {s}.inventory_costpool WHERE id=NEW.pool_id;
 IF ev.id IS NULL OR ev.sealed OR ev.sale_return_id IS DISTINCT FROM NEW.sale_return_id OR p.epoch_id IS DISTINCT FROM ev.epoch_id
  OR NOT EXISTS(SELECT 1 FROM jsonb_array_elements(ev.return_snapshot->'pools') g WHERE g->>'pool_id'=NEW.pool_id::text
   AND (g->>'quantity_before')::bigint=NEW.before_quantity AND (g->>'quantity_after')::bigint=NEW.after_quantity
   AND (g->>'value_before')::numeric=NEW.before_value AND (g->>'value_after')::numeric=NEW.after_value
   AND (g->>'pool_version')::integer=NEW.before_version AND (g->>'pool_version_after')::integer=NEW.after_version
   AND p.quantity=NEW.before_quantity AND p.value=NEW.before_value AND p.version=NEW.before_version)
 THEN RAISE EXCEPTION 'return value transition/source mismatch' USING ERRCODE='23514';END IF;
 IF ev.reverses_id IS NULL THEN
  IF NEW.reverses_id IS NOT NULL THEN RAISE EXCEPTION 'initial return value cannot reverse' USING ERRCODE='23514';END IF;
 ELSIF NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueline original WHERE original.id=NEW.reverses_id AND original.event_id=ev.reverses_id AND original.pool_id=NEW.pool_id)
 THEN RAISE EXCEPTION 'saved original return value line required' USING ERRCODE='23514';END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.inventory_assert_return_journal(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE ev record;d record;j record;old record;snap jsonb;amount numeric;
BEGIN
 SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=target;
 SELECT * INTO d FROM {s}.sales_salereturn WHERE id=ev.sale_return_id;
 snap=ev.return_snapshot;amount=(snap->>'total_cost')::numeric;
 IF ev.id IS NULL OR d.id IS NULL THEN RAISE EXCEPTION 'typed return cost source required' USING ERRCODE='23514';END IF;
 SELECT * INTO j FROM {s}.finance_journalentry WHERE cost_return_id=ev.id;
 IF amount=0 THEN
  IF j.id IS NOT NULL THEN RAISE EXCEPTION 'zero restored cost has no fake journal' USING ERRCODE='23514';END IF;RETURN;
 END IF;
 IF amount IS NULL OR amount<0 OR j.id IS NULL OR j.total_debit<>amount OR j.total_credit<>amount OR j.branch_id::text IS DISTINCT FROM snap->>'branch_id'
  OR j.period_id::text IS DISTINCT FROM snap->'period'->>'id' OR j.entry_date IS DISTINCT FROM d.day OR j.created_by_id<>ev.created_by_id
  OR (SELECT count(*) FROM {s}.finance_journalline WHERE entry_id=j.id)<>2
  OR NOT EXISTS(SELECT 1 FROM {s}.finance_journaloperation WHERE entry_id=j.id AND kind='return_cost_posted' AND created_by_id=ev.created_by_id)
 THEN RAISE EXCEPTION 'return cost journal incomplete' USING ERRCODE='23514';END IF;
 IF ev.reverses_id IS NULL THEN
  IF j.reverses_id IS NOT NULL OR EXISTS(SELECT 1 FROM {s}.finance_journalline l WHERE l.entry_id=j.id AND NOT (
   (l.position=1 AND l.account_id::text=snap->'accounts'->'inventory_asset'->>'id' AND l.debit=amount AND l.credit=0 AND l.account_snapshot=(snap->'accounts'->'inventory_asset')-'id')
   OR (l.position=2 AND l.account_id::text=snap->'accounts'->'cogs'->>'id' AND l.credit=amount AND l.debit=0 AND l.account_snapshot=(snap->'accounts'->'cogs')-'id')))
  THEN RAISE EXCEPTION 'return asset/COGS journal mismatch' USING ERRCODE='23514';END IF;
 ELSE
  SELECT * INTO old FROM {s}.finance_journalentry WHERE cost_return_id=ev.reverses_id;
  IF old.id IS NULL OR j.reverses_id IS DISTINCT FROM old.id OR EXISTS(SELECT 1 FROM {s}.finance_journalline l WHERE l.entry_id=j.id AND NOT EXISTS(
   SELECT 1 FROM {s}.finance_journalline original WHERE original.entry_id=old.id AND original.position=l.position AND original.account_id=l.account_id
    AND original.debit=l.credit AND original.credit=l.debit AND original.account_snapshot=l.account_snapshot))
  THEN RAISE EXCEPTION 'return cost correction must reverse saved journal' USING ERRCODE='23514';END IF;
 END IF;
END $$;

CREATE FUNCTION {s}.inventory_assert_return_history(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE ev record;d record;r jsonb;g jsonb;rl record;a record;orig record;m record;dl record;vl record;used bigint;used_value numeric;expected numeric;
 saved_alloc record;sgn integer;qty bigint;cnt bigint;cost numeric;total numeric=0;prior_qty bigint;
BEGIN
 SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=target;
 SELECT * INTO d FROM {s}.sales_salereturn WHERE id=ev.sale_return_id;
 IF ev.id IS NULL OR NOT ev.sealed OR d.id IS NULL OR NOT d.sealed OR d.created_by_id<>ev.created_by_id
  OR ev.return_snapshot->>'sale_return_id' IS DISTINCT FROM d.id::text OR ev.return_snapshot->>'invoice_id' IS DISTINCT FROM d.invoice_id::text
  OR ev.return_snapshot->>'delivery_id' IS DISTINCT FROM d.delivery_id::text OR ev.return_snapshot->>'actor_id' IS DISTINCT FROM d.created_by_id::text
  OR ev.return_snapshot->>'operation_key' IS DISTINCT FROM d.operation_key::text OR ev.return_snapshot->>'payload_digest' IS DISTINCT FROM d.payload_digest
  OR ev.return_snapshot->>'reason' IS DISTINCT FROM d.reason OR ev.return_snapshot->>'day' IS DISTINCT FROM d.day::text
  OR (ev.return_snapshot->>'sequence')::integer IS DISTINCT FROM d.sequence OR (ev.reverses_id IS NULL)<>(d.reverses_id IS NULL)
  OR (SELECT count(*) FROM {s}.sales_salereturnline WHERE document_id=d.id)<>jsonb_array_length(ev.return_snapshot->'rows')
  OR (SELECT count(*) FROM {s}.inventory_costvalueline WHERE event_id=ev.id)<>jsonb_array_length(ev.return_snapshot->'pools')
  OR NOT EXISTS(SELECT 1 FROM {s}.access_auditevent WHERE actor_id=d.created_by_id AND target_id=d.id::text AND action=(CASE WHEN d.reverses_id IS NULL THEN 'sales.return.posted' ELSE 'sales.return.corrected' END))
 THEN RAISE EXCEPTION 'immutable actual return source mismatch' USING ERRCODE='23514';END IF;
 sgn=CASE WHEN d.reverses_id IS NULL THEN 1 ELSE -1 END;
 IF sgn=-1 AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent old WHERE old.id=ev.reverses_id AND old.sale_return_id=d.reverses_id AND old.epoch_id=ev.epoch_id AND old.sealed AND old.reverses_id IS NULL)
 THEN RAISE EXCEPTION 'return original source correction mismatch' USING ERRCODE='23514';END IF;
 FOR r IN SELECT * FROM jsonb_array_elements(ev.return_snapshot->'rows') LOOP
  SELECT * INTO dl FROM {s}.sales_saledeliveryline WHERE id=(r->>'delivery_line_id')::bigint;
  SELECT * INTO rl FROM {s}.sales_salereturnline WHERE document_id=d.id AND delivery_line_id=dl.id;
  IF rl.id IS NULL OR dl.delivery_id<>d.delivery_id OR dl.position IS DISTINCT FROM (r->>'position')::integer OR rl.quantity IS DISTINCT FROM (r->>'quantity')::bigint
  THEN RAISE EXCEPTION 'return actual immutable line mismatch' USING ERRCODE='23514';END IF;
  IF dl.stock_event_id IS NULL THEN
   IF r->'stock' IS DISTINCT FROM 'false'::jsonb OR EXISTS(SELECT 1 FROM {s}.inventory_costreturnallocation WHERE return_line_id=rl.id)
    OR EXISTS(SELECT 1 FROM {s}.inventory_stockmovement WHERE sale_return_line_id=rl.id)
   THEN RAISE EXCEPTION 'service has no restored stock/cost' USING ERRCODE='23514';END IF;CONTINUE;
  END IF;
  SELECT * INTO a FROM {s}.inventory_costreturnallocation WHERE return_line_id=rl.id;
  SELECT * INTO orig FROM {s}.inventory_costdeliveryallocation WHERE delivery_line_id=dl.id;
  SELECT * INTO vl FROM {s}.inventory_costvalueline WHERE id=a.value_line_id;
  SELECT * INTO m FROM {s}.inventory_stockmovement WHERE sale_return_line_id=rl.id;
  SELECT x INTO g FROM jsonb_array_elements(ev.return_snapshot->'pools') x WHERE x->>'variant_id'=r->>'variant_id';
  SELECT coalesce(sum((x->>'quantity')::bigint),0) INTO prior_qty FROM jsonb_array_elements(ev.return_snapshot->'rows') x WHERE x->>'variant_id'=r->>'variant_id' AND (x->>'position')::integer<dl.position;
  IF a.id IS NULL OR orig.id IS NULL OR a.original_allocation_id<>orig.id OR a.quantity<>rl.quantity OR a.value IS DISTINCT FROM (r->>'cost')::numeric
   OR orig.id::text IS DISTINCT FROM r->>'allocation_id' OR orig.value_line_id::text IS DISTINCT FROM r->>'value_line_id'
   OR orig.value IS DISTINCT FROM (r->>'source_cost')::numeric OR vl.event_id IS DISTINCT FROM ev.id OR vl.sale_return_id IS DISTINCT FROM d.id
   OR vl.pool_id::text IS DISTINCT FROM g->>'pool_id' OR m.id IS NULL OR m.variant_id::text IS DISTINCT FROM r->>'variant_id'
   OR m.branch_id::text IS DISTINCT FROM ev.return_snapshot->>'branch_id' OR m.position_id::text IS DISTINCT FROM r->>'position_id'
   OR m.delta<>sgn*rl.quantity OR m.before<>(g->>'quantity_before')::bigint+sgn*prior_qty OR m.after<>m.before+sgn*rl.quantity
   OR m.reserved_after<>(g->>'reserved')::bigint OR NOT EXISTS(SELECT 1 FROM {s}.inventory_stockmovement source WHERE source.reservation_event_id=dl.stock_event_id AND source.variant_snapshot=m.variant_snapshot AND source.variant_id=m.variant_id AND source.position_id IS NOT DISTINCT FROM m.position_id)
  THEN RAISE EXCEPTION 'saved restored allocation/physical mismatch' USING ERRCODE='23514';END IF;
  IF sgn=1 THEN
   SELECT coalesce(sum(line.quantity),0),coalesce(sum(alloc.value),0) INTO used,used_value FROM {s}.sales_salereturnline line JOIN {s}.sales_salereturn doc ON doc.id=line.document_id
    LEFT JOIN {s}.inventory_costreturnallocation alloc ON alloc.return_line_id=line.id WHERE line.delivery_line_id=dl.id AND doc.sequence<d.sequence AND doc.reverses_id IS NULL
     AND NOT EXISTS(SELECT 1 FROM {s}.sales_salereturn c WHERE c.reverses_id=doc.id AND c.sequence<d.sequence);
   expected=round(orig.value*(used+rl.quantity)/orig.quantity,2)-round(orig.value*used/orig.quantity,2);
   IF a.reverses_id IS NOT NULL OR used IS DISTINCT FROM (r->>'previously_returned')::bigint OR used+rl.quantity>orig.quantity
    OR used_value<>round(orig.value*used/orig.quantity,2) OR a.value<>expected THEN RAISE EXCEPTION 'immutable return prefix mismatch' USING ERRCODE='23514';END IF;
  ELSE
   SELECT olda.* INTO saved_alloc FROM {s}.inventory_costreturnallocation olda JOIN {s}.sales_salereturnline line ON line.id=olda.return_line_id WHERE line.document_id=d.reverses_id AND line.delivery_line_id=dl.id;
   IF saved_alloc.id IS NULL OR a.reverses_id IS DISTINCT FROM saved_alloc.id OR a.quantity<>saved_alloc.quantity OR a.value<>saved_alloc.value OR a.original_allocation_id<>saved_alloc.original_allocation_id
   THEN RAISE EXCEPTION 'immutable saved return correction mismatch' USING ERRCODE='23514';END IF;
  END IF;
 END LOOP;
 FOR g IN SELECT * FROM jsonb_array_elements(ev.return_snapshot->'pools') LOOP
  SELECT * INTO vl FROM {s}.inventory_costvalueline WHERE event_id=ev.id AND pool_id=(g->>'pool_id')::uuid;
  SELECT sum((x->>'quantity')::bigint),sum((x->>'cost')::numeric),count(*) INTO qty,cost,cnt FROM jsonb_array_elements(ev.return_snapshot->'rows') x WHERE x->>'variant_id'=g->>'variant_id' AND x->'stock'='true'::jsonb;
  IF vl.id IS NULL OR vl.sale_return_id IS DISTINCT FROM d.id OR vl.source_line_id IS NOT NULL OR vl.empty_source_id IS NOT NULL OR vl.delivery_id IS NOT NULL OR vl.reservation_event_id IS NOT NULL
   OR vl.before_quantity IS DISTINCT FROM (g->>'quantity_before')::bigint OR vl.after_quantity IS DISTINCT FROM (g->>'quantity_after')::bigint
   OR vl.before_value IS DISTINCT FROM (g->>'value_before')::numeric OR vl.after_value IS DISTINCT FROM (g->>'value_after')::numeric
   OR vl.before_version IS DISTINCT FROM (g->>'pool_version')::integer OR vl.after_version IS DISTINCT FROM (g->>'pool_version_after')::integer
   OR vl.after_quantity-vl.before_quantity<>sgn*qty OR vl.after_value-vl.before_value<>sgn*cost OR vl.after_version<>vl.before_version+1
   OR (sgn=1 AND vl.reverses_id IS NOT NULL) OR (sgn=-1 AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueline old WHERE old.id=vl.reverses_id AND old.event_id=ev.reverses_id AND old.pool_id=vl.pool_id))
  THEN RAISE EXCEPTION 'saved return value transition mismatch' USING ERRCODE='23514';END IF;
  total=total+cost;
 END LOOP;
 IF total IS DISTINCT FROM (ev.return_snapshot->>'total_cost')::numeric THEN RAISE EXCEPTION 'saved restored total mismatch' USING ERRCODE='23514';END IF;
 PERFORM {s}.inventory_assert_return_journal(ev.id);
END $$;

CREATE FUNCTION {s}.inventory_complete_return_value(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE ev record;d record;g jsonb;pg jsonb;p record;
BEGIN
 SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=target;
 SELECT * INTO d FROM {s}.sales_salereturn WHERE id=ev.sale_return_id;
 IF ev.sealed THEN RETURN;END IF;
 IF d.id IS NULL OR NOT d.sealed THEN RAISE EXCEPTION 'actual sealed refund/stock return required' USING ERRCODE='23514';END IF;
 FOR g IN SELECT * FROM jsonb_array_elements(ev.return_snapshot->'pools') LOOP
  IF NOT EXISTS(SELECT 1 FROM {s}.inventory_stockbalance b WHERE b.id=(g->>'balance_id')::bigint
    AND b.on_hand=(g->>'quantity_after')::bigint AND b.reserved=(g->>'reserved')::bigint AND b.version=(g->>'balance_version_after')::integer)
  THEN RAISE EXCEPTION 'actual complete return stock versions required' USING ERRCODE='23514';END IF;
 END LOOP;
 FOR pg IN SELECT * FROM jsonb_array_elements(ev.return_snapshot->'positions') LOOP
  IF NOT EXISTS(SELECT 1 FROM {s}.inventory_stockposition sp WHERE sp.id=(pg->>'id')::uuid AND sp.on_hand=(pg->>'on_hand_after')::bigint AND sp.reserved=(pg->>'reserved')::bigint AND sp.version=(pg->>'version_after')::integer)
  THEN RAISE EXCEPTION 'actual complete return tracking versions required' USING ERRCODE='23514';END IF;
 END LOOP;
 -- Sealing is reachable only through the existing deferred source trigger.
 UPDATE {s}.inventory_costvalueevent SET sealed=true WHERE id=ev.id;
 PERFORM {s}.inventory_assert_return_history(ev.id);
 FOR g IN SELECT * FROM jsonb_array_elements(ev.return_snapshot->'pools') LOOP
  UPDATE {s}.inventory_costpool SET quantity=(g->>'quantity_after')::bigint,value=(g->>'value_after')::numeric,
   version=(g->>'pool_version_after')::integer,balance_version=(g->>'balance_version_after')::integer
   WHERE id=(g->>'pool_id')::uuid;
 END LOOP;
 PERFORM {s}.inventory_assert_current_book(ev.epoch_id,NULL,NULL);
END $$;

CREATE FUNCTION {s}.inventory_complete_return_parent() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE source uuid;
BEGIN
 SELECT id INTO source FROM {s}.inventory_costvalueevent WHERE sale_return_id=NEW.id;
 IF source IS NOT NULL THEN PERFORM {s}.inventory_assert_return_history(source);RETURN NULL;END IF;
 IF EXISTS(SELECT 1 FROM {s}.sales_salereturnline rl JOIN {s}.inventory_costdeliveryallocation a ON a.delivery_line_id=rl.delivery_line_id WHERE rl.document_id=NEW.id)
  OR EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent WHERE sale_return_id=NEW.reverses_id)
 THEN RAISE EXCEPTION 'valued actual return parent lacks cost completion' USING ERRCODE='23514';END IF;
 RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER inventory_return_parent_complete AFTER INSERT ON {s}.sales_salereturn
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.inventory_complete_return_parent();
"""


SIGNATURES=('inventory_return_wait(uuid,uuid,text)','inventory_check_return_plan(jsonb)',
    'inventory_return_stock_allowed(text,text,jsonb,jsonb)','inventory_assert_return_journal(uuid)',
    'inventory_assert_return_history(uuid)','inventory_complete_return_value(uuid)','inventory_complete_return_parent()')


def patches(s):
    # Use reversible, uniquely marked insertions into the exact installed prior
    # definitions. No old migration is edited and no persisted bypass is added.
    def block(name,text):return f'\n -- RETURN_COST_BEGIN_{name}\n'+text.replace('{s}',s)+f'\n -- RETURN_COST_END_{name}\n'
    event=" IF NEW.delivery_id IS NOT NULL THEN"
    complete=' IF ev.sealed THEN RETURN NULL; END IF;'
    pool=" IF TG_OP='UPDATE' THEN"
    fence=' IF EXISTS(SELECT 1 FROM '+s+'.inventory_costopening original'
    pool_rule=r'''
  IF pg_trigger_depth()>1 AND (to_jsonb(OLD)-ARRAY['quantity','value','version','balance_version'])=(to_jsonb(NEW)-ARRAY['quantity','value','version','balance_version'])
   AND EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent e JOIN {s}.inventory_costvalueline l ON l.event_id=e.id
    WHERE e.sale_return_id IS NOT NULL AND e.sealed AND l.pool_id=OLD.id AND l.before_quantity=OLD.quantity AND l.before_value=OLD.value AND l.before_version=OLD.version
     AND l.after_quantity=NEW.quantity AND l.after_value=NEW.value AND l.after_version=NEW.version
     AND EXISTS(SELECT 1 FROM jsonb_array_elements(e.return_snapshot->'pools') g WHERE g->>'pool_id'=OLD.id::text
      AND (g->>'balance_version_after')::integer=NEW.balance_version AND (g->>'reserved')::bigint=NEW.reserved)) THEN RETURN NEW;END IF;
'''
    current_net=r'''
 FOR ev IN SELECT * FROM {s}.inventory_costvalueevent WHERE epoch_id=ep.id AND sale_return_id IS NOT NULL LOOP
  PERFORM {s}.inventory_assert_return_history(ev.id);
  net=net+(CASE WHEN ev.reverses_id IS NULL THEN 1 ELSE -1 END)*(ev.return_snapshot->>'total_cost')::numeric;
 END LOOP;
'''
    current_budget=r'''
 SELECT pending+count(*) INTO pending FROM {s}.inventory_costvalueevent e WHERE e.epoch_id=ep.id AND e.sale_return_id IS NOT NULL AND e.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
 SELECT lines+count(*) INTO lines FROM {s}.inventory_costvalueline l JOIN {s}.inventory_costvalueevent e ON e.id=l.event_id WHERE e.epoch_id=ep.id AND e.sale_return_id IS NOT NULL AND e.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
'''
    # Source maps use actual qualified names because pg_get_functiondef retains
    # the installed body exactly, including previous source/lifecycle guards.
    result={
      'inventory_guard_value_event()':[(event,block('event',' IF NEW.sale_return_id IS NOT NULL THEN RETURN NEW;END IF;')+event)],
      'inventory_complete_value_event()':[(complete,complete+block('complete',' IF ev.sale_return_id IS NOT NULL THEN PERFORM {s}.inventory_complete_return_value(ev.id);RETURN NULL;END IF;'))],
      'inventory_guard_cost_pool()':[(pool,pool+block('pool',pool_rule))],
      'inventory_fence_opening_stock()':[(fence,block('stock',' IF {s}.inventory_return_stock_allowed(TG_TABLE_NAME,TG_OP,to_jsonb(OLD),to_jsonb(NEW)) THEN RETURN NEW;END IF;')+fence)],
      'inventory_assert_current_book(uuid,uuid,uuid)':[
        (" IF net<>amount THEN",block('net',current_net)+" IF net<>amount THEN"),
        (' IF cnt+501-pools+pending',block('budget',current_budget)+' IF cnt+501-pools+pending')],
    }
    # Delivery/reservation writers must preserve outstanding return inverse
    # slots too, even when operating on another actual source in the same pool.
    pool_if="  IF NOT "+s+".inventory_version_capacity((g->>'pool_version')::bigint,waiting,1,direction,"
    balance_if="  IF NOT "+s+".inventory_version_capacity((g->>'balance_version')::bigint,waiting,"
    pos_if="  IF NOT "+s+".inventory_version_capacity(position_group.version,waiting,"
    result['inventory_check_delivery_versions(jsonb)']=[
      (pool_if,block('delivery_pool',"  waiting=waiting+{s}.inventory_return_wait((g->>'pool_id')::uuid,NULL,'pool');")+pool_if),
      (balance_if,block('delivery_balance',"  waiting=waiting+{s}.inventory_return_wait((g->>'pool_id')::uuid,NULL,'physical');")+balance_if),
      (pos_if,block('delivery_position',"  waiting=waiting+{s}.inventory_return_wait(NULL,position_group.id::uuid,'physical');")+pos_if)]
    result['inventory_reservation_budget(jsonb)']=[
      (' IF n+502-p+pending+holds+dh>2000',block('reservation_events',r'''
 SELECT n+count(*) INTO n FROM {s}.inventory_costvalueevent e WHERE e.epoch_id=(snap->>'epoch_id')::uuid AND e.sale_return_id IS NOT NULL AND e.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
 SELECT l+count(*) INTO l FROM {s}.inventory_costvalueline vl JOIN {s}.inventory_costvalueevent e ON e.id=vl.event_id WHERE e.epoch_id=(snap->>'epoch_id')::uuid AND e.sale_return_id IS NOT NULL AND e.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
''')+' IF n+502-p+pending+holds+dh>2000'),
      (" IF (snap->>'pool_version')::bigint+2+wait+holds+dh>2147483647",block('reservation_pool'," wait=wait+{s}.inventory_return_wait((snap->>'pool_id')::uuid,NULL,'pool');")+" IF (snap->>'pool_version')::bigint+2+wait+holds+dh>2147483647"),
      (" IF (snap->>'balance_version')::bigint+1+wait+holds+dh>2147483647",block('reservation_balance'," wait=wait+{s}.inventory_return_wait((snap->>'pool_id')::uuid,NULL,'physical');")+" IF (snap->>'balance_version')::bigint+1+wait+holds+dh>2147483647"),
      ("  IF (snap->'position'->>'version')::bigint+1+wait+holds+dh>2147483647",block('reservation_position',"  wait=wait+{s}.inventory_return_wait(NULL,(snap->'position'->>'id')::uuid,'physical');")+"  IF (snap->'position'->>'version')::bigint+1+wait+holds+dh>2147483647")]
    finance_alias='original.cost_delivery_id AS original_cost_delivery,'
    finance_op="OR (e.cost_delivery_id IS NOT NULL AND op.kind='delivery_cost_posted' AND op.draft_id IS NULL)"
    finance_call='        IF item.cost_delivery_id IS NOT NULL THEN'
    result['finance_validate_journal()']=[
      (finance_alias,finance_alias+' original.cost_return_id AS original_cost_return,'),
      (finance_op,finance_op+" OR (e.cost_return_id IS NOT NULL AND op.kind='return_cost_posted' AND op.draft_id IS NULL)"),
      (finance_call,block('finance',r'''
        IF item.cost_return_id IS NOT NULL THEN PERFORM {s}.inventory_assert_return_journal(item.cost_return_id);END IF;
        IF item.original_cost_return IS NOT NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent ev WHERE ev.id=item.cost_return_id AND ev.reverses_id=item.original_cost_return AND ev.sale_return_id IS NOT NULL) THEN
         RAISE EXCEPTION 'return COGS reversal requires actual return correction' USING ERRCODE='23514';END IF;
''')+finance_call)]
    return result


def definition(editor,signature):
    with editor.connection.cursor() as cursor:
        cursor.execute('SELECT pg_get_functiondef(to_regprocedure(%s))',[editor.connection.schema_name+'.'+signature])
        row=cursor.fetchone()
    if not row or not row[0]:raise RuntimeError('Missing installed source guard '+signature)
    return row[0]


def install(apps,editor):
    s=editor.quote_name(editor.connection.schema_name)
    editor.execute(SQL.replace('{s}',s).replace('TENANT_NAME',editor.quote_value(editor.connection.schema_name)))
    for signature,changes in patches(s).items():
        text=definition(editor,signature)
        for old,new in changes:
            if text.count(old)!=1:raise RuntimeError('Unexpected prior source guard '+signature+' / '+old[:60])
            text=text.replace(old,new,1)
        editor.execute(text)
    # Pending return events consume exactly the same future correction slots as
    # delivery events in the existing shared event/line capacity calculation.
    text=definition(editor,'inventory_check_delivery_plan(jsonb)')
    old='ev.delivery_id IS NOT NULL AND ev.reverses_id IS NULL'
    if text.count(old)!=2:raise RuntimeError('Unexpected delivery budget definition')
    editor.execute(text.replace(old,'(ev.delivery_id IS NOT NULL OR ev.sale_return_id IS NOT NULL) AND ev.reverses_id IS NULL'))
    for signature in SIGNATURES:
        editor.execute(f'REVOKE ALL ON FUNCTION {s}.{signature} FROM PUBLIC')


def uninstall(apps,editor):
    Event=apps.get_model('inventory','CostValueEvent').objects.using(editor.connection.alias)
    if (Event.filter(sale_return_id__isnull=False).exists() or Event.filter(return_snapshot__isnull=False).exists()
        or apps.get_model('inventory','CostReturnAllocation').objects.exists()
        or apps.get_model('inventory','CostValueLine').objects.filter(sale_return_id__isnull=False).exists()
        or apps.get_model('finance','JournalEntry').objects.filter(cost_return_id__isnull=False).exists()
        or apps.get_model('finance','JournalOperation').objects.filter(kind='return_cost_posted').exists()):
        raise RuntimeError('Refuse lossy return-cost downgrade: retained source/allocation history.')
    if (Event.filter(delivery_id__isnull=False).exists() or Event.filter(reservation_event_id__isnull=False).exists()
        or apps.get_model('inventory','CostDeliveryAllocation').objects.exists()
        or Event.filter(source__reverses__isnull=False,lines__before_version__gt=1).exists()):
        raise RuntimeError('Refuse lossy lifecycle downgrade with retained return/delivery/reservation history')
    s=editor.quote_name(editor.connection.schema_name)
    for signature,changes in patches(s).items():
        text=definition(editor,signature)
        for old,new in reversed(changes):
            if text.count(new)!=1:raise RuntimeError('Unexpected protected source guard '+signature)
            text=text.replace(new,old,1)
        editor.execute(text)
    text=definition(editor,'inventory_check_delivery_plan(jsonb)')
    editor.execute(text.replace('(ev.delivery_id IS NOT NULL OR ev.sale_return_id IS NOT NULL) AND ev.reverses_id IS NULL','ev.delivery_id IS NOT NULL AND ev.reverses_id IS NULL'))
    prior=import_module('inventory.migrations.0022_return_cost_storage')
    gate=prior.SQL[:prior.SQL.index('CREATE TRIGGER')].replace('CREATE FUNCTION','CREATE OR REPLACE FUNCTION',1)
    editor.execute(gate.replace('{s}',s))
    editor.execute(f'DROP TRIGGER inventory_return_parent_complete ON {s}.sales_salereturn')
    for signature in reversed(SIGNATURES):editor.execute(f'DROP FUNCTION {s}.{signature}')


class Migration(migrations.Migration):
    dependencies=[('inventory','0022_return_cost_storage'),('finance','0016_return_cost_source')]
    operations=[migrations.RunPython(install,uninstall)]
