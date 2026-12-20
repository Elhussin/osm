from django.db import migrations


SQL = """
CREATE FUNCTION sales_guard_validation_attempt() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP <> 'INSERT' THEN
  RAISE EXCEPTION 'validation attempts are immutable' USING ERRCODE='23514';
 END IF;
 IF jsonb_typeof(NEW.report) IS DISTINCT FROM 'object'
 OR NOT (NEW.report ?& ARRAY['invoice_id','xml_sha256','xml_bytes','checked_at','status','sdk_version','sdk_hashes','exit_code','global_result','stages','codes','protocol_valid','can_issue_invoice','can_submit_to_zatca','production_ready'])
 OR NEW.report - ARRAY['invoice_id','xml_sha256','xml_bytes','checked_at','status','sdk_version','sdk_hashes','exit_code','global_result','stages','codes','protocol_valid','can_issue_invoice','can_submit_to_zatca','production_ready'] <> '{}'::jsonb
 OR NEW.report->>'invoice_id' IS DISTINCT FROM NEW.invoice_id::text
 OR coalesce(NEW.report->>'status','') NOT IN ('passed','failed','blocked')
 OR coalesce(NEW.report->>'xml_sha256','') !~ '^[a-f0-9]{64}$'
 OR jsonb_typeof(NEW.report->'xml_bytes') IS DISTINCT FROM 'number'
 OR coalesce(NEW.report->>'xml_bytes','') !~ '^[1-9][0-9]{0,6}$'
 OR (NEW.report->>'xml_bytes')::bigint > 2000000
 OR NEW.report->'can_issue_invoice' IS DISTINCT FROM 'false'::jsonb
 OR NEW.report->'can_submit_to_zatca' IS DISTINCT FROM 'false'::jsonb
 OR NEW.report->'production_ready' IS DISTINCT FROM 'false'::jsonb
 OR jsonb_typeof(NEW.report->'sdk_hashes') IS DISTINCT FROM 'object'
 OR jsonb_typeof(NEW.report->'stages') IS DISTINCT FROM 'object'
 OR jsonb_typeof(NEW.report->'codes') IS DISTINCT FROM 'array'
 OR jsonb_typeof(NEW.report->'protocol_valid') IS DISTINCT FROM 'boolean'
 OR coalesce(NEW.payload_digest,'') !~ '^[a-f0-9]{64}$'
 OR octet_length(NEW.report::text) > 12000 THEN
  RAISE EXCEPTION 'invalid diagnostic validation report' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER sales_validation_attempt_guard BEFORE INSERT OR UPDATE OR DELETE ON sales_invoicevalidationattempt
 FOR EACH ROW EXECUTE FUNCTION sales_guard_validation_attempt();
"""


class Migration(migrations.Migration):
    dependencies = [("sales", "0011_invoicevalidationattempt")]
    operations = [migrations.RunSQL(SQL, "DROP TRIGGER sales_validation_attempt_guard ON sales_invoicevalidationattempt; DROP FUNCTION sales_guard_validation_attempt();")]
