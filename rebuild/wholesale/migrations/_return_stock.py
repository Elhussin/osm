"""Reuse the established typed stock/value transition protocol, with a distinct source."""
from importlib import import_module


def stock_sql():
    original=import_module('purchasing.migrations.0009_atomic_purchase_returns').SQL
    text=original[original.index('CREATE FUNCTION {s}.purchasing_return_stock'):original.index('CREATE FUNCTION {s}.purchasing_assert_return_journal')]
    text+=original[original.index('CREATE FUNCTION {s}.purchasing_complete_return_value'):original.index('CREATE FUNCTION {s}.purchasing_assert_return_source')]
    for old,new in [('purchasing_purchasereturn','wholesale_tradereturn'),('purchasing_purchaseinvoiceline','wholesale_tradedelivery'),('purchasing_return_stock','trade_return_stock'),('purchasing_return_value','trade_return_value'),('purchasing_complete_return_value','trade_complete_return_value'),('purchase_return_id','trade_return_id'),('r.original_line_id','r.delivery_id'),('pr.original_line_id','pr.delivery_id'),('l.variant_snapshot','l.snapshot AS variant_snapshot'),('r.acquisition','r.cost'),('THEN -1 ELSE 1 END','THEN 1 ELSE -1 END')]:
        text=text.replace(old,new)
    text=text.replace("ARRAY['purchase_id'","ARRAY['purchase_return_id','purchase_id'")
    return text


SQL=r'''
CREATE FUNCTION {s}.trade_assert_return_journal(target uuid) RETURNS void LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE j {s}.finance_journalentry%ROWTYPE;r {s}.wholesale_tradereturn%ROWTYPE;old uuid;amount numeric;row jsonb;p integer=0;
BEGIN
 SELECT * INTO j FROM {s}.finance_journalentry WHERE id=target;SELECT * INTO r FROM {s}.wholesale_tradereturn WHERE id=j.trade_return_id;
 SELECT coalesce(sum((x->>'debit')::numeric),0) INTO amount FROM jsonb_array_elements(r.snapshot->'journal') x;
 IF r.id IS NULL OR amount<=0 OR j.branch_id<>r.branch_id OR j.period_id<>r.period_id OR j.entry_date<>r.entry_date OR j.created_by_id<>r.created_by_id
 OR j.reference<>r.id::text OR j.description<>r.reason OR j.total_debit<>amount OR j.total_credit<>amount
 OR (SELECT count(*) FROM {s}.finance_journalline WHERE entry_id=j.id)<>jsonb_array_length(r.snapshot->'journal') THEN RAISE EXCEPTION 'exact commercial return journal required' USING ERRCODE='23514';END IF;
 FOR row IN SELECT x FROM jsonb_array_elements(r.snapshot->'journal') x LOOP
  p=p+1;
  IF NOT EXISTS(SELECT 1 FROM {s}.finance_journalline l WHERE entry_id=j.id AND position=p AND account_id=(row->>'account_id')::uuid
   AND account_snapshot=row->'account_snapshot' AND debit=(row->>'debit')::numeric AND credit=(row->>'credit')::numeric AND description='')
  THEN RAISE EXCEPTION 'commercial return exact account row mismatch' USING ERRCODE='23514';END IF;
 END LOOP;
 IF r.reverses_id IS NOT NULL THEN SELECT id INTO old FROM {s}.finance_journalentry WHERE trade_return_id=r.reverses_id;END IF;
 IF j.reverses_id IS DISTINCT FROM old OR (SELECT count(*) FROM {s}.finance_journaloperation WHERE entry_id=j.id)<>1
 OR NOT EXISTS(SELECT 1 FROM {s}.finance_journaloperation WHERE entry_id=j.id AND kind=CASE WHEN r.reverses_id IS NULL THEN 'trade_return' ELSE 'trade_return_rev' END
   AND created_by_id=r.created_by_id AND reason=r.reason AND payload_digest=r.payload_digest AND draft_id IS NULL AND draft_version IS NULL)
 THEN RAISE EXCEPTION 'commercial return saved inverse operation required' USING ERRCODE='23514';END IF;
END $$;

CREATE FUNCTION {s}.trade_assert_return_source(target uuid,live boolean) RETURNS void LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE r {s}.wholesale_tradereturn%ROWTYPE;d {s}.wholesale_tradedelivery%ROWTYPE;m {s}.inventory_stockmovement%ROWTYPE;e {s}.inventory_costvalueevent%ROWTYPE;
 v {s}.inventory_costvalueline%ROWTYPE;j uuid;sgn integer;pos jsonb;
BEGIN
 SELECT * INTO r FROM {s}.wholesale_tradereturn WHERE id=target;SELECT * INTO d FROM {s}.wholesale_tradedelivery WHERE id=r.delivery_id;
 SELECT * INTO m FROM {s}.inventory_stockmovement WHERE trade_return_id=r.id;SELECT * INTO e FROM {s}.inventory_costvalueevent WHERE trade_return_id=r.id;
 SELECT * INTO v FROM {s}.inventory_costvalueline WHERE trade_return_id=r.id;sgn=CASE WHEN r.reverses_id IS NULL THEN 1 ELSE -1 END;
 IF r.id IS NULL OR m.id IS NULL OR e.id IS NULL OR v.id IS NULL OR NOT e.sealed OR v.event_id<>e.id
 OR (SELECT count(*) FROM {s}.inventory_costvalueline WHERE event_id=e.id)<>1 OR m.branch_id<>r.branch_id OR m.variant_id<>d.variant_id
 OR m.position_id IS DISTINCT FROM d.position_id OR m.delta<>sgn*r.quantity OR m.before<>(r.snapshot->'stock'->>'on_hand')::bigint
 OR m.reserved_after<>(r.snapshot->'stock'->>'reserved')::bigint OR m.variant_snapshot<>d.snapshot
 OR v.before_quantity<>(r.snapshot->'pool'->>'quantity')::bigint OR v.before_value<>(r.snapshot->'pool'->>'value')::numeric
 OR v.after_quantity<>v.before_quantity+sgn*r.quantity OR v.after_value<>v.before_value+sgn*r.cost
 OR v.before_version<>(r.snapshot->'pool'->>'version')::bigint OR v.after_version<>v.before_version+1
 THEN RAISE EXCEPTION 'complete commercial return stock and cost required' USING ERRCODE='23514';END IF;
 IF live AND d.position_id IS NOT NULL THEN
  SELECT to_jsonb(p) INTO pos FROM {s}.inventory_stockposition p WHERE id=d.position_id;
  IF pos-ARRAY['on_hand','version'] IS DISTINCT FROM (r.snapshot->'position')-ARRAY['on_hand','version']
  OR (pos->>'on_hand')::bigint<>(r.snapshot->'position'->>'on_hand')::bigint+sgn*r.quantity
  OR (pos->>'version')::bigint<>(r.snapshot->'position'->>'version')::bigint+1 THEN RAISE EXCEPTION 'return original tracking mismatch' USING ERRCODE='23514';END IF;
 END IF;
 SELECT id INTO j FROM {s}.finance_journalentry WHERE trade_return_id=r.id;
 IF jsonb_array_length(r.snapshot->'journal')=0 THEN
  IF j IS NOT NULL THEN RAISE EXCEPTION 'zero return has no journal' USING ERRCODE='23514';END IF;
 ELSE
  IF j IS NULL THEN RAISE EXCEPTION 'commercial return journal missing' USING ERRCODE='23514';END IF;
  PERFORM {s}.trade_assert_return_journal(j);
 END IF;
 IF (SELECT count(*) FROM {s}.access_auditevent WHERE target_id=r.id::text AND actor_id=r.created_by_id AND action=CASE WHEN r.reverses_id IS NULL THEN 'trade_return.recorded' ELSE 'trade_return.reversed' END)<>1
 THEN RAISE EXCEPTION 'commercial return audit required' USING ERRCODE='23514';END IF;
END $$;

CREATE FUNCTION {s}.trade_return_complete() RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN PERFORM {s}.trade_assert_return_source(NEW.id,true);RETURN NULL;END $$;

CREATE FUNCTION {s}.trade_return_consumption() RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 PERFORM 1 FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF NEW.reverses_id IS NOT NULL AND EXISTS(SELECT 1 FROM {s}.wholesale_tradereturn r WHERE
 (CASE WHEN TG_TABLE_NAME='wholesale_tradedelivery' THEN r.delivery_id ELSE r.invoice_id END)=NEW.reverses_id AND r.reverses_id IS NULL
 AND NOT EXISTS(SELECT 1 FROM {s}.wholesale_tradereturn x WHERE x.reverses_id=r.id))
 THEN RAISE EXCEPTION 'correct active commercial returns first' USING ERRCODE='23514';END IF;RETURN NEW;
END $$;
'''


def patches(s):
    base=import_module('purchasing.migrations.0009_atomic_purchase_returns').patches(s)
    selected={k:v for k,v in base.items() if k in ('inventory_fence_opening_stock()','inventory_guard_value_event()','inventory_complete_value_event()','inventory_guard_cost_pool()','inventory_assert_current_book(uuid,uuid,uuid)','finance_validate_journal()')}
    result={}
    for fn,changes in selected.items():
        converted=[]
        for old,new in changes:
            for a,b in [('purchasing_return_stock','trade_return_stock'),('purchasing_return_value','trade_return_value'),('purchasing_complete_return_value','trade_complete_return_value'),('purchasing_assert_return_source','trade_assert_return_source'),('purchasing_assert_return_journal','trade_assert_return_journal'),('purchasing_purchasereturn','wholesale_tradereturn'),('purchase_return_id','trade_return_id'),('original_purchase_return','original_trade_return')]:new=new.replace(a,b)
            # The journal alias prerequisite is now the latest commercial source, not supplier payment.
            if fn=='finance_validate_journal()' and 'original.supplier_payment_id AS' in old:
                old='original.trade_collection_id AS original_trade_collection,'
                new='original.trade_return_id AS original_trade_return, '+old
            converted.append((old,new))
        result[fn]=converted
    return result

FUNCTIONS=('trade_return_net(uuid)','trade_return_line(uuid,integer)','trade_return_rows(uuid,uuid,numeric,numeric,numeric,numeric,numeric)',
 'trade_return_guard()','trade_return_stock(text,text,jsonb,jsonb)','trade_return_value(text,text,jsonb,jsonb)','trade_complete_return_value(uuid)',
 'trade_assert_return_journal(uuid)','trade_assert_return_source(uuid,boolean)','trade_return_complete()','trade_return_consumption()')
