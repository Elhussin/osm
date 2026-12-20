from django.db import migrations

SQL = """
CREATE FUNCTION inventory_guard_cost_setup() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
 previous_version integer; b access_branch%ROWTYPE; p finance_accountingperiod%ROWTYPE;
 ids uuid[]; distinct_count integer; lineage_valid boolean;
 account_data jsonb; period_data jsonb := 'null'::jsonb; expected jsonb;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'cost setup immutable' USING ERRCODE='23514'; END IF;
 SELECT max(version) INTO previous_version FROM inventory_costsetuprevision WHERE branch_id=NEW.branch_id;
 IF NEW.version IS DISTINCT FROM coalesce(previous_version,0)+1 OR NEW.method IS DISTINCT FROM 'moving_average' THEN
  RAISE EXCEPTION 'cost setup version/method' USING ERRCODE='23514';
 END IF;
 SELECT * INTO b FROM access_branch WHERE id=NEW.branch_id AND active;
 IF NOT FOUND THEN RAISE EXCEPTION 'cost setup branch' USING ERRCODE='23514'; END IF;
 ids=array_remove(ARRAY[NEW.inventory_asset_id,NEW.supplier_payable_id,NEW.cogs_id,
     NEW.opening_offset_id,NEW.rounding_id,NEW.input_vat_id],NULL);
 IF NEW.state='configured' THEN
  IF NEW.inventory_asset_id IS NULL OR NEW.supplier_payable_id IS NULL OR NEW.cogs_id IS NULL
     OR NEW.opening_offset_id IS NULL OR NEW.rounding_id IS NULL THEN
   RAISE EXCEPTION 'cost accounts required' USING ERRCODE='23514';
  END IF;
  SELECT count(DISTINCT x) INTO distinct_count FROM unnest(ids) AS x;
  IF distinct_count<>cardinality(ids) OR EXISTS(SELECT 1 FROM sales_cashregister WHERE cash_account_id=ANY(ids)) THEN
   RAISE EXCEPTION 'cost accounts distinct from cash' USING ERRCODE='23514';
  END IF;
  IF EXISTS(
    SELECT 1 FROM (VALUES
     (NEW.inventory_asset_id,'asset','debit'),(NEW.supplier_payable_id,'liability','credit'),
     (NEW.cogs_id,'expense','debit'),(NEW.opening_offset_id,'equity','credit'),
     (NEW.rounding_id,'expense','debit'),(NEW.input_vat_id,'asset','debit')
    ) v(account_id,expected_kind,expected_side)
    LEFT JOIN finance_account a ON a.id=v.account_id
    WHERE v.account_id IS NOT NULL AND (a.id IS NULL OR NOT a.active OR a.is_group
      OR a.kind<>v.expected_kind OR a.normal_side<>v.expected_side)
  ) THEN RAISE EXCEPTION 'cost account role' USING ERRCODE='23514'; END IF;
  WITH RECURSIVE tree AS (
    SELECT id,parent_id,kind,is_group,active,kind AS expected_kind,false AS ancestor
    FROM finance_account WHERE id=ANY(ids)
    UNION
    SELECT a.id,a.parent_id,a.kind,a.is_group,a.active,t.expected_kind,true
    FROM finance_account a JOIN tree t ON t.parent_id=a.id
  ) SELECT bool_and(active AND kind=expected_kind AND (NOT ancestor OR is_group)) INTO lineage_valid FROM tree;
  IF NOT coalesce(lineage_valid,false) THEN RAISE EXCEPTION 'cost account lineage' USING ERRCODE='23514'; END IF;
  SELECT * INTO p FROM finance_accountingperiod WHERE id=NEW.period_id;
  IF NOT FOUND OR p.state<>'open' OR NOT(NEW.effective_on BETWEEN p.starts_on AND p.ends_on) THEN
   RAISE EXCEPTION 'cost period invalid' USING ERRCODE='23514';
  END IF;
  period_data=jsonb_build_object('id',p.id::text,'code',p.code,'name',p.name,
    'starts_on',to_char(p.starts_on,'YYYY-MM-DD'),'ends_on',to_char(p.ends_on,'YYYY-MM-DD'),
    'state',p.state,'version',p.version);
 ELSIF NEW.state='blocked' THEN
  IF cardinality(ids)<>0 OR NEW.period_id IS NOT NULL THEN
   RAISE EXCEPTION 'blocked cost setup has mappings' USING ERRCODE='23514';
  END IF;
 ELSE RAISE EXCEPTION 'cost setup state' USING ERRCODE='23514';
 END IF;
 SELECT jsonb_object_agg(v.role,CASE WHEN a.id IS NULL THEN 'null'::jsonb ELSE
   jsonb_build_object('id',a.id::text,'code',a.code,'name',a.name,'kind',a.kind,
    'normal_side',a.normal_side,'is_group',a.is_group,'path',a.path,'depth',a.depth,
    'active',a.active,'version',a.version,'parent_id',a.parent_id::text) END)
 INTO account_data FROM (VALUES
   ('inventory_asset',NEW.inventory_asset_id),('supplier_payable',NEW.supplier_payable_id),
   ('cogs',NEW.cogs_id),('opening_offset',NEW.opening_offset_id),
   ('rounding',NEW.rounding_id),('input_vat',NEW.input_vat_id)
 ) v(role,account_id) LEFT JOIN finance_account a ON a.id=v.account_id;
 expected=jsonb_build_object('schema',1,'branch_id',b.id::text,'branch_code',b.code,'branch_name',b.name,
   'version',NEW.version,'method',NEW.method,'effective_on',to_char(NEW.effective_on,'YYYY-MM-DD'),
   'state',NEW.state,'period',period_data,'accounts',account_data);
 IF NEW.snapshot IS DISTINCT FROM expected THEN
  RAISE EXCEPTION 'cost setup snapshot mismatch' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER inventory_cost_setup_guard BEFORE INSERT OR UPDATE OR DELETE
 ON inventory_costsetuprevision FOR EACH ROW EXECUTE FUNCTION inventory_guard_cost_setup();
"""

class Migration(migrations.Migration):
    dependencies=[('inventory','0006_costsetuprevision')]
    operations=[migrations.RunSQL(SQL,"DROP TRIGGER inventory_cost_setup_guard ON inventory_costsetuprevision; DROP FUNCTION inventory_guard_cost_setup();")]
