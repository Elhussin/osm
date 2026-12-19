from importlib import import_module

# Dedicated immutable refund protocol, based on ADR0123 financial scope checks.
SQL=r'''

CREATE FUNCTION {s}.trade_refund_net(target uuid) RETURNS numeric
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog AS $$
 SELECT coalesce(sum(c.amount),0) FROM {s}.wholesale_traderefund c WHERE c.invoice_id=target AND c.reverses_id IS NULL
 AND NOT EXISTS(SELECT 1 FROM {s}.wholesale_traderefund x WHERE x.reverses_id=c.id)
$$;

CREATE FUNCTION {s}.trade_refund_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE invoice {s}.wholesale_tradeinvoice%ROWTYPE;o {s}.wholesale_tradeorder%ROWTYPE;c {s}.wholesale_creditcommitment%ROWTYPE;
 source {s}.purchasing_supplierpaymentsourcerevision%ROWTYPE;bank {s}.finance_account%ROWTYPE;ar {s}.finance_journalline%ROWTYPE;
 original {s}.wholesale_traderefund%ROWTYPE;mapping {s}.sales_postingprofilerevision%ROWTYPE;
 remaining numeric;day date:=(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Riyadh')::date;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'commercial refund immutable' USING ERRCODE='23514';END IF;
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
 THEN RAISE EXCEPTION 'current commercial refund financial scope required' USING ERRCODE='23514';END IF;
 IF NEW.refunded_on<>day OR NEW.refunded_on<invoice.issued_on OR NEW.amount<=0 OR NEW.amount::text IN('NaN','Infinity','-Infinity')
  OR NEW.operation_key='00000000-0000-0000-0000-000000000000'::uuid OR NEW.payload_digest !~ '^[a-f0-9]{{64}}$'
  OR btrim(NEW.reason)='' OR NEW.reason ~ '[[:cntrl:]]' OR btrim(NEW.reference)='' OR NEW.reference ~ '[[:cntrl:]]'
  OR NEW.normalized_reference IS DISTINCT FROM btrim(regexp_replace(upper(normalize(NEW.reference,NFKC)),'[[:space:]]+',' ','g'))
 THEN RAISE EXCEPTION 'commercial refund amount/reference/intent invalid' USING ERRCODE='23514';END IF;
 remaining=greatest({s}.trade_collection_net(invoice.id)+{s}.trade_return_net(invoice.id)-invoice.payable-{s}.trade_refund_net(invoice.id),0);
 IF NEW.funds_before IS DISTINCT FROM {s}.trade_collection_funds(NEW.bank_account_id,NEW.branch_id,day) THEN RAISE EXCEPTION 'stale refund funds' USING ERRCODE='23514';END IF;
 IF NEW.credit_before IS DISTINCT FROM remaining THEN RAISE EXCEPTION 'stale commercial refund open amount' USING ERRCODE='23514';END IF;
 IF NEW.reverses_id IS NULL THEN
  SELECT * INTO source FROM {s}.purchasing_supplierpaymentsourcerevision WHERE branch_id=NEW.branch_id AND source_kind=NEW.source_kind ORDER BY version DESC LIMIT 1;
  SELECT * INTO bank FROM {s}.finance_account WHERE id=source.account_id;
  SELECT * INTO mapping FROM {s}.sales_postingprofilerevision WHERE id=invoice.mapping_id;
  SELECT l.* INTO ar FROM {s}.finance_journalline l JOIN {s}.finance_journalentry j ON j.id=l.entry_id
    WHERE j.trade_invoice_id=invoice.id AND l.account_id=mapping.receivable_id;
  IF NEW.amount>remaining OR NEW.amount>NEW.funds_before OR NEW.source_id IS DISTINCT FROM source.id OR source.state<>'configured'
   OR NEW.bank_account_id IS DISTINCT FROM bank.id OR bank.id IS NULL OR NOT bank.active OR bank.is_group OR bank.kind<>'asset' OR bank.normal_side<>'debit'
   OR NEW.receivable_account_id IS DISTINCT FROM ar.account_id OR NEW.bank_account_id=NEW.receivable_account_id
   OR NEW.snapshot->'receivable' IS DISTINCT FROM (ar.account_snapshot||jsonb_build_object('id',ar.account_id::text))
  THEN RAISE EXCEPTION 'commercial refund source or amount refused' USING ERRCODE='23514';END IF;
  IF NEW.snapshot->'bank' IS DISTINCT FROM jsonb_build_object('id',bank.id::text,'code',bank.code,'name',bank.name,'kind',bank.kind,'normal_side',bank.normal_side,
    'is_group',bank.is_group,'path',bank.path,'depth',bank.depth,'active',bank.active,'version',bank.version,'parent_id',bank.parent_id::text)
   OR NEW.snapshot->'bank' IS DISTINCT FROM source.snapshot->'account'
  THEN RAISE EXCEPTION 'current refund bank snapshot required' USING ERRCODE='23514';END IF;
  IF EXISTS(WITH RECURSIVE parents AS (SELECT id,parent_id,active FROM {s}.finance_account WHERE id=bank.id UNION ALL
    SELECT p.id,p.parent_id,p.active FROM {s}.finance_account p JOIN parents ancestor ON ancestor.parent_id=p.id) SELECT 1 FROM parents WHERE NOT active)
  THEN RAISE EXCEPTION 'refund source ancestor inactive' USING ERRCODE='23514';END IF;
 ELSE
  SELECT * INTO original FROM {s}.wholesale_traderefund WHERE id=NEW.reverses_id;
  IF original.id IS NULL OR original.reverses_id IS NOT NULL OR NEW.refunded_on<original.refunded_on
   OR ROW(NEW.invoice_id,NEW.branch_id,NEW.source_id,NEW.source_kind,NEW.bank_account_id,NEW.receivable_account_id,NEW.amount,NEW.reference,NEW.normalized_reference,NEW.snapshot)
    IS DISTINCT FROM ROW(original.invoice_id,original.branch_id,original.source_id,original.source_kind,original.bank_account_id,original.receivable_account_id,original.amount,original.reference,original.normalized_reference,original.snapshot)
  THEN RAISE EXCEPTION 'saved refund inverse/funds refused' USING ERRCODE='23514';END IF;
 END IF;
 IF (SELECT count(*) FROM {s}.finance_account WHERE id IN(NEW.bank_account_id,NEW.receivable_account_id) AND active AND NOT is_group)<>2
 OR EXISTS(WITH RECURSIVE parents AS (SELECT id,parent_id,active FROM {s}.finance_account WHERE id IN(NEW.bank_account_id,NEW.receivable_account_id)
   UNION SELECT p.id,p.parent_id,p.active FROM {s}.finance_account p JOIN parents child ON child.parent_id=p.id) SELECT 1 FROM parents WHERE NOT active)
 THEN RAISE EXCEPTION 'refund original accounts unavailable' USING ERRCODE='23514';END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.trade_assert_refund_journal(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE j {s}.finance_journalentry%ROWTYPE;r {s}.wholesale_traderefund%ROWTYPE;oldj {s}.finance_journalentry%ROWTYPE;
 bankline {s}.finance_journalline%ROWTYPE;arline {s}.finance_journalline%ROWTYPE;
BEGIN
 SELECT * INTO j FROM {s}.finance_journalentry WHERE id=target;
 SELECT * INTO r FROM {s}.wholesale_traderefund WHERE id=j.trade_refund_id;
 SELECT * INTO bankline FROM {s}.finance_journalline WHERE entry_id=j.id AND position=1;
 SELECT * INTO arline FROM {s}.finance_journalline WHERE entry_id=j.id AND position=2;
 IF r.id IS NULL OR j.branch_id<>r.branch_id OR j.entry_date<>r.refunded_on OR j.created_by_id<>r.created_by_id
  OR j.total_debit<>r.amount OR j.total_credit<>r.amount OR j.reference<>r.reference
  OR (SELECT count(*) FROM {s}.finance_journalline WHERE entry_id=j.id)<>2
  OR bankline.id IS NULL OR arline.id IS NULL OR bankline.account_id IS DISTINCT FROM r.bank_account_id OR arline.account_id IS DISTINCT FROM r.receivable_account_id
  OR bankline.account_snapshot IS DISTINCT FROM ((r.snapshot->'bank')-'id') OR arline.account_snapshot IS DISTINCT FROM ((r.snapshot->'receivable')-'id')
  OR j.description IS DISTINCT FROM r.reason OR bankline.description<>'' OR arline.description<>''
  OR bankline.debit<>(CASE WHEN r.reverses_id IS NULL THEN 0 ELSE r.amount END)
  OR bankline.credit<>(CASE WHEN r.reverses_id IS NULL THEN r.amount ELSE 0 END)
  OR arline.debit<>bankline.credit OR arline.credit<>bankline.debit
  OR NOT EXISTS(SELECT 1 FROM {s}.finance_accountingperiod WHERE id=j.period_id AND state<>'void' AND j.entry_date BETWEEN starts_on AND ends_on)
 THEN RAISE EXCEPTION 'commercial refund exact journal mismatch' USING ERRCODE='23514';END IF;
 IF r.reverses_id IS NULL THEN
  IF j.reverses_id IS NOT NULL THEN RAISE EXCEPTION 'forward receipt cannot be inverse' USING ERRCODE='23514';END IF;
 ELSE
  SELECT * INTO oldj FROM {s}.finance_journalentry WHERE trade_refund_id=r.reverses_id;
  IF j.reverses_id IS DISTINCT FROM oldj.id THEN RAISE EXCEPTION 'saved refund journal inverse required' USING ERRCODE='23514';END IF;
 END IF;
 IF (SELECT count(*) FROM {s}.finance_journaloperation WHERE entry_id=j.id AND created_by_id=r.created_by_id AND payload_digest=r.payload_digest AND reason=r.reason
  AND kind=CASE WHEN r.reverses_id IS NULL THEN 'trade_refunded' ELSE 'trade_refund_rev' END AND draft_id IS NULL AND draft_version IS NULL)<>1
 THEN RAISE EXCEPTION 'refund journal operation incomplete' USING ERRCODE='23514';END IF;
END $$;

CREATE FUNCTION {s}.trade_refund_complete() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE target uuid;remaining numeric;
BEGIN
 SELECT id INTO target FROM {s}.finance_journalentry WHERE trade_refund_id=NEW.id;
 IF target IS NULL OR (SELECT count(*) FROM {s}.access_auditevent WHERE target_id=NEW.id::text AND actor_id=NEW.created_by_id
  AND action=CASE WHEN NEW.reverses_id IS NULL THEN 'trade_refund.recorded' ELSE 'trade_refund.reversed' END)<>1
 THEN RAISE EXCEPTION 'refund source/JE/audit incomplete' USING ERRCODE='23514';END IF;
 SELECT greatest({s}.trade_collection_net(id)+{s}.trade_return_net(id)-payable,0)-{s}.trade_refund_net(id) INTO remaining FROM {s}.wholesale_tradeinvoice WHERE id=NEW.invoice_id;
 IF remaining IS DISTINCT FROM NEW.credit_before+(CASE WHEN NEW.reverses_id IS NULL THEN -NEW.amount ELSE NEW.amount END)
  OR remaining<0 THEN RAISE EXCEPTION 'refund allocation incomplete' USING ERRCODE='23514';END IF;
 PERFORM {s}.trade_assert_refund_journal(target);RETURN NULL;
END $$;

CREATE FUNCTION {s}.trade_refund_invoice_fence() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 PERFORM 1 FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF NEW.reverses_id IS NOT NULL AND {s}.trade_refund_net(NEW.reverses_id)>0
 THEN RAISE EXCEPTION 'correct allocated refunds before invoice inverse' USING ERRCODE='23514';END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.trade_refund_header_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 IF NEW.trade_refund_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM {s}.finance_accountingperiod WHERE id=NEW.period_id AND state='open'
  AND NEW.entry_date BETWEEN starts_on AND ends_on)
 THEN RAISE EXCEPTION 'open period required for new refund entry' USING ERRCODE='23514';END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.trade_refund_credit_fence() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE paid numeric;returned numeric;refunded numeric;total numeric;
BEGIN
 PERFORM 1 FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 SELECT payable INTO total FROM {s}.wholesale_tradeinvoice WHERE id=NEW.invoice_id;
 paid={s}.trade_collection_net(NEW.invoice_id);returned={s}.trade_return_net(NEW.invoice_id);refunded={s}.trade_refund_net(NEW.invoice_id);
 IF refunded>greatest(paid+returned-total,0) THEN RAISE EXCEPTION 'correct customer refunds before consuming refunded credit' USING ERRCODE='23514';END IF;
 RETURN NULL;
END $$;

'''

FUNCTIONS=('trade_refund_net(uuid)','trade_refund_guard()','trade_assert_refund_journal(uuid)','trade_refund_complete()',
 'trade_refund_invoice_fence()','trade_refund_header_guard()','trade_refund_credit_fence()')


def refuse_loss(apps,editor):
    if apps.get_model('wholesale','TradeRefund').objects.using(editor.connection.alias).exists():raise RuntimeError('Retained commercial refunds forbid downgrade')


def pending(apps,editor):
    s=editor.quote_name(editor.connection.schema_name)
    editor.execute(f"CREATE FUNCTION {s}.trade_refund_pending() RETURNS trigger LANGUAGE plpgsql AS $$BEGIN RAISE EXCEPTION 'refund writer not installed';END$$")
    editor.execute(f'CREATE TRIGGER trade_refund_pending BEFORE INSERT OR UPDATE OR DELETE ON {s}.wholesale_traderefund FOR EACH ROW EXECUTE FUNCTION {s}.trade_refund_pending()')


def remove_pending(apps,editor):
    refuse_loss(apps,editor);s=editor.quote_name(editor.connection.schema_name)
    editor.execute(f'DROP TRIGGER trade_refund_pending ON {s}.wholesale_traderefund');editor.execute(f'DROP FUNCTION {s}.trade_refund_pending()')


def patches(s):
    return [('original.trade_return_id AS original_trade_return,','original.trade_refund_id AS original_trade_refund, original.trade_return_id AS original_trade_return,'),
      ('        IF NOT FOUND THEN CONTINUE; END IF;',f"        IF NOT FOUND THEN CONTINUE; END IF;\n IF item.trade_refund_id IS NOT NULL THEN PERFORM {s}.trade_assert_refund_journal(item.id);CONTINUE;END IF;\n IF item.original_trade_refund IS NOT NULL THEN RAISE EXCEPTION 'typed refund inverse required' USING ERRCODE='23514';END IF;\n")]


def patch_journal(editor,reverse=False):
    definition=import_module('inventory.migrations.0031_stockmovement_purchase_line_and_more').definition
    s=editor.quote_name(editor.connection.schema_name);text=definition(editor,'finance_validate_journal()')
    for old,new in (reversed(patches(s)) if reverse else patches(s)):
        if reverse:old,new=new,old
        if text.count(old)!=1:raise RuntimeError('Unexpected refund journal prerequisite')
        text=text.replace(old,new,1)
    editor.execute(text,params=None)


TRIGGERS=(('trade_refund_guard','INSERT OR UPDATE OR DELETE','wholesale_traderefund','trade_refund_guard','ROW'),
 ('trade_refund_truncate','TRUNCATE','wholesale_traderefund','trade_refund_guard','STATEMENT'),
 ('trade_refund_invoice_fence','INSERT','wholesale_tradeinvoice','trade_refund_invoice_fence','ROW'),
 ('trade_refund_header_guard','INSERT','finance_journalentry','trade_refund_header_guard','ROW'))


def install(apps,editor):
    s=editor.quote_name(editor.connection.schema_name);remove_pending(apps,editor);editor.execute(SQL.format(s=s),params=None);patch_journal(editor)
    for name,event,table,fn,kind in TRIGGERS:editor.execute(f'CREATE TRIGGER {name} BEFORE {event} ON {s}.{table} FOR EACH {kind} EXECUTE FUNCTION {s}.{fn}()')
    editor.execute(f'CREATE CONSTRAINT TRIGGER trade_refund_complete AFTER INSERT ON {s}.wholesale_traderefund DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.trade_refund_complete()')
    for table in ('wholesale_tradecollection','wholesale_tradereturn','wholesale_traderefund'):
        editor.execute(f'CREATE CONSTRAINT TRIGGER trade_refund_credit_fence AFTER INSERT ON {s}.{table} DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.trade_refund_credit_fence()')
    for signature in FUNCTIONS:editor.execute(f'REVOKE ALL ON FUNCTION {s}.{signature} FROM PUBLIC')


def uninstall(apps,editor):
    refuse_loss(apps,editor);s=editor.quote_name(editor.connection.schema_name);patch_journal(editor,True)
    for name,event,table,fn,kind in TRIGGERS:editor.execute(f'DROP TRIGGER {name} ON {s}.{table}')
    editor.execute(f'DROP TRIGGER trade_refund_complete ON {s}.wholesale_traderefund')
    for table in ('wholesale_tradecollection','wholesale_tradereturn','wholesale_traderefund'):editor.execute(f'DROP TRIGGER trade_refund_credit_fence ON {s}.{table}')
    for signature in reversed(FUNCTIONS):editor.execute(f'DROP FUNCTION {s}.{signature}')
    pending(apps,editor)
