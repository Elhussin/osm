from django.db import migrations
from ._collection_guards import install,uninstall


class Migration(migrations.Migration):
    dependencies=[('wholesale','0006_tradecollection'),('finance','0029_journalentry_trade_collection_and_more')]
    operations=[migrations.RunPython(install,uninstall)]
