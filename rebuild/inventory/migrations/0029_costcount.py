import django.db.models.deletion
import uuid
from decimal import Decimal
from django.conf import settings
from django.db import migrations, models


SQL = """
CREATE FUNCTION {s}.inventory_gate_count_storage() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 RAISE EXCEPTION 'count source storage awaits atomic writer' USING ERRCODE='23514';
END $$;
CREATE TRIGGER inventory_count_storage_gate BEFORE INSERT OR UPDATE OR DELETE
 ON {s}.inventory_costcount FOR EACH ROW EXECUTE FUNCTION {s}.inventory_gate_count_storage();
CREATE TRIGGER inventory_count_storage_truncate BEFORE TRUNCATE
 ON {s}.inventory_costcount FOR EACH STATEMENT EXECUTE FUNCTION {s}.inventory_gate_count_storage();
"""


def install(apps, editor):
    schema = editor.quote_name(editor.connection.schema_name)
    editor.execute(SQL.format(s=schema), params=None)
    editor.execute(f'REVOKE ALL ON FUNCTION {schema}.inventory_gate_count_storage() FROM PUBLIC')


def uninstall(apps, editor):
    if apps.get_model('inventory', 'CostCount').objects.using(editor.connection.alias).exists():
        raise RuntimeError('Refuse lossy count downgrade: retained count history.')
    schema = editor.quote_name(editor.connection.schema_name)
    for trigger in ('inventory_count_storage_gate', 'inventory_count_storage_truncate'):
        editor.execute(f'DROP TRIGGER IF EXISTS {trigger} ON {schema}.inventory_costcount')
    editor.execute(f'DROP FUNCTION IF EXISTS {schema}.inventory_gate_count_storage()')


class Migration(migrations.Migration):

    dependencies = [
        ('access', '0002_seed_templates'),
        ('catalog', '0002_variant_cylinder_variant_matrix_family_and_more'),
        ('finance', '0018_remove_journalentry_finance_posted_entry_valid_and_more'),
        ('inventory', '0028_atomic_transfer'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='CostCount',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('kind', models.CharField(choices=[('loss', 'عجز'), ('gain', 'زيادة'), ('unchanged', 'مطابق')], max_length=12)),
                ('counted_quantity', models.BigIntegerField()),
                ('quantity_delta', models.BigIntegerField()),
                ('value_delta', models.DecimalField(decimal_places=2, default=Decimal('0.00'), max_digits=18)),
                ('gain_reason', models.CharField(blank=True, max_length=300)),
                ('day', models.DateField()),
                ('snapshot', models.JSONField()),
                ('operation_key', models.UUIDField(unique=True)),
                ('payload_digest', models.CharField(max_length=64)),
                ('reason', models.CharField(max_length=300)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('sealed', models.BooleanField(default=False)),
                ('branch', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='cost_counts', to='access.branch')),
                ('created_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('epoch', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='cost_counts', to='inventory.costepoch')),
                ('period', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='finance.accountingperiod')),
                ('position', models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='cost_counts', to='inventory.stockposition')),
                ('reverses', models.OneToOneField(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='correction', to='inventory.costcount')),
                ('stock_operation', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='cost_count', to='inventory.stockoperation')),
                ('variant', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='catalog.variant')),
                ('variance_account', models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='finance.account')),
            ],
            options={
                'constraints': [
                    models.CheckConstraint(
                        condition=models.Q(('counted_quantity__gte', 0), ('counted_quantity__lte', 1000000), ('value_delta__gte', 0)) & (
                            models.Q(('kind', 'loss'), ('quantity_delta__lt', 0), ('variance_account__isnull', False)) |
                            models.Q(('kind', 'gain'), ('quantity_delta__gt', 0), ('variance_account__isnull', False)) |
                            models.Q(('kind', 'unchanged'), ('quantity_delta', 0), ('value_delta', 0), ('variance_account__isnull', True))
                        ) & (models.Q(('reverses__isnull', True)) | ~models.Q(('reverses', models.F('id')))),
                        name='inventory_count_identity',
                    ),
                ],
            },
        ),
        migrations.RunPython(install, uninstall),
    ]
