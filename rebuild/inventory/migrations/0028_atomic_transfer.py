"""Paired transfer protocol; old source validators retain their original cases."""
from django.db import migrations


SQL = r"""
CREATE FUNCTION {s}.inventory_transfer_account(target uuid) RETURNS jsonb
LANGUAGE sql SECURITY INVOKER SET search_path=pg_catalog AS $$
 WITH RECURSIVE tree AS (
  SELECT id,parent_id,active,is_group,kind,0 AS depth FROM {s}.finance_account WHERE id=target
  UNION ALL SELECT a.id,a.parent_id,a.active,a.is_group,a.kind,t.depth+1
   FROM {s}.finance_account a JOIN tree t ON t.parent_id=a.id WHERE t.depth<8
 ) SELECT jsonb_build_object('id',a.id::text,'code',a.code,'name',a.name,'kind',a.kind,'normal_side',a.normal_side,
  'is_group',a.is_group,'path',a.path,'depth',a.depth,'active',a.active,'version',a.version,'parent_id',a.parent_id::text)
 FROM {s}.finance_account a WHERE a.id=target AND a.active AND NOT a.is_group AND a.kind='asset' AND a.normal_side='debit'
 AND (SELECT bool_and(active AND kind='asset' AND (depth=0 OR is_group)) AND max(depth)<8
  AND count(*) FILTER(WHERE parent_id IS NULL)=1 FROM tree)
$$;

CREATE FUNCTION {s}.inventory_transfer_pending(ep uuid,variant uuid,pos uuid) RETURNS bigint
LANGUAGE sql SECURITY INVOKER SET search_path=pg_catalog AS $$
 SELECT count(*) FROM {s}.inventory_costtransfer g WHERE g.reverses_id IS NULL
 AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costtransfer c WHERE c.reverses_id=g.id)
 AND (ep IS NULL OR ep IN(g.source_epoch_id,g.destination_epoch_id)) AND (variant IS NULL OR variant=g.variant_id)
 AND (pos IS NULL OR EXISTS(SELECT 1 FROM jsonb_array_elements(g.snapshot->'physical_changes') p WHERE p->>'id'=pos::text))
$$;

CREATE FUNCTION {s}.inventory_transfer_capacity(ep uuid,target_pool uuid,physical_version bigint,value_version bigint,extra integer,extra_line integer DEFAULT NULL)
RETURNS void LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE n bigint;l bigint;p bigint;pending bigint;pending_lines bigint;held bigint;inverse bigint;
BEGIN
 IF {s}.inventory_transfer_pending(ep,NULL,NULL)=0 AND extra=0 THEN RETURN;END IF;
 SELECT count(*) INTO n FROM {s}.inventory_costvalueevent WHERE epoch_id=ep;
 SELECT count(*) INTO l FROM {s}.inventory_costvalueline vl JOIN {s}.inventory_costvalueevent e ON e.id=vl.event_id WHERE e.epoch_id=ep;
 SELECT count(*) INTO p FROM {s}.inventory_costpool WHERE epoch_id=ep;
 SELECT count(*) INTO pending FROM {s}.inventory_costvalueevent e WHERE e.epoch_id=ep AND e.source_id IS NULL
  AND e.empty_source_id IS NULL AND e.transfer_id IS NULL AND e.reverses_id IS NULL
  AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
 SELECT count(*) INTO pending_lines FROM {s}.inventory_costvalueline vl JOIN {s}.inventory_costvalueevent e ON e.id=vl.event_id
  WHERE e.epoch_id=ep AND e.source_id IS NULL AND e.empty_source_id IS NULL AND e.transfer_id IS NULL AND e.reverses_id IS NULL
  AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
 -- Holds are branch/variant resources, not a monetary quantity.
 SELECT count(*) INTO held FROM {s}.inventory_stockreservation r JOIN {s}.inventory_costepoch ce ON ce.id=ep
  JOIN {s}.inventory_costopening o ON o.id=ce.opening_id WHERE r.branch_id=o.branch_id AND r.held>0;
 inverse={s}.inventory_transfer_pending(ep,NULL,NULL)+extra;
 IF n+501-p+pending+inverse+2*held>2000 OR l+1000-p+pending_lines+{s}.inventory_transfer_pending(ep,NULL,NULL)+coalesce(extra_line,extra)+2*held>80000 THEN
  RAISE EXCEPTION 'paired transfer shared book inverse capacity' USING ERRCODE='23514';END IF;
 IF target_pool IS NOT NULL THEN
  SELECT count(*) INTO pending FROM {s}.inventory_costvalueline vl JOIN {s}.inventory_costvalueevent e ON e.id=vl.event_id
   WHERE vl.pool_id=target_pool AND e.source_id IS NULL AND e.empty_source_id IS NULL AND e.transfer_id IS NULL
   AND e.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
  inverse={s}.inventory_transfer_pending(ep,(SELECT variant_id FROM {s}.inventory_costpool WHERE id=target_pool),NULL)+extra;
  IF physical_version IS NOT NULL AND physical_version+pending+inverse+2*held>2147483647
   OR value_version IS NOT NULL AND value_version+1+pending+inverse+2*held>2147483647 THEN
   RAISE EXCEPTION 'paired transfer shared version inverse capacity' USING ERRCODE='23514';END IF;
 END IF;
END $$;

CREATE FUNCTION {s}.inventory_transfer_counter_check(extra integer) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE nextn bigint;pending bigint;others bigint;
BEGIN
 SELECT count(*) INTO pending FROM {s}.inventory_costtransfer g WHERE g.total_cost>0 AND g.reverses_id IS NULL
  AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costtransfer c WHERE c.reverses_id=g.id);
 IF pending=0 AND extra=0 AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costtransfer) THEN RETURN;END IF;
 SELECT next_number INTO nextn FROM {s}.finance_journalcounter WHERE id=1 FOR UPDATE;
 SELECT count(*) INTO others FROM {s}.finance_journalentry j WHERE j.cost_transfer_id IS NULL AND j.reverses_id IS NULL
  AND NOT EXISTS(SELECT 1 FROM {s}.finance_journalentry c WHERE c.reverses_id=j.id);
 IF nextn IS NULL OR nextn::numeric+others+2*pending+extra>9223372036854775807::numeric THEN
  RAISE EXCEPTION 'paired transfer financial correction headroom' USING ERRCODE='23514';END IF;
END $$;

CREATE FUNCTION {s}.inventory_check_transfer_group(data jsonb) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE snap jsonb;t jsonb;side text;b jsonb;cp record;sb record;ep record;cfg record;original record;
 c jsonb;sp record;pr record;amount numeric;qty bigint;delta integer;pending integer;oldleg record;
BEGIN
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'access fence missing' USING ERRCODE='23514';END IF;
 SELECT * INTO original FROM {s}.inventory_costtransfer WHERE false;
 snap=data->'snapshot';t=snap->'transfer';qty=(data->>'quantity')::bigint;amount=(data->>'total_cost')::numeric;
 IF jsonb_typeof(t) IS DISTINCT FROM 'object' OR jsonb_typeof(snap->'physical_changes') IS DISTINCT FROM 'array' OR (data->>'sealed')::boolean
 OR data->>'created_by_id' IS DISTINCT FROM t->>'actor_id' OR data->>'variant_id' IS DISTINCT FROM t->>'variant_id'
 OR qty IS DISTINCT FROM (t->>'quantity')::bigint OR amount IS DISTINCT FROM (t->>'transferred_cost')::numeric
 OR data->>'source_id' IS DISTINCT FROM t->'source'->>'branch_id' OR data->>'destination_id' IS DISTINCT FROM t->'destination'->>'branch_id'
 OR data->>'source_epoch_id' IS DISTINCT FROM t->'source'->>'epoch_id' OR data->>'destination_epoch_id' IS DISTINCT FROM t->'destination'->>'epoch_id'
 OR data->>'configuration_id' IS DISTINCT FROM snap->>'configuration_id'
 OR data->>'day' IS DISTINCT FROM (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Riyadh')::date::text
 OR data->>'payload_digest' !~ '^[0-9a-f]{{64}}$' OR btrim(data->>'reason')=''
 OR EXISTS(SELECT 1 FROM {s}.inventory_stockoperation WHERE id=(data->>'stock_operation_id')::uuid)
 OR (SELECT count(*) FROM {s}.access_branch WHERE id IN((data->>'source_id')::uuid,(data->>'destination_id')::uuid) AND active)<>2
 OR NOT EXISTS(SELECT 1 FROM {s}.identity_user WHERE id=(data->>'created_by_id')::uuid AND is_active)
 OR NOT EXISTS(SELECT 1 FROM public.directory_company WHERE schema_name={company_schema} AND state='ready' AND id::text=t->>'company_id')
 OR NOT EXISTS(SELECT 1 FROM {s}.finance_accountingperiod WHERE id=(data->>'period_id')::uuid AND state='open'
  AND (data->>'day')::date BETWEEN starts_on AND ends_on)
 THEN RAISE EXCEPTION 'fresh typed transfer source required' USING ERRCODE='23514';END IF;
 SELECT v.*,p.kind,p.active AS product_active,p.version AS product_version,p.name AS product_name INTO pr FROM {s}.catalog_variant v JOIN {s}.catalog_product p ON p.id=v.product_id WHERE v.id=(data->>'variant_id')::uuid;
 IF pr.id IS NULL OR pr.kind NOT IN('frame','stock_lens','accessory','contact_lens','device')
 OR (t->>'variant_version')::integer IS DISTINCT FROM pr.version OR (t->>'product_version')::integer IS DISTINCT FROM pr.product_version
 OR t->>'sku' IS DISTINCT FROM pr.sku OR t->>'unit' IS DISTINCT FROM pr.unit THEN
  RAISE EXCEPTION 'transfer stock variant required' USING ERRCODE='23514';END IF;
 SELECT * INTO cfg FROM {s}.inventory_transferaccountingrevision WHERE id=(data->>'configuration_id')::uuid;
 IF cfg.id IS NULL OR cfg.version IS DISTINCT FROM (snap->>'configuration_version')::integer THEN RAISE EXCEPTION 'saved configuration version required' USING ERRCODE='23514';END IF;
 IF data->>'reverses_id' IS NULL THEN
  IF NOT pr.active OR NOT pr.product_active OR cfg.state<>'configured'
   OR cfg.id IS DISTINCT FROM (SELECT id FROM {s}.inventory_transferaccountingrevision ORDER BY version DESC LIMIT 1)
   OR cfg.version IS DISTINCT FROM (snap->>'configuration_version')::integer
   OR cfg.snapshot->'clearing' IS DISTINCT FROM snap->'clearing'
   OR {s}.inventory_transfer_account(cfg.clearing_id) IS DISTINCT FROM snap->'clearing' THEN
   RAISE EXCEPTION 'current configured clearing required' USING ERRCODE='23514';END IF;
 ELSE
  SELECT * INTO original FROM {s}.inventory_costtransfer WHERE id=(data->>'reverses_id')::uuid AND sealed AND reverses_id IS NULL;
  IF original.id IS NULL THEN RAISE EXCEPTION 'actual original transfer required' USING ERRCODE='23514';END IF;
  PERFORM {s}.inventory_assert_transfer(original.id);
  IF original.quantity<>qty OR original.total_cost<>amount OR original.configuration_id<>cfg.id
   OR original.source_id::text IS DISTINCT FROM data->>'destination_id' OR original.destination_id::text IS DISTINCT FROM data->>'source_id'
   OR original.source_epoch_id::text IS DISTINCT FROM data->>'destination_epoch_id' OR original.destination_epoch_id::text IS DISTINCT FROM data->>'source_epoch_id'
   OR snap->'clearing' IS DISTINCT FROM original.snapshot->'clearing' OR {s}.inventory_transfer_account(cfg.clearing_id) IS NULL
   OR EXISTS(SELECT 1 FROM {s}.inventory_costtransfer WHERE reverses_id=original.id) THEN
   RAISE EXCEPTION 'saved source once correction required' USING ERRCODE='23514';END IF;
 END IF;
 FOR side IN SELECT unnest(ARRAY['source','destination']) LOOP
  b=t->side;delta=CASE WHEN side='source' THEN -1 ELSE 1 END;
  IF data->>'reverses_id' IS NOT NULL AND b->'inventory_asset' IS DISTINCT FROM original.snapshot->'transfer'->(CASE WHEN side='source' THEN 'destination' ELSE 'source' END)->'inventory_asset' THEN RAISE EXCEPTION 'original saved asset snapshot required' USING ERRCODE='23514';END IF;
  SELECT e.*,o.branch_id,o.setup_id,o.reverses_id AS opening_reverse FROM {s}.inventory_costepoch e
   JOIN {s}.inventory_costopening o ON o.id=e.opening_id WHERE e.id=(b->>'epoch_id')::uuid INTO ep;
  SELECT * INTO cp FROM {s}.inventory_costpool WHERE id=(b->>'pool_id')::uuid FOR UPDATE;
  SELECT * INTO sb FROM {s}.inventory_stockbalance WHERE id=(b->>'balance_id')::bigint FOR UPDATE;
  IF ep.id IS NULL OR NOT ep.sealed OR ep.branch_id::text IS DISTINCT FROM b->>'branch_id' OR ep.opening_reverse IS NOT NULL
   OR EXISTS(SELECT 1 FROM {s}.inventory_costopening WHERE reverses_id=ep.opening_id)
   OR cp.id IS NULL OR cp.epoch_id<>ep.id OR cp.variant_id<>pr.id OR cp.balance_id<>sb.id OR sb.branch_id<>ep.branch_id OR sb.variant_id<>pr.id
   OR cp.quantity<>sb.on_hand OR cp.reserved<>sb.reserved OR cp.balance_version<>sb.version
   OR cp.quantity IS DISTINCT FROM (b->>'quantity_before')::bigint OR cp.value IS DISTINCT FROM (b->>'value_before')::numeric
   OR cp.version IS DISTINCT FROM (b->>'pool_version')::integer OR sb.version IS DISTINCT FROM (b->>'balance_version')::integer
   OR cp.reserved IS DISTINCT FROM (b->>'reserved')::bigint
   OR (b->>'quantity_after')::bigint IS DISTINCT FROM cp.quantity+delta*qty
   OR (b->>'value_after')::numeric IS DISTINCT FROM cp.value+delta*amount
   OR (b->>'pool_version_after')::bigint<>cp.version::bigint+1 OR (b->>'balance_version_after')::bigint<>sb.version::bigint+1
   OR (b->>'quantity_after')::numeric<cp.reserved OR (b->>'quantity_after')::numeric>9223372036854775807::numeric
   OR (b->>'value_after')::numeric<0 OR (b->>'value_after')::numeric>9999999999999999.99
   OR ((b->>'quantity_after')::bigint=0 AND (b->>'value_after')::numeric<>0)
   OR b->>'day' IS DISTINCT FROM data->>'day' OR b->'period'->>'id' IS DISTINCT FROM data->>'period_id'
   OR ep.setup_id::text IS DISTINCT FROM b->>'setup_id'
   OR NOT EXISTS(SELECT 1 FROM {s}.inventory_costsetuprevision cs WHERE cs.id=ep.setup_id AND cs.state='configured'
    AND cs.version=(b->>'setup_version')::integer AND cs.inventory_asset_id::text=b->'inventory_asset'->>'id')
   OR {s}.inventory_transfer_account((b->'inventory_asset'->>'id')::uuid) IS NULL THEN
   RAISE EXCEPTION 'transfer current pool/epoch/map mismatch' USING ERRCODE='23514';END IF;
  PERFORM {s}.inventory_assert_current_book(ep.id,NULL,NULL);
  IF side='source' AND data->>'reverses_id' IS NULL AND amount IS DISTINCT FROM round(cp.value*qty/cp.quantity,2) THEN
   RAISE EXCEPTION 'source moving average exact cost required' USING ERRCODE='23514';END IF;
  IF data->>'reverses_id' IS NULL AND {s}.inventory_transfer_account((b->'inventory_asset'->>'id')::uuid) IS DISTINCT FROM b->'inventory_asset' THEN
   RAISE EXCEPTION 'current inventory account snapshot required' USING ERRCODE='23514';END IF;
  -- Fresh extra=2 already includes the forward step and its saved inverse.
  -- Correction consumes the original claim; do not pre-increment versions.
  pending=CASE WHEN data->>'reverses_id' IS NULL THEN 2 ELSE 0 END;
  PERFORM {s}.inventory_transfer_capacity(ep.id,cp.id,sb.version::bigint,cp.version::bigint,pending);
 END LOOP;
 IF jsonb_typeof(snap->'command') IS DISTINCT FROM 'object' OR jsonb_typeof(snap->'command'->'variant_snapshot') IS DISTINCT FROM 'object'
  OR (data->>'reverses_id' IS NULL AND snap->'command'->>'position_id' IS DISTINCT FROM t->'positions'->'source'->>'id')
  OR (data->>'reverses_id' IS NOT NULL AND snap->'command'->>'position_id' IS DISTINCT FROM (SELECT position_id::text FROM {s}.inventory_stockoperation WHERE id=original.stock_operation_id))
 THEN RAISE EXCEPTION 'actual stock command snapshot required' USING ERRCODE='23514';END IF;
 IF data->>'reverses_id' IS NULL THEN
  IF snap->'command'->'variant_snapshot'->>'sku' IS DISTINCT FROM pr.sku
   OR snap->'command'->'variant_snapshot'->>'product' IS DISTINCT FROM pr.product_name
   OR snap->'command'->'variant_snapshot'->>'unit' IS DISTINCT FROM pr.unit
   OR snap->'command'->'variant_snapshot'->'specifications' IS DISTINCT FROM pr.specifications THEN
   RAISE EXCEPTION 'current stock catalog snapshot required' USING ERRCODE='23514';END IF;
 ELSIF snap->'command'->'variant_snapshot' IS DISTINCT FROM (SELECT variant_snapshot FROM {s}.inventory_stockoperation WHERE id=original.stock_operation_id) THEN
  RAISE EXCEPTION 'saved stock catalog snapshot required' USING ERRCODE='23514';END IF;
 IF pr.kind IN('frame','stock_lens','accessory') THEN
  IF jsonb_array_length(snap->'physical_changes')<>0 THEN RAISE EXCEPTION 'plain transfer has tracking' USING ERRCODE='23514';END IF;
 ELSE
  IF jsonb_array_length(snap->'physical_changes')<>(CASE WHEN pr.kind='device' THEN 1 ELSE 2 END) THEN
   RAISE EXCEPTION 'transfer identity coverage required' USING ERRCODE='23514';END IF;
  IF snap->'physical_changes'->0->>'id' IS DISTINCT FROM t->'positions'->'source'->>'id'
   OR snap->'physical_changes'->0->>'branch_before' IS DISTINCT FROM data->>'source_id'
   OR (snap->'physical_changes'->0->>'birth_required')::boolean
   OR (pr.kind='contact_lens' AND snap->'physical_changes'->1->>'branch_before' IS DISTINCT FROM data->>'destination_id')
  THEN RAISE EXCEPTION 'ordered actual source/destination tracking required' USING ERRCODE='23514';END IF;
  FOR c IN SELECT * FROM jsonb_array_elements(snap->'physical_changes') LOOP
   SELECT * INTO sp FROM {s}.inventory_stockposition WHERE id=(c->>'id')::uuid FOR UPDATE;
   IF (c->>'birth_required')::boolean THEN
    IF pr.kind<>'contact_lens' OR sp.id IS NOT NULL OR c->>'branch_after' IS DISTINCT FROM data->>'destination_id'
     OR (c->>'on_hand_before')::bigint<>0 OR (c->>'reserved')::bigint<>0 OR (c->>'version_before')::integer<>1
     OR (c->>'on_hand_after')::bigint<>qty OR (c->>'version_after')::integer<>2
     OR EXISTS(SELECT 1 FROM {s}.inventory_stockposition WHERE branch_id=(data->>'destination_id')::uuid AND variant_id=pr.id AND lot_id=(c->>'lot_id')::uuid)
     OR NOT EXISTS(SELECT 1 FROM {s}.inventory_stockposition src WHERE src.id=(t->'positions'->'source'->>'id')::uuid
      AND src.branch_id=(data->>'source_id')::uuid AND src.variant_id=pr.id AND src.lot_id=(c->>'lot_id')::uuid)
    THEN RAISE EXCEPTION 'actual destination lot birth required' USING ERRCODE='23514';END IF;
   ELSE
    IF sp.id IS NULL OR sp.variant_id<>pr.id OR sp.branch_id::text IS DISTINCT FROM c->>'branch_before'
     OR sp.version IS DISTINCT FROM (c->>'version_before')::integer OR sp.on_hand IS DISTINCT FROM (c->>'on_hand_before')::bigint
     OR sp.reserved IS DISTINCT FROM (c->>'reserved')::bigint OR (c->>'version_after')::bigint<>sp.version::bigint+1
    THEN RAISE EXCEPTION 'current physical transfer identity required' USING ERRCODE='23514';END IF;
    IF pr.kind='device' THEN
     IF sp.serial IS NULL OR sp.on_hand<>1 OR sp.reserved<>0 OR qty<>1 OR (c->>'on_hand_after')::bigint<>1
      OR c->>'branch_before' IS DISTINCT FROM data->>'source_id' OR c->>'branch_after' IS DISTINCT FROM data->>'destination_id'
     THEN RAISE EXCEPTION 'same available serial identity required' USING ERRCODE='23514';END IF;
    ELSE
     delta=CASE WHEN c->>'branch_before'=data->>'source_id' THEN -1 ELSE 1 END;
     IF sp.lot_id IS NULL OR c->>'branch_before' IS DISTINCT FROM c->>'branch_after'
      OR (c->>'on_hand_after')::bigint<>sp.on_hand+delta*qty OR (c->>'on_hand_after')::bigint<sp.reserved
      OR sp.lot_id IS DISTINCT FROM (t->'positions'->'source'->>'lot_id')::uuid THEN
      RAISE EXCEPTION 'same lot exact available delta required' USING ERRCODE='23514';END IF;
    END IF;
   END IF;
   IF (c->>'version_after')::bigint+{s}.inventory_transfer_position_claims((c->>'id')::uuid,CASE WHEN data->>'reverses_id' IS NULL THEN 1 ELSE -1 END)>2147483647 THEN RAISE EXCEPTION 'transfer tracking inverse headroom' USING ERRCODE='23514';END IF;
  END LOOP;
 END IF;
 IF amount>0 AND (jsonb_typeof(snap->'journal_counter') IS DISTINCT FROM 'object' OR (snap->'journal_counter'->>'next_number')::numeric IS DISTINCT FROM (SELECT next_number::numeric FROM {s}.finance_journalcounter WHERE id=1)) THEN RAISE EXCEPTION 'current counter snapshot required' USING ERRCODE='23514';END IF;
 IF amount>0 THEN PERFORM {s}.inventory_transfer_counter_check(CASE WHEN data->>'reverses_id' IS NULL THEN 4 ELSE 0 END);END IF;
END $$;
"""

SQL += r"""
CREATE FUNCTION {s}.inventory_assert_transfer_journal(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE j record;g record;side text;info jsonb;asset uuid;clearing uuid;line record;expected jsonb;oldj uuid;
BEGIN
 SELECT * INTO j FROM {s}.finance_journalentry WHERE id=target;
 SELECT * INTO g FROM {s}.inventory_costtransfer WHERE id=j.cost_transfer_id;
 side=j.transfer_side;info=g.snapshot->'transfer'->side;
 IF g.id IS NULL OR g.total_cost<=0 OR side NOT IN('source','destination') OR j.branch_id::text IS DISTINCT FROM info->>'branch_id'
 OR NOT EXISTS(SELECT 1 FROM {s}.finance_accountingperiod p WHERE p.id=j.period_id AND p.state<>'void' AND j.entry_date BETWEEN p.starts_on AND p.ends_on)
 OR j.period_id<>g.period_id OR j.entry_date<>g.day OR j.currency<>'SAR' OR j.total_debit<>g.total_cost OR j.total_credit<>g.total_cost
 OR j.created_by_id<>g.created_by_id OR j.reference<>g.id::text OR j.description<>g.reason
 OR j.number::numeric<>(g.snapshot->'journal_counter'->>'next_number')::numeric+(CASE WHEN side='source' THEN 0 ELSE 1 END)
 OR (SELECT count(*) FROM {s}.finance_journalline WHERE entry_id=j.id)<>2
 OR (SELECT count(*) FROM {s}.finance_journaloperation WHERE entry_id=j.id AND kind='transfer_cost_posted'
  AND created_by_id=g.created_by_id AND reason=g.reason AND payload_digest=g.payload_digest AND draft_id IS NULL AND draft_version IS NULL)<>1 THEN
  RAISE EXCEPTION 'paired transfer journal source incomplete' USING ERRCODE='23514';END IF;
 SELECT clearing_id INTO clearing FROM {s}.inventory_transferaccountingrevision WHERE id=g.configuration_id;
 asset=(info->'inventory_asset'->>'id')::uuid;
 IF g.reverses_id IS NOT NULL THEN
  SELECT journal_entry_id INTO oldj FROM {s}.inventory_costtransferleg WHERE transfer_id=g.reverses_id AND branch_id=j.branch_id;
  IF j.reverses_id IS DISTINCT FROM oldj THEN RAISE EXCEPTION 'saved branch journal reversal required' USING ERRCODE='23514';END IF;
 ELSIF j.reverses_id IS NOT NULL THEN RAISE EXCEPTION 'unexpected transfer journal reversal' USING ERRCODE='23514';END IF;
 FOR line IN SELECT * FROM {s}.finance_journalline WHERE entry_id=j.id ORDER BY position LOOP
  IF line.position NOT IN(1,2) THEN RAISE EXCEPTION 'transfer journal positions' USING ERRCODE='23514';END IF;
  IF g.reverses_id IS NOT NULL THEN
   IF NOT EXISTS(SELECT 1 FROM {s}.finance_journalline original WHERE original.entry_id=oldj AND original.position=line.position
    AND original.account_id=line.account_id AND original.debit=line.credit AND original.credit=line.debit
    AND original.account_snapshot=line.account_snapshot) THEN
    RAISE EXCEPTION 'saved journal amounts/accounts required' USING ERRCODE='23514';END IF;
  ELSE
   expected=CASE WHEN (side='source' AND line.position=1) OR (side='destination' AND line.position=2)
    THEN g.snapshot->'clearing' ELSE info->'inventory_asset' END;
   IF line.account_id::text IS DISTINCT FROM expected->>'id' OR line.account_snapshot IS DISTINCT FROM expected-'id'
    OR line.debit<>(CASE WHEN line.position=1 THEN g.total_cost ELSE 0 END)
    OR line.credit<>(CASE WHEN line.position=2 THEN g.total_cost ELSE 0 END) THEN
    RAISE EXCEPTION 'derived transfer asset/clearing entries required' USING ERRCODE='23514';END IF;
  END IF;
 END LOOP;
END $$;

CREATE FUNCTION {s}.inventory_transfer_effects(target uuid,phase text) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE g record;op record;leg record;ev record;vl record;mv record;which text;b jsonb;sign integer;original record;oldleg record;
 expected bigint;c jsonb;sp record;cp record;sb record;
BEGIN
 SELECT * INTO g FROM {s}.inventory_costtransfer WHERE id=target;
 IF g.id IS NULL OR (phase='history' AND NOT g.sealed) THEN RAISE EXCEPTION 'sealed paired transfer required' USING ERRCODE='23514';END IF;
 SELECT * INTO op FROM {s}.inventory_stockoperation WHERE id=g.stock_operation_id;
 IF op.id IS NULL OR op.variant_id<>g.variant_id OR op.quantity<>g.quantity OR op.created_by_id<>g.created_by_id
 OR op.operation_key<>g.operation_key OR op.payload_digest<>g.payload_digest OR op.reason<>g.reason
 OR op.position_id::text IS DISTINCT FROM g.snapshot->'command'->>'position_id'
 OR op.variant_snapshot IS DISTINCT FROM g.snapshot->'command'->'variant_snapshot'
 OR op.reference IS DISTINCT FROM g.snapshot->'command'->>'reference'
 OR (SELECT count(*) FROM {s}.inventory_stockmovement WHERE operation_id=op.id)<>2
 OR (SELECT count(*) FROM {s}.inventory_costtransferleg WHERE transfer_id=g.id)<>2
 OR (SELECT count(*) FROM {s}.inventory_costvalueevent WHERE transfer_id=g.id)<>2
 OR (SELECT count(*) FROM {s}.inventory_costvalueline WHERE transfer_id=g.id)<>2
 OR (SELECT count(*) FROM {s}.access_auditevent WHERE target_id=g.id::text AND actor_id=g.created_by_id
  AND action=CASE WHEN g.reverses_id IS NULL THEN 'inventory.transfer.posted' ELSE 'inventory.transfer.reversed' END)<>1
 OR (SELECT count(*) FROM {s}.access_auditevent WHERE target_id=op.id::text AND actor_id=g.created_by_id
  AND action=CASE WHEN g.reverses_id IS NULL THEN 'stock.transfer_posted' ELSE 'stock.operation_reversed' END)<>1 THEN
  RAISE EXCEPTION 'paired transfer physical/source/audit incomplete' USING ERRCODE='23514';END IF;
 IF g.reverses_id IS NULL THEN
  IF op.kind<>'transfer' OR op.reverses_id IS NOT NULL OR op.source_id<>g.source_id OR op.destination_id<>g.destination_id THEN
   RAISE EXCEPTION 'fresh transfer operation identity' USING ERRCODE='23514';END IF;
 ELSE
  SELECT * INTO original FROM {s}.inventory_costtransfer WHERE id=g.reverses_id AND sealed AND reverses_id IS NULL;
  IF original.id IS NULL OR original.total_cost<>g.total_cost OR original.quantity<>g.quantity
   OR op.kind<>'reversal' OR op.reverses_id<>original.stock_operation_id OR op.source_id<>g.destination_id OR op.destination_id<>g.source_id
   OR g.source_id<>original.destination_id OR g.destination_id<>original.source_id OR g.configuration_id<>original.configuration_id THEN
   RAISE EXCEPTION 'saved two-sided correction identity' USING ERRCODE='23514';END IF;
 END IF;
 FOR which IN SELECT unnest(ARRAY['source','destination']) LOOP
  b=g.snapshot->'transfer'->which;sign=CASE WHEN which='source' THEN -1 ELSE 1 END;
  SELECT * INTO leg FROM {s}.inventory_costtransferleg WHERE transfer_id=g.id AND inventory_costtransferleg.side=which;
  SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=leg.event_id;
  SELECT * INTO vl FROM {s}.inventory_costvalueline WHERE id=leg.value_line_id;
  SELECT * INTO mv FROM {s}.inventory_stockmovement WHERE id=leg.movement_id;
  IF leg.id IS NULL OR leg.branch_id::text IS DISTINCT FROM b->>'branch_id' OR ev.id IS NULL OR ev.transfer_id<>g.id OR ev.transfer_side<>which
   OR ev.epoch_id::text IS DISTINCT FROM b->>'epoch_id' OR ev.created_by_id<>g.created_by_id OR (phase<>'physical' AND NOT ev.sealed)
   OR vl.id IS NULL OR vl.transfer_id<>g.id OR vl.event_id<>ev.id OR vl.pool_id::text IS DISTINCT FROM b->>'pool_id'
   OR vl.before_quantity IS DISTINCT FROM (b->>'quantity_before')::bigint OR vl.after_quantity IS DISTINCT FROM (b->>'quantity_after')::bigint
   OR vl.before_value IS DISTINCT FROM (b->>'value_before')::numeric OR vl.after_value IS DISTINCT FROM (b->>'value_after')::numeric
   OR vl.before_version IS DISTINCT FROM (b->>'pool_version')::integer OR vl.after_version::bigint<>vl.before_version::bigint+1
   OR vl.after_quantity<>vl.before_quantity+sign*g.quantity OR vl.after_value<>vl.before_value+sign*g.total_cost
   OR mv.variant_snapshot IS DISTINCT FROM op.variant_snapshot
   OR mv.id IS NULL OR mv.operation_id<>op.id OR mv.branch_id<>leg.branch_id OR mv.variant_id<>g.variant_id OR mv.delta<>sign*g.quantity
   OR mv.position_id::text IS DISTINCT FROM (SELECT p->>'id' FROM jsonb_array_elements(g.snapshot->'physical_changes') p WHERE p->>'branch_before'=leg.branch_id::text OR p->>'branch_after'=leg.branch_id::text LIMIT 1)
   OR mv.before<>vl.before_quantity OR mv.after<>vl.after_quantity OR mv.reserved_after<>(b->>'reserved')::bigint
   OR op.before_values->leg.branch_id::text->>'version' IS DISTINCT FROM b->>'balance_version'
   OR (op.after_values->leg.branch_id::text->>'version')::bigint<>(b->>'balance_version')::bigint+1 THEN
   RAISE EXCEPTION 'exact paired transfer leg required' USING ERRCODE='23514';END IF;
  IF g.reverses_id IS NULL THEN
   IF ev.reverses_id IS NOT NULL OR vl.reverses_id IS NOT NULL THEN RAISE EXCEPTION 'unexpected transfer reversal link' USING ERRCODE='23514';END IF;
  ELSE
   SELECT * INTO oldleg FROM {s}.inventory_costtransferleg WHERE transfer_id=g.reverses_id AND branch_id=leg.branch_id;
   IF ev.reverses_id IS DISTINCT FROM oldleg.event_id OR vl.reverses_id IS DISTINCT FROM oldleg.value_line_id THEN
    RAISE EXCEPTION 'original branch value source required' USING ERRCODE='23514';END IF;
  END IF;
  IF g.total_cost=0 THEN
   IF leg.journal_entry_id IS NOT NULL OR EXISTS(SELECT 1 FROM {s}.finance_journalentry WHERE cost_transfer_id=g.id) THEN
    RAISE EXCEPTION 'zero transfer has no journal' USING ERRCODE='23514';END IF;
  ELSE
   IF leg.journal_entry_id IS NULL OR NOT EXISTS(SELECT 1 FROM {s}.finance_journalentry WHERE id=leg.journal_entry_id
    AND cost_transfer_id=g.id AND transfer_side=which) THEN RAISE EXCEPTION 'both branch journals required' USING ERRCODE='23514';END IF;
   PERFORM {s}.inventory_assert_transfer_journal(leg.journal_entry_id);
  END IF;
  IF phase<>'history' THEN
   SELECT * INTO sb FROM {s}.inventory_stockbalance WHERE id=(b->>'balance_id')::bigint;
   IF sb.on_hand<>vl.after_quantity OR sb.reserved<>(b->>'reserved')::bigint OR sb.version::bigint<>(b->>'balance_version')::bigint+1 THEN
    RAISE EXCEPTION 'paired physical completion mismatch' USING ERRCODE='23514';END IF;
   IF phase='seal' THEN
    SELECT * INTO cp FROM {s}.inventory_costpool WHERE id=vl.pool_id;
    IF cp.quantity<>vl.after_quantity OR cp.value<>vl.after_value OR cp.version<>vl.after_version OR cp.reserved<>sb.reserved OR cp.balance_version<>sb.version THEN
     RAISE EXCEPTION 'paired value completion mismatch' USING ERRCODE='23514';END IF;
   END IF;
  END IF;
 END LOOP;
 IF g.total_cost>0 AND (SELECT count(*) FROM {s}.finance_journalentry WHERE cost_transfer_id=g.id)<>2 THEN
  RAISE EXCEPTION 'exactly two transfer journals required' USING ERRCODE='23514';END IF;
 IF phase<>'history' THEN
  FOR c IN SELECT * FROM jsonb_array_elements(g.snapshot->'physical_changes') LOOP
   SELECT * INTO sp FROM {s}.inventory_stockposition WHERE id=(c->>'id')::uuid;
   IF sp.id IS NULL OR sp.branch_id::text IS DISTINCT FROM c->>'branch_after' OR sp.variant_id<>g.variant_id
    OR sp.version IS DISTINCT FROM (c->>'version_after')::integer OR sp.on_hand IS DISTINCT FROM (c->>'on_hand_after')::bigint
    OR sp.reserved IS DISTINCT FROM (c->>'reserved')::bigint THEN
    RAISE EXCEPTION 'exact transfer tracking completion required' USING ERRCODE='23514';END IF;
  END LOOP;
  IF g.total_cost>0 AND (SELECT next_number FROM {s}.finance_journalcounter WHERE id=1)::numeric<>(g.snapshot->'journal_counter'->>'next_number')::numeric+2 THEN
   RAISE EXCEPTION 'paired journal counter completion required' USING ERRCODE='23514';END IF;
 END IF;
END $$;

CREATE FUNCTION {s}.inventory_assert_transfer(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN PERFORM {s}.inventory_transfer_effects(target,'history');END $$;

CREATE OR REPLACE FUNCTION {s}.inventory_gate_transfer_storage() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE g record;
BEGIN
 IF TG_OP='TRUNCATE' OR TG_OP='DELETE' THEN RAISE EXCEPTION 'paired transfer history immutable' USING ERRCODE='23514';END IF;
 IF TG_TABLE_NAME='inventory_costtransfer' THEN
  IF TG_OP='INSERT' THEN PERFORM {s}.inventory_check_transfer_group(to_jsonb(NEW));RETURN NEW;END IF;
  IF NOT OLD.sealed AND NEW.sealed AND (to_jsonb(OLD)-'sealed')=(to_jsonb(NEW)-'sealed') THEN
   PERFORM {s}.inventory_transfer_effects(OLD.id,'seal');RETURN NEW;
  END IF;
  RAISE EXCEPTION 'paired transfer identity immutable' USING ERRCODE='23514';
 END IF;
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'paired leg immutable' USING ERRCODE='23514';END IF;
 SELECT * INTO g FROM {s}.inventory_costtransfer WHERE id=NEW.transfer_id AND NOT sealed;
 IF g.id IS NULL OR NEW.branch_id::text IS DISTINCT FROM g.snapshot->'transfer'->NEW.side->>'branch_id'
 OR NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent WHERE id=NEW.event_id AND transfer_id=g.id AND transfer_side=NEW.side)
 OR NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueline WHERE id=NEW.value_line_id AND event_id=NEW.event_id AND transfer_id=g.id)
 OR NOT EXISTS(SELECT 1 FROM {s}.inventory_stockmovement WHERE id=NEW.movement_id AND operation_id=g.stock_operation_id AND branch_id=NEW.branch_id)
 THEN RAISE EXCEPTION 'actual typed paired leg required' USING ERRCODE='23514';END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.inventory_complete_transfer() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN PERFORM {s}.inventory_assert_transfer(NEW.id);RETURN NULL;END $$;
CREATE CONSTRAINT TRIGGER inventory_transfer_complete AFTER INSERT OR UPDATE ON {s}.inventory_costtransfer
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.inventory_complete_transfer();
"""

SQL += r"""
CREATE FUNCTION {s}.inventory_transfer_stock_allowed(tab text,op text,oldj jsonb,newj jsonb) RETURNS boolean
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE g record;side text;b jsonb;c jsonb;expected_pos text;
BEGIN
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF tab='inventory_stockmovement' AND EXISTS(SELECT 1 FROM {s}.inventory_costtransfer bound
  WHERE bound.stock_operation_id::text IN(newj->>'operation_id',oldj->>'operation_id') AND (bound.sealed OR op<>'INSERT')) THEN
  RAISE EXCEPTION 'paired transfer movement history immutable' USING ERRCODE='23514';END IF;
 IF op='DELETE' THEN RETURN false;END IF;
 FOR g IN SELECT * FROM {s}.inventory_costtransfer WHERE NOT sealed LOOP
  IF tab='inventory_stockposition' THEN
   FOR c IN SELECT * FROM jsonb_array_elements(g.snapshot->'physical_changes') LOOP
    IF newj->>'id' IS DISTINCT FROM c->>'id' OR newj->>'variant_id' IS DISTINCT FROM g.variant_id::text THEN CONTINUE;END IF;
    IF op='INSERT' AND (c->>'birth_required')::boolean AND newj->>'branch_id'=g.destination_id::text
     AND newj->>'lot_id'=c->>'lot_id' AND newj->>'serial' IS NULL AND newj->>'created_by_id'=g.created_by_id::text
     AND (newj->>'on_hand')::bigint=0 AND (newj->>'reserved')::bigint=0 AND (newj->>'version')::integer=1 THEN RETURN true;END IF;
    IF op='UPDATE' AND (oldj-ARRAY['on_hand','version','branch_id'])=(newj-ARRAY['on_hand','version','branch_id'])
     AND oldj->>'branch_id'=c->>'branch_before' AND newj->>'branch_id'=c->>'branch_after'
     AND (oldj->>'on_hand')::bigint=(c->>'on_hand_before')::bigint AND (newj->>'on_hand')::bigint=(c->>'on_hand_after')::bigint
     AND (oldj->>'version')::integer=(c->>'version_before')::integer AND (newj->>'version')::integer=(c->>'version_after')::integer
     AND (newj->>'reserved')::bigint=(c->>'reserved')::bigint THEN RETURN true;END IF;
   END LOOP;
  ELSE
   FOR side IN SELECT unnest(ARRAY['source','destination']) LOOP
    b=g.snapshot->'transfer'->side;
    IF tab='inventory_stockbalance' AND op='UPDATE' AND newj->>'id'=b->>'balance_id'
     AND (oldj-ARRAY['on_hand','version'])=(newj-ARRAY['on_hand','version'])
     AND (oldj->>'on_hand')::bigint=(b->>'quantity_before')::bigint AND (newj->>'on_hand')::bigint=(b->>'quantity_after')::bigint
     AND (oldj->>'version')::integer=(b->>'balance_version')::integer AND (newj->>'version')::bigint=(b->>'balance_version')::bigint+1
     AND (newj->>'reserved')::bigint=(b->>'reserved')::bigint THEN RETURN true;END IF;
    IF tab='inventory_stockmovement' AND op='INSERT' AND newj->>'operation_id'=g.stock_operation_id::text
     AND newj->>'branch_id'=b->>'branch_id' AND newj->>'variant_id'=g.variant_id::text
     AND newj->'variant_snapshot' IS NOT DISTINCT FROM g.snapshot->'command'->'variant_snapshot'
     AND newj->>'receipt_id' IS NULL AND newj->>'reservation_event_id' IS NULL AND newj->>'sale_return_line_id' IS NULL
     AND (newj->>'delta')::bigint=(CASE WHEN side='source' THEN -1 ELSE 1 END)*g.quantity
     AND (newj->>'before')::bigint=(b->>'quantity_before')::bigint AND (newj->>'after')::bigint=(b->>'quantity_after')::bigint
     AND (newj->>'reserved_after')::bigint=(b->>'reserved')::bigint THEN
     SELECT p->>'id' INTO expected_pos FROM jsonb_array_elements(g.snapshot->'physical_changes') p
      WHERE p->>'branch_before'=b->>'branch_id' OR p->>'branch_after'=b->>'branch_id' LIMIT 1;
     IF newj->>'position_id' IS NOT DISTINCT FROM expected_pos THEN RETURN true;END IF;
    END IF;
   END LOOP;
  END IF;
 END LOOP;
 RETURN false;
END $$;

CREATE FUNCTION {s}.inventory_check_transfer_value(tab text,op text,oldj jsonb,newj jsonb) RETURNS boolean
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE ev record;g record;b jsonb;side text;original record;data jsonb;other text;
BEGIN
 data=CASE WHEN op='DELETE' THEN oldj ELSE newj END;
 IF data->>'transfer_id' IS NULL AND oldj->>'transfer_id' IS NULL THEN RETURN false;END IF;
 IF tab='inventory_costvalueevent' AND op='UPDATE' AND pg_trigger_depth()>1
  AND NOT (oldj->>'sealed')::boolean AND (newj->>'sealed')::boolean AND oldj-'sealed'=newj-'sealed' THEN RETURN true;END IF;
 IF op<>'INSERT' THEN RAISE EXCEPTION 'typed transfer value immutable' USING ERRCODE='23514';END IF;
 IF tab='inventory_costvalueevent' THEN
  SELECT * INTO g FROM {s}.inventory_costtransfer WHERE id=(data->>'transfer_id')::uuid AND NOT sealed;
  side=data->>'transfer_side';b=g.snapshot->'transfer'->side;
  IF g.id IS NULL OR side NOT IN('source','destination') OR (data->>'sealed')::boolean
   OR data->>'epoch_id' IS DISTINCT FROM b->>'epoch_id' OR data->>'created_by_id' IS DISTINCT FROM g.created_by_id::text
   OR data->>'operation_key'='00000000-0000-0000-0000-000000000000' THEN
   RAISE EXCEPTION 'actual pending transfer event required' USING ERRCODE='23514';END IF;
  FOREACH other IN ARRAY ARRAY['source_id','empty_source_id','delivery_id','sale_return_id','reservation_event_id','order_event_id','order_hold_id','reservation_snapshot','delivery_snapshot','return_snapshot'] LOOP
   IF data->>other IS NOT NULL THEN RAISE EXCEPTION 'mixed transfer source family denied' USING ERRCODE='23514';END IF;
  END LOOP;
  IF g.reverses_id IS NULL THEN
   IF data->>'reverses_id' IS NOT NULL THEN RAISE EXCEPTION 'unexpected event correction' USING ERRCODE='23514';END IF;
  ELSE
   SELECT * INTO original FROM {s}.inventory_costtransferleg WHERE transfer_id=g.reverses_id AND branch_id=(b->>'branch_id')::uuid;
   IF data->>'reverses_id' IS DISTINCT FROM original.event_id::text THEN RAISE EXCEPTION 'original value event required' USING ERRCODE='23514';END IF;
  END IF;
 ELSE
  SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=(data->>'event_id')::uuid;
  SELECT * INTO g FROM {s}.inventory_costtransfer WHERE id=ev.transfer_id AND NOT sealed;b=g.snapshot->'transfer'->ev.transfer_side;
  IF g.id IS NULL OR ev.sealed OR data->>'transfer_id' IS DISTINCT FROM g.id::text
   OR data->>'pool_id' IS DISTINCT FROM b->>'pool_id'
   OR (data->>'before_quantity')::bigint IS DISTINCT FROM (b->>'quantity_before')::bigint
   OR (data->>'after_quantity')::bigint IS DISTINCT FROM (b->>'quantity_after')::bigint
   OR (data->>'before_value')::numeric IS DISTINCT FROM (b->>'value_before')::numeric
   OR (data->>'after_value')::numeric IS DISTINCT FROM (b->>'value_after')::numeric
   OR (data->>'before_version')::integer IS DISTINCT FROM (b->>'pool_version')::integer
   OR (data->>'after_version')::bigint IS DISTINCT FROM (b->>'pool_version')::bigint+1 THEN
   RAISE EXCEPTION 'exact transfer value line required' USING ERRCODE='23514';END IF;
  FOREACH other IN ARRAY ARRAY['source_line_id','empty_source_id','delivery_id','sale_return_id','reservation_event_id'] LOOP
   IF data->>other IS NOT NULL THEN RAISE EXCEPTION 'mixed transfer value line denied' USING ERRCODE='23514';END IF;
  END LOOP;
  IF g.reverses_id IS NULL THEN
   IF data->>'reverses_id' IS NOT NULL THEN RAISE EXCEPTION 'unexpected line correction' USING ERRCODE='23514';END IF;
  ELSE
   SELECT * INTO original FROM {s}.inventory_costtransferleg WHERE transfer_id=g.reverses_id AND branch_id=(b->>'branch_id')::uuid;
   IF data->>'reverses_id' IS DISTINCT FROM original.value_line_id::text THEN RAISE EXCEPTION 'saved branch value line required' USING ERRCODE='23514';END IF;
  END IF;
 END IF;
 RETURN true;
END $$;

CREATE FUNCTION {s}.inventory_complete_transfer_value(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE ev record;line record;b jsonb;
BEGIN
 SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=target;
 PERFORM {s}.inventory_transfer_effects(ev.transfer_id,'physical');
 SELECT * INTO line FROM {s}.inventory_costvalueline WHERE event_id=ev.id;
 b=(SELECT snapshot->'transfer'->ev.transfer_side FROM {s}.inventory_costtransfer WHERE id=ev.transfer_id);
 IF NOT EXISTS(SELECT 1 FROM {s}.inventory_costpool WHERE id=line.pool_id AND quantity=line.before_quantity
  AND value=line.before_value AND version=line.before_version) THEN RAISE EXCEPTION 'transfer pool changed before completion' USING ERRCODE='23514';END IF;
 UPDATE {s}.inventory_costvalueevent SET sealed=true WHERE id=ev.id;
 UPDATE {s}.inventory_costpool SET quantity=line.after_quantity,value=line.after_value,version=line.after_version,
  reserved=(b->>'reserved')::bigint,balance_version=(b->>'balance_version')::integer+1 WHERE id=line.pool_id;
END $$;

CREATE OR REPLACE FUNCTION {s}.inventory_gate_transfer_family() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 IF {s}.inventory_check_transfer_value(TG_TABLE_NAME,TG_OP,CASE WHEN TG_OP='INSERT' THEN NULL ELSE to_jsonb(OLD) END,
  CASE WHEN TG_OP='DELETE' THEN NULL ELSE to_jsonb(NEW) END) THEN
  IF TG_OP='DELETE' THEN RETURN OLD;END IF;RETURN NEW;
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD;END IF;RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION {s}.finance_gate_transfer_family() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE data jsonb;g record;b jsonb;
BEGIN
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 data=CASE WHEN TG_OP='DELETE' THEN to_jsonb(OLD) ELSE to_jsonb(NEW) END;
 IF TG_TABLE_NAME='finance_journaloperation' THEN
  IF (TG_OP<>'INSERT' OR data->>'kind' IS DISTINCT FROM 'transfer_cost_posted') AND EXISTS(
   SELECT 1 FROM {s}.finance_journalentry bound_entry WHERE bound_entry.cost_transfer_id IS NOT NULL
    AND bound_entry.id::text IN(data->>'entry_id',to_jsonb(OLD)->>'entry_id')) THEN
   RAISE EXCEPTION 'paired financial operation history immutable' USING ERRCODE='23514';END IF;
  IF data->>'kind'='transfer_cost_posted' AND NOT EXISTS(SELECT 1 FROM {s}.finance_journalentry j JOIN {s}.inventory_costtransfer pending_group ON pending_group.id=j.cost_transfer_id
   WHERE j.id=(data->>'entry_id')::uuid AND NOT pending_group.sealed AND j.created_by_id=(data->>'created_by_id')::uuid)
  THEN RAISE EXCEPTION 'typed transfer financial operation required' USING ERRCODE='23514';END IF;
 ELSE
  IF data->>'cost_transfer_id' IS NOT NULL OR to_jsonb(OLD)->>'cost_transfer_id' IS NOT NULL THEN
   IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'transfer financial history immutable' USING ERRCODE='23514';END IF;
   SELECT * INTO g FROM {s}.inventory_costtransfer WHERE id=(data->>'cost_transfer_id')::uuid AND NOT sealed;
   b=g.snapshot->'transfer'->(data->>'transfer_side');
   IF g.id IS NULL OR g.total_cost<=0 OR data->>'branch_id' IS DISTINCT FROM b->>'branch_id'
    OR data->>'period_id' IS DISTINCT FROM g.period_id::text OR data->>'entry_date' IS DISTINCT FROM g.day::text
    OR data->>'created_by_id' IS DISTINCT FROM g.created_by_id::text THEN
    RAISE EXCEPTION 'pending typed branch journal required' USING ERRCODE='23514';END IF;
  END IF;
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD;END IF;RETURN NEW;
END $$;

CREATE FUNCTION {s}.inventory_transfer_capacity_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE cp record;ev record;ep uuid;pending bigint;
BEGIN
 IF TG_TABLE_NAME='finance_journalcounter' OR TG_TABLE_NAME='finance_journalentry' THEN
  PERFORM {s}.inventory_transfer_counter_check(0);
  IF TG_TABLE_NAME='finance_journalcounter' AND EXISTS(SELECT 1 FROM {s}.inventory_costtransfer)
   AND (SELECT next_number::numeric FROM {s}.finance_journalcounter WHERE id=1)<>(SELECT coalesce(max(number),0)::numeric+1 FROM {s}.finance_journalentry) THEN
   RAISE EXCEPTION 'paired counter must match published journals' USING ERRCODE='23514';END IF;
  RETURN NULL;
 END IF;
 IF NOT EXISTS(SELECT 1 FROM {s}.inventory_costtransfer g WHERE NOT g.sealed OR (g.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costtransfer c WHERE c.reverses_id=g.id))) THEN RETURN NEW;END IF;
 IF TG_TABLE_NAME='inventory_costpool' THEN
  PERFORM {s}.inventory_transfer_capacity(NEW.epoch_id,NEW.id,NEW.balance_version,NEW.version,0);
 ELSIF TG_TABLE_NAME='inventory_stockbalance' THEN
  SELECT p.* INTO cp FROM {s}.inventory_costpool p JOIN {s}.inventory_costepoch e ON e.id=p.epoch_id
   JOIN {s}.inventory_costopening o ON o.id=e.opening_id WHERE p.balance_id=NEW.id AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costopening c WHERE c.reverses_id=o.id);
  IF cp.id IS NOT NULL THEN PERFORM {s}.inventory_transfer_capacity(cp.epoch_id,cp.id,NEW.version,NULL,0);END IF;
 ELSIF TG_TABLE_NAME='inventory_stockposition' THEN
  SELECT {s}.inventory_transfer_position_claims(NEW.id,0) INTO pending;
  IF NEW.version::bigint+pending>2147483647 THEN RAISE EXCEPTION 'pending tracked transfer inverse headroom' USING ERRCODE='23514';END IF;
 ELSIF TG_TABLE_NAME='inventory_costvalueevent' THEN
  PERFORM {s}.inventory_transfer_capacity(NEW.epoch_id,NULL,NULL,NULL,1);
 ELSE
  SELECT epoch_id INTO ep FROM {s}.inventory_costvalueevent WHERE id=NEW.event_id;
  PERFORM {s}.inventory_transfer_capacity(ep,NEW.pool_id,NULL,NULL,0,1);
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER inventory_transfer_capacity BEFORE UPDATE ON {s}.inventory_costpool FOR EACH ROW EXECUTE FUNCTION {s}.inventory_transfer_capacity_guard();
CREATE TRIGGER inventory_transfer_capacity BEFORE UPDATE ON {s}.inventory_stockbalance FOR EACH ROW EXECUTE FUNCTION {s}.inventory_transfer_capacity_guard();
CREATE TRIGGER inventory_transfer_capacity BEFORE UPDATE ON {s}.inventory_stockposition FOR EACH ROW EXECUTE FUNCTION {s}.inventory_transfer_capacity_guard();
CREATE TRIGGER inventory_transfer_capacity BEFORE INSERT ON {s}.inventory_costvalueevent FOR EACH ROW EXECUTE FUNCTION {s}.inventory_transfer_capacity_guard();
CREATE TRIGGER inventory_transfer_capacity BEFORE INSERT ON {s}.inventory_costvalueline FOR EACH ROW EXECUTE FUNCTION {s}.inventory_transfer_capacity_guard();
CREATE CONSTRAINT TRIGGER inventory_transfer_counter_complete AFTER UPDATE ON {s}.finance_journalcounter
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.inventory_transfer_capacity_guard();
CREATE CONSTRAINT TRIGGER inventory_transfer_counter_complete AFTER INSERT ON {s}.finance_journalentry
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.inventory_transfer_capacity_guard();
"""

SQL += r"""
CREATE FUNCTION {s}.inventory_transfer_position_claims(pos uuid,extra integer) RETURNS bigint
LANGUAGE sql SECURITY INVOKER SET search_path=pg_catalog AS $$
 SELECT {s}.inventory_transfer_pending(NULL,NULL,pos)+extra+
 (SELECT count(*) FROM {s}.inventory_costvalueline vl JOIN {s}.inventory_costvalueevent e ON e.id=vl.event_id
  JOIN {s}.inventory_costepoch ce ON ce.id=e.epoch_id WHERE e.source_id IS NULL AND e.empty_source_id IS NULL
  AND e.transfer_id IS NULL AND e.reverses_id IS NULL
  AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id)
  AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costopening c WHERE c.reverses_id=ce.opening_id))+
 2*(SELECT count(*) FROM {s}.inventory_stockreservation WHERE held>0)
$$;
"""


SQL += r"""
CREATE FUNCTION {s}.inventory_protect_transfer_history() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF TG_OP<>'INSERT' AND EXISTS(SELECT 1 FROM {s}.inventory_costtransfer bound
  WHERE bound.stock_operation_id::text IN(to_jsonb(OLD)->>'id',to_jsonb(NEW)->>'id')) THEN
  RAISE EXCEPTION 'paired stock operation history immutable' USING ERRCODE='23514';END IF;
 IF TG_OP='INSERT' AND EXISTS(SELECT 1 FROM {s}.inventory_costtransfer original
  WHERE original.stock_operation_id=NEW.reverses_id AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costtransfer correction
   WHERE correction.stock_operation_id=NEW.id AND correction.reverses_id=original.id AND NOT correction.sealed)) THEN
  RAISE EXCEPTION 'typed saved transfer correction required' USING ERRCODE='23514';END IF;
 IF TG_OP='DELETE' THEN RETURN OLD;END IF;RETURN NEW;
END $$;
CREATE TRIGGER inventory_transfer_operation_history BEFORE INSERT OR UPDATE OR DELETE ON {s}.inventory_stockoperation
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_protect_transfer_history();
"""


def definition(editor, signature):
    with editor.connection.cursor() as cursor:
        cursor.execute('SELECT pg_get_functiondef(to_regprocedure(%s))', [editor.connection.schema_name+'.'+signature])
        value = cursor.fetchone()[0]
    if value is None:
        raise RuntimeError('Missing transfer prerequisite '+signature)
    return value


def patches(s):
    def block(name, value):
        return '\n -- TRANSFER_BEGIN_'+name+'\n'+value.replace('{s}', s)+'\n -- TRANSFER_END_'+name+'\n'
    begin = 'BEGIN\n'
    return {
        'inventory_guard_value_event()': [(begin, begin+block('value', r"""
 IF {s}.inventory_check_transfer_value(TG_TABLE_NAME,TG_OP,CASE WHEN TG_OP='INSERT' THEN NULL ELSE to_jsonb(OLD) END,
  CASE WHEN TG_OP='DELETE' THEN NULL ELSE to_jsonb(NEW) END) THEN RETURN NEW;END IF;
"""))],
        'inventory_complete_value_event()': [(" IF ev.sealed THEN RETURN NULL; END IF;", " IF ev.sealed THEN RETURN NULL; END IF;"+block('complete', " IF ev.transfer_id IS NOT NULL THEN PERFORM {s}.inventory_complete_transfer_value(ev.id);RETURN NULL;END IF;"))],
        'inventory_guard_cost_pool()': [(begin, begin+block('pool', r"""
 IF TG_OP='UPDATE' AND pg_trigger_depth()>1 AND (to_jsonb(OLD)-ARRAY['quantity','value','version','balance_version','reserved'])=(to_jsonb(NEW)-ARRAY['quantity','value','version','balance_version','reserved'])
 AND EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent e JOIN {s}.inventory_costvalueline l ON l.event_id=e.id
  JOIN {s}.inventory_costtransfer g ON g.id=e.transfer_id WHERE NOT g.sealed AND e.sealed AND l.pool_id=OLD.id
  AND l.before_quantity=OLD.quantity AND l.before_value=OLD.value AND l.before_version=OLD.version
  AND l.after_quantity=NEW.quantity AND l.after_value=NEW.value AND l.after_version=NEW.version
  AND NEW.reserved=(g.snapshot->'transfer'->e.transfer_side->>'reserved')::bigint
  AND NEW.balance_version::bigint=(g.snapshot->'transfer'->e.transfer_side->>'balance_version')::bigint+1)
 THEN RETURN NEW;END IF;
"""))],
        'inventory_fence_opening_stock()': [(begin, begin+block('stock', " IF {s}.inventory_transfer_stock_allowed(TG_TABLE_NAME,TG_OP,CASE WHEN TG_OP='INSERT' THEN NULL ELSE to_jsonb(OLD) END,CASE WHEN TG_OP='DELETE' THEN NULL ELSE to_jsonb(NEW) END) THEN RETURN NEW;END IF;"))],
        'inventory_assert_current_book(uuid,uuid,uuid)': [(" IF net<>amount THEN", block('book', r"""
 FOR ev IN SELECT * FROM {s}.inventory_costvalueevent WHERE epoch_id=ep.id AND transfer_id IS NOT NULL LOOP
  PERFORM {s}.inventory_assert_transfer(ev.transfer_id);
  net=net+(SELECT sum(after_value-before_value) FROM {s}.inventory_costvalueline WHERE event_id=ev.id);
  IF closing_source IS NOT NULL AND ev.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=ev.id)
  THEN RAISE EXCEPTION 'pending transfer prevents retirement' USING ERRCODE='23514';END IF;
 END LOOP;
""")+" IF net<>amount THEN")],
        'finance_validate_journal()': [
            ('original.invoice_id AS original_invoice,', 'original.cost_transfer_id AS original_cost_transfer, original.invoice_id AS original_invoice,'),
            ('        IF NOT FOUND THEN CONTINUE; END IF;', '        IF NOT FOUND THEN CONTINUE; END IF;'+block('finance', r"""
 IF item.cost_transfer_id IS NOT NULL THEN
  PERFORM {s}.inventory_assert_transfer_journal(item.id);PERFORM {s}.inventory_assert_transfer(item.cost_transfer_id);CONTINUE;
 END IF;
 IF item.original_cost_transfer IS NOT NULL THEN RAISE EXCEPTION 'paired saved-source correction required' USING ERRCODE='23514';END IF;
"""))],
    }


FUNCTIONS = ('inventory_transfer_account(uuid)', 'inventory_transfer_pending(uuid,uuid,uuid)',
    'inventory_transfer_capacity(uuid,uuid,bigint,bigint,integer,integer)', 'inventory_transfer_counter_check(integer)',
    'inventory_check_transfer_group(jsonb)', 'inventory_assert_transfer_journal(uuid)', 'inventory_transfer_effects(uuid,text)',
    'inventory_assert_transfer(uuid)', 'inventory_complete_transfer()', 'inventory_transfer_stock_allowed(text,text,jsonb,jsonb)',
    'inventory_check_transfer_value(text,text,jsonb,jsonb)', 'inventory_complete_transfer_value(uuid)',
    'inventory_transfer_capacity_guard()', 'inventory_transfer_position_claims(uuid,integer)', 'inventory_protect_transfer_history()')


def install(apps, editor):
    s = editor.quote_name(editor.connection.schema_name)
    literal = "'"+editor.connection.schema_name.replace("'", "''")+"'"
    editor.execute(SQL.format(s=s, company_schema=literal), params=None)
    for signature, changes in patches(s).items():
        text = definition(editor, signature)
        for old, new in changes:
            if text.count(old) != 1:
                raise RuntimeError('Unexpected transfer guard '+signature+' '+old[:50])
            text = text.replace(old, new, 1)
        editor.execute(text, params=None)
    for signature in FUNCTIONS:
        editor.execute(f'REVOKE ALL ON FUNCTION {s}.{signature} FROM PUBLIC')


def uninstall(apps, editor):
    for model in ('CostTransferLeg', 'CostTransfer'):
        if apps.get_model('inventory', model).objects.using(editor.connection.alias).exists():
            raise RuntimeError('Refuse lossy paired-transfer downgrade: retained group/leg history.')
    s = editor.quote_name(editor.connection.schema_name)
    for signature, changes in reversed(list(patches(s).items())):
        text = definition(editor, signature)
        for old, new in reversed(changes):
            if text.count(new) != 1:
                raise RuntimeError('Unexpected protected transfer guard '+signature)
            text = text.replace(new, old, 1)
        editor.execute(text, params=None)
    for table in ('inventory_costpool','inventory_stockbalance','inventory_stockposition','inventory_costvalueevent','inventory_costvalueline'):
        editor.execute(f'DROP TRIGGER inventory_transfer_capacity ON {s}.{table}')
    editor.execute(f'DROP TRIGGER inventory_transfer_complete ON {s}.inventory_costtransfer')
    editor.execute(f'DROP TRIGGER inventory_transfer_operation_history ON {s}.inventory_stockoperation')
    for table in ('finance_journalcounter','finance_journalentry'):
        editor.execute(f'DROP TRIGGER inventory_transfer_counter_complete ON {s}.{table}')
    for module in ('inventory.migrations.0026_costtransfer_costtransferleg_and_more',
                   'inventory.migrations.0027_remove_costvalueevent_inventory_value_event_one_source_and_more',
                   'finance.migrations.0018_remove_journalentry_finance_posted_entry_valid_and_more'):
        from importlib import import_module
        if '.0026_' in module:
            text = import_module(module).SQL
            editor.execute(text[:text.index('CREATE TRIGGER')].replace('CREATE FUNCTION','CREATE OR REPLACE FUNCTION').format(s=s), params=None)
        else:
            # Drop the full family function and restore its schema-stage gate.
            name = 'inventory_gate_transfer_family' if module.startswith('inventory') else 'finance_gate_transfer_family'
            field = 'transfer_id' if name.startswith('inventory') else 'cost_transfer_id'
            editor.execute(f"""CREATE OR REPLACE FUNCTION {s}.{name}() RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE data jsonb;
BEGIN
 data=CASE WHEN TG_OP='DELETE' THEN to_jsonb(OLD) ELSE to_jsonb(NEW) END;
 IF data->>'{field}' IS NOT NULL OR data->>'transfer_side' IS NOT NULL OR data->>'kind'='transfer_cost_posted'
  OR (TG_OP='UPDATE' AND to_jsonb(OLD)->>'{field}' IS NOT NULL) THEN RAISE EXCEPTION 'transfer family awaits complete paired writer' USING ERRCODE='23514';END IF;
 IF TG_OP='DELETE' THEN RETURN OLD;END IF;RETURN NEW;
END $$;""",params=None)

    for signature in reversed(FUNCTIONS):
        editor.execute(f'DROP FUNCTION {s}.{signature}')


class Migration(migrations.Migration):
    dependencies = [('inventory','0027_remove_costvalueevent_inventory_value_event_one_source_and_more'),
                    ('finance','0018_remove_journalentry_finance_posted_entry_valid_and_more')]
    operations = [migrations.RunPython(install, uninstall)]
