import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


SQL = """
CREATE FUNCTION {s}.inventory_assert_count(target uuid) RETURNS uuid
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE
 c {s}.inventory_costcount%ROWTYPE;
 op {s}.inventory_stockoperation%ROWTYPE;
 ev {s}.inventory_costvalueevent%ROWTYPE;
 vl {s}.inventory_costvalueline%ROWTYPE;
 j {s}.finance_journalentry%ROWTYPE;
BEGIN
 SELECT * INTO c FROM {s}.inventory_costcount WHERE id=target;
 IF NOT FOUND THEN RAISE EXCEPTION 'count source not found' USING ERRCODE='23514'; END IF;
 IF NOT c.sealed THEN RAISE EXCEPTION 'count source must be sealed' USING ERRCODE='23514'; END IF;

 SELECT * INTO op FROM {s}.inventory_stockoperation WHERE id=c.stock_operation_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'count stock operation missing' USING ERRCODE='23514'; END IF;

 IF c.reverses_id IS NULL THEN
  IF op.kind<>'count' THEN RAISE EXCEPTION 'count operation kind mismatch' USING ERRCODE='23514'; END IF;
 ELSE
  IF op.kind<>'reversal' THEN RAISE EXCEPTION 'correction operation kind mismatch' USING ERRCODE='23514'; END IF;
 END IF;

 IF c.kind='unchanged' THEN
  IF c.quantity_delta<>0 OR c.value_delta<>0 OR c.variance_account_id IS NOT NULL THEN
   RAISE EXCEPTION 'unchanged count must have zero deltas and no variance account' USING ERRCODE='23514';
  END IF;
  IF EXISTS(SELECT 1 FROM {s}.finance_journalentry WHERE cost_count_id=c.id) THEN
   RAISE EXCEPTION 'unchanged count must have no journal entry' USING ERRCODE='23514';
  END IF;
 ELSE
  SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE cost_count_id=c.id;
  IF NOT FOUND THEN RAISE EXCEPTION 'count value event missing' USING ERRCODE='23514'; END IF;
  IF NOT ev.sealed THEN RAISE EXCEPTION 'count value event must be sealed' USING ERRCODE='23514'; END IF;

  SELECT * INTO vl FROM {s}.inventory_costvalueline WHERE event_id=ev.id;
  IF NOT FOUND THEN RAISE EXCEPTION 'count value line missing' USING ERRCODE='23514'; END IF;

  IF c.kind='loss' THEN
   IF c.quantity_delta>=0 OR c.value_delta<=0 THEN
    RAISE EXCEPTION 'loss count requires negative quantity delta and positive value delta' USING ERRCODE='23514';
   END IF;
   IF vl.before_quantity - vl.after_quantity <> abs(c.quantity_delta)
    OR vl.before_value - vl.after_value <> c.value_delta THEN
    RAISE EXCEPTION 'loss value line transition mismatch' USING ERRCODE='23514';
   END IF;
   SELECT * INTO j FROM {s}.finance_journalentry WHERE cost_count_id=c.id;
   IF NOT FOUND THEN RAISE EXCEPTION 'loss count journal entry missing' USING ERRCODE='23514'; END IF;
   IF j.total_debit<>c.value_delta OR j.total_credit<>c.value_delta THEN
    RAISE EXCEPTION 'loss journal entry amount mismatch' USING ERRCODE='23514';
   END IF;
  ELSIF c.kind='gain' THEN
   IF c.quantity_delta<=0 OR c.value_delta<0 THEN
    RAISE EXCEPTION 'gain count requires positive quantity delta and non-negative value delta' USING ERRCODE='23514';
   END IF;
   IF vl.after_quantity - vl.before_quantity <> c.quantity_delta
    OR vl.after_value - vl.before_value <> c.value_delta THEN
    RAISE EXCEPTION 'gain value line transition mismatch' USING ERRCODE='23514';
   END IF;
   IF c.value_delta>0 THEN
    SELECT * INTO j FROM {s}.finance_journalentry WHERE cost_count_id=c.id;
    IF NOT FOUND THEN RAISE EXCEPTION 'gain journal entry missing' USING ERRCODE='23514'; END IF;
    IF j.total_debit<>c.value_delta OR j.total_credit<>c.value_delta THEN
     RAISE EXCEPTION 'gain journal entry amount mismatch' USING ERRCODE='23514';
    END IF;
   END IF;
  END IF;
 END IF;

 RETURN target;
END $$;

CREATE FUNCTION {s}.inventory_count_complete() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 IF TG_OP='UPDATE' THEN
  IF OLD.sealed AND NEW.sealed AND to_jsonb(OLD)<>to_jsonb(NEW) THEN
   RAISE EXCEPTION 'sealed count is immutable' USING ERRCODE='23514';
  END IF;
 ELSIF TG_OP='DELETE' THEN
  IF OLD.sealed THEN RAISE EXCEPTION 'sealed count cannot be deleted' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.inventory_assert_count_journal(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE j {s}.finance_journalentry%ROWTYPE; c {s}.inventory_costcount%ROWTYPE;
BEGIN
 SELECT * INTO j FROM {s}.finance_journalentry WHERE id=target;
 IF NOT FOUND THEN RAISE EXCEPTION 'count journal entry missing' USING ERRCODE='23514'; END IF;
 SELECT * INTO c FROM {s}.inventory_costcount WHERE id=j.cost_count_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'count source missing' USING ERRCODE='23514'; END IF;
 IF c.kind='unchanged' OR (c.kind='gain' AND c.value_delta=0) THEN
  RAISE EXCEPTION 'zero variance count must have no journal entry' USING ERRCODE='23514'; END IF;
 IF j.branch_id<>c.branch_id OR j.period_id<>c.period_id OR j.entry_date<>c.day
  OR j.total_debit<>c.value_delta OR j.total_credit<>c.value_delta THEN
  RAISE EXCEPTION 'count journal header mismatch' USING ERRCODE='23514'; END IF;
 IF NOT EXISTS(SELECT 1 FROM {s}.finance_journaloperation WHERE entry_id=j.id AND kind='count_cost_posted') THEN
  RAISE EXCEPTION 'count journal operation missing' USING ERRCODE='23514'; END IF;
END $$;

CREATE FUNCTION {s}.inventory_check_count_value(tab text, op text, oldj jsonb, newj jsonb) RETURNS boolean
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE ev record; c record; data jsonb; other text; original record;
BEGIN
 data=CASE WHEN op='DELETE' THEN oldj ELSE newj END;
 IF data->>'cost_count_id' IS NULL AND oldj->>'cost_count_id' IS NULL THEN RETURN false; END IF;
 IF tab='inventory_costvalueevent' AND op='UPDATE' AND pg_trigger_depth()>1
  AND NOT (oldj->>'sealed')::boolean AND (newj->>'sealed')::boolean AND oldj-'sealed'=newj-'sealed' THEN RETURN true; END IF;
 IF op<>'INSERT' THEN RAISE EXCEPTION 'typed count value immutable' USING ERRCODE='23514'; END IF;
 IF tab='inventory_costvalueevent' THEN
  SELECT * INTO c FROM {s}.inventory_costcount WHERE id=(data->>'cost_count_id')::uuid;
  IF c.id IS NULL OR c.kind='unchanged' OR (data->>'sealed')::boolean
   OR data->>'epoch_id' IS DISTINCT FROM c.epoch_id::text
   OR data->>'created_by_id' IS DISTINCT FROM c.created_by_id::text
   OR data->>'operation_key'='00000000-0000-0000-0000-000000000000' THEN
   RAISE EXCEPTION 'actual pending count event required' USING ERRCODE='23514'; END IF;
  FOREACH other IN ARRAY ARRAY['source_id','empty_source_id','delivery_id','sale_return_id','reservation_event_id','order_event_id','order_hold_id','transfer_id','transfer_side','reservation_snapshot','delivery_snapshot','return_snapshot'] LOOP
   IF data->>other IS NOT NULL THEN RAISE EXCEPTION 'mixed count source family denied' USING ERRCODE='23514'; END IF;
  END LOOP;
  IF c.reverses_id IS NULL THEN
   IF data->>'reverses_id' IS NOT NULL THEN RAISE EXCEPTION 'unexpected event correction' USING ERRCODE='23514'; END IF;
  ELSE
   SELECT * INTO original FROM {s}.inventory_costvalueevent WHERE cost_count_id=c.reverses_id;
   IF data->>'reverses_id' IS DISTINCT FROM original.id::text THEN RAISE EXCEPTION 'original value event required' USING ERRCODE='23514'; END IF;
  END IF;
 ELSE
  SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=(data->>'event_id')::uuid;
  SELECT * INTO c FROM {s}.inventory_costcount WHERE id=ev.cost_count_id;
  IF c.id IS NULL OR ev.sealed OR data->>'cost_count_id' IS DISTINCT FROM c.id::text
   OR (data->>'before_version')::integer+1 IS DISTINCT FROM (data->>'after_version')::bigint THEN
   RAISE EXCEPTION 'exact count value line required' USING ERRCODE='23514'; END IF;
  IF c.kind='loss' THEN
   IF (data->>'before_quantity')::bigint - (data->>'after_quantity')::bigint <> abs(c.quantity_delta)
    OR (data->>'before_value')::numeric - (data->>'after_value')::numeric <> c.value_delta THEN
    RAISE EXCEPTION 'loss value line transition mismatch' USING ERRCODE='23514'; END IF;
  ELSIF c.kind='gain' THEN
   IF (data->>'after_quantity')::bigint - (data->>'before_quantity')::bigint <> c.quantity_delta
    OR (data->>'after_value')::numeric - (data->>'before_value')::numeric <> c.value_delta THEN
    RAISE EXCEPTION 'gain value line transition mismatch' USING ERRCODE='23514'; END IF;
  END IF;
  FOREACH other IN ARRAY ARRAY['source_line_id','empty_source_id','delivery_id','sale_return_id','reservation_event_id','transfer_id'] LOOP
   IF data->>other IS NOT NULL THEN RAISE EXCEPTION 'mixed count value line denied' USING ERRCODE='23514'; END IF;
  END LOOP;
  IF c.reverses_id IS NULL THEN
   IF data->>'reverses_id' IS NOT NULL THEN RAISE EXCEPTION 'unexpected line correction' USING ERRCODE='23514'; END IF;
  ELSE
   SELECT * INTO original FROM {s}.inventory_costvalueline WHERE cost_count_id=c.reverses_id;
   IF data->>'reverses_id' IS DISTINCT FROM original.id::text THEN RAISE EXCEPTION 'saved count value line required' USING ERRCODE='23514'; END IF;
  END IF;
 END IF;
 RETURN true;
END $$;

CREATE FUNCTION {s}.inventory_complete_count_value(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE ev record; line record; c record;
BEGIN
 SELECT * INTO ev FROM {s}.inventory_costvalueevent WHERE id=target;
 SELECT * INTO c FROM {s}.inventory_costcount WHERE id=ev.cost_count_id;
 SELECT * INTO line FROM {s}.inventory_costvalueline WHERE event_id=ev.id;
 IF NOT EXISTS(SELECT 1 FROM {s}.inventory_costpool WHERE id=line.pool_id AND quantity=line.before_quantity
  AND value=line.before_value AND version=line.before_version) THEN
  RAISE EXCEPTION 'count pool changed before completion' USING ERRCODE='23514'; END IF;
 UPDATE {s}.inventory_costvalueevent SET sealed=true WHERE id=ev.id;
 UPDATE {s}.inventory_costpool SET quantity=line.after_quantity, value=line.after_value, version=line.after_version,
  balance_version=(c.snapshot->'pool'->>'balance_version')::bigint+1 WHERE id=line.pool_id;
END $$;

CREATE FUNCTION {s}.inventory_complete_count() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE c {s}.inventory_costcount%ROWTYPE;
BEGIN
 SELECT * INTO c FROM {s}.inventory_costcount WHERE id=NEW.id;
 IF c.kind='unchanged' THEN
  UPDATE {s}.inventory_costpool SET balance_version=(c.snapshot->'pool'->>'balance_version')::bigint+1
   WHERE epoch_id=c.epoch_id AND variant_id=c.variant_id;
 END IF;
 RETURN NULL;
END $$;

CREATE FUNCTION {s}.inventory_count_stock_allowed(tab text, op text, oldj jsonb, newj jsonb) RETURNS boolean
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE c record;
BEGIN
 IF op='DELETE' THEN RETURN false; END IF;
 FOR c IN SELECT * FROM {s}.inventory_costcount WHERE NOT sealed LOOP
  IF tab='inventory_stockbalance' AND op='UPDATE' AND newj->>'branch_id'=c.branch_id::text
   AND newj->>'variant_id'=c.variant_id::text
   AND (oldj-ARRAY['on_hand','version'])=(newj-ARRAY['on_hand','version'])
   AND (newj->>'on_hand')::bigint=(oldj->>'on_hand')::bigint + c.quantity_delta
   AND (newj->>'version')::integer=(oldj->>'version')::integer + 1
   AND (newj->>'reserved')::bigint=(oldj->>'reserved')::bigint THEN
   RETURN true;
  END IF;
  IF tab='inventory_stockmovement' AND op='INSERT'
   AND newj->>'operation_id'=c.stock_operation_id::text
   AND newj->>'branch_id'=c.branch_id::text
   AND newj->>'variant_id'=c.variant_id::text
   AND (newj->>'delta')::bigint=c.quantity_delta
   AND (newj->>'after')::bigint=(newj->>'before')::bigint + c.quantity_delta
   AND newj->>'receipt_id' IS NULL AND newj->>'reservation_event_id' IS NULL AND newj->>'sale_return_line_id' IS NULL THEN
   RETURN true;
  END IF;
  IF tab='inventory_stockposition' AND op='UPDATE' AND c.position_id IS NOT NULL
   AND newj->>'id'=c.position_id::text
   AND newj->>'branch_id'=c.branch_id::text
   AND (oldj-ARRAY['on_hand','version'])=(newj-ARRAY['on_hand','version'])
   AND (newj->>'on_hand')::bigint=(oldj->>'on_hand')::bigint + c.quantity_delta
   AND (newj->>'version')::integer=(oldj->>'version')::integer + 1
   AND (newj->>'reserved')::bigint=(oldj->>'reserved')::bigint THEN
   RETURN true;
  END IF;
 END LOOP;
 RETURN false;
END $$;

CREATE FUNCTION {s}.inventory_protect_count_history() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 PERFORM key FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF TG_OP<>'INSERT' AND EXISTS(SELECT 1 FROM {s}.inventory_costcount bound
  WHERE bound.stock_operation_id::text IN(to_jsonb(OLD)->>'id',to_jsonb(NEW)->>'id')) THEN
  RAISE EXCEPTION 'count stock operation history immutable' USING ERRCODE='23514';END IF;
 IF TG_OP='INSERT' AND EXISTS(SELECT 1 FROM {s}.inventory_costcount original
  WHERE original.stock_operation_id=NEW.reverses_id AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costcount correction
   WHERE correction.stock_operation_id=NEW.id AND correction.reverses_id=original.id AND NOT correction.sealed)) THEN
  RAISE EXCEPTION 'typed saved count correction required' USING ERRCODE='23514';END IF;
 IF TG_OP='DELETE' THEN RETURN OLD;END IF;RETURN NEW;
END $$;

CREATE TRIGGER inventory_count_complete BEFORE UPDATE OR DELETE ON {s}.inventory_costcount
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_count_complete();

CREATE CONSTRAINT TRIGGER inventory_count_deferred AFTER INSERT ON {s}.inventory_costcount
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.inventory_complete_count();

CREATE TRIGGER inventory_count_operation_history BEFORE INSERT OR UPDATE OR DELETE ON {s}.inventory_stockoperation
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_protect_count_history();
"""


def definition(editor, signature):
    with editor.connection.cursor() as cursor:
        cursor.execute('SELECT pg_get_functiondef(to_regprocedure(%s))', [editor.connection.schema_name+'.'+signature])
        value = cursor.fetchone()[0]
    if value is None:
        raise RuntimeError('Missing count prerequisite '+signature)
    return value


def patches(s):
    def block(name, value):
        return '\n -- COUNT_BEGIN_'+name+'\n'+value.replace('{s}', s)+'\n -- COUNT_END_'+name+'\n'
    begin = 'BEGIN\n'
    return {
        'inventory_guard_value_event()': [(begin, begin+block('value', r"""
 IF {s}.inventory_check_count_value(TG_TABLE_NAME,TG_OP,CASE WHEN TG_OP='INSERT' THEN NULL ELSE to_jsonb(OLD) END,
  CASE WHEN TG_OP='DELETE' THEN NULL ELSE to_jsonb(NEW) END) THEN RETURN NEW;END IF;
"""))],
        'inventory_complete_value_event()': [(" IF ev.sealed THEN RETURN NULL; END IF;", " IF ev.sealed THEN RETURN NULL; END IF;"+block('complete', " IF ev.cost_count_id IS NOT NULL THEN PERFORM {s}.inventory_complete_count_value(ev.id);RETURN NULL;END IF;"))],
        'inventory_guard_cost_pool()': [(begin, begin+block('pool', r"""
 IF TG_OP='UPDATE' AND pg_trigger_depth()>1 AND (to_jsonb(OLD)-ARRAY['quantity','value','version','balance_version','reserved'])=(to_jsonb(NEW)-ARRAY['quantity','value','version','balance_version','reserved'])
 AND EXISTS(SELECT 1 FROM {s}.inventory_costcount c WHERE NOT c.sealed AND c.epoch_id=OLD.epoch_id AND c.variant_id=OLD.variant_id
  AND (
   (c.kind='unchanged' AND NEW.quantity=OLD.quantity AND NEW.value=OLD.value AND NEW.version=OLD.version
    AND NEW.reserved=OLD.reserved AND NEW.balance_version::bigint=(c.snapshot->'pool'->>'balance_version')::bigint+1)
   OR
   (c.kind IN('loss','gain') AND EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent e JOIN {s}.inventory_costvalueline l ON l.event_id=e.id
    WHERE e.cost_count_id=c.id AND e.sealed AND l.pool_id=OLD.id AND l.before_quantity=OLD.quantity AND l.before_value=OLD.value
    AND l.before_version=OLD.version AND l.after_quantity=NEW.quantity AND l.after_value=NEW.value AND l.after_version=NEW.version
    AND NEW.reserved=OLD.reserved AND NEW.balance_version::bigint=(c.snapshot->'pool'->>'balance_version')::bigint+1))
  ))
 THEN RETURN NEW;END IF;
"""))],
        'inventory_fence_opening_stock()': [(begin, begin+block('stock', " IF {s}.inventory_count_stock_allowed(TG_TABLE_NAME,TG_OP,CASE WHEN TG_OP='INSERT' THEN NULL ELSE to_jsonb(OLD) END,CASE WHEN TG_OP='DELETE' THEN NULL ELSE to_jsonb(NEW) END) THEN RETURN NEW;END IF;"))],
        'inventory_assert_current_book(uuid,uuid,uuid)': [(" IF net<>amount THEN", block('book', r"""
 FOR ev IN SELECT * FROM {s}.inventory_costvalueevent WHERE epoch_id=ep.id AND cost_count_id IS NOT NULL LOOP
  PERFORM {s}.inventory_assert_count(ev.cost_count_id);
  net=net+(SELECT sum(after_value-before_value) FROM {s}.inventory_costvalueline WHERE event_id=ev.id);
  IF closing_source IS NOT NULL AND ev.reverses_id IS NULL AND NOT EXISTS(SELECT 1 FROM {s}.inventory_costvalueevent c WHERE c.reverses_id=ev.id)
  THEN RAISE EXCEPTION 'pending count prevents retirement' USING ERRCODE='23514';END IF;
 END LOOP;
""")+" IF net<>amount THEN")],
        'finance_validate_journal()': [
            ('original.cost_transfer_id AS original_cost_transfer,', 'original.cost_count_id AS original_cost_count, original.cost_transfer_id AS original_cost_transfer,'),
            ('        IF NOT FOUND THEN CONTINUE; END IF;', '        IF NOT FOUND THEN CONTINUE; END IF;'+block('finance', r"""
 IF item.cost_count_id IS NOT NULL THEN
  PERFORM {s}.inventory_assert_count_journal(item.id);PERFORM {s}.inventory_assert_count(item.cost_count_id);CONTINUE;
 END IF;
 IF item.original_cost_count IS NOT NULL THEN RAISE EXCEPTION 'saved count correction required' USING ERRCODE='23514';END IF;
"""))],
    }


FUNCTIONS = (
    'inventory_assert_count(uuid)',
    'inventory_count_complete()',
    'inventory_assert_count_journal(uuid)',
    'inventory_check_count_value(text,text,jsonb,jsonb)',
    'inventory_complete_count_value(uuid)',
    'inventory_complete_count()',
    'inventory_count_stock_allowed(text,text,jsonb,jsonb)',
    'inventory_protect_count_history()',
)


def install(apps, editor):
    s = editor.quote_name(editor.connection.schema_name)
    editor.execute(SQL.format(s=s), params=None)
    for trigger in ('inventory_count_storage_gate', 'inventory_count_storage_truncate'):
        editor.execute(f'DROP TRIGGER IF EXISTS {trigger} ON {s}.inventory_costcount')
    editor.execute(f'DROP FUNCTION IF EXISTS {s}.inventory_gate_count_storage()')
    for table in ('finance_journalentry', 'finance_journaloperation'):
        editor.execute(f'DROP TRIGGER IF EXISTS count_family_gate ON {s}.{table}')
    editor.execute(f'DROP FUNCTION IF EXISTS {s}.finance_gate_count_family()')
    for signature, changes in patches(s).items():
        text = definition(editor, signature)
        for old, new in changes:
            if text.count(old) != 1:
                raise RuntimeError('Unexpected count guard '+signature+' '+old[:50])
            text = text.replace(old, new, 1)
        editor.execute(text, params=None)
    for signature in FUNCTIONS:
        editor.execute(f'REVOKE ALL ON FUNCTION {s}.{signature} FROM PUBLIC')


def uninstall(apps, editor):
    alias = editor.connection.alias
    if apps.get_model('inventory', 'CostCount').objects.using(alias).exists():
        raise RuntimeError('Refuse lossy count downgrade: retained count history.')
    s = editor.quote_name(editor.connection.schema_name)
    editor.execute(f'DROP TRIGGER IF EXISTS inventory_count_operation_history ON {s}.inventory_stockoperation')
    editor.execute(f'DROP TRIGGER IF EXISTS inventory_count_deferred ON {s}.inventory_costcount')
    editor.execute(f'DROP TRIGGER IF EXISTS inventory_count_complete ON {s}.inventory_costcount')
    for signature, changes in reversed(list(patches(s).items())):
        text = definition(editor, signature)
        for old, new in reversed(changes):
            if text.count(new) != 1:
                raise RuntimeError('Unexpected count guard uninstall '+signature)
            text = text.replace(new, old, 1)
        editor.execute(text, params=None)
    for signature in reversed(FUNCTIONS):
        editor.execute(f'DROP FUNCTION IF EXISTS {s}.{signature}')


class Migration(migrations.Migration):

    dependencies = [
        ('inventory', '0029_costcount'),
        ('finance', '0019_journalentry_cost_count_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='costvalueevent',
            name='inventory_value_event_one_source',
        ),
        migrations.RemoveConstraint(
            model_name='costvalueline',
            name='inventory_value_line_one_source',
        ),
        migrations.AddField(
            model_name='costvalueevent',
            name='cost_count',
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='events', to='inventory.costcount'),
        ),
        migrations.AddField(
            model_name='costvalueline',
            name='cost_count',
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='value_lines', to='inventory.costcount'),
        ),
        migrations.AddConstraint(
            model_name='costvalueevent',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(models.Q(models.Q(('delivery__isnull', True), ('empty_source__isnull', True), ('reservation_event__isnull', True), ('sale_return__isnull', True), ('source__isnull', False)), models.Q(('delivery__isnull', True), ('empty_source__isnull', False), ('reservation_event__isnull', True), ('sale_return__isnull', True), ('source__isnull', True)), models.Q(('delivery__isnull', False), ('empty_source__isnull', True), ('reservation_event__isnull', True), ('sale_return__isnull', True), ('source__isnull', True)), models.Q(('delivery__isnull', True), ('empty_source__isnull', True), ('reservation_event__isnull', False), ('sale_return__isnull', True), ('source__isnull', True)), models.Q(('delivery__isnull', True), ('empty_source__isnull', True), ('reservation_event__isnull', True), ('sale_return__isnull', False), ('source__isnull', True)), _connector='OR'), ('cost_count__isnull', True), ('transfer__isnull', True), ('transfer_side__isnull', True)), models.Q(('cost_count__isnull', True), ('delivery__isnull', True), ('empty_source__isnull', True), ('reservation_event__isnull', True), ('sale_return__isnull', True), ('source__isnull', True), ('transfer__isnull', False), ('transfer_side__in', ['source', 'destination'])), models.Q(('cost_count__isnull', False), ('delivery__isnull', True), ('empty_source__isnull', True), ('reservation_event__isnull', True), ('sale_return__isnull', True), ('source__isnull', True), ('transfer__isnull', True), ('transfer_side__isnull', True)), _connector='OR'), name='inventory_value_event_one_source'),
        ),
        migrations.AddConstraint(
            model_name='costvalueline',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(models.Q(models.Q(('delivery__isnull', True), ('empty_source__isnull', True), ('reservation_event__isnull', True), ('sale_return__isnull', True), ('source_line__isnull', False)), models.Q(('delivery__isnull', True), ('empty_source__isnull', False), ('reservation_event__isnull', True), ('sale_return__isnull', True), ('source_line__isnull', True)), models.Q(('delivery__isnull', False), ('empty_source__isnull', True), ('reservation_event__isnull', True), ('sale_return__isnull', True), ('source_line__isnull', True)), models.Q(('delivery__isnull', True), ('empty_source__isnull', True), ('reservation_event__isnull', False), ('sale_return__isnull', True), ('source_line__isnull', True)), models.Q(('delivery__isnull', True), ('empty_source__isnull', True), ('reservation_event__isnull', True), ('sale_return__isnull', False), ('source_line__isnull', True)), _connector='OR'), ('cost_count__isnull', True), ('transfer__isnull', True)), models.Q(('cost_count__isnull', True), ('delivery__isnull', True), ('empty_source__isnull', True), ('reservation_event__isnull', True), ('sale_return__isnull', True), ('source_line__isnull', True), ('transfer__isnull', False)), models.Q(('cost_count__isnull', False), ('delivery__isnull', True), ('empty_source__isnull', True), ('reservation_event__isnull', True), ('sale_return__isnull', True), ('source_line__isnull', True), ('transfer__isnull', True)), _connector='OR'), name='inventory_value_line_one_source'),
        ),
        migrations.RunPython(install, uninstall),
    ]
