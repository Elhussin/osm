from django.db import migrations


SQL = """
CREATE FUNCTION sales_guard_generation_work() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE p sales_fiscaldocumentpreparation%ROWTYPE; r sales_fiscalgenerationreservation%ROWTYPE;
 latest sales_fiscalgenerationclaim%ROWTYPE;
BEGIN
 IF TG_OP <> 'INSERT' THEN
  RAISE EXCEPTION 'generation work history is immutable' USING ERRCODE='23514';
 END IF;
 PERFORM key FROM access_accesslock WHERE key=1 FOR UPDATE;
 IF NEW.payload_digest !~ '^[a-f0-9]{64}$' OR length(btrim(NEW.reason))=0
 OR NEW.id='00000000-0000-0000-0000-000000000000'::uuid THEN
  RAISE EXCEPTION 'invalid generation work request' USING ERRCODE='23514';
 END IF;
 IF TG_TABLE_NAME='sales_fiscalgenerationreservation' THEN
  SELECT * INTO p FROM sales_fiscaldocumentpreparation WHERE id=NEW.preparation_id;
  IF p.id IS NULL OR p.egs_preparation_id<>NEW.egs_preparation_id
  OR EXISTS(SELECT 1 FROM sales_fiscalpreparationabandonment WHERE preparation_id=p.id)
  OR NOT EXISTS(SELECT 1 FROM sales_egsunitpreparation u JOIN sales_invoice i ON i.id=p.invoice_id
    JOIN access_branch b ON b.id=i.branch_id
    WHERE u.id=NEW.egs_preparation_id AND u.deployment_scope='test' AND b.active
      AND u.fiscal_profile_id=i.fiscal_profile_id AND u.fiscal_profile_id=(SELECT id FROM finance_fiscalprofilerevision ORDER BY version DESC LIMIT 1))
  OR EXISTS(SELECT 1 FROM sales_invoicereversal WHERE invoice_id=p.invoice_id) THEN
   RAISE EXCEPTION 'invalid test reservation source' USING ERRCODE='23514';
  END IF;
 ELSE
  SELECT * INTO r FROM sales_fiscalgenerationreservation WHERE id=NEW.reservation_id;
  SELECT * INTO latest FROM sales_fiscalgenerationclaim WHERE reservation_id=NEW.reservation_id ORDER BY version DESC LIMIT 1;
  IF r.id IS NULL OR (latest.id IS NULL AND (NEW.version<>1 OR NEW.previous_claim_id IS NOT NULL OR NEW.created_by_id<>r.created_by_id))
  OR (latest.id IS NOT NULL AND (NEW.version<>latest.version+1 OR NEW.previous_claim_id IS DISTINCT FROM latest.id)) THEN
   RAISE EXCEPTION 'invalid recovery claim chain' USING ERRCODE='23514';
  END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER sales_generation_reservation_guard BEFORE INSERT OR UPDATE OR DELETE ON sales_fiscalgenerationreservation
 FOR EACH ROW EXECUTE FUNCTION sales_guard_generation_work();
CREATE TRIGGER sales_generation_claim_guard BEFORE INSERT OR UPDATE OR DELETE ON sales_fiscalgenerationclaim
 FOR EACH ROW EXECUTE FUNCTION sales_guard_generation_work();

CREATE FUNCTION sales_validate_generation_reservation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NOT EXISTS(SELECT 1 FROM sales_fiscalgenerationclaim WHERE reservation_id=NEW.id AND version=1 AND previous_claim_id IS NULL AND created_by_id=NEW.created_by_id) THEN
  RAISE EXCEPTION 'reservation needs an initial claim at commit' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE CONSTRAINT TRIGGER sales_generation_reservation_complete AFTER INSERT ON sales_fiscalgenerationreservation
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION sales_validate_generation_reservation();

CREATE FUNCTION sales_guard_reserved_abandonment() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 PERFORM key FROM access_accesslock WHERE key=1 FOR UPDATE;
 IF EXISTS(SELECT 1 FROM sales_fiscalgenerationreservation WHERE preparation_id=NEW.preparation_id) THEN
  RAISE EXCEPTION 'reserved preparation cannot be abandoned' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER sales_reserved_abandonment_guard BEFORE INSERT ON sales_fiscalpreparationabandonment
 FOR EACH ROW EXECUTE FUNCTION sales_guard_reserved_abandonment();

CREATE FUNCTION sales_assert_generation_claim(reservation_uuid uuid, claim_uuid uuid) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
 PERFORM key FROM access_accesslock WHERE key=1 FOR UPDATE;
 IF claim_uuid IS NULL OR claim_uuid IS DISTINCT FROM (SELECT id FROM sales_fiscalgenerationclaim WHERE reservation_id=reservation_uuid ORDER BY version DESC LIMIT 1)
 OR NOT EXISTS(SELECT 1 FROM sales_fiscalgenerationreservation r
   JOIN sales_fiscaldocumentpreparation p ON p.id=r.preparation_id
   JOIN sales_invoice i ON i.id=p.invoice_id
   JOIN sales_egsunitpreparation u ON u.id=r.egs_preparation_id
   JOIN access_branch b ON b.id=i.branch_id
   WHERE r.id=reservation_uuid AND b.active AND u.deployment_scope='test'
    AND u.fiscal_profile_id=i.fiscal_profile_id AND u.fiscal_profile_id=(SELECT id FROM finance_fiscalprofilerevision ORDER BY version DESC LIMIT 1)
    AND p.source_digest=i.snapshot_digest
    AND NOT EXISTS(SELECT 1 FROM sales_invoicereversal WHERE invoice_id=i.id)
    AND NOT EXISTS(SELECT 1 FROM sales_fiscalpreparationabandonment WHERE preparation_id=p.id)) THEN
  RAISE EXCEPTION 'generation claim is stale or source blocked' USING ERRCODE='23514';
 END IF;
END $$;
"""


class Migration(migrations.Migration):
    dependencies = [("sales", "0017_fiscalgenerationreservation_fiscalgenerationclaim")]
    operations = [migrations.RunSQL(SQL, """
DROP TRIGGER sales_reserved_abandonment_guard ON sales_fiscalpreparationabandonment;
DROP TRIGGER sales_generation_reservation_complete ON sales_fiscalgenerationreservation;
DROP TRIGGER sales_generation_claim_guard ON sales_fiscalgenerationclaim;
DROP TRIGGER sales_generation_reservation_guard ON sales_fiscalgenerationreservation;
DROP FUNCTION sales_assert_generation_claim(uuid,uuid);
DROP FUNCTION sales_guard_reserved_abandonment();
DROP FUNCTION sales_validate_generation_reservation();
DROP FUNCTION sales_guard_generation_work();
""")]
