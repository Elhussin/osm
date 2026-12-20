import uuid
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


SQL = r"""
CREATE FUNCTION {s}.inventory_guard_transfer_setup() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE a {s}.finance_account%ROWTYPE; v integer; company uuid; expected jsonb; valid boolean;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'transfer setup immutable' USING ERRCODE='23514';END IF;
 PERFORM 1 FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'transfer setup access fence required' USING ERRCODE='23514';END IF;
 SELECT id INTO company FROM public.directory_company WHERE schema_name=TG_TABLE_SCHEMA AND state='ready';
 IF company IS NULL OR NOT EXISTS(SELECT 1 FROM {s}.access_roleassignment r JOIN {s}.identity_user u ON u.id=r.user_id
  WHERE r.user_id=NEW.created_by_id AND r.role_id='owner' AND r.branch_id IS NULL AND r.active AND u.is_active)
 THEN RAISE EXCEPTION 'transfer setup current owner required' USING ERRCODE='23514';END IF;
 SELECT max(version) INTO v FROM {s}.inventory_transferaccountingrevision;
 IF NEW.version IS DISTINCT FROM coalesce(v,0)+1 OR NEW.operation_key='00000000-0000-0000-0000-000000000000'::uuid
  OR NEW.payload_digest !~ '^[0-9a-f]{{64}}$' OR btrim(NEW.reason)='' THEN
  RAISE EXCEPTION 'transfer setup version/intent' USING ERRCODE='23514';END IF;
 IF NEW.state='configured' THEN
  SELECT * INTO a FROM {s}.finance_account WHERE id=NEW.clearing_id;
  IF NOT FOUND OR NOT a.active OR a.is_group OR a.kind<>'asset' OR a.normal_side<>'debit' THEN
   RAISE EXCEPTION 'transfer clearing role' USING ERRCODE='23514';END IF;
  WITH RECURSIVE tree AS (
   SELECT id,parent_id,is_group,kind,active,0 AS depth FROM {s}.finance_account WHERE id=a.id
   UNION ALL SELECT p.id,p.parent_id,p.is_group,p.kind,p.active,t.depth+1
    FROM {s}.finance_account p JOIN tree t ON t.parent_id=p.id WHERE t.depth<8
  ) SELECT bool_and(active AND kind='asset' AND (depth=0 OR is_group)) AND max(depth)<8
   AND count(*) FILTER(WHERE parent_id IS NULL)=1 INTO valid FROM tree;
  IF NOT coalesce(valid,false) OR EXISTS(SELECT 1 FROM {s}.sales_cashregister WHERE cash_account_id=a.id)
   OR EXISTS(SELECT 1 FROM (SELECT DISTINCT ON(branch_id) * FROM {s}.inventory_costsetuprevision ORDER BY branch_id,version DESC) c
    WHERE a.id=ANY(ARRAY[c.inventory_asset_id,c.supplier_payable_id,c.cogs_id,c.opening_offset_id,c.rounding_id,c.input_vat_id]))
  THEN RAISE EXCEPTION 'transfer clearing tree/occupied role' USING ERRCODE='23514';END IF;
  expected=jsonb_build_object('id',a.id::text,'code',a.code,'name',a.name,'kind',a.kind,'normal_side',a.normal_side,
    'is_group',a.is_group,'path',a.path,'depth',a.depth,'active',a.active,'version',a.version,'parent_id',a.parent_id::text);
 ELSIF NEW.state='blocked' AND NEW.clearing_id IS NULL THEN expected='null'::jsonb;
 ELSE RAISE EXCEPTION 'transfer setup state' USING ERRCODE='23514';END IF;
 expected=jsonb_build_object('schema',1,'company_id',company::text,'version',NEW.version,'state',NEW.state,'clearing',expected);
 IF NEW.snapshot IS DISTINCT FROM expected THEN RAISE EXCEPTION 'transfer setup snapshot' USING ERRCODE='23514';END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION {s}.inventory_complete_transfer_setup() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 IF (SELECT count(*) FROM {s}.access_auditevent WHERE action='inventory.transfer_setup.revised'
  AND target_id=NEW.id::text AND actor_id=NEW.created_by_id)<>1
 THEN RAISE EXCEPTION 'transfer setup audit required' USING ERRCODE='23514';END IF;
 RETURN NULL;
END $$;

CREATE FUNCTION {s}.inventory_fence_transfer_account() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE ids uuid[]; current_id uuid;
BEGIN
 PERFORM 1 FROM {s}.access_accesslock WHERE key=1 FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'transfer setup access fence required' USING ERRCODE='23514';END IF;
 IF TG_TABLE_NAME='finance_account' THEN
  SELECT clearing_id INTO current_id FROM {s}.inventory_transferaccountingrevision ORDER BY version DESC LIMIT 1;
  IF NEW.id=current_id AND NOT NEW.active THEN
   RAISE EXCEPTION 'replace/block transfer config before disabling clearing' USING ERRCODE='23514';END IF;
 ELSIF TG_TABLE_NAME='sales_cashregister' THEN ids=ARRAY[NEW.cash_account_id];
 ELSE ids=ARRAY[NEW.inventory_asset_id,NEW.supplier_payable_id,NEW.cogs_id,NEW.opening_offset_id,NEW.rounding_id,NEW.input_vat_id];
 END IF;
 IF EXISTS(SELECT 1 FROM {s}.inventory_transferaccountingrevision WHERE clearing_id=ANY(ids)) THEN
  RAISE EXCEPTION 'reserved transfer clearing cannot be reused' USING ERRCODE='23514';END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER inventory_transfer_setup_guard BEFORE INSERT OR UPDATE OR DELETE
 ON {s}.inventory_transferaccountingrevision FOR EACH ROW EXECUTE FUNCTION {s}.inventory_guard_transfer_setup();
CREATE TRIGGER inventory_transfer_setup_truncate BEFORE TRUNCATE
 ON {s}.inventory_transferaccountingrevision FOR EACH STATEMENT EXECUTE FUNCTION {s}.inventory_guard_transfer_setup();
CREATE CONSTRAINT TRIGGER inventory_transfer_setup_complete AFTER INSERT ON {s}.inventory_transferaccountingrevision
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.inventory_complete_transfer_setup();
CREATE TRIGGER inventory_transfer_account_guard BEFORE UPDATE ON {s}.finance_account
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_fence_transfer_account();
CREATE TRIGGER inventory_transfer_cost_role_guard BEFORE INSERT ON {s}.inventory_costsetuprevision
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_fence_transfer_account();
CREATE TRIGGER inventory_transfer_cash_role_guard BEFORE INSERT OR UPDATE ON {s}.sales_cashregister
 FOR EACH ROW EXECUTE FUNCTION {s}.inventory_fence_transfer_account();
"""


def install(apps, schema_editor):
    schema = schema_editor.quote_name(schema_editor.connection.schema_name)
    schema_editor.execute(SQL.format(s=schema), params=None)
    for name in ('inventory_guard_transfer_setup', 'inventory_complete_transfer_setup', 'inventory_fence_transfer_account'):
        schema_editor.execute(f'REVOKE ALL ON FUNCTION {schema}.{name}() FROM PUBLIC')


def uninstall(apps, schema_editor):
    schema = schema_editor.quote_name(schema_editor.connection.schema_name)
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(f'SELECT EXISTS(SELECT 1 FROM {schema}.inventory_transferaccountingrevision)')
        if cursor.fetchone()[0]:
            raise RuntimeError('Retained transfer accounting history forbids lossy downgrade.')
    for table, trigger in [('inventory_transferaccountingrevision', 'inventory_transfer_setup_guard'),
        ('inventory_transferaccountingrevision', 'inventory_transfer_setup_truncate'),
        ('inventory_transferaccountingrevision', 'inventory_transfer_setup_complete'),
        ('finance_account', 'inventory_transfer_account_guard'), ('inventory_costsetuprevision', 'inventory_transfer_cost_role_guard'),
        ('sales_cashregister', 'inventory_transfer_cash_role_guard')]:
        schema_editor.execute(f'DROP TRIGGER {trigger} ON {schema}.{table}')
    for name in ('inventory_guard_transfer_setup', 'inventory_complete_transfer_setup', 'inventory_fence_transfer_account'):
        schema_editor.execute(f'DROP FUNCTION {schema}.{name}()')


class Migration(migrations.Migration):
    dependencies = [('inventory', '0024_standalone_issue_cost'), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [migrations.CreateModel(name='TransferAccountingRevision', fields=[
        ('id', models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
        ('version', models.PositiveIntegerField(unique=True)),
        ('state', models.CharField(max_length=12, choices=[('configured', 'إعداد محفوظ'), ('blocked', 'محظور')])),
        ('snapshot', models.JSONField()), ('operation_key', models.UUIDField(unique=True)),
        ('payload_digest', models.CharField(max_length=64)), ('reason', models.CharField(max_length=300)),
        ('created_at', models.DateTimeField(auto_now_add=True)),
        ('clearing', models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='finance.account')),
        ('created_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
    ], options={'constraints': [models.CheckConstraint(condition=models.Q(version__gte=1) & (
        models.Q(state='configured', clearing__isnull=False) | models.Q(state='blocked', clearing__isnull=True)),
        name='inventory_transfer_setup_state')]}), migrations.RunPython(install, uninstall)]
