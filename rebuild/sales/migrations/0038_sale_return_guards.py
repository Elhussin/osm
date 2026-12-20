from importlib import import_module
import re
from django.db import migrations

CASH=import_module('sales.migrations.0033_cash_payment_guards')
FINANCE=CASH.UPDATED.replace("OR (e.payment_id IS NOT NULL AND op.kind='cash_payment_posted' AND op.draft_id IS NULL)",
    "OR (e.payment_id IS NOT NULL AND op.kind='cash_payment_posted' AND op.draft_id IS NULL) OR (e.sale_return_id IS NOT NULL AND op.kind='sale_return_posted' AND op.draft_id IS NULL)")
FINANCE=FINANCE.replace('        IF item.payment_id IS NOT NULL THEN','''        IF item.sale_return_id IS NOT NULL THEN
            PERFORM {s}.sales_assert_return(item.sale_return_id);
        END IF;
        IF item.payment_id IS NOT NULL THEN'''.replace('{s}','{schema}'))
CASH_GUARD=CASH.SQL.split('CREATE TRIGGER sales_cash_payment_guard')[0].replace('CREATE FUNCTION','CREATE OR REPLACE FUNCTION',1)
CASH_GUARD=re.sub(r'SELECT s.opening_cash[\s\S]+? INTO available;',r'SELECT {schema}.sales_shift_cash(s.id) INTO available;',CASH_GUARD)

SQL=r'''
CREATE FUNCTION {s}.sales_shift_cash(target uuid) RETURNS numeric LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
 SELECT t.opening_cash+coalesce((SELECT sum(amount) FROM {s}.sales_cashpayment WHERE shift_id=target),0)
 -coalesce((SELECT sum(p.amount) FROM {s}.sales_cashpaymentreversal r JOIN {s}.sales_cashpayment p ON p.id=r.payment_id WHERE r.shift_id=target),0)
 +coalesce((SELECT sum(CASE WHEN reverses_id IS NULL THEN -credit ELSE credit END) FROM {s}.sales_salereturn WHERE shift_id=target),0)
 FROM {s}.sales_cashshift t WHERE t.id=target
$$;
CREATE FUNCTION {s}.sales_return_value(inv uuid,pos integer,used bigint,qty bigint)
 RETURNS TABLE(net numeric,vat numeric,rounding numeric) LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
 WITH doc AS (SELECT snapshot->'quote' q FROM {s}.sales_invoice WHERE id=inv),
 rows AS (SELECT a.ordinality p,(a.value->>'quantity')::bigint sold,(a.value->>'taxable_net')::numeric*100 n,
 (a.value->>'requested_gross')::numeric*100 cash,a.value->'tax'->>'category' cat,a.value->'tax'->>'rate' rate FROM doc,jsonb_array_elements(q->'rows') WITH ORDINALITY a),
 bases AS (SELECT r.*,coalesce((SELECT (g->>'tax')::numeric*100 FROM doc,jsonb_array_elements(q->'vat_breakdown') g
 WHERE g->>'category'=r.cat AND g->>'rate'=r.rate),0) tax,sum(n) OVER(PARTITION BY cat,rate) weights FROM rows r),
 raw AS (SELECT *,CASE WHEN weights=0 THEN 0 ELSE floor(tax*n/weights) END v,
 CASE WHEN weights=0 THEN 0 ELSE mod(tax*n,weights) END remainder FROM bases),
 ranks AS (SELECT *,row_number() OVER(PARTITION BY cat,rate ORDER BY remainder DESC,p) rank,
 tax-sum(v) OVER(PARTITION BY cat,rate) leftovers FROM raw),
 vals AS (SELECT *,v+CASE WHEN rank<=leftovers THEN 1 ELSE 0 END av FROM ranks),
 final AS (SELECT * FROM vals)
 SELECT (floor(n*(used+qty)/sold)-floor(n*used/sold))/100,
 (floor(av*(used+qty)/sold)-floor(av*used/sold))/100,
 (floor(cash*(used+qty)/sold)-floor(cash*used/sold)-floor(n*(used+qty)/sold)+floor(n*used/sold)
 -floor(av*(used+qty)/sold)+floor(av*used/sold))/100 FROM final WHERE p=pos
$$;
CREATE FUNCTION {s}.sales_guard_return() RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE i record;d record;t record;o record;available numeric;paid numeric;last_seq integer;
BEGIN
 IF TG_TABLE_NAME='sales_salereturn' THEN
  IF TG_OP='UPDATE' AND pg_trigger_depth()>1 AND NOT OLD.sealed AND NEW.sealed
  AND (to_jsonb(OLD)-'sealed')=(to_jsonb(NEW)-'sealed') THEN RETURN NEW; END IF;
 END IF;
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Return history is immutable' USING ERRCODE='23514'; END IF;
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF TG_TABLE_NAME='sales_salereturn' THEN
  SELECT * INTO i FROM {s}.sales_invoice WHERE id=NEW.invoice_id;
  SELECT * INTO d FROM {s}.sales_saledelivery WHERE id=NEW.delivery_id;
  SELECT h.*,r.cash_account_id,r.active register_active FROM {s}.sales_cashshift h JOIN {s}.sales_cashregister r ON r.id=h.register_id WHERE h.id=NEW.shift_id INTO t;
  IF i.id IS NULL OR d.invoice_id IS DISTINCT FROM i.id OR d.reverses_id IS NOT NULL
  OR NEW.sealed OR NEW.payload_digest !~ '^[a-f0-9]{{64}}$' OR length(btrim(NEW.reason))=0
  OR NEW.operation_key='00000000-0000-0000-0000-000000000000'::uuid
  OR NEW.day<>(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Riyadh')::date OR NEW.day<i.issued_on
  OR t.id IS NULL OR t.state<>'open' OR t.pending_to_id IS NOT NULL OR t.custodian_id<>NEW.created_by_id
  OR t.branch_id<>i.branch_id OR NOT t.register_active
  OR EXISTS(SELECT 1 FROM {s}.sales_invoicereversal WHERE invoice_id=i.id)
  OR NOT EXISTS(SELECT 1 FROM {s}.finance_accountingperiod WHERE state='open' AND NEW.day BETWEEN starts_on AND ends_on) THEN
   RAISE EXCEPTION 'Invalid current return source/custody/period' USING ERRCODE='23514'; END IF;
  IF NEW.sequence<>coalesce((SELECT max(sequence) FROM {s}.sales_salereturn WHERE invoice_id=i.id),0)+1 THEN
   RAISE EXCEPTION 'Invalid return sequence' USING ERRCODE='23514'; END IF;
  available={s}.sales_shift_cash(t.id);
  IF NEW.reverses_id IS NULL THEN
   SELECT coalesce(sum(p.amount),0) INTO paid FROM {s}.sales_cashpayment p WHERE invoice_id=i.id
    AND NOT EXISTS(SELECT 1 FROM {s}.sales_cashpaymentreversal x WHERE x.payment_id=p.id);
   IF paid<>i.payable OR available<NEW.credit OR EXISTS(SELECT 1 FROM {s}.sales_saledelivery x WHERE x.reverses_id=d.id)
   OR EXISTS(SELECT 1 FROM {s}.sales_cashpayment p JOIN {s}.sales_cashshift h ON h.id=p.shift_id WHERE p.invoice_id=i.id AND h.register_id<>t.register_id
    AND NOT EXISTS(SELECT 1 FROM {s}.sales_cashpaymentreversal x WHERE x.payment_id=p.id)) THEN
    RAISE EXCEPTION 'Return needs full single-register payment and cash' USING ERRCODE='23514'; END IF;
  ELSE
   SELECT * INTO o FROM {s}.sales_salereturn WHERE id=NEW.reverses_id;
   SELECT max(r.sequence) INTO last_seq FROM {s}.sales_salereturn r WHERE r.invoice_id=i.id AND r.reverses_id IS NULL
    AND NOT EXISTS(SELECT 1 FROM {s}.sales_salereturn x WHERE x.reverses_id=r.id);
   IF o.id IS NULL OR NOT o.sealed OR o.reverses_id IS NOT NULL OR o.invoice_id<>i.id OR o.delivery_id<>d.id
   OR o.sequence<>last_seq OR NEW.day<o.day OR available+NEW.credit>9999999999999999.99
   OR (SELECT register_id FROM {s}.sales_cashshift WHERE id=o.shift_id)<>t.register_id
   OR ROW(NEW.net,NEW.vat,NEW.rounding,NEW.credit) IS DISTINCT FROM ROW(o.net,o.vat,o.rounding,o.credit) THEN
    RAISE EXCEPTION 'Return correction must mirror latest active source' USING ERRCODE='23514'; END IF;
  END IF;
 ELSE
  SELECT * INTO d FROM {s}.sales_salereturn WHERE id=NEW.document_id;
  IF d.id IS NULL OR d.sealed THEN RAISE EXCEPTION 'Return lines are sealed' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER sales_return_guard BEFORE INSERT OR UPDATE OR DELETE ON {s}.sales_salereturn FOR EACH ROW EXECUTE FUNCTION {s}.sales_guard_return();
CREATE TRIGGER sales_return_line_guard BEFORE INSERT OR UPDATE OR DELETE ON {s}.sales_salereturnline FOR EACH ROW EXECUTE FUNCTION {s}.sales_guard_return();

CREATE FUNCTION {s}.sales_assert_return(target uuid) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE d record;i record;e record;t record;m record;l record;src record;v record;old record;used bigint;del_used bigint;
 dn numeric;dv numeric;dr numeric;dc numeric;expected integer;cash uuid;direction integer;
BEGIN
 SELECT * INTO d FROM {s}.sales_salereturn WHERE id=target;
 IF NOT FOUND THEN RAISE EXCEPTION 'Missing return document' USING ERRCODE='23514'; END IF;
 SELECT * INTO i FROM {s}.sales_invoice WHERE id=d.invoice_id;
 SELECT * INTO m FROM {s}.sales_postingprofilerevision WHERE id=i.posting_profile_id;
 SELECT r.cash_account_id INTO cash FROM {s}.sales_cashshift h JOIN {s}.sales_cashregister r ON r.id=h.register_id WHERE h.id=d.shift_id;
 direction=CASE WHEN d.reverses_id IS NULL THEN 1 ELSE -1 END;
 SELECT coalesce(sum(net),0),coalesce(sum(vat),0),coalesce(sum(rounding),0),coalesce(sum(credit),0) INTO dn,dv,dr,dc FROM {s}.sales_salereturnline WHERE document_id=d.id;
 IF NOT EXISTS(SELECT 1 FROM {s}.sales_salereturnline WHERE document_id=d.id) OR ROW(d.net,d.vat,d.rounding,d.credit) IS DISTINCT FROM ROW(dn,dv,dr,dc) THEN
  RAISE EXCEPTION 'Return lines/totals incomplete' USING ERRCODE='23514'; END IF;
 IF d.reverses_id IS NOT NULL AND (SELECT count(*) FROM {s}.sales_salereturnline WHERE document_id=d.id)
 <>(SELECT count(*) FROM {s}.sales_salereturnline WHERE document_id=d.reverses_id) THEN
  RAISE EXCEPTION 'Full return correction required' USING ERRCODE='23514'; END IF;
 FOR l IN SELECT * FROM {s}.sales_salereturnline WHERE document_id=d.id LOOP
  SELECT * INTO src FROM {s}.sales_saledeliveryline WHERE id=l.delivery_line_id;
  IF src.delivery_id IS DISTINCT FROM d.delivery_id THEN RAISE EXCEPTION 'Return delivery-line source mismatch' USING ERRCODE='23514'; END IF;
  IF d.reverses_id IS NULL THEN
   SELECT coalesce(sum(a.quantity),0) INTO used FROM {s}.sales_salereturnline a JOIN {s}.sales_salereturn r ON r.id=a.document_id
    JOIN {s}.sales_saledeliveryline dl ON dl.id=a.delivery_line_id WHERE r.invoice_id=i.id AND dl.position=src.position AND r.reverses_id IS NULL AND r.sequence<d.sequence
    AND NOT EXISTS(SELECT 1 FROM {s}.sales_salereturn x WHERE x.reverses_id=r.id);
   SELECT coalesce(sum(a.quantity),0) INTO del_used FROM {s}.sales_salereturnline a JOIN {s}.sales_salereturn r ON r.id=a.document_id
    WHERE a.delivery_line_id=src.id AND r.reverses_id IS NULL AND r.sequence<d.sequence AND NOT EXISTS(SELECT 1 FROM {s}.sales_salereturn x WHERE x.reverses_id=r.id);
   IF del_used+l.quantity>src.quantity THEN RAISE EXCEPTION 'Return exceeds delivered quantity' USING ERRCODE='23514'; END IF;
   SELECT * INTO v FROM {s}.sales_return_value(i.id,src.position,used,l.quantity);
   IF v.net IS NULL OR ROW(l.net,l.vat,l.rounding) IS DISTINCT FROM ROW(v.net,v.vat,v.rounding) THEN
    RAISE EXCEPTION 'Return value differs from frozen allocation' USING ERRCODE='23514'; END IF;
  ELSE
   SELECT * INTO old FROM {s}.sales_salereturnline WHERE document_id=d.reverses_id AND delivery_line_id=l.delivery_line_id;
   IF old.id IS NULL OR ROW(l.quantity,l.net,l.vat,l.rounding,l.credit) IS DISTINCT FROM ROW(old.quantity,old.net,old.vat,old.rounding,old.credit) THEN
    RAISE EXCEPTION 'Return correction line mismatch' USING ERRCODE='23514'; END IF;
  END IF;
  IF src.stock_event_id IS NULL THEN
   IF EXISTS(SELECT 1 FROM {s}.inventory_stockmovement WHERE sale_return_line_id=l.id) THEN RAISE EXCEPTION 'Nonstock return has stock' USING ERRCODE='23514'; END IF;
  ELSE
   SELECT s.*,p.lot_id,p.serial,lot.expires_on FROM {s}.inventory_reservationevent re JOIN {s}.inventory_stockreservation s ON s.id=re.reservation_id
    LEFT JOIN {s}.inventory_stockposition p ON p.id=s.position_id LEFT JOIN {s}.inventory_stocklot lot ON lot.id=p.lot_id WHERE re.id=src.stock_event_id INTO t;
   IF NOT EXISTS(SELECT 1 FROM {s}.inventory_stockmovement x WHERE x.sale_return_line_id=l.id AND x.branch_id=t.branch_id AND x.variant_id=t.variant_id
    AND x.position_id IS NOT DISTINCT FROM t.position_id AND x.delta=direction*l.quantity AND x.variant_snapshot=t.variant_snapshot) THEN
    RAISE EXCEPTION 'Return stock movement missing or wrong identity' USING ERRCODE='23514'; END IF;
   IF d.reverses_id IS NULL AND NOT d.sealed AND (t.expires_on<d.day OR NOT EXISTS(SELECT 1 FROM {s}.catalog_variant cv JOIN {s}.catalog_product cp ON cp.id=cv.product_id WHERE cv.id=t.variant_id AND cv.active AND cp.active)) THEN
    RAISE EXCEPTION 'Return stock is not resalable' USING ERRCODE='23514'; END IF;
  END IF;
 END LOOP;
 SELECT * INTO e FROM {s}.finance_journalentry WHERE sale_return_id=d.id;
 IF d.net=0 AND d.vat=0 AND d.rounding=0 THEN
  IF e.id IS NOT NULL THEN RAISE EXCEPTION 'Zero return cannot invent journal' USING ERRCODE='23514'; END IF;
 ELSE
  IF e.id IS NULL OR e.branch_id<>i.branch_id OR e.entry_date<>d.day OR e.created_by_id<>d.created_by_id THEN
   RAISE EXCEPTION 'Return journal source missing' USING ERRCODE='23514'; END IF;
  IF d.reverses_id IS NULL THEN
   expected=(CASE WHEN d.net<>0 THEN 1 ELSE 0 END)+(CASE WHEN d.vat<>0 THEN 1 ELSE 0 END)+(CASE WHEN d.rounding<>0 THEN 1 ELSE 0 END)+(CASE WHEN d.credit<>0 THEN 1 ELSE 0 END);
   IF (SELECT count(*) FROM {s}.finance_journalline WHERE entry_id=e.id)<>expected
   OR EXISTS(SELECT 1 FROM (VALUES(m.revenue_id,d.net,0::numeric),(m.vat_payable_id,d.vat,0::numeric),
    (m.rounding_id,greatest(d.rounding,0),greatest(-d.rounding,0)),(cash,0::numeric,d.credit)) a(account,debit,credit)
    WHERE (a.debit<>0 OR a.credit<>0) AND NOT EXISTS(SELECT 1 FROM {s}.finance_journalline b WHERE b.entry_id=e.id AND b.account_id=a.account AND b.debit=a.debit AND b.credit=a.credit)) THEN
    RAISE EXCEPTION 'Return journal lines mismatch' USING ERRCODE='23514'; END IF;
  ELSE
   SELECT * INTO old FROM {s}.finance_journalentry WHERE sale_return_id=d.reverses_id;
   IF (SELECT count(*) FROM {s}.finance_journalline WHERE entry_id=e.id)<>(SELECT count(*) FROM {s}.finance_journalline WHERE entry_id=old.id)
   OR EXISTS(SELECT 1 FROM {s}.finance_journalline a WHERE a.entry_id=old.id AND NOT EXISTS(SELECT 1 FROM {s}.finance_journalline b
    WHERE b.entry_id=e.id AND b.position=a.position AND b.account_id=a.account_id AND b.debit=a.credit AND b.credit=a.debit AND b.account_snapshot=a.account_snapshot)) THEN
    RAISE EXCEPTION 'Return correction journal mismatch' USING ERRCODE='23514'; END IF;
  END IF;
 END IF;
 UPDATE {s}.sales_salereturn SET sealed=true WHERE id=d.id AND NOT sealed;
END $$;
CREATE FUNCTION {s}.sales_check_return() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
 IF TG_TABLE_NAME='sales_salereturn' THEN PERFORM {s}.sales_assert_return(NEW.id);
 ELSIF TG_TABLE_NAME='sales_salereturnline' THEN PERFORM {s}.sales_assert_return(NEW.document_id);
 ELSIF NEW.sale_return_line_id IS NOT NULL THEN
  PERFORM {s}.sales_assert_return((SELECT document_id FROM {s}.sales_salereturnline WHERE id=NEW.sale_return_line_id));
 END IF;
 RETURN NEW;
END $$;
CREATE CONSTRAINT TRIGGER sales_return_complete AFTER INSERT ON {s}.sales_salereturn DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.sales_check_return();
CREATE CONSTRAINT TRIGGER sales_return_line_complete AFTER INSERT ON {s}.sales_salereturnline DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.sales_check_return();
CREATE CONSTRAINT TRIGGER sales_return_movement_complete AFTER INSERT ON {s}.inventory_stockmovement DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.sales_check_return();
CREATE FUNCTION {s}.sales_guard_return_movement() RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 IF TG_OP<>'INSERT' THEN
  IF OLD.sale_return_line_id IS NOT NULL THEN RAISE EXCEPTION 'Return movement is immutable' USING ERRCODE='23514'; END IF;
  IF TG_OP='UPDATE' THEN
   IF NEW.sale_return_line_id IS NOT NULL THEN RAISE EXCEPTION 'Cannot adopt movement into return' USING ERRCODE='23514'; END IF;
  END IF;
  IF TG_OP='DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
 END IF;
 IF NEW.sale_return_line_id IS NOT NULL AND EXISTS(SELECT 1 FROM {s}.sales_salereturnline l JOIN {s}.sales_salereturn r ON r.id=l.document_id
  WHERE l.id=NEW.sale_return_line_id AND r.sealed) THEN RAISE EXCEPTION 'Return movement source is sealed' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER sales_return_movement_guard BEFORE INSERT OR UPDATE OR DELETE ON {s}.inventory_stockmovement FOR EACH ROW EXECUTE FUNCTION {s}.sales_guard_return_movement();
CREATE FUNCTION {s}.sales_fence_return_source() RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE inv uuid;del uuid;source uuid;
BEGIN
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF TG_TABLE_NAME='sales_cashpaymentreversal' THEN SELECT invoice_id INTO inv FROM {s}.sales_cashpayment WHERE id=NEW.payment_id;
 ELSIF TG_TABLE_NAME='sales_invoicereversal' THEN inv=NEW.invoice_id;
 ELSIF TG_TABLE_NAME='sales_saledelivery' THEN
  IF NEW.reverses_id IS NULL THEN RETURN NEW; END IF;
  del=NEW.reverses_id;
 ELSE
  IF NEW.reverses_id IS NULL THEN RETURN NEW; END IF;
  SELECT sale_return_id INTO source FROM {s}.finance_journalentry WHERE id=NEW.reverses_id;
  IF source IS NOT NULL THEN RAISE EXCEPTION 'Return journal needs linked correction' USING ERRCODE='23514'; END IF;
  RETURN NEW;
 END IF;
 IF EXISTS(SELECT 1 FROM {s}.sales_salereturn r WHERE r.reverses_id IS NULL
 AND (r.invoice_id=inv OR r.delivery_id=del) AND NOT EXISTS(SELECT 1 FROM {s}.sales_salereturn x WHERE x.reverses_id=r.id)) THEN
  RAISE EXCEPTION 'Active return prevents duplicate source reversal' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER sales_return_payment_fence BEFORE INSERT ON {s}.sales_cashpaymentreversal FOR EACH ROW EXECUTE FUNCTION {s}.sales_fence_return_source();
CREATE TRIGGER sales_return_invoice_fence BEFORE INSERT ON {s}.sales_invoicereversal FOR EACH ROW EXECUTE FUNCTION {s}.sales_fence_return_source();
CREATE TRIGGER sales_return_delivery_fence BEFORE INSERT ON {s}.sales_saledelivery FOR EACH ROW EXECUTE FUNCTION {s}.sales_fence_return_source();
CREATE TRIGGER sales_return_journal_fence BEFORE INSERT ON {s}.finance_journalentry FOR EACH ROW EXECUTE FUNCTION {s}.sales_fence_return_source();
'''
FUNCTIONS=['sales_shift_cash(uuid)','sales_return_value(uuid,integer,bigint,bigint)','sales_guard_return()',
 'sales_assert_return(uuid)','sales_check_return()','sales_guard_return_movement()','sales_fence_return_source()']

def install(apps,editor):
    schema=editor.quote_name(editor.connection.schema_name)
    editor.execute(SQL.format(s=schema))
    editor.execute(FINANCE.format(schema=schema));editor.execute(CASH_GUARD.format(schema=schema))
    for f in FUNCTIONS:editor.execute(f'REVOKE ALL ON FUNCTION {schema}.{f} FROM PUBLIC')


def uninstall(apps,editor):
    schema=editor.quote_name(editor.connection.schema_name)
    editor.execute(CASH.UPDATED.format(schema=schema))
    editor.execute(CASH.SQL.split('CREATE TRIGGER sales_cash_payment_guard')[0].replace('CREATE FUNCTION','CREATE OR REPLACE FUNCTION',1).format(schema=schema))
    for table,name in [('sales_salereturn','sales_return_guard'),('sales_salereturnline','sales_return_line_guard'),('sales_salereturn','sales_return_complete'),
        ('sales_salereturnline','sales_return_line_complete'),('inventory_stockmovement','sales_return_movement_complete'),('sales_cashpaymentreversal','sales_return_payment_fence'),
        ('inventory_stockmovement','sales_return_movement_guard'),('sales_invoicereversal','sales_return_invoice_fence'),('sales_saledelivery','sales_return_delivery_fence'),('finance_journalentry','sales_return_journal_fence')]:
        editor.execute(f'DROP TRIGGER {name} ON {schema}.{table}')
    for f in reversed(FUNCTIONS):editor.execute(f'DROP FUNCTION {schema}.{f}')


class Migration(migrations.Migration):
    dependencies=[('sales','0037_salereturn_salereturnline_and_more'),('finance','0012_remove_journalentry_finance_posted_entry_valid_and_more'),
        ('inventory','0005_remove_stockmovement_inventory_movement_one_source_and_more')]
    operations=[migrations.RunPython(install,uninstall)]
