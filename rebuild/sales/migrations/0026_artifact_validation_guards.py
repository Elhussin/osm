from django.db import migrations


SQL = """
CREATE FUNCTION sales_guard_artifact_validation() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE c sales_fiscalartifactcandidate%ROWTYPE; reservation_uuid uuid; document_kind text; required jsonb;
 keys text[] := ARRAY['candidate_id','xml_sha256','xml_bytes','checked_at','status','sdk_version','sdk_hashes','exit_code','global_result','stages','codes','protocol_valid','required_stages','certificate_sha256','certificate_trust_verified','can_finalize','can_issue_invoice','can_submit_to_zatca','production_ready'];
BEGIN
 IF TG_OP <> 'INSERT' THEN
  RAISE EXCEPTION 'artifact validation history is immutable' USING ERRCODE='23514';
 END IF;
 SELECT * INTO c FROM sales_fiscalartifactcandidate WHERE id=NEW.candidate_id;
 SELECT i.reservation_id,p.kind INTO reservation_uuid,document_kind FROM sales_fiscalgenerationhash h
 JOIN sales_fiscalgenerationinput i ON i.id=h.generation_input_id
 JOIN sales_fiscalgenerationreservation r ON r.id=i.reservation_id
 JOIN sales_fiscaldocumentpreparation p ON p.id=r.preparation_id WHERE h.id=c.generation_hash_id;
 IF c.id IS NULL OR reservation_uuid IS NULL THEN
  RAISE EXCEPTION 'artifact validation source missing' USING ERRCODE='23514';
 END IF;
 PERFORM sales_assert_generation_claim(reservation_uuid,NEW.recorded_claim_id);
 required := CASE WHEN document_kind='simplified' THEN '["XSD","EN","KSA","PIH","QR","SIGNATURE"]'::jsonb ELSE '["XSD","EN","KSA","PIH"]'::jsonb END;
 IF jsonb_typeof(NEW.report) IS DISTINCT FROM 'object' OR NOT (NEW.report ?& keys) OR NEW.report-keys<>'{}'::jsonb
 OR NEW.report->>'candidate_id' IS DISTINCT FROM c.id::text
 OR NEW.report->>'xml_sha256' IS DISTINCT FROM c.raw_sha256
 OR NEW.report->>'xml_sha256' IS DISTINCT FROM encode(sha256(c.xml),'hex')
 OR NEW.report->'xml_bytes' IS DISTINCT FROM to_jsonb(octet_length(c.xml))
 OR NEW.report->'required_stages' IS DISTINCT FROM required
 OR coalesce(NEW.report->>'status','') NOT IN ('passed','failed','blocked')
 OR jsonb_typeof(NEW.report->'checked_at') IS DISTINCT FROM 'string' OR length(NEW.report->>'checked_at') NOT BETWEEN 20 AND 40
 OR jsonb_typeof(NEW.report->'sdk_hashes') IS DISTINCT FROM 'object'
 OR jsonb_typeof(NEW.report->'stages') IS DISTINCT FROM 'object'
 OR jsonb_typeof(NEW.report->'codes') IS DISTINCT FROM 'array'
 OR jsonb_typeof(NEW.report->'protocol_valid') IS DISTINCT FROM 'boolean'
 OR NEW.report->'certificate_trust_verified' IS DISTINCT FROM 'false'::jsonb
 OR NEW.report->'can_finalize' IS DISTINCT FROM 'false'::jsonb
 OR NEW.report->'can_issue_invoice' IS DISTINCT FROM 'false'::jsonb
 OR NEW.report->'can_submit_to_zatca' IS DISTINCT FROM 'false'::jsonb
 OR NEW.report->'production_ready' IS DISTINCT FROM 'false'::jsonb
 OR (NEW.report->'certificate_sha256'<>'null'::jsonb AND (jsonb_typeof(NEW.report->'certificate_sha256')<>'string' OR NEW.report->>'certificate_sha256' !~ '^[a-f0-9]{64}$'))
 OR octet_length(NEW.report::text)>32000
 OR NEW.payload_digest !~ '^[a-f0-9]{64}$' OR length(btrim(NEW.reason))=0 THEN
  RAISE EXCEPTION 'invalid artifact diagnostic shape or binding' USING ERRCODE='23514';
 END IF;
 IF EXISTS(SELECT 1 FROM jsonb_each_text(NEW.report->'stages') WHERE key NOT IN ('XSD','EN','KSA','PIH','QR','SIGNATURE') OR value NOT IN ('PASSED','FAILED'))
 OR jsonb_array_length(NEW.report->'codes')>128
 OR EXISTS(SELECT 1 FROM jsonb_array_elements(NEW.report->'codes') x WHERE jsonb_typeof(x)<>'string' OR x#>>'{}' !~ '^[A-Za-z][A-Za-z0-9_-]{0,79}$') THEN
  RAISE EXCEPTION 'invalid artifact diagnostic stage or code' USING ERRCODE='23514';
 END IF;
 IF NEW.report->>'status'='blocked' THEN
  IF NEW.report->'sdk_version'<>'null'::jsonb OR NEW.report->'sdk_hashes'<>'{}'::jsonb OR NEW.report->'exit_code'<>'null'::jsonb
   OR NEW.report->'global_result'<>'null'::jsonb OR NEW.report->'stages'<>'{}'::jsonb OR NEW.report->'codes'<>'[]'::jsonb OR NEW.report->'protocol_valid'<>'false'::jsonb THEN
   RAISE EXCEPTION 'blocked artifact diagnostic carries success evidence' USING ERRCODE='23514';
  END IF;
 ELSE
  IF coalesce(NEW.report->>'sdk_version','') !~ '^[0-9]+[.][0-9]+[.][0-9]+$'
   OR NOT ((NEW.report->'sdk_hashes') ?& ARRAY['cli','xsd','en','ksa','usage','xsd_tree'])
   OR (NEW.report->'sdk_hashes')-ARRAY['cli','xsd','en','ksa','usage','xsd_tree']<>'{}'::jsonb
   OR EXISTS(SELECT 1 FROM jsonb_each(NEW.report->'sdk_hashes') WHERE jsonb_typeof(value)<>'string' OR value#>>'{}' !~ '^[a-f0-9]{64}$') THEN
   RAISE EXCEPTION 'artifact SDK fingerprint metadata invalid' USING ERRCODE='23514';
  END IF;
 END IF;
 IF NEW.report->>'status'='passed' AND (NEW.report->'exit_code'<>'0'::jsonb OR NEW.report->>'global_result' IS DISTINCT FROM 'PASSED'
 OR NEW.report->'protocol_valid'<>'true'::jsonb OR NEW.report->'codes'<>'[]'::jsonb
 OR EXISTS(SELECT 1 FROM jsonb_array_elements_text(required) stage WHERE NEW.report->'stages'->>stage IS DISTINCT FROM 'PASSED')
 OR EXISTS(SELECT 1 FROM jsonb_each_text(NEW.report->'stages') WHERE value<>'PASSED')) THEN
  RAISE EXCEPTION 'artifact local pass lacks required stages' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER sales_artifact_validation_guard BEFORE INSERT OR UPDATE OR DELETE ON sales_fiscalartifactvalidation
 FOR EACH ROW EXECUTE FUNCTION sales_guard_artifact_validation();
"""


class Migration(migrations.Migration):
    dependencies = [("sales", "0025_fiscalartifactvalidation")]
    operations = [migrations.RunSQL(SQL, """
DROP TRIGGER sales_artifact_validation_guard ON sales_fiscalartifactvalidation;
DROP FUNCTION sales_guard_artifact_validation();
""")]
