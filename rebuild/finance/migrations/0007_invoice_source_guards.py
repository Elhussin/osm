from django.db import migrations


def install(apps, schema_editor):
    schema = schema_editor.quote_name(schema_editor.connection.schema_name)
    schema_editor.execute(UPDATED.format(schema=schema))
    schema_editor.execute(GUARDS.format(schema=schema))


def uninstall(apps, schema_editor):
    schema = schema_editor.quote_name(schema_editor.connection.schema_name)
    schema_editor.execute(f"""
        DROP TRIGGER sales_invoice_complete ON {schema}.sales_invoice;
        DROP TRIGGER sales_invoice_reversal_complete ON {schema}.sales_invoicereversal;
        DROP TRIGGER sales_invoiced_order_state ON {schema}.sales_saleorder;
        DROP FUNCTION {schema}.sales_validate_invoice();
        DROP FUNCTION {schema}.sales_validate_invoice_reversal();
        DROP FUNCTION {schema}.sales_guard_invoiced_order();
        DROP FUNCTION {schema}.sales_assert_invoice(uuid);
        DROP FUNCTION {schema}.sales_assert_invoice_reversal(uuid);
    """)
    schema_editor.execute(ORIGINAL.format(schema=schema))


GUARDS = r"""
CREATE FUNCTION {schema}.sales_assert_invoice(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $invoice$
DECLARE i record; o record; q record; m record; e record; expected integer;
BEGIN
    SELECT * INTO i FROM {schema}.sales_invoice WHERE id=target;
    IF NOT FOUND THEN RETURN; END IF;
    SELECT * INTO o FROM {schema}.sales_saleorder WHERE id=i.order_id;
    SELECT * INTO q FROM {schema}.sales_taxquote WHERE id=i.quote_id;
    SELECT * INTO m FROM {schema}.sales_postingprofilerevision WHERE id=i.posting_profile_id;
    IF o.state IS DISTINCT FROM 'confirmed' OR o.branch_id IS DISTINCT FROM i.branch_id
       OR o.customer_id IS DISTINCT FROM i.customer_id OR o.current_revision_id IS DISTINCT FROM i.order_revision_id
       OR o.confirmed_quote_id IS DISTINCT FROM i.quote_id OR o.version IS DISTINCT FROM i.order_version
       OR q.branch_id IS DISTINCT FROM i.branch_id OR q.customer_id IS DISTINCT FROM i.customer_id
       OR q.fiscal_profile_id IS DISTINCT FROM i.fiscal_profile_id OR q.net IS DISTINCT FROM i.net
       OR q.vat IS DISTINCT FROM i.vat OR q.tax_inclusive IS DISTINCT FROM i.tax_inclusive
       OR q.payable_rounding IS DISTINCT FROM i.payable_rounding OR q.payable IS DISTINCT FROM i.payable
       OR m.branch_id IS DISTINCT FROM i.branch_id OR m.state IS DISTINCT FROM 'enabled' OR m.valid_from>i.issued_on THEN
        RAISE EXCEPTION 'Invoice source mismatch' USING ERRCODE='23514';
    END IF;
    SELECT * INTO e FROM {schema}.finance_journalentry WHERE invoice_id=i.id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Invoice journal required' USING ERRCODE='23514';
    END IF;
    IF e.branch_id IS DISTINCT FROM i.branch_id OR e.period_id IS DISTINCT FROM i.period_id
       OR e.entry_date IS DISTINCT FROM i.issued_on OR e.created_by_id IS DISTINCT FROM i.created_by_id
       OR e.total_debit IS DISTINCT FROM i.payable OR e.total_credit IS DISTINCT FROM i.payable THEN
        RAISE EXCEPTION 'Invoice journal source mismatch' USING ERRCODE='23514';
    END IF;
    expected := 1 + (i.net>0)::integer + (i.vat>0)::integer + (i.payable_rounding<>0)::integer;
    IF (SELECT count(*) FROM {schema}.finance_journalline WHERE entry_id=e.id)<>expected OR EXISTS (
        SELECT 1 FROM {schema}.finance_journalline l WHERE l.entry_id=e.id AND NOT COALESCE((
            (l.account_id=m.receivable_id AND l.debit=i.payable AND l.credit=0)
            OR (i.net>0 AND l.account_id=m.revenue_id AND l.debit=0 AND l.credit=i.net)
            OR (i.vat>0 AND l.account_id=m.vat_payable_id AND l.debit=0 AND l.credit=i.vat)
            OR (i.payable_rounding>0 AND l.account_id=m.rounding_id AND l.debit=0 AND l.credit=i.payable_rounding)
            OR (i.payable_rounding<0 AND l.account_id=m.rounding_id AND l.debit=-i.payable_rounding AND l.credit=0)), false)) THEN
        RAISE EXCEPTION 'Invoice journal lines mismatch' USING ERRCODE='23514';
    END IF;
    RETURN;
END $invoice$;
REVOKE ALL ON FUNCTION {schema}.sales_assert_invoice(uuid) FROM PUBLIC;
CREATE FUNCTION {schema}.sales_validate_invoice() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $trigger$
BEGIN
    PERFORM {schema}.sales_assert_invoice(NEW.id);
    RETURN NULL;
END $trigger$;
REVOKE ALL ON FUNCTION {schema}.sales_validate_invoice() FROM PUBLIC;
CREATE CONSTRAINT TRIGGER sales_invoice_complete AFTER INSERT OR UPDATE ON {schema}.sales_invoice
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {schema}.sales_validate_invoice();

CREATE FUNCTION {schema}.sales_assert_invoice_reversal(target uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $reverse$
DECLARE r record; original record; e record; invoice_day date;
BEGIN
    SELECT * INTO r FROM {schema}.sales_invoicereversal WHERE id=target;
    IF NOT FOUND THEN RETURN; END IF;
    SELECT * INTO original FROM {schema}.finance_journalentry WHERE invoice_id=r.invoice_id;
    SELECT * INTO e FROM {schema}.finance_journalentry WHERE id=r.entry_id;
    SELECT issued_on INTO invoice_day FROM {schema}.sales_invoice WHERE id=r.invoice_id;
    IF e.reverses_id IS DISTINCT FROM original.id OR original.id IS NULL OR e.entry_date IS DISTINCT FROM r.entry_date
       OR r.entry_date<invoice_day OR e.created_by_id IS DISTINCT FROM r.created_by_id THEN
        RAISE EXCEPTION 'Invoice reversal source mismatch' USING ERRCODE='23514';
    END IF;
    IF (SELECT count(*) FROM {schema}.finance_journalline WHERE entry_id=e.id)<>
       (SELECT count(*) FROM {schema}.finance_journalline WHERE entry_id=original.id) OR EXISTS (
        SELECT 1 FROM {schema}.finance_journalline source WHERE source.entry_id=original.id AND NOT EXISTS (
            SELECT 1 FROM {schema}.finance_journalline target WHERE target.entry_id=e.id AND target.position=source.position
            AND target.account_id=source.account_id AND target.debit=source.credit AND target.credit=source.debit
            AND target.description=source.description AND target.account_snapshot=source.account_snapshot)) THEN
        RAISE EXCEPTION 'Invoice reversal lines mismatch' USING ERRCODE='23514';
    END IF;
    RETURN;
END $reverse$;
REVOKE ALL ON FUNCTION {schema}.sales_assert_invoice_reversal(uuid) FROM PUBLIC;
CREATE FUNCTION {schema}.sales_validate_invoice_reversal() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $trigger$
BEGIN
    PERFORM {schema}.sales_assert_invoice_reversal(NEW.id);
    RETURN NULL;
END $trigger$;
REVOKE ALL ON FUNCTION {schema}.sales_validate_invoice_reversal() FROM PUBLIC;
CREATE CONSTRAINT TRIGGER sales_invoice_reversal_complete AFTER INSERT OR UPDATE ON {schema}.sales_invoicereversal
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {schema}.sales_validate_invoice_reversal();

CREATE FUNCTION {schema}.sales_guard_invoiced_order() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $order$
BEGIN
    IF NEW.state='cancelled' AND EXISTS(SELECT 1 FROM {schema}.sales_invoice WHERE order_id=NEW.id) THEN
        RAISE EXCEPTION 'Invoiced order cannot be cancelled' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $order$;
REVOKE ALL ON FUNCTION {schema}.sales_guard_invoiced_order() FROM PUBLIC;
CREATE TRIGGER sales_invoiced_order_state BEFORE UPDATE OF state ON {schema}.sales_saleorder
FOR EACH ROW EXECUTE FUNCTION {schema}.sales_guard_invoiced_order();
"""


class Migration(migrations.Migration):
    dependencies = [("finance", "0006_journalentry_invoice_alter_journaloperation_kind_and_more")]
    operations = [migrations.RunPython(install, uninstall)]

# Frozen definitions preserve the prior manual-journal guards on rollback.
ORIGINAL = r"""
CREATE OR REPLACE FUNCTION {schema}.finance_validate_journal() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $body$
DECLARE targets uuid[]; target uuid; item record;
BEGIN
    IF TG_TABLE_NAME = 'finance_journalentry' THEN
        targets := ARRAY[NEW.id];
    ELSIF TG_OP = 'INSERT' THEN
        targets := ARRAY[NEW.entry_id];
    ELSIF TG_OP = 'DELETE' THEN
        targets := ARRAY[OLD.entry_id];
    ELSE
        targets := ARRAY[OLD.entry_id, NEW.entry_id];
    END IF;
    FOR target IN SELECT DISTINCT unnest(targets) LOOP
        SELECT e.*, d.branch_id AS draft_branch, d.state AS draft_state,
            r.draft_id AS revision_draft, r.period_id AS revision_period,
            r.entry_date AS revision_date, r.total_debit AS revision_debit, r.total_credit AS revision_credit,
            p.starts_on, p.ends_on, p.state AS period_state,
            original.branch_id AS original_branch, original.reverses_id AS original_reverses,
            original.total_debit AS original_debit, original.total_credit AS original_credit,
            sums.line_count, sums.debit_sum, sums.credit_sum,
            EXISTS(SELECT 1 FROM {schema}.finance_journaloperation op WHERE op.entry_id=e.id AND
                ((e.revision_id IS NOT NULL AND op.kind='journal_posted' AND op.draft_id=e.draft_id)
                 OR (e.reverses_id IS NOT NULL AND op.kind='journal_reversed' AND op.draft_id IS NULL))) AS recorded
        INTO item FROM {schema}.finance_journalentry e
        LEFT JOIN {schema}.finance_journaldraft d ON d.id=e.draft_id
        LEFT JOIN {schema}.finance_journalrevision r ON r.id=e.revision_id
        LEFT JOIN {schema}.finance_accountingperiod p ON p.id=e.period_id
        LEFT JOIN {schema}.finance_journalentry original ON original.id=e.reverses_id
        LEFT JOIN LATERAL (
            SELECT count(*) AS line_count, coalesce(sum(l.debit),0) AS debit_sum,
                coalesce(sum(l.credit),0) AS credit_sum
            FROM {schema}.finance_journalline l WHERE l.entry_id=e.id
        ) sums ON true WHERE e.id=target;
        IF NOT FOUND THEN CONTINUE; END IF;
        IF item.line_count NOT BETWEEN 2 AND 40 OR item.debit_sum<>item.total_debit
            OR item.credit_sum<>item.total_credit OR item.debit_sum<>item.credit_sum
            OR NOT item.recorded OR item.period_state='void'
            OR item.entry_date<item.starts_on OR item.entry_date>item.ends_on THEN
            RAISE EXCEPTION 'Journal is incomplete or unbalanced' USING ERRCODE='23514';
        END IF;
        IF item.revision_id IS NOT NULL AND
            (item.draft_id IS DISTINCT FROM item.revision_draft OR item.branch_id IS DISTINCT FROM item.draft_branch
             OR item.draft_state IS DISTINCT FROM 'posted' OR item.period_id IS DISTINCT FROM item.revision_period
             OR item.entry_date IS DISTINCT FROM item.revision_date OR item.total_debit IS DISTINCT FROM item.revision_debit
             OR item.total_credit IS DISTINCT FROM item.revision_credit) THEN
            RAISE EXCEPTION 'Journal revision source mismatch' USING ERRCODE='23514';
        END IF;
        IF item.reverses_id IS NOT NULL AND
            (item.branch_id IS DISTINCT FROM item.original_branch OR item.original_reverses IS NOT NULL
             OR item.total_debit IS DISTINCT FROM item.original_credit OR item.total_credit IS DISTINCT FROM item.original_debit) THEN
            RAISE EXCEPTION 'Journal reversal source mismatch' USING ERRCODE='23514';
        END IF;
    END LOOP;
    RETURN NULL;
END $body$;
"""

UPDATED = r"""
CREATE OR REPLACE FUNCTION {schema}.finance_validate_journal() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $body$
DECLARE targets uuid[]; target uuid; item record;
BEGIN
    IF TG_TABLE_NAME = 'finance_journalentry' THEN
        targets := ARRAY[NEW.id];
    ELSIF TG_OP = 'INSERT' THEN
        targets := ARRAY[NEW.entry_id];
    ELSIF TG_OP = 'DELETE' THEN
        targets := ARRAY[OLD.entry_id];
    ELSE
        targets := ARRAY[OLD.entry_id, NEW.entry_id];
    END IF;
    FOR target IN SELECT DISTINCT unnest(targets) LOOP
        SELECT e.*, d.branch_id AS draft_branch, d.state AS draft_state,
            r.draft_id AS revision_draft, r.period_id AS revision_period,
            r.entry_date AS revision_date, r.total_debit AS revision_debit, r.total_credit AS revision_credit,
            p.starts_on, p.ends_on, p.state AS period_state,
            original.branch_id AS original_branch, original.reverses_id AS original_reverses,
            original.total_debit AS original_debit, original.total_credit AS original_credit, original.invoice_id AS original_invoice,
            sums.line_count, sums.debit_sum, sums.credit_sum,
            EXISTS(SELECT 1 FROM {schema}.finance_journaloperation op WHERE op.entry_id=e.id AND
                ((e.revision_id IS NOT NULL AND op.kind='journal_posted' AND op.draft_id=e.draft_id)
                 OR (e.reverses_id IS NOT NULL AND op.kind='journal_reversed' AND op.draft_id IS NULL) OR (e.invoice_id IS NOT NULL AND op.kind='invoice_posted' AND op.draft_id IS NULL))) AS recorded
        INTO item FROM {schema}.finance_journalentry e
        LEFT JOIN {schema}.finance_journaldraft d ON d.id=e.draft_id
        LEFT JOIN {schema}.finance_journalrevision r ON r.id=e.revision_id
        LEFT JOIN {schema}.finance_accountingperiod p ON p.id=e.period_id
        LEFT JOIN {schema}.finance_journalentry original ON original.id=e.reverses_id
        LEFT JOIN LATERAL (
            SELECT count(*) AS line_count, coalesce(sum(l.debit),0) AS debit_sum,
                coalesce(sum(l.credit),0) AS credit_sum
            FROM {schema}.finance_journalline l WHERE l.entry_id=e.id
        ) sums ON true WHERE e.id=target;
        IF NOT FOUND THEN CONTINUE; END IF;
        IF item.line_count NOT BETWEEN 2 AND 40 OR item.debit_sum<>item.total_debit
            OR item.credit_sum<>item.total_credit OR item.debit_sum<>item.credit_sum
            OR NOT item.recorded OR item.period_state='void'
            OR item.entry_date<item.starts_on OR item.entry_date>item.ends_on THEN
            RAISE EXCEPTION 'Journal is incomplete or unbalanced' USING ERRCODE='23514';
        END IF;
        IF item.revision_id IS NOT NULL AND
            (item.draft_id IS DISTINCT FROM item.revision_draft OR item.branch_id IS DISTINCT FROM item.draft_branch
             OR item.draft_state IS DISTINCT FROM 'posted' OR item.period_id IS DISTINCT FROM item.revision_period
             OR item.entry_date IS DISTINCT FROM item.revision_date OR item.total_debit IS DISTINCT FROM item.revision_debit
             OR item.total_credit IS DISTINCT FROM item.revision_credit) THEN
            RAISE EXCEPTION 'Journal revision source mismatch' USING ERRCODE='23514';
        END IF;
        IF item.reverses_id IS NOT NULL AND
            (item.branch_id IS DISTINCT FROM item.original_branch OR item.original_reverses IS NOT NULL
             OR item.total_debit IS DISTINCT FROM item.original_credit OR item.total_credit IS DISTINCT FROM item.original_debit) THEN
            RAISE EXCEPTION 'Journal reversal source mismatch' USING ERRCODE='23514';
        END IF;
        IF item.invoice_id IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM {schema}.sales_invoice i WHERE i.id=item.invoice_id AND i.branch_id=item.branch_id
            AND i.period_id=item.period_id AND i.issued_on=item.entry_date AND i.payable=item.total_debit
            AND i.currency=item.currency AND i.created_by_id=item.created_by_id) THEN
            RAISE EXCEPTION 'Invoice journal source mismatch' USING ERRCODE='23514';
        END IF;
        IF item.invoice_id IS NOT NULL THEN
            PERFORM {schema}.sales_assert_invoice(item.invoice_id);
        END IF;
        IF item.original_invoice IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM {schema}.sales_invoicereversal r WHERE r.entry_id=item.id AND r.invoice_id=item.original_invoice) THEN
            RAISE EXCEPTION 'Invoice reversal document required' USING ERRCODE='23514';
        END IF;
        IF item.original_invoice IS NOT NULL THEN
            PERFORM {schema}.sales_assert_invoice_reversal((SELECT id FROM {schema}.sales_invoicereversal WHERE entry_id=item.id));
        END IF;
    END LOOP;
    RETURN NULL;
END $body$;
"""
