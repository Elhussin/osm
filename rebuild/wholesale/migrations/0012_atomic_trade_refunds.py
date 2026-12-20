from django.db import migrations
from ._refund_guards import install,uninstall


class Migration(migrations.Migration):
    dependencies=[('wholesale','0011_traderefund'),('finance','0033_journalentry_trade_refund_and_more')]
    operations=[migrations.RunPython(install,uninstall)]
