SQL=r'''
-- Visible in-progress xmin belongs to this transaction, including released savepoints.
-- Resolve 32-bit xmin to the nearest xid8 epoch; parent-xid equality rejects subtransactions.
CREATE FUNCTION {s}.trade_delivery_current_xid(source_tx bigint) RETURNS boolean
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog AS $$
 SELECT coalesce(pg_xact_status((tx-mod(tx,4294967296)+source_tx+
  CASE WHEN source_tx-mod(tx,4294967296)>2147483648 THEN -4294967296
       WHEN source_tx-mod(tx,4294967296)<-2147483648 THEN 4294967296 ELSE 0 END)::text::xid8)='in progress',false)
 FROM (SELECT pg_current_xact_id()::text::numeric tx) current_transaction
$$;

CREATE FUNCTION {s}.trade_delivery_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE i {s}.wholesale_tradeinvoice%ROWTYPE;c {s}.wholesale_creditcommitment%ROWTYPE;
 src jsonb;line jsonb;old {s}.wholesale_tradedelivery%ROWTYPE;used bigint;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'commercial delivery immutable' USING ERRCODE='23514';END IF;
 PERFORM 1 FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 SELECT * INTO i FROM {s}.wholesale_tradeinvoice WHERE id=NEW.invoice_id AND reverses_id IS NULL;
 SELECT * INTO c FROM {s}.wholesale_creditcommitment WHERE id=i.commitment_id;
 SELECT snapshot INTO src FROM {s}.wholesale_tradeorderrevision WHERE id=c.revision_id;
 IF i.id IS NULL OR i.branch_id<>NEW.branch_id OR EXISTS(SELECT 1 FROM {s}.wholesale_tradeinvoice WHERE reverses_id=i.id)
 OR NOT EXISTS(SELECT 1 FROM public.directory_company WHERE schema_name=TG_TABLE_SCHEMA AND state='ready')
 OR NOT EXISTS(SELECT 1 FROM {s}.identity_user u JOIN {s}.access_branchaccess a ON a.user_id=u.id JOIN {s}.access_branch b ON b.id=a.branch_id
  WHERE u.id=NEW.created_by_id AND u.is_active AND a.active AND b.active AND b.id=NEW.branch_id)
 OR NOT EXISTS(SELECT 1 FROM {s}.access_roleassignment WHERE user_id=NEW.created_by_id AND active AND role_id IN('owner','accountant') AND branch_id IS NULL)
 OR NOT EXISTS(SELECT 1 FROM {s}.wholesale_customerrevision cr JOIN {s}.wholesale_tradeorder o ON o.customer_id=cr.customer_id
  WHERE o.id=c.order_id AND cr.id=(SELECT id FROM {s}.wholesale_customerrevision WHERE customer_id=cr.customer_id ORDER BY version DESC LIMIT 1)
  AND cr.branch_ids @> jsonb_build_array(NEW.branch_id::text))
 THEN RAISE EXCEPTION 'current commercial delivery scope required' USING ERRCODE='23514';END IF;
 IF NOT EXISTS(SELECT 1 FROM {s}.access_roleassignment WHERE user_id=NEW.created_by_id AND active AND role_id='owner' AND branch_id IS NULL) THEN
  IF NEW.reverses_id IS NOT NULL
   OR NOT EXISTS(SELECT 1 FROM {s}.access_roleassignment WHERE user_id=NEW.created_by_id AND active AND role_id='catalog_reader' AND branch_id IS NULL)
   OR NOT EXISTS(SELECT 1 FROM {s}.access_roleassignment WHERE user_id=NEW.created_by_id AND active AND role_id IN('inventory_clerk','branch_manager') AND branch_id=NEW.branch_id)
  THEN RAISE EXCEPTION 'commercial stock and financial grants required' USING ERRCODE='23514';END IF;
 END IF;
 line=src->'inputs'->(NEW.line_position-1);
 IF NEW.line_position<1 OR NEW.line_position>jsonb_array_length(src->'inputs') OR line IS NULL
  OR NEW.variant_id::text IS DISTINCT FROM src->'sources'->(NEW.line_position-1)->'catalog'->>'variant_id'
  OR NEW.snapshot->>'sku' IS DISTINCT FROM line->>'sku'
  OR NEW.snapshot->>'unit' IS DISTINCT FROM src->'sources'->(NEW.line_position-1)->'catalog'->>'unit'
  OR NEW.quantity<1 OR NEW.quantity>1000000 OR NEW.total_cost<0 OR NEW.total_cost::text IN('NaN','Infinity','-Infinity')
  OR NEW.delivered_on<>(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Riyadh')::date OR NEW.delivered_on<i.issued_on
  OR NEW.operation_key='00000000-0000-0000-0000-000000000000'::uuid OR NEW.payload_digest !~ '^[a-f0-9]{{64}}$'
  OR btrim(NEW.reason)='' OR NEW.reason ~ '[[:cntrl:]]'
 THEN RAISE EXCEPTION 'commercial delivery source/quantity/intent invalid' USING ERRCODE='23514';END IF;
 IF NEW.reverses_id IS NULL THEN
  SELECT coalesce(sum(d.quantity),0) INTO used FROM {s}.wholesale_tradedelivery d WHERE invoice_id=NEW.invoice_id AND line_position=NEW.line_position
   AND reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.wholesale_tradedelivery x WHERE x.reverses_id=d.id);
  IF used+NEW.quantity>(line->>'quantity')::bigint THEN RAISE EXCEPTION 'commercial delivery exceeds invoice line' USING ERRCODE='23514';END IF;
 ELSE
  SELECT * INTO old FROM {s}.wholesale_tradedelivery WHERE id=NEW.reverses_id;
  IF old.id IS NULL OR old.reverses_id IS NOT NULL OR NEW.delivered_on<old.delivered_on
   OR ROW(NEW.invoice_id,NEW.branch_id,NEW.line_position,NEW.variant_id,NEW.position_id,NEW.quantity,NEW.total_cost,NEW.snapshot)
    IS DISTINCT FROM ROW(old.invoice_id,old.branch_id,old.line_position,old.variant_id,old.position_id,old.quantity,old.total_cost,old.snapshot)
  THEN RAISE EXCEPTION 'saved commercial delivery inverse required' USING ERRCODE='23514';END IF;
 END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.trade_assert_delivery(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE d {s}.wholesale_tradedelivery%ROWTYPE;r record;e record;sr {s}.inventory_stockreservation%ROWTYPE;old record;current_tx bigint;
BEGIN
 SELECT * INTO d FROM {s}.wholesale_tradedelivery WHERE id=target;
 SELECT x.*,x.xmin::text::bigint AS source_tx INTO r FROM {s}.inventory_reservationevent x WHERE id=d.stock_event_id;
 SELECT x.*,x.xmin::text::bigint AS source_tx INTO e FROM {s}.inventory_costvalueevent x WHERE reservation_event_id=d.stock_event_id;
 SELECT * INTO sr FROM {s}.inventory_stockreservation WHERE id=r.reservation_id;
 current_tx=mod(pg_current_xact_id()::text::numeric,4294967296)::bigint;
 IF d.id IS NULL OR r.id IS NULL OR e.id IS NULL OR NOT e.sealed OR e.order_hold_id IS NOT NULL
  OR NOT {s}.trade_delivery_current_xid(e.source_tx) OR NOT {s}.trade_delivery_current_xid(r.source_tx) OR r.created_by_id<>d.created_by_id OR e.created_by_id<>d.created_by_id
  OR r.quantity<>d.quantity OR r.reason IS DISTINCT FROM d.reason OR e.reservation_snapshot->>'reason' IS DISTINCT FROM d.reason
  OR sr.branch_id<>d.branch_id OR sr.variant_id<>d.variant_id OR sr.position_id IS DISTINCT FROM d.position_id
  OR sr.variant_snapshot IS DISTINCT FROM d.snapshot OR (e.reservation_snapshot->>'total_cost')::numeric IS DISTINCT FROM d.total_cost
  OR e.reservation_snapshot->>'day' IS DISTINCT FROM d.delivered_on::text
  OR r.kind<>(CASE WHEN d.reverses_id IS NULL THEN 'issue' ELSE 'reverse_issue' END)
  OR (SELECT count(*) FROM {s}.access_auditevent WHERE target_id=d.id::text AND actor_id=d.created_by_id
    AND action=CASE WHEN d.reverses_id IS NULL THEN 'trade_delivery.recorded' ELSE 'trade_delivery.reversed' END)<>1
 THEN RAISE EXCEPTION 'current complete commercial stock/cost/audit required' USING ERRCODE='23514';END IF;
 IF d.reverses_id IS NOT NULL THEN
  SELECT x.stock_event_id,ce.id AS cost_id INTO old FROM {s}.wholesale_tradedelivery x JOIN {s}.inventory_costvalueevent ce ON ce.reservation_event_id=x.stock_event_id WHERE x.id=d.reverses_id;
  IF r.reverses_id IS DISTINCT FROM old.stock_event_id OR e.reverses_id IS DISTINCT FROM old.cost_id
  THEN RAISE EXCEPTION 'original commercial stock/cost inverse required' USING ERRCODE='23514';END IF;
 END IF;
 PERFORM {s}.inventory_assert_issue_history(e.id);
END $$;

CREATE FUNCTION {s}.trade_delivery_complete() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN PERFORM {s}.trade_assert_delivery(NEW.id);RETURN NULL;END $$;

CREATE FUNCTION {s}.trade_delivery_invoice_fence() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 PERFORM 1 FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF NEW.reverses_id IS NOT NULL AND EXISTS(SELECT 1 FROM {s}.wholesale_tradedelivery d WHERE invoice_id=NEW.reverses_id AND reverses_id IS NULL
  AND NOT EXISTS(SELECT 1 FROM {s}.wholesale_tradedelivery x WHERE x.reverses_id=d.id))
 THEN RAISE EXCEPTION 'correct commercial deliveries before invoice inverse' USING ERRCODE='23514';END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.trade_delivery_cost_inverse() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE original uuid;correction uuid;
BEGIN
 IF NEW.reverses_id IS NULL THEN RETURN NULL;END IF;
 SELECT d.id INTO original FROM {s}.wholesale_tradedelivery d JOIN {s}.inventory_costvalueevent e ON e.reservation_event_id=d.stock_event_id
  WHERE e.id=NEW.reverses_id AND d.reverses_id IS NULL;
 IF original IS NOT NULL THEN
  SELECT id INTO correction FROM {s}.wholesale_tradedelivery WHERE reverses_id=original AND stock_event_id=NEW.reservation_event_id;
  IF correction IS NULL THEN RAISE EXCEPTION 'typed commercial delivery inverse required' USING ERRCODE='23514';END IF;
  PERFORM {s}.trade_assert_delivery(correction);
 END IF;
 RETURN NULL;
END $$;
'''

FUNCTIONS=('trade_delivery_current_xid(bigint)','trade_delivery_guard()','trade_assert_delivery(uuid)','trade_delivery_complete()','trade_delivery_invoice_fence()','trade_delivery_cost_inverse()')


def install(apps,editor):
    s=editor.quote_name(editor.connection.schema_name);editor.execute(SQL.format(s=s),params=None)
    editor.execute(f'CREATE TRIGGER trade_delivery_guard BEFORE INSERT OR UPDATE OR DELETE ON {s}.wholesale_tradedelivery FOR EACH ROW EXECUTE FUNCTION {s}.trade_delivery_guard()')
    editor.execute(f'CREATE TRIGGER trade_delivery_truncate BEFORE TRUNCATE ON {s}.wholesale_tradedelivery FOR EACH STATEMENT EXECUTE FUNCTION {s}.trade_delivery_guard()')
    editor.execute(f'CREATE CONSTRAINT TRIGGER trade_delivery_complete AFTER INSERT ON {s}.wholesale_tradedelivery DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.trade_delivery_complete()')
    editor.execute(f'CREATE TRIGGER trade_delivery_invoice_fence BEFORE INSERT ON {s}.wholesale_tradeinvoice FOR EACH ROW EXECUTE FUNCTION {s}.trade_delivery_invoice_fence()')
    editor.execute(f'CREATE CONSTRAINT TRIGGER trade_delivery_cost_inverse AFTER INSERT ON {s}.inventory_costvalueevent DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.trade_delivery_cost_inverse()')
    for fn in FUNCTIONS:editor.execute(f'REVOKE ALL ON FUNCTION {s}.{fn} FROM PUBLIC')


def uninstall(apps,editor):
    if apps.get_model('wholesale','TradeDelivery').objects.using(editor.connection.alias).exists():raise RuntimeError('Retained commercial deliveries forbid source loss')
    s=editor.quote_name(editor.connection.schema_name)
    for table,names in (('wholesale_tradedelivery',('trade_delivery_guard','trade_delivery_truncate','trade_delivery_complete')),('wholesale_tradeinvoice',('trade_delivery_invoice_fence',)),('inventory_costvalueevent',('trade_delivery_cost_inverse',))):
        for name in names:editor.execute(f'DROP TRIGGER {name} ON {s}.{table}')
    for fn in reversed(FUNCTIONS):editor.execute(f'DROP FUNCTION {s}.{fn}')
