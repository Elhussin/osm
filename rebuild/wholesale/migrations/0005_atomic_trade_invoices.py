from django.db import migrations
from ._invoice_guards import install,uninstall


class Migration(migrations.Migration):
    dependencies=[('wholesale','0004_tradeinvoice'),('finance','0027_journalentry_trade_invoice_and_more'),('purchasing','0011_atomic_supplier_refunds')]
    operations=[migrations.RunPython(install,uninstall)]
