from django.db import migrations


def install(apps, schema_editor):
    schema = schema_editor.quote_name(schema_editor.connection.schema_name)
    schema_editor.execute(f"""
CREATE FUNCTION {schema}.sales_validate_invoice_document() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $document$
DECLARE i record; d record; expected jsonb;
BEGIN
    SELECT * INTO i FROM {schema}.sales_invoice WHERE id=NEW.id;
    IF NOT FOUND THEN RETURN NULL; END IF;
    SELECT * INTO d FROM {schema}.sales_invoicedocumentrevision WHERE id=i.document_revision_id;
    IF NOT FOUND OR d.order_id IS DISTINCT FROM i.order_id OR d.order_version IS DISTINCT FROM i.order_version THEN
        RAISE EXCEPTION 'Invoice document source required or mismatch' USING ERRCODE='23514';
    END IF;
    expected := jsonb_build_object('id', d.id::text, 'version', d.version, 'kind', d.kind, 'buyer', d.buyer,
        'supply_date', d.supply_date::text, 'payment_means', d.payment_means);
    IF i.snapshot->'document' IS DISTINCT FROM expected THEN
        RAISE EXCEPTION 'Invoice document snapshot mismatch' USING ERRCODE='23514';
    END IF;
    RETURN NULL;
END $document$;
REVOKE ALL ON FUNCTION {schema}.sales_validate_invoice_document() FROM PUBLIC;
CREATE CONSTRAINT TRIGGER sales_invoice_document_complete AFTER INSERT OR UPDATE ON {schema}.sales_invoice
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {schema}.sales_validate_invoice_document();
""")


def uninstall(apps, schema_editor):
    schema = schema_editor.quote_name(schema_editor.connection.schema_name)
    schema_editor.execute(f"DROP TRIGGER sales_invoice_document_complete ON {schema}.sales_invoice; DROP FUNCTION {schema}.sales_validate_invoice_document();")


class Migration(migrations.Migration):
    dependencies = [("finance", "0007_invoice_source_guards"), ("sales", "0010_invoicedocumentrevision_invoice_document_revision_and_more")]
    operations = [migrations.RunPython(install, uninstall)]
