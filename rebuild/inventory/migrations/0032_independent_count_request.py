import uuid
import importlib
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


SQL = """
CREATE FUNCTION {s}.inventory_guard_count_request() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 IF TG_OP <> 'INSERT' THEN
  RAISE EXCEPTION 'count request history is immutable' USING ERRCODE='23514';
 END IF;
 IF coalesce(jsonb_typeof(NEW.intent),'')<>'object'
  OR coalesce(jsonb_typeof(NEW.review_snapshot),'')<>'object'
  OR coalesce(jsonb_typeof(NEW.review_snapshot->'quantity_delta'),'')<>'number'
  OR coalesce(NEW.intent->>'kind','') NOT IN ('count_cost','reverse_count_cost','physical_count','reverse_physical_count')
  OR NEW.intent->>'branch_id' IS DISTINCT FROM NEW.branch_id::text
  OR NEW.intent->>'operation_key' IS DISTINCT FROM NEW.operation_key::text THEN
  RAISE EXCEPTION 'invalid count request identity' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE FUNCTION {s}.inventory_require_count_approval() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE r {s}.inventory_countrequest%ROWTYPE; original_op uuid;
BEGIN
 SELECT * INTO r FROM {s}.inventory_countrequest WHERE id=NEW.request_id;
 IF NOT FOUND OR (r.created_by_id=NEW.created_by_id AND (NEW.quantity_delta<>0 OR NEW.value_delta<>0)) OR r.branch_id<>NEW.branch_id
  OR r.operation_key<>NEW.operation_key OR r.intent->>'reason' IS DISTINCT FROM NEW.reason
  OR (NEW.snapshot - 'actor_id') IS DISTINCT FROM r.review_snapshot
  OR (r.intent->>'expected_balance_version')::integer IS DISTINCT FROM (NEW.snapshot#>>'{{pool,balance_version}}')::integer
  OR (r.intent->>'expected_pool_version')::integer IS DISTINCT FROM (NEW.snapshot#>>'{{pool,version}}')::integer THEN
  RAISE EXCEPTION 'independent reviewed count request required' USING ERRCODE='23514';
 END IF;
 IF NEW.reverses_id IS NULL THEN
  IF r.intent->>'kind'<>'count_cost'
   OR r.intent->>'variant_id' IS DISTINCT FROM NEW.variant_id::text
   OR (r.intent->>'counted_quantity')::bigint IS DISTINCT FROM NEW.counted_quantity
   OR r.intent->>'position_id' IS DISTINCT FROM NEW.position_id::text
   OR r.intent->>'variance_account_id' IS DISTINCT FROM NEW.variance_account_id::text
   OR coalesce(r.intent->>'gain_reason','') IS DISTINCT FROM NEW.gain_reason
   OR (r.intent->>'expected_position_version')::integer IS DISTINCT FROM (NEW.snapshot#>>'{{position,version}}')::integer
   OR (NEW.kind='gain' AND (r.intent->>'gain_value')::numeric IS DISTINCT FROM NEW.value_delta) THEN
   RAISE EXCEPTION 'count request intent mismatch' USING ERRCODE='23514';
  END IF;
 ELSE
  SELECT stock_operation_id INTO original_op FROM {s}.inventory_costcount WHERE id=NEW.reverses_id;
  IF r.intent->>'kind'<>'reverse_count_cost' OR r.intent->>'operation_id' IS DISTINCT FROM original_op::text THEN
   RAISE EXCEPTION 'count correction request mismatch' USING ERRCODE='23514';
  END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER inventory_count_request_immutable BEFORE INSERT OR UPDATE OR DELETE ON {s}.inventory_countrequest
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_guard_count_request();
CREATE TRIGGER inventory_count_request_truncate BEFORE TRUNCATE ON {s}.inventory_countrequest
 FOR EACH STATEMENT EXECUTE FUNCTION {s}.inventory_guard_count_request();
CREATE TRIGGER inventory_count_requires_approval BEFORE INSERT ON {s}.inventory_costcount
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_require_count_approval();
CREATE FUNCTION {s}.inventory_require_physical_count_approval() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE r {s}.inventory_countrequest%ROWTYPE; old_kind text; expected_version integer;
BEGIN
 IF NEW.kind='reversal' THEN
  SELECT kind INTO old_kind FROM {s}.inventory_stockoperation WHERE id=NEW.reverses_id;
 END IF;
 IF NEW.kind<>'count' AND old_kind IS DISTINCT FROM 'count' THEN
  IF NEW.count_request_id IS NOT NULL THEN RAISE EXCEPTION 'only counts may consume a count request' USING ERRCODE='23514'; END IF;
  RETURN NEW;
 END IF;
 SELECT * INTO r FROM {s}.inventory_countrequest WHERE id=NEW.count_request_id;
 IF NOT FOUND OR (r.created_by_id=NEW.created_by_id AND
   (NEW.before_values->NEW.source_id::text->>'on_hand')::bigint IS DISTINCT FROM
   (NEW.after_values->NEW.source_id::text->>'on_hand')::bigint) OR r.branch_id<>NEW.source_id
  OR r.operation_key<>NEW.operation_key OR r.intent->>'reason' IS DISTINCT FROM NEW.reason THEN
  RAISE EXCEPTION 'independent count request required for physical stock' USING ERRCODE='23514';
 END IF;
 expected_version=coalesce((r.intent->>'expected_balance_version')::integer,
                          (r.intent->>'expected_version')::integer,(r.intent->>'expected_source_version')::integer);
 IF expected_version IS DISTINCT FROM (NEW.before_values->NEW.source_id::text->>'version')::integer THEN
  RAISE EXCEPTION 'physical count reviewed version mismatch' USING ERRCODE='23514';
 END IF;
 IF r.intent->>'kind'='physical_count' AND (NEW.kind<>'count'
   OR (r.intent->>'quantity')::bigint IS DISTINCT FROM NEW.quantity
   OR r.intent->>'position_id' IS DISTINCT FROM NEW.position_id::text
   OR (r.intent->>'expected_position_version')::integer IS DISTINCT FROM
      (NEW.before_values->NEW.source_id::text->'position'->>'version')::integer
   OR (r.intent->>'source_balance_id')::bigint IS DISTINCT FROM (SELECT id FROM {s}.inventory_stockbalance WHERE branch_id=NEW.source_id AND variant_id=NEW.variant_id)) THEN
  RAISE EXCEPTION 'physical count intent mismatch' USING ERRCODE='23514';
 END IF;
 IF r.intent->>'kind'='reverse_physical_count' AND (NEW.kind<>'reversal'
   OR r.intent->>'operation_id' IS DISTINCT FROM NEW.reverses_id::text
   OR (r.intent->>'expected_position_version')::integer IS DISTINCT FROM
      (NEW.before_values->NEW.source_id::text->'position'->>'version')::integer) THEN
  RAISE EXCEPTION 'physical correction intent mismatch' USING ERRCODE='23514';
 END IF;
 IF r.intent->>'kind' IN ('count_cost','reverse_count_cost') AND NOT EXISTS(
  SELECT 1 FROM {s}.inventory_costcount c WHERE c.stock_operation_id=NEW.id AND c.request_id=r.id
    AND c.created_by_id=NEW.created_by_id AND c.branch_id=NEW.source_id AND c.variant_id=NEW.variant_id
    AND c.counted_quantity=NEW.quantity AND c.position_id IS NOT DISTINCT FROM NEW.position_id
    AND c.quantity_delta=(NEW.after_values->NEW.source_id::text->>'on_hand')::bigint-(NEW.before_values->NEW.source_id::text->>'on_hand')::bigint
    AND ((c.reverses_id IS NULL AND NEW.reverses_id IS NULL AND NEW.kind='count') OR
         (NEW.kind='reversal' AND EXISTS(SELECT 1 FROM {s}.inventory_costcount original
            WHERE original.id=c.reverses_id AND original.stock_operation_id=NEW.reverses_id)))) THEN
  RAISE EXCEPTION 'valued count approval requires its typed source' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER inventory_count_requires_physical_approval BEFORE INSERT ON {s}.inventory_stockoperation
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_require_physical_count_approval();
REVOKE ALL ON FUNCTION {s}.inventory_require_physical_count_approval() FROM PUBLIC;
REVOKE ALL ON FUNCTION {s}.inventory_guard_count_request() FROM PUBLIC;
REVOKE ALL ON FUNCTION {s}.inventory_require_count_approval() FROM PUBLIC;
"""


def zero_loss_patch(text, reverse=False):
    pairs = [
        ('c.quantity_delta>=0 OR c.value_delta<=0', 'c.quantity_delta>=0 OR c.value_delta<0'),
        ("   SELECT * INTO j FROM", "   SELECT * INTO j FROM"),
        ("   IF NOT FOUND THEN RAISE EXCEPTION 'loss count journal entry missing'", "   IF c.value_delta>0 AND NOT FOUND THEN RAISE EXCEPTION 'loss count journal entry missing'"),
        ('   IF j.total_debit<>c.value_delta OR j.total_credit<>c.value_delta THEN', '   IF c.value_delta>0 AND (j.total_debit<>c.value_delta OR j.total_credit<>c.value_delta) THEN'),
        ("(c.kind='gain' AND c.value_delta=0)", "(c.kind IN ('gain','loss') AND c.value_delta=0)"),
    ]
    for old, new in pairs:
        if old == new:
            continue
        text = text.replace(new, old) if reverse else text.replace(old, new)
    return text


def install(apps, editor):
    s = editor.quote_name(editor.connection.schema_name)
    editor.execute(SQL.format(s=s), params=None)
    definition = importlib.import_module('inventory.migrations.0030_atomic_count_cost').definition
    for name in ('inventory_assert_count(uuid)', 'inventory_assert_count_journal(uuid)'):
        editor.execute(zero_loss_patch(definition(editor, name)), params=None)


def uninstall(apps, editor):
    Request = apps.get_model('inventory', 'CountRequest')
    if Request.objects.using(editor.connection.alias).exists():
        raise RuntimeError('Refuse lossy downgrade: independent count request history exists.')
    s = editor.quote_name(editor.connection.schema_name)
    editor.execute(f'DROP TRIGGER inventory_count_requires_approval ON {s}.inventory_costcount')
    editor.execute(f'DROP TRIGGER inventory_count_requires_physical_approval ON {s}.inventory_stockoperation')
    editor.execute(f'DROP FUNCTION {s}.inventory_require_physical_count_approval()')
    editor.execute(f'DROP TRIGGER inventory_count_request_immutable ON {s}.inventory_countrequest')
    editor.execute(f'DROP TRIGGER inventory_count_request_truncate ON {s}.inventory_countrequest')
    editor.execute(f'DROP FUNCTION {s}.inventory_guard_count_request()')
    editor.execute(f'DROP FUNCTION {s}.inventory_require_count_approval()')
    definition = importlib.import_module('inventory.migrations.0030_atomic_count_cost').definition
    for name in ('inventory_assert_count(uuid)', 'inventory_assert_count_journal(uuid)'):
        editor.execute(zero_loss_patch(definition(editor, name), reverse=True), params=None)


class Migration(migrations.Migration):
    dependencies = [('inventory', '0031_stockmovement_purchase_line_and_more'), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name='CountRequest', fields=[
            ('id', models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
            ('intent', models.JSONField()),
            ('review_snapshot', models.JSONField()),
            ('operation_key', models.UUIDField(unique=True)),
            ('payload_digest', models.CharField(max_length=64)),
            ('created_at', models.DateTimeField(auto_now_add=True)),
            ('branch', models.ForeignKey(to='access.branch', on_delete=django.db.models.deletion.PROTECT)),
            ('created_by', models.ForeignKey(to=settings.AUTH_USER_MODEL, on_delete=django.db.models.deletion.PROTECT)),
        ]),
        migrations.AddField(model_name='costcount', name='request', field=models.OneToOneField(
            to='inventory.countrequest', null=True, related_name='posting', on_delete=django.db.models.deletion.PROTECT)),
        migrations.AddField(model_name='stockoperation', name='count_request', field=models.OneToOneField(
            to='inventory.countrequest', null=True, related_name='stock_posting', on_delete=django.db.models.deletion.PROTECT)),
        migrations.RunPython(install, uninstall),
    ]
