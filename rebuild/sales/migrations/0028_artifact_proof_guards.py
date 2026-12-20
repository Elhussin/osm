from django.db import migrations


SQL = """
CREATE FUNCTION sales_guard_artifact_proof() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE c sales_fiscalartifactcandidate%ROWTYPE; i sales_fiscalgenerationinput%ROWTYPE;
 keys text[] := ARRAY['candidate_id','xml_sha256','unsigned_sha256','canonical_sha256','certificate_sha256','policy_sha256','schema_tree_sha256','schema_profile','qr_profile','engine_sha256','engine_version','local_checks_passed','qr_verified','full_xades_verified','certificate_trust_verified','provider_profile_approved','can_finalize','production_ready'];
BEGIN
 IF TG_OP <> 'INSERT' THEN
  RAISE EXCEPTION 'artifact proof history is immutable' USING ERRCODE='23514';
 END IF;
 SELECT * INTO c FROM sales_fiscalartifactcandidate WHERE id=NEW.candidate_id;
 SELECT x.* INTO i FROM sales_fiscalgenerationinput x JOIN sales_fiscalgenerationhash h ON h.generation_input_id=x.id WHERE h.id=c.generation_hash_id;
 IF c.id IS NULL OR i.id IS NULL THEN
  RAISE EXCEPTION 'artifact proof source missing' USING ERRCODE='23514';
 END IF;
 PERFORM sales_assert_generation_claim(i.reservation_id,NEW.recorded_claim_id);
 IF jsonb_typeof(NEW.report) IS DISTINCT FROM 'object' OR NOT (NEW.report ?& keys) OR NEW.report-keys<>'{}'::jsonb
 OR NEW.report->>'candidate_id' IS DISTINCT FROM c.id::text
 OR NEW.report->>'xml_sha256' IS DISTINCT FROM c.raw_sha256
 OR NEW.report->>'xml_sha256' IS DISTINCT FROM encode(sha256(c.xml),'hex')
 OR NEW.report->>'unsigned_sha256' IS DISTINCT FROM i.source_sha256
 OR NEW.report->>'unsigned_sha256' IS DISTINCT FROM encode(sha256(i.unsigned_xml),'hex')
 OR NEW.report->>'canonical_sha256' IS DISTINCT FROM c.canonical_sha256
 OR NEW.report->'local_checks_passed' IS DISTINCT FROM 'true'::jsonb
 OR NEW.report->'qr_verified' IS DISTINCT FROM 'false'::jsonb
 OR NEW.report->'full_xades_verified' IS DISTINCT FROM 'false'::jsonb
 OR NEW.report->'certificate_trust_verified' IS DISTINCT FROM 'false'::jsonb
 OR NEW.report->'provider_profile_approved' IS DISTINCT FROM 'false'::jsonb
 OR NEW.report->'can_finalize' IS DISTINCT FROM 'false'::jsonb
 OR NEW.report->'production_ready' IS DISTINCT FROM 'false'::jsonb
 OR EXISTS(SELECT 1 FROM jsonb_each(NEW.report) WHERE key=ANY(ARRAY['xml_sha256','unsigned_sha256','canonical_sha256','certificate_sha256','policy_sha256','schema_tree_sha256','engine_sha256']) AND (jsonb_typeof(value)<>'string' OR value#>>'{}' !~ '^[a-f0-9]{64}$'))
 OR jsonb_typeof(NEW.report->'engine_version') IS DISTINCT FROM 'string' OR NEW.report->>'engine_version' !~ '^[0-9]{3,8}$'
 OR jsonb_typeof(NEW.report->'schema_profile') IS DISTINCT FROM 'string' OR NEW.report->>'schema_profile' !~ '^[a-z0-9][a-z0-9_.-]{0,79}$'
 OR NEW.report->>'qr_profile' IS DISTINCT FROM 'qa-rawhash-raw64-spki-certsig-v1'
 OR octet_length(NEW.report::text)>8000 OR NEW.payload_digest !~ '^[a-f0-9]{64}$' OR length(btrim(NEW.reason))=0 THEN
  RAISE EXCEPTION 'invalid artifact proof binding or shape' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER sales_artifact_proof_guard BEFORE INSERT OR UPDATE OR DELETE ON sales_fiscalartifactproof
 FOR EACH ROW EXECUTE FUNCTION sales_guard_artifact_proof();
"""


class Migration(migrations.Migration):
    dependencies = [('sales','0027_fiscalartifactproof')]
    operations = [migrations.RunSQL(SQL,"""
DROP TRIGGER sales_artifact_proof_guard ON sales_fiscalartifactproof;
DROP FUNCTION sales_guard_artifact_proof();
""")]
