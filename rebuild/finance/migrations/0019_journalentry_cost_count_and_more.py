import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def install(apps, editor):
    schema = editor.quote_name(editor.connection.schema_name)
    editor.execute("""CREATE FUNCTION {s}.finance_gate_count_family() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE data jsonb;
BEGIN
 data=CASE WHEN TG_OP='DELETE' THEN to_jsonb(OLD) ELSE to_jsonb(NEW) END;
 IF data->>'cost_count_id' IS NOT NULL OR data->>'kind'='count_cost_posted'
 OR (TG_OP='UPDATE' AND to_jsonb(OLD)->>'cost_count_id' IS NOT NULL)
 THEN RAISE EXCEPTION 'count family awaits complete writer' USING ERRCODE='23514';END IF;
 IF TG_OP='DELETE' THEN RETURN OLD;END IF;
 RETURN NEW;
END $$;""".format(s=schema), params=None)
    for table in ['finance_journalentry', 'finance_journaloperation']:
        editor.execute(f'CREATE TRIGGER count_family_gate BEFORE INSERT OR UPDATE OR DELETE ON {schema}.{table} FOR EACH ROW EXECUTE FUNCTION {schema}.finance_gate_count_family()')
    editor.execute(f'REVOKE ALL ON FUNCTION {schema}.finance_gate_count_family() FROM PUBLIC')


def uninstall(apps, editor):
    alias = editor.connection.alias
    for model in ['JournalEntry', 'JournalOperation']:
        query = apps.get_model('finance', model).objects.using(alias)
        if model == 'JournalOperation':
            query = query.filter(kind='count_cost_posted')
        else:
            query = query.filter(cost_count__isnull=False)
        if query.exists():
            raise RuntimeError('Refuse lossy count finance downgrade')
    schema = editor.quote_name(editor.connection.schema_name)
    for table in ['finance_journalentry', 'finance_journaloperation']:
        editor.execute(f'DROP TRIGGER IF EXISTS count_family_gate ON {schema}.{table}')
    editor.execute(f'DROP FUNCTION IF EXISTS {schema}.finance_gate_count_family()')


class Migration(migrations.Migration):

    dependencies = [
        ('finance', '0018_remove_journalentry_finance_posted_entry_valid_and_more'),
        ('inventory', '0029_costcount'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='journalentry',
            name='finance_posted_entry_valid',
        ),
        migrations.RemoveConstraint(
            model_name='journaloperation',
            name='finance_journal_operation_target',
        ),
        migrations.AddField(
            model_name='journalentry',
            name='cost_count',
            field=models.OneToOneField(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='posted_entry', to='inventory.costcount'),
        ),
        migrations.AlterField(
            model_name='journaloperation',
            name='kind',
            field=models.CharField(choices=[('draft_created', 'إنشاء مسودة'), ('draft_revised', 'حفظ إصدار مسودة'), ('draft_cancelled', 'إلغاء مسودة'), ('journal_posted', 'ترحيل قيد'), ('journal_reversed', 'عكس قيد'), ('invoice_posted', 'ترحيل فاتورة'), ('cash_payment_posted', 'تحصيل نقدي'), ('sale_return_posted', 'مرتجع ورد نقدي'), ('cost_opening_posted', 'افتتاح تكلفة'), ('delivery_cost_posted', 'تكلفة التسليم'), ('issue_cost_posted', 'تكلفة الصرف'), ('return_cost_posted', 'تكلفة المرتجع'), ('transfer_cost_posted', 'تكلفة التحويل'), ('count_cost_posted', 'تسوية الجرد')], max_length=20),
        ),
        migrations.AddConstraint(
            model_name='journalentry',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('currency', 'SAR'), ('number__gte', 1), ('total_credit', models.F('total_debit')), ('total_debit__gt', 0), models.Q(models.Q(('cost_delivery__isnull', True), ('cost_issue__isnull', True), ('cost_opening__isnull', True), ('cost_return__isnull', True), ('draft__isnull', False), ('invoice__isnull', True), ('payment__isnull', True), ('reverses__isnull', True), ('revision__isnull', False), ('sale_return__isnull', True)), models.Q(('cost_delivery__isnull', True), ('cost_issue__isnull', True), ('cost_opening__isnull', True), ('cost_return__isnull', True), ('draft__isnull', True), ('invoice__isnull', True), ('payment__isnull', True), ('reverses__isnull', False), ('revision__isnull', True), ('sale_return__isnull', True)), models.Q(('cost_delivery__isnull', True), ('cost_issue__isnull', True), ('cost_opening__isnull', True), ('cost_return__isnull', True), ('draft__isnull', True), ('invoice__isnull', False), ('payment__isnull', True), ('reverses__isnull', True), ('revision__isnull', True), ('sale_return__isnull', True)), models.Q(('cost_delivery__isnull', True), ('cost_issue__isnull', True), ('cost_opening__isnull', True), ('cost_return__isnull', True), ('draft__isnull', True), ('invoice__isnull', True), ('payment__isnull', False), ('reverses__isnull', True), ('revision__isnull', True), ('sale_return__isnull', True)), models.Q(('cost_delivery__isnull', True), ('cost_issue__isnull', True), ('cost_opening__isnull', True), ('cost_return__isnull', True), ('draft__isnull', True), ('invoice__isnull', True), ('payment__isnull', True), ('reverses__isnull', True), ('revision__isnull', True), ('sale_return__isnull', False)), models.Q(('cost_delivery__isnull', True), ('cost_issue__isnull', True), ('cost_opening__isnull', False), ('cost_return__isnull', True), ('draft__isnull', True), ('invoice__isnull', True), ('payment__isnull', True), ('revision__isnull', True), ('sale_return__isnull', True)), models.Q(('cost_delivery__isnull', False), ('cost_issue__isnull', True), ('cost_opening__isnull', True), ('cost_return__isnull', True), ('draft__isnull', True), ('invoice__isnull', True), ('payment__isnull', True), ('revision__isnull', True), ('sale_return__isnull', True)), models.Q(('cost_delivery__isnull', True), ('cost_issue__isnull', True), ('cost_opening__isnull', True), ('cost_return__isnull', False), ('draft__isnull', True), ('invoice__isnull', True), ('payment__isnull', True), ('revision__isnull', True), ('sale_return__isnull', True)), models.Q(('cost_delivery__isnull', True), ('cost_issue__isnull', False), ('cost_opening__isnull', True), ('cost_return__isnull', True), ('draft__isnull', True), ('invoice__isnull', True), ('payment__isnull', True), ('revision__isnull', True), ('sale_return__isnull', True)), _connector='OR'), models.Q(('reverses__isnull', True), models.Q(('reverses', models.F('id')), _negated=True), _connector='OR'), ('cost_count__isnull', True), ('cost_transfer__isnull', True), ('transfer_side__isnull', True)), models.Q(('cost_count__isnull', True), ('cost_delivery__isnull', True), ('cost_issue__isnull', True), ('cost_opening__isnull', True), ('cost_return__isnull', True), ('cost_transfer__isnull', False), ('currency', 'SAR'), ('draft__isnull', True), ('invoice__isnull', True), ('number__gte', 1), ('payment__isnull', True), ('revision__isnull', True), ('sale_return__isnull', True), ('total_credit', models.F('total_debit')), ('total_debit__gt', 0), ('transfer_side__in', ['source', 'destination']), models.Q(('reverses__isnull', True), models.Q(('reverses', models.F('id')), _negated=True), _connector='OR')), models.Q(('cost_count__isnull', False), ('cost_delivery__isnull', True), ('cost_issue__isnull', True), ('cost_opening__isnull', True), ('cost_return__isnull', True), ('cost_transfer__isnull', True), ('currency', 'SAR'), ('draft__isnull', True), ('invoice__isnull', True), ('number__gte', 1), ('payment__isnull', True), ('revision__isnull', True), ('sale_return__isnull', True), ('total_credit', models.F('total_debit')), ('total_debit__gt', 0), ('transfer_side__isnull', True), models.Q(('reverses__isnull', True), models.Q(('reverses', models.F('id')), _negated=True), _connector='OR')), _connector='OR'), name='finance_posted_entry_valid'),
        ),
        migrations.AddConstraint(
            model_name='journaloperation',
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(('draft__isnull', False), ('draft_version__gte', 1), ('draft_version__isnull', False), ('entry__isnull', True), ('kind__in', ['draft_created', 'draft_revised', 'draft_cancelled'])),
                    models.Q(('draft__isnull', False), ('draft_version__gte', 1), ('draft_version__isnull', False), ('entry__isnull', False), ('kind', 'journal_posted')),
                    models.Q(('draft__isnull', True), ('draft_version__isnull', True), ('entry__isnull', False), ('kind__in', ['journal_reversed', 'invoice_posted', 'cash_payment_posted', 'sale_return_posted', 'cost_opening_posted', 'delivery_cost_posted', 'return_cost_posted', 'issue_cost_posted', 'transfer_cost_posted', 'count_cost_posted'])),
                    _connector='OR'
                ),
                name='finance_journal_operation_target'
            ),
        ),
        migrations.RunPython(install, uninstall),
    ]
