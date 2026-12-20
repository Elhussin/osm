"""Forward repair: 0030 was already applied to the independent rebuild DB."""
from importlib import import_module
from django.db import migrations


SQL = """
CREATE OR REPLACE FUNCTION sales_guard_archive_head() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE u sales_egsunitpreparation%ROWTYPE;
BEGIN
 IF TG_OP <> 'INSERT' THEN
  RAISE EXCEPTION 'archive head foundation is immutable' USING ERRCODE='23514';
 END IF;
 PERFORM 1 FROM access_accesslock WHERE key=1 FOR UPDATE;
 IF NOT FOUND THEN
  RAISE EXCEPTION 'archive access lock missing' USING ERRCODE='23514';
 END IF;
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
"""

# A rollback restores the historical function without deleting any data/records.
historical = import_module('sales.migrations.0030_archive_foundation_guards').SQL
REVERSE = historical.split('CREATE TRIGGER sales_archive_head_guard', 1)[0].replace('CREATE FUNCTION', 'CREATE OR REPLACE FUNCTION', 1)


class Migration(migrations.Migration):
    dependencies = [('sales', '0030_archive_foundation_guards')]
    operations = [migrations.RunSQL(SQL, REVERSE)]
