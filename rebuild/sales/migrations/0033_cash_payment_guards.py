from importlib import import_module
from django.db import migrations

BASE = import_module('finance.migrations.0007_invoice_source_guards').UPDATED
UPDATED = BASE.replace('original.invoice_id AS original_invoice,',
                       'original.invoice_id AS original_invoice, original.payment_id AS original_payment,')
UPDATED = UPDATED.replace("OR (e.invoice_id IS NOT NULL AND op.kind='invoice_posted' AND op.draft_id IS NULL)",
    "OR (e.invoice_id IS NOT NULL AND op.kind='invoice_posted' AND op.draft_id IS NULL) OR (e.payment_id IS NOT NULL AND op.kind='cash_payment_posted' AND op.draft_id IS NULL)")
UPDATED = UPDATED.replace('        IF item.invoice_id IS NOT NULL THEN', '''
        IF item.payment_id IS NOT NULL THEN
            PERFORM {schema}.sales_assert_cash_payment(item.payment_id);
        END IF;
        IF item.original_payment IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM {schema}.sales_cashpaymentreversal x WHERE x.entry_id=item.id AND x.payment_id=item.original_payment) THEN
            RAISE EXCEPTION 'Cash reversal source required' USING ERRCODE='23514';
        END IF;
        IF item.original_payment IS NOT NULL THEN
            PERFORM {schema}.sales_assert_cash_refund((SELECT id FROM {schema}.sales_cashpaymentreversal WHERE entry_id=item.id));
        END IF;
        IF item.invoice_id IS NOT NULL THEN''')

SQL = r"""
CREATE FUNCTION {schema}.sales_guard_cash_payment() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE i record; s record; p record; paid numeric; available numeric;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Cash history is immutable' USING ERRCODE='23514'; END IF;
 PERFORM key FROM {schema}.access_accesslock WHERE key=1 FOR UPDATE;
 IF NOT FOUND OR NEW.payload_digest !~ '^[a-f0-9]{{64}}$' OR length(btrim(NEW.reason))=0
 OR NEW.operation_key='00000000-0000-0000-0000-000000000000'::uuid THEN
  RAISE EXCEPTION 'Invalid cash operation' USING ERRCODE='23514';
 END IF;
 SELECT * INTO s FROM {schema}.sales_cashshift WHERE id=NEW.shift_id;
 IF s.id IS NULL OR s.state<>'open' OR s.pending_to_id IS NOT NULL OR s.custodian_id<>NEW.created_by_id
 OR NOT EXISTS(SELECT 1 FROM {schema}.sales_cashregister WHERE id=s.register_id AND active) THEN
  RAISE EXCEPTION 'Cash operation needs current open custody' USING ERRCODE='23514';
 END IF;
 IF TG_TABLE_NAME='sales_cashpayment' THEN
  SELECT s.opening_cash + coalesce((SELECT sum(amount) FROM {schema}.sales_cashpayment WHERE shift_id=s.id),0)
   - coalesce((SELECT sum(x.amount) FROM {schema}.sales_cashpaymentreversal r JOIN {schema}.sales_cashpayment x ON x.id=r.payment_id WHERE r.shift_id=s.id),0) INTO available;
  SELECT * INTO i FROM {schema}.sales_invoice WHERE id=NEW.invoice_id;
  SELECT coalesce(sum(amount),0) INTO paid FROM {schema}.sales_cashpayment x
   WHERE invoice_id=NEW.invoice_id AND NOT EXISTS(SELECT 1 FROM {schema}.sales_cashpaymentreversal r WHERE r.payment_id=x.id);
  IF i.id IS NULL OR i.branch_id<>s.branch_id OR NEW.amount<=0 OR NEW.amount>i.payable-paid OR NEW.received_on<i.issued_on
  OR available+NEW.amount>9999999999999999.99
  OR NEW.cash_account_id=NEW.receivable_account_id
  OR EXISTS(SELECT 1 FROM {schema}.sales_invoicereversal WHERE invoice_id=i.id)
  OR NOT EXISTS(SELECT 1 FROM {schema}.sales_cashregister WHERE id=s.register_id AND cash_account_id=NEW.cash_account_id)
  OR NOT EXISTS(SELECT 1 FROM {schema}.sales_postingprofilerevision WHERE id=i.posting_profile_id AND receivable_id=NEW.receivable_account_id)
  OR NOT EXISTS(SELECT 1 FROM {schema}.finance_accountingperiod WHERE id=NEW.period_id AND state='open' AND NEW.received_on BETWEEN starts_on AND ends_on)
  OR EXISTS(SELECT 1 FROM {schema}.finance_account a WHERE a.id IN (NEW.cash_account_id,NEW.receivable_account_id) AND (NOT active OR is_group)) THEN
   RAISE EXCEPTION 'Invalid cash invoice/amount/account source' USING ERRCODE='23514';
  END IF;
 ELSE
  SELECT * INTO p FROM {schema}.sales_cashpayment WHERE id=NEW.payment_id;
  SELECT s.opening_cash + coalesce((SELECT sum(amount) FROM {schema}.sales_cashpayment WHERE shift_id=s.id),0)
   - coalesce((SELECT sum(x.amount) FROM {schema}.sales_cashpaymentreversal r JOIN {schema}.sales_cashpayment x ON x.id=r.payment_id WHERE r.shift_id=s.id),0) INTO available;
  IF p.id IS NULL OR p.amount>available
  OR NOT EXISTS(SELECT 1 FROM {schema}.sales_cashshift WHERE id=p.shift_id AND register_id=s.register_id AND branch_id=s.branch_id) THEN
   RAISE EXCEPTION 'Invalid cash refund source or balance' USING ERRCODE='23514';
  END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER sales_cash_payment_guard BEFORE INSERT OR UPDATE OR DELETE ON {schema}.sales_cashpayment
 FOR EACH ROW EXECUTE FUNCTION {schema}.sales_guard_cash_payment();
CREATE TRIGGER sales_cash_refund_guard BEFORE INSERT OR UPDATE OR DELETE ON {schema}.sales_cashpaymentreversal
 FOR EACH ROW EXECUTE FUNCTION {schema}.sales_guard_cash_payment();

CREATE FUNCTION {schema}.sales_assert_cash_payment(target uuid) RETURNS void LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE p record; e record; branch uuid;
BEGIN
 SELECT * INTO p FROM {schema}.sales_cashpayment WHERE id=target;
 IF NOT FOUND THEN RETURN; END IF;
 SELECT branch_id INTO branch FROM {schema}.sales_invoice WHERE id=p.invoice_id;
 SELECT * INTO e FROM {schema}.finance_journalentry WHERE payment_id=p.id;
 IF e.id IS NULL OR e.branch_id IS DISTINCT FROM branch OR e.period_id<>p.period_id OR e.entry_date<>p.received_on
 OR e.created_by_id<>p.created_by_id OR e.total_debit<>p.amount OR e.total_credit<>p.amount
 OR (SELECT count(*) FROM {schema}.finance_journalline WHERE entry_id=e.id)<>2
 OR NOT EXISTS(SELECT 1 FROM {schema}.finance_journalline WHERE entry_id=e.id AND account_id=p.cash_account_id AND debit=p.amount AND credit=0)
 OR NOT EXISTS(SELECT 1 FROM {schema}.finance_journalline WHERE entry_id=e.id AND account_id=p.receivable_account_id AND debit=0 AND credit=p.amount) THEN
  RAISE EXCEPTION 'Cash payment journal mismatch' USING ERRCODE='23514';
 END IF;
END $$;

CREATE FUNCTION {schema}.sales_assert_cash_refund(target uuid) RETURNS void LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE p record; original record; e record; r record;
BEGIN
  SELECT * INTO r FROM {schema}.sales_cashpaymentreversal WHERE id=target;
  IF NOT FOUND THEN RETURN; END IF;
  SELECT * INTO p FROM {schema}.sales_cashpayment WHERE id=r.payment_id;
  SELECT * INTO original FROM {schema}.finance_journalentry WHERE payment_id=p.id;
  SELECT * INTO e FROM {schema}.finance_journalentry WHERE id=r.entry_id;
  IF e.id IS NULL OR e.reverses_id IS DISTINCT FROM original.id OR e.created_by_id<>r.created_by_id OR e.entry_date<p.received_on
  OR (SELECT count(*) FROM {schema}.finance_journalline WHERE entry_id=e.id)<>2
  OR EXISTS(SELECT 1 FROM {schema}.finance_journalline a WHERE a.entry_id=original.id AND NOT EXISTS(
   SELECT 1 FROM {schema}.finance_journalline b WHERE b.entry_id=e.id AND b.position=a.position AND b.account_id=a.account_id
   AND b.debit=a.credit AND b.credit=a.debit AND b.description=a.description AND b.account_snapshot=a.account_snapshot)) THEN
   RAISE EXCEPTION 'Cash refund journal mismatch' USING ERRCODE='23514';
  END IF;
END $$;
CREATE FUNCTION {schema}.sales_validate_cash_complete() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 IF TG_TABLE_NAME='sales_cashpayment' THEN
  PERFORM {schema}.sales_assert_cash_payment(NEW.id);
 ELSE
  PERFORM {schema}.sales_assert_cash_refund(NEW.id);
 END IF;
 RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER sales_cash_payment_complete AFTER INSERT ON {schema}.sales_cashpayment
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {schema}.sales_validate_cash_complete();
CREATE CONSTRAINT TRIGGER sales_cash_refund_complete AFTER INSERT ON {schema}.sales_cashpaymentreversal
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {schema}.sales_validate_cash_complete();

CREATE FUNCTION {schema}.sales_guard_paid_invoice_reversal() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 PERFORM key FROM {schema}.access_accesslock WHERE key=1 FOR UPDATE;
 IF EXISTS(SELECT 1 FROM {schema}.sales_cashpayment p WHERE invoice_id=NEW.invoice_id AND NOT EXISTS(
  SELECT 1 FROM {schema}.sales_cashpaymentreversal r WHERE r.payment_id=p.id)) THEN
  RAISE EXCEPTION 'Reverse active cash payments before invoice reversal' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER sales_paid_invoice_reversal_guard BEFORE INSERT ON {schema}.sales_invoicereversal
 FOR EACH ROW EXECUTE FUNCTION {schema}.sales_guard_paid_invoice_reversal();
"""

FUNCTIONS = ('sales_guard_cash_payment()', 'sales_assert_cash_payment(uuid)', 'sales_assert_cash_refund(uuid)',
             'sales_validate_cash_complete()', 'sales_guard_paid_invoice_reversal()')


def install(apps, editor):
    schema = editor.quote_name(editor.connection.schema_name)
    editor.execute(SQL.format(schema=schema))
    editor.execute(UPDATED.format(schema=schema))
    for function in FUNCTIONS:
        editor.execute(f'REVOKE ALL ON FUNCTION {schema}.{function} FROM PUBLIC')


def uninstall(apps, editor):
    schema = editor.quote_name(editor.connection.schema_name)
    editor.execute(BASE.format(schema=schema))
    for table, trigger in (('sales_cashpayment','sales_cash_payment_guard'),('sales_cashpaymentreversal','sales_cash_refund_guard'),
                           ('sales_cashpayment','sales_cash_payment_complete'),('sales_cashpaymentreversal','sales_cash_refund_complete'),
                           ('sales_invoicereversal','sales_paid_invoice_reversal_guard')):
        editor.execute(f'DROP TRIGGER {trigger} ON {schema}.{table}')
    for function in FUNCTIONS:
        editor.execute(f'DROP FUNCTION {schema}.{function}')


class Migration(migrations.Migration):
    dependencies = [('sales','0032_cash_payments'), ('finance','0010_cash_payments')]
    operations = [migrations.RunPython(install, uninstall)]
