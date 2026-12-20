"""Advance lifecycle from initial coverage to the protected current source chain.

Reuse immutable installed guard templates, preserving the native daily writer;
only an actual sealed opening correction can retire later pool versions.
"""
from importlib import import_module
from django.db import migrations


SQL = r"""
CREATE FUNCTION {s}.inventory_version_capacity(current_version bigint,waiting bigint,step bigint,direction integer,retirement bigint)
RETURNS boolean LANGUAGE sql IMMUTABLE SECURITY INVOKER SET search_path=pg_catalog AS $$
 SELECT current_version>=1 AND waiting>=0 AND step>=1 AND retirement>=0 AND direction IN(-1,1)
  AND (direction=-1 OR waiting>=step)
  AND current_version::numeric+step+waiting+(CASE WHEN direction=-1 THEN step ELSE -step END)+retirement<=2147483647
$$;

CREATE FUNCTION {s}.inventory_check_delivery_versions(data jsonb)
RETURNS void LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
#variable_conflict use_column
DECLARE snap jsonb;g jsonb;r jsonb;position_group record;waiting bigint;direction integer;
BEGIN
 snap=data->'delivery_snapshot';
 SELECT CASE WHEN reverses_id IS NULL THEN -1 ELSE 1 END INTO direction
  FROM {s}.sales_saledelivery WHERE id=(data->>'delivery_id')::uuid;
 FOR g IN SELECT * FROM jsonb_array_elements(snap->'pools') LOOP
  SELECT count(*) INTO waiting FROM {s}.inventory_costvalueline l JOIN {s}.inventory_costvalueevent e ON e.id=l.event_id
   WHERE l.pool_id=(g->>'pool_id')::uuid AND e.delivery_id IS NOT NULL AND e.reverses_id IS NULL
    AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
  IF NOT {s}.inventory_version_capacity((g->>'pool_version')::bigint,waiting,1,direction,1) THEN
   RAISE EXCEPTION 'pool version correction/retirement capacity exhausted' USING ERRCODE='23514'; END IF;
  SELECT count(*) INTO waiting FROM {s}.inventory_costdeliveryallocation a
   JOIN {s}.inventory_costvalueline l ON l.id=a.value_line_id JOIN {s}.inventory_costvalueevent e ON e.id=l.event_id
   WHERE l.pool_id=(g->>'pool_id')::uuid AND e.reverses_id IS NULL
    AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
  IF NOT {s}.inventory_version_capacity((g->>'balance_version')::bigint,waiting,(g->>'stock_line_count')::bigint,direction,0) THEN
   RAISE EXCEPTION 'balance version correction capacity exhausted' USING ERRCODE='23514'; END IF;
 END LOOP;
 FOR r IN SELECT x FROM jsonb_array_elements(snap->'rows') x WHERE (x->>'stock')::boolean LOOP
  SELECT count(*) INTO waiting FROM {s}.inventory_costdeliveryallocation a
   JOIN {s}.sales_saledeliveryline dl ON dl.id=a.delivery_line_id
   JOIN {s}.inventory_reservationevent re ON re.id=dl.stock_event_id
   JOIN {s}.inventory_costvalueline l ON l.id=a.value_line_id JOIN {s}.inventory_costvalueevent e ON e.id=l.event_id
   WHERE re.reservation_id=(r->>'reservation_id')::uuid AND e.reverses_id IS NULL
    AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
  IF NOT {s}.inventory_version_capacity((r->>'reservation_version')::bigint,waiting,1,direction,0) THEN
   RAISE EXCEPTION 'reservation version correction capacity exhausted' USING ERRCODE='23514'; END IF;
 END LOOP;
 FOR position_group IN SELECT x->>'position_id' AS id,min((x->>'position_version')::bigint) AS version,count(*) AS steps
  FROM jsonb_array_elements(snap->'rows') x WHERE x->>'position_id' IS NOT NULL GROUP BY x->>'position_id' LOOP
  SELECT count(*) INTO waiting FROM {s}.inventory_costdeliveryallocation a
   JOIN {s}.sales_saledeliveryline dl ON dl.id=a.delivery_line_id
   JOIN {s}.inventory_stockmovement m ON m.reservation_event_id=dl.stock_event_id
   JOIN {s}.inventory_costvalueline l ON l.id=a.value_line_id JOIN {s}.inventory_costvalueevent e ON e.id=l.event_id
   WHERE m.position_id=position_group.id::uuid AND e.reverses_id IS NULL
    AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
  IF NOT {s}.inventory_version_capacity(position_group.version,waiting,position_group.steps,direction,0) THEN
   RAISE EXCEPTION 'position version correction capacity exhausted' USING ERRCODE='23514'; END IF;
 END LOOP;
END $$;

CREATE FUNCTION {s}.inventory_assert_current_book(target uuid,omit_empty uuid,closing_source uuid)
RETURNS void LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE ep record;opening record;ev record;cnt bigint;lines bigint;pools bigint;pending bigint;pending_lines bigint;
 amount numeric;net numeric;closing record;
BEGIN
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 SELECT * INTO ep FROM {s}.inventory_costepoch WHERE id=target;
 SELECT * INTO opening FROM {s}.inventory_costopening WHERE id=ep.opening_id;
 IF ep.id IS NULL OR NOT ep.sealed OR NOT opening.sealed THEN
  RAISE EXCEPTION 'current book needs a sealed opening epoch' USING ERRCODE='23514'; END IF;
 IF closing_source IS NULL THEN
  IF EXISTS(SELECT 1 FROM {s}.inventory_costopening WHERE reverses_id=opening.id) THEN
   RAISE EXCEPTION 'retired book cannot admit sources' USING ERRCODE='23514'; END IF;
 ELSE
  SELECT * INTO closing FROM {s}.inventory_costopening WHERE id=closing_source;
  IF closing.id IS NULL OR NOT closing.sealed OR closing.reverses_id IS DISTINCT FROM opening.id THEN
   RAISE EXCEPTION 'actual sealed opening correction required' USING ERRCODE='23514'; END IF;
  PERFORM {s}.inventory_assert_opening(closing.id);
 END IF;
 PERFORM {s}.inventory_assert_opening(opening.id);
 SELECT count(*),coalesce(sum(value),0) INTO pools,amount FROM {s}.inventory_costpool
  WHERE epoch_id=ep.id AND (omit_empty IS NULL OR empty_source_id IS DISTINCT FROM omit_empty);
 IF pools>500 OR EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent e WHERE e.epoch_id=ep.id
  AND (omit_empty IS NULL OR e.empty_source_id IS DISTINCT FROM omit_empty) AND (closing_source IS NULL OR e.source_id IS DISTINCT FROM closing_source) AND NOT e.sealed)
 OR (SELECT count(*) FROM {s}.inventory_costvalueevent WHERE epoch_id=ep.id AND source_id=opening.id)<>1
 THEN RAISE EXCEPTION 'current book source coverage invalid' USING ERRCODE='23514'; END IF;
 IF EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent e
  LEFT JOIN {s}.inventory_costemptyadmission a ON a.id=e.empty_source_id
  LEFT JOIN {s}.sales_saledelivery d ON d.id=e.delivery_id
  WHERE e.epoch_id=ep.id AND (omit_empty IS NULL OR e.empty_source_id IS DISTINCT FROM omit_empty) AND (closing_source IS NULL OR e.source_id IS DISTINCT FROM closing_source)
   AND ((e.source_id IS NOT NULL AND (e.source_id<>opening.id OR e.reverses_id IS NOT NULL))
    OR (e.empty_source_id IS NOT NULL AND (NOT a.sealed OR a.epoch_id<>ep.id OR e.reverses_id IS NOT NULL
     OR NOT EXISTS(SELECT 1 FROM {s}.inventory_costpool p WHERE p.empty_source_id=a.id AND p.epoch_id=ep.id)))
    OR (e.delivery_id IS NOT NULL AND (NOT d.sealed OR d.created_by_id<>e.created_by_id
     OR d.invoice_id::text IS DISTINCT FROM e.delivery_snapshot->>'invoice_id'
     OR jsonb_typeof(e.delivery_snapshot) IS DISTINCT FROM 'object'
     OR e.epoch_id::text IS DISTINCT FROM e.delivery_snapshot->>'epoch_id'
     OR (d.reverses_id IS NULL)<>(e.reverses_id IS NULL)
     OR (e.reverses_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent original
       WHERE original.id=e.reverses_id AND original.delivery_id=d.reverses_id AND original.epoch_id=ep.id AND original.sealed))))))
 THEN RAISE EXCEPTION 'current book typed source mismatch' USING ERRCODE='23514'; END IF;
 IF EXISTS(WITH chain AS (
  SELECT l.*,lag(l.after_quantity,1,0::bigint) OVER w AS previous_quantity,
   lag(l.after_value,1,0::numeric) OVER w AS previous_value,
   lag(l.after_version,1,0) OVER w AS previous_version
  FROM {s}.inventory_costvalueline l JOIN {s}.inventory_costvalueevent e ON e.id=l.event_id
  WHERE e.epoch_id=ep.id AND (omit_empty IS NULL OR e.empty_source_id IS DISTINCT FROM omit_empty) AND (closing_source IS NULL OR e.source_id IS DISTINCT FROM closing_source)
  WINDOW w AS (PARTITION BY l.pool_id ORDER BY l.before_version,l.id))
  SELECT 1 FROM chain WHERE before_quantity<>previous_quantity OR before_value<>previous_value OR before_version<>previous_version)
 OR EXISTS(SELECT 1 FROM {s}.inventory_costpool p LEFT JOIN LATERAL (
  SELECT l.* FROM {s}.inventory_costvalueline l JOIN {s}.inventory_costvalueevent e ON e.id=l.event_id
   WHERE l.pool_id=p.id AND (closing_source IS NULL OR e.source_id IS DISTINCT FROM closing_source) ORDER BY l.after_version DESC LIMIT 1) last ON true
  WHERE p.epoch_id=ep.id AND (omit_empty IS NULL OR p.empty_source_id IS DISTINCT FROM omit_empty)
   AND (last.id IS NULL OR last.after_quantity<>p.quantity OR last.after_value<>p.value OR last.after_version<>p.version))
 OR EXISTS(SELECT 1 FROM {s}.inventory_costvalueline l JOIN {s}.inventory_costvalueevent e ON e.id=l.event_id
  JOIN {s}.inventory_costpool p ON p.id=l.pool_id WHERE e.epoch_id=ep.id AND p.epoch_id<>ep.id)
 THEN RAISE EXCEPTION 'current book value chain mismatch' USING ERRCODE='23514'; END IF;
 net=opening.total;
 FOR ev IN SELECT * FROM {s}.inventory_costvalueevent WHERE epoch_id=ep.id AND delivery_id IS NOT NULL LOOP
  PERFORM {s}.inventory_assert_delivery_journal(ev.id);
  IF (SELECT count(*) FROM {s}.inventory_costvalueline WHERE event_id=ev.id)<>jsonb_array_length(ev.delivery_snapshot->'pools')
   OR EXISTS(SELECT 1 FROM {s}.inventory_costvalueline l WHERE l.event_id=ev.id AND NOT EXISTS(
    SELECT 1 FROM jsonb_array_elements(ev.delivery_snapshot->'pools') g WHERE g->>'pool_id'=l.pool_id::text
     AND (g->>'quantity_before')::bigint=l.before_quantity AND (g->>'quantity_after')::bigint=l.after_quantity
     AND (g->>'value_before')::numeric=l.before_value AND (g->>'value_after')::numeric=l.after_value
     AND (g->>'pool_version')::integer=l.before_version AND (g->>'pool_version_after')::integer=l.after_version))
  THEN RAISE EXCEPTION 'saved delivery transition mismatch' USING ERRCODE='23514'; END IF;
  net=net+(CASE WHEN ev.reverses_id IS NULL THEN -1 ELSE 1 END)*(ev.delivery_snapshot->>'total_cost')::numeric;
 END LOOP;
 IF net<>amount THEN RAISE EXCEPTION 'current book asset ledger mismatch' USING ERRCODE='23514'; END IF;
 IF EXISTS(SELECT 1 FROM {s}.inventory_costpool p JOIN {s}.inventory_stockbalance b ON b.id=p.balance_id
  WHERE p.epoch_id=ep.id AND (omit_empty IS NULL OR p.empty_source_id IS DISTINCT FROM omit_empty)
   AND (p.variant_id<>b.variant_id OR b.branch_id<>opening.branch_id OR p.quantity<>b.on_hand
    OR p.reserved<>b.reserved OR p.balance_version<>b.version))
 OR EXISTS(SELECT 1 FROM {s}.inventory_stockbalance b WHERE b.branch_id=opening.branch_id AND b.on_hand>0
  AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costpool p WHERE p.epoch_id=ep.id AND p.balance_id=b.id))
 OR EXISTS(SELECT 1 FROM {s}.inventory_costpool p JOIN {s}.catalog_variant v ON v.id=p.variant_id
  JOIN {s}.catalog_product pr ON pr.id=v.product_id LEFT JOIN LATERAL (
   SELECT coalesce(sum(sp.on_hand),0) AS quantity,coalesce(sum(sp.reserved),0) AS reserved,count(*) AS identities
    FROM {s}.inventory_stockposition sp WHERE sp.branch_id=opening.branch_id AND sp.variant_id=p.variant_id) physical ON true
  WHERE p.epoch_id=ep.id AND (omit_empty IS NULL OR p.empty_source_id IS DISTINCT FROM omit_empty) AND
   ((pr.kind IN('contact_lens','device') AND (physical.quantity<>p.quantity OR physical.reserved<>p.reserved))
    OR (pr.kind NOT IN('contact_lens','device') AND physical.identities<>0)))
 THEN RAISE EXCEPTION 'current book physical versions mismatch' USING ERRCODE='23514'; END IF;
 SELECT count(*) INTO cnt FROM {s}.inventory_costvalueevent e WHERE e.epoch_id=ep.id
  AND (omit_empty IS NULL OR e.empty_source_id IS DISTINCT FROM omit_empty) AND (closing_source IS NULL OR e.source_id IS DISTINCT FROM closing_source);
 SELECT count(*) INTO lines FROM {s}.inventory_costvalueline l JOIN {s}.inventory_costvalueevent e ON e.id=l.event_id
  WHERE e.epoch_id=ep.id AND (omit_empty IS NULL OR e.empty_source_id IS DISTINCT FROM omit_empty) AND (closing_source IS NULL OR e.source_id IS DISTINCT FROM closing_source);
 SELECT count(*) INTO pending FROM {s}.inventory_costvalueevent e WHERE e.epoch_id=ep.id AND e.delivery_id IS NOT NULL AND e.reverses_id IS NULL
  AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
 SELECT count(*) INTO pending_lines FROM {s}.inventory_costvalueline l JOIN {s}.inventory_costvalueevent e ON e.id=l.event_id
  WHERE e.epoch_id=ep.id AND e.delivery_id IS NOT NULL AND e.reverses_id IS NULL
   AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=e.id);
 IF cnt+501-pools+pending>2000 OR lines+1000-pools+pending_lines>80000 THEN
  RAISE EXCEPTION 'book correction/coverage/retirement capacity exhausted' USING ERRCODE='23514'; END IF;
 IF closing_source IS NOT NULL AND pending<>0 THEN
  RAISE EXCEPTION 'outstanding delivery source prevents retirement' USING ERRCODE='23514'; END IF;
END $$;
"""


def statements():
    prior=import_module('inventory.migrations.0015_empty_coverage_guards')
    delivery=import_module('inventory.migrations.0018_delivery_source_guards')
    proof=delivery.function(prior.PROOF_SQL,'inventory_assert_empty_proof',prefix='CREATE FUNCTION')
    start=proof.index(' IF (SELECT coalesce(sum(value),0)')
    stop=proof.index(' SELECT cv.id',start)
    proof=proof[:start]+' PERFORM {s}.inventory_assert_current_book(ep,origin,NULL);\n'+proof[stop:]
    proof=proof.replace('CREATE FUNCTION','CREATE OR REPLACE FUNCTION',1)
    event=delivery.function(prior.EVENT_SQL,'inventory_guard_value_event')
    event=event.replace("OR pool_row.version IS DISTINCT FROM 1 THEN",
        "OR (pool_row.version<>1 AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costopening c WHERE c.id=ev.source_id AND c.reverses_id IS NOT NULL)) THEN")
    event=event.replace('OR initial.after_version<>pool_row.version','OR initial.after_version<>1')
    event=event.replace('OR NEW.before_version<>1','OR NEW.before_version<>pool_row.version')
    event=event.replace('OR NEW.after_version<>2','OR NEW.after_version<>pool_row.version+1')
    marker=" IF TG_TABLE_NAME='inventory_costvalueevent' THEN\n  SELECT * INTO ep"
    branch=delivery.EVENT_BRANCH.replace('PERFORM {s}.inventory_check_delivery_plan(to_jsonb(NEW));',
        'PERFORM {s}.inventory_check_delivery_plan(to_jsonb(NEW));\n   PERFORM {s}.inventory_check_delivery_versions(to_jsonb(NEW));')
    event=event.replace(marker,branch+marker,1)
    complete=delivery.function(prior.EVENT_SQL,'inventory_complete_value_event')
    complete=complete.replace(' IF ev.sealed THEN RETURN NULL; END IF;',
        ' IF ev.sealed THEN RETURN NULL; END IF;\n IF ev.delivery_id IS NOT NULL THEN PERFORM {s}.inventory_complete_delivery_value(ev.id);RETURN NULL;END IF;',1)
    complete=complete.replace(' IF ev.reverses_id IS NOT NULL THEN\n  FOR item',
        ' IF ev.reverses_id IS NOT NULL THEN\n  PERFORM {s}.inventory_assert_current_book(ev.epoch_id,NULL,ev.source_id);\n  FOR item',1)
    complete=complete.replace('original.after_version=item.before_version','original.after_version=1')
    pool=delivery.function(prior.PROOF_SQL,'inventory_guard_cost_pool',prefix='CREATE FUNCTION')
    pool=pool.replace('CREATE FUNCTION','CREATE OR REPLACE FUNCTION',1)
    pool=pool.replace('OLD.version=1 AND NEW.version=2','NEW.version=OLD.version+1')
    pool=pool.replace('vl.after_version=2','vl.after_version=NEW.version')
    pool=pool.replace(" IF TG_OP='UPDATE' THEN"," IF TG_OP='UPDATE' THEN\n"+delivery.POOL_BRANCH,1)
    return proof,event,complete,pool


def install(apps,editor):
    s=editor.quote_name(editor.connection.schema_name)
    editor.execute(SQL.replace('{s}',s))
    proof,event,complete,pool=statements()
    editor.execute(proof.format(s=s,tenant=editor.quote_value(editor.connection.schema_name)))
    for text in (event,complete,pool):editor.execute(text.format(s=s))
    editor.execute(f'REVOKE ALL ON FUNCTION {s}.inventory_assert_current_book(uuid,uuid,uuid) FROM PUBLIC')
    editor.execute(f'REVOKE ALL ON FUNCTION {s}.inventory_check_delivery_versions(jsonb) FROM PUBLIC')
    editor.execute(f'REVOKE ALL ON FUNCTION {s}.inventory_version_capacity(bigint,bigint,bigint,integer,bigint) FROM PUBLIC')


def uninstall(apps,editor):
    Event=apps.get_model('inventory','CostValueEvent')
    if (Event.objects.filter(delivery_id__isnull=False).exists()
        or apps.get_model('inventory','CostDeliveryAllocation').objects.exists()
        or Event.objects.filter(source__reverses__isnull=False,lines__before_version__gt=1).exists()):
        # Reject before removing the version/correction budget guards, not in a later unapply.
        raise RuntimeError('Refuse lossy lifecycle downgrade with delivery/allocation/current-version retirement history')
    prior=import_module('inventory.migrations.0015_empty_coverage_guards')
    delivery=import_module('inventory.migrations.0018_delivery_source_guards')
    s=editor.quote_name(editor.connection.schema_name)
    proof=delivery.function(prior.PROOF_SQL,'inventory_assert_empty_proof',prefix='CREATE FUNCTION').replace('CREATE FUNCTION','CREATE OR REPLACE FUNCTION',1)
    editor.execute(proof.format(s=s,tenant=editor.quote_value(editor.connection.schema_name)))
    event=delivery.function(prior.EVENT_SQL,'inventory_guard_value_event')
    marker=" IF TG_TABLE_NAME='inventory_costvalueevent' THEN\n  SELECT * INTO ep"
    editor.execute(event.replace(marker,delivery.EVENT_BRANCH+marker,1).format(s=s))
    complete=delivery.function(prior.EVENT_SQL,'inventory_complete_value_event').replace(' IF ev.sealed THEN RETURN NULL; END IF;',
        ' IF ev.sealed THEN RETURN NULL; END IF;\n IF ev.delivery_id IS NOT NULL THEN PERFORM {s}.inventory_complete_delivery_value(ev.id);RETURN NULL;END IF;',1)
    editor.execute(complete.format(s=s))
    pool=delivery.function(prior.PROOF_SQL,'inventory_guard_cost_pool',prefix='CREATE FUNCTION').replace('CREATE FUNCTION','CREATE OR REPLACE FUNCTION',1)
    editor.execute(pool.replace(" IF TG_OP='UPDATE' THEN"," IF TG_OP='UPDATE' THEN\n"+delivery.POOL_BRANCH,1).format(s=s))
    editor.execute(f'DROP FUNCTION {s}.inventory_assert_current_book(uuid,uuid,uuid)')
    editor.execute(f'DROP FUNCTION {s}.inventory_check_delivery_versions(jsonb)')
    editor.execute(f'DROP FUNCTION {s}.inventory_version_capacity(bigint,bigint,bigint,integer,bigint)')


class Migration(migrations.Migration):
    dependencies=[('inventory','0018_delivery_source_guards')]
    operations=[migrations.RunPython(install,uninstall)]
