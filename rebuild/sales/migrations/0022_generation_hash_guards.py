from django.db import migrations


SQL = """
CREATE FUNCTION sales_guard_generation_hash() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE input_row sales_fiscalgenerationinput%ROWTYPE;
BEGIN
 IF TG_OP <> 'INSERT' THEN
  RAISE EXCEPTION 'generation hash is immutable' USING ERRCODE='23514';
 END IF;
 SELECT * INTO input_row FROM sales_fiscalgenerationinput WHERE id=NEW.generation_input_id;
 IF input_row.id IS NULL THEN
  RAISE EXCEPTION 'generation input missing' USING ERRCODE='23514';
 END IF;
 PERFORM sales_assert_generation_claim(input_row.reservation_id, NEW.recorded_claim_id);
 IF NEW.source_sha256 IS DISTINCT FROM input_row.source_sha256
 OR NEW.source_sha256 IS DISTINCT FROM encode(sha256(input_row.unsigned_xml),'hex')
 OR NEW.canonical_sha256 !~ '^[a-f0-9]{64}$' OR NEW.engine_sha256 !~ '^[a-f0-9]{64}$'
 OR NEW.invoice_hash !~ '^[A-Za-z0-9+/]{43}=$'
 OR NEW.canonical_size NOT BETWEEN 1 AND 2000000
 OR NEW.engine_version !~ '^[0-9]{3,8}$'
 OR NEW.algorithm<>'http://www.w3.org/2006/12/xml-c14n11'
 OR NEW.payload_digest !~ '^[a-f0-9]{64}$' OR length(btrim(NEW.reason))=0
 OR NEW.id='00000000-0000-0000-0000-000000000000'::uuid THEN
  RAISE EXCEPTION 'invalid canonical hash metadata' USING ERRCODE='23514';
 END IF;
 IF NEW.invoice_hash IS DISTINCT FROM encode(decode(NEW.canonical_sha256,'hex'),'base64') THEN
  RAISE EXCEPTION 'canonical hash encoding mismatch' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER sales_generation_hash_guard BEFORE INSERT OR UPDATE OR DELETE ON sales_fiscalgenerationhash
 FOR EACH ROW EXECUTE FUNCTION sales_guard_generation_hash();
"""


class Migration(migrations.Migration):
    dependencies = [("sales", "0021_fiscalgenerationhash")]
    operations = [migrations.RunSQL(SQL, """
DROP TRIGGER sales_generation_hash_guard ON sales_fiscalgenerationhash;
DROP FUNCTION sales_guard_generation_hash();
""")]
