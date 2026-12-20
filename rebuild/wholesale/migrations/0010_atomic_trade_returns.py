from django.db import migrations
from ._return_install import install,uninstall

class Migration(migrations.Migration):
    dependencies=[('wholesale','0009_tradereturn'),('inventory','0037_costvalueevent_trade_return_and_more'),('finance','0031_journalentry_trade_return_and_more')]
    operations=[migrations.RunPython(install,uninstall)]
