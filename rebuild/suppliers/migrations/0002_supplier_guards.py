from django.db import migrations

SQL = """
CREATE FUNCTION suppliers_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'supplier history cannot be deleted' USING ERRCODE='23514'; END IF;
 IF TG_TABLE_NAME='suppliers_supplierrevision' AND TG_OP='UPDATE' THEN
  RAISE EXCEPTION 'supplier revision immutable' USING ERRCODE='23514';
 END IF;
 IF TG_TABLE_NAME='suppliers_supplier' THEN
  IF NEW.code !~ '^[A-Z0-9][A-Z0-9_-]{0,29}$' THEN RAISE EXCEPTION 'supplier code' USING ERRCODE='23514'; END IF;
  IF TG_OP='INSERT' AND NEW.version<>1 THEN RAISE EXCEPTION 'supplier initial version' USING ERRCODE='23514'; END IF;
  IF TG_OP='UPDATE' AND (NEW.id<>OLD.id OR NEW.code<>OLD.code OR NEW.created_by_id<>OLD.created_by_id
    OR NEW.created_at<>OLD.created_at OR NEW.version<>OLD.version+1) THEN
   RAISE EXCEPTION 'supplier identity/version immutable' USING ERRCODE='23514';
  END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE FUNCTION suppliers_complete() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE sid uuid; current_version integer; current_data jsonb; latest integer; total bigint; saved jsonb;
BEGIN
 IF TG_TABLE_NAME='suppliers_supplier' THEN sid=NEW.id; ELSE sid=NEW.supplier_id; END IF;
 SELECT version,data INTO current_version,current_data FROM suppliers_supplier WHERE id=sid;
 SELECT max(version),count(*) INTO latest,total FROM suppliers_supplierrevision WHERE supplier_id=sid;
 SELECT snapshot INTO saved FROM suppliers_supplierrevision WHERE supplier_id=sid AND version=current_version;
 IF latest IS DISTINCT FROM current_version OR total<>current_version OR saved IS DISTINCT FROM current_data THEN
  RAISE EXCEPTION 'supplier revision incomplete' USING ERRCODE='23514';
 END IF;
 RETURN NULL;
END $$;
CREATE TRIGGER supplier_identity BEFORE INSERT OR UPDATE OR DELETE ON suppliers_supplier FOR EACH ROW EXECUTE FUNCTION suppliers_guard();
CREATE TRIGGER supplier_revision_immutable BEFORE UPDATE OR DELETE ON suppliers_supplierrevision FOR EACH ROW EXECUTE FUNCTION suppliers_guard();
CREATE CONSTRAINT TRIGGER supplier_complete AFTER INSERT OR UPDATE ON suppliers_supplier DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION suppliers_complete();
CREATE CONSTRAINT TRIGGER supplier_revision_complete AFTER INSERT ON suppliers_supplierrevision DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION suppliers_complete();
"""

REVERSE = """
DROP TRIGGER IF EXISTS supplier_revision_complete ON suppliers_supplierrevision;
DROP TRIGGER IF EXISTS supplier_complete ON suppliers_supplier;
DROP TRIGGER IF EXISTS supplier_revision_immutable ON suppliers_supplierrevision;
DROP TRIGGER IF EXISTS supplier_identity ON suppliers_supplier;
DROP FUNCTION IF EXISTS suppliers_complete();
DROP FUNCTION IF EXISTS suppliers_guard();
"""

class Migration(migrations.Migration):
    dependencies=[('suppliers','0001_initial')]
    operations=[migrations.RunSQL(SQL,REVERSE)]
