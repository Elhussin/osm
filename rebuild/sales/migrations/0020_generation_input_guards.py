from django.db import migrations


SQL = """
CREATE FUNCTION sales_guard_generation_input() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP <> 'INSERT' THEN
  RAISE EXCEPTION 'generation input is immutable' USING ERRCODE='23514';
 END IF;
 PERFORM sales_assert_generation_claim(NEW.reservation_id, NEW.allocated_claim_id);
 IF NEW.counter<>1 OR NEW.previous_hash<>'NWZlY2ViNjZmZmM4NmYzOGQ5NTI3ODZjNmQ2OTZjNzljMmRiYzIzOWRkNGU5MWI0NjcyOWQ3M2EyN2ZiNTdlOQ=='
 THEN
  RAISE EXCEPTION 'only initial test sequence input supported' USING ERRCODE='23514';
 END IF;
 IF octet_length(NEW.unsigned_xml) NOT BETWEEN 1 AND 2000000
 OR NEW.source_sha256 IS DISTINCT FROM encode(sha256(NEW.unsigned_xml),'hex')
 OR NEW.payload_digest !~ '^[a-f0-9]{64}$' OR length(btrim(NEW.reason))=0
 OR NEW.id='00000000-0000-0000-0000-000000000000'::uuid THEN
  RAISE EXCEPTION 'invalid generation input' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER sales_generation_input_guard BEFORE INSERT OR UPDATE OR DELETE ON sales_fiscalgenerationinput
 FOR EACH ROW EXECUTE FUNCTION sales_guard_generation_input();
"""


class Migration(migrations.Migration):
    dependencies = [("sales", "0019_fiscalgenerationinput")]
    operations = [migrations.RunSQL(SQL, """
DROP TRIGGER sales_generation_input_guard ON sales_fiscalgenerationinput;
DROP FUNCTION sales_guard_generation_input();
""")]
