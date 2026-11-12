from django.db import migrations


SQL = """
CREATE FUNCTION sales_guard_artifact_candidate() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE h sales_fiscalgenerationhash%ROWTYPE; reservation_uuid uuid;
BEGIN
 IF TG_OP <> 'INSERT' THEN
  RAISE EXCEPTION 'artifact candidate is immutable' USING ERRCODE='23514';
 END IF;
 SELECT * INTO h FROM sales_fiscalgenerationhash WHERE id=NEW.generation_hash_id;
 SELECT reservation_id INTO reservation_uuid FROM sales_fiscalgenerationinput WHERE id=h.generation_input_id;
 IF h.id IS NULL OR reservation_uuid IS NULL THEN
  RAISE EXCEPTION 'artifact candidate source missing' USING ERRCODE='23514';
 END IF;
 PERFORM sales_assert_generation_claim(reservation_uuid, NEW.recorded_claim_id);
 IF NEW.canonical_sha256 IS DISTINCT FROM h.canonical_sha256
 OR NEW.raw_sha256 IS DISTINCT FROM encode(sha256(NEW.xml),'hex')
 OR octet_length(NEW.xml) NOT BETWEEN 1 AND 2000000
 OR NEW.engine_sha256 !~ '^[a-f0-9]{64}$' OR NEW.engine_version !~ '^[0-9]{3,8}$'
 OR NEW.payload_digest !~ '^[a-f0-9]{64}$' OR length(btrim(NEW.reason))=0
 OR NEW.id='00000000-0000-0000-0000-000000000000'::uuid THEN
  RAISE EXCEPTION 'invalid artifact candidate binding or metadata' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER sales_artifact_candidate_guard BEFORE INSERT OR UPDATE OR DELETE ON sales_fiscalartifactcandidate
 FOR EACH ROW EXECUTE FUNCTION sales_guard_artifact_candidate();
"""


class Migration(migrations.Migration):
    dependencies = [("sales", "0023_fiscalartifactcandidate")]
    operations = [migrations.RunSQL(SQL, """
DROP TRIGGER sales_artifact_candidate_guard ON sales_fiscalartifactcandidate;
DROP FUNCTION sales_guard_artifact_candidate();
""")]
