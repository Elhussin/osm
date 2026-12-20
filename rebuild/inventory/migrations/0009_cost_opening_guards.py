from importlib import import_module
from django.db import migrations

SQL = r'''
CREATE FUNCTION {s}.inventory_guard_opening() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE h record;o record;c record;b record;v jsonb;p record;actual jsonb;
BEGIN
 IF TG_TABLE_NAME='inventory_costopening' AND TG_OP='UPDATE' THEN
  IF pg_trigger_depth()>1 AND NOT OLD.sealed AND NEW.sealed
  AND (to_jsonb(OLD)-'sealed')=(to_jsonb(NEW)-'sealed') THEN RETURN NEW; END IF;
 END IF;
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'opening history immutable' USING ERRCODE='23514'; END IF;
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF TG_TABLE_NAME='inventory_costopeningline' THEN
  SELECT * INTO h FROM {s}.inventory_costopening WHERE id=NEW.opening_id;
  IF h.id IS NULL OR h.sealed THEN RAISE EXCEPTION 'opening line sealed' USING ERRCODE='23514'; END IF;
  IF NEW.value=0 AND length(btrim(NEW.zero_reason))=0 THEN
   RAISE EXCEPTION 'zero acquisition value needs explanation' USING ERRCODE='23514'; END IF;
  RETURN NEW;
 END IF;
 IF NEW.day<>(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Riyadh')::date THEN RAISE EXCEPTION 'opening date must be today' USING ERRCODE='23514'; END IF;
 IF NEW.sealed OR NEW.operation_key='00000000-0000-0000-0000-000000000000'::uuid
 OR NEW.payload_digest !~ '^[a-f0-9]{{64}}$' OR length(btrim(NEW.reason))=0 THEN
  RAISE EXCEPTION 'opening request invalid' USING ERRCODE='23514'; END IF;
 SELECT * INTO p FROM {s}.finance_accountingperiod WHERE id=NEW.period_id;
 IF p.id IS NULL OR p.state<>'open' OR NEW.day NOT BETWEEN p.starts_on AND p.ends_on THEN
  RAISE EXCEPTION 'opening period invalid' USING ERRCODE='23514'; END IF;
 IF NEW.reverses_id IS NOT NULL THEN
  SELECT * INTO o FROM {s}.inventory_costopening WHERE id=NEW.reverses_id;
  IF o.id IS NULL OR NOT o.sealed OR o.reverses_id IS NOT NULL OR o.branch_id<>NEW.branch_id
  OR o.setup_id<>NEW.setup_id OR o.total<>NEW.total OR o.snapshot IS DISTINCT FROM NEW.snapshot
  OR NEW.day<o.day THEN RAISE EXCEPTION 'opening correction source' USING ERRCODE='23514'; END IF;
  RETURN NEW;
 END IF;
 IF EXISTS(SELECT 1 FROM {s}.inventory_costopening candidate WHERE candidate.branch_id=NEW.branch_id
 AND candidate.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costopening r WHERE r.reverses_id=candidate.id)) THEN
  RAISE EXCEPTION 'branch already opened' USING ERRCODE='23514'; END IF;
 SELECT * INTO c FROM {s}.inventory_costsetuprevision WHERE branch_id=NEW.branch_id ORDER BY version DESC LIMIT 1;
 IF c.id IS NULL OR c.id<>NEW.setup_id OR c.state<>'configured' OR c.effective_on>NEW.day
 OR NEW.snapshot->'snapshot'->>'setup_id' IS DISTINCT FROM c.id::text
 OR (NEW.snapshot->'snapshot'->>'setup_version')::integer IS DISTINCT FROM c.version
 OR NEW.snapshot->'snapshot'->'accounts' IS DISTINCT FROM c.snapshot->'accounts'
 OR NEW.snapshot->'snapshot'->>'actor_id' IS DISTINCT FROM NEW.created_by_id::text
 OR NEW.snapshot->'snapshot'->>'branch_id' IS DISTINCT FROM NEW.branch_id::text
 OR NEW.snapshot->'snapshot'->>'effective_on' IS DISTINCT FROM to_char(NEW.day,'YYYY-MM-DD')
 OR NEW.snapshot->'snapshot'->>'company_id' IS DISTINCT FROM
 (SELECT id::text FROM public.directory_company WHERE schema_name=TG_TABLE_SCHEMA)
 OR NEW.snapshot->>'reason' IS DISTINCT FROM NEW.reason
 OR (NEW.snapshot->>'total')::numeric IS DISTINCT FROM NEW.total THEN
  RAISE EXCEPTION 'opening snapshot/source mismatch' USING ERRCODE='23514'; END IF;
 IF NOT EXISTS(SELECT 1 FROM {s}.finance_accountingperiod WHERE id=c.period_id AND state='open')
 OR NEW.snapshot->'snapshot'->'period' IS DISTINCT FROM jsonb_build_object('id',p.id::text,'code',p.code,
 'name',p.name,'starts_on',to_char(p.starts_on,'YYYY-MM-DD'),'ends_on',to_char(p.ends_on,'YYYY-MM-DD'),
 'state',p.state,'version',p.version) THEN
  RAISE EXCEPTION 'opening current period snapshot' USING ERRCODE='23514'; END IF;
 IF EXISTS(SELECT 1 FROM {s}.sales_cashregister WHERE cash_account_id IN
 (c.inventory_asset_id,c.opening_offset_id,c.cogs_id,c.supplier_payable_id,c.rounding_id,c.input_vat_id)) THEN
  RAISE EXCEPTION 'opening cost roles cannot use register cash' USING ERRCODE='23514'; END IF;
 IF EXISTS(WITH RECURSIVE tree AS (
 SELECT a.id,a.parent_id,a.kind,a.active,a.is_group,1 depth,ARRAY[a.id] path,false cycle FROM {s}.finance_account a
 WHERE a.id IN(c.inventory_asset_id,c.opening_offset_id,c.cogs_id,c.supplier_payable_id,c.rounding_id,c.input_vat_id)
 UNION ALL SELECT a.id,a.parent_id,a.kind,a.active,a.is_group,t.depth+1,t.path||a.id,a.id=ANY(t.path)
 FROM tree t JOIN {s}.finance_account a ON a.id=t.parent_id WHERE t.depth<=8 AND NOT t.cycle)
 SELECT 1 FROM tree WHERE NOT active OR cycle OR depth>8 OR (depth>1 AND NOT is_group) OR (depth=1 AND is_group)) THEN
  RAISE EXCEPTION 'opening accounts inactive' USING ERRCODE='23514'; END IF;
 IF jsonb_typeof(NEW.snapshot->'snapshot'->'lines') IS DISTINCT FROM 'array'
 OR jsonb_typeof(NEW.snapshot->'values') IS DISTINCT FROM 'array'
 OR jsonb_array_length(NEW.snapshot->'snapshot'->'lines') NOT BETWEEN 1 AND 500
 OR jsonb_array_length(NEW.snapshot->'values')<>jsonb_array_length(NEW.snapshot->'snapshot'->'lines')
 OR (SELECT count(*) FROM {s}.inventory_stockbalance WHERE branch_id=NEW.branch_id AND on_hand>0)
 <>jsonb_array_length(NEW.snapshot->'snapshot'->'lines') THEN
  RAISE EXCEPTION 'opening coverage incomplete' USING ERRCODE='23514'; END IF;
 IF (SELECT count(DISTINCT x->>'variant_id') FROM jsonb_array_elements(NEW.snapshot->'snapshot'->'lines') x)
 <>jsonb_array_length(NEW.snapshot->'snapshot'->'lines') THEN
  RAISE EXCEPTION 'opening duplicate snapshot' USING ERRCODE='23514'; END IF;
 IF (SELECT count(*) FROM {s}.inventory_stockposition WHERE branch_id=NEW.branch_id)>2000
 OR EXISTS(SELECT 1 FROM {s}.inventory_stockposition sp WHERE sp.branch_id=NEW.branch_id AND sp.on_hand>0
 AND NOT EXISTS(SELECT 1 FROM {s}.inventory_stockbalance sb WHERE sb.branch_id=NEW.branch_id AND sb.variant_id=sp.variant_id AND sb.on_hand>0))
 OR EXISTS(SELECT 1 FROM jsonb_array_elements(NEW.snapshot->'values') value
 WHERE (value->>'value') IS NULL OR (value->>'value') !~ '^(0|[1-9][0-9]{{0,15}})\.[0-9]{{2}}$') THEN
  RAISE EXCEPTION 'opening identities/value contract' USING ERRCODE='23514'; END IF;
 FOR v IN SELECT * FROM jsonb_array_elements(NEW.snapshot->'snapshot'->'lines') LOOP
  SELECT * INTO b FROM {s}.inventory_stockbalance WHERE id=(v->>'balance_id')::bigint AND branch_id=NEW.branch_id;
  IF b.id IS NULL OR b.variant_id::text IS DISTINCT FROM v->>'variant_id'
  OR b.on_hand IS DISTINCT FROM (v->>'on_hand')::bigint OR b.reserved IS DISTINCT FROM (v->>'reserved')::bigint
  OR b.version IS DISTINCT FROM (v->>'version')::integer OR b.on_hand<=0 THEN
   RAISE EXCEPTION 'opening stock stale' USING ERRCODE='23514'; END IF;
  SELECT coalesce(jsonb_agg(jsonb_build_object('id',sp.id::text,'version',sp.version,'on_hand',sp.on_hand,
  'reserved',sp.reserved,'lot_id',sp.lot_id::text,'serial',sp.serial,
  'expires_on',to_char(l.expires_on,'YYYY-MM-DD')) ORDER BY sp.id),'[]'::jsonb)
  INTO actual FROM {s}.inventory_stockposition sp LEFT JOIN {s}.inventory_stocklot l ON l.id=sp.lot_id
  WHERE sp.branch_id=NEW.branch_id AND sp.variant_id=b.variant_id;
  IF actual IS DISTINCT FROM v->'positions' THEN RAISE EXCEPTION 'opening positions stale' USING ERRCODE='23514'; END IF;
  IF EXISTS(SELECT 1 FROM {s}.catalog_variant cv JOIN {s}.catalog_product cp ON cp.id=cv.product_id
   WHERE cv.id=b.variant_id AND (cp.kind NOT IN('stock_lens','frame','accessory','contact_lens','device')
   OR (cp.kind IN('contact_lens','device') AND
    ((SELECT coalesce(sum(on_hand),0) FROM {s}.inventory_stockposition WHERE branch_id=NEW.branch_id AND variant_id=b.variant_id)<>b.on_hand
    OR (SELECT coalesce(sum(reserved),0) FROM {s}.inventory_stockposition WHERE branch_id=NEW.branch_id AND variant_id=b.variant_id)<>b.reserved))
   OR (cp.kind NOT IN('contact_lens','device') AND jsonb_array_length(actual)>0)
   OR EXISTS(SELECT 1 FROM {s}.inventory_stockposition sp LEFT JOIN {s}.inventory_stocklot lot ON lot.id=sp.lot_id
    WHERE sp.branch_id=NEW.branch_id AND sp.variant_id=b.variant_id AND
    ((cp.kind='contact_lens' AND (sp.lot_id IS NULL OR lot.variant_id IS DISTINCT FROM b.variant_id))
     OR (cp.kind='device' AND sp.serial IS NULL))))) THEN
    RAISE EXCEPTION 'opening physical coverage mismatch' USING ERRCODE='23514'; END IF;
 END LOOP;
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.inventory_assert_opening(target uuid) RETURNS void LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE h record;e record;o record;n integer;amount numeric;expected integer;
BEGIN
 SELECT * INTO h FROM {s}.inventory_costopening WHERE id=target;
 IF NOT FOUND THEN RETURN; END IF;
 SELECT count(*),sum(value) INTO n,amount FROM {s}.inventory_costopeningline WHERE opening_id=h.id;
 expected=jsonb_array_length(h.snapshot->'values');
 IF n<>expected OR amount IS DISTINCT FROM h.total OR EXISTS(
 SELECT 1 FROM {s}.inventory_costopeningline l WHERE l.opening_id=h.id AND NOT EXISTS(
 SELECT 1 FROM jsonb_array_elements(h.snapshot->'values') v
 JOIN jsonb_array_elements(h.snapshot->'snapshot'->'lines') b ON b->>'variant_id'=v->>'variant_id'
 WHERE v->>'variant_id'=l.variant_id::text AND (v->>'value')::numeric=l.value
 AND (b->>'on_hand')::bigint=l.quantity AND v->>'zero_reason'=l.zero_reason)) THEN
  RAISE EXCEPTION 'opening lines/source incomplete' USING ERRCODE='23514'; END IF;
 SELECT * INTO e FROM {s}.finance_journalentry WHERE cost_opening_id=h.id;
 IF h.total=0 THEN
  IF e.id IS NOT NULL THEN RAISE EXCEPTION 'zero opening has no journal' USING ERRCODE='23514'; END IF;
 ELSE
  IF e.id IS NULL OR e.branch_id<>h.branch_id OR e.period_id<>h.period_id OR e.entry_date<>h.day
  OR e.created_by_id<>h.created_by_id OR e.total_debit<>h.total OR e.total_credit<>h.total
  OR (SELECT count(*) FROM {s}.finance_journalline WHERE entry_id=e.id)<>2 THEN
   RAISE EXCEPTION 'opening journal/source incomplete' USING ERRCODE='23514'; END IF;
  IF h.reverses_id IS NULL THEN
   IF e.reverses_id IS NOT NULL OR EXISTS(SELECT 1 FROM {s}.finance_journalline l WHERE l.entry_id=e.id AND NOT (
   (l.position=1 AND l.account_id::text=h.snapshot->'snapshot'->'accounts'->'inventory_asset'->>'id' AND l.debit=h.total AND l.credit=0 AND l.account_snapshot=(h.snapshot->'snapshot'->'accounts'->'inventory_asset')-'id')
   OR (l.position=2 AND l.account_id::text=h.snapshot->'snapshot'->'accounts'->'opening_offset'->>'id' AND l.credit=h.total AND l.debit=0 AND l.account_snapshot=(h.snapshot->'snapshot'->'accounts'->'opening_offset')-'id'))) THEN
    RAISE EXCEPTION 'opening journal accounts' USING ERRCODE='23514'; END IF;
  ELSE
   SELECT * INTO o FROM {s}.finance_journalentry WHERE cost_opening_id=h.reverses_id;
   IF e.reverses_id IS DISTINCT FROM o.id OR EXISTS(SELECT 1 FROM {s}.finance_journalline l WHERE l.entry_id=e.id AND NOT EXISTS(
   SELECT 1 FROM {s}.finance_journalline orig WHERE orig.entry_id=o.id AND orig.position=l.position AND orig.account_id=l.account_id
   AND orig.debit=l.credit AND orig.credit=l.debit AND orig.account_snapshot=l.account_snapshot)) THEN
    RAISE EXCEPTION 'opening correction journal' USING ERRCODE='23514'; END IF;
  END IF;
 END IF;
 IF NOT h.sealed THEN UPDATE {s}.inventory_costopening SET sealed=true WHERE id=h.id; END IF;
END $$;

CREATE FUNCTION {s}.inventory_check_opening() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN PERFORM {s}.inventory_assert_opening(NEW.id); RETURN NULL; END $$;
CREATE TRIGGER inventory_opening_guard BEFORE INSERT OR UPDATE OR DELETE ON {s}.inventory_costopening
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_guard_opening();
CREATE TRIGGER inventory_opening_line_guard BEFORE INSERT OR UPDATE OR DELETE ON {s}.inventory_costopeningline
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_guard_opening();
CREATE CONSTRAINT TRIGGER inventory_opening_complete AFTER INSERT ON {s}.inventory_costopening
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.inventory_check_opening();

CREATE FUNCTION {s}.inventory_fence_opening_stock() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE old_branch uuid;new_branch uuid;
BEGIN
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF TG_TABLE_NAME='inventory_costsetuprevision' THEN
  new_branch=NEW.branch_id;
 ELSE
  IF TG_OP<>'INSERT' THEN old_branch=OLD.branch_id; END IF;
  IF TG_OP<>'DELETE' THEN new_branch=NEW.branch_id; END IF;
 END IF;
 IF EXISTS(SELECT 1 FROM {s}.inventory_costopening o WHERE o.branch_id IN(old_branch,new_branch)
 AND o.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costopening r WHERE r.reverses_id=o.id)) THEN
  RAISE EXCEPTION 'valued branch frozen until source-aware cost movements; correct opening first' USING ERRCODE='23514'; END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END $$;
CREATE TRIGGER inventory_opening_balance_fence BEFORE INSERT OR UPDATE OR DELETE ON {s}.inventory_stockbalance
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_fence_opening_stock();
CREATE TRIGGER inventory_opening_position_fence BEFORE INSERT OR UPDATE OR DELETE ON {s}.inventory_stockposition
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_fence_opening_stock();
CREATE TRIGGER inventory_opening_movement_fence BEFORE INSERT OR UPDATE OR DELETE ON {s}.inventory_stockmovement
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_fence_opening_stock();
CREATE TRIGGER inventory_opening_setup_fence BEFORE INSERT ON {s}.inventory_costsetuprevision
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_fence_opening_stock();
CREATE FUNCTION {s}.inventory_guard_opening_period() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 IF NEW.state='void' AND EXISTS(SELECT 1 FROM {s}.inventory_costopening WHERE period_id=NEW.id) THEN
  RAISE EXCEPTION 'opening source uses period, including zero value' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER inventory_opening_period_guard BEFORE UPDATE OF state ON {s}.finance_accountingperiod
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_guard_opening_period();
'''


def install(apps, schema_editor):
    from importlib import import_module
    base = import_module('sales.migrations.0039_negative_rounding_invoice_guard').FIXED_FINANCE
    # Exact source replacement is verified by the PostgreSQL opening and existing source tests.
    updated = base.replace('original.invoice_id AS original_invoice,',
        'original.invoice_id AS original_invoice, original.cost_opening_id AS original_cost_opening,')
    updated = updated.replace("OR (e.sale_return_id IS NOT NULL AND op.kind='sale_return_posted' AND op.draft_id IS NULL)",
        "OR (e.sale_return_id IS NOT NULL AND op.kind='sale_return_posted' AND op.draft_id IS NULL) OR (e.cost_opening_id IS NOT NULL AND op.kind='cost_opening_posted' AND op.draft_id IS NULL)")
    updated = updated.replace('        IF item.invoice_id IS NOT NULL THEN', '''
        IF item.cost_opening_id IS NOT NULL THEN
            PERFORM {schema}.inventory_assert_opening(item.cost_opening_id);
        END IF;
        IF item.original_cost_opening IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM {schema}.inventory_costopening c WHERE c.id=item.cost_opening_id AND c.reverses_id=item.original_cost_opening) THEN
            RAISE EXCEPTION 'opening correction source required' USING ERRCODE='23514';
        END IF;
        IF item.invoice_id IS NOT NULL THEN''')
    assert updated != base and 'original_cost_opening' in updated and "op.kind='cost_opening_posted'" in updated
    schema = schema_editor.quote_name(schema_editor.connection.schema_name)
    schema_editor.execute(SQL.format(s=schema))
    schema_editor.execute(updated.format(schema=schema))
    for name in ('inventory_guard_opening()', 'inventory_check_opening()', 'inventory_assert_opening(uuid)', 'inventory_fence_opening_stock()', 'inventory_guard_opening_period()'):
        schema_editor.execute(f'REVOKE ALL ON FUNCTION {schema}.{name} FROM PUBLIC')


def uninstall(apps, schema_editor):
    schema = schema_editor.quote_name(schema_editor.connection.schema_name)
    for table, trigger in (('inventory_costopening','inventory_opening_complete'), ('inventory_costopening','inventory_opening_guard'),
        ('inventory_costopeningline','inventory_opening_line_guard'), ('inventory_stockbalance','inventory_opening_balance_fence'),
        ('inventory_stockposition','inventory_opening_position_fence'), ('inventory_stockmovement','inventory_opening_movement_fence'),
        ('inventory_costsetuprevision','inventory_opening_setup_fence'), ('finance_accountingperiod','inventory_opening_period_guard')):
        schema_editor.execute(f'DROP TRIGGER {trigger} ON {schema}.{table}')
    base = import_module('sales.migrations.0039_negative_rounding_invoice_guard').FIXED_FINANCE
    schema_editor.execute(base.format(schema=schema))
    for name in ('inventory_check_opening()', 'inventory_assert_opening(uuid)', 'inventory_guard_opening()', 'inventory_fence_opening_stock()', 'inventory_guard_opening_period()'):
        schema_editor.execute(f'DROP FUNCTION {schema}.{name}')


class Migration(migrations.Migration):
    dependencies = [('inventory','0008_costopening_costopeningline_and_more'),
                    ('finance','0014_journalentry_cost_opening_and_more'), ('sales','0039_negative_rounding_invoice_guard')]
    operations = [migrations.RunPython(install, uninstall)]
