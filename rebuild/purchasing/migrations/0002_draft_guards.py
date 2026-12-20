from django.db import migrations

SQL=r'''
CREATE FUNCTION {s}.purchase_amount(value numeric) RETURNS text LANGUAGE sql IMMUTABLE
SET search_path=pg_catalog AS $$ SELECT to_char(value,'FM9999999999999990.00') $$;

CREATE FUNCTION {s}.purchase_guard() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE h record;b record;sup record;v record;r jsonb;facts jsonb;expected jsonb;prior jsonb;
 qty bigint;gross numeric;disc numeric;net numeric;tax numeric;pay numeric;acq numeric;recover numeric;
 sg numeric:=0;sd numeric:=0;sn numeric:=0;st numeric:=0;sp numeric:=0;sa numeric:=0;sr numeric:=0;
 unresolved boolean:=false;line_pending boolean;line_index integer:=0;
BEGIN
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF TG_OP='DELETE' OR TG_TABLE_NAME='purchasing_purchaserevision' AND TG_OP<>'INSERT' THEN
  RAISE EXCEPTION 'purchase history immutable' USING ERRCODE='23514'; END IF;
 IF TG_TABLE_NAME='purchasing_purchasedraft' THEN
  IF TG_OP='INSERT' THEN
   IF NEW.version<>1 OR NEW.state<>'draft' OR NOT EXISTS(SELECT 1 FROM {s}.access_branch WHERE id=NEW.branch_id AND active)
   OR NOT EXISTS(SELECT 1 FROM {s}.suppliers_supplier WHERE id=NEW.supplier_id AND (data->>'active')::boolean) THEN
    RAISE EXCEPTION 'initial purchase draft' USING ERRCODE='23514'; END IF;
  ELSE
   IF OLD.state<>'draft' OR NEW.version<>OLD.version+1 OR NEW.id<>OLD.id OR NEW.branch_id<>OLD.branch_id
   OR NEW.supplier_id<>OLD.supplier_id OR NEW.created_by_id<>OLD.created_by_id OR NEW.created_at<>OLD.created_at THEN
    RAISE EXCEPTION 'purchase draft transition' USING ERRCODE='23514'; END IF;
  END IF;
  RETURN NEW;
 END IF;
 SELECT * INTO h FROM {s}.purchasing_purchasedraft WHERE id=NEW.draft_id;
 IF h.id IS NULL OR NEW.version<>h.version OR NEW.state<>h.state OR NEW.payload_digest !~ '^[a-f0-9]{{64}}$'
 OR length(btrim(NEW.reason))=0 OR length(NEW.reason)>300 OR NEW.operation_key='00000000-0000-0000-0000-000000000000'::uuid
 OR (SELECT count(*) FROM {s}.purchasing_purchaserevision WHERE draft_id=h.id)<>NEW.version-1 THEN
  RAISE EXCEPTION 'purchase revision lineage' USING ERRCODE='23514'; END IF;
 IF NEW.state='cancelled' THEN
  SELECT data INTO prior FROM {s}.purchasing_purchaserevision WHERE draft_id=h.id AND version=NEW.version-1 AND state='draft';
  IF prior IS NULL OR prior IS DISTINCT FROM NEW.data THEN RAISE EXCEPTION 'purchase cancellation snapshot' USING ERRCODE='23514'; END IF;
  RETURN NEW;
 END IF;
 SELECT * INTO b FROM {s}.access_branch WHERE id=h.branch_id AND active;
 SELECT * INTO sup FROM {s}.suppliers_supplier WHERE id=h.supplier_id AND (data->>'active')::boolean;
 IF b.id IS NULL OR sup.id IS NULL OR NEW.data->'branch' IS DISTINCT FROM jsonb_build_object('id',b.id::text,'code',b.code,'name',b.name)
 OR NEW.data->'supplier' IS DISTINCT FROM jsonb_build_object('id',sup.id::text,'code',sup.code,'version',sup.version,
 'name',sup.data->>'name','address',sup.data->>'address','tax_reference',sup.data->>'tax_reference')
 OR NEW.data->>'schema' IS DISTINCT FROM '1' OR NEW.data->>'company_id' IS DISTINCT FROM
 (SELECT id::text FROM public.directory_company WHERE schema_name=TG_TABLE_SCHEMA) THEN
  RAISE EXCEPTION 'purchase company/parent snapshot' USING ERRCODE='23514'; END IF;
 facts=NEW.data->'facts';
 IF jsonb_typeof(facts) IS DISTINCT FROM 'object'
 OR EXISTS(SELECT 1 FROM unnest(ARRAY['currency','reference','invoice_on','due_on']) k WHERE jsonb_typeof(facts->k) IS DISTINCT FROM 'string')
 OR facts->>'currency' IS DISTINCT FROM 'SAR' OR length(facts->>'reference') NOT BETWEEN 1 AND 100
 OR facts->>'reference' IS DISTINCT FROM upper(regexp_replace(btrim(facts->>'reference'),'\s+',' ','g'))
 OR (facts->>'invoice_on')::date>(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Riyadh')::date
 OR (facts->>'due_on')::date<(facts->>'invoice_on')::date
 OR jsonb_typeof(NEW.data->'rows') IS DISTINCT FROM 'array' OR jsonb_array_length(NEW.data->'rows') NOT BETWEEN 1 AND 40 THEN
  RAISE EXCEPTION 'purchase document facts' USING ERRCODE='23514'; END IF;
 IF (SELECT count(DISTINCT ROW(x->>'variant_id',x->>'lot_code',x->>'serial')) FROM jsonb_array_elements(NEW.data->'rows') x)
 <>jsonb_array_length(NEW.data->'rows') OR EXISTS(SELECT 1 FROM jsonb_array_elements(NEW.data->'rows') x
 WHERE x->>'serial'<>'' GROUP BY x->>'serial' HAVING count(*)>1) THEN
  RAISE EXCEPTION 'purchase duplicate tracking' USING ERRCODE='23514'; END IF;
 FOR r IN SELECT * FROM jsonb_array_elements(NEW.data->'rows') LOOP
  line_index=line_index+1;
  IF NOT (r ?& ARRAY['variant_id','unit','quantity','unit_cost','discount','tax_amount','vat_basis','tax_evidence','zero_reason','lot_code','expires_on','serial','position','variant','amounts'])
  OR EXISTS(SELECT 1 FROM unnest(ARRAY['variant_id','unit','unit_cost','discount','tax_amount','vat_basis','tax_evidence','zero_reason','lot_code','serial']) k
    WHERE jsonb_typeof(r->k) IS DISTINCT FROM 'string')
  OR jsonb_typeof(r->'expires_on') NOT IN('string','null')
  OR (r->>'position')::integer<>line_index OR jsonb_typeof(r->'quantity')<>'number'
  OR (r->>'quantity')::numeric<>trunc((r->>'quantity')::numeric) OR (r->>'quantity')::numeric NOT BETWEEN 1 AND 1000000
  OR r->>'unit_cost' !~ '^(0|[1-9][0-9]{{0,15}})\.[0-9]{{6}}$'
  OR r->>'discount' !~ '^(0|[1-9][0-9]{{0,15}})\.[0-9]{{2}}$'
  OR r->>'tax_amount' !~ '^(0|[1-9][0-9]{{0,15}})\.[0-9]{{2}}$'
  OR r->>'vat_basis' NOT IN('pending','cost','recoverable') THEN
   RAISE EXCEPTION 'purchase amount input' USING ERRCODE='23514'; END IF;
  qty=(r->>'quantity')::bigint;gross=round(qty*(r->>'unit_cost')::numeric,2);
  disc=(r->>'discount')::numeric;tax=(r->>'tax_amount')::numeric;net=gross-disc;pay=net+tax;
  IF net<0 OR gross>9999999999999999.99 OR pay>9999999999999999.99 OR (net=0 AND tax>0)
  OR (net=0 AND length(btrim(r->>'zero_reason'))=0) OR (net>0 AND r->>'zero_reason'<>'')
  OR length(r->>'zero_reason')>300 OR length(r->>'tax_evidence')>300
  OR (tax>0 AND r->>'vat_basis'<>'pending' AND length(btrim(r->>'tax_evidence'))=0) THEN
   RAISE EXCEPTION 'purchase discount/tax/zero input' USING ERRCODE='23514'; END IF;
  line_pending=tax>0 AND r->>'vat_basis'='pending';unresolved=unresolved OR line_pending;
  acq=CASE WHEN line_pending THEN NULL ELSE net+CASE WHEN r->>'vat_basis'='cost' THEN tax ELSE 0 END END;
  recover=CASE WHEN line_pending THEN NULL WHEN r->>'vat_basis'='recoverable' THEN tax ELSE 0 END;
  expected=jsonb_build_object('gross',{s}.purchase_amount(gross),'discount',{s}.purchase_amount(disc),
   'net',{s}.purchase_amount(net),'tax',{s}.purchase_amount(tax),'payable',{s}.purchase_amount(pay),
   'acquisition',{s}.purchase_amount(acq),'recoverable_vat',{s}.purchase_amount(recover));
  IF r->'amounts' IS DISTINCT FROM expected THEN RAISE EXCEPTION 'purchase line totals' USING ERRCODE='23514'; END IF;
  SELECT cv.*,cp.name product_name,cp.kind product_kind,cp.version product_version,cp.active product_active INTO v
  FROM {s}.catalog_variant cv JOIN {s}.catalog_product cp ON cp.id=cv.product_id WHERE cv.id=(r->>'variant_id')::uuid;
  IF v.id IS NULL OR NOT v.active OR NOT v.product_active OR v.product_kind NOT IN('frame','stock_lens','accessory','contact_lens','device')
  OR r->>'unit' IS DISTINCT FROM v.unit OR r->'variant' IS DISTINCT FROM jsonb_build_object('id',v.id::text,'sku',v.sku,
    'product',v.product_name,'kind',v.product_kind,'unit',v.unit,'specifications',v.specifications,
    'variant_version',v.version,'product_version',v.product_version) THEN
   RAISE EXCEPTION 'purchase item snapshot/unit' USING ERRCODE='23514'; END IF;
  IF v.product_kind='contact_lens' THEN
   IF r->>'lot_code' !~ '^[A-Z0-9][A-Z0-9._/-]{{0,79}}$' OR r->>'expires_on' IS NULL OR r->>'serial'<>''
   OR (r->>'expires_on')::date<(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Riyadh')::date
   OR EXISTS(SELECT 1 FROM {s}.inventory_stocklot WHERE variant_id=v.id AND code=r->>'lot_code' AND expires_on<>(r->>'expires_on')::date) THEN
    RAISE EXCEPTION 'purchase lot identity' USING ERRCODE='23514'; END IF;
  ELSIF v.product_kind='device' THEN
   IF qty<>1 OR r->>'serial' !~ '^[A-Z0-9][A-Z0-9._/-]{{0,79}}$' OR r->>'lot_code'<>'' OR r->>'expires_on' IS NOT NULL
   OR EXISTS(SELECT 1 FROM {s}.inventory_stockposition WHERE serial=r->>'serial') THEN
    RAISE EXCEPTION 'purchase serial identity' USING ERRCODE='23514'; END IF;
  ELSIF r->>'lot_code'<>'' OR r->>'serial'<>'' OR r->>'expires_on' IS NOT NULL THEN
   RAISE EXCEPTION 'purchase plain identity' USING ERRCODE='23514'; END IF;
  sg=sg+gross;sd=sd+disc;sn=sn+net;st=st+tax;sp=sp+pay;sa=sa+coalesce(acq,0);sr=sr+coalesce(recover,0);
 END LOOP;
 IF greatest(sg,sd,sn,st,sp,sa,sr)>9999999999999999.99 THEN RAISE EXCEPTION 'purchase total capacity' USING ERRCODE='23514'; END IF;
 expected=jsonb_build_object('gross',{s}.purchase_amount(sg),'discount',{s}.purchase_amount(sd),'net',{s}.purchase_amount(sn),
 'tax',{s}.purchase_amount(st),'payable',{s}.purchase_amount(sp),
 'acquisition',CASE WHEN unresolved THEN NULL ELSE {s}.purchase_amount(sa) END,
 'recoverable_vat',CASE WHEN unresolved THEN NULL ELSE {s}.purchase_amount(sr) END);
 IF NEW.data->'totals' IS DISTINCT FROM expected THEN RAISE EXCEPTION 'purchase document totals' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.purchase_complete() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE target uuid;h record;last_version integer;num bigint;saved_state text;
BEGIN
 IF TG_TABLE_NAME='purchasing_purchasedraft' THEN target=NEW.id; ELSE target=NEW.draft_id; END IF;
 SELECT * INTO h FROM {s}.purchasing_purchasedraft WHERE id=target;
 SELECT max(version),count(*) INTO last_version,num FROM {s}.purchasing_purchaserevision WHERE draft_id=target;
 SELECT state INTO saved_state FROM {s}.purchasing_purchaserevision WHERE draft_id=target AND version=h.version;
 IF last_version IS DISTINCT FROM h.version OR num<>h.version OR saved_state IS DISTINCT FROM h.state THEN
  RAISE EXCEPTION 'purchase draft incomplete revision' USING ERRCODE='23514'; END IF;
 RETURN NULL;
END $$;
CREATE TRIGGER purchase_header_guard BEFORE INSERT OR UPDATE OR DELETE ON {s}.purchasing_purchasedraft
 FOR EACH ROW EXECUTE FUNCTION {s}.purchase_guard();
CREATE TRIGGER purchase_revision_guard BEFORE INSERT OR UPDATE OR DELETE ON {s}.purchasing_purchaserevision
 FOR EACH ROW EXECUTE FUNCTION {s}.purchase_guard();
CREATE CONSTRAINT TRIGGER purchase_header_complete AFTER INSERT OR UPDATE ON {s}.purchasing_purchasedraft
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.purchase_complete();
CREATE CONSTRAINT TRIGGER purchase_revision_complete AFTER INSERT ON {s}.purchasing_purchaserevision
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.purchase_complete();
'''


def install(apps,editor):
    schema=editor.quote_name(editor.connection.schema_name)
    editor.execute(SQL.format(s=schema))
    for fn in ('purchase_amount(numeric)','purchase_guard()','purchase_complete()'):
        editor.execute(f'REVOKE ALL ON FUNCTION {schema}.{fn} FROM PUBLIC')


def uninstall(apps,editor):
    schema=editor.quote_name(editor.connection.schema_name)
    for table,name in (('purchasing_purchasedraft','purchase_header_guard'),('purchasing_purchaserevision','purchase_revision_guard'),
        ('purchasing_purchasedraft','purchase_header_complete'),('purchasing_purchaserevision','purchase_revision_complete')):
        editor.execute(f'DROP TRIGGER {name} ON {schema}.{table}')
    for fn in ('purchase_complete()','purchase_guard()','purchase_amount(numeric)'):editor.execute(f'DROP FUNCTION {schema}.{fn}')


class Migration(migrations.Migration):
    dependencies=[('purchasing','0001_initial'),('inventory','0009_cost_opening_guards'),('suppliers','0002_supplier_guards')]
    operations=[migrations.RunPython(install,uninstall)]
