from django.db import migrations


def install(apps, editor):
    schema = editor.quote_name(editor.connection.schema_name)
    editor.execute(f"""
CREATE FUNCTION {schema}.sales_guard_cash_refund_period() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 PERFORM key FROM {schema}.access_accesslock WHERE key=1 FOR UPDATE;
 IF NOT FOUND OR NOT EXISTS(
  SELECT 1 FROM {schema}.finance_journalentry e JOIN {schema}.finance_accountingperiod p ON p.id=e.period_id
  WHERE e.id=NEW.entry_id AND p.state='open' AND e.entry_date BETWEEN p.starts_on AND p.ends_on) THEN
  RAISE EXCEPTION 'Cash refund needs an open posting period' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION {schema}.sales_guard_cash_refund_period() FROM PUBLIC;
CREATE TRIGGER sales_cash_refund_period_guard BEFORE INSERT ON {schema}.sales_cashpaymentreversal
 FOR EACH ROW EXECUTE FUNCTION {schema}.sales_guard_cash_refund_period();
""")


def uninstall(apps, editor):
    schema = editor.quote_name(editor.connection.schema_name)
    editor.execute(f'DROP TRIGGER sales_cash_refund_period_guard ON {schema}.sales_cashpaymentreversal')
    editor.execute(f'DROP FUNCTION {schema}.sales_guard_cash_refund_period()')


class Migration(migrations.Migration):
    dependencies = [('sales', '0033_cash_payment_guards')]
    operations = [migrations.RunPython(install, uninstall)]
