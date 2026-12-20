"""Native commercial identity/terms guards for the initial atomic migration."""
SQL=r'''
CREATE FUNCTION {s}.trade_require_owner(actor uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 PERFORM 1 FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF NOT FOUND OR NOT EXISTS(SELECT 1 FROM public.directory_company WHERE schema_name={schema_literal} AND state='ready')
 OR NOT EXISTS(SELECT 1 FROM {s}.access_roleassignment r JOIN {s}.identity_user u ON u.id=r.user_id
 WHERE r.user_id=actor AND u.is_active AND r.active AND r.role_id='owner' AND r.branch_id IS NULL)
 THEN RAISE EXCEPTION 'current commercial customer owner required' USING ERRCODE='23514';END IF;
END $$;

CREATE FUNCTION {s}.trade_guard_master() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'commercial identity immutable' USING ERRCODE='23514';END IF;
 PERFORM {s}.trade_require_owner(NEW.created_by_id);
 IF NEW.code !~ '^[A-Z0-9][A-Z0-9_-]{{0,29}}$' THEN RAISE EXCEPTION 'canonical commercial code required' USING ERRCODE='23514';END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.trade_guard_revision() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE prior {s}.wholesale_customerrevision%ROWTYPE;master {s}.wholesale_tradecustomer%ROWTYPE;
 item text;limits integer[];names text[];keys text[];i integer;branch text;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'commercial revision immutable' USING ERRCODE='23514';END IF;
 PERFORM {s}.trade_require_owner(NEW.created_by_id);
 SELECT * INTO master FROM {s}.wholesale_tradecustomer WHERE id=NEW.customer_id;
 SELECT * INTO prior FROM {s}.wholesale_customerrevision WHERE customer_id=NEW.customer_id ORDER BY version DESC LIMIT 1;
 IF master.id IS NULL OR NEW.version<>coalesce(prior.version,0)+1 OR (prior.id IS NULL AND NEW.created_by_id<>master.created_by_id)
 OR NEW.operation_key='00000000-0000-0000-0000-000000000000'::uuid OR NEW.payload_digest !~ '^[0-9a-f]{{64}}$'
 OR btrim(NEW.reason)='' OR NEW.reason ~ '[[:cntrl:]]'
 THEN RAISE EXCEPTION 'commercial original version intent required' USING ERRCODE='23514';END IF;
 IF jsonb_typeof(NEW.data) IS DISTINCT FROM 'object' THEN RAISE EXCEPTION 'commercial data object required' USING ERRCODE='23514';END IF;
 SELECT array_agg(k ORDER BY k) INTO keys FROM jsonb_object_keys(NEW.data) k;
 IF keys IS DISTINCT FROM ARRAY['active','address','email','name','phone','tax_reference']
 OR jsonb_typeof(NEW.data->'active') IS DISTINCT FROM 'boolean'
 THEN RAISE EXCEPTION 'commercial fields only' USING ERRCODE='23514';END IF;
 names=ARRAY['name','phone','email','address','tax_reference'];limits=ARRAY[150,30,254,300,30];
 FOR i IN 1..5 LOOP
  item=NEW.data->>names[i];
  IF jsonb_typeof(NEW.data->names[i]) IS DISTINCT FROM 'string' OR length(item)>limits[i]
    OR btrim(item)<>item OR item ~ '[[:cntrl:]]' OR (i=1 AND item='')
  THEN RAISE EXCEPTION 'commercial text invalid' USING ERRCODE='23514';END IF;
 END LOOP;
 IF NEW.data->>'email'<>'' AND NEW.data->>'email' !~ '^[^[:space:]@]+@[^[:space:]@]+\.[^[:space:]@]+$'
 THEN RAISE EXCEPTION 'commercial email invalid' USING ERRCODE='23514';END IF;
 IF NEW.credit_limit::text IN('NaN','Infinity','-Infinity') OR NOT ((NEW.credit_enabled AND NEW.credit_limit>0 AND NEW.payment_days BETWEEN 1 AND 3650)
  OR (NOT NEW.credit_enabled AND NEW.credit_limit=0 AND NEW.payment_days=0))
 THEN RAISE EXCEPTION 'explicit commercial credit terms required' USING ERRCODE='23514';END IF;
 IF jsonb_typeof(NEW.branch_ids) IS DISTINCT FROM 'array' THEN RAISE EXCEPTION 'commercial branch list required' USING ERRCODE='23514';END IF;
 IF jsonb_array_length(NEW.branch_ids) NOT BETWEEN 1 AND 100
 OR (SELECT count(DISTINCT v) FROM jsonb_array_elements(NEW.branch_ids) v)<>jsonb_array_length(NEW.branch_ids)
 THEN RAISE EXCEPTION 'distinct commercial branches required' USING ERRCODE='23514';END IF;
 FOR branch IN SELECT jsonb_array_elements_text(NEW.branch_ids) LOOP
  IF branch<>(branch::uuid)::text OR NOT EXISTS(SELECT 1 FROM {s}.access_branch b JOIN {s}.access_branchaccess a ON a.branch_id=b.id
    WHERE b.id=branch::uuid AND b.active AND a.user_id=NEW.created_by_id AND a.active)
  THEN RAISE EXCEPTION 'current assigned commercial branch access required' USING ERRCODE='23514';END IF;
 END LOOP;
 IF prior.id IS NOT NULL THEN
  FOR branch IN SELECT jsonb_array_elements_text(prior.branch_ids) LOOP
   IF EXISTS(SELECT 1 FROM {s}.access_branch WHERE id=branch::uuid AND active)
   AND NOT EXISTS(SELECT 1 FROM {s}.access_branchaccess WHERE user_id=NEW.created_by_id AND branch_id=branch::uuid AND active)
   THEN RAISE EXCEPTION 'previous commercial branch access required' USING ERRCODE='23514';END IF;
  END LOOP;
 END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.trade_complete_customer() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE target uuid;r {s}.wholesale_customerrevision%ROWTYPE;latest integer;total bigint;
BEGIN
 IF TG_TABLE_NAME='wholesale_tradecustomer' THEN
  SELECT id INTO target FROM {s}.wholesale_customerrevision WHERE customer_id=NEW.id AND version=1;
 ELSE target=NEW.id;END IF;
 SELECT * INTO r FROM {s}.wholesale_customerrevision WHERE id=target;
 SELECT max(version),count(*) INTO latest,total FROM {s}.wholesale_customerrevision WHERE customer_id=r.customer_id;
 IF r.id IS NULL OR latest<>total OR (SELECT count(*) FROM {s}.access_auditevent WHERE target_id=r.id::text
   AND actor_id=r.created_by_id AND action=CASE WHEN r.version=1 THEN 'trade_customer.created' ELSE 'trade_customer.revised' END)<>1
 THEN RAISE EXCEPTION 'commercial revision and audit incomplete' USING ERRCODE='23514';END IF;
 RETURN NULL;
END $$;

CREATE TRIGGER trade_master_guard BEFORE INSERT OR UPDATE OR DELETE ON {s}.wholesale_tradecustomer
 FOR EACH ROW EXECUTE FUNCTION {s}.trade_guard_master();
CREATE TRIGGER trade_revision_guard BEFORE INSERT OR UPDATE OR DELETE ON {s}.wholesale_customerrevision
 FOR EACH ROW EXECUTE FUNCTION {s}.trade_guard_revision();
CREATE TRIGGER trade_master_truncate BEFORE TRUNCATE ON {s}.wholesale_tradecustomer
 FOR EACH STATEMENT EXECUTE FUNCTION {s}.trade_guard_master();
CREATE TRIGGER trade_revision_truncate BEFORE TRUNCATE ON {s}.wholesale_customerrevision
 FOR EACH STATEMENT EXECUTE FUNCTION {s}.trade_guard_revision();
CREATE CONSTRAINT TRIGGER trade_master_complete AFTER INSERT ON {s}.wholesale_tradecustomer
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.trade_complete_customer();
CREATE CONSTRAINT TRIGGER trade_revision_complete AFTER INSERT ON {s}.wholesale_customerrevision
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.trade_complete_customer();
'''

FUNCTIONS=('trade_require_owner(uuid)','trade_guard_master()','trade_guard_revision()','trade_complete_customer()')


def install(apps,editor):
    s=editor.quote_name(editor.connection.schema_name)
    schema_literal="'"+editor.connection.schema_name.replace("'","''")+"'"
    editor.execute(SQL.format(s=s,schema_literal=schema_literal),params=None)
    for signature in FUNCTIONS:editor.execute(f'REVOKE ALL ON FUNCTION {s}.{signature} FROM PUBLIC')


def uninstall(apps,editor):
    if apps.get_model('wholesale','TradeCustomer').objects.using(editor.connection.alias).exists():
        raise RuntimeError('Retained commercial customers forbid lossy downgrade')
    s=editor.quote_name(editor.connection.schema_name)
    for table,trigger in (('wholesale_tradecustomer','trade_master_guard'),('wholesale_tradecustomer','trade_master_truncate'),
        ('wholesale_tradecustomer','trade_master_complete'),('wholesale_customerrevision','trade_revision_guard'),
        ('wholesale_customerrevision','trade_revision_truncate'),('wholesale_customerrevision','trade_revision_complete')):
        editor.execute(f'DROP TRIGGER {trigger} ON {s}.{table}')
    for signature in reversed(FUNCTIONS):editor.execute(f'DROP FUNCTION {s}.{signature}')
