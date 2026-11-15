from django.db import migrations

SQL = r'''
CREATE FUNCTION {s}.sales_delivery_guard() RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE d record; i record;
BEGIN
 IF TG_TABLE_NAME='sales_saledelivery' THEN
  IF TG_OP='UPDATE' AND pg_trigger_depth()>1 AND NOT OLD.sealed AND NEW.sealed
   AND (to_jsonb(OLD)-'sealed')=(to_jsonb(NEW)-'sealed') THEN RETURN NEW; END IF;
 END IF;
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Delivery history is immutable' USING ERRCODE='23514'; END IF;
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF TG_TABLE_NAME='sales_saledelivery' THEN
  IF NEW.sealed OR NEW.payload_digest !~ '^[a-f0-9]{{64}}$' OR length(btrim(NEW.reason))=0
  OR NEW.operation_key='00000000-0000-0000-0000-000000000000'::uuid THEN
   RAISE EXCEPTION 'Invalid delivery operation' USING ERRCODE='23514'; END IF;
  SELECT * INTO i FROM {s}.sales_invoice WHERE id=NEW.invoice_id;
  IF NOT FOUND OR EXISTS(SELECT 1 FROM {s}.sales_invoicereversal WHERE invoice_id=i.id)
  OR NOT EXISTS(SELECT 1 FROM {s}.sales_saleorder WHERE id=i.order_id AND state='confirmed') THEN
   RAISE EXCEPTION 'Delivery needs an unreversed confirmed invoice' USING ERRCODE='23514'; END IF;
  IF NEW.reverses_id IS NULL THEN
   IF coalesce((SELECT sum(p.amount) FROM {s}.sales_cashpayment p WHERE p.invoice_id=i.id
    AND NOT EXISTS(SELECT 1 FROM {s}.sales_cashpaymentreversal x WHERE x.payment_id=p.id)),0)<>i.payable THEN
    RAISE EXCEPTION 'Delivery needs full payment' USING ERRCODE='23514'; END IF;
  ELSE
   SELECT * INTO d FROM {s}.sales_saledelivery WHERE id=NEW.reverses_id;
   IF d.id IS NULL OR NOT d.sealed OR d.reverses_id IS NOT NULL OR d.invoice_id<>NEW.invoice_id THEN
    RAISE EXCEPTION 'Invalid delivery correction source' USING ERRCODE='23514'; END IF;
  END IF;
 ELSE
  SELECT * INTO d FROM {s}.sales_saledelivery WHERE id=NEW.delivery_id;
  IF d.id IS NULL OR d.sealed THEN RAISE EXCEPTION 'Delivery lines are sealed' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER sales_delivery_guard BEFORE INSERT OR UPDATE OR DELETE ON {s}.sales_saledelivery
 FOR EACH ROW EXECUTE FUNCTION {s}.sales_delivery_guard();
CREATE TRIGGER sales_delivery_line_guard BEFORE INSERT OR UPDATE OR DELETE ON {s}.sales_saledeliveryline
 FOR EACH ROW EXECUTE FUNCTION {s}.sales_delivery_guard();

CREATE FUNCTION {s}.sales_assert_delivery(target uuid) RETURNS void LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE d record; i record; q jsonb; row record; h record; e record; origin record;
BEGIN
 SELECT * INTO d FROM {s}.sales_saledelivery WHERE id=target;
 IF NOT FOUND THEN RAISE EXCEPTION 'Missing delivery' USING ERRCODE='23514'; END IF;
 SELECT * INTO i FROM {s}.sales_invoice WHERE id=d.invoice_id;
 SELECT t.payload INTO q FROM {s}.sales_orderrevision r JOIN {s}.sales_taxquote t ON t.id=r.quote_id WHERE r.id=i.order_revision_id;
 IF NOT EXISTS(SELECT 1 FROM {s}.sales_saledeliveryline WHERE delivery_id=d.id) THEN
  RAISE EXCEPTION 'Delivery lines required' USING ERRCODE='23514'; END IF;
 IF d.reverses_id IS NOT NULL AND (SELECT count(*) FROM {s}.sales_saledeliveryline WHERE delivery_id=d.id)
 <> (SELECT count(*) FROM {s}.sales_saledeliveryline WHERE delivery_id=d.reverses_id) THEN
  RAISE EXCEPTION 'Full delivery correction required' USING ERRCODE='23514'; END IF;
 FOR row IN SELECT * FROM {s}.sales_saledeliveryline WHERE delivery_id=d.id LOOP
  IF row.position>jsonb_array_length(q->'rows') OR
   (SELECT sum(l.quantity) FROM {s}.sales_saledeliveryline l JOIN {s}.sales_saledelivery x ON x.id=l.delivery_id
    WHERE x.invoice_id=i.id AND x.reverses_id IS NULL AND l.position=row.position)>(q->'rows'->(row.position-1)->>'quantity')::bigint THEN
   RAISE EXCEPTION 'Delivery exceeds frozen order quantity' USING ERRCODE='23514'; END IF;
  SELECT * INTO h FROM {s}.sales_orderhold WHERE revision_id=i.order_revision_id AND position=row.position;
  IF (h.id IS NULL)<>(row.stock_event_id IS NULL) THEN
   RAISE EXCEPTION 'Delivery stock membership mismatch' USING ERRCODE='23514'; END IF;
  IF row.stock_event_id IS NOT NULL THEN
   SELECT * INTO e FROM {s}.inventory_reservationevent WHERE id=row.stock_event_id;
   IF e.reservation_id IS DISTINCT FROM h.reservation_id OR e.quantity<>row.quantity OR e.created_by_id<>d.created_by_id
    OR e.kind<>(CASE WHEN d.reverses_id IS NULL THEN 'issue' ELSE 'reverse_issue' END) THEN
    RAISE EXCEPTION 'Delivery stock event mismatch' USING ERRCODE='23514'; END IF;
  END IF;
  IF d.reverses_id IS NOT NULL THEN
   SELECT * INTO origin FROM {s}.sales_saledeliveryline WHERE delivery_id=d.reverses_id AND position=row.position;
   IF origin.id IS NULL OR origin.quantity<>row.quantity OR (origin.stock_event_id IS NULL)<>(row.stock_event_id IS NULL) THEN
    RAISE EXCEPTION 'Correction must mirror original delivery lines' USING ERRCODE='23514'; END IF;
   IF row.stock_event_id IS NOT NULL THEN
    IF e.reverses_id IS DISTINCT FROM origin.stock_event_id THEN
     RAISE EXCEPTION 'Correction stock source mismatch' USING ERRCODE='23514'; END IF;
   END IF;
  END IF;
 END LOOP;
 UPDATE {s}.sales_saledelivery SET sealed=true WHERE id=d.id AND NOT sealed;
END $$;
CREATE FUNCTION {s}.sales_check_delivery() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
 IF TG_TABLE_NAME='sales_saledelivery' THEN PERFORM {s}.sales_assert_delivery(NEW.id);
 ELSIF TG_TABLE_NAME='sales_saledeliveryline' THEN PERFORM {s}.sales_assert_delivery(NEW.delivery_id);
 ELSE
  IF NEW.kind IN ('issue','reverse_issue') AND EXISTS(SELECT 1 FROM {s}.sales_orderhold WHERE reservation_id=NEW.reservation_id)
   AND NOT EXISTS(SELECT 1 FROM {s}.sales_saledeliveryline WHERE stock_event_id=NEW.id) THEN
   RAISE EXCEPTION 'Order stock event needs delivery source' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE CONSTRAINT TRIGGER sales_delivery_complete AFTER INSERT ON {s}.sales_saledelivery DEFERRABLE INITIALLY DEFERRED
 FOR EACH ROW EXECUTE FUNCTION {s}.sales_check_delivery();
CREATE CONSTRAINT TRIGGER sales_delivery_line_complete AFTER INSERT ON {s}.sales_saledeliveryline DEFERRABLE INITIALLY DEFERRED
 FOR EACH ROW EXECUTE FUNCTION {s}.sales_check_delivery();
CREATE CONSTRAINT TRIGGER sales_delivery_event_complete AFTER INSERT ON {s}.inventory_reservationevent DEFERRABLE INITIALLY DEFERRED
 FOR EACH ROW EXECUTE FUNCTION {s}.sales_check_delivery();
CREATE FUNCTION {s}.sales_delivery_invoice_reverse_guard() RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF EXISTS(SELECT 1 FROM {s}.sales_saledelivery d WHERE invoice_id=NEW.invoice_id AND reverses_id IS NULL
  AND NOT EXISTS(SELECT 1 FROM {s}.sales_saledelivery x WHERE x.reverses_id=d.id)) THEN
  RAISE EXCEPTION 'Uncorrected delivery prevents invoice reversal' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER sales_delivery_invoice_reverse_guard BEFORE INSERT ON {s}.sales_invoicereversal
 FOR EACH ROW EXECUTE FUNCTION {s}.sales_delivery_invoice_reverse_guard();
REVOKE ALL ON FUNCTION {s}.sales_check_delivery() FROM PUBLIC;
'''


def install(apps, schema_editor):
    schema=schema_editor.connection.schema_name.replace('"','""')
    schema_editor.execute(SQL.format(s='"'+schema+'"'))


def uninstall(apps,schema_editor):
    s='"'+schema_editor.connection.schema_name.replace('"','""')+'"'
    for table,name in [('sales_invoicereversal','sales_delivery_invoice_reverse_guard'),('inventory_reservationevent','sales_delivery_event_complete'),
        ('sales_saledeliveryline','sales_delivery_line_complete'),('sales_saledelivery','sales_delivery_complete'),
        ('sales_saledeliveryline','sales_delivery_line_guard'),('sales_saledelivery','sales_delivery_guard')]:
        schema_editor.execute(f'DROP TRIGGER {name} ON {s}.{table}')
    for signature in ['sales_delivery_invoice_reverse_guard()','sales_check_delivery()','sales_assert_delivery(uuid)','sales_delivery_guard()']:
        schema_editor.execute(f'DROP FUNCTION {s}.{signature}')


class Migration(migrations.Migration):
    dependencies=[('sales','0035_saledelivery_saledeliveryline')]
    operations=[migrations.RunPython(install,uninstall)]
