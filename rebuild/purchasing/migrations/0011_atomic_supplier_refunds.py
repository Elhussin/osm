from importlib import import_module
from django.db import migrations

SQL=r'''
CREATE FUNCTION {s}.purchasing_refund_net(target uuid) RETURNS numeric
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog AS $$
 SELECT coalesce(sum(p.amount),0) FROM {s}.purchasing_supplierpayment p WHERE p.invoice_id=target AND p.purpose='refund'
 AND p.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.purchasing_supplierpayment r WHERE r.reverses_id=p.id)
$$;

CREATE FUNCTION {s}.purchasing_prepare_refund(packet jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE r {s}.purchasing_supplierpayment%ROWTYPE;p {s}.purchasing_purchaseinvoice%ROWTYPE;
 orig {s}.purchasing_supplierpayment%ROWTYPE;src {s}.purchasing_supplierpaymentsourcerevision%ROWTYPE;
 company uuid;latest uuid;credit numeric;funds numeric;payable jsonb;bank jsonb;expected jsonb;
BEGIN
 r=jsonb_populate_record(NULL::{s}.purchasing_supplierpayment,packet);
 PERFORM 1 FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'refund access fence required' USING ERRCODE='23514';END IF;
 SELECT id INTO company FROM public.directory_company WHERE schema_name={schema_literal} AND state='ready';
 IF company IS NULL OR NOT EXISTS(SELECT 1 FROM {s}.access_roleassignment ra JOIN {s}.identity_user u ON u.id=ra.user_id
 JOIN {s}.access_branchaccess ba ON ba.user_id=u.id JOIN {s}.access_branch br ON br.id=ba.branch_id
 WHERE ra.role_id IN('owner','accountant') AND ra.branch_id IS NULL AND ra.active AND u.id=r.created_by_id AND u.is_active
 AND ba.branch_id=r.branch_id AND ba.active AND br.active)
 THEN RAISE EXCEPTION 'current refund financial actor required' USING ERRCODE='23514';END IF;
 SELECT * INTO p FROM {s}.purchasing_purchaseinvoice WHERE id=r.invoice_id AND branch_id=r.branch_id;
 IF r.purpose<>'refund' OR p.id IS NULL OR p.reverses_id IS NOT NULL OR p.total<=0 OR p.invoice_date>r.entry_date
 OR EXISTS(SELECT 1 FROM {s}.purchasing_purchaseinvoice WHERE reverses_id=p.id)
 OR r.entry_date<>(statement_timestamp() AT TIME ZONE 'Asia/Riyadh')::date
 OR NOT EXISTS(SELECT 1 FROM {s}.finance_accountingperiod WHERE id=r.period_id AND state='open' AND starts_on<=r.entry_date AND ends_on>=r.entry_date)
 THEN RAISE EXCEPTION 'refund original invoice period required' USING ERRCODE='23514';END IF;
 IF r.amount<=0 OR btrim(r.reference)='' OR btrim(r.reason)='' OR r.operation_key='00000000-0000-0000-0000-000000000000'::uuid
 OR r.payload_digest !~ '^[0-9a-f]{{64}}$'
 OR r.normalized_reference IS DISTINCT FROM btrim(regexp_replace(upper(normalize(r.reference,NFKC)),'[[:space:]]+',' ','g'))
 THEN RAISE EXCEPTION 'refund amount reference intent invalid' USING ERRCODE='23514';END IF;
 payable={s}.purchasing_payment_account(r.payable_account_id);bank={s}.purchasing_payment_account(r.source_account_id);
 IF payable->>'kind'<>'liability' OR payable->>'normal_side'<>'credit' OR bank->>'kind'<>'asset' OR bank->>'normal_side'<>'debit'
 OR r.payable_account_id=r.source_account_id THEN RAISE EXCEPTION 'refund account roles invalid' USING ERRCODE='23514';END IF;
 credit=greatest({s}.purchasing_payment_net(p.id)+{s}.purchasing_return_net(p.id)-p.total-{s}.purchasing_refund_net(p.id),0);
 funds={s}.purchasing_payment_funds(r.branch_id,r.source_account_id,r.entry_date);
 IF r.funds_before IS DISTINCT FROM funds OR r.outstanding_before<>0 THEN RAISE EXCEPTION 'refund stale funds or obligation' USING ERRCODE='23514';END IF;
 IF r.reverses_id IS NULL THEN
  SELECT * INTO src FROM {s}.purchasing_supplierpaymentsourcerevision WHERE id=r.source_id;
  SELECT id INTO latest FROM {s}.purchasing_supplierpaymentsourcerevision WHERE branch_id=r.branch_id AND source_kind=src.source_kind ORDER BY version DESC LIMIT 1;
  IF src.id IS NULL OR src.id<>latest OR src.state<>'configured' OR src.branch_id<>r.branch_id OR src.account_id<>r.source_account_id
   OR src.snapshot->'account' IS DISTINCT FROM bank OR r.amount>credit
   OR NOT EXISTS(SELECT 1 FROM {s}.suppliers_supplier WHERE id=p.supplier_id AND data->'active'='true'::jsonb)
   OR (SELECT count(*) FROM {s}.finance_journalline l JOIN {s}.finance_journalentry j ON j.id=l.entry_id WHERE j.purchase_id=p.id AND l.credit>0)<>1
   OR NOT EXISTS(SELECT 1 FROM {s}.finance_journalline l JOIN {s}.finance_journalentry j ON j.id=l.entry_id
     WHERE j.purchase_id=p.id AND l.account_id=r.payable_account_id AND l.credit=p.total AND l.debit=0)
  THEN RAISE EXCEPTION 'refund configured destination or retained credit invalid' USING ERRCODE='23514';END IF;
  expected=jsonb_build_object('schema',1,'purpose','refund','company_id',company::text,'source',src.snapshot,'payable',payable,
   'invoice_reference',p.reference,'supplier_name',p.data->'supplier'->>'name');
 ELSE
  SELECT * INTO orig FROM {s}.purchasing_supplierpayment WHERE id=r.reverses_id;
  IF orig.id IS NULL OR orig.purpose<>'refund' OR orig.reverses_id IS NOT NULL OR orig.entry_date>r.entry_date OR r.amount>funds
   OR EXISTS(SELECT 1 FROM {s}.purchasing_supplierpayment WHERE reverses_id=orig.id)
   OR ROW(r.invoice_id,r.branch_id,r.source_id,r.source_account_id,r.payable_account_id,r.amount)
      IS DISTINCT FROM ROW(orig.invoice_id,orig.branch_id,orig.source_id,orig.source_account_id,orig.payable_account_id,orig.amount)
   OR NOT EXISTS(SELECT 1 FROM {s}.finance_journalentry WHERE supplier_payment_id=orig.id)
  THEN RAISE EXCEPTION 'refund saved correction or sufficient destination funds required' USING ERRCODE='23514';END IF;
  expected=orig.snapshot;
 END IF;
 IF r.snapshot IS DISTINCT FROM expected THEN RAISE EXCEPTION 'refund saved account snapshot invalid' USING ERRCODE='23514';END IF;
 r.credit_before=credit;r.transaction_id=pg_current_xact_id()::text;
 RETURN to_jsonb(r);
END $$;

CREATE FUNCTION {s}.purchasing_assert_refund_journal(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE j {s}.finance_journalentry%ROWTYPE;r {s}.purchasing_supplierpayment%ROWTYPE;original_entry uuid;
BEGIN
 SELECT * INTO j FROM {s}.finance_journalentry WHERE id=target;
 SELECT * INTO r FROM {s}.purchasing_supplierpayment WHERE id=j.supplier_payment_id;
 IF r.id IS NULL OR r.purpose<>'refund' OR j.branch_id<>r.branch_id OR j.period_id<>r.period_id OR j.entry_date<>r.entry_date
 OR j.created_by_id<>r.created_by_id OR j.total_debit<>r.amount OR j.total_credit<>r.amount OR j.reference<>r.reference OR j.description<>r.reason
 OR (SELECT count(*) FROM {s}.finance_journalline WHERE entry_id=j.id)<>2
 THEN RAISE EXCEPTION 'refund exact typed journal required' USING ERRCODE='23514';END IF;
 IF r.reverses_id IS NULL THEN
  IF j.reverses_id IS NOT NULL OR NOT EXISTS(SELECT 1 FROM {s}.finance_journalline WHERE entry_id=j.id AND position=1
   AND account_id=r.source_account_id AND debit=r.amount AND credit=0 AND account_snapshot=r.snapshot->'source'->'account')
   OR NOT EXISTS(SELECT 1 FROM {s}.finance_journalline WHERE entry_id=j.id AND position=2
   AND account_id=r.payable_account_id AND debit=0 AND credit=r.amount AND account_snapshot=r.snapshot->'payable')
  THEN RAISE EXCEPTION 'refund exact destination debit and payable credit required' USING ERRCODE='23514';END IF;
 ELSE
  SELECT id INTO original_entry FROM {s}.finance_journalentry WHERE supplier_payment_id=r.reverses_id;
  IF original_entry IS NULL OR j.reverses_id IS DISTINCT FROM original_entry OR EXISTS(SELECT 1 FROM {s}.finance_journalline l WHERE l.entry_id=j.id
   AND NOT EXISTS(SELECT 1 FROM {s}.finance_journalline o WHERE o.entry_id=original_entry AND o.position=l.position AND o.account_id=l.account_id
    AND o.debit=l.credit AND o.credit=l.debit AND o.account_snapshot=l.account_snapshot))
  THEN RAISE EXCEPTION 'refund exact saved inverse journal required' USING ERRCODE='23514';END IF;
 END IF;
 IF (SELECT count(*) FROM {s}.finance_journaloperation WHERE entry_id=j.id)<>1 OR NOT EXISTS(SELECT 1 FROM {s}.finance_journaloperation
  WHERE entry_id=j.id AND created_by_id=r.created_by_id AND reason=r.reason AND payload_digest=r.payload_digest
  AND kind=(CASE WHEN r.reverses_id IS NULL THEN 'supplier_refunded' ELSE 'supplier_refund_rev' END))
 OR (SELECT count(*) FROM {s}.access_auditevent WHERE target_id=r.id::text AND actor_id=r.created_by_id
  AND action=(CASE WHEN r.reverses_id IS NULL THEN 'supplier_refund.posted' ELSE 'supplier_refund.reversed' END))<>1
 THEN RAISE EXCEPTION 'refund operation and audit required' USING ERRCODE='23514';END IF;
END $$;

CREATE FUNCTION {s}.purchasing_complete_refund(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE r {s}.purchasing_supplierpayment%ROWTYPE;p {s}.purchasing_purchaseinvoice%ROWTYPE;j uuid;d integer;credit numeric;funds numeric;
BEGIN
 SELECT * INTO r FROM {s}.purchasing_supplierpayment WHERE id=target;
 SELECT * INTO p FROM {s}.purchasing_purchaseinvoice WHERE id=r.invoice_id;
 SELECT id INTO j FROM {s}.finance_journalentry WHERE supplier_payment_id=r.id;
 IF r.id IS NULL OR r.purpose<>'refund' OR r.transaction_id<>pg_current_xact_id()::text OR j IS NULL
 THEN RAISE EXCEPTION 'refund current complete source required' USING ERRCODE='23514';END IF;
 PERFORM {s}.purchasing_assert_refund_journal(j);
 d=CASE WHEN r.reverses_id IS NULL THEN 1 ELSE -1 END;
 credit={s}.purchasing_payment_net(p.id)+{s}.purchasing_return_net(p.id)-p.total-{s}.purchasing_refund_net(p.id);
 funds={s}.purchasing_payment_funds(r.branch_id,r.source_account_id,r.entry_date);
 IF credit<0 OR credit<>r.credit_before-d*r.amount OR funds<>r.funds_before+d*r.amount OR (d=-1 AND funds<0)
 THEN RAISE EXCEPTION 'refund exact credit and destination effects incomplete' USING ERRCODE='23514';END IF;
END $$;
'''


def patches(s):
    guard_start=" IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'supplier payment history immutable' USING ERRCODE='23514';END IF;"
    remaining=f'remaining=greatest(p.total-{s}.purchasing_payment_net(p.id)-{s}.purchasing_return_net(p.id),0);'
    return {
        'purchasing_payment_net(uuid)': [('WHERE p.invoice_id=target AND p.reverses_id', "WHERE p.purpose='payment' AND p.invoice_id=target AND p.reverses_id")],
        'purchasing_guard_supplier_payment()': [
            (guard_start,guard_start+f"\n IF NEW.purpose='refund' THEN NEW=jsonb_populate_record(NEW,{s}.purchasing_prepare_refund(to_jsonb(NEW)));RETURN NEW;END IF;"),
            (remaining,f'''remaining=greatest(p.total-{s}.purchasing_payment_net(p.id)-{s}.purchasing_return_net(p.id)+{s}.purchasing_refund_net(p.id),0);
 NEW.credit_before=greatest({s}.purchasing_payment_net(p.id)+{s}.purchasing_return_net(p.id)-p.total-{s}.purchasing_refund_net(p.id),0);
 IF NEW.reverses_id IS NOT NULL AND {s}.purchasing_refund_net(p.id)>greatest({s}.purchasing_payment_net(p.id)+{s}.purchasing_return_net(p.id)-NEW.amount-p.total,0)
 THEN RAISE EXCEPTION 'correct dependent refunds before payment correction' USING ERRCODE='23514';END IF;'''),
            ('ROW(NEW.invoice_id,NEW.branch_id,','ROW(NEW.purpose,NEW.invoice_id,NEW.branch_id,'),
            ('ROW(orig.invoice_id,orig.branch_id,','ROW(orig.purpose,orig.invoice_id,orig.branch_id,')],
        'purchasing_assert_supplier_payment_journal(uuid)': [
            (' SELECT * INTO p FROM '+s+'.purchasing_supplierpayment WHERE id=j.supplier_payment_id;',
             ' SELECT * INTO p FROM '+s+'.purchasing_supplierpayment WHERE id=j.supplier_payment_id;'+f"\n IF p.purpose='refund' THEN PERFORM {s}.purchasing_assert_refund_journal(target);RETURN;END IF;")],
        'purchasing_complete_supplier_payment()': [
            ('BEGIN\n','BEGIN\n'+f" IF NEW.purpose='refund' THEN PERFORM {s}.purchasing_complete_refund(NEW.id);RETURN NULL;END IF;\n"),
            (f'greatest(remaining-{s}.purchasing_return_net(NEW.invoice_id)+direction*NEW.amount,0)',
             f'greatest(remaining-{s}.purchasing_return_net(NEW.invoice_id)+{s}.purchasing_refund_net(NEW.invoice_id)+direction*NEW.amount,0)')],
        'purchasing_guard_return()': [
            (f' NEW.paid_before={s}.purchasing_payment_net(p.id);',f''' IF NEW.reverses_id IS NOT NULL AND {s}.purchasing_refund_net(p.id)>greatest({s}.purchasing_payment_net(p.id)+{s}.purchasing_return_net(p.id)-NEW.total-p.total,0)
 THEN RAISE EXCEPTION 'correct dependent refunds before return correction' USING ERRCODE='23514';END IF;
 NEW.paid_before={s}.purchasing_payment_net(p.id);''')],
    }


FUNCTIONS=('purchasing_refund_net(uuid)','purchasing_prepare_refund(jsonb)','purchasing_assert_refund_journal(uuid)','purchasing_complete_refund(uuid)')


def install(apps,editor):
    if apps.get_model('purchasing','SupplierPayment').objects.using(editor.connection.alias).filter(purpose='refund').exists():
        raise RuntimeError('Unproved refund source before native activation')
    s=editor.quote_name(editor.connection.schema_name)
    schema_literal="'"+editor.connection.schema_name.replace("'","''")+"'"
    editor.execute(SQL.format(s=s,schema_literal=schema_literal),params=None)
    definition=import_module('inventory.migrations.0031_stockmovement_purchase_line_and_more').definition
    for signature,changes in patches(s).items():
        text=definition(editor,signature)
        for old,new in changes:
            if text.count(old)!=1:raise RuntimeError('Unexpected refund prerequisite '+signature+' '+old[:60])
            text=text.replace(old,new,1)
        editor.execute(text,params=None)
    for signature in FUNCTIONS:editor.execute(f'REVOKE ALL ON FUNCTION {s}.{signature} FROM PUBLIC')
    editor.execute(f'DROP TRIGGER purchasing_refund_pending ON {s}.purchasing_supplierpayment')
    editor.execute(f'DROP FUNCTION {s}.purchasing_refund_pending()')


def uninstall(apps,editor):
    if apps.get_model('purchasing','SupplierPayment').objects.using(editor.connection.alias).filter(purpose='refund').exists():
        raise RuntimeError('Retained supplier refunds forbid lossy downgrade')
    s=editor.quote_name(editor.connection.schema_name)
    definition=import_module('inventory.migrations.0031_stockmovement_purchase_line_and_more').definition
    for signature,changes in reversed(list(patches(s).items())):
        text=definition(editor,signature)
        for old,new in reversed(changes):
            if text.count(new)!=1:raise RuntimeError('Unexpected refund reverse prerequisite '+signature)
            text=text.replace(new,old,1)
        editor.execute(text,params=None)
    for signature in reversed(FUNCTIONS):editor.execute(f'DROP FUNCTION {s}.{signature}')
    import_module('purchasing.migrations.0010_supplier_refunds').pending_gate(apps,editor)


class Migration(migrations.Migration):
    dependencies=[('purchasing','0010_supplier_refunds'),('finance','0025_supplier_refunds')]
    operations=[migrations.RunPython(install,uninstall)]
