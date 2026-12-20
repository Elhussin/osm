SQL=r'''
CREATE FUNCTION {s}.trade_order_writer(actor uuid, branch uuid, customer uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 PERFORM 1 FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF NOT FOUND OR NOT EXISTS(SELECT 1 FROM public.directory_company WHERE schema_name={literal} AND state='ready')
 OR NOT EXISTS(SELECT 1 FROM {s}.identity_user WHERE id=actor AND is_active)
 OR NOT EXISTS(SELECT 1 FROM {s}.access_branch b JOIN {s}.access_branchaccess a ON a.branch_id=b.id
   WHERE b.id=branch AND b.active AND a.active AND a.user_id=actor)
 OR NOT EXISTS(SELECT 1 FROM {s}.access_roleassignment WHERE user_id=actor AND active AND
   ((role_id='owner' AND branch_id IS NULL) OR (role_id IN('cashier','branch_manager') AND branch_id=branch)))
 OR NOT EXISTS(SELECT 1 FROM {s}.wholesale_customerrevision WHERE id=(SELECT id FROM {s}.wholesale_customerrevision
   WHERE customer_id=customer ORDER BY version DESC LIMIT 1) AND branch_ids @> jsonb_build_array(branch::text))
 THEN RAISE EXCEPTION 'current commercial order branch writer required' USING ERRCODE='23514';END IF;
END $$;

CREATE FUNCTION {s}.trade_order_guard_master() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'commercial order identity immutable' USING ERRCODE='23514';END IF;
 PERFORM {s}.trade_order_writer(NEW.created_by_id,NEW.branch_id,NEW.customer_id);
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.trade_order_guard_revision() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE master {s}.wholesale_tradeorder%ROWTYPE;prior {s}.wholesale_tradeorderrevision%ROWTYPE;
 profile {s}.wholesale_customerrevision%ROWTYPE;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'commercial order revision immutable' USING ERRCODE='23514';END IF;
 SELECT * INTO master FROM {s}.wholesale_tradeorder WHERE id=NEW.order_id;
 PERFORM {s}.trade_order_writer(NEW.created_by_id,master.branch_id,master.customer_id);
 SELECT * INTO prior FROM {s}.wholesale_tradeorderrevision WHERE order_id=NEW.order_id ORDER BY version DESC LIMIT 1;
 SELECT * INTO profile FROM {s}.wholesale_customerrevision WHERE id=NEW.customer_revision_id;
 IF master.id IS NULL OR profile.customer_id IS DISTINCT FROM master.customer_id
 OR NEW.version<>coalesce(prior.version,0)+1 OR (prior.id IS NULL AND (NEW.state<>'draft' OR master.created_by_id<>NEW.created_by_id))
 OR prior.state='cancelled' OR NEW.operation_key='00000000-0000-0000-0000-000000000000'::uuid
 OR NEW.payload_digest !~ '^[a-f0-9]{{64}}$' OR btrim(NEW.reason)='' OR NEW.reason ~ '[[:cntrl:]]'
 OR NEW.payable::text IN('NaN','Infinity','-Infinity') OR jsonb_typeof(NEW.snapshot) IS DISTINCT FROM 'object'
 OR (NEW.snapshot->'totals'->>'payable')::numeric IS DISTINCT FROM NEW.payable
 THEN RAISE EXCEPTION 'commercial draft source/version invalid' USING ERRCODE='23514';END IF;
 IF NEW.state='draft' THEN
  IF profile.id IS DISTINCT FROM (SELECT id FROM {s}.wholesale_customerrevision WHERE customer_id=master.customer_id ORDER BY version DESC LIMIT 1)
  OR profile.data->'active' IS DISTINCT FROM 'true'::jsonb
  OR NEW.snapshot->>'as_of' IS DISTINCT FROM (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Riyadh')::date::text
  OR NOT EXISTS(SELECT 1 FROM {s}.access_roleassignment WHERE user_id=NEW.created_by_id AND active AND role_id IN('owner','catalog_reader') AND branch_id IS NULL)
  THEN RAISE EXCEPTION 'current commercial draft terms and catalogue required' USING ERRCODE='23514';END IF;
 ELSE
  IF prior.id IS NULL OR NEW.snapshot IS DISTINCT FROM prior.snapshot OR NEW.payable IS DISTINCT FROM prior.payable
   OR NEW.customer_revision_id IS DISTINCT FROM prior.customer_revision_id OR NEW.fiscal_profile_id IS DISTINCT FROM prior.fiscal_profile_id
  THEN RAISE EXCEPTION 'cancel preserves commercial draft source' USING ERRCODE='23514';END IF;
 END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.trade_order_complete() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE target uuid;r {s}.wholesale_tradeorderrevision%ROWTYPE;latest integer;total bigint;
BEGIN
 IF TG_TABLE_NAME='wholesale_tradeorder' THEN
  SELECT id INTO target FROM {s}.wholesale_tradeorderrevision WHERE order_id=NEW.id AND version=1;
 ELSE target=NEW.id;END IF;
 SELECT * INTO r FROM {s}.wholesale_tradeorderrevision WHERE id=target;
 SELECT max(version),count(*) INTO latest,total FROM {s}.wholesale_tradeorderrevision WHERE order_id=r.order_id;
 IF r.id IS NULL OR latest<>total OR (SELECT count(*) FROM {s}.access_auditevent WHERE target_id=r.id::text AND actor_id=r.created_by_id
  AND action=CASE WHEN r.state='draft' THEN 'trade_order.saved' ELSE 'trade_order.cancelled' END)<>1
 THEN RAISE EXCEPTION 'commercial draft and audit incomplete' USING ERRCODE='23514';END IF;
 RETURN NULL;
END $$;
'''

FUNCTIONS=('trade_order_writer(uuid,uuid,uuid)','trade_order_guard_master()','trade_order_guard_revision()','trade_order_complete()')


def install(apps,editor):
    s=editor.quote_name(editor.connection.schema_name)
    literal="'"+editor.connection.schema_name.replace("'","''")+"'"
    editor.execute(SQL.format(s=s,literal=literal),params=None)
    for table,kind in (('wholesale_tradeorder','master'),('wholesale_tradeorderrevision','revision')):
        editor.execute(f'CREATE TRIGGER trade_order_{kind}_guard BEFORE INSERT OR UPDATE OR DELETE ON {s}.{table} FOR EACH ROW EXECUTE FUNCTION {s}.trade_order_guard_{kind}()')
        editor.execute(f'CREATE TRIGGER trade_order_{kind}_truncate BEFORE TRUNCATE ON {s}.{table} FOR EACH STATEMENT EXECUTE FUNCTION {s}.trade_order_guard_{kind}()')
        editor.execute(f'CREATE CONSTRAINT TRIGGER trade_order_{kind}_complete AFTER INSERT ON {s}.{table} DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.trade_order_complete()')
    for function in FUNCTIONS:editor.execute(f'REVOKE ALL ON FUNCTION {s}.{function} FROM PUBLIC')


def uninstall(apps,editor):
    if apps.get_model('wholesale','TradeOrder').objects.using(editor.connection.alias).exists():raise RuntimeError('Retained commercial orders forbid lossy downgrade')
    s=editor.quote_name(editor.connection.schema_name)
    for table,kind in (('wholesale_tradeorder','master'),('wholesale_tradeorderrevision','revision')):
        for suffix in ('guard','truncate','complete'):editor.execute(f'DROP TRIGGER trade_order_{kind}_{suffix} ON {s}.{table}')
    for function in reversed(FUNCTIONS):editor.execute(f'DROP FUNCTION {s}.{function}')
