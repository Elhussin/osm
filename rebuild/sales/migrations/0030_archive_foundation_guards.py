from django.db import migrations


SQL = """
CREATE FUNCTION sales_guard_archive_head() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE u sales_egsunitpreparation%ROWTYPE;
BEGIN
 IF TG_OP <> 'INSERT' THEN
  RAISE EXCEPTION 'archive head foundation is immutable' USING ERRCODE='23514';
 END IF;
 PERFORM 1 FROM access_accesslock WHERE id=1 FOR UPDATE;
 SELECT * INTO u FROM sales_egsunitpreparation WHERE id=NEW.egs_preparation_id;
 IF u.id IS NULL OR u.deployment_scope <> 'test'
 OR NOT EXISTS(SELECT 1 FROM public.directory_company WHERE schema_name=current_schema() AND id=u.company_id AND state='ready')
 OR NOT EXISTS(SELECT 1 FROM access_branch WHERE id=u.branch_id AND active)
 OR NOT EXISTS(SELECT 1 FROM finance_fiscalprofilerevision WHERE id=u.fiscal_profile_id AND registration_status='registered')
 OR u.fiscal_profile_id IS DISTINCT FROM (SELECT id FROM finance_fiscalprofilerevision ORDER BY version DESC LIMIT 1)
 OR NEW.counter IS DISTINCT FROM 0 OR NEW.last_archive_id IS NOT NULL OR NEW.canonical_sha256 IS NOT NULL
 OR NEW.operation_key='00000000-0000-0000-0000-000000000000'::uuid
 OR NEW.payload_digest !~ '^[a-f0-9]{64}$' OR length(btrim(NEW.reason))=0 THEN
  RAISE EXCEPTION 'invalid test archive genesis head' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER sales_archive_head_guard BEFORE INSERT OR UPDATE OR DELETE ON sales_fiscalarchivehead
 FOR EACH ROW EXECUTE FUNCTION sales_guard_archive_head();

CREATE FUNCTION sales_guard_generation_archive() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE c sales_fiscalartifactcandidate%ROWTYPE; i sales_fiscalgenerationinput%ROWTYPE;
 r sales_fiscalgenerationreservation%ROWTYPE; p sales_fiscaldocumentpreparation%ROWTYPE;
 h sales_fiscalarchivehead%ROWTYPE; value text;
BEGIN
 IF TG_OP <> 'INSERT' THEN
  RAISE EXCEPTION 'generation archive history is immutable' USING ERRCODE='23514';
 END IF;
 SELECT * INTO c FROM sales_fiscalartifactcandidate WHERE id=NEW.candidate_id;
 SELECT x.* INTO i FROM sales_fiscalgenerationinput x JOIN sales_fiscalgenerationhash g ON g.generation_input_id=x.id WHERE g.id=c.generation_hash_id;
 SELECT * INTO r FROM sales_fiscalgenerationreservation WHERE id=i.reservation_id;
 SELECT * INTO p FROM sales_fiscaldocumentpreparation WHERE id=r.preparation_id;
 IF c.id IS NULL OR i.id IS NULL OR r.id IS NULL OR p.id IS NULL THEN
  RAISE EXCEPTION 'archive source missing' USING ERRCODE='23514';
 END IF;
 PERFORM sales_assert_generation_claim(r.id,NEW.recorded_claim_id);
 SELECT * INTO h FROM sales_fiscalarchivehead WHERE egs_preparation_id=NEW.head_id FOR UPDATE;
 IF h.egs_preparation_id IS NULL OR h.egs_preparation_id IS DISTINCT FROM r.egs_preparation_id
 OR NEW.reservation_id IS DISTINCT FROM r.id OR NEW.counter IS DISTINCT FROM i.counter
 OR NEW.previous_hash IS DISTINCT FROM i.previous_hash
 OR NEW.xml IS DISTINCT FROM c.xml OR NEW.raw_sha256 IS DISTINCT FROM c.raw_sha256
 OR NEW.raw_sha256 IS DISTINCT FROM encode(sha256(NEW.xml),'hex')
 OR NEW.canonical_sha256 IS DISTINCT FROM c.canonical_sha256
 OR NEW.unsigned_sha256 IS DISTINCT FROM i.source_sha256
 OR NEW.financial_sha256 IS DISTINCT FROM p.source_digest
 OR octet_length(NEW.xml) NOT BETWEEN 1 AND 2000000 OR length(btrim(NEW.reason))=0 THEN
  RAISE EXCEPTION 'archive immutable source binding mismatch' USING ERRCODE='23514';
 END IF;
 IF h.counter >= 9223372036854775807 THEN
  RAISE EXCEPTION 'archive counter exhausted' USING ERRCODE='23514';
 END IF;
 IF NEW.counter IS DISTINCT FROM h.counter+1 THEN
  RAISE EXCEPTION 'archive counter does not extend head' USING ERRCODE='23514';
 END IF;
 FOREACH value IN ARRAY ARRAY[NEW.raw_sha256,NEW.canonical_sha256,NEW.unsigned_sha256,NEW.financial_sha256,NEW.context_sha256,NEW.intent_sha256,NEW.payload_digest] LOOP
  IF value IS NULL OR value !~ '^[a-f0-9]{64}$' THEN
   RAISE EXCEPTION 'archive digest shape invalid' USING ERRCODE='23514';
  END IF;
 END LOOP;
 -- Deliberate SQL closure, including for the deployment owner. No Boolean,
 -- SDK diagnostic, context pin, local proof or environment setting opens it.
 RAISE EXCEPTION 'archive completion checkpoint is not implemented' USING ERRCODE='23514';
END $$;
CREATE TRIGGER sales_generation_archive_guard BEFORE INSERT OR UPDATE OR DELETE ON sales_fiscalgenerationarchive
 FOR EACH ROW EXECUTE FUNCTION sales_guard_generation_archive();
"""


class Migration(migrations.Migration):
    dependencies = [('sales', '0029_archive_foundation')]
    operations = [migrations.RunSQL(SQL, """
DROP TRIGGER sales_generation_archive_guard ON sales_fiscalgenerationarchive;
DROP FUNCTION sales_guard_generation_archive();
DROP TRIGGER sales_archive_head_guard ON sales_fiscalarchivehead;
DROP FUNCTION sales_guard_archive_head();
""")]
