from importlib import import_module
from . import _return_native as core
from . import _return_stock as stock


def balance_changes(s):
    return {
      'trade_collection_guard()':[(f'remaining=invoice.payable-{s}.trade_collection_net(invoice.id);',f'remaining=greatest(invoice.payable-{s}.trade_collection_net(invoice.id)-{s}.trade_return_net(invoice.id),0);')],
      'trade_collection_complete()':[(f'SELECT payable-{s}.trade_collection_net(id) INTO remaining',f'SELECT payable-{s}.trade_collection_net(id)-{s}.trade_return_net(id) INTO remaining'),
        ("remaining IS DISTINCT FROM NEW.outstanding_before+(CASE WHEN NEW.reverses_id IS NULL THEN -NEW.amount ELSE NEW.amount END)\n  OR remaining<0", "greatest(remaining+(CASE WHEN NEW.reverses_id IS NULL THEN NEW.amount ELSE -NEW.amount END),0) IS DISTINCT FROM NEW.outstanding_before\n  OR (NEW.reverses_id IS NULL AND remaining<0)")]
    }


def apply_changes(editor,changes,reverse=False):
    definition=import_module('inventory.migrations.0031_stockmovement_purchase_line_and_more').definition
    for fn,pairs in (reversed(list(changes.items())) if reverse else changes.items()):
        text=definition(editor,fn)
        for old,new in (reversed(pairs) if reverse else pairs):
            if reverse:old,new=new,old
            if text.count(old)!=1:raise RuntimeError('Unexpected trade-return prerequisite '+fn+' '+old[:70])
            text=text.replace(old,new,1)
        editor.execute(text,params=None)


def credit_sql(new):
    original=import_module('wholesale.migrations._collection_guards').SQL
    text=original[original.index('CREATE OR REPLACE FUNCTION {s}.trade_credit_status'):original.index('CREATE FUNCTION {s}.trade_collection_funds')]
    if new:text=text.replace('i.payable-{s}.trade_collection_net(i.id) outstanding','greatest(i.payable-{s}.trade_collection_net(i.id)-{s}.trade_return_net(i.id),0) outstanding')
    return text


def install(apps,editor):
    s=editor.quote_name(editor.connection.schema_name);core.remove_pending(apps,editor)
    editor.execute((core.SQL+stock.stock_sql()+stock.SQL).format(s=s),params=None)
    apply_changes(editor,stock.patches(s));apply_changes(editor,balance_changes(s));editor.execute(credit_sql(True).format(s=s),params=None)
    for table,name,event,fn,kind in (('wholesale_tradereturn','trade_return_guard','INSERT OR UPDATE OR DELETE','trade_return_guard','ROW'),('wholesale_tradereturn','trade_return_truncate','TRUNCATE','trade_return_guard','STATEMENT'),
      ('wholesale_tradedelivery','trade_return_delivery_fence','INSERT','trade_return_consumption','ROW'),('wholesale_tradeinvoice','trade_return_invoice_fence','INSERT','trade_return_consumption','ROW')):
        editor.execute(f'CREATE TRIGGER {name} BEFORE {event} ON {s}.{table} FOR EACH {kind} EXECUTE FUNCTION {s}.{fn}()')
    editor.execute(f'CREATE CONSTRAINT TRIGGER trade_return_complete AFTER INSERT ON {s}.wholesale_tradereturn DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.trade_return_complete()')
    for fn in stock.FUNCTIONS:editor.execute(f'REVOKE ALL ON FUNCTION {s}.{fn} FROM PUBLIC')


def uninstall(apps,editor):
    if apps.get_model('wholesale','TradeReturn').objects.using(editor.connection.alias).exists():raise RuntimeError('Retained commercial returns forbid downgrade')
    s=editor.quote_name(editor.connection.schema_name)
    apply_changes(editor,balance_changes(s),True);apply_changes(editor,stock.patches(s),True);editor.execute(credit_sql(False).format(s=s),params=None)
    for table,names in (('wholesale_tradereturn',('trade_return_guard','trade_return_truncate','trade_return_complete')),('wholesale_tradedelivery',('trade_return_delivery_fence',)),('wholesale_tradeinvoice',('trade_return_invoice_fence',))):
        for name in names:editor.execute(f'DROP TRIGGER {name} ON {s}.{table}')
    for fn in reversed(stock.FUNCTIONS):editor.execute(f'DROP FUNCTION {s}.{fn}')
    core.pending(apps,editor)
