from importlib import import_module

SQL=r'''
CREATE FUNCTION {s}.trade_return_net(target uuid) RETURNS numeric LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog AS $$
 SELECT coalesce(sum(r.credit),0) FROM {s}.wholesale_tradereturn r WHERE invoice_id=target AND reverses_id IS NULL
 AND NOT EXISTS(SELECT 1 FROM {s}.wholesale_tradereturn x WHERE x.reverses_id=r.id)
$$;

CREATE FUNCTION {s}.trade_return_line(target uuid,pos integer) RETURNS jsonb LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog AS $$
 WITH payload AS (SELECT rev.snapshot data FROM {s}.wholesale_tradeinvoice i JOIN {s}.wholesale_creditcommitment c ON c.id=i.commitment_id
 JOIN {s}.wholesale_tradeorderrevision rev ON rev.id=c.revision_id WHERE i.id=target),
 rows AS (SELECT n::integer p,r,(r->>'taxable_net')::numeric*100 net,(r->>'requested_gross')::numeric*100 cash FROM payload,jsonb_array_elements(data->'rows') WITH ORDINALITY x(r,n)),
 weighted AS (SELECT rows.*,coalesce((g->>'tax')::numeric*100,0) tax,coalesce((g->>'taxable')::numeric*100,0) basis
 FROM rows LEFT JOIN LATERAL (SELECT g FROM payload,jsonb_array_elements(data->'vat_breakdown') g
 WHERE g->>'category'=r->'tax'->>'category' AND g->>'rate'=r->'tax'->>'rate') v ON true),
 allocated AS (SELECT *,CASE WHEN basis>0 THEN floor(tax*net/basis) ELSE 0 END base,
 CASE WHEN basis>0 THEN mod(tax*net,basis) ELSE 0 END remainder FROM weighted),
 ranked AS (SELECT *,row_number() OVER(PARTITION BY r->'tax'->>'category',r->'tax'->>'rate' ORDER BY remainder DESC,p) rank,
 sum(base) OVER(PARTITION BY r->'tax'->>'category',r->'tax'->>'rate') bases FROM allocated)
 SELECT jsonb_build_object('quantity',(r->>'quantity')::bigint,'net',net,'vat',base+CASE WHEN rank<=tax-bases THEN 1 ELSE 0 END,'cash',cash)
 FROM ranked WHERE p=pos
$$;

CREATE FUNCTION {s}.trade_return_rows(target uuid,delivery_target uuid,n numeric,v numeric,c numeric,rnd numeric,cost numeric) RETURNS jsonb
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE i {s}.wholesale_tradeinvoice%ROWTYPE;cfg {s}.sales_postingprofilerevision%ROWTYPE;d {s}.wholesale_tradedelivery%ROWTYPE;
 role text;acc uuid;snap jsonb;rows jsonb:='[]'::jsonb;debit numeric;credit numeric;line record;
BEGIN
 SELECT * INTO i FROM {s}.wholesale_tradeinvoice WHERE id=target;SELECT * INTO cfg FROM {s}.sales_postingprofilerevision WHERE id=i.mapping_id;
 FOREACH role IN ARRAY ARRAY['receivable','revenue','vat_payable','rounding'] LOOP
  acc=(to_jsonb(cfg)->>(role||'_id'))::uuid;
  SELECT l.account_snapshot INTO snap FROM {s}.finance_journalline l JOIN {s}.finance_journalentry j ON j.id=l.entry_id WHERE j.trade_invoice_id=i.id AND l.account_id=acc;
  snap=coalesce(snap,cfg.snapshot->role);debit=0;credit=0;
  IF role='receivable' THEN credit=c;ELSIF role='revenue' THEN debit=n;ELSIF role='vat_payable' THEN debit=v;
  ELSE debit=greatest(rnd,0);credit=greatest(-rnd,0);END IF;
  IF debit+credit>0 THEN
   IF acc IS NULL OR snap IS NULL OR snap='null'::jsonb THEN RAISE EXCEPTION 'original return account required' USING ERRCODE='23514';END IF;
   rows=rows||jsonb_build_array(jsonb_build_object('account_id',acc::text,'account_snapshot',snap,'debit',debit::text,'credit',credit::text,'description',''));
  END IF;
 END LOOP;
 IF cost>0 THEN
  FOR line IN SELECT l.* FROM {s}.wholesale_tradedelivery td JOIN {s}.inventory_costvalueevent e ON e.reservation_event_id=td.stock_event_id
   JOIN {s}.finance_journalentry j ON j.cost_issue_id=e.id JOIN {s}.finance_journalline l ON l.entry_id=j.id WHERE td.id=delivery_target ORDER BY l.position LOOP
   rows=rows||jsonb_build_array(jsonb_build_object('account_id',line.account_id::text,'account_snapshot',line.account_snapshot,
    'debit',(CASE WHEN line.credit>0 THEN cost ELSE 0 END)::text,'credit',(CASE WHEN line.debit>0 THEN cost ELSE 0 END)::text,'description',''));
  END LOOP;
 END IF;
 RETURN rows;
END $$;

CREATE FUNCTION {s}.trade_return_guard() RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE d {s}.wholesale_tradedelivery%ROWTYPE;i {s}.wholesale_tradeinvoice%ROWTYPE;old {s}.wholesale_tradereturn%ROWTYPE;
 b {s}.inventory_stockbalance%ROWTYPE;pool {s}.inventory_costpool%ROWTYPE;pos {s}.inventory_stockposition%ROWTYPE;
 money jsonb;jrows jsonb;lp bigint;dp bigint;q bigint;sgn integer;owner boolean;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'commercial return immutable' USING ERRCODE='23514';END IF;
 PERFORM 1 FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 SELECT * INTO d FROM {s}.wholesale_tradedelivery WHERE id=NEW.delivery_id AND reverses_id IS NULL;
 SELECT * INTO i FROM {s}.wholesale_tradeinvoice WHERE id=d.invoice_id AND reverses_id IS NULL;
 SELECT EXISTS(SELECT 1 FROM {s}.access_roleassignment WHERE user_id=NEW.created_by_id AND role_id='owner' AND active AND branch_id IS NULL) INTO owner;
 IF i.id IS NULL OR NEW.invoice_id<>i.id OR NEW.branch_id<>i.branch_id
 OR EXISTS(SELECT 1 FROM {s}.wholesale_tradeinvoice WHERE reverses_id=i.id) OR EXISTS(SELECT 1 FROM {s}.wholesale_tradedelivery WHERE reverses_id=d.id)
 OR NOT EXISTS(SELECT 1 FROM public.directory_company WHERE schema_name=TG_TABLE_SCHEMA AND state='ready')
 OR NOT EXISTS(SELECT 1 FROM {s}.identity_user u JOIN {s}.access_branchaccess a ON a.user_id=u.id JOIN {s}.access_branch branch_scope ON branch_scope.id=a.branch_id WHERE u.id=NEW.created_by_id AND u.is_active AND a.active AND branch_scope.active AND branch_scope.id=NEW.branch_id)
 OR NOT(owner OR (NEW.reverses_id IS NULL AND EXISTS(SELECT 1 FROM {s}.access_roleassignment WHERE user_id=NEW.created_by_id AND active AND role_id='accountant' AND branch_id IS NULL)
  AND EXISTS(SELECT 1 FROM {s}.access_roleassignment WHERE user_id=NEW.created_by_id AND active AND role_id='catalog_reader' AND branch_id IS NULL)
  AND EXISTS(SELECT 1 FROM {s}.access_roleassignment WHERE user_id=NEW.created_by_id AND active AND role_id IN('inventory_clerk','branch_manager') AND branch_id=NEW.branch_id)))
 OR NOT EXISTS(SELECT 1 FROM {s}.wholesale_customerrevision cr JOIN {s}.wholesale_tradeorder o ON o.customer_id=cr.customer_id JOIN {s}.wholesale_creditcommitment cm ON cm.order_id=o.id
   WHERE cm.id=i.commitment_id AND cr.id=(SELECT id FROM {s}.wholesale_customerrevision WHERE customer_id=cr.customer_id ORDER BY version DESC LIMIT 1) AND cr.branch_ids @> jsonb_build_array(NEW.branch_id::text))
 THEN RAISE EXCEPTION 'current commercial return scope required' USING ERRCODE='23514';END IF;
 IF NEW.quantity<1 OR NEW.quantity>1000000 OR NEW.entry_date<>(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Riyadh')::date
 OR NEW.entry_date<d.delivered_on OR NEW.operation_key='00000000-0000-0000-0000-000000000000'::uuid
 OR NEW.payload_digest !~ '^[0-9a-f]{{64}}$' OR btrim(NEW.reason)='' OR NEW.reason ~ '[[:cntrl:]]'
 OR NOT EXISTS(SELECT 1 FROM {s}.finance_accountingperiod WHERE id=NEW.period_id AND state='open' AND NEW.entry_date BETWEEN starts_on AND ends_on)
 THEN RAISE EXCEPTION 'return date period or intent invalid' USING ERRCODE='23514';END IF;
 SELECT cp.* INTO pool FROM {s}.inventory_costpool cp JOIN {s}.inventory_costvalueevent e ON e.epoch_id=cp.epoch_id
 JOIN {s}.inventory_costepoch ep ON ep.id=e.epoch_id JOIN {s}.inventory_costopening op ON op.id=ep.opening_id
 WHERE e.reservation_event_id=d.stock_event_id AND e.sealed AND cp.variant_id=d.variant_id AND ep.sealed
 AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costopening c WHERE c.reverses_id=op.id) FOR UPDATE OF cp;
 SELECT * INTO b FROM {s}.inventory_stockbalance WHERE branch_id=NEW.branch_id AND variant_id=d.variant_id FOR UPDATE;
 IF d.position_id IS NOT NULL THEN SELECT * INTO pos FROM {s}.inventory_stockposition WHERE id=d.position_id FOR UPDATE;END IF;
 IF pool.id IS NULL OR b.id IS NULL OR ROW(pool.quantity,pool.reserved,pool.balance_version) IS DISTINCT FROM ROW(b.on_hand,b.reserved,b.version)
 OR pool.version>=2147483646 OR b.version>=2147483646 OR (d.position_id IS NOT NULL AND (pos.id IS NULL OR pos.version>=2147483646))
 THEN RAISE EXCEPTION 'current return stock cost source required' USING ERRCODE='23514';END IF;
 IF NOT EXISTS(SELECT 1 FROM {s}.inventory_costepoch ep JOIN {s}.inventory_costopening op ON op.id=ep.opening_id JOIN {s}.inventory_costsetuprevision cfg ON cfg.id=op.setup_id
  WHERE ep.id=pool.epoch_id AND cfg.state='configured' AND cfg.effective_on<=NEW.entry_date AND cfg.id=(SELECT id FROM {s}.inventory_costsetuprevision WHERE branch_id=NEW.branch_id ORDER BY version DESC LIMIT 1))
 THEN RAISE EXCEPTION 'active original cost setup required' USING ERRCODE='23514';END IF;
 SELECT coalesce(sum(r.quantity),0) INTO lp FROM {s}.wholesale_tradereturn r JOIN {s}.wholesale_tradedelivery x ON x.id=r.delivery_id
 WHERE r.invoice_id=i.id AND x.line_position=d.line_position AND r.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.wholesale_tradereturn c WHERE c.reverses_id=r.id);
 SELECT coalesce(sum(r.quantity),0) INTO dp FROM {s}.wholesale_tradereturn r WHERE r.delivery_id=d.id AND r.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.wholesale_tradereturn c WHERE c.reverses_id=r.id);
 IF NEW.reverses_id IS NULL THEN
  IF dp+NEW.quantity>d.quantity OR (pos.lot_id IS NOT NULL AND EXISTS(SELECT 1 FROM {s}.inventory_stocklot WHERE id=pos.lot_id AND expires_on<NEW.entry_date)) THEN RAISE EXCEPTION 'return quantity or resalable tracking refused' USING ERRCODE='23514';END IF;
  money={s}.trade_return_line(i.id,d.line_position);q=(money->>'quantity')::bigint;
  IF lp+NEW.quantity>q THEN RAISE EXCEPTION 'return exceeds original invoice line' USING ERRCODE='23514';END IF;
  NEW.net=(floor((money->>'net')::numeric*(lp+NEW.quantity)/q)-floor((money->>'net')::numeric*lp/q))/100;
  NEW.vat=(floor((money->>'vat')::numeric*(lp+NEW.quantity)/q)-floor((money->>'vat')::numeric*lp/q))/100;
  NEW.credit=(floor((money->>'cash')::numeric*(lp+NEW.quantity)/q)-floor((money->>'cash')::numeric*lp/q))/100;
  NEW.rounding=NEW.credit-NEW.net-NEW.vat;
  NEW.cost=(floor(d.total_cost*100*(dp+NEW.quantity)/d.quantity+0.5)-floor(d.total_cost*100*dp/d.quantity+0.5))/100;
  NEW.line_before=lp;NEW.delivery_before=dp;sgn=1;
  jrows={s}.trade_return_rows(i.id,d.id,NEW.net,NEW.vat,NEW.credit,NEW.rounding,NEW.cost);
 ELSE
  SELECT * INTO old FROM {s}.wholesale_tradereturn WHERE id=NEW.reverses_id;
  IF old.id IS NULL OR old.reverses_id IS NOT NULL OR old.delivery_id<>d.id OR old.quantity<>NEW.quantity
   OR EXISTS(SELECT 1 FROM {s}.wholesale_tradereturn r JOIN {s}.wholesale_tradedelivery x ON x.id=r.delivery_id WHERE r.invoice_id=i.id AND x.line_position=d.line_position
      AND r.reverses_id IS NULL AND r.line_before>old.line_before AND NOT EXISTS(SELECT 1 FROM {s}.wholesale_tradereturn c WHERE c.reverses_id=r.id))
  THEN RAISE EXCEPTION 'correct newer line returns first' USING ERRCODE='23514';END IF;
  NEW.net=old.net;NEW.vat=old.vat;NEW.rounding=old.rounding;NEW.credit=old.credit;NEW.cost=old.cost;
  NEW.line_before=old.line_before;NEW.delivery_before=old.delivery_before;sgn=-1;
  SELECT coalesce(jsonb_agg(x||jsonb_build_object('debit',x->'credit','credit',x->'debit')),'[]'::jsonb) INTO jrows FROM jsonb_array_elements(old.snapshot->'journal') x;
 END IF;
 IF b.on_hand+sgn*NEW.quantity<b.reserved OR pool.value+sgn*NEW.cost<0 OR (b.on_hand+sgn*NEW.quantity=0 AND pool.value+sgn*NEW.cost<>0)
 OR pool.value+sgn*NEW.cost>9999999999999999.99 OR (SELECT sum((x->>'debit')::numeric) FROM jsonb_array_elements(jrows) x)>9999999999999999.99
 OR (pos.id IS NOT NULL AND pos.on_hand+sgn*NEW.quantity<pos.reserved) THEN RAISE EXCEPTION 'saved return quantity or value unavailable' USING ERRCODE='23514';END IF;
 PERFORM {s}.inventory_assert_current_book(pool.epoch_id,NULL,NULL);
 IF EXISTS(WITH RECURSIVE accounts AS (SELECT a.* FROM {s}.finance_account a WHERE id IN(SELECT (x->>'account_id')::uuid FROM jsonb_array_elements(jrows) x)
  UNION SELECT p.* FROM {s}.finance_account p JOIN accounts child ON child.parent_id=p.id) SELECT 1 FROM accounts WHERE NOT active)
 OR EXISTS(SELECT 1 FROM jsonb_array_elements(jrows) x LEFT JOIN {s}.finance_account a ON a.id=(x->>'account_id')::uuid WHERE a.id IS NULL OR a.is_group)
 THEN RAISE EXCEPTION 'original return accounts inactive' USING ERRCODE='23514';END IF;
 NEW.snapshot=jsonb_build_object('stock',to_jsonb(b),'position',CASE WHEN pos.id IS NULL THEN NULL ELSE to_jsonb(pos) END,'pool',to_jsonb(pool),'variant',d.snapshot,'journal',jrows);
 NEW.transaction_id=pg_current_xact_id()::text;RETURN NEW;
END $$;
'''

def pending(apps,editor):
    s=editor.quote_name(editor.connection.schema_name)
    editor.execute(f"CREATE FUNCTION {s}.trade_return_pending() RETURNS trigger LANGUAGE plpgsql AS $$BEGIN RAISE EXCEPTION 'commercial return writer not installed';END$$; CREATE TRIGGER trade_return_pending BEFORE INSERT OR UPDATE OR DELETE ON {s}.wholesale_tradereturn FOR EACH ROW EXECUTE FUNCTION {s}.trade_return_pending()",params=None)

def remove_pending(apps,editor):
    if apps.get_model('wholesale','TradeReturn').objects.using(editor.connection.alias).exists():raise RuntimeError('Retained returns forbid source loss')
    s=editor.quote_name(editor.connection.schema_name);editor.execute(f'DROP TRIGGER trade_return_pending ON {s}.wholesale_tradereturn');editor.execute(f'DROP FUNCTION {s}.trade_return_pending()')
