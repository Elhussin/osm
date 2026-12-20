from importlib import import_module
from django.db import migrations

BASE=import_module('sales.migrations.0038_sale_return_guards')
INVOICE=import_module('finance.migrations.0007_invoice_source_guards').GUARDS.split('CREATE FUNCTION {schema}.sales_validate_invoice()')[0]
INVOICE=INVOICE.replace('CREATE FUNCTION','CREATE OR REPLACE FUNCTION',1)
FIXED_INVOICE=INVOICE.replace('e.total_debit IS DISTINCT FROM i.payable OR e.total_credit IS DISTINCT FROM i.payable',
    'e.total_debit IS DISTINCT FROM i.payable+greatest(-i.payable_rounding,0) OR e.total_credit IS DISTINCT FROM i.payable+greatest(-i.payable_rounding,0)')
FIXED_FINANCE=BASE.FINANCE.replace('i.payable=item.total_debit','i.payable+greatest(-i.payable_rounding,0)=item.total_debit')


def install(apps,editor):
    schema=editor.quote_name(editor.connection.schema_name)
    editor.execute(FIXED_INVOICE.format(schema=schema));editor.execute(FIXED_FINANCE.format(schema=schema))


def uninstall(apps,editor):
    schema=editor.quote_name(editor.connection.schema_name)
    editor.execute(INVOICE.format(schema=schema));editor.execute(BASE.FINANCE.format(schema=schema))


class Migration(migrations.Migration):
    dependencies=[('sales','0038_sale_return_guards')]
    operations=[migrations.RunPython(install,uninstall)]
