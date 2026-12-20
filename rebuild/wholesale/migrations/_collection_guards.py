from importlib import import_module

SQL=r'''
CREATE FUNCTION {s}.trade_collection_net(target uuid) RETURNS numeric
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog AS $$
 SELECT coalesce(sum(c.amount),0) FROM {s}.wholesale_tradecollection c WHERE c.invoice_id=target AND c.reverses_id IS NULL
 AND NOT EXISTS(SELECT 1 FROM {s}.wholesale_tradecollection x WHERE x.reverses_id=c.id)
$$;

CREATE OR REPLACE FUNCTION {s}.trade_credit_status(customer uuid, as_of date) RETURNS jsonb
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog AS $$
 WITH live AS (SELECT i.*,i.payable-{s}.trade_collection_net(i.id) outstanding FROM {s}.wholesale_tradeinvoice i
  JOIN {s}.wholesale_creditcommitment c ON c.id=i.commitment_id JOIN {s}.wholesale_tradeorder o ON o.id=c.order_id
  WHERE o.customer_id=customer AND i.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.wholesale_tradeinvoice x WHERE x.reverses_id=i.id)),
 held AS (SELECT c.amount FROM {s}.wholesale_creditcommitment c JOIN {s}.wholesale_tradeorder o ON o.id=c.order_id
  WHERE o.customer_id=customer AND NOT EXISTS(SELECT 1 FROM {s}.wholesale_creditrelease x WHERE x.commitment_id=c.id)
  AND NOT EXISTS(SELECT 1 FROM live i WHERE i.commitment_id=c.id))
 SELECT jsonb_build_object('used',(coalesce((SELECT sum(outstanding) FROM live),0)+coalesce((SELECT sum(amount) FROM held),0))::text,
  'overdue',EXISTS(SELECT 1 FROM live WHERE outstanding>0 AND due_on<as_of))
$$;

CREATE FUNCTION {s}.trade_collection_funds(account uuid, branch uuid, day date) RETURNS numeric
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog AS $$
 SELECT coalesce(sum(l.debit-l.credit),0) FROM {s}.finance_journalline l JOIN {s}.finance_journalentry j ON j.id=l.entry_id
 WHERE l.account_id=account AND j.branch_id=branch AND j.entry_date<=day
$$;

CREATE FUNCTION {s}.trade_collection_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE invoice {s}.wholesale_tradeinvoice%ROWTYPE;o {s}.wholesale_tradeorder%ROWTYPE;c {s}.wholesale_creditcommitment%ROWTYPE;
 source {s}.purchasing_supplierpaymentsourcerevision%ROWTYPE;bank {s}.finance_account%ROWTYPE;ar {s}.finance_journalline%ROWTYPE;
 original {s}.wholesale_tradecollection%ROWTYPE;mapping {s}.sales_postingprofilerevision%ROWTYPE;
 remaining numeric;day date:=(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Riyadh')::date;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'commercial collection immutable' USING ERRCODE='23514';END IF;
 PERFORM 1 FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 SELECT * INTO invoice FROM {s}.wholesale_tradeinvoice WHERE id=NEW.invoice_id AND reverses_id IS NULL;
 SELECT * INTO c FROM {s}.wholesale_creditcommitment WHERE id=invoice.commitment_id;
 SELECT * INTO o FROM {s}.wholesale_tradeorder WHERE id=c.order_id;
 IF invoice.id IS NULL OR NEW.branch_id IS DISTINCT FROM invoice.branch_id
 OR EXISTS(SELECT 1 FROM {s}.wholesale_tradeinvoice WHERE reverses_id=invoice.id)
 OR NOT EXISTS(SELECT 1 FROM public.directory_company WHERE schema_name=TG_TABLE_SCHEMA AND state='ready')
 OR NOT EXISTS(SELECT 1 FROM {s}.identity_user u JOIN {s}.access_branchaccess a ON a.user_id=u.id JOIN {s}.access_branch b ON b.id=a.branch_id
   WHERE u.id=NEW.created_by_id AND u.is_active AND a.active AND b.active AND b.id=NEW.branch_id)
 OR NOT EXISTS(SELECT 1 FROM {s}.access_roleassignment WHERE user_id=NEW.created_by_id AND active AND role_id IN('owner','accountant') AND branch_id IS NULL)
 OR NOT EXISTS(SELECT 1 FROM {s}.wholesale_customerrevision WHERE id=(SELECT id FROM {s}.wholesale_customerrevision WHERE customer_id=o.customer_id ORDER BY version DESC LIMIT 1)
   AND branch_ids @> jsonb_build_array(o.branch_id::text))
 THEN RAISE EXCEPTION 'current commercial collection financial scope required' USING ERRCODE='23514';END IF;
 IF NEW.collected_on<>day OR NEW.collected_on<invoice.issued_on OR NEW.amount<=0 OR NEW.amount::text IN('NaN','Infinity','-Infinity')
  OR NEW.operation_key='00000000-0000-0000-0000-000000000000'::uuid OR NEW.payload_digest !~ '^[a-f0-9]{{64}}$'
  OR btrim(NEW.reason)='' OR NEW.reason ~ '[[:cntrl:]]' OR btrim(NEW.reference)='' OR NEW.reference ~ '[[:cntrl:]]'
  OR NEW.normalized_reference IS DISTINCT FROM btrim(regexp_replace(upper(normalize(NEW.reference,NFKC)),'[[:space:]]+',' ','g'))
 THEN RAISE EXCEPTION 'commercial collection amount/reference/intent invalid' USING ERRCODE='23514';END IF;
 remaining=invoice.payable-{s}.trade_collection_net(invoice.id);
 IF NEW.outstanding_before IS DISTINCT FROM remaining THEN RAISE EXCEPTION 'stale commercial collection open amount' USING ERRCODE='23514';END IF;
 IF NEW.reverses_id IS NULL THEN
  SELECT * INTO source FROM {s}.purchasing_supplierpaymentsourcerevision WHERE branch_id=NEW.branch_id AND source_kind=NEW.source_kind ORDER BY version DESC LIMIT 1;
  SELECT * INTO bank FROM {s}.finance_account WHERE id=source.account_id;
  SELECT * INTO mapping FROM {s}.sales_postingprofilerevision WHERE id=invoice.mapping_id;
  SELECT l.* INTO ar FROM {s}.finance_journalline l JOIN {s}.finance_journalentry j ON j.id=l.entry_id
    WHERE j.trade_invoice_id=invoice.id AND l.account_id=mapping.receivable_id;
  IF NEW.amount>remaining OR NEW.source_id IS DISTINCT FROM source.id OR source.state<>'configured'
   OR NEW.bank_account_id IS DISTINCT FROM bank.id OR bank.id IS NULL OR NOT bank.active OR bank.is_group OR bank.kind<>'asset' OR bank.normal_side<>'debit'
   OR NEW.receivable_account_id IS DISTINCT FROM ar.account_id OR NEW.bank_account_id=NEW.receivable_account_id
   OR NEW.snapshot->'receivable' IS DISTINCT FROM (ar.account_snapshot||jsonb_build_object('id',ar.account_id::text))
  THEN RAISE EXCEPTION 'commercial collection source or amount refused' USING ERRCODE='23514';END IF;
  IF NEW.snapshot->'bank' IS DISTINCT FROM jsonb_build_object('id',bank.id::text,'code',bank.code,'name',bank.name,'kind',bank.kind,'normal_side',bank.normal_side,
    'is_group',bank.is_group,'path',bank.path,'depth',bank.depth,'active',bank.active,'version',bank.version,'parent_id',bank.parent_id::text)
   OR NEW.snapshot->'bank' IS DISTINCT FROM source.snapshot->'account'
  THEN RAISE EXCEPTION 'current collection bank snapshot required' USING ERRCODE='23514';END IF;
  IF EXISTS(WITH RECURSIVE parents AS (SELECT id,parent_id,active FROM {s}.finance_account WHERE id=bank.id UNION ALL
    SELECT p.id,p.parent_id,p.active FROM {s}.finance_account p JOIN parents ancestor ON ancestor.parent_id=p.id) SELECT 1 FROM parents WHERE NOT active)
  THEN RAISE EXCEPTION 'collection source ancestor inactive' USING ERRCODE='23514';END IF;
 ELSE
  SELECT * INTO original FROM {s}.wholesale_tradecollection WHERE id=NEW.reverses_id;
  IF original.id IS NULL OR original.reverses_id IS NOT NULL OR NEW.collected_on<original.collected_on
   OR ROW(NEW.invoice_id,NEW.branch_id,NEW.source_id,NEW.source_kind,NEW.bank_account_id,NEW.receivable_account_id,NEW.amount,NEW.reference,NEW.normalized_reference,NEW.snapshot)
    IS DISTINCT FROM ROW(original.invoice_id,original.branch_id,original.source_id,original.source_kind,original.bank_account_id,original.receivable_account_id,original.amount,original.reference,original.normalized_reference,original.snapshot)
   OR {s}.trade_collection_funds(original.bank_account_id,NEW.branch_id,day)<NEW.amount
  THEN RAISE EXCEPTION 'saved collection inverse/funds refused' USING ERRCODE='23514';END IF;
 END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.trade_assert_collection_journal(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE j {s}.finance_journalentry%ROWTYPE;r {s}.wholesale_tradecollection%ROWTYPE;oldj {s}.finance_journalentry%ROWTYPE;
 bankline {s}.finance_journalline%ROWTYPE;arline {s}.finance_journalline%ROWTYPE;
BEGIN
 SELECT * INTO j FROM {s}.finance_journalentry WHERE id=target;
 SELECT * INTO r FROM {s}.wholesale_tradecollection WHERE id=j.trade_collection_id;
 SELECT * INTO bankline FROM {s}.finance_journalline WHERE entry_id=j.id AND position=1;
 SELECT * INTO arline FROM {s}.finance_journalline WHERE entry_id=j.id AND position=2;
 IF r.id IS NULL OR j.branch_id<>r.branch_id OR j.entry_date<>r.collected_on OR j.created_by_id<>r.created_by_id
  OR j.total_debit<>r.amount OR j.total_credit<>r.amount OR j.reference<>r.reference
  OR (SELECT count(*) FROM {s}.finance_journalline WHERE entry_id=j.id)<>2
  OR bankline.id IS NULL OR arline.id IS NULL OR bankline.account_id IS DISTINCT FROM r.bank_account_id OR arline.account_id IS DISTINCT FROM r.receivable_account_id
  OR bankline.account_snapshot IS DISTINCT FROM ((r.snapshot->'bank')-'id') OR arline.account_snapshot IS DISTINCT FROM ((r.snapshot->'receivable')-'id')
  OR bankline.description<>'' OR arline.description<>''
  OR bankline.debit<>(CASE WHEN r.reverses_id IS NULL THEN r.amount ELSE 0 END)
  OR bankline.credit<>(CASE WHEN r.reverses_id IS NULL THEN 0 ELSE r.amount END)
  OR arline.debit<>bankline.credit OR arline.credit<>bankline.debit
  OR NOT EXISTS(SELECT 1 FROM {s}.finance_accountingperiod WHERE id=j.period_id AND state<>'void' AND j.entry_date BETWEEN starts_on AND ends_on)
 THEN RAISE EXCEPTION 'commercial collection exact journal mismatch' USING ERRCODE='23514';END IF;
 IF r.reverses_id IS NULL THEN
  IF j.reverses_id IS NOT NULL THEN RAISE EXCEPTION 'forward receipt cannot be inverse' USING ERRCODE='23514';END IF;
 ELSE
  SELECT * INTO oldj FROM {s}.finance_journalentry WHERE trade_collection_id=r.reverses_id;
  IF j.reverses_id IS DISTINCT FROM oldj.id THEN RAISE EXCEPTION 'saved collection journal inverse required' USING ERRCODE='23514';END IF;
 END IF;
 IF (SELECT count(*) FROM {s}.finance_journaloperation WHERE entry_id=j.id AND created_by_id=r.created_by_id AND payload_digest=r.payload_digest AND reason=r.reason
  AND kind=CASE WHEN r.reverses_id IS NULL THEN 'trade_collected' ELSE 'trade_collect_rev' END AND draft_id IS NULL AND draft_version IS NULL)<>1
 THEN RAISE EXCEPTION 'collection journal operation incomplete' USING ERRCODE='23514';END IF;
END $$;

CREATE FUNCTION {s}.trade_collection_complete() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE target uuid;remaining numeric;
BEGIN
 SELECT id INTO target FROM {s}.finance_journalentry WHERE trade_collection_id=NEW.id;
 IF target IS NULL OR (SELECT count(*) FROM {s}.access_auditevent WHERE target_id=NEW.id::text AND actor_id=NEW.created_by_id
  AND action=CASE WHEN NEW.reverses_id IS NULL THEN 'trade_collection.recorded' ELSE 'trade_collection.reversed' END)<>1
 THEN RAISE EXCEPTION 'collection source/JE/audit incomplete' USING ERRCODE='23514';END IF;
 SELECT payable-{s}.trade_collection_net(id) INTO remaining FROM {s}.wholesale_tradeinvoice WHERE id=NEW.invoice_id;
 IF remaining IS DISTINCT FROM NEW.outstanding_before+(CASE WHEN NEW.reverses_id IS NULL THEN -NEW.amount ELSE NEW.amount END)
  OR remaining<0 THEN RAISE EXCEPTION 'collection allocation incomplete' USING ERRCODE='23514';END IF;
 PERFORM {s}.trade_assert_collection_journal(target);RETURN NULL;
END $$;

CREATE FUNCTION {s}.trade_collection_invoice_fence() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 PERFORM 1 FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF NEW.reverses_id IS NOT NULL AND {s}.trade_collection_net(NEW.reverses_id)>0
 THEN RAISE EXCEPTION 'correct allocated collections before invoice inverse' USING ERRCODE='23514';END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.trade_collection_header_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 IF NEW.trade_collection_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM {s}.finance_accountingperiod WHERE id=NEW.period_id AND state='open'
  AND NEW.entry_date BETWEEN starts_on AND ends_on)
 THEN RAISE EXCEPTION 'open period required for new collection entry' USING ERRCODE='23514';END IF;
 RETURN NEW;
END $$;
'''

FUNCTIONS=('trade_collection_net(uuid)','trade_collection_funds(uuid,uuid,date)','trade_collection_guard()','trade_assert_collection_journal(uuid)',
    'trade_collection_complete()','trade_collection_invoice_fence()','trade_collection_header_guard()')


def pending(apps,editor):
    s=editor.quote_name(editor.connection.schema_name)
    editor.execute(f"CREATE FUNCTION {s}.trade_collection_pending() RETURNS trigger LANGUAGE plpgsql AS $$BEGIN RAISE EXCEPTION 'collection writer not installed';END$$")
    editor.execute(f'CREATE TRIGGER trade_collection_pending BEFORE INSERT OR UPDATE OR DELETE ON {s}.wholesale_tradecollection FOR EACH ROW EXECUTE FUNCTION {s}.trade_collection_pending()')


def remove_pending(apps,editor):
    if apps.get_model('wholesale','TradeCollection').objects.using(editor.connection.alias).exists():raise RuntimeError('Retained collections forbid source loss')
    s=editor.quote_name(editor.connection.schema_name)
    editor.execute(f'DROP TRIGGER trade_collection_pending ON {s}.wholesale_tradecollection');editor.execute(f'DROP FUNCTION {s}.trade_collection_pending()')


def patches(s):
    return [
      ('original.trade_invoice_id AS original_trade_invoice,','original.trade_collection_id AS original_trade_collection, original.trade_invoice_id AS original_trade_invoice,'),
      ('        IF NOT FOUND THEN CONTINUE; END IF;',f"        IF NOT FOUND THEN CONTINUE; END IF;\n IF item.trade_collection_id IS NOT NULL THEN PERFORM {s}.trade_assert_collection_journal(item.id);CONTINUE;END IF;\n IF item.original_trade_collection IS NOT NULL THEN RAISE EXCEPTION 'typed collection inverse required' USING ERRCODE='23514';END IF;\n")]


def install(apps,editor):
    s=editor.quote_name(editor.connection.schema_name);remove_pending(apps,editor);editor.execute(SQL.format(s=s),params=None)
    definition=import_module('inventory.migrations.0031_stockmovement_purchase_line_and_more').definition
    text=definition(editor,'finance_validate_journal()')
    for old,new in patches(s):
        if text.count(old)!=1:raise RuntimeError('Unexpected collection journal prerequisite')
        text=text.replace(old,new,1)
    editor.execute(text,params=None)
    for name,event,table,fn,kind in (
      ('trade_collection_guard','INSERT OR UPDATE OR DELETE','wholesale_tradecollection','trade_collection_guard','ROW'),
      ('trade_collection_truncate','TRUNCATE','wholesale_tradecollection','trade_collection_guard','STATEMENT'),
      ('trade_collection_invoice_fence','INSERT','wholesale_tradeinvoice','trade_collection_invoice_fence','ROW'),
      ('trade_collection_header_guard','INSERT','finance_journalentry','trade_collection_header_guard','ROW')):
        editor.execute(f'CREATE TRIGGER {name} BEFORE {event} ON {s}.{table} FOR EACH {kind} EXECUTE FUNCTION {s}.{fn}()')
    editor.execute(f'CREATE CONSTRAINT TRIGGER trade_collection_complete AFTER INSERT ON {s}.wholesale_tradecollection DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.trade_collection_complete()')
    for signature in FUNCTIONS:editor.execute(f'REVOKE ALL ON FUNCTION {s}.{signature} FROM PUBLIC')


def uninstall(apps,editor):
    if apps.get_model('wholesale','TradeCollection').objects.using(editor.connection.alias).exists():raise RuntimeError('Retained collections forbid downgrade')
    s=editor.quote_name(editor.connection.schema_name);definition=import_module('inventory.migrations.0031_stockmovement_purchase_line_and_more').definition
    text=definition(editor,'finance_validate_journal()')
    for old,new in reversed(patches(s)):
        if text.count(new)!=1:raise RuntimeError('Unexpected collection reverse prerequisite')
        text=text.replace(new,old,1)
    editor.execute(text,params=None)
    old=import_module('wholesale.migrations._invoice_guards').SQL
    old=old[old.index('CREATE FUNCTION {s}.trade_credit_status'):old.index('CREATE FUNCTION {s}.trade_invoice_totals')]
    editor.execute(old.replace('CREATE FUNCTION','CREATE OR REPLACE FUNCTION',1).format(s=s),params=None)
    for table,names in (('wholesale_tradecollection',('trade_collection_guard','trade_collection_truncate','trade_collection_complete')),
      ('wholesale_tradeinvoice',('trade_collection_invoice_fence',)),('finance_journalentry',('trade_collection_header_guard',))):
        for name in names:editor.execute(f'DROP TRIGGER {name} ON {s}.{table}')
    for signature in reversed(FUNCTIONS):editor.execute(f'DROP FUNCTION {s}.{signature}')
    pending(apps,editor)
