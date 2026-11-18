from importlib import import_module
from django.db import migrations,models
import django.db.models.deletion


SQL=r"""
CREATE FUNCTION {s}.inventory_check_order_reservation_plan(data jsonb) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE snap jsonb;c jsonb;h record;r record;o record;q record;cq record;sr record;kind text;
BEGIN
 snap=data->'reservation_snapshot';c=snap->'owner';kind=snap->>'kind';
 IF data->>'order_event_id' IS NULL AND data->>'order_hold_id' IS NULL THEN
  IF c IS NOT NULL AND c<>'null'::jsonb THEN RAISE EXCEPTION 'owner metadata requires actual typed owner' USING ERRCODE='23514';END IF;
  RETURN;
 END IF;
 SELECT id,revision_id,position,reservation_id INTO h FROM {s}.sales_orderhold WHERE id=(data->>'order_hold_id')::bigint;
 SELECT id,order_id,quote_id,positions INTO r FROM {s}.sales_orderrevision WHERE id=h.revision_id;
 SELECT id,branch_id,customer_id,shift_id,state,version,current_revision_id,confirmed_quote_id INTO o FROM {s}.sales_saleorder WHERE id=r.order_id;
 SELECT id,branch_id,customer_id,payload,as_of INTO q FROM {s}.sales_taxquote WHERE id=r.quote_id;
 SELECT id,branch_id,customer_id,payload,as_of INTO cq FROM {s}.sales_taxquote WHERE id=(c->>'confirmed_quote_id')::uuid;
 IF h.id IS NULL OR r.id IS NULL OR o.id IS NULL OR q.id IS NULL OR cq.id IS NULL
  OR jsonb_typeof(c) IS DISTINCT FROM 'object' OR kind NOT IN('reserve','cancel')
  OR data->>'order_event_id' IS DISTINCT FROM c->>'event_id' OR data->>'order_hold_id' IS DISTINCT FROM c->>'hold_id'
  OR h.reservation_id::text IS DISTINCT FROM snap->>'reservation_id' OR h.position IS DISTINCT FROM (c->>'position')::integer
  OR r.id::text IS DISTINCT FROM c->>'revision_id' OR o.id::text IS DISTINCT FROM c->>'order_id'
  OR o.current_revision_id<>r.id OR o.version IS DISTINCT FROM (c->>'before_version')::integer
  OR o.state IS DISTINCT FROM c->>'before_state' OR o.state<>(CASE WHEN kind='reserve' THEN 'draft' ELSE 'confirmed' END)
  OR o.version>=2147483647 OR o.branch_id::text IS DISTINCT FROM snap->>'branch_id'
  OR q.branch_id<>o.branch_id OR q.customer_id IS DISTINCT FROM o.customer_id
  OR cq.branch_id<>o.branch_id OR cq.customer_id IS DISTINCT FROM o.customer_id OR cq.payload IS DISTINCT FROM q.payload
  OR cq.as_of<>q.as_of OR (kind='cancel' AND o.confirmed_quote_id IS DISTINCT FROM cq.id)
  OR (q.payload->'sources'->(h.position-1)->'catalog'->>'variant_id') IS DISTINCT FROM snap->>'variant_id'
  OR (q.payload->'rows'->(h.position-1)->>'quantity')::bigint IS DISTINCT FROM (snap->>'reservation_quantity')::bigint
  OR (r.positions->>(h.position-1)) IS DISTINCT FROM snap->'position'->>'id'
  OR EXISTS(SELECT 1 FROM {s}.sales_orderevent WHERE id=(data->>'order_event_id')::uuid OR operation_key=(c->>'operation_key')::uuid)
  OR c->>'reason' IS DISTINCT FROM snap->>'reason' OR c->>'operation_key' IS NULL OR c->>'payload_digest' IS NULL
  OR EXISTS(SELECT 1 FROM {s}.sales_invoice WHERE order_id=o.id)
 THEN RAISE EXCEPTION 'actual current order/hold source required' USING ERRCODE='23514';END IF;
 IF kind='cancel' THEN
  SELECT * INTO sr FROM {s}.inventory_stockreservation WHERE id=h.reservation_id;
  IF sr.id IS NULL OR sr.cancelled OR sr.issued<>0 OR sr.released<>0 OR sr.held<>sr.quantity
   OR (snap->>'amount')::bigint<>sr.held THEN RAISE EXCEPTION 'changed order reservation cannot cancel' USING ERRCODE='23514';END IF;
 END IF;
END $$;

CREATE FUNCTION {s}.inventory_assert_order_reservation_history(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE ev record;src record;c jsonb;snap jsonb;h record;r record;e record;o record;q record;cq record;
BEGIN
 SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=target;
 IF ev.order_event_id IS NULL THEN RETURN;END IF;
 snap=ev.reservation_snapshot;c=snap->'owner';
 SELECT * INTO src FROM {s}.inventory_reservationevent WHERE id=ev.reservation_event_id;
 SELECT id,revision_id,position,reservation_id INTO h FROM {s}.sales_orderhold WHERE id=ev.order_hold_id;
 SELECT id,order_id,quote_id,positions INTO r FROM {s}.sales_orderrevision WHERE id=h.revision_id;
 SELECT * INTO e FROM {s}.sales_orderevent WHERE id=ev.order_event_id;
 SELECT id,branch_id,customer_id,current_revision_id,confirmed_quote_id INTO o FROM {s}.sales_saleorder WHERE id=r.order_id;
 SELECT id,branch_id,customer_id,payload INTO q FROM {s}.sales_taxquote WHERE id=r.quote_id;
 SELECT id,branch_id,customer_id,payload INTO cq FROM {s}.sales_taxquote WHERE id=(c->>'confirmed_quote_id')::uuid;
 IF NOT ev.sealed OR e.id IS NULL OR h.id IS NULL OR r.id IS NULL OR src.id IS NULL OR o.id IS NULL OR q.id IS NULL OR cq.id IS NULL
  OR e.kind NOT IN('confirmed','cancelled') OR e.kind<>(CASE WHEN src.kind='reserve' THEN 'confirmed' ELSE 'cancelled' END)
  OR src.kind NOT IN('reserve','cancel') OR e.order_id<>r.order_id OR e.created_by_id<>ev.created_by_id
  OR e.id::text IS DISTINCT FROM c->>'event_id' OR h.id::text IS DISTINCT FROM c->>'hold_id'
  OR h.reservation_id<>src.reservation_id OR r.id::text IS DISTINCT FROM c->>'revision_id' OR e.order_id::text IS DISTINCT FROM c->>'order_id'
  OR h.position IS DISTINCT FROM (c->>'position')::integer OR e.version::bigint IS DISTINCT FROM (c->>'before_version')::bigint+1
  OR e.operation_key::text IS DISTINCT FROM c->>'operation_key' OR e.payload_digest IS DISTINCT FROM c->>'payload_digest'
  OR e.reason IS DISTINCT FROM c->>'reason' OR e.reason IS DISTINCT FROM src.reason
  OR c->>'before_state' IS DISTINCT FROM (CASE WHEN src.kind='reserve' THEN 'draft' ELSE 'confirmed' END)
  OR o.current_revision_id<>r.id OR o.confirmed_quote_id IS DISTINCT FROM cq.id OR cq.payload IS DISTINCT FROM q.payload
  OR q.branch_id<>o.branch_id OR q.customer_id IS DISTINCT FROM o.customer_id
  OR o.branch_id::text IS DISTINCT FROM snap->>'branch_id'
  OR (q.payload->'sources'->(h.position-1)->'catalog'->>'variant_id') IS DISTINCT FROM snap->>'variant_id'
  OR (q.payload->'rows'->(h.position-1)->>'quantity')::bigint IS DISTINCT FROM src.quantity
  OR (r.positions->>(h.position-1)) IS DISTINCT FROM snap->'position'->>'id'
  OR NOT EXISTS(SELECT 1 FROM {s}.access_auditevent WHERE actor_id=e.created_by_id AND action='sales.order.'||e.kind AND target_id=e.order_id::text)
 THEN RAISE EXCEPTION 'saved owning order source mismatch' USING ERRCODE='23514';END IF;
END $$;

CREATE FUNCTION {s}.inventory_assert_order_receipt(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE e record;r uuid;needed bigint;ev record;
BEGIN
 SELECT * INTO e FROM {s}.sales_orderevent WHERE id=target;
 SELECT current_revision_id INTO r FROM {s}.sales_saleorder WHERE id=e.order_id;
 SELECT count(*) INTO needed FROM {s}.sales_orderhold WHERE revision_id=r;
 IF e.id IS NULL OR e.kind NOT IN('confirmed','cancelled')
  OR (SELECT count(*) FROM {s}.inventory_costvalueevent WHERE order_event_id=e.id)<>needed THEN
  RAISE EXCEPTION 'order receipt lacks exact valued hold coverage' USING ERRCODE='23514';END IF;
 FOR ev IN SELECT id FROM {s}.inventory_costvalueevent WHERE order_event_id=e.id LOOP
  PERFORM {s}.inventory_assert_reservation_history(ev.id);
  PERFORM {s}.inventory_assert_order_reservation_history(ev.id);
 END LOOP;
END $$;

CREATE FUNCTION {s}.inventory_complete_order_reservation_source() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE ev record;e record;o record;
BEGIN
 SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=NEW.id;
 IF ev.order_event_id IS NULL THEN RETURN NULL;END IF;
 PERFORM {s}.inventory_assert_order_receipt(ev.order_event_id);
 SELECT * INTO e FROM {s}.sales_orderevent WHERE id=ev.order_event_id;
 SELECT version,state INTO o FROM {s}.sales_saleorder WHERE id=e.order_id;
 IF o.version<>e.version OR o.state<>(CASE WHEN e.kind='confirmed' THEN 'confirmed' ELSE 'cancelled' END) THEN
  RAISE EXCEPTION 'order and inventory effects must complete together' USING ERRCODE='23514';END IF;
 RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER inventory_order_source_complete AFTER INSERT ON {s}.inventory_costvalueevent
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.inventory_complete_order_reservation_source();

CREATE FUNCTION {s}.inventory_complete_order_reservation_event() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE branch uuid;
BEGIN
 IF NEW.kind NOT IN('confirmed','cancelled') THEN RETURN NULL;END IF;
 SELECT branch_id INTO branch FROM {s}.sales_saleorder WHERE id=NEW.order_id;
 IF EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent WHERE order_event_id=NEW.id)
  OR EXISTS(SELECT 1 FROM {s}.inventory_costepoch ep JOIN {s}.inventory_costopening op ON op.id=ep.opening_id
    WHERE op.branch_id=branch AND ep.sealed AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costopening c WHERE c.reverses_id=op.id)) THEN
  PERFORM {s}.inventory_assert_order_receipt(NEW.id);
 END IF;
 RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER inventory_order_event_coverage AFTER INSERT ON {s}.sales_orderevent
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.inventory_complete_order_reservation_event();

CREATE FUNCTION {s}.inventory_protect_order_reservation() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 IF TG_TABLE_NAME='sales_orderevent' THEN
  IF NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent WHERE order_event_id=OLD.id) THEN
   IF TG_OP='DELETE' THEN RETURN OLD;END IF;RETURN NEW;END IF;
 ELSIF TG_TABLE_NAME='sales_orderhold' THEN
  IF NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent WHERE order_hold_id=OLD.id) THEN
   IF TG_OP='DELETE' THEN RETURN OLD;END IF;RETURN NEW;END IF;
 ELSIF TG_TABLE_NAME='sales_orderrevision' THEN
  IF NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent ev JOIN {s}.sales_orderhold h ON h.id=ev.order_hold_id WHERE h.revision_id=OLD.id) THEN
   IF TG_OP='DELETE' THEN RETURN OLD;END IF;RETURN NEW;END IF;
 ELSE
  IF NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent ev JOIN {s}.sales_orderhold h ON h.id=ev.order_hold_id
   JOIN {s}.sales_orderrevision r ON r.id=h.revision_id WHERE r.quote_id=OLD.id OR (ev.reservation_snapshot->'owner'->>'confirmed_quote_id')::uuid=OLD.id) THEN
   IF TG_OP='DELETE' THEN RETURN OLD;END IF;RETURN NEW;END IF;
 END IF;
 RAISE EXCEPTION 'valued order source links immutable' USING ERRCODE='23514';
END $$;
"""


def definitions():
    prior=import_module('inventory.migrations.0020_reservation_coverage')
    extract=import_module('inventory.migrations.0018_delivery_source_guards').function
    result={}
    for name in ('inventory_reservation_budget','inventory_check_reservation_plan','inventory_reservation_allowed','inventory_complete_reservation_value','inventory_assert_reservation_history'):
        result[name]=extract(prior.SQL,name,prefix='CREATE FUNCTION').replace('CREATE FUNCTION','CREATE OR REPLACE FUNCTION',1)
    result['inventory_reservation_budget']=result['inventory_reservation_budget'].replace("WHEN (snap->>'held_after')::bigint=0 THEN -1", "WHEN (snap->>'held_after')::bigint=0 AND (snap->'reservation_before'->>'held')::bigint>0 THEN -1")
    plan=result['inventory_check_reservation_plan']
    plan=plan.replace("kind NOT IN('reserve','release') OR amount IS NULL OR amount NOT BETWEEN 1 AND 1000000", "kind NOT IN('reserve','release','cancel') OR amount IS NULL OR amount NOT BETWEEN 0 AND 1000000 OR (kind<>'cancel' AND amount=0)")
    plan=plan.replace(' PERFORM {s}.inventory_assert_current_book(ep.id,NULL,NULL);',' PERFORM {s}.inventory_check_order_reservation_plan(data);\n PERFORM {s}.inventory_assert_current_book(ep.id,NULL,NULL);',1)
    plan=plan.replace('OR EXISTS(SELECT 1 FROM {s}.sales_orderhold WHERE reservation_id=sr.id)',"OR (EXISTS(SELECT 1 FROM {s}.sales_orderhold WHERE reservation_id=sr.id) AND data->>'order_event_id' IS NULL)\n   OR (kind='cancel' AND amount<>sr.held)")
    result['inventory_check_reservation_plan']=plan
    allowed=result['inventory_reservation_allowed'].replace("snap->>'kind'='release' AND op='UPDATE'","snap->>'kind' IN('release','cancel') AND op='UPDATE' AND NOT (oldj->>'cancelled')::boolean")
    allowed=allowed.replace("ARRAY['held','released','version']","ARRAY['held','released','version','cancelled']")
    allowed=allowed.replace("AND NOT (newj->>'cancelled')::boolean", "AND (newj->>'cancelled')::boolean=(snap->>'kind'='cancel')")
    result['inventory_reservation_allowed']=allowed
    result['inventory_complete_reservation_value']=result['inventory_complete_reservation_value'].replace('sr.id IS NULL OR sr.cancelled OR','sr.id IS NULL OR sr.cancelled IS DISTINCT FROM (snap->>\'kind\'=\'cancel\') OR')
    # During a batch, the actual owner event is a deferred FK. Once it exists, verify history too.
    result['inventory_assert_reservation_history']=result['inventory_assert_reservation_history'].replace('END $$;', ''' IF ev.order_event_id IS NOT NULL AND EXISTS(SELECT 1 FROM {s}.sales_orderevent WHERE id=ev.order_event_id) THEN
  PERFORM {s}.inventory_assert_order_reservation_history(target);
 END IF;
END $$;''',1)
    return result


def install(apps,editor):
    s=editor.quote_name(editor.connection.schema_name)
    editor.execute(SQL.replace('{s}',s))
    for definition in definitions().values():
        editor.execute(definition.replace('{s}',s).replace('TENANT_NAME',editor.quote_value(editor.connection.schema_name)))
    for table in ('sales_orderevent','sales_orderhold','sales_orderrevision','sales_taxquote'):
        editor.execute(f'CREATE TRIGGER inventory_order_history BEFORE UPDATE OR DELETE ON {s}.{table} FOR EACH ROW EXECUTE FUNCTION {s}.inventory_protect_order_reservation()')
    for signature in ('inventory_check_order_reservation_plan(jsonb)','inventory_assert_order_reservation_history(uuid)',
        'inventory_assert_order_receipt(uuid)','inventory_complete_order_reservation_source()',
        'inventory_complete_order_reservation_event()','inventory_protect_order_reservation()'):
        editor.execute(f'REVOKE ALL ON FUNCTION {s}.{signature} FROM PUBLIC')


def uninstall(apps,editor):
    Event=apps.get_model('inventory','CostValueEvent')
    if (Event.objects.filter(reservation_event_id__isnull=False).exists()
        or Event.objects.filter(delivery_id__isnull=False).exists()
        or apps.get_model('inventory','CostDeliveryAllocation').objects.exists()
        or Event.objects.filter(source__reverses__isnull=False,lines__before_version__gt=1).exists()):
        raise RuntimeError('Refuse lossy lifecycle downgrade with reservation/workflow/delivery history')
    s=editor.quote_name(editor.connection.schema_name)
    prior=import_module('inventory.migrations.0020_reservation_coverage')
    extract=import_module('inventory.migrations.0018_delivery_source_guards').function
    for name in definitions():
        editor.execute(extract(prior.SQL,name,prefix='CREATE FUNCTION').replace('CREATE FUNCTION','CREATE OR REPLACE FUNCTION',1).replace('{s}',s).replace('TENANT_NAME',editor.quote_value(editor.connection.schema_name)))
    editor.execute(f'DROP TRIGGER inventory_order_source_complete ON {s}.inventory_costvalueevent')
    editor.execute(f'DROP TRIGGER inventory_order_event_coverage ON {s}.sales_orderevent')
    for table in ('sales_orderevent','sales_orderhold','sales_orderrevision','sales_taxquote'):
        editor.execute(f'DROP TRIGGER inventory_order_history ON {s}.{table}')
    for signature in ('inventory_check_order_reservation_plan(jsonb)','inventory_assert_order_reservation_history(uuid)',
        'inventory_assert_order_receipt(uuid)','inventory_complete_order_reservation_source()',
        'inventory_complete_order_reservation_event()','inventory_protect_order_reservation()'):
        editor.execute(f'DROP FUNCTION {s}.{signature}')


class Migration(migrations.Migration):
    dependencies=[('inventory','0020_reservation_coverage')]
    operations=[
        migrations.AddField(model_name='costvalueevent',name='order_event',field=models.ForeignKey(null=True,db_index=False,on_delete=django.db.models.deletion.PROTECT,related_name='cost_events',to='sales.orderevent')),
        migrations.AddField(model_name='costvalueevent',name='order_hold',field=models.ForeignKey(null=True,on_delete=django.db.models.deletion.PROTECT,related_name='cost_events',to='sales.orderhold')),
        migrations.AddConstraint(model_name='costvalueevent',constraint=models.CheckConstraint(condition=models.Q(order_event__isnull=True,order_hold__isnull=True)|models.Q(order_event__isnull=False,order_hold__isnull=False,reservation_event__isnull=False),name='inventory_reservation_owner')),
        migrations.AddConstraint(model_name='costvalueevent',constraint=models.UniqueConstraint(fields=['order_event','order_hold'],name='inventory_order_hold_source')),
        migrations.RunPython(install,uninstall),
    ]
