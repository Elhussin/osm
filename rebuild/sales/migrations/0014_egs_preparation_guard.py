from django.db import migrations


SQL = """
CREATE FUNCTION sales_guard_egs_preparation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP <> 'INSERT' THEN
  RAISE EXCEPTION 'EGS preparation identities are immutable' USING ERRCODE='23514';
 END IF;
 IF NOT EXISTS (SELECT 1 FROM public.directory_company WHERE schema_name=current_schema() AND state='ready' AND id=NEW.company_id)
 OR NOT EXISTS (SELECT 1 FROM access_branch WHERE id=NEW.branch_id AND active)
 OR NOT EXISTS (SELECT 1 FROM finance_fiscalprofilerevision WHERE id=NEW.fiscal_profile_id AND registration_status='registered' AND vat_number=NEW.vat_number)
 OR NEW.fiscal_profile_id IS DISTINCT FROM (SELECT id FROM finance_fiscalprofilerevision ORDER BY version DESC LIMIT 1)
 OR NEW.id='00000000-0000-0000-0000-000000000000'::uuid
 OR NEW.serial_id='00000000-0000-0000-0000-000000000000'::uuid
 OR NEW.manufacturer<>btrim(NEW.manufacturer) OR length(NEW.manufacturer)=0
 OR NEW.model<>btrim(NEW.model) OR length(NEW.model)=0
 OR NEW.manufacturer ~ '[|[:cntrl:]]' OR NEW.model ~ '[|[:cntrl:]]'
 OR NEW.payload_digest !~ '^[a-f0-9]{64}$' OR length(btrim(NEW.reason))=0 THEN
  RAISE EXCEPTION 'invalid tenant EGS preparation source' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER sales_egs_preparation_guard BEFORE INSERT OR UPDATE OR DELETE ON sales_egsunitpreparation
 FOR EACH ROW EXECUTE FUNCTION sales_guard_egs_preparation();
"""


class Migration(migrations.Migration):
    dependencies = [("sales", "0013_egsunitpreparation")]
    operations = [migrations.RunSQL(SQL, "DROP TRIGGER sales_egs_preparation_guard ON sales_egsunitpreparation; DROP FUNCTION sales_guard_egs_preparation();")]
