"""Typed original-line returns; transaction provenance and exact completion."""
from importlib import import_module
from django.db import migrations


SQL = r'''
CREATE FUNCTION {s}.purchasing_return_net(target uuid) RETURNS numeric
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog AS $$
 SELECT coalesce(sum(total),0) FROM {s}.purchasing_purchasereturn r WHERE invoice_id=target
 AND reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.purchasing_purchasereturn c WHERE c.reverses_id=r.id)
$$;

CREATE FUNCTION {s}.purchasing_guard_return() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE p {s}.purchasing_purchaseinvoice%ROWTYPE;l {s}.purchasing_purchaseinvoiceline%ROWTYPE;
 o {s}.purchasing_purchasereturn%ROWTYPE;b {s}.inventory_stockbalance%ROWTYPE;
 pool {s}.inventory_costpool%ROWTYPE;pos {s}.inventory_stockposition%ROWTYPE;
 prior bigint;net numeric;tax numeric;accounts jsonb;account_row jsonb;account_value numeric;direction integer;owner boolean;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'purchase return immutable' USING ERRCODE='23514';END IF;
 PERFORM 1 FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'return access fence required' USING ERRCODE='23514';END IF;
 SELECT EXISTS(SELECT 1 FROM {s}.access_roleassignment WHERE user_id=NEW.created_by_id AND role_id='owner' AND branch_id IS NULL AND active) INTO owner;
 IF NOT EXISTS(SELECT 1 FROM public.directory_company WHERE schema_name=TG_TABLE_SCHEMA AND state='ready')
 OR NOT EXISTS(SELECT 1 FROM {s}.identity_user u JOIN {s}.access_branchaccess a ON a.user_id=u.id
   JOIN {s}.access_branch branch_scope ON branch_scope.id=a.branch_id WHERE u.id=NEW.created_by_id AND u.is_active AND a.active AND branch_scope.active AND branch_scope.id=NEW.branch_id)
 OR NOT(owner OR (NEW.reverses_id IS NULL
   AND EXISTS(SELECT 1 FROM {s}.access_roleassignment WHERE user_id=NEW.created_by_id AND role_id='accountant' AND branch_id IS NULL AND active)
   AND EXISTS(SELECT 1 FROM {s}.access_roleassignment WHERE user_id=NEW.created_by_id AND role_id='catalog_reader' AND branch_id IS NULL AND active)
   AND EXISTS(SELECT 1 FROM {s}.access_roleassignment WHERE user_id=NEW.created_by_id AND role_id IN('inventory_clerk','branch_manager') AND branch_id=NEW.branch_id AND active)))
 THEN RAISE EXCEPTION 'current return financial stock actor required' USING ERRCODE='23514';END IF;
 SELECT * INTO p FROM {s}.purchasing_purchaseinvoice WHERE id=NEW.invoice_id AND branch_id=NEW.branch_id AND reverses_id IS NULL;
 SELECT * INTO l FROM {s}.purchasing_purchaseinvoiceline WHERE id=NEW.original_line_id AND invoice_id=p.id;
 SELECT cp.* INTO pool FROM {s}.inventory_costpool cp JOIN {s}.inventory_costvalueevent e ON e.epoch_id=cp.epoch_id
 JOIN {s}.inventory_costepoch ep ON ep.id=e.epoch_id JOIN {s}.inventory_costopening op ON op.id=ep.opening_id
 WHERE e.purchase_id=p.id AND e.sealed AND cp.variant_id=l.variant_id AND ep.sealed
 AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costopening c WHERE c.reverses_id=op.id);
 SELECT * INTO b FROM {s}.inventory_stockbalance WHERE branch_id=NEW.branch_id AND variant_id=l.variant_id FOR UPDATE;
 IF l.position_id IS NOT NULL THEN SELECT * INTO pos FROM {s}.inventory_stockposition WHERE id=l.position_id FOR UPDATE;END IF;
 IF p.id IS NULL OR l.id IS NULL OR pool.id IS NULL OR b.id IS NULL OR NEW.quantity<1
 OR EXISTS(SELECT 1 FROM {s}.purchasing_purchaseinvoice WHERE reverses_id=p.id)
 OR NEW.entry_date<>(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Riyadh')::date OR p.invoice_date>NEW.entry_date
 OR NOT EXISTS(SELECT 1 FROM {s}.finance_accountingperiod WHERE id=NEW.period_id AND state='open' AND starts_on<=NEW.entry_date AND ends_on>=NEW.entry_date)
 OR b.on_hand<>pool.quantity OR b.reserved<>pool.reserved OR b.version<>pool.balance_version
 OR (l.position_id IS NOT NULL AND (pos.id IS NULL OR pos.branch_id<>NEW.branch_id OR pos.variant_id<>l.variant_id
  OR pos.lot_id IS DISTINCT FROM l.lot_id OR coalesce(pos.serial,'')<>l.serial))
 THEN RAISE EXCEPTION 'return original active receipt stock period required' USING ERRCODE='23514';END IF;
 IF btrim(NEW.reference)='' OR btrim(NEW.reason)='' OR NEW.operation_key='00000000-0000-0000-0000-000000000000'::uuid
 OR NEW.payload_digest !~ '^[0-9a-f]{{64}}$'
 OR NEW.normalized_reference IS DISTINCT FROM btrim(regexp_replace(upper(normalize(NEW.reference,NFKC)),'[[:space:]]+',' ','g'))
 THEN RAISE EXCEPTION 'return reference intent required' USING ERRCODE='23514';END IF;
 SELECT coalesce(sum(r.quantity),0) INTO prior FROM {s}.purchasing_purchasereturn r WHERE r.original_line_id=l.id
 AND r.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.purchasing_purchasereturn c WHERE c.reverses_id=r.id);
 direction=CASE WHEN NEW.reverses_id IS NULL THEN -1 ELSE 1 END;
 IF NEW.reverses_id IS NULL THEN
  IF prior+NEW.quantity>l.quantity OR NOT EXISTS(SELECT 1 FROM {s}.suppliers_supplier WHERE id=p.supplier_id AND data->'active'='true'::jsonb)
  THEN RAISE EXCEPTION 'return exceeds original unreturned quantity or inactive supplier' USING ERRCODE='23514';END IF;
  net=round(l.subtotal*(prior::numeric+NEW.quantity)/l.quantity,2)-round(l.subtotal*prior/l.quantity,2);
  tax=round(l.tax_amount*(prior::numeric+NEW.quantity)/l.quantity,2)-round(l.tax_amount*prior/l.quantity,2);
  IF NEW.subtotal<>net OR NEW.tax_amount<>tax OR NEW.total<>net+tax
   OR NEW.recoverable_vat<>(CASE WHEN l.vat_basis='recoverable' THEN tax ELSE 0 END)
   OR NEW.acquisition<>net+(CASE WHEN l.vat_basis='cost' THEN tax ELSE 0 END)
  THEN RAISE EXCEPTION 'return exact original cumulative amounts required' USING ERRCODE='23514';END IF;
 ELSE
  SELECT * INTO o FROM {s}.purchasing_purchasereturn WHERE id=NEW.reverses_id;
  IF o.id IS NULL OR o.reverses_id IS NOT NULL OR o.entry_date>NEW.entry_date
   OR EXISTS(SELECT 1 FROM {s}.purchasing_purchasereturn WHERE reverses_id=o.id)
   OR ROW(NEW.invoice_id,NEW.original_line_id,NEW.branch_id,NEW.quantity,NEW.subtotal,NEW.tax_amount,NEW.total,NEW.acquisition,NEW.recoverable_vat)
      IS DISTINCT FROM ROW(o.invoice_id,o.original_line_id,o.branch_id,o.quantity,o.subtotal,o.tax_amount,o.total,o.acquisition,o.recoverable_vat)
   OR EXISTS(SELECT 1 FROM {s}.purchasing_purchasereturn r WHERE r.original_line_id=l.id AND r.reverses_id IS NULL
      AND r.returned_quantity_before>o.returned_quantity_before AND NOT EXISTS(SELECT 1 FROM {s}.purchasing_purchasereturn c WHERE c.reverses_id=r.id))
  THEN RAISE EXCEPTION 'return exact latest saved correction required' USING ERRCODE='23514';END IF;
 END IF;
 IF b.on_hand+direction*NEW.quantity<b.reserved OR b.on_hand::numeric+direction*NEW.quantity>9223372036854775807
 OR (pos.id IS NOT NULL AND (pos.on_hand+direction*NEW.quantity<pos.reserved OR (pos.serial<>'' AND pos.on_hand+direction*NEW.quantity>1)))
 OR pool.value+direction*NEW.acquisition<0 OR pool.value+direction*NEW.acquisition>9999999999999999.99
 OR (pool.quantity+direction*NEW.quantity=0 AND pool.value+direction*NEW.acquisition<>0)
 THEN RAISE EXCEPTION 'return original quantity or acquisition unavailable' USING ERRCODE='23514';END IF;
 SELECT jsonb_agg(jsonb_build_object('position',jl.position,'account_id',jl.account_id::text,'snapshot',jl.account_snapshot) ORDER BY jl.position)
 INTO accounts FROM {s}.finance_journalline jl JOIN {s}.finance_journalentry j ON j.id=jl.entry_id WHERE j.purchase_id=p.id;
 IF NEW.total>0 THEN
  FOR account_row IN SELECT element.value FROM jsonb_array_elements(accounts) element LOOP
   account_value=CASE WHEN (account_row->>'position')::integer=jsonb_array_length(accounts) THEN NEW.total
    WHEN (account_row->>'position')::integer=1 THEN NEW.acquisition ELSE NEW.recoverable_vat END;
   IF account_value>0 THEN PERFORM {s}.purchasing_payment_account((account_row->>'account_id')::uuid);END IF;
  END LOOP;
 END IF;
 PERFORM {s}.inventory_assert_current_book(pool.epoch_id,NULL,NULL);
 NEW.snapshot=jsonb_build_object('stock',to_jsonb(b),'pool',to_jsonb(pool),'position',CASE WHEN pos.id IS NULL THEN NULL ELSE to_jsonb(pos) END,
   'variant',l.variant_snapshot,'accounts',coalesce(accounts,'[]'::jsonb));
 NEW.paid_before={s}.purchasing_payment_net(p.id);NEW.returned_before={s}.purchasing_return_net(p.id);
 NEW.returned_quantity_before=prior;NEW.transaction_id=pg_current_xact_id()::text;
 RETURN NEW;
END $$;
CREATE TRIGGER purchasing_return_gate BEFORE INSERT OR UPDATE OR DELETE ON {s}.purchasing_purchasereturn
 FOR EACH ROW EXECUTE FUNCTION {s}.purchasing_guard_return();

CREATE FUNCTION {s}.purchasing_return_stock(tab text,op text,oldj jsonb,newj jsonb) RETURNS boolean
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE r record;d integer;beforej jsonb;
BEGIN
 IF op<>'UPDATE' AND NOT(tab='inventory_stockmovement' AND op='INSERT') THEN RETURN false;END IF;
 FOR r IN SELECT pr.*,l.variant_id,l.position_id,l.variant_snapshot FROM {s}.purchasing_purchasereturn pr
 JOIN {s}.purchasing_purchaseinvoiceline l ON l.id=pr.original_line_id
 WHERE pr.transaction_id=pg_current_xact_id()::text AND pr.branch_id::text=newj->>'branch_id'
 AND l.variant_id::text=newj->>'variant_id'
 AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent e WHERE e.purchase_return_id=pr.id AND e.sealed)
 AND NOT EXISTS(SELECT 1 FROM {s}.inventory_stockmovement m WHERE m.purchase_return_id=pr.id)
 LOOP
  d=CASE WHEN r.reverses_id IS NULL THEN -1 ELSE 1 END;
  IF tab='inventory_stockmovement' THEN
   IF newj->>'purchase_return_id'=r.id::text AND newj->>'position_id' IS NOT DISTINCT FROM r.position_id::text
    AND (newj->>'delta')::bigint=d*r.quantity AND (newj->>'before')::bigint=(r.snapshot->'stock'->>'on_hand')::bigint
    AND newj->'variant_snapshot'=r.variant_snapshot
   THEN RETURN true;END IF;
  ELSIF tab IN('inventory_stockbalance','inventory_stockposition') THEN
   beforej=r.snapshot->CASE WHEN tab='inventory_stockbalance' THEN 'stock' ELSE 'position' END;
   IF beforej IS NOT NULL AND oldj=beforej AND (oldj-ARRAY['on_hand','version'])=(newj-ARRAY['on_hand','version'])
    AND (newj->>'on_hand')::bigint=(oldj->>'on_hand')::bigint+d*r.quantity
    AND (newj->>'version')::bigint=(oldj->>'version')::bigint+1
   THEN RETURN true;END IF;
  END IF;
 END LOOP;
 RETURN false;
END $$;

CREATE FUNCTION {s}.purchasing_return_value(tab text,op text,oldj jsonb,newj jsonb) RETURNS boolean
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE r {s}.purchasing_purchasereturn%ROWTYPE;e {s}.inventory_costvalueevent%ROWTYPE;
 source jsonb;original uuid;d integer;other text;
BEGIN
 IF coalesce(newj->>'purchase_return_id',oldj->>'purchase_return_id') IS NULL THEN RETURN false;END IF;
 IF op='UPDATE' AND tab='inventory_costvalueevent' AND pg_trigger_depth()>1
 AND oldj-'sealed'=newj-'sealed' AND NOT(oldj->>'sealed')::boolean AND (newj->>'sealed')::boolean THEN RETURN true;END IF;
 IF op<>'INSERT' THEN RAISE EXCEPTION 'return value immutable' USING ERRCODE='23514';END IF;
 SELECT * INTO r FROM {s}.purchasing_purchasereturn WHERE id=(newj->>'purchase_return_id')::uuid AND transaction_id=pg_current_xact_id()::text;
 IF r.id IS NULL THEN RAISE EXCEPTION 'current return source required' USING ERRCODE='23514';END IF;
 d=CASE WHEN r.reverses_id IS NULL THEN -1 ELSE 1 END;
 FOREACH other IN ARRAY ARRAY['purchase_id','source_id','source_line_id','empty_source_id','delivery_id','sale_return_id','reservation_event_id',
  'transfer_id','transfer_side','cost_count_id','order_event_id','order_hold_id','reservation_snapshot','delivery_snapshot','return_snapshot'] LOOP
  IF newj->>other IS NOT NULL THEN RAISE EXCEPTION 'mixed return value source denied' USING ERRCODE='23514';END IF;
 END LOOP;
 IF tab='inventory_costvalueevent' THEN
  IF (newj->>'sealed')::boolean OR newj->>'epoch_id'<>r.snapshot->'pool'->>'epoch_id'
   OR newj->>'created_by_id'<>r.created_by_id::text OR newj->>'operation_key'='00000000-0000-0000-0000-000000000000'
   THEN RAISE EXCEPTION 'return event mismatch' USING ERRCODE='23514';END IF;
  IF r.reverses_id IS NOT NULL THEN SELECT id INTO original FROM {s}.inventory_costvalueevent WHERE purchase_return_id=r.reverses_id;END IF;
 ELSE
  SELECT * INTO e FROM {s}.inventory_costvalueevent WHERE id=(newj->>'event_id')::uuid AND purchase_return_id=r.id AND NOT sealed;
  source=r.snapshot->'pool';
  IF e.id IS NULL OR newj->>'pool_id'<>source->>'id'
   OR (newj->>'before_quantity')::bigint<>(source->>'quantity')::bigint
   OR (newj->>'before_value')::numeric<>(source->>'value')::numeric
   OR (newj->>'before_version')::bigint<>(source->>'version')::bigint
   OR (newj->>'after_quantity')::bigint<>(source->>'quantity')::bigint+d*r.quantity
   OR (newj->>'after_value')::numeric<>(source->>'value')::numeric+d*r.acquisition
   OR (newj->>'after_version')::bigint<>(source->>'version')::bigint+1
  THEN RAISE EXCEPTION 'return exact saved value transition required' USING ERRCODE='23514';END IF;
  IF r.reverses_id IS NOT NULL THEN SELECT id INTO original FROM {s}.inventory_costvalueline WHERE purchase_return_id=r.reverses_id;END IF;
 END IF;
 IF newj->>'reverses_id' IS DISTINCT FROM original::text THEN RAISE EXCEPTION 'return exact value correction required' USING ERRCODE='23514';END IF;
 RETURN true;
END $$;

CREATE FUNCTION {s}.purchasing_assert_return_journal(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE j {s}.finance_journalentry%ROWTYPE;r {s}.purchasing_purchasereturn%ROWTYPE;original uuid;a jsonb;value numeric;d integer;posn integer=0;
BEGIN
 SELECT * INTO j FROM {s}.finance_journalentry WHERE id=target;
 SELECT * INTO r FROM {s}.purchasing_purchasereturn WHERE id=j.purchase_return_id;
 IF r.id IS NULL OR j.branch_id<>r.branch_id OR j.period_id<>r.period_id OR j.created_by_id<>r.created_by_id
 OR j.entry_date<>r.entry_date OR j.reference<>r.reference OR j.description<>r.reason OR j.total_debit<>r.total OR j.total_credit<>r.total
 OR (SELECT count(*) FROM {s}.finance_journalline WHERE entry_id=j.id)<>
   1+(CASE WHEN r.acquisition>0 THEN 1 ELSE 0 END)+(CASE WHEN r.recoverable_vat>0 THEN 1 ELSE 0 END)
 THEN RAISE EXCEPTION 'return exact journal source required' USING ERRCODE='23514';END IF;
 IF r.reverses_id IS NOT NULL THEN SELECT id INTO original FROM {s}.finance_journalentry WHERE purchase_return_id=r.reverses_id;END IF;
 IF j.reverses_id IS DISTINCT FROM original THEN RAISE EXCEPTION 'return saved journal correction required' USING ERRCODE='23514';END IF;
 FOR a IN SELECT element.value FROM jsonb_array_elements(r.snapshot->'accounts') element LOOP
  value=CASE WHEN (a->>'position')::integer=jsonb_array_length(r.snapshot->'accounts') THEN r.total
      WHEN (a->>'position')::integer=1 THEN r.acquisition ELSE r.recoverable_vat END;
  IF value=0 THEN CONTINUE;END IF;
  posn=posn+1;
  d=CASE WHEN ((a->>'position')::integer=jsonb_array_length(r.snapshot->'accounts'))=(r.reverses_id IS NULL) THEN 1 ELSE -1 END;
  IF NOT EXISTS(SELECT 1 FROM {s}.finance_journalline WHERE entry_id=j.id AND position=posn
   AND account_id=(a->>'account_id')::uuid AND account_snapshot=a->'snapshot'
   AND debit=CASE WHEN d=1 THEN value ELSE 0 END AND credit=CASE WHEN d=-1 THEN value ELSE 0 END)
  THEN RAISE EXCEPTION 'return exact saved account amount required' USING ERRCODE='23514';END IF;
 END LOOP;
 IF (SELECT count(*) FROM {s}.finance_journaloperation WHERE entry_id=j.id)<>1
 OR NOT EXISTS(SELECT 1 FROM {s}.finance_journaloperation WHERE entry_id=j.id AND created_by_id=r.created_by_id
  AND reason=r.reason AND payload_digest=r.payload_digest AND kind=CASE WHEN r.reverses_id IS NULL THEN 'purchase_return' ELSE 'purchase_return_rev' END)
 THEN RAISE EXCEPTION 'return journal operation required' USING ERRCODE='23514';END IF;
END $$;

CREATE FUNCTION {s}.purchasing_complete_return_value(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE e {s}.inventory_costvalueevent%ROWTYPE;r {s}.purchasing_purchasereturn%ROWTYPE;v {s}.inventory_costvalueline%ROWTYPE;
 b {s}.inventory_stockbalance%ROWTYPE;
BEGIN
 SELECT * INTO e FROM {s}.inventory_costvalueevent WHERE id=target;
 SELECT * INTO r FROM {s}.purchasing_purchasereturn WHERE id=e.purchase_return_id;
 SELECT * INTO v FROM {s}.inventory_costvalueline WHERE event_id=e.id AND purchase_return_id=r.id;
 IF r.transaction_id<>pg_current_xact_id()::text OR v.id IS NULL OR (SELECT count(*) FROM {s}.inventory_costvalueline WHERE event_id=e.id)<>1
 OR NOT EXISTS(SELECT 1 FROM {s}.inventory_costpool WHERE id=v.pool_id AND quantity=v.before_quantity AND value=v.before_value AND version=v.before_version)
 THEN RAISE EXCEPTION 'return value completion source required' USING ERRCODE='23514';END IF;
 SELECT * INTO b FROM {s}.inventory_stockbalance WHERE id=(r.snapshot->'stock'->>'id')::bigint;
 IF b.on_hand<>v.after_quantity OR b.reserved<>(r.snapshot->'stock'->>'reserved')::bigint
 OR b.version<>(r.snapshot->'stock'->>'version')::bigint+1 THEN RAISE EXCEPTION 'return stock completion mismatch' USING ERRCODE='23514';END IF;
 UPDATE {s}.inventory_costpool SET quantity=v.after_quantity,value=v.after_value,version=v.after_version,balance_version=b.version WHERE id=v.pool_id;
 UPDATE {s}.inventory_costvalueevent SET sealed=true WHERE id=e.id;
END $$;

CREATE FUNCTION {s}.purchasing_assert_return_source(target uuid,live boolean) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE r {s}.purchasing_purchasereturn%ROWTYPE;l {s}.purchasing_purchaseinvoiceline%ROWTYPE;
 m {s}.inventory_stockmovement%ROWTYPE;e {s}.inventory_costvalueevent%ROWTYPE;j uuid;d integer;pos jsonb;beforej jsonb;
BEGIN
 SELECT * INTO r FROM {s}.purchasing_purchasereturn WHERE id=target;
 SELECT * INTO l FROM {s}.purchasing_purchaseinvoiceline WHERE id=r.original_line_id;
 SELECT * INTO m FROM {s}.inventory_stockmovement WHERE purchase_return_id=r.id;
 SELECT * INTO e FROM {s}.inventory_costvalueevent WHERE purchase_return_id=r.id;
 d=CASE WHEN r.reverses_id IS NULL THEN -1 ELSE 1 END;
 IF m.id IS NULL OR e.id IS NULL OR NOT e.sealed OR m.branch_id<>r.branch_id OR m.variant_id<>l.variant_id
 OR m.position_id IS DISTINCT FROM l.position_id OR m.delta<>d*r.quantity OR m.before<>(r.snapshot->'stock'->>'on_hand')::bigint
 OR m.reserved_after<>(r.snapshot->'stock'->>'reserved')::bigint OR m.variant_snapshot<>l.variant_snapshot
 THEN RAISE EXCEPTION 'return complete typed stock and value required' USING ERRCODE='23514';END IF;
 IF live AND l.position_id IS NOT NULL THEN
  SELECT to_jsonb(p) INTO pos FROM {s}.inventory_stockposition p WHERE id=l.position_id;beforej=r.snapshot->'position';
  IF pos-ARRAY['on_hand','version'] IS DISTINCT FROM beforej-ARRAY['on_hand','version']
  OR (pos->>'on_hand')::bigint<>(beforej->>'on_hand')::bigint+d*r.quantity OR (pos->>'version')::bigint<>(beforej->>'version')::bigint+1
  THEN RAISE EXCEPTION 'return tracked quantity identity mismatch' USING ERRCODE='23514';END IF;
 END IF;
 SELECT id INTO j FROM {s}.finance_journalentry WHERE purchase_return_id=r.id;
 IF r.total=0 THEN
  IF j IS NOT NULL THEN RAISE EXCEPTION 'zero return has no journal' USING ERRCODE='23514';END IF;
 ELSE
  IF j IS NULL THEN RAISE EXCEPTION 'return journal missing' USING ERRCODE='23514';END IF;
  PERFORM {s}.purchasing_assert_return_journal(j);
 END IF;
 IF (SELECT count(*) FROM {s}.access_auditevent WHERE actor_id=r.created_by_id AND target_id=r.id::text
   AND action=CASE WHEN r.reverses_id IS NULL THEN 'purchase_return.posted' ELSE 'purchase_return.reversed' END)<>1
 THEN RAISE EXCEPTION 'return audit required' USING ERRCODE='23514';END IF;
 RETURN;
END $$;
CREATE FUNCTION {s}.purchasing_complete_return() RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN PERFORM {s}.purchasing_assert_return_source(NEW.id,true);RETURN NULL;END $$;
CREATE CONSTRAINT TRIGGER purchasing_return_complete AFTER INSERT ON {s}.purchasing_purchasereturn
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.purchasing_complete_return();
CREATE TRIGGER purchasing_return_truncate BEFORE TRUNCATE ON {s}.purchasing_purchasereturn
 FOR EACH STATEMENT EXECUTE FUNCTION {s}.purchasing_protect_source_truncate();
'''


def patches(s):
    begin = 'BEGIN\n'
    return {
        'inventory_fence_opening_stock()': [(begin, begin+f" IF {s}.purchasing_return_stock(TG_TABLE_NAME,TG_OP,CASE WHEN TG_OP='INSERT' THEN NULL ELSE to_jsonb(OLD) END,CASE WHEN TG_OP='DELETE' THEN NULL ELSE to_jsonb(NEW) END) THEN RETURN NEW;END IF;\n")],
        'inventory_guard_value_event()': [(begin, begin+f" IF {s}.purchasing_return_value(TG_TABLE_NAME,TG_OP,CASE WHEN TG_OP='INSERT' THEN NULL ELSE to_jsonb(OLD) END,CASE WHEN TG_OP='DELETE' THEN NULL ELSE to_jsonb(NEW) END) THEN RETURN NEW;END IF;\n")],
        'inventory_complete_value_event()': [(' IF ev.sealed THEN RETURN NULL; END IF;', ' IF ev.sealed THEN RETURN NULL; END IF;'+f'\n IF ev.purchase_return_id IS NOT NULL THEN PERFORM {s}.purchasing_complete_return_value(ev.id);RETURN NULL;END IF;\n')],
        'inventory_guard_cost_pool()': [(begin, begin+f'''
 IF TG_OP='UPDATE' AND pg_trigger_depth()>1 AND (to_jsonb(OLD)-ARRAY['quantity','value','version','balance_version'])=(to_jsonb(NEW)-ARRAY['quantity','value','version','balance_version'])
 AND EXISTS(SELECT 1 FROM {s}.purchasing_purchasereturn r JOIN {s}.inventory_costvalueevent e ON e.purchase_return_id=r.id
 JOIN {s}.inventory_costvalueline v ON v.event_id=e.id WHERE v.pool_id=OLD.id AND r.transaction_id=pg_current_xact_id()::text
 AND NOT e.sealed AND v.before_quantity=OLD.quantity AND v.before_value=OLD.value AND v.before_version=OLD.version
 AND v.after_quantity=NEW.quantity AND v.after_value=NEW.value AND v.after_version=NEW.version)
 THEN RETURN NEW;END IF;
''')],
        'inventory_assert_current_book(uuid,uuid,uuid)': [(' IF net<>amount THEN', f'''
 FOR ev IN SELECT * FROM {s}.inventory_costvalueevent WHERE epoch_id=ep.id AND purchase_return_id IS NOT NULL LOOP
  PERFORM {s}.purchasing_assert_return_source(ev.purchase_return_id,false);
  net=net+(SELECT sum(after_value-before_value) FROM {s}.inventory_costvalueline WHERE event_id=ev.id);
 END LOOP;
 IF net<>amount THEN''')],
        'finance_validate_journal()': [
            ('original.supplier_payment_id AS original_supplier_payment,', 'original.purchase_return_id AS original_purchase_return, original.supplier_payment_id AS original_supplier_payment,'),
            ('        IF NOT FOUND THEN CONTINUE; END IF;', '        IF NOT FOUND THEN CONTINUE; END IF;'+f'''
 IF item.purchase_return_id IS NOT NULL THEN PERFORM {s}.purchasing_assert_return_journal(item.id);CONTINUE;END IF;
 IF item.original_purchase_return IS NOT NULL THEN RAISE EXCEPTION 'saved purchase return correction required' USING ERRCODE='23514';END IF;
''')],
        'purchasing_guard_supplier_payment()': [(f'remaining=p.total-{s}.purchasing_payment_net(p.id);', f'remaining=greatest(p.total-{s}.purchasing_payment_net(p.id)-{s}.purchasing_return_net(p.id),0);')],
        'purchasing_complete_supplier_payment()': [
            ('IF remaining<>NEW.outstanding_before-direction*NEW.amount OR remaining<0 OR remaining>total',
             f'IF greatest(remaining-{s}.purchasing_return_net(NEW.invoice_id)+direction*NEW.amount,0)<>NEW.outstanding_before OR remaining<0 OR remaining>total')],
        'purchasing_require_unpaid_inverse()': [(begin, begin+f" IF EXISTS(SELECT 1 FROM {s}.purchasing_purchasereturn r WHERE r.invoice_id=NEW.reverses_id AND r.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.purchasing_purchasereturn c WHERE c.reverses_id=r.id)) THEN RAISE EXCEPTION 'correct effective returns before invoice correction' USING ERRCODE='23514';END IF;\n")],
    }


FUNCTIONS = (
    'purchasing_return_net(uuid)', 'purchasing_guard_return()', 'purchasing_return_stock(text,text,jsonb,jsonb)',
    'purchasing_return_value(text,text,jsonb,jsonb)', 'purchasing_assert_return_journal(uuid)',
    'purchasing_complete_return_value(uuid)', 'purchasing_assert_return_source(uuid,boolean)', 'purchasing_complete_return()',
)


def install(apps, editor):
    s = editor.quote_name(editor.connection.schema_name)
    if apps.get_model('purchasing', 'PurchaseReturn').objects.using(editor.connection.alias).exists():
        raise RuntimeError('Unproved return sources before atomic migration')
    import_module('purchasing.migrations.0008_purchase_returns').remove_gate(apps, editor)
    editor.execute(SQL.format(s=s), params=None)
    definition = import_module('inventory.migrations.0031_stockmovement_purchase_line_and_more').definition
    for signature, changes in patches(s).items():
        text = definition(editor, signature)
        for old, new in changes:
            if text.count(old) != 1:
                raise RuntimeError('Unexpected return prerequisite '+signature+' '+old[:70])
            text = text.replace(old, new, 1)
        editor.execute(text, params=None)
    for signature in FUNCTIONS:
        editor.execute(f'REVOKE ALL ON FUNCTION {s}.{signature} FROM PUBLIC')


def uninstall(apps, editor):
    if apps.get_model('purchasing', 'PurchaseReturn').objects.using(editor.connection.alias).exists():
        raise RuntimeError('Retained purchase returns forbid lossy downgrade')
    s = editor.quote_name(editor.connection.schema_name)
    definition = import_module('inventory.migrations.0031_stockmovement_purchase_line_and_more').definition
    for signature, changes in reversed(list(patches(s).items())):
        text = definition(editor, signature)
        for old, new in reversed(changes):
            if text.count(new) != 1:
                raise RuntimeError('Unexpected return reverse prerequisite '+signature)
            text = text.replace(new, old, 1)
        editor.execute(text, params=None)
    for trigger in ('purchasing_return_gate', 'purchasing_return_complete', 'purchasing_return_truncate'):
        editor.execute(f'DROP TRIGGER {trigger} ON {s}.purchasing_purchasereturn')
    for signature in reversed(FUNCTIONS):
        editor.execute(f'DROP FUNCTION {s}.{signature}')
    import_module('purchasing.migrations.0008_purchase_returns').pending_gate(apps, editor)


class Migration(migrations.Migration):
    dependencies = [('purchasing', '0008_purchase_returns'), ('finance', '0024_purchase_returns'), ('inventory', '0035_purchase_returns')]
    operations = [migrations.RunPython(install, uninstall)]
