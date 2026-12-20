from django.db import migrations

SQL=r'''
CREATE FUNCTION {s}.purchasing_payment_net(target uuid) RETURNS numeric
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog AS $$
 SELECT coalesce(sum(p.amount),0) FROM {s}.purchasing_supplierpayment p
 WHERE p.invoice_id=target AND p.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.purchasing_supplierpayment r WHERE r.reverses_id=p.id)
$$;
CREATE FUNCTION {s}.purchasing_payment_funds(branch uuid,account uuid,day date) RETURNS numeric
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog AS $$
 SELECT coalesce(sum(l.debit-l.credit),0) FROM {s}.finance_journalline l JOIN {s}.finance_journalentry j ON j.id=l.entry_id
 WHERE l.account_id=account AND j.branch_id=branch AND j.entry_date<=day
$$;
CREATE FUNCTION {s}.purchasing_payment_account(target uuid) RETURNS jsonb
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE a {s}.finance_account%ROWTYPE;valid boolean;
BEGIN
 SELECT * INTO a FROM {s}.finance_account WHERE id=target;
 IF NOT FOUND OR NOT a.active OR a.is_group THEN RAISE EXCEPTION 'payment account unavailable' USING ERRCODE='23514';END IF;
 WITH RECURSIVE tree AS (SELECT id,parent_id,is_group,kind,active,0 AS depth FROM {s}.finance_account WHERE id=a.id
 UNION ALL SELECT p.id,p.parent_id,p.is_group,p.kind,p.active,t.depth+1 FROM {s}.finance_account p JOIN tree t ON p.id=t.parent_id WHERE t.depth<8)
 SELECT bool_and(active AND kind=a.kind AND (depth=0 OR is_group)) AND max(depth)<8 AND count(*) FILTER(WHERE parent_id IS NULL)=1 INTO valid FROM tree;
 IF NOT coalesce(valid,false) THEN RAISE EXCEPTION 'payment account ancestry invalid' USING ERRCODE='23514';END IF;
 RETURN jsonb_build_object('id',a.id::text,'code',a.code,'name',a.name,'kind',a.kind,'normal_side',a.normal_side,'is_group',a.is_group,
  'active',a.active,'version',a.version,'path',a.path,'depth',a.depth,'parent_id',a.parent_id::text);
END $$;
CREATE FUNCTION {s}.purchasing_guard_supplier_payment() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE p {s}.purchasing_purchaseinvoice%ROWTYPE;src {s}.purchasing_supplierpaymentsourcerevision%ROWTYPE;
 orig {s}.purchasing_supplierpayment%ROWTYPE;payable jsonb;bank jsonb;expected jsonb;remaining numeric;funds numeric;company uuid;latest uuid;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'supplier payment history immutable' USING ERRCODE='23514';END IF;
 PERFORM 1 FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'supplier payment access fence required' USING ERRCODE='23514';END IF;
 SELECT id INTO company FROM public.directory_company WHERE schema_name=TG_TABLE_SCHEMA AND state='ready';
 IF company IS NULL OR NOT EXISTS(SELECT 1 FROM {s}.access_roleassignment r JOIN {s}.identity_user u ON u.id=r.user_id
  JOIN {s}.access_branchaccess ba ON ba.user_id=u.id JOIN {s}.access_branch b ON b.id=ba.branch_id
  WHERE r.role_id IN('owner','accountant') AND r.branch_id IS NULL AND r.active AND u.id=NEW.created_by_id AND u.is_active
    AND ba.branch_id=NEW.branch_id AND ba.active AND b.active)
 THEN RAISE EXCEPTION 'supplier payment current financial actor required' USING ERRCODE='23514';END IF;
 SELECT * INTO p FROM {s}.purchasing_purchaseinvoice WHERE id=NEW.invoice_id AND branch_id=NEW.branch_id;
 IF p.id IS NULL OR p.reverses_id IS NOT NULL OR p.total<=0 OR p.invoice_date>NEW.entry_date
  OR EXISTS(SELECT 1 FROM {s}.purchasing_purchaseinvoice WHERE reverses_id=p.id)
  OR NEW.entry_date<>(statement_timestamp() AT TIME ZONE 'Asia/Riyadh')::date
  OR NOT EXISTS(SELECT 1 FROM {s}.finance_accountingperiod WHERE id=NEW.period_id AND state='open' AND starts_on<=NEW.entry_date AND ends_on>=NEW.entry_date)
 THEN RAISE EXCEPTION 'supplier payment invoice date period invalid' USING ERRCODE='23514';END IF;
 IF NEW.amount<=0 OR btrim(NEW.reference)='' OR btrim(NEW.reason)='' OR NEW.operation_key='00000000-0000-0000-0000-000000000000'::uuid
  OR NEW.payload_digest !~ '^[0-9a-f]{{64}}$'
  OR NEW.normalized_reference IS DISTINCT FROM btrim(regexp_replace(upper(normalize(NEW.reference,NFKC)),'[[:space:]]+',' ','g'))
 THEN RAISE EXCEPTION 'supplier payment amount intent reference invalid' USING ERRCODE='23514';END IF;
 payable={s}.purchasing_payment_account(NEW.payable_account_id);bank={s}.purchasing_payment_account(NEW.source_account_id);
 IF payable->>'kind'<>'liability' OR payable->>'normal_side'<>'credit' OR bank->>'kind'<>'asset' OR bank->>'normal_side'<>'debit'
 THEN RAISE EXCEPTION 'supplier payment account roles invalid' USING ERRCODE='23514';END IF;
 remaining=p.total-{s}.purchasing_payment_net(p.id);
 funds={s}.purchasing_payment_funds(NEW.branch_id,NEW.source_account_id,NEW.entry_date);
 IF NEW.outstanding_before IS DISTINCT FROM remaining OR NEW.funds_before IS DISTINCT FROM funds
 THEN RAISE EXCEPTION 'supplier payment stale balances' USING ERRCODE='23514';END IF;
 IF NEW.reverses_id IS NULL THEN
  SELECT * INTO src FROM {s}.purchasing_supplierpaymentsourcerevision WHERE id=NEW.source_id;
  SELECT id INTO latest FROM {s}.purchasing_supplierpaymentsourcerevision WHERE branch_id=NEW.branch_id AND source_kind=src.source_kind ORDER BY version DESC LIMIT 1;
  IF src.id IS NULL OR src.id<>latest OR src.state<>'configured' OR src.branch_id<>NEW.branch_id OR src.account_id<>NEW.source_account_id
   OR src.snapshot->'account' IS DISTINCT FROM bank OR NEW.amount>remaining OR NEW.amount>funds
   OR NOT EXISTS(SELECT 1 FROM {s}.suppliers_supplier WHERE id=p.supplier_id AND data->'active'='true'::jsonb)
   OR (SELECT count(*) FROM {s}.finance_journalline l JOIN {s}.finance_journalentry j ON j.id=l.entry_id WHERE j.purchase_id=p.id AND l.credit>0)<>1
   OR NOT EXISTS(SELECT 1 FROM {s}.finance_journalline l JOIN {s}.finance_journalentry j ON j.id=l.entry_id
    WHERE j.purchase_id=p.id AND l.account_id=NEW.payable_account_id AND l.credit=p.total AND l.debit=0)
  THEN RAISE EXCEPTION 'supplier payment source funds outstanding invalid' USING ERRCODE='23514';END IF;
  expected=jsonb_build_object('schema',1,'company_id',company::text,'source',src.snapshot,'payable',payable,
    'invoice_reference',p.reference,'supplier_name',p.data->'supplier'->>'name');
 ELSE
  SELECT * INTO orig FROM {s}.purchasing_supplierpayment WHERE id=NEW.reverses_id;
  IF orig.id IS NULL OR orig.reverses_id IS NOT NULL OR orig.entry_date>NEW.entry_date
   OR EXISTS(SELECT 1 FROM {s}.purchasing_supplierpayment WHERE reverses_id=orig.id)
   OR ROW(NEW.invoice_id,NEW.branch_id,NEW.source_id,NEW.source_account_id,NEW.payable_account_id,NEW.amount)
     IS DISTINCT FROM ROW(orig.invoice_id,orig.branch_id,orig.source_id,orig.source_account_id,orig.payable_account_id,orig.amount)
   OR NOT EXISTS(SELECT 1 FROM {s}.finance_journalentry WHERE supplier_payment_id=orig.id)
  THEN RAISE EXCEPTION 'supplier payment original correction required' USING ERRCODE='23514';END IF;
  expected=orig.snapshot;
 END IF;
 IF NEW.snapshot IS DISTINCT FROM expected THEN RAISE EXCEPTION 'supplier payment saved snapshot invalid' USING ERRCODE='23514';END IF;
 NEW.transaction_id=pg_current_xact_id()::text;
 RETURN NEW;
END $$;
CREATE FUNCTION {s}.purchasing_assert_supplier_payment_journal(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE j {s}.finance_journalentry%ROWTYPE;p {s}.purchasing_supplierpayment%ROWTYPE;original_entry uuid;
BEGIN
 SELECT * INTO j FROM {s}.finance_journalentry WHERE id=target;
 SELECT * INTO p FROM {s}.purchasing_supplierpayment WHERE id=j.supplier_payment_id;
 IF p.id IS NULL OR j.branch_id<>p.branch_id OR j.period_id<>p.period_id OR j.entry_date<>p.entry_date OR j.created_by_id<>p.created_by_id
  OR j.total_debit<>p.amount OR j.total_credit<>p.amount OR j.reference<>p.reference OR j.description<>p.reason OR j.currency<>'SAR'
  OR num_nonnulls(j.draft_id,j.revision_id,j.invoice_id,j.payment_id,j.sale_return_id,j.cost_opening_id,j.cost_delivery_id,j.cost_return_id,
    j.cost_issue_id,j.cost_transfer_id,j.transfer_side,j.cost_count_id,j.purchase_id)<>0
  OR (SELECT count(*) FROM {s}.finance_journalline WHERE entry_id=j.id)<>2
 THEN RAISE EXCEPTION 'supplier payment exact journal required' USING ERRCODE='23514';END IF;
 IF p.reverses_id IS NULL THEN
  IF j.reverses_id IS NOT NULL OR NOT EXISTS(SELECT 1 FROM {s}.finance_journalline WHERE entry_id=j.id AND position=1
      AND account_id=p.payable_account_id AND debit=p.amount AND credit=0 AND account_snapshot=p.snapshot->'payable')
   OR NOT EXISTS(SELECT 1 FROM {s}.finance_journalline WHERE entry_id=j.id AND position=2
      AND account_id=p.source_account_id AND debit=0 AND credit=p.amount AND account_snapshot=p.snapshot->'source'->'account')
  THEN RAISE EXCEPTION 'supplier payment exact debit credit required' USING ERRCODE='23514';END IF;
 ELSE
  SELECT id INTO original_entry FROM {s}.finance_journalentry WHERE supplier_payment_id=p.reverses_id;
  IF original_entry IS NULL OR j.reverses_id IS DISTINCT FROM original_entry OR EXISTS(SELECT 1 FROM {s}.finance_journalline l WHERE l.entry_id=j.id
    AND NOT EXISTS(SELECT 1 FROM {s}.finance_journalline o WHERE o.entry_id=original_entry AND o.position=l.position AND o.account_id=l.account_id
       AND o.debit=l.credit AND o.credit=l.debit AND o.account_snapshot=l.account_snapshot))
  THEN RAISE EXCEPTION 'supplier payment exact saved inverse journal required' USING ERRCODE='23514';END IF;
 END IF;
 IF (SELECT count(*) FROM {s}.finance_journaloperation WHERE entry_id=j.id)<>1 OR NOT EXISTS(SELECT 1 FROM {s}.finance_journaloperation
   WHERE entry_id=j.id AND created_by_id=p.created_by_id AND reason=p.reason AND payload_digest=p.payload_digest
    AND kind=(CASE WHEN p.reverses_id IS NULL THEN 'supplier_paid' ELSE 'supplier_pay_rev' END))
  OR (SELECT count(*) FROM {s}.access_auditevent WHERE target_id=p.id::text AND actor_id=p.created_by_id
    AND action=(CASE WHEN p.reverses_id IS NULL THEN 'supplier_payment.posted' ELSE 'supplier_payment.reversed' END))<>1
 THEN RAISE EXCEPTION 'supplier payment operation audit required' USING ERRCODE='23514';END IF;
END $$;
CREATE FUNCTION {s}.purchasing_complete_supplier_payment() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE j uuid;direction integer;remaining numeric;total numeric;actual_funds numeric;
BEGIN
 IF NEW.transaction_id<>pg_current_xact_id()::text THEN RAISE EXCEPTION 'supplier payment native transaction required' USING ERRCODE='23514';END IF;
 SELECT id INTO j FROM {s}.finance_journalentry WHERE supplier_payment_id=NEW.id;
 IF j IS NULL THEN RAISE EXCEPTION 'supplier payment journal missing' USING ERRCODE='23514';END IF;
 PERFORM {s}.purchasing_assert_supplier_payment_journal(j);
 direction=CASE WHEN NEW.reverses_id IS NULL THEN 1 ELSE -1 END;
 SELECT p.total INTO total FROM {s}.purchasing_purchaseinvoice p WHERE p.id=NEW.invoice_id;
 remaining=total-{s}.purchasing_payment_net(NEW.invoice_id);
 actual_funds={s}.purchasing_payment_funds(NEW.branch_id,NEW.source_account_id,NEW.entry_date);
 IF remaining<>NEW.outstanding_before-direction*NEW.amount OR remaining<0 OR remaining>total
  OR actual_funds<>NEW.funds_before-direction*NEW.amount OR (direction=1 AND actual_funds<0)
 THEN RAISE EXCEPTION 'supplier payment funds allocation effects incomplete' USING ERRCODE='23514';END IF;
 RETURN NULL;
END $$;
CREATE FUNCTION {s}.purchasing_require_unpaid_inverse() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 IF NEW.reverses_id IS NOT NULL THEN
  PERFORM 1 FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
  IF {s}.purchasing_payment_net(NEW.reverses_id)>0 THEN RAISE EXCEPTION 'correct supplier payments before purchase inverse' USING ERRCODE='23514';END IF;
 END IF;RETURN NEW;
END $$;
CREATE TRIGGER purchasing_payment_immutable BEFORE INSERT OR UPDATE OR DELETE ON {s}.purchasing_supplierpayment
 FOR EACH ROW EXECUTE FUNCTION {s}.purchasing_guard_supplier_payment();
CREATE TRIGGER purchasing_payment_truncate BEFORE TRUNCATE ON {s}.purchasing_supplierpayment
 FOR EACH STATEMENT EXECUTE FUNCTION {s}.purchasing_guard_supplier_payment();
CREATE CONSTRAINT TRIGGER purchasing_payment_complete AFTER INSERT ON {s}.purchasing_supplierpayment
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.purchasing_complete_supplier_payment();
CREATE TRIGGER purchasing_payment_purchase_inverse BEFORE INSERT ON {s}.purchasing_purchaseinvoice
 FOR EACH ROW EXECUTE FUNCTION {s}.purchasing_require_unpaid_inverse();
'''

FUNCTIONS=('purchasing_payment_net(uuid)','purchasing_payment_funds(uuid,uuid,date)','purchasing_payment_account(uuid)',
 'purchasing_guard_supplier_payment()','purchasing_assert_supplier_payment_journal(uuid)',
 'purchasing_complete_supplier_payment()','purchasing_require_unpaid_inverse()')

def install(apps,editor):
    if apps.get_model('purchasing','SupplierPayment').objects.using(editor.connection.alias).exists():
        raise RuntimeError('Unproved supplier payment history before native activation.')
    s=editor.quote_name(editor.connection.schema_name)
    editor.execute(SQL.format(s=s),params=None)
    for signature in FUNCTIONS:editor.execute(f'REVOKE ALL ON FUNCTION {s}.{signature} FROM PUBLIC')
    editor.execute(f'SELECT {s}.purchasing_assert_supplier_payment_journal(id) FROM {s}.finance_journalentry WHERE supplier_payment_id IS NOT NULL')
    with editor.connection.cursor() as c:
        c.execute(f'SELECT count(*) FROM {s}.purchasing_supplierpayment p WHERE NOT EXISTS(SELECT 1 FROM {s}.finance_journalentry j WHERE j.supplier_payment_id=p.id)')
        if c.fetchone()[0]:raise RuntimeError('Unproved supplier payment history cannot be upgraded.')

def uninstall(apps,editor):
    if apps.get_model('purchasing','SupplierPayment').objects.using(editor.connection.alias).exists():
        raise RuntimeError('Retained supplier payments forbid lossy native downgrade.')
    s=editor.quote_name(editor.connection.schema_name)
    for table,trigger in [('purchasing_supplierpayment','purchasing_payment_immutable'),('purchasing_supplierpayment','purchasing_payment_truncate'),
        ('purchasing_supplierpayment','purchasing_payment_complete'),('purchasing_purchaseinvoice','purchasing_payment_purchase_inverse')]:
        editor.execute(f'DROP TRIGGER {trigger} ON {s}.{table}')
    for signature in reversed(FUNCTIONS):editor.execute(f'DROP FUNCTION {s}.{signature}')

class Migration(migrations.Migration):
    dependencies=[('purchasing','0006_supplier_settlement'),('finance','0022_supplier_settlement')]
    operations=[migrations.RunPython(install,uninstall)]
