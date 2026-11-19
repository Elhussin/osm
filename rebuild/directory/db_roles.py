from psycopg import sql


def grant_tenant_runtime(cursor, schema, role):
    """Used by provisioning and tested with an independently restricted DB role."""
    schema_id, role_id = sql.Identifier(schema), sql.Identifier(role)
    cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(schema_id, role_id))
    cursor.execute(sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {} TO {}").format(schema_id, role_id))
    cursor.execute(sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA {} TO {}").format(schema_id, role_id))
    for function in ('inventory_gate_transfer_storage', 'inventory_guard_transfer_setup', 'inventory_complete_transfer_setup', 'inventory_fence_transfer_account'):
        cursor.execute("SELECT to_regprocedure(%s)", [schema + "." + function + "()"])
        if cursor.fetchone()[0]:
            cursor.execute(sql.SQL("GRANT EXECUTE ON FUNCTION {}.{}() TO {}").format(schema_id, sql.Identifier(function), role_id))
    for function in ('inventory_issue_wait_reservation(uuid)', 'inventory_issue_budget(jsonb)', 'inventory_check_issue_plan(jsonb)', 'inventory_issue_stock_allowed(text,text,jsonb,jsonb)', 'inventory_assert_issue_journal(uuid)', 'inventory_assert_issue_history(uuid)', 'inventory_complete_issue_value(uuid)', 'inventory_check_issue_line(jsonb)', 'inventory_return_wait(uuid,uuid,text)', 'inventory_check_return_plan(jsonb)', 'inventory_return_stock_allowed(text,text,jsonb,jsonb)', 'inventory_assert_return_journal(uuid)', 'inventory_assert_return_history(uuid)', 'inventory_complete_return_value(uuid)', 'inventory_complete_return_parent()', 'inventory_gate_return_cost_storage()', 'inventory_check_order_reservation_plan(jsonb)', 'inventory_assert_order_reservation_history(uuid)', 'inventory_assert_order_receipt(uuid)', 'inventory_complete_order_reservation_source()', 'inventory_complete_order_reservation_event()', 'inventory_protect_order_reservation()', 'inventory_reservation_budget(jsonb)', 'inventory_check_reservation_plan(jsonb)', 'inventory_reservation_allowed(text,text,jsonb,jsonb)', 'inventory_assert_reservation_history(uuid)', 'inventory_complete_reservation_value(uuid)', 'inventory_protect_reservation_history()', "inventory_check_delivery_versions(jsonb)", "inventory_version_capacity(bigint,bigint,bigint,integer,bigint)", "inventory_assert_current_book(uuid,uuid,uuid)", "inventory_guard_delivery_reservation()", "inventory_delivery_capacity(bigint,bigint,bigint,bigint,bigint,integer)", "inventory_guard_delivery_epoch_retirement()", "inventory_check_delivery_plan(jsonb)", "inventory_guard_delivery_allocation()", "inventory_assert_delivery_journal(uuid)", "inventory_complete_delivery_value(uuid)", "inventory_delivery_stock_allowed(text,text,jsonb,jsonb)", "inventory_gate_delivery_cost_storage()", "inventory_assert_empty_proof(uuid,uuid,uuid,jsonb,uuid)", "inventory_guard_empty_admission()", "inventory_guard_cost_pool()", "inventory_complete_empty_admission()", "inventory_guard_value_event()", "inventory_complete_value_event()", "inventory_require_source_value()", "inventory_guard_epoch_seed()", "inventory_complete_epoch_seed()", "purchase_amount(numeric)", "purchase_guard()", "purchase_complete()", "inventory_guard_opening_period()", "inventory_guard_opening()", "inventory_check_opening()", "inventory_assert_opening(uuid)", "inventory_fence_opening_stock()", "inventory_guard_cost_setup()", "suppliers_guard()", "suppliers_complete()", "sales_shift_cash(uuid)", "sales_return_value(uuid,integer,bigint,bigint)", "sales_guard_return()", "sales_assert_return(uuid)", "sales_check_return()", "sales_guard_return_movement()", "sales_fence_return_source()", "sales_delivery_guard()", "sales_check_delivery()", "sales_assert_delivery(uuid)", "sales_delivery_invoice_reverse_guard()", "sales_guard_cash_payment()", "sales_guard_cash_refund_period()", "sales_assert_cash_payment(uuid)", "sales_assert_cash_refund(uuid)", "sales_validate_cash_complete()", "sales_guard_paid_invoice_reversal()"):
        cursor.execute("SELECT to_regprocedure(%s)", [schema + "." + function])
        if cursor.fetchone()[0]:
            name, args = function.split("(", 1)
            cursor.execute(sql.SQL("GRANT EXECUTE ON FUNCTION {}.{}(" + args + " TO {}").format(schema_id, sql.Identifier(name), role_id))
    for function in ("sales_guard_archive_head", "sales_guard_generation_archive"):
        cursor.execute("SELECT to_regprocedure(%s)", [schema + "." + function + "()"])
        if cursor.fetchone()[0]:
            cursor.execute(sql.SQL("GRANT EXECUTE ON FUNCTION {}.{}() TO {}").format(schema_id, sql.Identifier(function), role_id))
    for table, privileges in (("inventory_costtransfer", "INSERT, UPDATE, DELETE, TRUNCATE"), ("inventory_costtransferleg", "INSERT, UPDATE, DELETE, TRUNCATE"), ("inventory_costreturnallocation", "UPDATE, DELETE"), ("inventory_costdeliveryallocation", "UPDATE, DELETE"), ("sales_fiscalarchivehead", "UPDATE, DELETE"), ("sales_fiscalgenerationarchive", "INSERT, UPDATE, DELETE")):
        cursor.execute("SELECT to_regclass(%s)", [schema + "." + table])
        if cursor.fetchone()[0]:
            cursor.execute(sql.SQL("REVOKE " + privileges + " ON TABLE {}.{} FROM {}").format(schema_id, sql.Identifier(table), role_id))
    for function in ("finance_validate_journal", "finance_guard_period_void", "finance_guard_draft_state", "sales_guard_shift", "sales_validate_shift_event", "sales_guard_register_active", "sales_validate_order", "sales_validate_order_hold", "sales_validate_invoice", "sales_validate_invoice_reversal", "sales_guard_invoiced_order", "sales_validate_invoice_document", "sales_guard_validation_attempt", "sales_guard_egs_preparation", "sales_guard_fiscal_preparation", "sales_guard_generation_work", "sales_validate_generation_reservation", "sales_guard_reserved_abandonment", "sales_guard_generation_input", "sales_guard_generation_hash", "sales_guard_artifact_candidate", "sales_guard_artifact_validation", "sales_guard_artifact_proof"):
        cursor.execute("SELECT to_regprocedure(%s)", [schema + "." + function + "()"])
        if cursor.fetchone()[0]:
            cursor.execute(sql.SQL("GRANT EXECUTE ON FUNCTION {}.{}() TO {}").format(schema_id, sql.Identifier(function), role_id))
    for function in ("sales_assert_invoice", "sales_assert_invoice_reversal"):
        cursor.execute("SELECT to_regprocedure(%s)", [schema + "." + function + "(uuid)"])
        if cursor.fetchone()[0]:
            cursor.execute(sql.SQL("GRANT EXECUTE ON FUNCTION {}.{}(uuid) TO {}").format(schema_id, sql.Identifier(function), role_id))
    cursor.execute("SELECT to_regprocedure(%s)", [schema + ".sales_assert_generation_claim(uuid,uuid)"])
    if cursor.fetchone()[0]:
        cursor.execute(sql.SQL("GRANT EXECUTE ON FUNCTION {}.sales_assert_generation_claim(uuid,uuid) TO {}").format(schema_id, role_id))
    cursor.execute(sql.SQL("REVOKE INSERT, UPDATE, DELETE ON TABLE {}.django_migrations FROM {}").format(schema_id, role_id))
    cursor.execute("SELECT to_regclass(%s)", [schema + ".access_auditevent"])
    if cursor.fetchone()[0]:
        cursor.execute(sql.SQL("REVOKE UPDATE, DELETE ON TABLE {}.access_auditevent FROM {}").format(schema_id, role_id))
    for table in ("inventory_transferaccountingrevision", "inventory_costemptyadmission", "inventory_costvalueevent", "inventory_costvalueline", "inventory_costepoch", "inventory_costpool", "purchasing_purchaserevision", "inventory_costopening", "inventory_costopeningline", "inventory_costsetuprevision", "suppliers_supplierrevision", "clinical_prescriptionrevision", "clinical_examimage", "inventory_stockreceipt", "inventory_stockmovement", "inventory_reservationevent", "inventory_stockoperation", "inventory_stocklot", "finance_fiscalprofilerevision", "finance_setupoperation", "finance_journalrevision", "finance_journalentry", "finance_journalline", "finance_journaloperation", "sales_registeroperation", "sales_shiftevent", "sales_taxtreatmentrevision", "sales_taxquote", "sales_orderrevision", "sales_orderevent", "sales_orderhold", "sales_postingprofilerevision", "sales_invoice", "sales_invoicereversal", "sales_invoicedocumentrevision", "sales_invoicevalidationattempt", "sales_egsunitpreparation", "sales_fiscaldocumentpreparation", "sales_fiscalpreparationabandonment", "sales_fiscalgenerationreservation", "sales_fiscalgenerationclaim", "sales_fiscalgenerationinput", "sales_fiscalgenerationhash", "sales_fiscalartifactcandidate", "sales_fiscalartifactvalidation", "sales_fiscalartifactproof", "sales_cashpayment", "sales_cashpaymentreversal", "sales_saledelivery", "sales_saledeliveryline", "sales_salereturn", "sales_salereturnline"):
        cursor.execute("SELECT to_regclass(%s)", [schema + "." + table])
        if cursor.fetchone()[0]:
            cursor.execute(sql.SQL("REVOKE UPDATE, DELETE ON TABLE {}.{} FROM {}").format(schema_id, sql.Identifier(table), role_id))
    cursor.execute("SELECT to_regclass(%s)", [schema + ".inventory_stockbalance"])
    if cursor.fetchone()[0]:
        cursor.execute(sql.SQL("REVOKE DELETE ON TABLE {}.inventory_stockbalance FROM {}").format(schema_id, role_id))
    cursor.execute("SELECT to_regclass(%s)", [schema + ".inventory_transferaccountingrevision"])
    if cursor.fetchone()[0]:
        cursor.execute(sql.SQL("REVOKE TRUNCATE ON TABLE {}.inventory_transferaccountingrevision FROM {}").format(schema_id, role_id))
    for table, columns in {"inventory_costemptyadmission": ("sealed",), "inventory_costvalueevent": ("sealed",), "inventory_costpool": ("quantity", "value", "version", "reserved", "balance_version"), "inventory_costepoch": ("sealed",), "purchasing_purchasedraft": ("version", "state"), "inventory_costopening": ("sealed",), "suppliers_supplier": ("data", "version"), "sales_invoicecounter": ("next_number",), "sales_saleorder": ("state", "version", "current_revision_id", "confirmed_quote_id"), "sales_cashshift": ("state", "custodian_id", "pending_to_id", "pending_cash", "expected_cash", "counted_cash", "difference", "closed_at", "version"), "sales_cashregister": ("name", "active", "version"), "finance_journaldraft": ("state", "version"), "finance_journalcounter": ("next_number",), "finance_account": ("name", "active", "version"), "finance_accountingperiod": ("state", "version"), "inventory_stockposition": ("on_hand", "reserved", "version", "branch_id"), "inventory_stockreservation": ("held", "issued", "released", "cancelled", "version"), "catalog_product": ("name", "brand", "model", "active", "version"), "catalog_variant": ("base_price", "active", "version"), "catalog_pricerule": ("active",)}.items():
        cursor.execute("SELECT to_regclass(%s)", [schema + "." + table])
        if cursor.fetchone()[0]:
            cursor.execute(sql.SQL("REVOKE UPDATE, DELETE ON TABLE {}.{} FROM {}").format(schema_id, sql.Identifier(table), role_id))
            cursor.execute(sql.SQL("GRANT UPDATE ({}) ON TABLE {}.{} TO {}").format(sql.SQL(", ").join(map(sql.Identifier, columns)), schema_id, sql.Identifier(table), role_id))
