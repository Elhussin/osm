from django.db import migrations


SQL = """
CREATE FUNCTION sales_guard_fiscal_preparation() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE source sales_invoice%ROWTYPE; unit sales_egsunitpreparation%ROWTYPE;
BEGIN
 IF TG_OP <> 'INSERT' THEN
  RAISE EXCEPTION 'fiscal preparations and abandonments are immutable' USING ERRCODE='23514';
 END IF;
 IF NEW.payload_digest !~ '^[a-f0-9]{64}$' OR length(btrim(NEW.reason))=0 THEN
  RAISE EXCEPTION 'invalid fiscal preparation request' USING ERRCODE='23514';
 END IF;
 IF TG_TABLE_NAME='sales_fiscalpreparationabandonment' THEN
  RETURN NEW;
 END IF;
 SELECT * INTO source FROM sales_invoice WHERE id=NEW.invoice_id;
 SELECT * INTO unit FROM sales_egsunitpreparation WHERE id=NEW.egs_preparation_id;
 IF source.id IS NULL OR unit.id IS NULL OR source.branch_id<>unit.branch_id
 OR source.fiscal_profile_id<>unit.fiscal_profile_id
 OR source.fiscal_profile_id IS DISTINCT FROM (SELECT id FROM finance_fiscalprofilerevision ORDER BY version DESC LIMIT 1)
 OR NOT EXISTS (SELECT 1 FROM public.directory_company WHERE id=unit.company_id AND schema_name=current_schema() AND state='ready')
 OR NOT EXISTS (SELECT 1 FROM access_branch WHERE id=unit.branch_id AND active)
 OR source.document_revision_id IS NULL OR source.snapshot->'document'->>'kind' IS DISTINCT FROM NEW.kind
 OR source.snapshot->'seller'->>'vat_number' IS DISTINCT FROM unit.vat_number
 OR NEW.source_digest<>source.snapshot_digest OR NEW.id=source.id OR NEW.id='00000000-0000-0000-0000-000000000000'::uuid
 OR date_trunc('second',NEW.planned_at)<>NEW.planned_at OR NEW.planned_at<source.created_at-interval '1 second'
 OR EXISTS (SELECT 1 FROM sales_invoicereversal WHERE invoice_id=NEW.invoice_id)
 OR EXISTS (SELECT 1 FROM sales_fiscaldocumentpreparation p WHERE p.invoice_id=NEW.invoice_id
   AND NOT EXISTS (SELECT 1 FROM sales_fiscalpreparationabandonment a WHERE a.preparation_id=p.id))
 OR (NEW.previous_preparation_id IS NOT NULL AND NOT EXISTS (
   SELECT 1 FROM sales_fiscaldocumentpreparation p JOIN sales_fiscalpreparationabandonment a ON a.preparation_id=p.id
   WHERE p.id=NEW.previous_preparation_id AND p.invoice_id=NEW.invoice_id)) THEN
  RAISE EXCEPTION 'invalid fiscal preparation source or predecessor' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER sales_fiscal_preparation_guard BEFORE INSERT OR UPDATE OR DELETE ON sales_fiscaldocumentpreparation
 FOR EACH ROW EXECUTE FUNCTION sales_guard_fiscal_preparation();
CREATE TRIGGER sales_fiscal_abandonment_guard BEFORE INSERT OR UPDATE OR DELETE ON sales_fiscalpreparationabandonment
 FOR EACH ROW EXECUTE FUNCTION sales_guard_fiscal_preparation();
"""


class Migration(migrations.Migration):
    dependencies = [("sales", "0015_fiscaldocumentpreparation_and_more")]
    operations = [migrations.RunSQL(SQL, "DROP TRIGGER sales_fiscal_abandonment_guard ON sales_fiscalpreparationabandonment; DROP TRIGGER sales_fiscal_preparation_guard ON sales_fiscaldocumentpreparation; DROP FUNCTION sales_guard_fiscal_preparation();")]
