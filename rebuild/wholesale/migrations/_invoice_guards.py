from importlib import import_module

SQL=r'''
CREATE FUNCTION {s}.trade_credit_status(customer uuid, as_of date) RETURNS jsonb
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog AS $$
 WITH live AS (SELECT i.* FROM {s}.wholesale_tradeinvoice i JOIN {s}.wholesale_creditcommitment c ON c.id=i.commitment_id
  JOIN {s}.wholesale_tradeorder o ON o.id=c.order_id WHERE o.customer_id=customer AND i.reverses_id IS NULL
  AND NOT EXISTS(SELECT 1 FROM {s}.wholesale_tradeinvoice x WHERE x.reverses_id=i.id)),
 held AS (SELECT c.amount FROM {s}.wholesale_creditcommitment c JOIN {s}.wholesale_tradeorder o ON o.id=c.order_id
  WHERE o.customer_id=customer AND NOT EXISTS(SELECT 1 FROM {s}.wholesale_creditrelease x WHERE x.commitment_id=c.id)
  AND NOT EXISTS(SELECT 1 FROM live i WHERE i.commitment_id=c.id))
 SELECT jsonb_build_object('used',(coalesce((SELECT sum(payable) FROM live),0)+coalesce((SELECT sum(amount) FROM held),0))::text,
 'overdue',EXISTS(SELECT 1 FROM live WHERE due_on<as_of))
$$;

CREATE FUNCTION {s}.trade_invoice_totals(commit_id uuid) RETURNS jsonb
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE c {s}.wholesale_creditcommitment%ROWTYPE;r {s}.wholesale_tradeorderrevision%ROWTYPE;
 seller {s}.finance_fiscalprofilerevision%ROWTYPE;t {s}.sales_taxtreatmentrevision%ROWTYPE;
 item jsonb;src jsonb;tax jsonb;parts jsonb:='[]';idx integer:=0;qty integer;unit numeric;rate numeric;factor numeric;
 base numeric;gross numeric;cut numeric;after_line numeric;line_net numeric;remaining numeric:=0;doc_cut numeric;
 net numeric;vat numeric;payable numeric;rounding numeric;day date:=(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Riyadh')::date;
BEGIN
 SELECT * INTO c FROM {s}.wholesale_creditcommitment WHERE id=commit_id;
 SELECT * INTO r FROM {s}.wholesale_tradeorderrevision WHERE id=c.revision_id;
 SELECT * INTO seller FROM {s}.finance_fiscalprofilerevision ORDER BY version DESC LIMIT 1;
 IF c.id IS NULL OR seller.id IS DISTINCT FROM r.fiscal_profile_id OR seller.registration_status='unknown'
 OR (r.snapshot->>'as_of')::date>day OR jsonb_typeof(r.snapshot->'inputs') IS DISTINCT FROM 'array'
 OR jsonb_array_length(r.snapshot->'inputs') NOT BETWEEN 1 AND 40
 OR jsonb_array_length(r.snapshot->'sources') IS DISTINCT FROM jsonb_array_length(r.snapshot->'inputs')
 THEN RAISE EXCEPTION 'invoice financial source invalid' USING ERRCODE='23514';END IF;
 FOR item IN SELECT jsonb_array_elements(r.snapshot->'inputs') LOOP
  src=r.snapshot->'sources'->idx;idx=idx+1;tax=src->'tax_revision';qty=(item->>'quantity')::integer;
  unit=(src->'catalog'->>'unit_price')::numeric;rate=0;
  IF qty NOT BETWEEN 1 AND 1000000 OR unit<0 OR unit::text IN('NaN','Infinity','-Infinity')
  THEN RAISE EXCEPTION 'saved invoice quantity/price invalid' USING ERRCODE='23514';END IF;
  IF seller.registration_status='registered' THEN
   SELECT * INTO t FROM {s}.sales_taxtreatmentrevision WHERE variant_id=(src->'catalog'->>'variant_id')::uuid
    AND valid_from<=day ORDER BY valid_from DESC,version DESC LIMIT 1;
   IF t.id IS NULL OR t.state<>'reviewed' OR tax->>'id' IS DISTINCT FROM t.id::text
    OR tax->>'category' IS DISTINCT FROM t.category OR (tax->>'rate')::numeric IS DISTINCT FROM t.rate
    OR tax->>'reason_code' IS DISTINCT FROM t.reason_code OR tax->>'reason_text' IS DISTINCT FROM t.reason_text
   THEN RAISE EXCEPTION 'invoice current reviewed tax required' USING ERRCODE='23514';END IF;
   rate=t.rate;
  ELSIF tax IS DISTINCT FROM 'null'::jsonb THEN RAISE EXCEPTION 'nonregistered invoice tax invalid' USING ERRCODE='23514';END IF;
  factor=1+rate/100;base=round(unit*qty,2);gross=round(base*factor,2);cut=(item->>'discount_value')::numeric;
  IF cut IS NULL OR cut<0 OR cut::text IN('NaN','Infinity','-Infinity') OR item->>'discount_kind' NOT IN('amount','percent')
  THEN RAISE EXCEPTION 'invoice line discount invalid' USING ERRCODE='23514';END IF;
  IF item->>'discount_kind'='percent' THEN
   IF cut>100 THEN RAISE EXCEPTION 'invoice line percentage invalid' USING ERRCODE='23514';END IF;
   cut=round(gross*cut/100,2);
  END IF;
  IF cut>gross THEN RAISE EXCEPTION 'invoice line discount exceeds gross' USING ERRCODE='23514';END IF;
  after_line=gross-cut;line_net=CASE WHEN cut=0 THEN base ELSE round(after_line/factor,2) END;
  parts=parts||jsonb_build_array(jsonb_build_object('idx',idx,'gross',after_line,'line_net',line_net,'rate',rate,
    'category',CASE WHEN seller.registration_status='registered' THEN t.category ELSE '' END));
  remaining=remaining+after_line;
 END LOOP;
 doc_cut=(r.snapshot->'document_discount_input'->>'value')::numeric;
 IF doc_cut IS NULL OR doc_cut<0 OR doc_cut::text IN('NaN','Infinity','-Infinity')
 OR r.snapshot->'document_discount_input'->>'kind' NOT IN('amount','percent')
 THEN RAISE EXCEPTION 'invoice document discount invalid' USING ERRCODE='23514';END IF;
 IF r.snapshot->'document_discount_input'->>'kind'='percent' THEN
  IF doc_cut>100 THEN RAISE EXCEPTION 'invoice document percentage invalid' USING ERRCODE='23514';END IF;
  doc_cut=round(remaining*doc_cut/100,2);
 END IF;
 IF doc_cut>remaining OR remaining=0 THEN RAISE EXCEPTION 'invoice discount exceeds source' USING ERRCODE='23514';END IF;
 WITH p AS (SELECT (v->>'idx')::integer idx,(v->>'gross')::numeric gross,(v->>'line_net')::numeric line_net,
   (v->>'rate')::numeric rate,v->>'category' category FROM jsonb_array_elements(parts) v),
 a AS (SELECT p.*,floor(doc_cut*100*p.gross/remaining) cents,mod(doc_cut*100*p.gross*100,remaining*100) rem FROM p),
 b AS (SELECT a.*,row_number() OVER(ORDER BY a.rem DESC,a.idx) rank,sum(a.cents) OVER() allocated FROM a),
 n AS (SELECT b.*,CASE WHEN b.cents+(CASE WHEN b.rank<=doc_cut*100-b.allocated THEN 1 ELSE 0 END)=0 THEN b.line_net
  ELSE round((b.gross-(b.cents+CASE WHEN b.rank<=doc_cut*100-b.allocated THEN 1 ELSE 0 END)/100)/(1+b.rate/100),2) END taxable FROM b),
 g AS (SELECT n.category,n.rate,sum(n.taxable) base FROM n GROUP BY n.category,n.rate)
 SELECT sum(g.base),sum(round(g.base*g.rate/100,2)) INTO net,vat FROM g;
 payable=remaining-doc_cut;rounding=payable-net-vat;
 IF payable IS DISTINCT FROM c.amount OR payable IS DISTINCT FROM r.payable OR abs(rounding)>.01
  OR (r.snapshot->'totals'->>'net')::numeric IS DISTINCT FROM net OR (r.snapshot->'totals'->>'vat')::numeric IS DISTINCT FROM vat
  OR (r.snapshot->'totals'->>'payable_rounding')::numeric IS DISTINCT FROM rounding
 THEN RAISE EXCEPTION 'full invoice financial totals mismatch' USING ERRCODE='23514';END IF;
 RETURN jsonb_build_object('net',net,'vat',vat,'rounding',rounding,'payable',payable);
END $$;

CREATE FUNCTION {s}.trade_invoice_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE c {s}.wholesale_creditcommitment%ROWTYPE;o {s}.wholesale_tradeorder%ROWTYPE;t {s}.wholesale_customerrevision%ROWTYPE;
 old {s}.wholesale_tradeinvoice%ROWTYPE;map {s}.sales_postingprofilerevision%ROWTYPE;amounts jsonb;status jsonb;
 a {s}.finance_account%ROWTYPE;item jsonb;aid uuid;role text;day date:=(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Riyadh')::date;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'commercial invoice source immutable' USING ERRCODE='23514';END IF;
 PERFORM 1 FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 SELECT * INTO c FROM {s}.wholesale_creditcommitment WHERE id=NEW.commitment_id;
 SELECT * INTO o FROM {s}.wholesale_tradeorder WHERE id=c.order_id;
 IF c.id IS NULL OR o.branch_id IS DISTINCT FROM NEW.branch_id
 OR NOT EXISTS(SELECT 1 FROM public.directory_company WHERE schema_name=TG_TABLE_SCHEMA AND state='ready')
 OR NOT EXISTS(SELECT 1 FROM {s}.identity_user u JOIN {s}.access_branchaccess b ON b.user_id=u.id
  JOIN {s}.access_branch branch ON branch.id=b.branch_id WHERE u.id=NEW.created_by_id AND u.is_active AND b.active AND branch.active AND branch.id=o.branch_id)
 OR NOT EXISTS(SELECT 1 FROM {s}.access_roleassignment WHERE user_id=NEW.created_by_id AND active AND role_id IN('owner','accountant') AND branch_id IS NULL)
 OR NEW.operation_key='00000000-0000-0000-0000-000000000000'::uuid OR NEW.payload_digest !~ '^[a-f0-9]{{64}}$'
 OR btrim(NEW.reason)='' OR NEW.reason ~ '[[:cntrl:]]' OR NEW.issued_on<>day
 THEN RAISE EXCEPTION 'current financial invoice actor/source required' USING ERRCODE='23514';END IF;
 SELECT * INTO t FROM {s}.wholesale_customerrevision WHERE customer_id=o.customer_id ORDER BY version DESC LIMIT 1;
 IF NOT(t.branch_ids @> jsonb_build_array(o.branch_id::text)) THEN RAISE EXCEPTION 'current commercial membership required' USING ERRCODE='23514';END IF;
 IF NEW.reverses_id IS NULL THEN
  IF EXISTS(SELECT 1 FROM {s}.wholesale_creditrelease WHERE commitment_id=c.id) OR NOT t.credit_enabled OR t.data->'active' IS DISTINCT FROM 'true'::jsonb
  THEN RAISE EXCEPTION 'active commercial credit source required' USING ERRCODE='23514';END IF;
  status={s}.trade_credit_status(o.customer_id,day);
  IF (status->>'overdue')::boolean OR (status->>'used')::numeric>t.credit_limit THEN RAISE EXCEPTION 'commercial credit/overdue refused invoice' USING ERRCODE='23514';END IF;
  amounts={s}.trade_invoice_totals(c.id);
  SELECT * INTO t FROM {s}.wholesale_customerrevision WHERE id=c.customer_revision_id;
  SELECT * INTO map FROM {s}.sales_postingprofilerevision WHERE branch_id=o.branch_id AND valid_from<=day ORDER BY valid_from DESC,version DESC LIMIT 1;
  IF NEW.mapping_id IS DISTINCT FROM map.id OR map.state<>'enabled' OR NEW.due_on<>day+t.payment_days
   OR NEW.net IS DISTINCT FROM (amounts->>'net')::numeric OR NEW.vat IS DISTINCT FROM (amounts->>'vat')::numeric
   OR NEW.rounding IS DISTINCT FROM (amounts->>'rounding')::numeric OR NEW.payable IS DISTINCT FROM c.amount
  THEN RAISE EXCEPTION 'invoice totals/due/mapping mismatch' USING ERRCODE='23514';END IF;
  FOR role,aid IN SELECT * FROM (VALUES('receivable',map.receivable_id),('revenue',map.revenue_id),('vat_payable',map.vat_payable_id),('rounding',map.rounding_id)) v LOOP
   IF aid IS NULL AND role='vat_payable' AND NEW.vat=0 THEN CONTINUE;END IF;
   SELECT * INTO a FROM {s}.finance_account WHERE id=aid;
   IF a.id IS NULL OR NOT a.active OR a.is_group OR a.kind<>(CASE role WHEN 'receivable' THEN 'asset' WHEN 'revenue' THEN 'revenue' WHEN 'vat_payable' THEN 'liability' ELSE 'expense' END)
    OR a.normal_side<>(CASE WHEN role IN('receivable','rounding') THEN 'debit' ELSE 'credit' END)
    OR EXISTS(SELECT 1 FROM {s}.sales_cashregister WHERE cash_account_id=aid)
   THEN RAISE EXCEPTION 'invoice posting account invalid' USING ERRCODE='23514';END IF;
   IF EXISTS(WITH RECURSIVE parents AS (SELECT id,parent_id,active FROM {s}.finance_account WHERE id=aid UNION ALL
    SELECT p.id,p.parent_id,p.active FROM {s}.finance_account p JOIN parents ancestor ON ancestor.parent_id=p.id) SELECT 1 FROM parents WHERE NOT active)
   THEN RAISE EXCEPTION 'invoice account ancestor inactive' USING ERRCODE='23514';END IF;
  END LOOP;
  FOR item IN SELECT jsonb_array_elements(NEW.snapshot->'lines') LOOP
   SELECT * INTO a FROM {s}.finance_account WHERE id=(item->>'account_id')::uuid;
   IF item->'account_snapshot' IS DISTINCT FROM jsonb_build_object('code',a.code,'name',a.name,'kind',a.kind,'normal_side',a.normal_side,
    'is_group',a.is_group,'path',a.path,'depth',a.depth,'active',a.active,'version',a.version,'parent_id',a.parent_id::text)
   THEN RAISE EXCEPTION 'current invoice account snapshot required' USING ERRCODE='23514';END IF;
  END LOOP;
 ELSE
  SELECT * INTO old FROM {s}.wholesale_tradeinvoice WHERE id=NEW.reverses_id;
  IF old.id IS NULL OR old.reverses_id IS NOT NULL OR NEW.issued_on<old.issued_on
   OR ROW(NEW.commitment_id,NEW.branch_id,NEW.mapping_id,NEW.due_on,NEW.net,NEW.vat,NEW.rounding,NEW.payable,NEW.snapshot)
    IS DISTINCT FROM ROW(old.commitment_id,old.branch_id,old.mapping_id,old.due_on,old.net,old.vat,old.rounding,old.payable,old.snapshot)
  THEN RAISE EXCEPTION 'exact saved commercial invoice correction required' USING ERRCODE='23514';END IF;
 END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.trade_assert_invoice_journal(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE j {s}.finance_journalentry%ROWTYPE;i {s}.wholesale_tradeinvoice%ROWTYPE;oldj {s}.finance_journalentry%ROWTYPE;
 map {s}.sales_postingprofilerevision%ROWTYPE;line {s}.finance_journalline%ROWTYPE;packet jsonb;expected numeric;side text;role text;aid uuid;
 debit numeric:=0;credit numeric:=0;cnt integer:=0;
BEGIN
 SELECT * INTO j FROM {s}.finance_journalentry WHERE id=target;
 SELECT * INTO i FROM {s}.wholesale_tradeinvoice WHERE id=j.trade_invoice_id;
 SELECT * INTO map FROM {s}.sales_postingprofilerevision WHERE id=i.mapping_id;
 IF i.id IS NULL OR j.branch_id<>i.branch_id OR j.entry_date<>i.issued_on OR j.created_by_id<>i.created_by_id
 OR j.draft_id IS NOT NULL OR j.revision_id IS NOT NULL OR j.total_debit<>j.total_credit
 OR NOT EXISTS(SELECT 1 FROM {s}.finance_accountingperiod p WHERE p.id=j.period_id AND p.state<>'void' AND j.entry_date BETWEEN p.starts_on AND p.ends_on)
 THEN RAISE EXCEPTION 'commercial invoice journal header mismatch' USING ERRCODE='23514';END IF;
 IF i.reverses_id IS NOT NULL THEN
  SELECT * INTO oldj FROM {s}.finance_journalentry WHERE trade_invoice_id=i.reverses_id;
  IF j.reverses_id IS DISTINCT FROM oldj.id THEN RAISE EXCEPTION 'saved commercial invoice JE reverse required' USING ERRCODE='23514';END IF;
 ELSE
  IF j.reverses_id IS NOT NULL THEN RAISE EXCEPTION 'forward commercial invoice reverse invalid' USING ERRCODE='23514';END IF;
 END IF;
 FOR packet IN SELECT jsonb_array_elements(i.snapshot->'lines') LOOP
  cnt=cnt+1;
  SELECT * INTO line FROM {s}.finance_journalline WHERE entry_id=j.id AND position=cnt;
  IF line.id IS NULL OR line.account_id::text IS DISTINCT FROM packet->>'account_id'
   OR line.account_snapshot IS DISTINCT FROM packet->'account_snapshot' OR line.description IS DISTINCT FROM packet->>'description'
   OR line.debit IS DISTINCT FROM (packet->>CASE WHEN i.reverses_id IS NULL THEN 'debit' ELSE 'credit' END)::numeric
   OR line.credit IS DISTINCT FROM (packet->>CASE WHEN i.reverses_id IS NULL THEN 'credit' ELSE 'debit' END)::numeric
  THEN RAISE EXCEPTION 'commercial invoice exact saved lines required' USING ERRCODE='23514';END IF;
  debit=debit+line.debit;credit=credit+line.credit;
 END LOOP;
 IF cnt NOT BETWEEN 2 AND 4 OR cnt<>(SELECT count(*) FROM {s}.finance_journalline WHERE entry_id=j.id) OR debit<>j.total_debit OR credit<>j.total_credit
 THEN RAISE EXCEPTION 'commercial invoice JE balance incomplete' USING ERRCODE='23514';END IF;
 IF i.reverses_id IS NULL THEN
  FOR role,aid,expected,side IN SELECT * FROM (VALUES('receivable',map.receivable_id,i.payable,'debit'),('revenue',map.revenue_id,i.net,'credit'),
   ('vat_payable',map.vat_payable_id,i.vat,'credit'),('rounding',map.rounding_id,abs(i.rounding),CASE WHEN i.rounding>0 THEN 'credit' ELSE 'debit' END)) v LOOP
   IF expected=0 THEN CONTINUE;END IF;
   IF NOT EXISTS(SELECT 1 FROM {s}.finance_journalline jl WHERE jl.entry_id=j.id AND jl.account_id=aid
    AND jl.debit=CASE WHEN side='debit' THEN expected ELSE 0 END AND jl.credit=CASE WHEN side='credit' THEN expected ELSE 0 END)
    THEN RAISE EXCEPTION 'commercial invoice account allocation mismatch' USING ERRCODE='23514';END IF;
  END LOOP;
 ELSE
  IF EXISTS(SELECT 1 FROM {s}.finance_journalline a FULL JOIN {s}.finance_journalline b ON b.entry_id=oldj.id AND a.position=b.position
   WHERE a.entry_id=j.id AND (a.account_id<>b.account_id OR a.debit<>b.credit OR a.credit<>b.debit OR a.account_snapshot IS DISTINCT FROM b.account_snapshot))
  THEN RAISE EXCEPTION 'commercial invoice saved inverse mismatch' USING ERRCODE='23514';END IF;
 END IF;
 IF NOT EXISTS(SELECT 1 FROM {s}.finance_journaloperation WHERE entry_id=j.id AND created_by_id=i.created_by_id AND payload_digest=i.payload_digest AND reason=i.reason
  AND kind=CASE WHEN i.reverses_id IS NULL THEN 'trade_invoice' ELSE 'trade_invoice_rev' END AND draft_id IS NULL AND draft_version IS NULL)
 THEN RAISE EXCEPTION 'commercial invoice JE operation missing' USING ERRCODE='23514';END IF;
END $$;

CREATE FUNCTION {s}.trade_invoice_complete() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE target uuid;
BEGIN
 SELECT id INTO target FROM {s}.finance_journalentry WHERE trade_invoice_id=NEW.id;
 IF target IS NULL OR (SELECT count(*) FROM {s}.access_auditevent WHERE target_id=NEW.id::text AND actor_id=NEW.created_by_id
  AND action=CASE WHEN NEW.reverses_id IS NULL THEN 'trade_invoice.posted' ELSE 'trade_invoice.reversed' END)<>1
 THEN RAISE EXCEPTION 'commercial invoice source/JE/audit incomplete' USING ERRCODE='23514';END IF;
 PERFORM {s}.trade_assert_invoice_journal(target);RETURN NULL;
END $$;

CREATE FUNCTION {s}.trade_invoice_release_fence() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 IF EXISTS(SELECT 1 FROM {s}.wholesale_tradeinvoice i WHERE i.commitment_id=NEW.commitment_id AND i.reverses_id IS NULL
  AND NOT EXISTS(SELECT 1 FROM {s}.wholesale_tradeinvoice x WHERE x.reverses_id=i.id))
 THEN RAISE EXCEPTION 'correct consumed commercial invoice before credit release' USING ERRCODE='23514';END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.trade_invoice_header_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 IF NEW.trade_invoice_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM {s}.finance_accountingperiod WHERE id=NEW.period_id AND state='open'
  AND NEW.entry_date BETWEEN starts_on AND ends_on)
 THEN RAISE EXCEPTION 'open period required for new commercial invoice entry' USING ERRCODE='23514';END IF;
 RETURN NEW;
END $$;
'''

FUNCTIONS=('trade_credit_status(uuid,date)','trade_invoice_totals(uuid)','trade_invoice_guard()','trade_assert_invoice_journal(uuid)','trade_invoice_complete()','trade_invoice_release_fence()','trade_invoice_header_guard()')


def pending(apps,editor):
    s=editor.quote_name(editor.connection.schema_name)
    editor.execute(f"CREATE FUNCTION {s}.trade_invoice_pending() RETURNS trigger LANGUAGE plpgsql AS $$BEGIN RAISE EXCEPTION 'commercial invoice writer not installed';END$$")
    editor.execute(f'CREATE TRIGGER trade_invoice_pending BEFORE INSERT OR UPDATE OR DELETE ON {s}.wholesale_tradeinvoice FOR EACH ROW EXECUTE FUNCTION {s}.trade_invoice_pending()')


def remove_pending(apps,editor):
    if apps.get_model('wholesale','TradeInvoice').objects.using(editor.connection.alias).exists():raise RuntimeError('Retained commercial invoices forbid source loss')
    s=editor.quote_name(editor.connection.schema_name)
    editor.execute(f'DROP TRIGGER trade_invoice_pending ON {s}.wholesale_tradeinvoice');editor.execute(f'DROP FUNCTION {s}.trade_invoice_pending()')


def patches(s):
    return {'finance_validate_journal()':[
        ('original.supplier_payment_id AS original_supplier_payment,','original.trade_invoice_id AS original_trade_invoice, original.supplier_payment_id AS original_supplier_payment,'),
        ('        IF NOT FOUND THEN CONTINUE; END IF;',f"        IF NOT FOUND THEN CONTINUE; END IF;\n IF item.trade_invoice_id IS NOT NULL THEN PERFORM {s}.trade_assert_invoice_journal(item.id);CONTINUE;END IF;\n IF item.original_trade_invoice IS NOT NULL THEN RAISE EXCEPTION 'typed commercial invoice inverse required' USING ERRCODE='23514';END IF;\n")],
        }


def credit_patch(s):
    old=f'''  SELECT coalesce(sum(h.amount),0) INTO used FROM {s}.wholesale_creditcommitment h JOIN {s}.wholesale_tradeorder d ON d.id=h.order_id
    WHERE d.customer_id=o.customer_id AND NOT EXISTS(SELECT 1 FROM {s}.wholesale_creditrelease x WHERE x.commitment_id=h.id);'''
    new=f'''  SELECT ({s}.trade_credit_status(o.customer_id,(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Riyadh')::date)->>'used')::numeric INTO used;
  IF ({s}.trade_credit_status(o.customer_id,(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Riyadh')::date)->>'overdue')::boolean
  THEN RAISE EXCEPTION 'overdue commercial debt blocks new credit' USING ERRCODE='23514';END IF;'''
    return old,new


def install(apps,editor):
    s=editor.quote_name(editor.connection.schema_name);remove_pending(apps,editor)
    editor.execute(SQL.format(s=s),params=None)
    changes=patches(s);changes['trade_credit_guard()']=[credit_patch(s)]
    definition=import_module('inventory.migrations.0031_stockmovement_purchase_line_and_more').definition
    for signature,replacements in changes.items():
        text=definition(editor,signature)
        for old,new in replacements:
            if text.count(old)!=1:raise RuntimeError('Unexpected commercial invoice prerequisite '+signature)
            text=text.replace(old,new,1)
        editor.execute(text,params=None)
    for name,event,table,fn,kind in (
        ('trade_invoice_guard','INSERT OR UPDATE OR DELETE','wholesale_tradeinvoice','trade_invoice_guard','ROW'),
        ('trade_invoice_truncate','TRUNCATE','wholesale_tradeinvoice','trade_invoice_guard','STATEMENT'),
        ('trade_invoice_release_fence','INSERT','wholesale_creditrelease','trade_invoice_release_fence','ROW'),
        ('trade_invoice_header_guard','INSERT','finance_journalentry','trade_invoice_header_guard','ROW')):
        editor.execute(f'CREATE TRIGGER {name} BEFORE {event} ON {s}.{table} FOR EACH {kind} EXECUTE FUNCTION {s}.{fn}()')
    editor.execute(f'CREATE CONSTRAINT TRIGGER trade_invoice_complete AFTER INSERT ON {s}.wholesale_tradeinvoice DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.trade_invoice_complete()')
    for signature in FUNCTIONS:editor.execute(f'REVOKE ALL ON FUNCTION {s}.{signature} FROM PUBLIC')


def uninstall(apps,editor):
    if apps.get_model('wholesale','TradeInvoice').objects.using(editor.connection.alias).exists():raise RuntimeError('Retained commercial invoices forbid downgrade')
    s=editor.quote_name(editor.connection.schema_name);definition=import_module('inventory.migrations.0031_stockmovement_purchase_line_and_more').definition
    changes=patches(s);changes['trade_credit_guard()']=[credit_patch(s)]
    for signature,replacements in reversed(list(changes.items())):
        text=definition(editor,signature)
        for old,new in reversed(replacements):
            if text.count(new)!=1:raise RuntimeError('Unexpected commercial invoice reverse prerequisite')
            text=text.replace(new,old,1)
        editor.execute(text,params=None)
    for table,names in (('wholesale_tradeinvoice',('trade_invoice_guard','trade_invoice_truncate','trade_invoice_complete')),('wholesale_creditrelease',('trade_invoice_release_fence',)),('finance_journalentry',('trade_invoice_header_guard',))):
        for name in names:editor.execute(f'DROP TRIGGER {name} ON {s}.{table}')
    for signature in reversed(FUNCTIONS):editor.execute(f'DROP FUNCTION {s}.{signature}')
    pending(apps,editor)
