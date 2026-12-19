SQL=r'''
CREATE FUNCTION {s}.trade_credit_writer(actor uuid, branch uuid, customer uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 PERFORM {s}.trade_order_writer(actor,branch,customer);
 IF NOT EXISTS(SELECT 1 FROM {s}.access_roleassignment WHERE user_id=actor AND active AND
 ((role_id='owner' AND branch_id IS NULL) OR (role_id='branch_manager' AND branch_id=branch)))
 THEN RAISE EXCEPTION 'commercial credit approval role required' USING ERRCODE='23514';END IF;
END $$;

CREATE FUNCTION {s}.trade_credit_payable(revision uuid) RETURNS numeric
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE r {s}.wholesale_tradeorderrevision%ROWTYPE;o {s}.wholesale_tradeorder%ROWTYPE;
 seller {s}.finance_fiscalprofilerevision%ROWTYPE;terms {s}.wholesale_customerrevision%ROWTYPE;
 v {s}.catalog_variant%ROWTYPE;t {s}.sales_taxtreatmentrevision%ROWTYPE;rule {s}.catalog_pricerule%ROWTYPE;
 line jsonb;src jsonb;idx integer:=0;qty integer;price numeric;rate numeric;gross numeric;cut numeric;remaining numeric:=0;
 result numeric;day date:=(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Riyadh')::date;ties integer;
BEGIN
 SELECT * INTO r FROM {s}.wholesale_tradeorderrevision WHERE id=revision;
 SELECT * INTO o FROM {s}.wholesale_tradeorder WHERE id=r.order_id;
 SELECT * INTO terms FROM {s}.wholesale_customerrevision WHERE customer_id=o.customer_id ORDER BY version DESC LIMIT 1;
 SELECT * INTO seller FROM {s}.finance_fiscalprofilerevision ORDER BY version DESC LIMIT 1;
 IF r.id IS NULL OR r.state<>'draft' OR terms.id IS DISTINCT FROM r.customer_revision_id
  OR NOT terms.credit_enabled OR terms.data->'active' IS DISTINCT FROM 'true'::jsonb
  OR seller.id IS DISTINCT FROM r.fiscal_profile_id OR seller.registration_status='unknown'
  OR r.snapshot->>'as_of' IS DISTINCT FROM day::text OR r.snapshot->>'currency' IS DISTINCT FROM 'SAR'
  OR (r.snapshot->'customer'->>'version')::integer IS DISTINCT FROM terms.version
  OR jsonb_typeof(r.snapshot->'inputs') IS DISTINCT FROM 'array'
 THEN RAISE EXCEPTION 'current credit draft sources required' USING ERRCODE='23514';END IF;
 IF jsonb_array_length(r.snapshot->'inputs') NOT BETWEEN 1 AND 40
 OR jsonb_array_length(r.snapshot->'sources') IS DISTINCT FROM jsonb_array_length(r.snapshot->'inputs')
 THEN RAISE EXCEPTION 'credit line shape invalid' USING ERRCODE='23514';END IF;
 FOR line IN SELECT jsonb_array_elements(r.snapshot->'inputs') LOOP
  src=r.snapshot->'sources'->idx;idx=idx+1;
  IF jsonb_typeof(line) IS DISTINCT FROM 'object' OR line->>'quantity' !~ '^[0-9]+$'
   THEN RAISE EXCEPTION 'credit quantity invalid' USING ERRCODE='23514';END IF;
  qty=(line->>'quantity')::integer;
  SELECT v0.* INTO v FROM {s}.catalog_variant v0 JOIN {s}.catalog_product p ON p.id=v0.product_id
    WHERE v0.sku=line->>'sku' AND v0.active AND p.active AND p.kind<>'rx_lens';
  IF v.id IS NULL OR qty NOT BETWEEN 1 AND 1000000 THEN RAISE EXCEPTION 'credit variant invalid' USING ERRCODE='23514';END IF;
  SELECT * INTO rule FROM {s}.catalog_pricerule WHERE variant_id=v.id AND active AND channel='wholesale' AND customer_id IS NULL
    AND min_quantity<=qty AND valid_from<=day AND (valid_until IS NULL OR valid_until>=day)
    AND (branch_id IS NULL OR branch_id=o.branch_id) AND (trade_customer_id IS NULL OR trade_customer_id=o.customer_id)
    ORDER BY (trade_customer_id IS NOT NULL) DESC,(branch_id IS NOT NULL) DESC,min_quantity DESC LIMIT 1;
  IF rule.id IS NOT NULL THEN
   SELECT count(*) INTO ties FROM {s}.catalog_pricerule WHERE variant_id=v.id AND active AND channel='wholesale' AND customer_id IS NULL
    AND min_quantity=rule.min_quantity AND valid_from<=day AND (valid_until IS NULL OR valid_until>=day)
    AND (branch_id IS NULL OR branch_id=o.branch_id) AND (trade_customer_id IS NULL OR trade_customer_id=o.customer_id)
    AND (branch_id IS NOT NULL)=(rule.branch_id IS NOT NULL) AND (trade_customer_id IS NOT NULL)=(rule.trade_customer_id IS NOT NULL);
   IF ties<>1 THEN RAISE EXCEPTION 'ambiguous commercial credit price' USING ERRCODE='23514';END IF;
  END IF;
  price=coalesce(rule.unit_price,v.base_price);
  IF price::text IN('NaN','Infinity','-Infinity') OR (src->'catalog'->>'unit_price')::numeric IS DISTINCT FROM price
   OR src->'catalog'->>'variant_id' IS DISTINCT FROM v.id::text
   OR src->'catalog'->>'rule_id' IS DISTINCT FROM rule.id::text
   OR (src->'catalog'->>'variant_version')::integer IS DISTINCT FROM v.version
   OR (src->'catalog'->>'quantity')::integer IS DISTINCT FROM qty
   OR src->'catalog'->>'trade_customer_id' IS DISTINCT FROM o.customer_id::text
   OR (src->'catalog'->>'trade_customer_version')::integer IS DISTINCT FROM terms.version
  THEN RAISE EXCEPTION 'current commercial price source mismatch' USING ERRCODE='23514';END IF;
  rate=0;
  IF seller.registration_status='registered' THEN
   SELECT * INTO t FROM {s}.sales_taxtreatmentrevision WHERE variant_id=v.id AND valid_from<=day ORDER BY valid_from DESC,version DESC LIMIT 1;
   IF t.id IS NULL OR t.state<>'reviewed' OR (t.category='S' AND t.rate<>15) OR (t.category IN('Z','E','O') AND t.rate<>0)
    OR src->'tax_revision'->>'id' IS DISTINCT FROM t.id::text OR (src->'tax_revision'->>'version')::integer IS DISTINCT FROM t.version
    OR (src->'tax_revision'->>'rate')::numeric IS DISTINCT FROM t.rate
   THEN RAISE EXCEPTION 'current reviewed credit tax required' USING ERRCODE='23514';END IF;
   rate=t.rate;
  ELSIF src->'tax_revision' IS DISTINCT FROM 'null'::jsonb THEN RAISE EXCEPTION 'unregistered tax mismatch' USING ERRCODE='23514';
  END IF;
  gross=round(price*qty*(1+rate/100),2);cut=(line->>'discount_value')::numeric;
  IF cut IS NULL OR cut::text IN('NaN','Infinity','-Infinity') OR cut<0 OR cut<>round(cut,2) OR (line->>'discount_kind') NOT IN('amount','percent')
   THEN RAISE EXCEPTION 'credit line discount invalid' USING ERRCODE='23514';END IF;
  IF line->>'discount_kind'='percent' THEN
   IF cut>100 THEN RAISE EXCEPTION 'credit percentage invalid' USING ERRCODE='23514';END IF;
   cut=round(gross*cut/100,2);
  END IF;
  IF cut>gross THEN RAISE EXCEPTION 'credit discount exceeds line' USING ERRCODE='23514';END IF;
  remaining=remaining+gross-cut;
 END LOOP;
 cut=(r.snapshot->'document_discount_input'->>'value')::numeric;
 IF cut IS NULL OR cut::text IN('NaN','Infinity','-Infinity') OR cut<0 OR cut<>round(cut,2)
 OR (r.snapshot->'document_discount_input'->>'kind') NOT IN('amount','percent')
 THEN RAISE EXCEPTION 'credit document discount invalid' USING ERRCODE='23514';END IF;
 IF r.snapshot->'document_discount_input'->>'kind'='percent' THEN
  IF cut>100 THEN RAISE EXCEPTION 'credit document percentage invalid' USING ERRCODE='23514';END IF;
  cut=round(remaining*cut/100,2);
 END IF;
 result=remaining-cut;
 IF result<=0 OR result IS DISTINCT FROM r.payable OR (r.snapshot->'totals'->>'payable')::numeric IS DISTINCT FROM result
 THEN RAISE EXCEPTION 'credit payable differs from actual source' USING ERRCODE='23514';END IF;
 RETURN result;
END $$;

CREATE FUNCTION {s}.trade_credit_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE o {s}.wholesale_tradeorder%ROWTYPE;r {s}.wholesale_tradeorderrevision%ROWTYPE;c {s}.wholesale_creditcommitment%ROWTYPE;
 terms {s}.wholesale_customerrevision%ROWTYPE;used numeric;expected numeric;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'commercial credit source immutable' USING ERRCODE='23514';END IF;
 IF TG_TABLE_NAME='wholesale_creditcommitment' THEN
  SELECT * INTO o FROM {s}.wholesale_tradeorder WHERE id=NEW.order_id;
 ELSE
  SELECT * INTO c FROM {s}.wholesale_creditcommitment WHERE id=NEW.commitment_id;
  SELECT * INTO o FROM {s}.wholesale_tradeorder WHERE id=c.order_id;
 END IF;
 PERFORM {s}.trade_credit_writer(NEW.created_by_id,o.branch_id,o.customer_id);
 IF NEW.operation_key='00000000-0000-0000-0000-000000000000'::uuid OR NEW.payload_digest !~ '^[a-f0-9]{{64}}$'
 OR btrim(NEW.reason)='' OR NEW.reason ~ '[[:cntrl:]]' THEN RAISE EXCEPTION 'credit intent required' USING ERRCODE='23514';END IF;
 SELECT * INTO r FROM {s}.wholesale_tradeorderrevision WHERE order_id=o.id ORDER BY version DESC LIMIT 1;
 IF TG_TABLE_NAME='wholesale_creditcommitment' THEN
  IF NOT EXISTS(SELECT 1 FROM {s}.access_roleassignment WHERE user_id=NEW.created_by_id AND active AND role_id IN('owner','catalog_reader') AND branch_id IS NULL)
   THEN RAISE EXCEPTION 'current catalogue permission required for credit' USING ERRCODE='23514';END IF;
  IF r.id IS DISTINCT FROM NEW.revision_id THEN RAISE EXCEPTION 'latest credit draft required' USING ERRCODE='23514';END IF;
  expected={s}.trade_credit_payable(r.id);
  SELECT * INTO terms FROM {s}.wholesale_customerrevision WHERE customer_id=o.customer_id ORDER BY version DESC LIMIT 1;
  SELECT coalesce(sum(h.amount),0) INTO used FROM {s}.wholesale_creditcommitment h JOIN {s}.wholesale_tradeorder d ON d.id=h.order_id
    WHERE d.customer_id=o.customer_id AND NOT EXISTS(SELECT 1 FROM {s}.wholesale_creditrelease x WHERE x.commitment_id=h.id);
  IF NEW.customer_revision_id IS DISTINCT FROM terms.id OR NEW.amount IS DISTINCT FROM expected OR used+expected>terms.credit_limit
   THEN RAISE EXCEPTION 'company-wide commercial credit limit/source refused' USING ERRCODE='23514';END IF;
 ELSE
  IF c.id IS NULL OR r.id IS DISTINCT FROM c.revision_id THEN RAISE EXCEPTION 'unchanged reserved order required for release' USING ERRCODE='23514';END IF;
 END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.trade_credit_order_fence() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE c {s}.wholesale_creditcommitment%ROWTYPE;x {s}.wholesale_creditrelease%ROWTYPE;r {s}.wholesale_tradeorderrevision%ROWTYPE;
BEGIN
 SELECT * INTO c FROM {s}.wholesale_creditcommitment WHERE order_id=NEW.order_id;
 IF c.id IS NOT NULL THEN
  SELECT * INTO x FROM {s}.wholesale_creditrelease WHERE commitment_id=c.id;
  SELECT * INTO r FROM {s}.wholesale_tradeorderrevision WHERE id=c.revision_id;
  IF x.id IS NULL OR NEW.state<>'cancelled' OR NEW.version<>r.version+1 OR NEW.created_by_id<>x.created_by_id
   OR NEW.operation_key<>x.operation_key OR NEW.reason<>x.reason
  THEN RAISE EXCEPTION 'reserved order needs exact credit release cancellation' USING ERRCODE='23514';END IF;
 END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.trade_credit_complete() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE target uuid;actor uuid;event_action text;c {s}.wholesale_creditcommitment%ROWTYPE;r {s}.wholesale_tradeorderrevision%ROWTYPE;
BEGIN
 target=NEW.id;actor=NEW.created_by_id;
 IF TG_TABLE_NAME='wholesale_creditcommitment' THEN event_action='trade_credit.reserved';
 ELSE
  event_action='trade_credit.released';
  SELECT * INTO c FROM {s}.wholesale_creditcommitment WHERE id=NEW.commitment_id;
  SELECT * INTO r FROM {s}.wholesale_tradeorderrevision WHERE order_id=c.order_id ORDER BY version DESC LIMIT 1;
  IF r.state<>'cancelled' OR r.created_by_id<>actor OR r.operation_key<>NEW.operation_key OR r.reason<>NEW.reason
   THEN RAISE EXCEPTION 'credit release cancellation incomplete' USING ERRCODE='23514';END IF;
 END IF;
 IF (SELECT count(*) FROM {s}.access_auditevent e WHERE e.target_id=target::text AND e.actor_id=actor AND e.action=event_action)<>1
 THEN RAISE EXCEPTION 'commercial credit audit incomplete' USING ERRCODE='23514';END IF;
 RETURN NULL;
END $$;
'''

FUNCTIONS=('trade_credit_writer(uuid,uuid,uuid)','trade_credit_payable(uuid)','trade_credit_guard()','trade_credit_order_fence()','trade_credit_complete()')


def install(apps,editor):
    s=editor.quote_name(editor.connection.schema_name)
    editor.execute(SQL.format(s=s),params=None)
    for table,kind in (('wholesale_creditcommitment','commit'),('wholesale_creditrelease','release')):
        editor.execute(f'CREATE TRIGGER trade_credit_{kind}_guard BEFORE INSERT OR UPDATE OR DELETE ON {s}.{table} FOR EACH ROW EXECUTE FUNCTION {s}.trade_credit_guard()')
        editor.execute(f'CREATE TRIGGER trade_credit_{kind}_truncate BEFORE TRUNCATE ON {s}.{table} FOR EACH STATEMENT EXECUTE FUNCTION {s}.trade_credit_guard()')
        editor.execute(f'CREATE CONSTRAINT TRIGGER trade_credit_{kind}_complete AFTER INSERT ON {s}.{table} DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.trade_credit_complete()')
    editor.execute(f'CREATE TRIGGER trade_credit_order_fence BEFORE INSERT ON {s}.wholesale_tradeorderrevision FOR EACH ROW EXECUTE FUNCTION {s}.trade_credit_order_fence()')
    for function in FUNCTIONS:editor.execute(f'REVOKE ALL ON FUNCTION {s}.{function} FROM PUBLIC')


def uninstall(apps,editor):
    if apps.get_model('wholesale','CreditCommitment').objects.using(editor.connection.alias).exists():raise RuntimeError('Retained credit commitments forbid lossy downgrade')
    s=editor.quote_name(editor.connection.schema_name)
    editor.execute(f'DROP TRIGGER trade_credit_order_fence ON {s}.wholesale_tradeorderrevision')
    for table,kind in (('wholesale_creditcommitment','commit'),('wholesale_creditrelease','release')):
        for suffix in ('guard','truncate','complete'):editor.execute(f'DROP TRIGGER trade_credit_{kind}_{suffix} ON {s}.{table}')
    for function in reversed(FUNCTIONS):editor.execute(f'DROP FUNCTION {s}.{function}')
