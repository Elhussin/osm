"""Test-only publisher adapter for a genuinely older applied finance schema.

Keeps that stage's real native financial guards and models; never adds a new
source type to an old schema or bypasses completion checks.
"""
from contextlib import contextmanager
from unittest.mock import patch
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from finance import journals


@contextmanager
def applied_schema_publisher():
    loader=MigrationExecutor(connection).loader
    apps=loader.project_state(list(loader.applied_migrations)).apps
    Header=apps.get_model('finance','JournalEntry');Line=apps.get_model('finance','JournalLine')
    Current=journals.JournalEntry;names={f.name for f in Header._meta.fields}
    def publish(actor_id,**kw):
        values=dict(number=journals._number(),branch_id=kw['branch_id'],period_id=kw['period'].pk,
            entry_date=kw['entry_date'],reference=kw['reference'],description=kw['description'],
            total_debit=kw['debit'],total_credit=kw['credit'],created_by_id=actor_id)
        revision=kw.get('revision');values['draft_id']=revision.draft_id if revision else None
        for name in ('revision','reverses','invoice','payment','sale_return','cost_opening','cost_delivery','cost_return',
                     'cost_issue','cost_transfer','cost_count','purchase','supplier_payment'):
            value=kw.get(name)
            if name in names:values[name+'_id']=value.pk if value else None
            elif value is not None:raise AssertionError('New source cannot be used on old finance stage')
        if 'transfer_side' in names:values['transfer_side']=kw.get('transfer_side')
        entry=Header.objects.create(**values)
        rows=[]
        for pos,row in enumerate(kw['rows'],1):
            data=dict(row)
            if 'account' in data:data['account_id']=data.pop('account').pk
            rows.append(Line(entry_id=entry.pk,position=pos,**data))
        Line.objects.bulk_create(rows)
        result=Current(**{f.attname:getattr(entry,f.attname) for f in Header._meta.local_fields})
        result._state.adding=False;result._state.db=connection.alias
        return result
    with patch.object(journals,'_publish',publish):yield
