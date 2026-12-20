# سجل الاختبارات

<<<<<<< HEAD
## تقرير المرحلة صفر — 2026-12-19 — تحقق جزئي

الفرع codex/ai-phase0. لا يوجد معرّف مستقل لهذه المراجعة ضمن مهام ERP. بقي R10-M05 في الانتظار. لم تُستخدم بيانات إنتاج أو خدمات خارجية.

### إعادة فحص Docker في 2026-12-19

بعد تشغيل Docker أُعيد أمرا version أدناه. تغير الخطأ إلى permission denied على القناتين، وكذلك عند docker --context desktop-linux ps --format '{{.Names}}'. من الجذر أعاد python -c "import socket; print(socket.socket().connect_ex(('127.0.0.1',55432)))" الرمز 10061. لم يتوفر اتصال بقاعدة التطوير، وبقيت اختبارات Django والمتصفح معلقة.

### بعد تشغيل قاعدة التطوير — 2026-12-19

تأكد تطابق إعدادات التطوير المحلية. docker --context desktop-linux version --format '{{.Server.Version}}' رفض الوصول. أعاد فحص المقبس السابق 10060. نجحت إعادة اختبارات AgentKit التسعة وفحص القفل و48 سياسة. نجح فتح صفحة ثابتة داخل Chromium بواسطة Playwright. من rebuild مع PGCONNECT_TIMEOUT=5 وPLAYWRIGHT_BROWSERS_PATH يشير إلى .tools/browsers اكتشف pdm run test عدد 282 واكتشف pdm run test-browser عدد 38. خرج كلاهما برمز 1 بسبب ConnectionTimeout قبل تشغيل الحالات. من الجذر توقف pwsh -NoProfile -File tools/agentkit/check-local-db.ps1 برمز 1 عند فحص الاتصال. يتحقق المشغل من الهدف ويرفض وجود قاعدة اختبار مسبقة قبل كل أمر. لم يتحقق مسار النجاح بعد. لم يتغير حظر M05.

### البيئة وإعادة التشغيل

تعذر تشغيل python العام عبر WindowsApps وفشل PDM العام في ensurepip. نجح استخدام النسخ المحلية الموجودة وفق ADR 0002. من جذر المشروع في PowerShell، للجلسة فقط

    $env:PATH="$pwd\rebuild\.tools\pdm\Scripts;$pwd\rebuild\.venv\Scripts;$env:PATH"
    $env:PDM_CHECK_UPDATE='false'
    python -V
    pdm --version
    python tools/agentkit/agent.py doctor
    python tools/agentkit/agent.py brief
    python tools/agentkit/agent.py plan
    python tools/agentkit/agent.py measure
    python -B -m unittest discover -s tools/agentkit
    python tools/agentkit/agent.py short python -B -m unittest discover -s tools/agentkit
    git diff --check
    pwsh -NoProfile -File scripts/check-rebuild.ps1
    pwsh -NoProfile -File scripts/check-discovery.ps1
    Set-Location rebuild
    pdm lock --check
    pdm run test-policy

Python 3.12.14 يطابق قيد المشروع 3.12، وPDM 2.29.7 مطابق لدليل التشغيل. Git 2.55.0 وPowerShell 7.7.0 متاحان. doctor يفحص المسار فقط. لم يلزم تثبيت حزم جديدة. الأدوات الاختيارية rg وruff وast-grep وpyright وpre-commit وgh غائبة عن PATH. يكفي git grep للبحث الحالي. لا يُنصح بإضافة أدوات تغير الملفات أو تتصل بحسابات خارجية تلقائيًا.

### الأدلة والحدود

- نجحت 8 اختبارات أصلية ثم 9 بعد إضافة فحص الأسماء والترويسات والمحتوى للمهارات الـ14 المتتبعة. لم تظهر مهارات OSM في قائمة هذه الجلسة. يلزم فتح جلسة جديدة من الجذر والتحقق من ظهور الأسماء وتجربة اختيار osm-testing بطلب تخطيط فحوص محلية. لا يثبت فحص الملفات اختيار المهارة.
- نجح فحص القفل و48 اختبار سياسة وفحص خطة البناء والحصر الثابت لـ781 ملفًا و10 مواصفات و6 فحوص حدود. تحذير NoTypeInformation غير مانع.
- Docker CLI 29.7.2 مثبت. فشل كل من docker -H npipe:////./pipe/docker_engine version --format '{{.Server.Version}}' وdocker -H npipe:////./pipe/dockerDesktopLinuxEngine version --format '{{.Server.Version}}' لغياب القناتين. لم يُشغّل pdm run test أو pdm run test-browser لعدم توفر PostgreSQL معزول ومتحقق منه. إعادة تشغيلهما بعد تجهيز بيئة RUNBOOK المعزولة مطلوبة. لا تُحتسب نتائج CI القديمة هنا.
- قبل تحديث الوثائق قارن measure عدد 27021 حرفًا في المراجع مع 1320 في الملخص، بانخفاض 95.1% في طول النص فقط. أظهر plan الحزمة الكاملة عند تغييرات غير مصنفة. نجح short واختبار حفظ رمز الفشل 7 واختصار المخرجات. لا تستخدمه مع الأسرار. لتقدير الوفر الحقيقي قارن التوكنات والزمن والإعادات ونجاح الفحوص لخمس مهام متقاربة قبل وبعد.
- لا حاجة حالية إلى Serena MCP. يقيّم محليًا على مشروع تجريبي إذا أصبح تتبع الرموز عبر الوحدات مكلفًا. يؤجل Context7 MCP لأن التحقق الحالي لا يحتاج استعلامات توثيق خارجية. لم يُفعّل أي منهما.
- صُححت إشارة الدليل إلى install.py portable لغياب المثبت. لم يُختبر النقل إلى مستودع آخر.
=======
## T240 | passed
Task: R11
Step: R11-M05 transfer_cost_atomic_writer / transfer_command_preparation only, ADR0097
Date: 2026-11-19
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_transfer_preparation inventory_tests.test_transfer_accounting.TransferAccountingContractTests.test_actual_same_asset_two_balanced_branch_proposals_no_net_company_change_or_write inventory_tests.test_transfer_accounting.TransferAccountingContractTests.test_actual_different_asset_maps_preserve_exact_full_source_value inventory_tests.test_transfer_accounting.TransferAccountingContractTests.test_actual_zero_value_has_two_branch_effect_descriptors_and_no_zero_journal inventory_tests.test_transfer_storage.TransferStorageTests.test_zero_nonzero_json_flags_and_old_source_leg_cannot_authorize_storage inventory_tests.test_transfer_setup.TransferSetupTests.test_current_owner_company_superuser_and_actor_bound_recovery_before_lookup --verbosity 2 --noinput --failfast
Result: exit0,14 actual PostgreSQL cases in504.729s (9new/5retained). Private caller-atomic boundary, actual latest saved config versus missing/blocked/renamed/stale account snapshot, strict/stale physical versions and canonical plan, actual held stock not consumed. Live BOTH-branch clerk stock authorization without cost/ledger grants; superuser/branch revocation/foreign-company denial before config/source reads. Internal returned financial data is not an HTML/API/business DTO and no new route is exposed. Independent NOWAIT connections prove BOTH epoch/balance/pool locks, selected existing lot source/destination identities and financial counter are held inside caller transaction. Existing/missing lot projections create no rows/IDs; serial moves the same identity between branches with on_hand remaining1. Zero has no JEs/counter birth. Owner-only transient counter-capacity probes restored in finally; local four-number headroom rejects insufficient room but is NOT full shared inverse capacity. Actual production SQL grant helper permits locked preparation while source INSERT remains denied. Stock/positions/pools/value events/JEs/counter/audit/source records unchanged by preparation; existing same/different/zero branch journal proposals, native storage gate and owner recovery controls retained. No actual transfer source posting/recovery/inverse, native shared capacity, real writer concurrency or public/fiscal/provider/full-suite acceptance. Only command preparation component may close; parent transfer_cost_atomic_writer/transfer_cost_source remains in_progress.

## T239 | passed
Task: R11
Step: R11-M05 transfer_cost_storage current-schema migration harness, ADR0096
Date: 2026-11-19
Command: pwsh -NoProfile -File rebuild/.tools/run-transfer-storage-migrations.ps1
Expanded command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_delivery_cost_storage.DeliveryCostStorageTests.test_additive_tenant_schema_round_trip_preserves_real_unvalued_and_opening_history inventory_tests.test_return_cost_storage.ReturnCostStorageTests.test_additive_safe_roundtrip_preserves_actual_old_return_cash_stock_and_opening inventory_tests.test_issue_posting.ValuedIssuePostingTests.test_safe_upgrade_roundtrip_preserves_existing_neutral_source_and_public_absence --verbosity 2 --noinput --failfast
Result: exit0,3 retained PostgreSQL roundtrip cases in220.787s. Delivery/return storage and neutral standalone reservation-source migration probes now restore all current graph leaves before current application model/service/reconciliation checks, instead of stopping at obsolete inventory0024. Preserve original protected0023 assertions and historical-source downgrade rejection; no production downgrade allowance or guard weakening. Actual unvalued delivery/return, paid/refund/stock/opening/value/ledger and neutral held source remain unchanged; no public schema source functions/tables. T237/T238/T239 total15 distinct PostgreSQL cases (6new/9retained), no overlapping count. Only gated transfer_cost_storage accepted after final runtime/static evidence; parent transfer_cost_source remains in_progress pending full atomic paired writer/correction and public cutover. No full suite/CI/provider/capacity/production transfer proof.

## T238 | passed
Task: R11
Step: R11-M05 transfer_cost_storage retained source controls, ADR0096
Date: 2026-11-19
Command: pwsh -NoProfile -File rebuild/.tools/run-transfer-storage-regression.ps1
Expanded command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_issue_posting.ValuedIssuePostingTests.test_actual_issue_cogs_correction_replay_and_retirement inventory_tests.test_return_posting.ValuedReturnPostingTests.test_actual_return_refund_asset_cogs_and_exact_correction_reconcile inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests.test_real_cashier_delivery_and_exact_saved_cost_correction_reconcile inventory_tests.test_empty_admission.EmptyAdmissionTests.test_absent_balance_atomic_birth_shared_pool_event_and_no_quantity_or_financial_post inventory_tests.test_transfer_setup.TransferSetupTests.test_sealed_opening_and_original_cost_setup_are_unchanged_by_new_company_config inventory_tests.test_transfer_cost.TransferCostReviewTests.test_actual_old_unvalued_transfer_is_not_costed_and_generic_new_transfer_stays_fenced --verbosity 2 --noinput --failfast
Result: exit0,6 retained PostgreSQL cases in349.540s. Actual standalone issue+saved COGS correction/replay/retirement, return+cash refund/asset/COGS exact correction, real cashier delivery+saved-cost correction, explicit empty balance birth/shared epoch event, sealed opening preserved by company config, and old unvalued transfer not retrovalued/generic valued transfer and inverse fenced. Both existing stock and financial sources continue through unchanged validators; no new transfer source writer accepted. T237 adds6 new gated-storage cases; separate3 focused current-schema restore tests T239 still pending. Parent transfer_cost_source/events/book/M05/R11 remains in_progress.

## T237 | passed
Task: R11
Step: R11-M05 transfer_cost_source / transfer_cost_storage, ADR0096
Date: 2026-11-19
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration makemigrations --check --dry-run
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_transfer_storage --verbosity 2 --noinput --failfast
Result: model-state check exit0/No changes detected;6 new PostgreSQL cases exited0 in364.178s. Actual old unvalued transfer + both sealed openings/epochs/config and ledger sources preserved through empty additive downgrade/reapply. Native group/leg INSERT and forged zero/nonzero/sealed/JSON flags rejected, no business-state effects, absent public route. Production grant helper gives new tables SELECT only (no INSERT/UPDATE/DELETE/TRUNCATE/column UPDATE); actual prior source review remains readable. Explicit owner-only corrupt group/leg fixtures are outer-transaction rolled back, never business receipts; retained history prevents downgrade before table/gate loss, and UPDATE/DELETE/TRUNCATE/relabel denied. Unique operation/side/branch/movement/event/value-line/JE slots proved under the same isolated corruption fixture. No existing source constraints/schema widened or actual transfer posting/inverse/capacity/concurrency accepted. Parent transfer_cost_source stays in_progress pending full atomic writer; storage acceptance awaits retained controls/runtime/static finalization. Prior delivery/return/issue migration fixtures also need restoring ALL current leaf migrations before current-code checks, while retaining their original protected-stage assertions; T239 verifies that separate harness correction.

## T236 | passed
Task: R11
Step: R11-M05 transfer_accounting_setup final refinement/retained controls, ADR0095
Date: 2026-11-19
Command: pwsh -NoProfile -File rebuild/.tools/run-transfer-setup-regression.ps1
Expanded command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_transfer_setup.TransferSetupTests.test_native_immutability_forged_snapshot_owner_role_and_account_guards inventory_tests.test_cost_setup.CostSetupTests.test_explicit_snapshot_optional_tax_mapping_and_no_valuation_or_stock_posting inventory_tests.test_cost_setup.CostSetupTests.test_group_and_inactive_ancestor_rejected_by_service_and_database inventory_tests.test_cost_setup.CostSetupTests.test_restricted_runtime_positive_configure_block_read_and_immutable_table sales_tests.test_registers.CashRegisterTests.test_normalized_identity_dedicated_accounts_and_immutable_snapshots sales_tests.test_registers.CashRegisterTests.test_invalid_cash_classification_group_inactive_and_ancestor sales_tests.test_registers.CashRegisterTests.test_activation_rechecks_account_and_disabled_register_does_not_release_mapping inventory_tests.test_transfer_accounting.TransferAccountingContractTests.test_actual_same_asset_two_balanced_branch_proposals_no_net_company_change_or_write inventory_tests.test_transfer_accounting.TransferAccountingContractTests.test_invalid_role_missing_cash_inactive_stale_account_and_closed_period_fail --verbosity 2 --noinput --failfast
Result: exit0,9 PostgreSQL cases in405.448s (1 refined repeat from T235 plus8 retained). Current finance change_account rejects disabling configured clearing with domain ValidationError before DB write; direct SQL native fence remains independently enforced, and blocking/replacing config permits historical retirement. Retained actual cost setup explicit snapshot/no valuation, inactive tree service/native and positive constrained runtime configure/block/history; register dedicated identity/immutable history, invalid cash classification/ancestor and activation/disabled mapping boundaries; actual same-asset paired branch accounting proposal and invalid/occupied/inactive/stale/period denials all passed. Together T235/T236 accept18 distinct PostgreSQL cases,19 successful executions with one overlap excluded. Tool transport disconnected during waiting; inspected original container/log and resumed the same process; no duplicate/concurrent test suite was started and original session ultimately exited0. No timing/performance, full-suite, actual transfer source/writer, public/fiscal/provider claim. T233/T234 failed attempts retained.

## T235 | passed
Task: R11
Step: R11-M05 transfer_accounting_setup new boundaries, ADR0095
Date: 2026-11-19
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_transfer_setup --verbosity 2 --noinput --failfast
Result: exit0,10 new PostgreSQL cases in304.460s. Actual configured/blocked/history/missing/rename-needs-review lifecycle with exact old replay, global latest branch cost role and actual cash separation, strict inputs/unknown/group/wrong-kind accounts/stale versions, current owner/superuser/ownership withdrawal/foreign-company and actor-bound recovery before lookup. Independent same-key and competing-version connections preserve one source/version. Audit injection and native missing-audit completion fail atomically. Native immutable update/delete/truncate, forged versions/snapshots/non-owner and active clearing-disable denial; explicit blocked replacement permits historical account retirement without changing snapshots. Reserved clearing remains excluded from cost/register service and native SQL after blocking. Positive production grant helper/SQL runtime SELECT+INSERT and exact trigger EXECUTE with UPDATE/DELETE/TRUNCATE denied. Additive migration preserves actual existing cost source, refuses retained setup loss on downgrade, and separate config revisions leave a sealed opening/stock/JE unchanged. T233/T234 failures retained, no user runtime deployment in this run. A subsequent friendly finance change_account ValidationError for current clearing-disable is refined in the native-account case and must pass T236 with retained cost/register/proposal controls before closure; do not double-count that repeated case. No stock/value/JE writer/public activation or production/full-suite claim.

## T234 | failed
Task: R11
Step: R11-M05 transfer_accounting_setup, ADR0095 (not accepted)
Date: 2026-11-19
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_transfer_setup --verbosity 2 --noinput --failfast
Result: exit1,10 selected/1 attempted, fixture native-trigger error in32.714s. New guard referenced access_accesslock.id, but the actual singleton primary key is key. Changed both native lock queries to WHERE key=1, matching existing lock_access without weakening serialization. No application assertion/acceptance from this partial run and no user-runtime deployment. Re-run complete suite.

## T233 | failed
Task: R11
Step: R11-M05 transfer_accounting_setup, ADR0095 (not accepted)
Date: 2026-11-19
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_transfer_setup --verbosity 2 --noinput --failfast
Result: exit1,10 selected/1 attempted, migration error in12.468s before business assertions. PostgreSQL schema_editor.execute default empty parameters made psycopg interpret literal percent in PL/pgSQL %ROWTYPE as a placeholder. Pass params=None for the static trusted migration SQL; no interpolation of user data. New table and guard installation transaction rolled back in disposable QA only, no user runtime change. Re-run complete current suite; no acceptance from this failed attempt. Separate makemigrations --check --dry-run returned0/No changes detected; model-state agreement is static only.

## T232 | passed
Task: R11
Step: R11-M05 transfer_accounting_contract, ADR0094
Date: 2026-11-19
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_transfer_accounting inventory_tests.test_transfer_cost.TransferCostReviewTests.test_unequal_averages_exact_partial_exhaustion_conservation_no_posting_or_effects inventory_tests.test_transfer_cost.TransferCostReviewTests.test_strict_inputs_canonical_snapshot_tampering_and_wrong_branch_epoch --verbosity 2 --noinput --failfast
Result: exit0,8 actual PostgreSQL cases in435.015s (6new/2retained). User explicitly selected balanced branch trial balances, resolving T231. Actual same/different asset maps project two independently balanced branch journals at exact partial/full source moving-average cost with opposite same-account clearing; company value conserved. Explicit zero produces two branch descriptors and no zero JE. Current active standalone asset/debit proposed clearing must differ from all roles in both actual cost setups and actual cash-register accounts; missing/invalid/occupied/wrong-kind/inactive/stale account and closed period rejected. Live BOTH-branch/confidential/company scope before finance-account lookup; current clerk/revocation and foreign-company denial. Positive restricted SQL role needs business/source/account SELECT and AccessLock UPDATE only, with unchanged stock/position/value/JE/audit/counter state. Retained source rounding/exhaustion/zero/stale/type/epoch checks passed. No configuration saved, source posting, financial/stock effects, native source migration/grant/HTTP writer or actual inverse implemented; JSON proposal has no authority and all action/readiness/effect flags remain false. Only contract/review accepted; next transfer_accounting_setup and full typed paired storage/writer/correction remain required. No full suite, full I01-I20, production capacity/concurrency, public cutover or official accounting/tax/provider claim.

## T231 | blocked
Task: R11
Step: R11-M05 transfer_accounting_contract draft, ADR0094 (not accepted)
Date: 2026-11-19
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Result: static checks exited0; plan/dependencies/evidence boundary checks and781 tracked legacy classifications/10 specifications/6 discovery boundaries passed. Inspected actual JournalEntry.branch, JournalLine fields, branch-filtered trial_balance/account_ledger and cost setup roles; drafted concrete alternatives, no policy selected. Business input requested: independently balanced branch books versus company-only attribution. No application/model/migration/grant/data/runtime changes, no database business tests run and no functional acceptance inferred from static checks or prior T229/T230. transfer_accounting_contract remains in_progress with no passing evidence. Next resolve user preference then implement/test selected contract; public transfer writer and parent R11 remain open.

## T230 | passed
Task: R11
Step: R11-M05 transfer_cost_review retained controls, ADR0093
Date: 2026-11-19
Command: pwsh -NoProfile -File rebuild/.tools/run-transfer-review-regression.ps1
Expanded command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_operations.OperationTests.test_transfer_has_equal_opposite_movements_and_a_single_inverse inventory_tests.test_operations.OperationTests.test_transfer_does_not_consume_reservations_and_inverse_protects_destination inventory_tests.test_operations.OperationTests.test_replays_changed_payloads_and_stale_transfer_are_atomic inventory_tests.test_operations.OperationTests.test_invalid_inputs_and_inactive_catalog_do_not_create_destination inventory_tests.test_operations.OperationTests.test_permissions_cover_both_branches_count_is_manager_and_replay_rechecks inventory_tests.test_operations.OperationTests.test_failed_movement_or_audit_rolls_back_both_balances_and_document inventory_tests.test_operations.OperationTests.test_concurrent_transfer_same_key_and_inverse_do_not_duplicate inventory_tests.test_tracking.TrackingTests.test_serial_transfer_preserves_one_identity_and_inverse_cannot_use_another_unit inventory_tests.test_tracking.TrackingTests.test_lot_transfer_count_and_inverse_update_identity_and_aggregate inventory_tests.test_tracking.TrackingTests.test_missing_wrong_position_and_receipt_inverse_cannot_consume_other_lot --verbosity 2 --noinput --failfast
Result: exit0,10 retained PostgreSQL cases in411.360s. Actual equal/opposite transfer and one inverse, held availability/destination protection, replay/conflict/staleness/atomicity, invalid/inactive destination no birth, BOTH-branch permissions and replay reauthorization, movement/audit injected rollback, independent concurrent same-key transfer and inverse, serial same identity/no substitute, lot identity/aggregate/inverse, missing/wrong position and inverse cannot consume other lot. Together with11 new T229 cases:21 distinct PostgreSQL cases passed. No new full-suite/provider/fiscal/public-cutover/capacity claim. Only transfer_cost_review accepted; transfer_accounting_contract remains pending before full typed atomic writer.

## T229 | passed
Task: R11
Step: R11-M05 transfer_cost_review, ADR0093
Date: 2026-11-19
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_transfer_cost --verbosity 2 --noinput --failfast
Result: exit0,11 new PostgreSQL cases in482.492s. Actual unequal source/destination averages, exact HALF_UP partial/exhaustion/known-zero value conservation, actual issue-to-empty destination and explicit empty-admission versus unknown destination; actual covered reservation, catalog-version/canonical typed stale snapshots; both-branch live permissions, revocation/company/superuser denial before stock/cost lookup; closed periods and retired epochs in both directions. Actual absent/present lot destination and serial same-identity projections have no births/writes, expired lot transfer remains allowed. Owner-only balance-version corruption restored in finally; current source fails closed. Constrained SQL role positive review/readiness needs SELECT plus AccessLock UPDATE and exact native reservation-history verifier EXECUTE, with writes denied and revoked verifier rejected. Actual old unvalued transfer remains uncosted, generic valued transfer and inverse remain fenced. Full business stock/position/value/JE/counter/audit state unchanged across reviews. No schema/grant/HTTP writer, operational source write or accounting attribution decision; all action/effect flags false. No full-suite, production concurrency/capacity, provider/fiscal or public-cutover acceptance. Retained transfer/tracking regression T230 required separately.

## T228 | passed
Task: R11
Step: R11-M05 standalone_receipt_boundary, ADR0092
Date: 2026-11-19
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_receipt_boundary inventory_tests.test_matrix.MatrixStockTests inventory_tests.test_tracking.TrackingTests.test_plain_frame_and_accessory_full_stock_lifecycle inventory_tests.test_tracking.TrackingTests.test_expiry_blocks_receipt_reserve_and_later_issue_but_allows_release inventory_tests.test_tracking.TrackingTests.test_serial_is_unique_for_all_items_and_retained_after_issue inventory_tests.test_tracking.TrackingTests.test_missing_wrong_position_and_receipt_inverse_cannot_consume_other_lot inventory_tests.test_tracking.TrackingTests.test_idempotence_changed_payload_and_revocation inventory_tests.test_tracking.TrackingTests.test_rollback_of_receipt_transfer_and_issue_includes_tracking_rows inventory_tests.test_tracking.TrackingTests.test_concurrent_last_lot_unit_and_duplicate_serial inventory_tests.test_tracking.TrackingTests.test_http_scope_trace_and_expiry_view_and_csrf inventory_tests.test_opening_posting.OpeningPostingTests.test_active_stock_raw_and_service_paths_and_setup_are_fenced inventory_tests.test_cost_book.CostBookSeedTests.test_seed_exact_source_pools_replay_and_no_stock_or_journal_effects inventory_tests.test_empty_admission.EmptyAdmissionTests.test_absent_balance_atomic_birth_shared_pool_event_and_no_quantity_or_financial_post inventory_tests.test_issue_posting.ValuedIssuePostingTests.test_actual_issue_cogs_correction_replay_and_retirement inventory_tests.test_return_posting.ValuedReturnPostingTests.test_actual_return_refund_asset_cogs_and_exact_correction_reconcile --verbosity 2 --noinput --failfast
Result: exit0,39 PostgreSQL cases in 1649.008s (10new/29retained): actual item/matrix/new-cell/lot/serial/full inverse active-coverage denial, no stock/catalog/document/audit/value/financial effects, historical exact actor/intent recovery/current scope before reverse lookup, native SQL fallback under bypass, positive constrained runtime/no header UPDATE grant, actual independent receipt/opening race and same-key inverse contention, archived retirement/new forward epoch preservation, signed matrix confirmation422 after login snapshot. Retained MatrixStock16/tracking8/changed opening+seed+empty3/actual valued issue+return2. T226/T227 failures retained, no extra accepted counts. No new migration/grant/financial/supplier source or public valued activation, not full-suite/CI/official/production-capacity evidence.

Runtime2026-11-19: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web; preserve actual127.0.0.1:8100/volume then up -d --wait --no-deps web; exec -T web pdm run verify-runtime; exec -T web pdm run python -m scripts.container_smoke. All exit0/healthy. Code-only refresh, no schema/grant/stock/financial/private-source/seed or authenticated real-data/manual/browser acceptance.

## T222 | passed
Task: R11
Step: R11-M05 standalone_issue_cost_source, ADR0091 (private acceptance; parent events/book/M05/R11 in_progress)
Date: 2026-11-19
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run migrations-check
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_issue_posting inventory_tests.test_issue_cost inventory_tests.test_reservations inventory_tests.test_book_lifecycle.CurrentBookLifecycleTests.test_additive_lifecycle_roundtrip_preserves_opening_then_daily_history_and_public_absence inventory_tests.test_cost_book.CostBookSeedTests.test_additive_migration_preserves_opening_and_no_public_epoch_tables inventory_tests.test_cost_setup.CostSetupTests.test_additive_guard_migration_and_twenty_row_redacted_read_history inventory_tests.test_empty_admission.EmptyAdmissionTests.test_source_history_blocks_lossy_downgrade_and_old_book_additive_backfill inventory_tests.test_opening_posting.OpeningPostingTests.test_additive_guards_preserve_existing_stock_setup_and_public_absence inventory_tests.test_value_events.OpeningValueEventTests.test_additive_backfill_active_retired_epochs_preserves_sources_pools_and_public_absence inventory_tests.test_reservation_coverage.ReservationCoverageTests.test_actual_hold_partial_full_release_no_quantity_value_journal_or_movement inventory_tests.test_reservation_coverage.ReservationCoverageTests.test_no_general_cost_permission_clerk_and_live_branch_before_replay inventory_tests.test_reservation_workflow.ReservationWorkflowTests.test_standalone_cancel_remaining_and_zero_held_preserve_value_and_quantity inventory_tests.test_reservation_workflow.ReservationWorkflowTests.test_cashier_confirm_cancel_binds_real_parent_and_hold_without_stock_or_cost_grants inventory_tests.test_reservation_coverage.MixedReservationDeliveryTests.test_actual_hold_delivery_saved_cost_correction_release_retirement_share_one_chain inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests.test_real_cashier_delivery_and_exact_saved_cost_correction_reconcile inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests.test_restricted_runtime_positive_post_and_correction_immutable_cost_and_no_generic_je_reverse inventory_tests.test_return_posting.ValuedReturnPostingTests.test_actual_return_refund_asset_cogs_and_exact_correction_reconcile inventory_tests.test_return_posting.ValuedReturnPostingTests.test_public_routes_old_unvalued_sources_and_generic_financial_reverse_stay_fenced finance_tests.test_journals.JournalTests.test_unbalanced_revision_then_balanced_posting_and_frozen_account_snapshot finance_tests.test_journals.JournalTests.test_reversal_in_later_period_preserves_disabled_accounts_and_original sales_tests.test_returns.SaleReturnTests.test_combined_return_and_full_correction_preserve_originals_and_match_cash sales_tests.test_returns.SaleReturnTests.test_partial_multiple_returns_lifo_and_replay_keep_prefix_totals sales_tests.test_return_approval_http.ReturnApprovalHttpTests.test_authenticated_csrf_approval_and_correction_positive_flow sales_tests.test_invoices.InvoiceCoreTests.test_activation_closed_without_writes_or_counter_consumption --verbosity 2 --noinput --failfast
Result: exit0,63 PostgreSQL tests in 1949.176s (started2026-11-18, completed2026-11-19) (18new/45retained). migrations-check separately exit0/No changes detected. Actual standalone issue/stock/source/value/pool/COGS/exact saved correction/recovery, partial/exhaustion/zero/tracking/expiry/old-unvalued/live actions/scope, native missing/forged/generic reverse denial, atomic rollback through seal/JE/counter, independent exact-once issue/correction, restricted runtime/immutable financial source, readonly retired archive without current stock/catalog/reservation SQL, safe/lossy migration, actual final physical version/inverse headroom and shared capacity passed. Actual typed HTML notice hides generic reverse; HTTP test restores explicit tenant context after response. Retained readonly11/original reservation13/migration6/neutral+order+mixed5/delivery2/return2/manual finance2/unvalued returns2/CSRF1/default fiscal denial1. T2201 overlap; failed T217/T218/T219/T221/T223 retained, not extra cases. No full-suite/CI/provider/official/production-scale acceptance.

Runtime2026-11-19 commands: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web; run --rm admin pdm run migrate-all; run --rm admin pdm run configure-runtime; up -d --wait --no-deps web (prior actual127.0.0.1:8100/volume preserved); exec -T web pdm run verify-runtime; exec -T web pdm run python -m scripts.container_smoke; metadata-only admin manage-migration shell. All exit0;1 ready tenant, inventory0024/finance0017/eight invoker helpers/no PUBLIC EXECUTE/deferred journal FK/immutable source columns/native dispatch/shared inverse capacity/public absence. No user runtime source/stock/financial/private seed or authenticated real-data/browser/manual acceptance.

## T224 | passed
Task: R11
Step: R11-M05 standalone_issue_cost_source composed final inverse boundary (ADR0091)
Date: 2026-11-19
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_issue_posting.MixedIssueDeliveryReturnTests.test_issue_delivery_return_and_all_saved_corrections_use_last_physical_slots inventory_tests.test_delivery_cost_storage inventory_tests.test_return_cost_storage --verbosity 2 --noinput --failfast
Result: exit0,12 PostgreSQL cases (1new/11retained) in 369.450s. Actual standalone hold/issue/zero-held cancellation, paid sale delivery, resalable stock/cash refund and saved corrections use eight final physical steps (including zero-held cancellation) ending2147483647, all original-cost asset/COGS values/source/movement histories reconcile then retire. Owner boundary version set only BEFORE valued coverage in disposable fixture. No mocked source/guard bypass/new runtime command. Retained full original delivery/return storage11 verify guards/runtime/safe and loss-refused downgrades against the new latest schema. Combined acceptance with T222:75 distinct PostgreSQL cases (19new/56retained), no double-count; the shared native/schema/financial code is identical across both suites; final Python identity normalization is reverified in T225. Parent events/book/M05/R11/public/fiscal/provider gates unchanged.

## T225 | passed
Task: R11
Step: R11-M05 standalone_issue_cost_source final current writer after canonical issue identity
Date: 2026-11-19
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_issue_posting --verbosity 2 --noinput --failfast
Result: exit0,19 current PostgreSQL writer/composed cases in 542.672s, all overlapping the75 distinct accepted cases from T222+T224; not19 extra cases. Normalize issue_id before inverse request fingerprint/core delegation, proving uppercase UUID submission and canonical-UUID same-key replay preserve one actual saved-cost correction. Repeat full current writer role/native/rollback/concurrency/tracking/zero/old-unvalued/SQL/archive/migration/headroom and composed eight-step boundary after this narrow Python normalization; shared native/schema/financial code unchanged from the63+12 runs. No full-suite/CI/official/capacity claim.

## T216 | passed
Task: R11
Step: R11-M05 standalone_issue_cost_review, ADR0090 (readonly only)
Date: 2026-11-18
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_issue_cost inventory_tests.test_reservations.ReservationTests.test_partial_issue_release_cancel_and_reverse_preserve_history inventory_tests.test_reservations.ReservationTests.test_permissions_rechecked_even_on_replay_and_inverse_owner_only inventory_tests.test_reservation_coverage.ReservationCoverageTests.test_actual_hold_partial_full_release_no_quantity_value_journal_or_movement inventory_tests.test_delivery_cost.DeliveryCostReviewTests.test_select_only_business_role_can_review_under_access_fence_without_mutations inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests.test_real_cashier_delivery_and_exact_saved_cost_correction_reconcile inventory_tests.test_return_posting.ValuedReturnPostingTests.test_actual_return_refund_asset_cogs_and_exact_correction_reconcile inventory_tests.test_return_cost.SaleReturnCostReviewTests.test_actual_saved_partial_full_residuals_and_arithmetic_conservation_without_writes inventory_tests.test_cost_book.CostBookSeedTests.test_seed_exact_source_pools_replay_and_no_stock_or_journal_effects --verbosity 2 --noinput --failfast
Result: exit0,19 PostgreSQL tests in 516.939s (11new/8retained). 19 PostgreSQL cases (11new/8retained). Actual current reservation/held quantity/version, active variant/unit/lot/serial/current expiry, known reconciled pool/stock/reserved/version, sealed current epoch/configured maps/open period. Exact HALF_UP partial/exhaustion/zero cost and asset/COGS projection; sales price never cost. Current company/branch/actions before reservation/catalog/confidential queries, no superuser bypass. Clerk receives only branch/reservation/quantity/version and false action/effect flags. Canonical actor/source/quantity/type/cost tampering, real release/catalog-version/current-stock drift/retirement and unknown current coverage fail. Actual old unvalued issue remains uncosted and its correction stays fenced; only remaining current held quantity has forward projection. Real owning sales OrderHold is rejected. SELECT-only business role plus AccessLock and explicit EXECUTE on native readonly history verifiers succeeds; business UPDATE denied and revoked reservation-history proof fails closed. State including stock/positions/reservations/audit/JE/lines/counters/value sources unchanged by review. Original reservation issue/correction+permissions2, covered hold1, readonly delivery1, valued delivery1, valued return1, saved return review1 and seed1 retained. Not full-suite/CI/official/provider/production-capacity acceptance. No schema/grant/HTTP/public cutover or user8100 runtime change; disposable DB only. Failed attempts retained, not added to accepted count.

## T213 | passed
Task: R11
Step: R11-M05 sale_return_cost_source + return_cost_atomic_writer private acceptance (ADR0089); parent events/book/M05/R11 remain in_progress
Date: 2026-11-18
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run migrations-check
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_return_posting sales_tests.test_returns.SaleReturnTests inventory_tests.test_return_cost_storage inventory_tests.test_delivery_cost_storage inventory_tests.test_book_lifecycle.CurrentBookLifecycleTests.test_additive_lifecycle_roundtrip_preserves_opening_then_daily_history_and_public_absence inventory_tests.test_cost_book.CostBookSeedTests.test_additive_migration_preserves_opening_and_no_public_epoch_tables inventory_tests.test_cost_setup.CostSetupTests.test_additive_guard_migration_and_twenty_row_redacted_read_history inventory_tests.test_empty_admission.EmptyAdmissionTests.test_source_history_blocks_lossy_downgrade_and_old_book_additive_backfill inventory_tests.test_opening_posting.OpeningPostingTests.test_additive_guards_preserve_existing_stock_setup_and_public_absence inventory_tests.test_value_events.OpeningValueEventTests.test_additive_backfill_active_retired_epochs_preserves_sources_pools_and_public_absence inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests.test_real_cashier_delivery_and_exact_saved_cost_correction_reconcile inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests.test_restricted_runtime_positive_post_and_correction_immutable_cost_and_no_generic_je_reverse inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests.test_partial_sources_restore_saved_zero_and_nonzero_after_average_changes inventory_tests.test_reservation_coverage.ReservationCoverageTests.test_actual_hold_partial_full_release_no_quantity_value_journal_or_movement inventory_tests.test_reservation_coverage.ReservationCoverageTests.test_restricted_runtime_positive_and_source_history_immutable_after_retirement inventory_tests.test_reservation_coverage.MixedReservationDeliveryTests inventory_tests.test_reservation_workflow.ReservationWorkflowTests.test_cashier_confirm_cancel_binds_real_parent_and_hold_without_stock_or_cost_grants inventory_tests.test_return_cost.SaleReturnCostReviewTests.test_zero_cost_is_known_and_service_has_no_fabricated_allocation inventory_tests.test_return_cost.SaleReturnCostReviewTests.test_live_scope_and_company_before_confidential_cost_queries inventory_tests.test_return_cost.SaleReturnCostReviewTests.test_actual_service_return_consumption_correction_and_review_version finance_tests.test_journals.JournalTests.test_unbalanced_revision_then_balanced_posting_and_frozen_account_snapshot finance_tests.test_journals.JournalTests.test_reversal_in_later_period_preserves_disabled_accounts_and_original sales_tests.test_return_approval_http.ReturnApprovalHttpTests.test_authenticated_csrf_approval_and_correction_positive_flow sales_tests.test_invoices.InvoiceCoreTests.test_activation_closed_without_writes_or_counter_consumption --verbosity 2 --noinput --failfast
Result:76 PostgreSQL cases passed in 2377.904s, exit0 (26new/50retained). Actual paid-cash refund/resalable stock/sales-VAT/distinct original-cost asset-COGS and exact correction, cumulative partial residual/exhaustion/LIFO/replacement, zero cost/service/free item within positive invoice, changed average/later-source consumption settlement, lot/serial/native expiry/inactive correction, current scope before recovery, typed earlier-stock review and closed-shift/retired readonly archive, local low-precision Decimal isolation, after-native-seal/second-JE numbering rollback, native missing/forged/parent/source-effect rejection even when service receipt bypassed, independent exact-once contention, limited runtime/immutable history/native generic reverse and UI denial, actual final physical version and preserved other-delivery/hold inverse slots, safe/lossy migration proof. Full original return19, storage11, six changed migration controls, delivery3, neutral/mixed3, owning order1, review3, generic journal2, authenticated CSRF return1 and default fiscal denial1 retained. T2102 overlaps, T208/T209/T211/T212 failed attempts retained; not extra cases. No full-suite/CI/official/provider/production-scale acceptance; whole zero invoice remains rejected. migrations-check separately exit0/No changes detected.

Runtime commands2026-11-18: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web; run --rm admin pdm run migrate-all; run --rm admin pdm run configure-runtime; up -d --wait --no-deps web (actual existing127.0.0.1:8100 binding preserved); exec -T web pdm run verify-runtime; exec -T web pdm run python -m scripts.container_smoke. All exit0; metadata-only admin shell verifies1 ready tenant, finance0016/inventory0023/eight invoker helpers/no PUBLIC EXECUTE/deferred parent and journal FK/three gates/unique allocations/constrained INSERT/no mutable source columns/financial-book-capacity coupling/public absence. Prior independent volume retained and healthy. No runtime private source/stock/refund/financial/seed command or authenticated real-data/manual/browser acceptance. Only existing financial notice/reverse visibility changed, covered by HTML/CSRF controls; no new public valued route.

## T212 | failed
Task: R11
Step: R11-M05 return_cost_atomic_writer expanded complete run (ADR0089)
Date: 2026-11-18
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_return_posting --verbosity 2 --noinput
Result:25 cases attempted715.740s, exit1 (24 passed). Actual core, cumulative source review/cost prefixes, selected lot+serial/native expiry, rollback after source seal/second-JE numbering failure, readonly retired archive/replay, changed-average/consumed-cost settlement, multiline/zero-cost/service, forgery/native missing effects/two-sided closure, source-once independent concurrency, live ACL, period/maps, public/generic reverse denial, safe inverse physical capacity and protected later delivery/reservation, runtime immutable history and lossy migration passed. The final TEST attempted an entirely zero-value invoice, which existing billing intentionally rejects before this writer. Replace the fixture with a free stock line plus a paid service in a positive invoice; do NOT weaken zero-invoice policy. Stronger eligible old-unvalued-source probe and local financial Decimal context isolation/test added for final T213. This run remains failed and is not milestone acceptance. No user-runtime deployment/operational source command.

## T211 | failed
Task: R11
Step: R11-M05 return_cost_atomic_writer expanded actual integration (ADR0089)
Date: 2026-11-18
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_return_posting --verbosity 2 --noinput --failfast
Result:24 selected/8 attempted224.224s, exit1 (7 passed before the failure). Actual lot+serial/expired-lot denial/inactive correction, full refund+COGS/correction, typed cumulative review, partial source exhaustion/LIFO, after-native-seal and second-JE counter rollback, retired readonly SQL archive/historical replay and changed-average saved restoration passed. Closed-period test passed its denial, then TEST called unsupported change_account action deactivate; existing service correctly accepts disable, not deactivate. Correct the fixture action only, keep production account policy unchanged, and retain this failed attempt. Added a separate real later-delivery cost-consumption/settlement probe and company-claim forgery before final expanded run. No user-runtime deployment/source command; no milestone acceptance from this failed run.

## T210 | passed
Task: R11
Step: R11-M05 return_cost_atomic_writer initial actual core (ADR0089); expanded acceptance pending
Date: 2026-11-18
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_return_posting --verbosity 2 --noinput --failfast
Result:2 actual PostgreSQL cases passed49.395s, exit0. Actual refund/resalable stock/original8.52 asset-COGS restoration and distinct sales-VAT refund JE, sealed saved source/pool/native receipt, exact correction and historical replay reconcile. Three real partial returns allocate original0.02 as0.01/0.00/0.01, exhaust source, deny extra/nonlatest correction, then LIFO correction/replacement preserve residual. Zero-cost partial source has no fake COGS JE. Only initial core proof; live ACL/runtime/SQL/rollback/concurrency/archive/capacity/migrations and affected regressions still required before milestone closure. T208/T209 failures retained. No user-runtime deployment/operational source command.

## T209 | failed
Task: R11
Step: R11-M05 return_cost_atomic_writer first actual posting receipt (ADR0089)
Date: 2026-11-18
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_return_posting --verbosity 2 --noinput --failfast
Result:2 selected/1 attempted24.082s, exit1. Actual private return reached native sealed source/receipt validation, but returned SaleReturn retained the reverse relation's pre-seal CostValueEvent object in its in-memory cache (sealed=False); test correctly rejected stale returned state before checking correction. Refresh the actual returned document after native receipt validation, preserving all SQL seals/guards. This is not full writer acceptance; rerun actual return/correction and cumulative residuals. T208 remains failed. No user-runtime migration/source command.

## T208 | failed
Task: R11
Step: R11-M05 return_cost_atomic_writer initial native integration (ADR0089)
Date: 2026-11-18
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_return_posting --verbosity 2 --noinput --failfast
Result:2 selected/1 attempted23.836s, exit1. Additive finance0016/inventory0023 installed on fresh disposable schemas, but original opening seal failed because a local PL/pgSQL record named old shadowed trigger OLD in the new return gate. No actual valued return accepted. Renamed the local allocation record (and separated historical SQL alias from its record variable); retain this failure and rerun actual full return/correction/prefix probes. migrations-check separately exit0/No changes detected. No user-runtime migration or operational command.

## T207 | passed
Task: R11
Step: R11-M05 sale_return_cost_source/return_cost_storage only (ADR0088); parent source/events/book/M05/R11 remain in_progress
Date: 2026-11-18
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run migrations-check
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_return_cost_storage inventory_tests.test_delivery_cost_storage inventory_tests.test_book_lifecycle.CurrentBookLifecycleTests.test_additive_lifecycle_roundtrip_preserves_opening_then_daily_history_and_public_absence inventory_tests.test_cost_book.CostBookSeedTests.test_additive_migration_preserves_opening_and_no_public_epoch_tables inventory_tests.test_cost_setup.CostSetupTests.test_additive_guard_migration_and_twenty_row_redacted_read_history inventory_tests.test_empty_admission.EmptyAdmissionTests.test_source_history_blocks_lossy_downgrade_and_old_book_additive_backfill inventory_tests.test_opening_posting.OpeningPostingTests.test_additive_guards_preserve_existing_stock_setup_and_public_absence inventory_tests.test_value_events.OpeningValueEventTests.test_additive_backfill_active_retired_epochs_preserves_sources_pools_and_public_absence inventory_tests.test_return_cost.SaleReturnCostReviewTests.test_actual_saved_partial_full_residuals_and_arithmetic_conservation_without_writes inventory_tests.test_return_cost.SaleReturnCostReviewTests.test_accountant_readonly_sql_role_denied_current_stock_catalog_and_writes inventory_tests.test_return_cost.SaleReturnCostReviewTests.test_actual_service_return_consumption_correction_and_review_version sales_tests.test_returns.SaleReturnTests.test_partial_multiple_returns_lifo_and_replay_keep_prefix_totals sales_tests.test_returns.SaleReturnTests.test_restricted_runtime_and_additive_migration_preserve_history inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests.test_partial_sources_restore_saved_zero_and_nonzero_after_average_changes inventory_tests.test_reservation_workflow.ReservationWorkflowTests.test_cashier_confirm_cancel_binds_real_parent_and_hold_without_stock_or_cost_grants sales_tests.test_invoices.InvoiceCoreTests.test_activation_closed_without_writes_or_counter_consumption --verbosity 2 --noinput --failfast
Result:25 PostgreSQL cases passed787.086s, exit0 (6new/19retained). Safe additive old actual return/refund/stock/opening roundtrip, public absence/typed FK/unique/bounds storage; forged zero/nonzero return event/value line/allocation, mixed source/snapshot relabel denial; runtime SELECT-only/new-column UPDATE denial/no DML/TRUNCATE and native rejection after deliberate accidental INSERT grant; positive existing limited-role delivery correction. Owner-only allocation/event/line corruption fixtures prove refusal before any gate/column removal and restore exact data/guards; NOT valid valued return or cumulative source-consumption evidence. All changed migration restores (old delivery storage5 plus lifecycle/seed/setup/empty/opening/value-event6), readonly return review3, original stock returns2, saved-cost delivery1, owning cashier order1 and default fiscal denial1 passed. No full-suite/production-scale/official/provider/actual valued-return-posting claim. migrations-check exit0/No changes detected. Native new return writer remains unconditionally gated.

Runtime commands2026-11-18: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web; run --rm admin pdm run migrate-all; run --rm admin pdm run configure-runtime; up -d --wait --no-deps web (actual existing127.0.0.1:8100 binding preserved); exec -T web pdm run verify-runtime; exec -T web pdm run python -m scripts.container_smoke. All exit0. Metadata-only admin shell:1 ready tenant, inventory0022/invoker gate/runtime EXECUTE/no PUBLIC EXECUTE/three gates/six deferred FKs/allocation check/SELECT-only ACL/immutable source columns/no public helper. Existing independent volume retained. No runtime operational source/stock/financial/seed command, authenticated real-data/browser acceptance or new HTTP route.

Repository checks2026-11-18: `pwsh -NoProfile -File scripts/check-rebuild.ps1`, `pwsh -NoProfile -File scripts/check-discovery.ps1`, `git diff --check`, `git diff --cached --check` and final `python rebuild/.tools/check_staged_audit.py` exit0; final21-file scope/ignored-artifact/local-secret scan passed. Initial staged audit exited1 because an attempted depth-limit change to scripts/check-rebuild.ps1 was outside the established application/docs scope. That tool change was fully reverted; return storage/writer milestones now use the existing flat registry level, eliminating JSON clone depth warnings with the original checker. No audit allowlist broadened. Discovery781 tracked legacy files/10 linked specifications/6 boundary checks is static only. No legacy/dependency/remote edits or deletions/cleanup/inventory refresh. Owned disposable PostgreSQL stopped after test completion and exact ID+label verification; independent runtime healthy127.0.0.1:8100. Local commit only, no push.

## T206 | passed
Task: R11
Step: R11-M05 sale_return_cost_review readonly acceptance (ADR0087); parent events/book/M05/R11 remain in_progress
Date: 2026-11-18
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_return_cost inventory_tests.test_costing sales_tests.test_returns.SaleReturnTests.test_partial_multiple_returns_lifo_and_replay_keep_prefix_totals sales_tests.test_returns.SaleReturnTests.test_concurrent_same_key_returns_one_result_and_review_reads_actual_prior sales_tests.test_returns.SaleReturnTests.test_restricted_runtime_and_additive_migration_preserve_history inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests.test_real_cashier_delivery_and_exact_saved_cost_correction_reconcile inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests.test_partial_sources_restore_saved_zero_and_nonzero_after_average_changes inventory_tests.test_reservation_workflow.ReservationWorkflowTests.test_cashier_confirm_cancel_binds_real_parent_and_hold_without_stock_or_cost_grants sales_tests.test_return_review_http.ReturnReviewHttpTests.test_cashier_permission_withdrawal_superuser_and_unknown_tenant_scope sales_tests.test_invoices.InvoiceCoreTests.test_activation_closed_without_writes_or_counter_consumption --verbosity 2 --noinput --failfast
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run migrations-check
Result:29 relevant cases passed556.148s, exit0:19 PostgreSQL (11new/8retained) and10 retained pure arithmetic. Actual saved source partial/full/zero/per-line residual; corrected later source changes average but original return cost stays exact; actual tracked position after variant deactivation; native immutable allocation and native COGS-helper permission failure; accountant SQL readonly/current stock+catalog/business-write denial; business cost redaction/current scope/tenant/superuser; actor/source-cost/selection/correction stale rejection; real service returns/correction/exhaustion/sequence; actual unvalued stock return/delivery denial. Retained original cumulative returns/LIFO/replay, independent same-key actual prior review, constrained runtime/additive return history, valued delivery/correction/changed average, owning cashier order, HTTP scope and default fiscal activation denial; pure prefix/conservation controls. T205 initial failed fixture retained; its two passed cases overlap, not31 total. No full-suite/provider/production-size or persisted cumulative valued-stock-return claim. Active stock-return history without typed restored-cost source fails closed; actual writer/corrections/consumption remain next. migrations-check exit0/No changes detected.

Runtime commands2026-11-18: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web; up -d --wait --no-deps web (actual existing127.0.0.1:8100 binding/OSM_REBUILD_WEB_PORT restored); exec -T web pdm run verify-runtime; exec -T web pdm run python -m scripts.container_smoke. All exit0; prior independent volume retained and healthy. No migration/grant/new HTTP route/private source/stock/financial/seed command on runtime; no authenticated real-data/browser/official compliance claim.

Repository checks2026-11-18: `pwsh -NoProfile -File scripts/check-rebuild.ps1`, `pwsh -NoProfile -File scripts/check-discovery.ps1`, `git diff --check`, `git diff --cached --check` and `python rebuild/.tools/check_staged_audit.py` all exit0.12 staged files pass scope/ignored-artifact/local-secret scan. Discovery781 tracked legacy files/10 linked specifications/6 boundary checks is static only. No legacy edits/deletions or dependency/remote changes; no cleanup/inventory refresh. Owned disposable PostgreSQL stopped after test completion and exact ID+label verification; independent runtime healthy127.0.0.1:8100. Local commit only, no push.

## T205 | failed
Task: R11
Step: R11-M05 sale_return_cost_review initial actual-source probes (ADR0087)
Date: 2026-11-18
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_return_cost --verbosity 2 --noinput --failfast
Result:10 selected/3 attempted83.859s, exit1. Accountant positive readonly SQL-role/current-stock denial and actual old-unvalued return denial passed. Partial-return fixture then requested a new three-unit order while the inherited original invoice already held one of three units; original inventory availability guard correctly rejected. Fixed TEST stock setup for the existing hold, including analogous multiline/two-unit fixtures; no production guard changed. Added an actual changed-average source and expanded negative SQL/snapshot probes for final T206. This attempt remains failed, not acceptance. No runtime source or seed command.

## T204 | passed
Task: R11
Step: R11-M05 reservation_workflow_coverage (ADR0086); parent events/book/M05/R11 remain in_progress
Date: 2026-11-18
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_reservation_workflow.ReservationWorkflowTests.test_tracked_order_cancel_preserves_selected_identity_when_variant_inactive --verbosity 2 --noinput --failfast
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run migrations-check
Result:1 PostgreSQL cases passed25.846s, exit0. Additional distinct actual owning tracked contact-lens order: explicit selected lot/position, known opening source, real confirmation, later inactive variant and real cancellation preserve selected physical identity, on_hand/value/no movement/JE/counter, saved source reconciliation. This is1 additional case to T20364:65 distinct total (19new/46retained), not68 including overlapping T202. Final model migration check reports No changes detected.

Runtime after T203/T204: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web; run --rm admin pdm run migrate-all; run --rm admin pdm run configure-runtime; up -d --wait --no-deps web (existing OSM_REBUILD_WEB_PORT preserved from actual127.0.0.1:8100 binding); exec -T web pdm run verify-runtime; exec -T web pdm run python -m scripts.container_smoke. All exit0. Metadata-only admin shell checks inventory0021/six SECURITY INVOKER helpers/runtime EXECUTE/no PUBLIC EXECUTE/two deferred owner FKs/paired owner and unique constraints/two deferred completion/four permanent history triggers/immutable owner columns/no public helpers for1 ready tenant. Existing independent volume/binding retained, healthy. No user-runtime source/order/reservation/stock/financial posting/seed or authenticated real-data acceptance. Backend-only change; no new UI/browser test claim.

Repository checks2026-11-18: `pwsh -NoProfile -File scripts/check-rebuild.ps1`, `pwsh -NoProfile -File scripts/check-discovery.ps1`, `git -c core.safecrlf=false diff --check` and `python rebuild/.tools/check_staged_audit.py` all exit0; staged scope/ignored artifacts/local-secret scan passed26 files. Discovery confirms781 classified tracked legacy files/10 source-linked specifications/6 boundary checks, static only. No legacy file/deletion/dependency/remote change, inventory refresh or cleanup claimed. Owned disposable PostgreSQL stopped only after full test completion and exact ID+label verification; independent runtime remains healthy127.0.0.1:8100. Local commit only; no push.

## T203 | passed
Task: R11
Step: R11-M05 reservation_workflow_coverage (ADR0086); parent events/book/M05/R11 remain in_progress
Date: 2026-11-18
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_reservation_workflow sales_tests.test_orders.CashOrderTests inventory_tests.test_reservation_coverage.ReservationCoverageTests.test_actual_hold_partial_full_release_no_quantity_value_journal_or_movement inventory_tests.test_reservation_coverage.ReservationCoverageTests.test_restricted_runtime_positive_and_source_history_immutable_after_retirement inventory_tests.test_reservation_coverage.ReservationCoverageTests.test_archive_under_sql_role_denied_current_stock_catalog_and_constant_queries inventory_tests.test_reservation_coverage.ReservationCoverageTests.test_no_inverse_headroom_fails_without_writes inventory_tests.test_reservation_coverage.ReservationCoverageTests.test_tracked_hold_release_inactive_identity_still_releases inventory_tests.test_reservation_coverage.MixedReservationDeliveryTests inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests.test_real_cashier_delivery_and_exact_saved_cost_correction_reconcile inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests.test_restricted_runtime_positive_post_and_correction_immutable_cost_and_no_generic_je_reverse inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests.test_live_branch_scope_before_replay_and_superuser_or_other_company_is_not_authority inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests.test_partial_sources_restore_saved_zero_and_nonzero_after_average_changes inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests.test_accountant_archive_under_readonly_sql_role_without_current_stock_or_catalog inventory_tests.test_book_lifecycle.CurrentBookLifecycleTests.test_admit_after_actual_issue_then_correct_and_retire_original_sources_once inventory_tests.test_book_lifecycle.CurrentBookLifecycleTests.test_current_version_retirement_refuses_lossy_downgrade inventory_tests.test_book_lifecycle.CurrentBookLifecycleTests.test_additive_lifecycle_roundtrip_preserves_opening_then_daily_history_and_public_absence inventory_tests.test_delivery_cost_storage.DeliveryCostStorageTests inventory_tests.test_cost_book.CostBookSeedTests.test_additive_migration_preserves_opening_and_no_public_epoch_tables inventory_tests.test_cost_setup.CostSetupTests.test_additive_guard_migration_and_twenty_row_redacted_read_history inventory_tests.test_empty_admission.EmptyAdmissionTests.test_source_history_blocks_lossy_downgrade_and_old_book_additive_backfill inventory_tests.test_opening_posting.OpeningPostingTests.test_additive_guards_preserve_existing_stock_setup_and_public_absence inventory_tests.test_value_events.OpeningValueEventTests.test_additive_backfill_active_retired_epochs_preserves_sources_pools_and_public_absence inventory_tests.test_reservations.ReservationTests.test_partial_issue_release_cancel_and_reverse_preserve_history inventory_tests.test_reservations.ReservationTests.test_replays_and_changed_payloads_and_stale_versions sales_tests.test_invoices.InvoiceCoreTests.test_activation_closed_without_writes_or_counter_consumption --verbosity 2 --noinput --failfast
Result:64 PostgreSQL cases passed1795.888s, exit0. Final PostgreSQL selection64 passed (18new/46retained): private remaining and zero-held cancel; actual cashier-owned confirm/cancel without broad stock/cost/ledger grants; multiline shared pool/current revision/service-only; actor/scope/tenant/replay/quote/shift/stock/version failures; missing/forged owner or child/native no-invoice bypass; rollback after actual source/parent seal; independent contention; integer headroom/retirement; permanent owner event/hold/revision/both-quote history; positive constrained SQL runtime and archive with current stock/catalog SELECT denied. Retained full CashOrderTests19, neutral5/mixed1, delivery5, lifecycle3, storage5, affected migration5, original reservations2 and fiscal-activation denial1. Safe/additive and refused-lossy migrations preserve actual sources/protections. Separate T204 adds1 tracked owning case; T2023 overlap, T201 failure retained. No full-suite/CI/provider/official/production-size acceptance.

## T202 | passed
Task: R11
Step: R11-M05 reservation_workflow_coverage initial actual business/cancel probes (ADR0086); final regression still pending
Date: 2026-11-18
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_reservation_workflow.ReservationWorkflowTests --verbosity 2 --noinput --failfast
Result:3 PostgreSQL cases passed71.001s, exit0. Actual cashier confirm/cancel binds real owner OrderEvent/OrderHold and stock/cost source without general stock/cost grants; two same-variant rows complete one current pool chain; standalone remaining and zero-held cancellation preserve on_hand/value/no movement/JE/counter and reconcile saved sources. Not full milestone/public/fiscal acceptance; expanded failure/runtime/ACL/concurrency/archive and affected prior regressions remain T203. migrations-check also exited0/no changes detected.

## T201 | failed
Task: R11
Step: R11-M05 reservation_workflow_coverage first actual smoke (ADR0086)
Date: 2026-11-18
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_reservation_workflow.ReservationWorkflowTests --verbosity 2 --noinput --failfast
Result:3 selected/2 attempted80.691s, exit1 (first actual cashier-owned confirmation/cancellation passed; multi-line fixture errored, final standalone case not reached). Test supplied an incomplete tax-quote input row and omitted linked customer; existing input validator correctly rejected. Fixed TEST data with customer_id and full price_basis/unit_amount/discount fields, preserving production validation. T202 is separate passing evidence; this attempt remains failed. No user-runtime data/source command or migration.

## T200 | passed
Task: R11
Step: R11-M05 reservation_coverage_source final source-audit index refinement (ADR0085)
Date: 2026-11-18
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_book_lifecycle.CurrentBookLifecycleTests.test_additive_lifecycle_roundtrip_preserves_opening_then_daily_history_and_public_absence inventory_tests.test_reservation_coverage.ReservationCoverageTests.test_restricted_runtime_positive_and_source_history_immutable_after_retirement --verbosity 2 --noinput --failfast
Result:2 overlapping PostgreSQL cases passed58.755s, exit0 on final code. Adds only native composite audit lookup index(target_id,action,actor_id) and its safe uninstall to T199 source logic; no functional source behavior changed. Fresh migration/index creation, safe schema/guard reverse-and-reapply preserving actual opening/daily history, positive limited SQL-role hold/release/retirement and permanent source/late-movement denial rerun. Not62 distinct tests; both overlap T19960. Runtime metadata separately asserts both audit and pending-source indexes valid/ready. No load benchmark or production-scale claim.

## T199 | passed
Task: R11
Step: R11-M05 reservation_coverage_source private kernel acceptance (ADR0085); parent events/book/M05/R11 remain in_progress
Date: 2026-11-18
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_reservation_coverage inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests inventory_tests.test_book_lifecycle.CurrentBookLifecycleTests.test_admit_after_actual_issue_then_correct_and_retire_original_sources_once inventory_tests.test_book_lifecycle.CurrentBookLifecycleTests.test_current_version_retirement_refuses_lossy_downgrade inventory_tests.test_book_lifecycle.CurrentBookLifecycleTests.test_restricted_runtime_current_admission_retirement_and_direct_pool_edit_denied inventory_tests.test_book_lifecycle.CurrentBookLifecycleTests.test_native_current_book_rejects_physical_version_and_value_chain_drift inventory_tests.test_book_lifecycle.CurrentBookLifecycleTests.test_physical_version_last_reversible_pair_and_retirement_without_physical_increment inventory_tests.test_book_lifecycle.CurrentBookLifecycleTests.test_tracked_position_and_reservation_last_reversible_pair_then_retirement inventory_tests.test_book_lifecycle.CurrentBookLifecycleTests.test_additive_lifecycle_roundtrip_preserves_opening_then_daily_history_and_public_absence inventory_tests.test_book_lifecycle.CurrentBookLifecycleTests.test_independent_competing_retirements_consume_initial_sources_once inventory_tests.test_delivery_cost_storage.DeliveryCostStorageTests inventory_tests.test_cost_book.CostBookSeedTests.test_additive_migration_preserves_opening_and_no_public_epoch_tables inventory_tests.test_cost_setup.CostSetupTests.test_additive_guard_migration_and_twenty_row_redacted_read_history inventory_tests.test_empty_admission.EmptyAdmissionTests.test_source_history_blocks_lossy_downgrade_and_old_book_additive_backfill inventory_tests.test_opening_posting.OpeningPostingTests.test_additive_guards_preserve_existing_stock_setup_and_public_absence inventory_tests.test_value_events.OpeningValueEventTests.test_additive_backfill_active_retired_epochs_preserves_sources_pools_and_public_absence inventory_tests.test_value_events.OpeningValueEventTests.test_restricted_runtime_seed_and_correction_but_no_direct_transitions inventory_tests.test_empty_admission.EmptyAdmissionTests.test_restricted_runtime_admit_retire_and_forbidden_direct_source_edit inventory_tests.test_reservations.ReservationTests.test_partial_issue_release_cancel_and_reverse_preserve_history inventory_tests.test_reservations.ReservationTests.test_replays_and_changed_payloads_and_stale_versions sales_tests.test_invoices.InvoiceCoreTests.test_activation_closed_without_writes_or_counter_consumption sales_tests.test_payments.CashPaymentTests.test_partial_full_collection_posting_and_no_fiscal_stock_side_effect sales_tests.test_returns.SaleReturnTests.test_combined_return_and_full_correction_preserve_originals_and_match_cash finance_tests.test_journals.JournalTests.test_unbalanced_revision_then_balanced_posting_and_frozen_account_snapshot --verbosity 2 --noinput --failfast
Result:60 distinct PostgreSQL cases passed1652.892s, exit0 (17new/43retained), native Linux/PDM/isolated disposable test_optics_rebuild_portable_linux. Actual neutral hold/partial/full release, known-zero/no value delta/JE/counter/movement, release of pre-opening expired holds without retro-costing, current tenant/role/branch/replay/stale denial, clerk with no cost.read, missing coverage/availability/invalid quantities/identity/inactive inputs, native coherent forged plan and duplicate physical mutation rejection, missing actual event/line/audit/tracked step and after-seal rollback/retry, same/different-key independent contention, inverse physical version headroom, restricted runtime, permanent source immutability and no late movement after retirement, archived history under SQL denied current stock/catalog with constant query count. Mixed ACTUAL hold→delivery/COGS→saved-cost correction→release→opening retirement shares one pool chain0→6, preserves original initial source links and actual stock/GL history. Only this mixed case uses the existing fixture isolation of the closed fiscal readiness predicate; it persists real local invoice/payment/reservation/delivery/GL facts, never official fiscal activation. Other new hold cases use actual opening/stock services without fiscal posting mocks.

Retained all17 valued-delivery cases,8 lifecycle controls,5 storage/denial cases, all5 changed old migration probes, old restricted root/empty sources, original unvalued issue/release/cancel/reverse/replay, cash payment/return, manual JE and default fiscal-denial controls. Changed migration tests restore0020. T1971 and T19815 overlap, not extra cases; T2002 overlap on final index refinement, not extra cases. No SQLite/full-suite/CI/full I01-I20/browser/provider/device/production-load/authenticated real-data claim. Negative injection proves denial/rollback only. Public valued routes, owning sales-order/cancel integration and fiscal/provider gates remain closed; no new role template or HTTP writer.

Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run migrations-check
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run migrate-all
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run configure-runtime
Command: preserve existing process OSM_REBUILD_WEB_PORT from actual binding; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web; restore previous process value in finally
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Command: Get-Content -Raw rebuild/.tools/reservation_metadata.py | docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm -T admin pdm run manage-migration shell
All exit0. No model drift; inventory0020 installed, runtime grants refreshed, previous volume/127.0.0.1:8100 preserved and healthy. Metadata ONLY verifies1 ready tenant/six invoker helpers/runtime EXECUTE/no PUBLIC EXECUTE, two valid/ready indexes, two initially deferred source FKs, two enabled permanent history/movement triggers, immutable new columns and absent public helpers. No private source/stock/financial command, seed or authenticated user workflow on runtime. Technical500/2000/80000 bounds remain staged; source lookup indexing is not scale acceptance. No dependency/lock/legacy files/remotes/push changed.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
All exit0 on2026-11-18. Discovery781 classified legacy files/10 source-linked acceptance specs/6 boundaries, static only. Owned disposable QA PostgreSQL label verified and stopped after test DB destruction; ERP web/DB and unrelated containers retained. No legacy file/deletion/inventory refresh.

Command: python rebuild/.tools/check_staged_audit.py
Command: git diff --cached --check
Both exit0; explicit25-file scope/ignored-artifact/local-secret audit passed. Local commit only, no push or remote change.

## T198 | passed
Task: R11
Step: R11-M05 reservation_coverage_source initial full source probe (ADR0085), milestone still in_progress pending final retained/composed regression
Date: 2026-11-18
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_reservation_coverage.ReservationCoverageTests --verbosity 2 --noinput --failfast
Result:15 PostgreSQL cases passed380.671s, exit0; native Linux/PDM, isolated disposable test_optics_rebuild_portable_linux. Actual hold/partial/full release, zero value delta/no movement/JE/counter, known-zero, missing event/line/audit/tracked step and after-seal rollback/retry, independent same/different-key hold/release contention, actor/tenant/live branch/replay failure, clerk without cost.read, source-once/current reserved/physical/pool versions, native forged values/actor/version/after-state and duplicate mutation rejection, generic routes still frozen, restricted runtime and source history immutability after retirement, inverse version headroom, inactive tracking release, readonly archive denied current stock/catalog and constant queries. T197 overlaps one case, not16 distinct. This run predates final snapshot-presence invariant/guard ordering, permanent late-movement denial, explicit release replay refinement and expired-before-opening/mixed real delivery cases; those require separate final T199. No final milestone or public/fiscal/provider/capacity acceptance from this initial run.

## T197 | passed
Task: R11
Step: R11-M05 reservation_coverage_source first actual source smoke (ADR0085)
Date: 2026-11-18
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_reservation_coverage.ReservationCoverageTests.test_actual_hold_partial_full_release_no_quantity_value_journal_or_movement --verbosity 2 --noinput --failfast
Result:1 PostgreSQL case passed26.165s, exit0. Real typed planned FK/source, actual reservation/event, balance and current shared pool versions/reserved state, partial/full release, archived source/pool/ledger reconciliation and unchanged stock quantity/value/JE/counter/movement verified. No positive public-route/provider acceptance. Final full regression still required. migrations-check on the QA image also exited0/no changes detected, repeated after the final schema invariant changed with the same outcome.

## T196 | passed
Task: R11
Step: R11-M05 operating_book_lifecycle staged private acceptance (ADR0084); parent events/book/M05/R11 remain in_progress
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_book_lifecycle.CurrentBookLifecycleTests inventory_tests.test_delivery_cost_storage.DeliveryCostStorageTests inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests.test_real_valued_history_blocks_lossy_downgrade_and_late_sql_changes inventory_tests.test_cost_book.CostBookSeedTests.test_additive_migration_preserves_opening_and_no_public_epoch_tables inventory_tests.test_cost_setup.CostSetupTests.test_additive_guard_migration_and_twenty_row_redacted_read_history inventory_tests.test_empty_admission.EmptyAdmissionTests.test_source_history_blocks_lossy_downgrade_and_old_book_additive_backfill inventory_tests.test_opening_posting.OpeningPostingTests.test_additive_guards_preserve_existing_stock_setup_and_public_absence inventory_tests.test_value_events.OpeningValueEventTests.test_additive_backfill_active_retired_epochs_preserves_sources_pools_and_public_absence inventory_tests.test_value_events.OpeningValueEventTests.test_restricted_runtime_seed_and_correction_but_no_direct_transitions inventory_tests.test_value_events.OpeningValueEventTests.test_source_events_retirement_versions_and_reconciliation_without_reposting inventory_tests.test_value_events.OpeningValueEventTests.test_independent_same_key_and_competing_corrections_consume_source_once inventory_tests.test_empty_admission.EmptyAdmissionTests.test_absent_balance_atomic_birth_shared_pool_event_and_no_quantity_or_financial_post finance_tests.test_journals.JournalTests.test_unbalanced_revision_then_balanced_posting_and_frozen_account_snapshot finance_tests.test_journals.JournalTests.test_reversal_in_later_period_preserves_disabled_accounts_and_original sales_tests.test_payments.CashPaymentTests.test_partial_full_collection_posting_and_no_fiscal_stock_side_effect sales_tests.test_returns.SaleReturnTests.test_combined_return_and_full_correction_preserve_originals_and_match_cash sales_tests.test_deliveries.SaleDeliveryTests.test_delivery_and_full_correction_preserve_stock_source_and_financial_history sales_tests.test_invoices.InvoiceCoreTests.test_activation_closed_without_writes_or_counter_consumption inventory_tests.test_empty_admission.EmptyAdmissionTests.test_faults_rollback_source_birth_pool_event_audit_and_retry inventory_tests.test_empty_admission.EmptyAdmissionTests.test_sql_orphan_birth_positive_insert_and_mismatched_source_pool_denied inventory_tests.test_empty_admission.EmptyAdmissionTests.test_restricted_runtime_admit_retire_and_forbidden_direct_source_edit --verbosity 2 --noinput --failfast
Result:39 distinct PostgreSQL cases passed973.745s, exit0 (15new/24retained), native Linux/PDM against isolated disposable test_optics_rebuild_portable_linux. All15 lifecycle cases: actual issue/empty admission/full saved-cost correction/current-version retirement consumes original initial lines, unchanged physical facts and net source JEs, zero/no fake JE, current actor/tenant/intent/replay denial, outstanding/fake closing source rejection, native corrupted chain/physical-version denial, after-seal complete rollback/retry, competing independent connections, restricted runtime and direct pool-edit denial, integer capacity boundaries, last reversible balance/position/reservation versions and whole-issue rejection without inverse headroom, opening-only guard round trip followed by actual daily sources, refusal BEFORE guard changes with protected history. All affected earlier migration restores, privileged corruption refusal/allocation immutability, opening/seed/empty sources/rollback/runtime/concurrency, manual journals, cash collection, unvalued delivery/return full corrections and default fiscal denial passed. Existing immutable daily allocations/JEs stay preserved; no stock movement or second retirement JE.

T194's8 are overlapping, not47 distinct; T195 remains failed (19 successful controls before its failure are not added to39). Forward native source logic was unchanged after those17 delivery controls passed; only uninstall refusal and its round-trip fixture were corrected, so final selection reruns affected migration controls plus all15 lifecycle and previously unreached regressions rather than repeating every successful control. This is not full-suite/CI/I01-I20/browser/production-scale/provider acceptance. Invoice fixtures isolate ONLY closed fiscal readiness; actual local business/GL/reservation/delivery persists on PostgreSQL. Privileged corruption probes are negative and rolled back, not positive runtime authority.

Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run migrations-check
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run migrate-all
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run configure-runtime
Command: preserve actual existing OSM_REBUILD_WEB_PORT binding in process environment; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web; restore previous process value in finally
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Command: Get-Content -Raw rebuild/.tools/lifecycle_metadata.py | docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm -T admin pdm run manage-migration shell
All exit0. No model changes detected; inventory0019 migrated, runtime grants refreshed, existing volume/127.0.0.1:8100 preserved, web healthy. Metadata-only assertions verify1 ready tenant, installed0019, three SECURITY INVOKER helpers/runtime EXECUTE/no PUBLIC EXECUTE, unchanged guarded allocation INSERT/no UPDATE/DELETE and no public helpers. No private source/stock/financial command, user-data seed, new role-template/HTTP writer, legacy DB or push. General public valued routes and fiscal/provider gates remain closed. Technical500-pool/2000-event/80000-line bounds and inverse/coverage/retirement headroom are fail-closed private-stage limits; production history capacity/load remains a composed cutover requirement.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
All exit0 on2026-11-17. Discovery781 classified legacy files/10 source-linked acceptance specs/6 boundaries; static checks only. Owned disposable QA PostgreSQL container label verified and stopped after test DB destruction; running ERP web/DB and all unrelated containers retained. No legacy files/deletions or inventory refresh.

Command: python rebuild/.tools/check_staged_audit.py
Command: git diff --cached --check
Both exit0; explicit20-file scope/ignored-artifact/local-secret audit passed. No push or remote change.

## T195 | failed
Task: R11
Step: R11-M05 operating_book_lifecycle retained-source/migration regression (ADR0084)
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests inventory_tests.test_delivery_cost_storage.DeliveryCostStorageTests inventory_tests.test_book_lifecycle.CurrentBookLifecycleTests inventory_tests.test_cost_book.CostBookSeedTests.test_additive_migration_preserves_opening_and_no_public_epoch_tables inventory_tests.test_cost_setup.CostSetupTests.test_additive_guard_migration_and_twenty_row_redacted_read_history inventory_tests.test_empty_admission.EmptyAdmissionTests.test_source_history_blocks_lossy_downgrade_and_old_book_additive_backfill inventory_tests.test_opening_posting.OpeningPostingTests.test_additive_guards_preserve_existing_stock_setup_and_public_absence inventory_tests.test_value_events.OpeningValueEventTests.test_additive_backfill_active_retired_epochs_preserves_sources_pools_and_public_absence inventory_tests.test_value_events.OpeningValueEventTests.test_restricted_runtime_seed_and_correction_but_no_direct_transitions inventory_tests.test_value_events.OpeningValueEventTests.test_source_events_retirement_versions_and_reconciliation_without_reposting inventory_tests.test_value_events.OpeningValueEventTests.test_independent_same_key_and_competing_corrections_consume_source_once inventory_tests.test_empty_admission.EmptyAdmissionTests.test_absent_balance_atomic_birth_shared_pool_event_and_no_quantity_or_financial_post finance_tests.test_journals.JournalTests.test_unbalanced_revision_then_balanced_posting_and_frozen_account_snapshot finance_tests.test_journals.JournalTests.test_reversal_in_later_period_preserves_disabled_accounts_and_original sales_tests.test_payments.CashPaymentTests.test_partial_full_collection_posting_and_no_fiscal_stock_side_effect sales_tests.test_returns.SaleReturnTests.test_combined_return_and_full_correction_preserve_originals_and_match_cash sales_tests.test_deliveries.SaleDeliveryTests.test_delivery_and_full_correction_preserve_stock_source_and_financial_history sales_tests.test_invoices.InvoiceCoreTests.test_activation_closed_without_writes_or_counter_consumption inventory_tests.test_empty_admission.EmptyAdmissionTests.test_faults_rollback_source_birth_pool_event_audit_and_retry inventory_tests.test_empty_admission.EmptyAdmissionTests.test_sql_orphan_birth_positive_insert_and_mismatched_source_pool_denied inventory_tests.test_empty_admission.EmptyAdmissionTests.test_restricted_runtime_admit_retire_and_forbidden_direct_source_edit --verbosity 2 --noinput --failfast
Result:55 cases selected,20 executed596.661s,19 passed/1 failed, exit1/failfast. All17 actual valued-delivery cases and first2 storage controls passed; not a passing55-case suite or milestone evidence. Privileged injected-allocation downgrade correctly refused at0018 but0019 had already been unapplied, so latest-migration-preserved assertion failed. Strengthened0019 uninstall to refuse BEFORE changing any current-budget guard whenever actual delivery-linked events, any allocations or later-version retirement history exist. Opening-only round trip remains supported and now proves actual daily writer after re-upgrade. Seven new boundary cases and remaining selected regressions were not reached; separate T196 runs all15 lifecycle cases and the affected migration controls/previously unexecuted remainder. No runtime migration/source operation performed before final acceptance. Initial passing19 controls are not added to the final passing-suite unique count.

## T194 | passed
Task: R11
Step: R11-M05 operating_book_lifecycle initial PostgreSQL source acceptance (ADR0084); broader regression/boundary acceptance still pending
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_book_lifecycle.CurrentBookLifecycleTests --verbosity 2 --noinput --failfast
Result:8 PostgreSQL cases passed245.090s, exit0 on isolated disposable test_optics_rebuild_portable_linux, native Linux/PDM. Actual issue/zero admission/saved-cost correction/current-version retirement consumes original opening/empty lines, unchanged physical facts and net source journals; known-zero no fake JE; outstanding-source/fake closing ID denial; current tenant/permission/intent/replay controls; positive restricted runtime with direct pool-edit denial; independent competing retirement consumes once; later-version retirement refuses lossy downgrade; observed native seal/poolversion4 followed by injected exception rolls back journal/counters/pool/source consumption and retry succeeds. Invoice fixtures isolate ONLY closed fiscal readiness, actual local business/source/GL/stock writes; no official/provider acceptance. First eight lifecycle cases only: seven additional version/corruption/migration-boundary cases added afterward are NOT covered by this run. operating_book_lifecycle remains in_progress until retained regression and final boundary evidence.

## T193 | failed
Task: R11
Step: R11-M05 operating_book_lifecycle initial test probe (ADR0084)
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_book_lifecycle.CurrentBookLifecycleTests --verbosity 2 --noinput --failfast
Result:1 PostgreSQL case attempted22.763s, exit1. Actual source operations reached retirement, but test referenced non-existent CostOpening.value_event relation and errored before remaining assertions; not passing evidence. Corrected test to actual costvalueevent reverse relation. No successful result fabricated; T194 is the separate rerun. QA DB isolated from user/legacy data.

## T192 | passed
Task: R11
Step: R11-M05 sale_delivery_cost_source after-seal rollback refinement (ADR0083)
Date: 2026-11-17
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests.test_missing_journal_audit_failure_and_duplicate_physical_change_roll_back_everything --verbosity 2 --noinput --failfast
Result:1 PostgreSQL case passed31.140s, exit0. Overlaps T191; not a53rd distinct case. Added hook observes actual sealed value source and updated CostPool(version2/value8.51/quantity1), throws immediately before service return and proves complete rollback of source/allocations/stock/reservations/journal/counter/audit/pools. Earlier missing reservation/movement/journal, audit failure and duplicate physical mutation probes also rerun. No mocked successful cost/posting result or user-runtime source command.

## T191 | passed
Task: R11
Step: R11-M05 sale_delivery_cost_source private kernel only (ADR0083); parent events/book/M05/R11 in_progress
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests inventory_tests.test_delivery_cost_storage.DeliveryCostStorageTests inventory_tests.test_delivery_cost.DeliveryCostReviewTests inventory_tests.test_delivery_cost_business.BusinessDeliveryCostPlanTests inventory_tests.test_cost_book.CostBookSeedTests.test_additive_migration_preserves_opening_and_no_public_epoch_tables inventory_tests.test_cost_setup.CostSetupTests.test_additive_guard_migration_and_twenty_row_redacted_read_history inventory_tests.test_empty_admission.EmptyAdmissionTests.test_source_history_blocks_lossy_downgrade_and_old_book_additive_backfill inventory_tests.test_opening_posting.OpeningPostingTests.test_additive_guards_preserve_existing_stock_setup_and_public_absence inventory_tests.test_value_events.OpeningValueEventTests.test_additive_backfill_active_retired_epochs_preserves_sources_pools_and_public_absence inventory_tests.test_value_events.OpeningValueEventTests.test_restricted_runtime_seed_and_correction_but_no_direct_transitions inventory_tests.test_value_events.OpeningValueEventTests.test_source_events_retirement_versions_and_reconciliation_without_reposting inventory_tests.test_value_events.OpeningValueEventTests.test_independent_same_key_and_competing_corrections_consume_source_once inventory_tests.test_empty_admission.EmptyAdmissionTests.test_absent_balance_atomic_birth_shared_pool_event_and_no_quantity_or_financial_post finance_tests.test_journals.JournalTests.test_unbalanced_revision_then_balanced_posting_and_frozen_account_snapshot finance_tests.test_journals.JournalTests.test_reversal_in_later_period_preserves_disabled_accounts_and_original sales_tests.test_payments.CashPaymentTests.test_partial_full_collection_posting_and_no_fiscal_stock_side_effect sales_tests.test_returns.SaleReturnTests.test_combined_return_and_full_correction_preserve_originals_and_match_cash sales_tests.test_deliveries.SaleDeliveryTests.test_delivery_and_full_correction_preserve_stock_source_and_financial_history sales_tests.test_invoices.InvoiceCoreTests.test_activation_closed_without_writes_or_counter_consumption --verbosity 2 --noinput --failfast
Result:52 distinct PostgreSQL cases passed1215.674s, exit0 (17new/35retained). Native disposable PostgreSQL16/512MB, owned4a15de8d85c2, no legacy/user DB. T184/T185/T187/T188/T190 failures and narrow smokes T186/T189 retained; partial/smoke overlaps not added to the52 count. Actual cashier known cost, grouped residual, changed-average saved zero/nonzero correction, service/zero journal absence, tracking, actor/intent replay/live scope/company/superuser denial, native forged-plan rejection, missing effects/audit/duplicate mutation rollback, independent same-key/competing correction, positive restricted-runtime posting/correction with forbidden pool/allocation/generic-JE SQL, actual-history lossy downgrade refusal, accountant readonly history without current stock/reservation/catalog SELECT and constant history query count, HTTP generic-source reversal hidden/denied and cashier financial denial verified.35 retained include changed migration probes, reserved storage/financial review/business redaction, opening/empty source/runtime/concurrency, manual journals/disabled-account reversal, old local cash collection/return/delivery/correction and default closed fiscal activation.
Limitations: private source kernel only, not public valued POS/returns/all-stock activation, current-book lifecycle/capacity release, full hosted CI, official SDK/provider/device or authenticated real-user acceptance. Invoice fixtures isolate ONLY closed fiscal readiness and persist actual local invoice/payment/GL/reservation/delivery records; failure injection is rollback proof, not fabricated success. No new ERP role/general cashier financial grant or network call under locks.
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run check
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run migrations-check
Result: passed, no system issues or ungenerated model changes; pending-delivery index matches migration state.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run migrate-all
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run configure-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web (temporary process OSM_REBUILD_WEB_PORT preserved existing8100 binding and restored afterward)
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Result: passed; inventory0017/0018+finance0015 migrated, constrained grants refreshed, web healthy/non-root/runtime-only, excluded secrets/invalid-host controls, detached crypto and tenant login accessible. Existing independent volume preserved, no user-runtime source/stock/financial commands or seeds. Crypto proves no certificate trust or issuance authority.
Command: piped readonly metadata assertions into docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python manage.py shell
Result:1 ready tenant verified; current_user optics_rebuild_runtime, allocation INSERT true/UPDATE false/DELETE false, guarded CostPool.balance_version UPDATE true, pending-delivery index present, no public.inventory_costdeliveryallocation. No business writes or identities/credentials printed. These metadata checks supplement the actual restricted-role positive/negative native tests, not a separate posting acceptance.
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Result: passed;781 tracked legacy files,10 linked acceptance specifications,6 classification boundary checks. Static dependency/evidence/discovery validation only; no legacy changes/deletions, blind inventory refresh or migration removal.


## T190 | failed
Task: R11
Step: R11-M05 sale_delivery_cost_source full regression attempt, unfinished
Date: 2026-11-17
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests inventory_tests.test_delivery_cost_storage.DeliveryCostStorageTests inventory_tests.test_delivery_cost.DeliveryCostReviewTests inventory_tests.test_delivery_cost_business.BusinessDeliveryCostPlanTests inventory_tests.test_cost_book.CostBookSeedTests.test_additive_migration_preserves_opening_and_no_public_epoch_tables inventory_tests.test_cost_setup.CostSetupTests.test_additive_guard_migration_and_twenty_row_redacted_read_history inventory_tests.test_empty_admission.EmptyAdmissionTests.test_source_history_blocks_lossy_downgrade_and_old_book_additive_backfill inventory_tests.test_opening_posting.OpeningPostingTests.test_additive_guards_preserve_existing_stock_setup_and_public_absence inventory_tests.test_value_events.OpeningValueEventTests.test_additive_backfill_active_retired_epochs_preserves_sources_pools_and_public_absence inventory_tests.test_value_events.OpeningValueEventTests.test_restricted_runtime_seed_and_correction_but_no_direct_transitions inventory_tests.test_value_events.OpeningValueEventTests.test_source_events_retirement_versions_and_reconciliation_without_reposting inventory_tests.test_value_events.OpeningValueEventTests.test_independent_same_key_and_competing_corrections_consume_source_once inventory_tests.test_empty_admission.EmptyAdmissionTests.test_absent_balance_atomic_birth_shared_pool_event_and_no_quantity_or_financial_post finance_tests.test_journals.JournalTests.test_unbalanced_revision_then_balanced_posting_and_frozen_account_snapshot finance_tests.test_journals.JournalTests.test_reversal_in_later_period_preserves_disabled_accounts_and_original sales_tests.test_payments.CashPaymentTests.test_partial_full_collection_posting_and_no_fiscal_stock_side_effect sales_tests.test_returns.SaleReturnTests.test_combined_return_and_full_correction_preserve_originals_and_match_cash sales_tests.test_deliveries.SaleDeliveryTests.test_delivery_and_full_correction_preserve_stock_source_and_financial_history sales_tests.test_invoices.InvoiceCoreTests.test_activation_closed_without_writes_or_counter_consumption --verbosity 2 --noinput --failfast
Result:20 cases ran440.832s,19 passed/1 existing storage-probe message assertion failed. All17 new native kernel cases passed in this attempt, but no complete suite acceptance. The new0018 downgrade correctly refused retained allocation history before removing guards; its message omitted the established word lossy expected by the existing storage test. Changed only the new unshipped migration error text to Refuse lossy downgrade with valued delivery history; refusal/data-preservation checks unchanged. Re-run complete52 selection; partial cases not additional passing evidence.

## T189 | passed
Task: R11
Step: R11-M05 sale_delivery_cost_source runtime/failure focus only, unfinished
Date: 2026-11-17
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests.test_restricted_runtime_positive_post_and_correction_immutable_cost_and_no_generic_je_reverse inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests.test_missing_journal_audit_failure_and_duplicate_physical_change_roll_back_everything --verbosity 2 --noinput --failfast
Result:2 PostgreSQL cases passed39.494s after native-seal ordering fix: actual restricted runtime forward/correction with denied generic app and direct SQL JE reversal, pool/history edits; missing journal/movement/reservation effect, injected audit failure and duplicate physical update all rolled back. Subsequent partial pending-source index and UI source-action checks require final regression; not complete source acceptance, no user-runtime commands or fiscal/provider evidence.

## T188 | failed
Task: R11
Step: R11-M05 sale_delivery_cost_source, unfinished
Date: 2026-11-17
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests inventory_tests.test_delivery_cost_storage.DeliveryCostStorageTests --verbosity 2 --noinput --failfast
Result:10 cases ran217.198s,9 passed/1 restricted-runtime error: invoker cost completion directly called native sales_assert_delivery, which requires sales_saledelivery UPDATE and is normally run only by the existing protected sales constraint trigger. Moved native delivery completion before cost completion in the owning atomic service and require already-sealed delivery in the invoker cost checker. No new UPDATE grant or new SECURITY DEFINER; history permissions retained. No full acceptance or user-runtime source writes from this run.

## T187 | failed
Task: R11
Step: R11-M05 sale_delivery_cost_source expanded kernel, unfinished
Date: 2026-11-17
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests inventory_tests.test_delivery_cost_storage.DeliveryCostStorageTests --verbosity 2 --noinput --failfast
Result:6 cases ran132.995s,5 passed/1 assertion failed. Partial/saved-zero-and-nonzero correction and exact constant query-count assertion passed, but arbitrary total query ceiling40 failed against48 including existing current-authorization queries. Removed that uninformed absolute ceiling while retaining exact equal counts across growing history (the actual N+1 requirement), with no scoped authorization checks removed. Added source-completion checks for actual reservation state and mandatory immutable movement, plus native valued-reservation fencing and explicit missing-effect probes after code review. No full acceptance from this run.

## T186 | passed
Task: R11
Step: R11-M05 sale_delivery_cost_source narrow native smoke only, unfinished
Date: 2026-11-17
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests --verbosity 2 --noinput --failfast
Result:2 PostgreSQL cases passed48.655s: actual cashier known-cost stock/value/COGS delivery with saved-cost correction, and same-variant residual allocation/reversal. Not full kernel acceptance. Further SQL-forgery/rollback/runtime/ACL/tracking/concurrency/migration/read controls and correction-headroom implementation remain to verify. Fixture isolates only default closed fiscal readiness for actual local invoice/payment/reservation/GL records; no official/fiscal activation or user-runtime source command inferred.

## T185 | failed
Task: R11
Step: R11-M05 sale_delivery_cost_source, unfinished
Date: 2026-11-17
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests --verbosity 2 --noinput --failfast
Result:1 case errored21.623s before source insertion: PL/pgSQL loop variables r/g also appeared as JSON set-returning table aliases in nested SQL, producing ambiguous-column rejection. Explicit use_column resolution added to new guard functions so SQL aliases resolve to row values and otherwise scoped loop variables remain variables. Full actual PostgreSQL source/mutation tests still required; no acceptance or production migration from this run.

## T184 | failed
Task: R11
Step: R11-M05 sale_delivery_cost_source atomic kernel, unfinished
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests --verbosity 2 --noinput --failfast
Result:1 case errored9.645s during tenant migration function compilation, no posting executed. PL/pgSQL IF expression needed parentheses around CASE expressions. Parenthesized CASE expressions in new unshipped0018 only; no existing deployed migration changed. No acceptance from this run; actual writer remains unverified.

## T183 | passed
Task: R11
Step: R11-M05 sale_delivery_cost_source STORAGE VERIFICATION ONLY (ADR0082); source/events/book/M05/R11 remain in_progress, no new completed functional milestone
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_delivery_cost_storage.DeliveryCostStorageTests inventory_tests.test_cost_book.CostBookSeedTests.test_additive_migration_preserves_opening_and_no_public_epoch_tables inventory_tests.test_cost_setup.CostSetupTests.test_additive_guard_migration_and_twenty_row_redacted_read_history inventory_tests.test_empty_admission.EmptyAdmissionTests.test_source_history_blocks_lossy_downgrade_and_old_book_additive_backfill inventory_tests.test_opening_posting.OpeningPostingTests.test_additive_guards_preserve_existing_stock_setup_and_public_absence inventory_tests.test_value_events.OpeningValueEventTests.test_additive_backfill_active_retired_epochs_preserves_sources_pools_and_public_absence inventory_tests.test_value_events.OpeningValueEventTests.test_restricted_runtime_seed_and_correction_but_no_direct_transitions inventory_tests.test_value_events.OpeningValueEventTests.test_source_events_retirement_versions_and_reconciliation_without_reposting inventory_tests.test_value_events.OpeningValueEventTests.test_independent_same_key_and_competing_corrections_consume_source_once inventory_tests.test_empty_admission.EmptyAdmissionTests.test_absent_balance_atomic_birth_shared_pool_event_and_no_quantity_or_financial_post inventory_tests.test_delivery_cost_business.BusinessDeliveryCostPlanTests.test_cashier_shared_exact_plan_without_financial_or_manual_stock_permissions sales_tests.test_deliveries.SaleDeliveryTests.test_delivery_and_full_correction_preserve_stock_source_and_financial_history sales_tests.test_invoices.InvoiceCoreTests.test_activation_closed_without_writes_or_counter_consumption --verbosity 2 --noinput --failfast
Result:17 distinct PostgreSQL cases passed in424.851s, exit0 (5new/12retained). T181 loader failure and T182 interrupted partial run retained and not counted as passing cases. Same owned disposable PostgreSQL16/512MB container4a15de8d85c2, label business-delivery-plan-20261117, reused without legacy/user data; Django --noinput cleaned the interrupted run's leftover test database only. New cases verify additive tenant-only storage round trip and original physical/financial facts, real earlier UNVALUED delivery never assigned a cost, owner/new delivery source/line/allocation denials, SQL runtime SELECT-only and original positive opening correction, refused lossy downgrade for retained allocation/source history. Privileged test-only trigger disabling injects otherwise forbidden history solely for downgrade refusal; rows/guards restored in finally, never accepted as a positive writer. Retained5 earlier migration-restoration cases plus existing source/correction/runtime/concurrency, empty admission, business-only planning, ordinary delivery/correction and default fiscal-activation rejection passed. Source writer, source consumption/reversal, pool/physical/COGS posting, provider/SDK/full CI/authenticated browser acceptance NOT proved. Fixtures isolate only closed fiscal readiness while actual local invoice/payment/GL/reservation/delivery records persist in PostgreSQL.
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run check
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run migrations-check
Result: passed; no system issues or ungenerated model changes.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run migrate-all
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run configure-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web (preserved host8100 using temporary process OSM_REBUILD_WEB_PORT, restored afterward)
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Result: passed, inventory0016 and grants installed, web healthy/non-root/runtime-only/host/secret exclusion checks, detached crypto and existing tenant login accessible; crypto is not certificate trust/fiscal authority. Existing independent volume retained; no user-runtime source/stock/financial commands or seeds. No new UI/HTTP/ERP role/dependency changes.
Command: piped Python metadata assertions into docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python manage.py shell
Result: current_user=optics_rebuild_runtime; has_table_privilege for each ready tenant's inventory_costdeliveryallocation equals SELECT true / INSERT UPDATE DELETE TRUNCATE false (1 ready tenant verified); to_regclass('public.inventory_costdeliveryallocation') IS NULL. Read-only metadata checks, no operational data printed or written.
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Result: passed,781 legacy files/10 linked acceptance specifications/6 boundary checks. Static plan/discovery checks only; no legacy changes/deletions or inventory refresh. No task completion inferred from this storage-only evidence.


## T182 | failed
Task: R11
Step: R11-M05 sale_delivery_cost_source storage work only, still in_progress
Date: 2026-11-17
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_delivery_cost_storage.DeliveryCostStorageTests inventory_tests.test_cost_book.CostBookSeedTests.test_additive_migration_preserves_opening_and_no_public_epoch_tables inventory_tests.test_cost_setup.CostSetupTests.test_additive_guard_migration_and_twenty_row_redacted_read_history inventory_tests.test_empty_admission.EmptyAdmissionTests.test_source_history_blocks_lossy_downgrade_and_old_book_additive_backfill inventory_tests.test_opening_posting.OpeningPostingTests.test_additive_guards_preserve_existing_stock_setup_and_public_absence inventory_tests.test_value_events.OpeningValueEventTests.test_additive_backfill_active_retired_epochs_preserves_sources_pools_and_public_absence inventory_tests.test_value_events.OpeningValueEventTests.test_restricted_runtime_seed_and_correction_but_no_direct_transitions inventory_tests.test_value_events.OpeningValueEventTests.test_source_events_retirement_versions_and_reconciliation_without_reposting inventory_tests.test_value_events.OpeningValueEventTests.test_independent_same_key_and_competing_corrections_consume_source_once inventory_tests.test_empty_admission.EmptyAdmissionTests.test_absent_balance_atomic_birth_shared_pool_event_and_no_quantity_or_financial_post inventory_tests.test_delivery_cost_business.BusinessDeliveryCostPlanTests.test_cashier_shared_exact_plan_without_financial_or_manual_stock_permissions sales_tests.test_deliveries.SaleDeliveryTests.test_delivery_and_full_correction_preserve_stock_source_and_financial_history sales_tests.test_invoices.InvoiceCoreTests.test_activation_closed_without_writes_or_counter_consumption --verbosity 2 --noinput --failfast
Result: intentionally interrupted owned QA runner3e435328dd3d after3 new cases reported ok; no final suite acceptance or duration from this run. Review identified an older empty-admission lossy-downgrade test restored latest only on its first migration probe. A later expected0015 refusal can occur after0016 has already been safely unapplied, so its finally must restore0016 before querying current ORM. Corrected that test harness without weakening the expected refusal/data-preservation assertion. Command: docker stop 3e435328dd3d (verified the sole QA image runner command contained DeliveryCostStorageTests before stopping; database container left running for rerun). No app source/writer semantics changed, no runtime/user database used. Re-run full selection with corrected targets/restoration; partial cases not counted as additional passing evidence.

## T181 | failed
Task: R11
Step: R11-M05 sale_delivery_cost_source, additive storage only; writer remains in_progress
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_delivery_cost_storage.DeliveryCostStorageTests inventory_tests.test_cost_book.CostEpochTests.test_additive_migration_preserves_opening_and_no_public_epoch_tables inventory_tests.test_cost_setup.CostSetupTests.test_additive_guard_migration_and_twenty_row_redacted_read_history inventory_tests.test_empty_admission.EmptyAdmissionTests.test_source_history_blocks_lossy_downgrade_and_old_book_additive_backfill inventory_tests.test_opening_posting.OpeningPostingTests.test_additive_guards_preserve_existing_stock_setup_and_public_absence inventory_tests.test_value_events.OpeningValueEventTests.test_additive_backfill_active_retired_epochs_preserves_sources_pools_and_public_absence inventory_tests.test_value_events.OpeningValueEventTests.test_restricted_runtime_seed_and_correction_but_no_direct_transitions inventory_tests.test_value_events.OpeningValueEventTests.test_source_events_retirement_versions_and_reconciliation_without_reposting inventory_tests.test_value_events.OpeningValueEventTests.test_independent_same_key_and_competing_corrections_consume_source_once inventory_tests.test_empty_admission.EmptyAdmissionTests.test_absent_balance_atomic_birth_shared_pool_event_and_no_quantity_or_financial_post inventory_tests.test_delivery_cost_business.BusinessDeliveryCostPlanTests.test_cashier_shared_exact_plan_without_financial_or_manual_stock_permissions sales_tests.test_deliveries.SaleDeliveryTests.test_delivery_and_full_correction_preserve_stock_source_and_financial_history sales_tests.test_invoices.InvoiceCoreTests.test_activation_closed_without_writes_or_counter_consumption --verbosity 2 --noinput --failfast
Result:1 loader error in0.001s, no functional cases executed before failfast. Used nonexistent CostEpochTests class; actual existing class is CostBookSeedTests. Corrected test target only. PostgreSQL installed inventory0016 successfully in this attempt; that alone is not source/writer acceptance. No acceptance from this failed suite.

## T180 | passed
Task: R11
Step: R11-M05 business_delivery_cost_plan only (ADR0081); sale_delivery_cost_source remains pending, operating_value_events/book/M05/R11 in_progress
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_delivery_cost_business.BusinessDeliveryCostPlanTests inventory_tests.test_delivery_cost.DeliveryCostReviewTests inventory_tests.test_value_events.OpeningValueEventTests sales_tests.test_deliveries.SaleDeliveryTests.test_delivery_and_full_correction_preserve_stock_source_and_financial_history sales_tests.test_invoices.InvoiceCoreTests.test_activation_closed_without_writes_or_counter_consumption --verbosity 2 --noinput --failfast
Result: 27 distinct PostgreSQL cases passed in846.621s, exit0 (6new/21retained); failed fixture attempt T179 retained, not counted again. Native disposable PostgreSQL16/512MB shm, business-delivery-plan-20261117. Real cashier with catalog_reader revoked and no cost/ledger/manual-stock authority computes private exact source plan; financial review/history remain denied and business response is exactly redacted. Current role/branch/company/accountant+superuser failures precede cost lookup; current account/input/unpaid/missing epoch errors, generic error redaction, same-variant residual and SELECT-only business-table role with access-fence lock/no effects passed. Retained9 financial-review+10 source-event SQL/runtime/migration/concurrency/reconciliation+ordinary delivery/correction+closed fiscal-activation cases passed. Long polling/scheduling interruptions occurred; this is functional evidence, not a performance baseline.
Scope limitation: fixture isolates only closed fiscal readiness to persist real local invoice/payment/GL/reservations; no new typed delivery-cost source, physical/value/COGS posting/reversal, SDK/provider/official activation, full hosted CI or authenticated browser acceptance. Test-only exception injection checks error redaction, not posting.
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run check
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run migrations-check
Result: passed, no system issues or model changes. No dependencies/schema/ERP roles/grants/HTTP/UI changed.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web (preserved existing host8100 via temporary process OSM_REBUILD_WEB_PORT, restored afterward)
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Result: passed, healthy web/non-root/runtime-only/host/secret-exclusion checks, detached crypto and existing tenant login accessible. No user-runtime source/stock/financial commands or seeds; detached crypto grants no certificate trust or issuance authority.
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Command: python rebuild/.tools/check_staged_audit.py
Command: git diff --cached --check
Result: passed; 781 tracked legacy files,10 linked acceptance specifications,6 classification boundary checks; staged scope/ignored-artifact/local-secret scan passed. Static plan/discovery only, no ERP scenario inferred. Initial deeper milestone nesting produced checker serialization-depth warnings; lifted the planning prerequisite to the existing milestone level and reran cleanly, without weakening checks. No legacy changes/deletions or inventory refresh.


## T179 | failed
Task: R11
Step: R11-M05 sale_delivery_cost_source / business_delivery_cost_plan
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_delivery_cost_business.BusinessDeliveryCostPlanTests inventory_tests.test_delivery_cost.DeliveryCostReviewTests inventory_tests.test_value_events.OpeningValueEventTests sales_tests.test_deliveries.SaleDeliveryTests.test_delivery_and_full_correction_preserve_stock_source_and_financial_history sales_tests.test_invoices.InvoiceCoreTests.test_activation_closed_without_writes_or_counter_consumption --verbosity 2 --noinput --failfast
Result: 2 cases ran65.134s,1 passed/1 failed fixture permission assumption; inherited retail fixture explicitly gives cashier catalog_reader. Revoke that role after source creation in the no-catalog-permission case to prove the stricter business-only boundary. No production role/policy changed. Added accountant grant before revoking cashier in the withdrawal case to retain financial privileges while denying business confirmation. No acceptance from this run. Disposable PostgreSQL16; invoice fixtures isolate closed fiscal activation only, actual local business rows persist; no new posting/compliance evidence.

## T178 | passed
Task: R11
Step: R11-M05 sale_delivery_cost_review only (ADR0080); operating_value_events/book/M05/R11 remain in_progress
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_delivery_cost.DeliveryCostReviewTests sales_tests.test_deliveries.SaleDeliveryTests.test_delivery_and_full_correction_preserve_stock_source_and_financial_history sales_tests.test_deliveries.SaleDeliveryTests.test_tracked_identity_expiry_rechecked_and_correction_restores_original_position sales_tests.test_invoices.InvoiceCoreTests.test_activation_closed_without_writes_or_counter_consumption inventory_tests.test_value_events.OpeningValueEventTests.test_source_events_retirement_versions_and_reconciliation_without_reposting --verbosity 2 --noinput --failfast
Result: 13 distinct PostgreSQL cases passed in232.116s (9new/4retained), native disposable PostgreSQL16/512MB shm; failed fixture attempt T177 retained. Exact aggregate issue/prefix residual, mixed service/known-zero, account/period/payment failures, strict stale/forged source, tenant/branch/live authorization, tracking expiry and SELECT-only business-table role verified. Snapshot review has no physical/financial/audit effects; ordinary valued delivery remains denied by active opening fence. Invoice fixtures inherit isolation of only the closed fiscal-readiness predicate; actual local invoice/payment/GL/reservation data persists in PostgreSQL. No new valued posting, official SDK/provider activation, full CI or authenticated browser acceptance inferred.
Command: pdm run check
Command: pdm run migrations-check
Result: passed; no system issues or model changes. No dependency/schema/runtime grant/ERP role/HTTP/UI changes.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web (preserved existing host8100 binding using process OSM_REBUILD_WEB_PORT, restored afterward)
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Result: passed; healthy runtime, restricted database privileges, non-root/secret exclusion/host checks, detached crypto and tenant login accessibility. No new migrations/grants/seeds or user source commands. Detached crypto does not establish certificate trust or fiscal issuance authority.
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Result: passed; 781 tracked legacy files,10 linked acceptance specifications,6 boundary checks. Static plan/inventory validation only. No legacy changes/deletions or blind inventory refresh.


## T177 | failed
Task: R11
Step: R11-M05 sale_delivery_cost_review
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_delivery_cost.DeliveryCostReviewTests --verbosity 2 --noinput --failfast
4 cases ran67.592s:3 passed,1 test setup action error, then failfast. Account reactivation fixture incorrectly called enable instead of existing finance action activate. Corrected the test string only; finance validation and production account actions unchanged. Native disposable PostgreSQL16,512MB shm, delivery-review-20261117. No acceptance from this run. Fixtures inherit the isolated closed fiscal activation predicate for real local InvoiceCore setup; actual invoice/payment/GL/reservation rows persist in PostgreSQL, not mocked cost or business posting results. Public fiscal gates remain closed; no provider/SDK verification inferred.


## T176 | passed
Task: R11
Step: R11-M05 empty_variant_coverage_source only (ADR0079); operating_value_events/book/M05/R11 in_progress
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context (allowlisted source/model/guards/event/read/grant changes and relevant tests/latest-migration targets)
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_empty_admission.EmptyAdmissionTests.test_source_history_blocks_lossy_downgrade_and_old_book_additive_backfill --verbosity 2 --noinput --failfast
1/1 passed19.974s after completing deferred FK checks before trigger re-enable/ALTER. The same case is included in the selected suite below; not counted twice. Preserves prior opening/correction/pool/source facts and rejects a lossy downgrade once an admission exists. T174/T175 retain the failed attempts.
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_empty_admission.EmptyAdmissionTests inventory_tests.test_cost_book.CostBookSeedTests inventory_tests.test_value_events.OpeningValueEventTests inventory_tests.test_empty_coverage.EmptyCoverageReviewTests.test_database_role_with_select_and_access_fence_only_can_review_without_writes inventory_tests.test_opening_posting.OpeningPostingTests.test_tracked_pool_freezes_positions_and_movement_but_other_branch_stays_operational inventory_tests.test_opening_posting.OpeningPostingTests.test_atomic_source_value_journal_seal_replay_correction_and_resume inventory_tests.test_opening_workspace.OpeningWorkspaceTests.test_composed_review_approval_reconciliation_correction_resume_and_historical_receipt inventory_tests.test_cost_setup.CostSetupTests.test_additive_guard_migration_and_twenty_row_redacted_read_history purchasing_tests.test_drafts.PurchaseDraftTests.test_additive_guards_preserve_existing_revision_and_materialized_history --verbosity 2 --noinput --failfast
37/37 passed715.553s on disposable native PostgreSQL16,512MB shm/no host port, empty-admit-20261117:11new admission cases+26retained seed/events/reader/fence/HTTP/migration cases. Typed immutable source and exactly one shared pool/event; optional source-bound0/0/version1 balance birth, existing-zero reuse without version/quantity changes, no stock movement/JE/payable/financial-counter effect and exactly one source audit. Actor/content-bound source replay after catalog disable/epoch retirement, stale/changed/duplicate/missing proof rejects, independent same-key/competing-key/absence versus forbidden raw zero insertion races; rollback source/birth/pool/event/audit on injected faults. Raw orphan/mismatched/positive birth/forged actor/company/quantity/position proof/edit/delete/identity mutation denials; current tenant/branch/ownership/accountant/superuser before recovery and live withdrawal. Actual restricted runtime admits and retires, but cannot edit sources or make direct positive changes. Zero serial/contact-lot identities (including expired historical zero lot) remain unchanged by admission/actual opening correction. Correction consumes each initial value line once, retires both positive-origin and empty-origin pools1→2 and preserves physical facts with only the existing correction JE.20-row event paging/redaction/full-book reconciliation and fixed query count as history grows2→22; no current-stock/catalog query for accountant. Existing active/retired source metadata backfill and public absence, refused lossy downgrade, preserved earlier migration guards and complete HTTP opening cycle; other unvalued branch still operates and active positive/position mutations stay fenced.
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_empty_admission.EmptyAdmissionTests.test_sql_orphan_birth_positive_insert_and_mismatched_source_pool_denied inventory_tests.test_empty_admission.EmptyAdmissionTests.test_reader_paging_redaction_and_full_reconciliation_without_current_stock_queries --verbosity 2 --noinput --failfast
2/2 passed40.699s after strengthening the same cases: nonzero-value/dual-origin pool rejection, plus retirement after21 admissions so the correction is on page2 while page1 total/source/pool/ledger still reconcile across all23 events. Same cases repeated;37 distinct total (11new/26retained). All database suites sequential on same disposable server. No SQLite or mocked successful business write.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrate-all
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run configure-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web (scoped OSM_REBUILD_WEB_PORT preserves8100 binding)
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
All exited0; inventory0014/0015 applied and restricted runtime grants refreshed in independent rebuild config, healthy8100/runtime/login smoke, existing volume/binding preserved. Source identity backfill only; no user-runtime admission/seed/financial/stock command or authenticated real-data manual acceptance. No new HTTP/UI/ERP role/dependency or browser rerun. Old writers are intentionally rejected by new required source fields until service/grant/container update; no zero-downtime production migration acceptance inferred.
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Passed2026-11-17: rebuild dependency/evidence and negative controls; discovery781 tracked legacy files,10 source-linked acceptance specifications,6 boundaries; git diff --check exit0 (line-ending warnings only). Staged scope/secret audit and cached diff check before local commit. No legacy deletion or inventory refresh.
Limits: genuine empty admission only, no positive valued mutation, daily movement/partial consumption/COGS, supplier receipt/payable/tax/ref uniqueness writer, UI or general cutover. Current helper supports staged reconciled version1 frozen books; later daily-event kernels must update current-ledger readiness before activation. can_operate=false; zero-row exception is source-bound and never permits positive quantities/reservations or generic flags. Existing source correction is the auditable retirement path; never delete source history. Q17/Q18/official/hosted/device gates remain. No full I01–I20/policy/full-suite/CI/provider compliance, legacy deletion/reset/inventory refresh, copied media/secrets or push.


## T175 | failed
Task: R11
Step: R11-M05 empty_variant_coverage_source (ADR0079)
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_empty_admission.EmptyAdmissionTests inventory_tests.test_cost_book.CostBookSeedTests inventory_tests.test_value_events.OpeningValueEventTests inventory_tests.test_empty_coverage.EmptyCoverageReviewTests.test_database_role_with_select_and_access_fence_only_can_review_without_writes inventory_tests.test_opening_posting.OpeningPostingTests.test_tracked_pool_freezes_positions_and_movement_but_other_branch_stays_operational inventory_tests.test_opening_posting.OpeningPostingTests.test_atomic_source_value_journal_seal_replay_correction_and_resume inventory_tests.test_opening_workspace.OpeningWorkspaceTests.test_composed_review_approval_reconciliation_correction_resume_and_historical_receipt inventory_tests.test_cost_setup.CostSetupTests.test_additive_guard_migration_and_twenty_row_redacted_read_history purchasing_tests.test_drafts.PurchaseDraftTests.test_additive_guards_preserve_existing_revision_and_materialized_history --verbosity 2 --noinput --failfast
9 cases ran165.521s:8 passed, same metadata migration case errored before retained cases ran. Constraint flushing was placed after ALTER TABLE ENABLE TRIGGER, which also cannot execute with pending FK events. Moved the flush before re-enabling either trigger and before later ALTER, retaining deferred mode afterward. Disposable native PostgreSQL16; no runtime migration or source writes. Not passing evidence; partial passes are not counted twice. Next run targets this migration before repeating the full selected suite.


## T174 | failed
Task: R11
Step: R11-M05 empty_variant_coverage_source (ADR0079)
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_empty_admission.EmptyAdmissionTests --verbosity 2 --noinput --failfast
9 cases ran160.332s:8 passed,1 error in additive old-source backfill/round-trip case, then failfast. PostgreSQL rejected ALTER inventory_costpool because newly assigned FK links still had pending deferred trigger checks. Migration prepare now explicitly flushes deferred constraints before ALTER and restores deferred mode. No constraint disabled to accept invalid data; metadata backfill and the failed migration remained atomic in disposable native PostgreSQL16,512MB shm, empty-admit-20261117. No user-runtime migration, financial/stock operation, legacy data or provider/CI touched. No milestone accepted from this run; partial8 passes not counted twice.


## T173 | passed
Task: R11
Step: R11-M05 empty_variant_coverage_review only (ADR0078); book/events/M05/R11 in_progress
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context (allowlisted new empty review module/test only)
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_empty_coverage.EmptyCoverageReviewTests inventory_tests.test_value_events.OpeningValueEventTests.test_source_events_retirement_versions_and_reconciliation_without_reposting inventory_tests.test_value_events.OpeningValueEventTests.test_restricted_runtime_seed_and_correction_but_no_direct_transitions inventory_tests.test_cost_book.CostBookSeedTests.test_readonly_accountant_no_current_stock_queries_and_live_scope_before_recovery inventory_tests.test_opening_workspace.OpeningWorkspaceTests.test_composed_review_approval_reconciliation_correction_resume_and_historical_receipt --verbosity 2 --noinput --failfast
12/12 passed214.190s on disposable native PostgreSQL16,512MB shm/no host port, empty-review-20261117:8new review cases plus4retained source/runtime/reader/HTTP opening regressions. Absent versus existing-zero balance proof, exact identity/version and quantity0/value0.00 without pool/event/stock/JE/audit/counter effects. Catalog SQL excludes base_price; selling price never enters proof. Already-covered or unknown-positive stock refuses zero cost. Zero device/contact identities include exact versions; expired zero lot does not authorize receipt; plain/wrong-variant tracking and positive identity drift reject. Bound control uses actual3 device identities with lowered test limit2; default shared limit2000 unchanged. Expected snapshot rejects actual catalog, balance and position version drift, inactive/service variants, booleans/unknown fields/actor/source/key shape/NaN/oversized data. Active source/epoch, exact book reconciliation, tenant/branch/live ownership/revocation/accountant/superuser checks precede current lookups. Historical proof fails after correction or ownership transfer. Trusted disposable positive quantity/position/book drift fixtures restored original state/versions and re-enabled fences before positive reads. T172 retains earlier fixture error; no disabled business validation.
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_empty_coverage.EmptyCoverageReviewTests.test_database_role_with_select_and_access_fence_only_can_review_without_writes --verbosity 2 --noinput --failfast
1/1 passed16.864s after adding an independent SQL role with SELECT on tenant tables/public company and UPDATE on access_accesslock only (needed for SELECT FOR UPDATE). It has no business-table write grants and successfully reviews empty coverage; database effects/counts remain unchanged. Same disposable server, suites sequential.
Distinct relevant13 PostgreSQL cases:9new/4retained. Partial6 passes from failed T172 not counted again. No SQLite, mocked successful business post, persisted admission, absent-row insertion concurrency, source/writer/runtime mutation, full I01–I20/policy/full-suite/browser/provider/CI acceptance inferred.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web (scoped OSM_REBUILD_WEB_PORT preserves8100 binding)
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
All exited0, migrations-check No changes detected; no models/migrations/grants/roles/dependencies/HTTP/UI changed. Internal readonly service installed; healthy8100/runtime/login smoke and existing volume/binding preserved. No user-runtime review/seed/stock/financial command or authenticated real-data manual acceptance claimed.
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Passed2026-11-17: rebuild dependency/evidence checks and negative controls; discovery781 tracked legacy files,10 source-linked acceptance specifications,6 boundaries; git diff --check exit0 (line-ending warnings only). Staged scope/secret audit and cached diff check before local commit. No legacy deletion or inventory refresh.
Limits: only empty_variant_coverage_review done. Snapshot/fingerprint is readonly consistency, not a signed/persisted approval; can_seed/can_operate=false and no source/event/pool/zero-row creation. Next empty_variant_coverage_source must integrate typed admission/shared CostPool/value ledger, exact commit guards, real restricted runtime/concurrency/rollback/absence-race proof. Daily sources/partial consumption/R08/R10/COGS/old-unvalued/combined purchase/tax/ref uniqueness/UI/cutover still required. Active opening freeze unchanged; no legacy deletion/reset/inventory refresh, media/secrets copied, compliance claim or push.


## T172 | failed
Task: R11
Step: R11-M05 empty_variant_coverage_review (ADR0078)
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_empty_coverage.EmptyCoverageReviewTests inventory_tests.test_value_events.OpeningValueEventTests.test_source_events_retirement_versions_and_reconciliation_without_reposting inventory_tests.test_value_events.OpeningValueEventTests.test_restricted_runtime_seed_and_correction_but_no_direct_transitions inventory_tests.test_cost_book.CostBookSeedTests.test_readonly_accountant_no_current_stock_queries_and_live_scope_before_recovery inventory_tests.test_opening_workspace.OpeningWorkspaceTests.test_composed_review_approval_reconciliation_correction_resume_and_historical_receipt --verbosity 2 --noinput --failfast
7 cases ran118.020s:6 passed,1 setup error, then failfast. Unsupported-service fixture incorrectly selected piece instead of the existing mandatory service unit; catalog validation correctly rejected fixture creation before review. Fixed only test helper unit mapping; production unit validation unchanged. Added explicit zero-balance/position version drift and identity checks before full rerun. Disposable native PostgreSQL16,512MB shm, empty-review-20261117; no acceptance from this failed run. No legacy DB, successful mock posting, source/balance/pool write service or provider/CI touched.


## T171 | passed
Task: R11
Step: R11-M05 opening_source_value_events only (ADR0077); operating_value_events/book/M05/R11 in_progress
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context (allowlisted new value-event module/models/migrations/tests and changed source hooks/grants/current migration regressions)
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_value_events.OpeningValueEventTests inventory_tests.test_cost_book.CostBookSeedTests inventory_tests.test_opening_posting.OpeningPostingTests.test_atomic_source_value_journal_seal_replay_correction_and_resume --verbosity 2 --noinput --failfast
21/21 passed353.540s on disposable native PostgreSQL16,512MB shm/no host port, value-events-20261117:10new typed source-event cases plus11retained seed/opening cases. Real original event0→source/version1 and actual financial correction event→retired0/version2, source-once/key replay; exact financial event/source/line/pool/ledger reconciliation. Zero/reserved coverage retires without fake JE or changed physical stock; only existing correction JE/counter/audit occurs. Injected event-line/completion failure rolls back source correction/JE/counter/audit/pools. Commit guards reject omitted initial or correction event, orphan/forged/sealed/mutated history and direct pool transitions. Restricted runtime positively seeds/corrects and cannot directly change pools or delete events/lines; same-key/competing correction connections consume original once. Current accountant redaction/live withdrawal before events and no current-stock/catalog SQL; existing owner/company/branch/tenant/superuser/withdrawal/replay proofs retained. Additive active/retired epoch backfill preserves actual source/JE/stock/pool IDs and public-table absence. Trusted pool corruption detected and restored with guard re-enabled. No failed test attempt this slice.
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_value_events.OpeningValueEventTests.test_sql_forged_orphan_late_lines_and_direct_pool_transition_denied inventory_tests.test_value_events.OpeningValueEventTests.test_reconciliation_detects_trusted_pool_drift_without_stock_reads inventory_tests.test_opening_workspace.OpeningWorkspaceTests.test_composed_review_approval_reconciliation_correction_resume_and_historical_receipt inventory_tests.test_cost_setup.CostSetupTests.test_additive_guard_migration_and_twenty_row_redacted_read_history purchasing_tests.test_drafts.PurchaseDraftTests.test_additive_guards_preserve_existing_revision_and_materialized_history --verbosity 2 --noinput --failfast
5/5 passed86.264s after source-fact comparison refinement and explicit late-line/other-source SQL controls. Same2 new cases repeated plus3additional retained HTTP/setup/purchase migration cases. Trusted source-line value drift now independently sets source_match=false and is restored with its guard before final positive read. Complete opening review/approval/reconciliation/correction/resume/historical HTTP cycle retained; old migration tests restore0013. Suites sequential on same disposable server.
Distinct relevant24 PostgreSQL cases:10new/14retained; repeated cases not counted twice. No SQLite, mock successful business post, full I01–I20/policy/full-suite/browser/CI/provider acceptance inferred.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrate-all
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run configure-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web (scoped OSM_REBUILD_WEB_PORT preserves8100 binding)
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
All exited0; inventory0012/0013 and runtime completion-column/function grants installed on independent rebuild configuration. Healthy8100, volume/binding preserved; runtime/tenant login smoke passed. Migration backfills only actual existing epoch sources if any; no user-runtime epoch seed/financial correction/stock transaction invoked. No new HTTP/UI/role/dependency or authenticated real-data manual acceptance claimed.
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Passed2026-11-17: rebuild dependency/evidence checks and negative controls, discovery781 tracked legacy files/10 source-linked specifications/6 boundaries, and git diff --check exit0 (line-ending warnings only). Staged scope/secret audit and cached diff check before local commit. No legacy deletion or inventory refresh.
Limits: initial/retirement events derived from actual opening sources only. Original acquisition facts remain immutable; pools reflect retired coverage, not physical on_hand. Existing opening source correction retires its pool atomically; other pool versions/daily transitions still denied. No genuine empty-variant source, non-opening stock/sales/purchase source consumption, daily COGS/adapters/combined supplier writer or active-opening freeze bypass. can_operate=false. No extra JE, revaluation/legacy history rewrite, compliance/CI/push, reset/media/secrets/deletion or inventory refresh.


## T170 | passed
Task: R11
Step: R11-M05 operating_value_book/opening_epoch_seed only (ADR0076); operating_value_book/M05/R11 in_progress
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context (allowlisted new book models/service/migrations/test and changed grants/latest-migration regression files only)
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_cost_book.CostBookSeedTests inventory_tests.test_opening_posting.OpeningPostingTests.test_atomic_source_value_journal_seal_replay_correction_and_resume inventory_tests.test_opening_posting.OpeningPostingTests.test_additive_guards_preserve_existing_stock_setup_and_public_absence inventory_tests.test_cost_setup.CostSetupTests.test_additive_guard_migration_and_twenty_row_redacted_read_history purchasing_tests.test_drafts.PurchaseDraftTests.test_additive_guards_preserve_existing_revision_and_materialized_history --verbosity 2 --noinput --failfast
14/14 passed217.021s on disposable native PostgreSQL16,512MB shm, no host port, epoch-seed-20261117:10new epoch seed cases plus4retained opening/setup/purchase lifecycle and additive migration cases. Exact opening-line/pool/physical versions/quantities/value, explicit zero and reserved quantity, tracked source snapshots; original stock/JE/counters unchanged and exactly one audit. Actor/intent-bound historical key replay after correction, changed intent/second key rejection, old epoch inactive and new opening creates new epoch. Live tenant/branch/accountant/superuser/ownership/revocation scope before lookup/recovery; accountant saved financial read without current stock/catalog SQL. Independent same-key and competing request connections; injected pool/audit/completion rollback. SQL orphan/inconsistent value/quantity/reserved/version/premature seal/late lines/update/delete denials; restricted runtime positively seeds/seals and cannot delete histories. Source-preserving0009→0011 migration and public-table absence; old-stage migration regressions now restore0011.
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_cost_book.CostBookSeedTests.test_tracked_positions_seeded_and_current_drift_rejected_by_service_and_sql inventory_tests.test_cost_book.CostBookSeedTests.test_restricted_runtime_positive_seed_and_forbidden_mutation inventory_tests.test_cost_book.CostBookSeedTests.test_sql_orphan_forged_pool_sealing_and_immutable_history inventory_tests.test_cost_book.CostBookSeedTests.test_additive_migration_preserves_opening_and_no_public_epoch_tables --verbosity 2 --noinput --failfast
4/4 passed58.062s after final completion-time physical balance/version check and trusted drift control. Same4 cases repeated,14 distinct total (10new/4retained). Trusted disposable position drift rejects in service and independently in raw SQL completion; restored position version/fence before successful seed. Injected balance-version drift after pool insertion rejects at completion and rolls back source/audit/balance state with fences restored. Never a runtime bypass. Suites sequential on the same disposable server. T166–T169 retain four failed attempts; fixes did not disable constraints.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrate-all
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run configure-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web (scoped OSM_REBUILD_WEB_PORT preserves current8100 binding)
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Exited0; inventory0010/0011 applied and runtime grants refreshed on independent rebuild configuration; healthy8100 and tenant login/runtime boundaries. No seeded operating epoch or financial/stock operation in user runtime, no authenticated real-data acceptance claimed. No identity/role/dependency/HTTP/UI change or browser rerun.
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Passed2026-11-17: rebuild dependency/evidence and negative controls; discovery781 tracked legacy files,10 linked acceptance specifications,6 boundaries; git diff --check exited0 (line-ending warnings only). Staged scope/secret audit and cached diff check before local commit. No legacy deletion/inventory refresh.
Limits: opening_epoch_seed only. Pools immutable at version1; no operating events/source consumption/current average mutation, genuine empty-variant source, stock/sales adapters/COGS, purchase receipt/payable writer or freeze release. Opening correction only retires seed lineage; later operating events require new reversal restrictions. No full I01–I20/policy/full-suite/CI/provider compliance claimed, legacy reset/deletion, media/secrets copied or push.


## T169 | failed
Task: R11
Step: R11-M05 opening_epoch_seed (ADR0076)
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_cost_book.CostBookSeedTests inventory_tests.test_opening_posting.OpeningPostingTests.test_atomic_source_value_journal_seal_replay_correction_and_resume inventory_tests.test_opening_posting.OpeningPostingTests.test_additive_guards_preserve_existing_stock_setup_and_public_absence inventory_tests.test_cost_setup.CostSetupTests.test_additive_guard_migration_and_twenty_row_redacted_read_history purchasing_tests.test_drafts.PurchaseDraftTests.test_additive_guards_preserve_existing_revision_and_materialized_history --verbosity 2 --noinput --failfast
1 case errored14.082s: PL/pgSQL record variable p shadowed a SQL pool alias before assignment in coverage query. Renamed query alias to seed. No constraint bypass; existing opening stock freeze unchanged.
Native disposable PostgreSQL16,512MB shm, epoch-seed-20261117; failfast, no milestone accepted. Ignored local log epoch-fourth.log. These are retained failed attempts, not passing database evidence. No user database, legacy source, operating movement, public HTTP writer, provider or CI touched.

## T168 | failed
Task: R11
Step: R11-M05 opening_epoch_seed (ADR0076)
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_cost_book.CostBookSeedTests inventory_tests.test_opening_posting.OpeningPostingTests.test_atomic_source_value_journal_seal_replay_correction_and_resume inventory_tests.test_opening_posting.OpeningPostingTests.test_additive_guards_preserve_existing_stock_setup_and_public_absence inventory_tests.test_cost_setup.CostSetupTests.test_additive_guard_migration_and_twenty_row_redacted_read_history purchasing_tests.test_drafts.PurchaseDraftTests.test_additive_guards_preserve_existing_revision_and_materialized_history --verbosity 2 --noinput --failfast
1 case errored14.219s: shared trigger expression tried to resolve OLD.sealed on pool table, which has no sealed column. Nested table/operation IF confines field access to epoch UPDATE.
Native disposable PostgreSQL16,512MB shm, epoch-seed-20261117; failfast, no milestone accepted. Ignored local log epoch-third.log. These are retained failed attempts, not passing database evidence. No user database, legacy source, operating movement, public HTTP writer, provider or CI touched.

## T167 | failed
Task: R11
Step: R11-M05 opening_epoch_seed (ADR0076)
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_cost_book.CostBookSeedTests --verbosity 2 --noinput --failfast
1 case errored14.250s: PostgreSQL rejects FOR UPDATE on nullable correction outer join. Source query now select_for_update(of=(self,)), retaining shared AccessLock and source-only lock, no weakened source check.
Native disposable PostgreSQL16,512MB shm, epoch-seed-20261117; failfast, no milestone accepted. Ignored local log epoch-second.log. These are retained failed attempts, not passing database evidence. No user database, legacy source, operating movement, public HTTP writer, provider or CI touched.

## T166 | failed
Task: R11
Step: R11-M05 opening_epoch_seed (ADR0076)
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_cost_book.CostBookSeedTests --verbosity 2 --noinput --failfast
1 fixture case failed13.306s: login returned404 because the new composed test class omitted tenant test ALLOWED_HOSTS. Added explicit a.r05.test/b.r05.test and SSL setting consistent with existing fixtures; no production auth route changed.
Native disposable PostgreSQL16,512MB shm, epoch-seed-20261117; failfast, no milestone accepted. Ignored local log epoch-initial.log. These are retained failed attempts, not passing database evidence. No user database, legacy source, operating movement, public HTTP writer, provider or CI touched.


## T165 | passed
Task: R11
Step: R11-M05 operating_cost_contract only (ADR0075); M05/R11 in_progress
Date: 2026-11-17
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python -m unittest inventory_tests.test_cost_transitions inventory_tests.test_costing -v
22/22 passed0.051s on Windows:12new operating transition cases plus10retained moving-average cases. Exact source-cost branch transfer and destination reweighting, residual/exhaustion/explicit-zero conservation; correction retains original transferred value after intervening receipts and rejects unavailable quantity/value or stranded value. Count losses use current average, found stock requires explicit total (including explicit zero), unchanged quantity cannot revalue; correction checks saved amounts and rejects current drift/inconsistent source. Strict boolean/string/float/negative/unknown/money precision/quantity/value capacity rejection, immutable results, low Decimal context and exhaustive small-pool round-trip conservation. Pure arithmetic only: no source IDs, persistence, permissions or source-once authority.
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context (allowlisted cost_transitions module/test copied into ignored QA context)
Command: docker run --rm optics-rebuild-portable-qa:local pdm run python -m unittest inventory_tests.test_cost_transitions inventory_tests.test_costing -v
Same22 passed0.058s on native Linux;22 distinct cases, not44. No database/server needed or used for this pure milestone. No failed test attempt. No mocks of successful business writes. No PostgreSQL/concurrency/ACL/runtime/financial acceptance inferred.
Limits: only operating_cost_contract done. Source-aware operating_value_book, all valued stock/sales/COGS adapters with old-unvalued boundaries, combined supplier posting/tax/unique ref/reversal, UI and complete cutover acceptance remain pending. Future count correction must compare persisted pool+physical versions as amounts alone cannot detect round trips. Found stock needs explanation/approval and reviewed gain/loss mappings before writer. Python snapshots are not trusted persisted sources. Existing opening freeze and runtime8100 from T164 unchanged; no models/migrations/dependencies/grants/HTTP/stock/JE changes, seed data, legacy deletion, provider/CI/full-suite claim or push.
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Passed2026-11-17: rebuild dependency/evidence checks and negative controls; discovery781 tracked legacy files,10 source-linked acceptance specifications,6 boundaries. git diff --check exited0 (line-ending warnings only). Staged scope/secret audit and cached diff check before local commit. No deletions/inventory refresh.


## T164 | passed
Task: R11
Step: R11-M04 purchase_draft_ui_and_preview (ADR0074); M04 done, R11 in_progress
Date: 2026-11-17
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test purchasing_tests.test_workspace purchasing_tests.test_drafts.PurchaseDraftTests.test_saved_snapshot_revisions_cancel_replay_and_no_stock_or_financial_effects purchasing_tests.test_drafts.PurchaseDraftTests.test_restricted_runtime_positive_create_update_cancel_and_forbidden_history_edits purchasing_tests.test_drafts.PurchaseDraftTests.test_preview_unknown_opening_pending_tax_then_known_moving_average_without_writes inventory_tests.test_opening_workspace.OpeningWorkspaceTests.test_composed_review_approval_reconciliation_correction_resume_and_historical_receipt --verbosity 2 --noinput --failfast
12/12 passed212.397s on disposable native PostgreSQL16,512MB shm, label purchase-ui-20261117:8 new HTTP cases plus4 retained core/runtime/opening cases. Real create/server-add/edit/archived history/cancel and exact replay after deactivation/cancellation, changed intent/stale version rejection, explicit amounts/unit/tracking/zero and management bounds, no stock/financial effects. Current owner/accountant/company/branch/tenant/superuser/withdrawal checks before lookup/count/recovery; archived accountant performs no current-stock/catalog query; malformed explicit branch denies. Strict CSRF for save/add/preview/cancel. Current preview comparison detects real stock change without writes; expired/tampered/other-source/stale-version receipts reject.21/20 history/list filtering/redaction and unknown source denials. Retained restricted runtime writes/forbidden source edits and complete opening/correction/resume lifecycle passed. Initial8-case iteration passed135.113s before final malformed-branch/unit-label refinement, not counted twice. No failed attempt this slice.
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-browser-qa.ps1 run test-browser -k PurchaseWorkspaceBrowserTests -k CostSetupBrowserTests --failfast
4/4 passed65.589s on separate disposable PostgreSQL label purchase-ui-browser-20261117:2 new purchase flows and2 retained cost-setup flows. Desktop1440 and phone390 with JavaScript disabled: blank cost/no sale-price default, server add preserves values/key, save3.45/revise6.45, readonly preview/recheck, archived3.45, independent accountant no prepare/preview, confirmed cancellation. Inspected10 final ignored purchase-workspace form/saved/preview/reader/cancelled screenshots; no body overflow and Arabic units. Initial2-case pass42.866s not counted twice.
Distinct relevant16 cases:12 PostgreSQL+4 Chromium;10new/6retained. Separate servers used for independent suites. No full-suite/CI/policy matrix/provider or full I01-I20 rerun inferred.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web (preserved current8100 binding via scoped OSM_REBUILD_WEB_PORT)
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
All exited0; no model/migration/role/dependency changes, existing independent volume preserved, healthy8100 and tenant login/runtime boundaries verified. No purchase fixture seeded or authenticated real-data manual acceptance claimed.
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Passed2026-11-17;781 tracked legacy files,10 linked acceptance specifications,6 boundaries. No legacy/source deletion or inventory refresh. Final staged scope/secret audit and cached diff check before local commit; no push.
Limits: draft/preview only, no receipt/stock reservation/JE/payable or tax authority. Comparison receipt lasts900 seconds and grants no approval. M05 operating value book/all R08/R10/COGS adapters/source uniqueness/tax/cutover evidence required before opening freeze release. Official ZATCA/Waseel, Q17/Q18, devices and hosted verification gates remain.


## T163 | passed
Task: R11
Step: R11-M04 purchase_draft_core only (ADR0073); M04/R11 remain in_progress
Date: 2026-11-16
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context (allowlisted new purchasing module/tests and changed config/policy/role-grant/test files only)
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test purchasing_tests inventory_tests.test_cost_setup.CostSetupTests.test_additive_guard_migration_and_twenty_row_redacted_read_history inventory_tests.test_opening_posting.OpeningPostingTests.test_additive_guards_preserve_existing_stock_setup_and_public_absence suppliers_tests.test_suppliers.SupplierTests.test_authorization_owner_accountant_branch_superuser_and_live_withdrawal inventory_tests.test_opening_posting.OpeningPostingTests.test_atomic_source_value_journal_seal_replay_correction_and_resume --verbosity 2 --noinput --failfast
17/17 passed231.474s on disposable native PostgreSQL16 optics-rebuild-portable-pg-20261114 label purchase-draft-20261116,512MB shm/no host port:14 PostgreSQL (10new/4retained) plus3new pure arithmetic SimpleTestCase controls. Immutable combined draft snapshots/unit/quantity/cost/discount/supplier-VAT and proposed basis, historical create/update/cancel replay after parent disable, stale versions and readonly current cancellation. Exact unknown versus explicit zero; pending positive VAT keeps acquisition unknown; missing recoverable-VAT mapping flags; projected moving-average receipt from explicit frozen opening20.48/5=4.096000 and empty stock without invented old cost. Drafts reserve no serial/lot/reference, live stock identity collision detected, current branch duplicate draft count only. No stock balance/version/movement/lot/position/JE/counter effects from save or preview; audit/completion rollback, live actor/branch/tenant/ownership/superuser scope before source lookup. Independent same-key and competing revision connections; SQL immutable/history/orphan/gap/null/parent/unit/total controls; restricted runtime positively creates/revises/cancels and cannot edit/delete source history. Additive guard preservation/public absence and21/20 metadata history/materialized DTO. Existing supplier ACL and inventory/opening lifecycle/migration cases retained; older stage tests now restore latest purchasing guards. Pure cases prove exact micro-SAR rounding, discount/VAT proposed allocation, None handling, low Decimal context, strict types/zero/duplicate/line/aggregate capacity and40-line conservation, not DB authority. Initial13-case iteration passed151.660s before final optional input-VAT-map and retained regression expansion; not counted twice. No failed test attempt this slice.
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test purchasing_tests.test_drafts.PurchaseDraftTests.test_saved_snapshot_revisions_cancel_replay_and_no_stock_or_financial_effects purchasing_tests.test_drafts.PurchaseDraftTests.test_invalid_stale_parent_unit_tracking_and_transaction_rollback --verbosity 2 --noinput --failfast
2/2 passed29.265s after explicit changed reason/reference/cost same-key conflicts, cancellation audit/completion fault rollback and control-character reason rejection were added. Same2 new cases repeated, not increased count. All database suites sequential on same disposable server.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-policy
51/51 passed0.004s,1new/50retained: all immutable role templates purchase.read/prepare scope matrix, owner prepare, owner/accountant read, no empty-branch resource or withdrawn access. Pure policy supplements actual PostgreSQL proof.
Distinct relevant68 cases:14 PostgreSQL,3 arithmetic,51 policy;14new/54retained. No full-suite/CI/HTTP/CSRF/browser/provider verification inferred. No new purchase UI/adapter yet.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrate-all
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run configure-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web (preserved8100 binding via OSM_REBUILD_WEB_PORT)
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
All exit0. Added tenant-only purchasing0001/0002 and runtime grants; application included in Docker allowlist and PDM test command, existing dependency lock validates with no dependency upgrade. Rebuilt/recreated healthy8100 with original independent volume, no operational purchase seed/fixture or real-data manual acceptance. Role templates gained explicit immutable purchase permissions, not raw role CRUD. No legacy DB/files, media/raw provider samples/secrets, old migration edits/removal, cleanup/deletions, inventory refresh or push.
Limits: revision amounts immutable but live projection is a hypothetical current read, not persisted approval/reservation. SAR, whole existing units,40 distinct variant/lot/serial identities, explicit VAT-exclusive six-decimal unit cost and flat line discount; proposed whole-line VAT basis is unverified, partial recoverability/document-wide discount/freight/FX/import/service/RX receiving unsupported. No tax entitlement from supplier tax ref or metadata, no fixed VAT-rate inference. Draft invoice ref not a posted uniqueness reservation; M05 must protect actual company/supplier/normalized reference. No stock/JE/payable posting or release of active opening freeze; can_post/stock_effects/journal_effects/tax_verified false. UI/consistent preview/CSRF/mobile remain purchase_draft_ui_and_preview, M04/R11 open. M05 all operating valued R08/R10/COGS/correction gates and official integration gates retained.


Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Final governance checks passed2026-11-16, exit0: completion/dependency/evidence and negative controls;781 tracked legacy files,10 linked acceptance specifications and6 classification boundaries. No inventory refresh or deletion. Only purchase_draft_core complete; M04 parent remains in_progress with UI milestone pending and next work recorded. Static checks supplement executed cases above.

## T162 | passed
Task: R11
Step: R11-M03 opening_cost_ui_and_reconciliation; M03 foundation complete, R11 remains in_progress
Date: 2026-11-16
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context (allowlisted new workspace/settings/routes/templates/tests copied to ignored app context)
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_opening_workspace inventory_tests.test_opening_posting.OpeningPostingTests.test_atomic_source_value_journal_seal_replay_correction_and_resume inventory_tests.test_opening_posting.OpeningPostingTests.test_restricted_runtime_can_post_correct_but_not_edit_sources inventory_tests.test_opening_posting.OpeningPostingTests.test_independent_connection_same_key_and_competing_openings inventory_tests.test_opening_review.OpeningReviewTests.test_current_full_materialized_proposal_exact_totals_no_writes_or_authority inventory_tests.test_cost_setup_http.CostSetupHttpTests.test_reader_admin_superuser_branch_and_tenant_denial_before_lookup inventory_tests.test_cost_setup_http.CostSetupHttpTests.test_index_scoped_save_normalization_forged_authority_ignored_and_no_posting finance_tests.test_journals.JournalTests.test_http_add_line_preserves_data_without_saving_and_rejects_oversized_formset --verbosity 2 --noinput --failfast
15/15 passed264.665s on disposable native PostgreSQL16 optics-rebuild-portable-pg-20261114 label opening-ui-20261116,512MB shm/no host port.8 new workspace+7 retained core/runtime/concurrency/review/setup/formset cases. Real review->explicit approve->source/pool/JE/current-stock matching->frozen receipt denial->correction/net zero->receipt resume->new opening->historical original/correction receipt without new effects or false unfrozen label. Strict canonical total/zero reason, stale snapshot/config, tampered/expired/missing confirmation, completed expired/closed-period recovery, CSRF negative/positive review/approval/correction; request field bounds above1000 accepted and1101 rejected while existing formset limit remains. Owner/branch/tenant/ownership/superuser/unknown boundaries before source lookup; accountant reads financial history without current StockBalance/StockPosition SQL or write forms.21/20 redacted metadata history, materialized DTO/no read writes. Named negative drift control temporarily disables fence only in disposable synthetic tenant, changes quantity, detects mismatch separately from valid financial source, restores quantity, flushes deferred events and re-enables fence; never used for business-success posting and never touches runtime DB. T161 failures retained, assertions not weakened.
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-browser-qa.ps1 run test-browser -k OpeningWorkspaceBrowserTests -k CostSetupBrowserTests --failfast
4/4 Chromium passed59.745s on separate disposable PostgreSQL512MB shm/loopback55434.2 new desktop1440/phone390-no-JS cases actually enter positive and explicit-zero serial values, preview, confirm/approve, inspect source/JE/stock matches, independent accountant read without stock grant, correct and inspect net zero/source links.2 retained cost setup configure/block/reader cases. No successful write mock.
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-browser-qa.ps1 run test-browser -k OpeningWorkspaceBrowserTests --failfast
2/2 passed29.759s after final fixed2-decimal SAR formatting and explicit total-not-unit hint; same2 new cases, not double-counted. Inspected all8 final ignored opening-workspace preview/posted/reader/corrected desktop/phone screenshots; no body overflow, warnings and source-specific reconciliation visible. Checked current installed Django floatformat source for2u formatting; no amount arithmetic changed. Final image/context includes final templates.
Distinct relevant cases19:15 PostgreSQL (8new/7retained),4 browser (2new/2retained). No full-suite/CI/policy/SDK/provider or load benchmark inferred.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web (preserved8100 binding via OSM_REBUILD_WEB_PORT)
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
All exit0. No migration/model/grant/dependency/lock/role change; bounded HTTP field cap1100 supports500 value/reason pairs, memory remains1MiB and token max400000. Rebuilt/recreated healthy8100 retaining volume; runtime/grant/non-root/health/invalid-host/crypto/login smoke passed. No real opening, seed, authenticated real-data/manual or production cutover acceptance. No legacy DB/files, raw provider files, secrets, migration removal, cleanup/deletions, inventory refresh or push.
Acceptance boundary: M03 policy/configuration/initial opening foundation complete under ADR0072 after its earlier stages T151/T152/T155/T157/T160. Operating valued stock book/adapters/COGS are NOT enabled; active opening still freezes branch stock/reservations/setup. Reconciliation is source/line/initial-pool/paired-JE net plus authorized active stock snapshot, not entire GL inventory balance. Corrected historic source does not compare current quantities or imply no newer active opening. M04 draft/preview only next; M05 explicitly must cover all R08/R10 cost-bearing quantity/return/reversal/correction/readiness paths before lifting freeze. No fiscal/insurance compliance or activation claimed.


Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Final governance checks passed2026-11-16, exit0: plan/dependency/completion/evidence and negative controls;781 tracked legacy files,10 linked acceptance specifications and6 classification boundaries. No inventory refresh or deletion. M03 completion backed by all milestones' passing evidence; M04 next, M05 operational valuation gate explicit. Static checks supplement the executed cases above.

## T161 | failed
Task: R11
Step: R11-M03 opening_cost_ui_and_reconciliation initial acceptance
Date: 2026-11-16
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_opening_workspace --verbosity 2 --noinput --failfast
Stopped5 cases in82.540s,4passed/1error, exit1. Disposable-tenant negative drift control restored quantity but tried re-enabling its temporarily disabled stock fence while deferred FK events remained pending; PostgreSQL rejected ALTER TABLE. Flush pending constraints before re-enabling, with original source/quantity/fence restored. No production writer guard changed or disabled; this is a named negative-control fixture, not normal business success.
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-browser-qa.ps1 run test-browser -k OpeningWorkspaceBrowserTests --failfast
Stopped1 case in19.428s, exit1: Django label_tag appended ':' to dynamic labels, so strict accessible names differed from intended labels. Set ReviewForm label_suffix='' consistently; kept strict browser selectors/assertions. Initial attempts are not acceptance.

## T160 | passed
Task: R11
Step: R11-M03 opening_cost_posting only (ADR0071); M03/R11 remain in_progress
Date: 2026-11-16
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context (allowlisted code/tests/migrations only)
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_opening_posting inventory_tests.test_opening_review inventory_tests.test_cost_setup.CostSetupTests.test_additive_guard_migration_and_twenty_row_redacted_read_history inventory_tests.test_cost_setup.CostSetupTests.test_permissions_branch_withdrawal_unknown_tenant_superuser_and_accountant_readonly sales_tests.test_returns.SaleReturnTests.test_paid_line_values_preserved_with_positive_and_negative_document_rounding sales_tests.test_returns.SaleReturnTests.test_combined_return_and_full_correction_preserve_originals_and_match_cash finance_tests.test_journals.JournalTests.test_runtime_executes_complete_posting_and_reversal_but_cannot_mutate_history --verbosity 2 --noinput --failfast
26/26 passed in444.838s on disposable native PostgreSQL16 optics-rebuild-portable-pg-20261114 label opening-post-20261116,512MB shm/no host port.13 new opening+13 retained review/setup/return/manual-JE cases. Exact positive/zero source/pool lines and dedicated JE, atomic correction/resume/new opening and historical replay/content conflict. Independent connection same-key/competing openings and same-key correction; injected audit/journal/completion failure rolls back source/lines/JE/counter/fence. Owner/accountant/superuser/unknown/tenant/ownership and live branch denial precede source lookup; changed actor cannot recover key. SQL orphan/immutable/late lines, active raw/service stock/setup denial, tracked position/movement fence and other unvalued branch works. Restricted DB role positively posts/corrects with append-only sources; additive guards preserve stock/setup and public absence. Frozen current readiness hides setup forms, generic JE reverse denied in core/HTTP; original cost/account snapshots preserved after account disable. Existing cost-setup downgrade test now restores latest guards; original stage checks retained. T158/T159 failures and earlier9-case iteration kept separately, not counted twice.
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_opening_posting.OpeningPostingTests.test_sql_immutable_orphans_mismatches_and_late_lines inventory_tests.test_opening_posting.OpeningPostingTests.test_tracked_pool_freezes_positions_and_movement_but_other_branch_stays_operational inventory_tests.test_opening_posting.OpeningPostingTests.test_restricted_runtime_can_post_correct_but_not_edit_sources inventory_tests.test_opening_posting.OpeningPostingTests.test_zero_opening_and_correction_are_sources_without_fake_journal inventory_tests.test_opening_posting.OpeningPostingTests.test_additive_guards_preserve_existing_stock_setup_and_public_absence finance_tests.test_journals.JournalTests.test_void_unused_period_releases_range_but_referenced_history_blocks_void sales_tests.test_returns.SaleReturnTests.test_paid_line_values_preserved_with_positive_and_negative_document_rounding --verbosity 2 --noinput --failfast
7/7 passed in113.762s after final explicit lot/variant lineage and used-period guard additions, raw forged actor/setup/quantity/total controls, and zero-period void denial before/after correction. Confirms independently restricted runtime can still post/correct, migration uninstall/reinstall preserves existing data, unused periods still void, and negative rounding source guards retained. Adds1 retained distinct case;6 reruns do not increase count. Final model migration check has no drift. Suites ran sequentially on the same disposable database.
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-browser-qa.ps1 run test-browser -k CostOpeningBrowserTests -k CostSetupBrowserTests --failfast
4/4 Chromium cases passed85.581s on separate disposable PostgreSQL512MB shm/loopback55434.2 new frozen-state cases: real synthetic core source/JE, owner and independent accountant see freeze notice without config/block/manual-JE reverse; desktop1440 and phone390 without JS.2 retained actual configure/block/read setup cases. Inspected6 new ignored frozen-owner/frozen-reader/journal desktop/phone screenshots; no body overflow, existing journal tables scroll horizontally on phone. These are read-state browser tests, not an opening approval UI. No successful source-write mock.
Distinct relevant cases31:27 PostgreSQL (13new/14retained),4 browser (2new/2retained). No whole-suite/CI/policy/SDK/provider rerun inferred.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrate-all
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run configure-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web (preserved8100 binding via OSM_REBUILD_WEB_PORT)
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
All exit0. Applied inventory0008/0009 and finance0013/0014 and runtime grants to independent rebuild configuration; latest web healthy8100 with retained volume. No real opening/config data seeded or public opening writer introduced. No legacy DB/files, old migrations, secrets/raw samples, dependency/lock or immutable permission template changes; no cleanup/deletions, inventory refresh or push.
Limits: posted opening is an intermediate FROZEN branch, not general valued daily operations. All quantity/reservation/position/movement/setup mutations blocked until source-aware adapters; correction restores unvalued operations. Source lines are immutable initial pools; no moving operating cost book/COGS/purchase writer enabled. Approval/correction UI and reconciliation remain next, M03/R11 open. Existing unvalued branches untouched. Actual acquisition totals/date/maps require review; zero requires reason, no fake journal. No production cutover, authenticated real-data manual acceptance, ZATCA/Waseel/SDK/provider or compliance claim.


Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Final governance checks passed2026-11-16, exit0: completion/dependency/evidence and negative controls;781 tracked legacy files,10 linked acceptance specifications and6 classification boundaries. No inventory refresh or cleanup. Static checks supplement the executed PostgreSQL/browser evidence above.

## T159 | failed
Task: R11
Step: R11-M03 expanded opening acceptance
Date: 2026-11-16
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_opening_posting inventory_tests.test_opening_review inventory_tests.test_cost_setup.CostSetupTests.test_additive_guard_migration_and_twenty_row_redacted_read_history inventory_tests.test_cost_setup.CostSetupTests.test_permissions_branch_withdrawal_unknown_tenant_superuser_and_accountant_readonly sales_tests.test_returns.SaleReturnTests.test_paid_line_values_preserved_with_positive_and_negative_document_rounding sales_tests.test_returns.SaleReturnTests.test_combined_return_and_full_correction_preserve_originals_and_match_cash finance_tests.test_journals.JournalTests.test_runtime_executes_complete_posting_and_reversal_but_cannot_mutate_history --verbosity 2 --noinput --failfast
Stopped7 cases in134.708s,6passed/1failed, exit1. HTTP test called outer TestCase client after fixture login replaced its own f.client; request was unauthenticated403. Fixed test to use the actual authenticated fixture client; no application/auth behavior changed, denial expectation retained. Prior9-case core iteration passed131.838s before expanded raw/HTTP/additive/browser acceptance; not final or counted twice. Separate4-case browser run passed85.581s with real independent authenticated sessions (recorded in final evidence).

## T158 | failed
Task: R11
Step: R11-M03 opening_cost_posting initial PostgreSQL acceptance
Date: 2026-11-16
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_opening_posting --verbosity 2 --noinput --failfast
Stopped after1 case in13.412s, exit1: PL/pgSQL unassigned record variable o conflicted with SQL alias o in active-opening lookup. Renamed SQL alias candidate; no source validation or assertion removed. Initial attempt not acceptance. Original financial validator extension explicitly retains sales0039 negative rounding fix.

## T157 | passed
Task: R11
Step: R11-M03 opening_cost_review only (ADR0070); opening_cost_posting/M03/R11 remain unfinished
Date: 2026-11-16
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context (allowlisted new service/tests copied to ignored app context)
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_opening_review inventory_tests.test_cost_setup.CostSetupTests.test_close_block_schedule_and_historical_replay_never_fall_back_or_activate inventory_tests.test_cost_setup.CostSetupTests.test_explicit_snapshot_optional_tax_mapping_and_no_valuation_or_stock_posting --verbosity 2 --noinput --failfast
10/10 passed in164.038s, exit0, isolated native PostgreSQL16 disposable server optics-rebuild-portable-pg-20261114 label opening-review-20261116 with512MB shm/no host port.8 new review cases+2 retained setup cases. Materialized full positive branch stock and physical tracking coverage; exact input totals and zero rationale, noncanonical/unknown/duplicate/missing/foreign/overflow rejection and empty branch denial. Current actor/company/date/config/period/quantity/reservation/version and tracked-only version mismatches reject; account disable/period close/latest block/future do not fall back. Scope/unknown/tenant/superuser/accountant/ownership and live owner branch withdrawal deny before stock/config queries. New receipt/reservation invalidates prior snapshot, independent current review succeeds, row order stable. No audit/JE/stock changes from reviews; proposed values do not use catalog price. Digest changes with intent but is not approval or persisted source. T156 failure retained; earlier attempts not counted twice. No new full-suite/CI/policy/browser or writer-concurrency acceptance claimed.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web (existing8100 binding preserved through OSM_REBUILD_WEB_PORT)
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
All exit0; no schema/dependency/permission/grant changes. Recreated healthy8100 retains existing volume; runtime restrictions, health/invalid-host, detached crypto and tenant-login smoke passed. No opening/config fixtures seeded, no new UI/HTTP endpoint or authenticated real-data acceptance. No legacy edits/deletions/DB, migration removal, secrets/raw provider files or push/remote change.
Limits: owner proposal review only, can_post/can_value false and source_persisted false. No persisted approval, opening source/pool/JE/correction or valuation activation. opening_cost_posting remains pending with all financial atomicity/concurrency/SQL/runtime and valued/unvalued compatibility gates; then UI/reconciliation. No ZATCA/Waseel/provider verification or compliance claim.500 positive balances/2000 positions bound is explicit; larger staged openings unsupported. Existing unvalued daily operations unchanged.


Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Final governance checks passed2026-11-16, exit0: dependency/completion/evidence and negative controls;781 tracked legacy files,10 linked acceptance specifications and6 classification boundaries. No inventory refresh or cleanup. These static checks supplement executed PostgreSQL cases.

## T156 | failed
Task: R11
Step: R11-M03 opening_cost_review initial acceptance (ADR0070)
Date: 2026-11-16
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_opening_review --verbosity 2 --noinput --failfast
8 cases ran in114.194s,7 passed/1 failed, exit1. Tracked-position stale-version fixture assigned version2, already the version produced by receive_stock, so it did not actually mutate the source. Changed fixture to increment current version using PostgreSQL F expression; stale-source assertion unchanged. No business behavior weakened. Before final rerun also required original setup period remain valid and added live owner branch withdrawal/restoration, quantity-change and value-row ordering evidence. Initial attempt is not acceptance.

## T155 | passed
Task: R11
Step: R11-M03 purchase_cost_setup_ui only (ADR0069); M03/R11 remain in_progress
Date: 2026-11-16
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_cost_setup_http inventory_tests.test_cost_setup.CostSetupTests.test_close_block_schedule_and_historical_replay_never_fall_back_or_activate inventory_tests.test_cost_setup.CostSetupTests.test_stored_recovery_actor_content_stale_version_and_live_owner_withdrawal --verbosity 2 --noinput --failfast
10/10 passed in135.988s on disposable native PostgreSQL16,512MB shm (8 new HTTP+2 retained core). Scoped index/session selection, configure/block/closed period/historical replay/current health, field/action/stale/key failures, forged authority, no JE/stock effects; GET materialization and redacted20-row history; owner/accountant/branch/admin/superuser/tenant-cookie/live withdrawal/ownership recovery boundaries before lookup. CSRF rejection and valid configure/block proved, no policy weakened. T153/T154 failed attempts retained separately.
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-browser-qa.ps1 run test-browser -k CostSetupBrowserTests --failfast
2/2 new Chromium cases passed in25.723s on independent disposable PostgreSQL with512MB shm. Desktop1440 and phone390 without JavaScript: real configure, block and independent accountant read-only session. Visually inspected all6 ignored cost-setup configured/blocked/reader desktop/phone screenshots; no body overflow. No successful write mock. Distinct relevant cases12,10 new/2 retained; not a full-suite/CI or policy rerun.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web (preserved existing8100 binding via OSM_REBUILD_WEB_PORT)
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
All exit0; no model/migration/dependency/role/grant change. Runtime rebuilt/recreated healthy8100, existing isolated volume retained; non-root/runtime grants, health/invalid-host, detached crypto and tenant-login smoke passed. No real configuration, opening or purchase fixture seeded; no authenticated runtime manual acceptance claimed.
Limits: setup only; can_post/can_value remain false. No opening ledger/JE, valuation/COGS/purchase posting, ZATCA/Waseel/SDK/provider verification or production activation. Next opening_cost_posting then opening UI/reconciliation, with date/value/stock version and valued/unvalued movement safeguards. No legacy edits/deletions, migration removal, raw provider files/secrets or remote changes/push.


Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Final checks passed2026-11-16, exit0: plan/dependency/evidence/negative controls;781 tracked legacy files,10 linked acceptance specifications and6 boundaries. No inventory refresh or deletion. Static checks supplement actual PostgreSQL/browser evidence.

## T154 | failed
Task: R11
Step: R11-M03 purchase_cost_setup_ui PostgreSQL rerun
Date: 2026-11-16
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_cost_setup_http inventory_tests.test_cost_setup.CostSetupTests.test_close_block_schedule_and_historical_replay_never_fall_back_or_activate inventory_tests.test_cost_setup.CostSetupTests.test_stored_recovery_actor_content_stale_version_and_live_owner_withdrawal --verbosity 2 --noinput --failfast
Stopped after8 cases in117.606s, exit1 (7 passed,1 failed): cross-tenant cookie-injection test reused the same Django Client cookie jar for B, whose empty session response removed A's cookie before a later navigation assertion. Isolated copied-cookie attack in a separate Client and added an explicit A-page200 assertion before live branch withdrawal, so subsequent denial proves lost branch access rather than lost authentication. No middleware, policy or application permission changed. Remaining core regressions had not run in this failed attempt.

## T153 | failed
Task: R11
Step: R11-M03 purchase_cost_setup_ui initial acceptance (ADR0069)
Date: 2026-11-16
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_cost_setup_http --verbosity 2 --noinput --failfast
Stopped after2 cases in27.569s, exit1 (1 passed,1 failed): ownership-recovery test compared AuditEvent count across an intervening successful login, which legitimately adds one authentication audit. Fixed test to assert no effects after old-owner denial, then capture a separate baseline after new-owner login before the denied replay. No audit disabled or authorization assertion removed.
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-browser-qa.ps1 run test-browser -k CostSetupBrowserTests --failfast
Stopped after1 case in15.407s, exit1: configure/block date fields had duplicate accessible names. StyledForm copied initial labels into aria-label before BlockForm changed its visible labels. Updated block date/reason aria-label to the actual separate labels; browser selector/assertion kept strict. Initial attempts are not acceptance. Added saved-period display, explicit current account/period review messages and scoped session-branch default before final rerun.

## T152 | passed
Task: R11
Step: R11-M03 purchase_cost_setup_core only (ADR0068); M03/R11 remain in_progress
Date: 2026-11-16
Command: copy allowlisted changed model/service/migrations/policy/labels/grants/tests to ignored portable-linux-context/app; docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_cost_setup --verbosity 2 --noinput --failfast
12/12 new native PostgreSQL cases passed in164.310s, exit0. Disposable PostgreSQL16 optics-rebuild-portable-pg-20261114 label cost-setup-20261116,512MB shm/no host port/synthetic credentials. Explicit immutable branch/moving-average/account/period snapshots, optional input-VAT mapping without recoverability, configured_unposted status and can_post/can_value always false. Strict version/date/UUID/method/state/code/account role/distinctness/cash/group/ancestor/period denial; no journal/movement/stock balance or version effects. Current account/period changes invalidate readiness; blocked/latest future never falls back, old exact authorized intent replays despite newer config/closed period. Owner explicit configure and accountant scoped cost.read+ledger.read without configure; branch withdrawal/unknown/tenant/admin/superuser and ownership withdrawal deny before source lookup, new actor key conflict. Independent same-key and competing-version connections; audit fault rollback. SQL rejects immutable edits/deletes, gaps, wrong role/lineage/closed period and any snapshot/source mismatch. Independently restricted runtime role positively configures/blocks/reads and cannot update/delete source; additive0007 guard migration preserves existing0006 snapshot and other stock/accounting records, no public cost table. Materialized21/20 history redacts actor/reason/keys and reading never writes.
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_billing.BillingPreparationTests.test_setup_history_replay_blocking_dates_and_failure_rollback sales_tests.test_billing.BillingPreparationTests.test_incomplete_reservation_and_inactive_account_ancestor access_tests.test_access.AccessTests.test_owner_can_delegate_company_wide_accounting_and_recover_own_account access_tests.test_access.AccessTests.test_role_permission_state_not_cached_across_requests --verbosity 2 --noinput --failfast
4/4 affected billing/access regressions passed in59.118s, exit0 on same disposable server after previous suite fully ended; no simultaneous suites shared database.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-policy
50/50 pure cases passed in0.004s, exit0:1 new all-role cost configure/read/scope matrix+49 retained. Company owner configures, owner/accountant cost.read requires branch resource and current membership; other roles get no implied grant. Pure policy does not substitute for database/session proof.
Distinct relevant cases66 (16 PostgreSQL,50 policy),13 new/53 retained. No failed test attempts in this task, no whole-suite/CI/browser claim. Core has no HTTP endpoint or setup page yet; CSRF/phone/browser acceptance belongs to purchase_cost_setup_ui, not this evidence.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
All exit0; no system issue, schema drift or dependency/lock change. Only forward inventory0006/0007 plus reviewed explicit immutable cost actions/accountant read and table/function grants; existing applied migrations untouched.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrate-all
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run configure-runtime
Command: preserve actual OSM_REBUILD_WEB_PORT; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web; restore process variable
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
All exit0. Applied tenant inventory0006/0007 and refreshed privileges, rebuilt healthy8100 preserving independent volume/binding. Non-root/secret exclusion/live/ready/invalid-host/tenant-login/runtime privilege and detached crypto checks passed. No runtime configuration, opening amounts or stock/financial fixture seeded or actual authenticated cost workflow executed. No value pool/opening/COGS/purchase posting/financial activation or provider/fiscal evidence from setup; input-tax mapping is not a tax conclusion. Source-aware valued-stock/opening writer/UI/reconciliation remain required. No legacy DB/files, deletion, push, remote change or hosted CI.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Passed2026-11-16 after evidence/task updates: dependency/completion/negative checks,781 tracked legacy files/10 linked specifications/6 boundaries. No inventory refresh or deletion. Exact disposable QA container ID and cost-setup-20261116 ownership label verified before stop; runtime/legacy containers and volumes retained. Staged scope/local-secret scan required before local commit.

## T151 | passed
Task: R11
Step: R11-M03 cost_policy_contract only (ADR0067); M03/R11 remain in_progress
Date: 2026-11-16
Command: read README.md, PLAN.md, STATUS.json, R11_CHECKLIST.md, ADR0065, ACCESS_MODEL.md/ACCESS_VERIFICATION.md, inventory StockBalance/tracking and finance account/billing setup boundaries
User explicitly selected moving weighted average. No old average_cost/sale price/unknown runtime stock value imported or assumed; opening dates/approved values and explicit account mappings remain future configuration. Split M03 into cost policy, setup core/UI and opening writer/UI/reconciliation; only arithmetic contract is accepted by this entry.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run manage-migration test inventory_tests.test_costing --verbosity 2 --noinput
10/10 passed in0.066s, exit0 on Windows. Plain unittest cases; Django reported skipping unused default database. Actual integer-halalah arithmetic: explicit opening/receipt reweighting, immutable pools, sequential partial issues carrying halalah residuals and full exhaustion, old issue-cost return after changed current average, cumulative partial-return closure, value carried between two pools, explicit zero vs unknown, strict canonical money/int input, overflow/negative/zero/excess quantity, exact correction refusal for unavailable or stranded value, independence from low Decimal precision and displayed six-decimal averages. Exhaustive small-pool issue/return conservation over quantity1–20/value0–50 halalah. Cost helper never authorizes, chooses tracking or writes models/ledger.
Command: copy inventory/costing.py and inventory_tests/test_costing.py to ignored allowlisted portable-linux-context/app; docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run python -m unittest inventory_tests.test_costing -v
Same10/10 passed in0.081s, exit0 on native Linux Python.10 distinct new pure cases, repeated across two platforms, not20. No PostgreSQL/SQLite/permission/session/concurrency/posting verification claimed or required for this permissionless arithmetic-only module. No disposable database or network/provider call; container --rm exited after tests. Later setup/opening writers must prove their own real PostgreSQL and browser acceptance.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Both exit0, system clean/no schema drift. New helper and tests only; default PDM inventory_tests discovery includes them. No model/migration/role/dependency/lock/runtime image/data changes. Existing healthy supplier runtime remains unchanged; no valuation/COGS activation or old financial/stock history rewrite. No new manual workflow, compliance or hosted CI evidence.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Passed2026-11-16 after acceptance/state updates: dependency/evidence/negative checks and781 legacy files/10 linked specifications/6 boundaries; no inventory refresh or deletion. R11-M03 stays in_progress with setup/opening milestones pending, next_work records outstanding configuration and financial verification. Staged scope/local-secret scan required before local commit; no push.

## T150 | passed
Task: R11
Step: R11-M02 supplier directory, immutable permissions and workspace (ADR0066)
Date: 2026-11-16
Command: copy allowlisted changed application/tests/templates to ignored portable-linux-context/app; docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test suppliers_tests.test_suppliers access_tests.test_access.AccessTests.test_owner_can_delegate_company_wide_accounting_and_recover_own_account access_tests.test_access.AccessTests.test_role_permission_state_not_cached_across_requests workspace_tests.test_workspace.WorkspaceTests.test_admin_cannot_change_owner_email_or_select_more_powerful_role --verbosity 2 --noinput --failfast
11/11 passed in256.745s, exit0:8 new real PostgreSQL supplier cases+3 affected access/workspace regressions. Disposable PostgreSQL16 optics-rebuild-portable-pg-20261114 label supplier-20261116,512MB shm/no host port/synthetic credentials. Normalize tenant-unique immutable code, deactivate/reactivate and full immutable history/version, exact request recovery after later edits, changed key payload/stale version/invalid fields/duplicate denial; no JournalEntry/StockMovement effects. Independent concurrent same-key and competing-version connections; audit failure rollback. Raw SQL stable identity/revision immutability/orphan header and missing current revision rejected; actual restricted NOLOGIN role can create/edit but cannot update identity/delete header/mutate revisions. Additive0002 guard migration preserves preexisting supplier snapshot and owner identity; no public supplier table. Owner/company accountant/read-only, branch/companyadmin/superuser denial, live company-role revocation, company identity deliberately survives branch membership removal, A owner denied in B and B owner can reuse same code in its own schema. HTTP GET-only details/no read writes, reason hidden,22 supplier rows paged20/2 and21 revisions paged20/1/search, authenticated CSRF denial plus valid create, denied edit without CSRF. T148 retains original failed fixture.
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-browser-qa.ps1 run manage-migration test suppliers_tests.test_suppliers.SupplierTests.test_stored_write_recovery_rechecks_ownership_and_actor_before_lookup --verbosity 2 --noinput --failfast
1/1 additional new PostgreSQL case passed in56.306s, exit0 on Windows Python against the separate loopback55434 disposable supplier-browser-20261116 server. Actual transfer_ownership removes original owner's supplier authority; stored save recovery denies before any supplier lookup even with is_superuser=True. New owner cannot reuse old actor's request key; no extra revision/header. This is a database service test through the isolated wrapper, not a browser case. Never ran simultaneous suites on the same database.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-policy
49/49 pure cases passed in0.007s, exit0:1 new all-role supplier read/manage matrix plus48 existing. Initial48/0.006s preceded new case and is not additional unique coverage. Owner both, company accountant read only; no default grants to branch or company-admin roles. Pure policy does not prove DB/session isolation.
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-browser-qa.ps1 run test-browser -k SupplierBrowserTests --failfast
Initial2/2 passed in74.448s; final2/2 passed in76.718s, exit0 after supplier-scoped checkbox alignment and button variants. Actual Windows Chromium1248 and separate disposable PostgreSQL16 label supplier-browser-20261116,512MB shm/loopback55434. Desktop1440 and phone390 no-JS: create normalized supplier without mandatory personal/tax identifier, edit/deactivate, retained versions, independent company accountant login with no edit link, search inactive record. Six final ignored supplier-form/detail/reader-{desktop,phone}.png screenshots visually reviewed; no body overflow. Successful writes real, no business posting stubs. Distinct accepted cases63 (12 PostgreSQL,49 policy,2 browser),12 new/51 retained; subsets/reruns and failed T147-T149 not summed as passes. No global-suite/CI claim.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
All exit0; no migration drift/dependency/lock change. PDM default test command now includes suppliers_tests. New tenant-only app, suppliers0001/0002 and runtime grants; immutable existing role names retained, only reviewed supplier actions added.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrate-all
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run configure-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: preserve actual OSM_REBUILD_WEB_PORT; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web; restore process variable
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Final all exit0, healthy8100 with independent data volume/binding preserved. Applied tenant supplier migrations and refreshed privileges; T149 startup failure fixed by allowlisting only new supplier app in Docker, keeping secrets/tools/test artifacts excluded. Non-root/live/ready/invalid-host/tenant login/runtime privileges/detached crypto checks passed. No real authenticated supplier workflow or fixture seeded in runtime, no financial/stock/legacy data changes, deletions, provider calls, push or hosted CI. Supplier tax reference is text, not registration/recoverability/compliance proof. Official R13 gates unchanged; R11-M03 valuation/opening decisions next and R11 stays in_progress.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Passed2026-11-16 after completion/evidence updates;781 tracked legacy files/10 linked specifications/6 boundaries, no inventory refresh or deletion. Two owned disposable QA containers stopped only after exact ID/optics-rebuild.qa label checks; independent runtime database/volume and unrelated containers retained. Staged scope and local-secret scan required before local commit.

## T149 | failed
Task: R11
Step: R11-M02 local Docker packaging
Date: 2026-11-16
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: preserve actual OSM_REBUILD_WEB_PORT; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web; restore process variable
Build succeeded but web exited1 at startup, ModuleNotFoundError: suppliers. Existing explicit .dockerignore allowlist excluded the new tenant application, while settings referenced it. Added only suppliers/ and suppliers/** to the allowlist; tests/tools/secrets stay excluded. Supplier migrations and grants had applied successfully to the independent rebuild database; no data reset or volume change. Runtime acceptance remains failed until rebuilt image/startup/runtime/smoke checks pass. Core/browser/policy results are separate and do not erase this failed packaging attempt.

## T148 | failed
Task: R11
Step: R11-M02 supplier PostgreSQL acceptance first attempt
Date: 2026-11-16
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test suppliers_tests --verbosity 2 --noinput --failfast
Stopped after6 cases in147.882s, exit1: five passed, cross-tenant duplicate-code fixture attempted to use company A owner UUID inside company B and correctly received PermissionDenied. Fixed fixture to assert this denial first and resolve company B owner before testing tenant-local duplicate code. No authorization check weakened. Later runtime/SQL cases had not run; first attempt is not acceptance.

## T147 | failed
Task: R11
Step: R11-M02 supplier directory (ADR0066), initial static check
Date: 2026-11-16
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Initial invocations failed during URL import: a local helper wrote newly inserted Arabic labels using Windows default encoding, producing non-UTF8 bytes in workspace/labels.py. Restored this file from the current committed bytes and reapplied only intended labels through UTF8 patch; repeated both commands passed (system clean/no migration drift). No schema/database reset or weakened check. Functional acceptance remains separate; this failure is retained.

## T146 | passed
Task: R11
Step: R11-M01 source review and staged acceptance plan only (non-functional discovery task, ADR0065)
Date: 2026-11-16
Command: read docs/rebuild/README.md, PLAN.md, STATUS.json, DISCOVERY.md, ACCEPTANCE.md, OPEN_QUESTIONS.md, SCENARIOS.json, ACCESS_MODEL.md and ADR0005/0056/0064; inspect source anchors listed in ADR0065 via rg and Get-Content
Reviewed actual source contents: legacy supplier customer subtype/mandatory personal identifier, purchase/return_purchase invoice labels/due date, Payment.save side effect and average_cost/update_average_cost. Existing receive_stock handles quantities/tracking without cost/JE/payable; quote_price supports wholesale with scoped customer/branch/general and quantity priority, tax-exclusive SAR; JournalEntry source guards and immutable role policy remain required. These are read-only findings, not successful execution of legacy code or proof of procurement behavior. User explicitly chose combined invoice+goods receipt only; removed planned independent receiving/matching from milestone titles and recorded Q15. Q16 valuation/opening, Q17 supplier funding and Q18 credit exposure decisions are deferred to their functional writers, not guessed.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-policy
48/48 existing pure policy cases passed in0.008s, exit0. No role/action change in this task; no new supplier authorization/database/session isolation proof claimed. M02 must execute PostgreSQL/HTTP/CSRF/browser failure and permission acceptance before it can complete.
Command: python rebuild/.tools/check_r11_discovery.py
Passed: eight actual referenced source anchors exist and nine R11 milestones have prior-only dependencies; only M01 complete, all functional slices pending. Ignored local read-only helper checks the eight source/anchor pairs in ADR0065 and STATUS.json topology; no business tests or functionality implied. No generated provider contract, supplier model, financial/stock posting or new operational tests introduced.
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
All passed2026-11-16 after evidence update: dependency/evidence/negative checks,781 legacy files/10 linked acceptance specifications/6 boundaries, diff clean. M01 acceptance is a reviewed source-backed plan only, not ERP feature acceptance. No runtime/database/migration/dependency/legacy changes, deletions, provider calls, deployment, push or hosted CI; R11 remains in_progress, M02 supplier directory next.

## T145 | passed
Task: R10
Step: R10-M07 complete_local_cash_sale (ADR0064), local R10 closure under ADR0056
Date: 2026-11-16
Command: copy new allowlisted test to ignored portable-linux-context/app; docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_local_cash_sale --verbosity 2 --noinput --failfast
Initial2026-11-15:16/16 passed in266.405s, exit0 (2 new composed service cases plus14 unchanged billing regressions discovered through direct TestCase import). Changed fixture import to module alias to avoid duplicate suite discovery; added exact source movement/return JE/cash account assertions. Final2026-11-16:2/2 passed in50.093s, exit0. Real disposable PostgreSQL16 optics-rebuild-portable-pg-20261114, label local-sale-20261115,512MB shm/no host port/synthetic credentials. Source path starts with customer+prescription without image, gross115 quantity2, line10% then document10% -> net162/VAT24.30/payable186.30. Confirms stock reservation2; rejects default fiscal source creation without writes before isolating only existing _require_activation in test preparation. Actual invoice/JE/payment/stock/return writers not mocked. Unpaid/part-paid delivery and overpayment denied without effects; payments50+136.30 and replay, partial/full delivery, return93.15/correction/new return, exact original delivery line/variant/branch stock movement and JE source, final stock1/reserved0, cash193.15 including opening100, AR0/revenue credit81/VAT credit12.15 and six balanced source JEs. Close/reconciliation matched. Separate later-shift return leaves original close286.30 unchanged, later close6.85 matched; closed-shift return denied, revoked branch prevents stored payment recovery and shift read without effects. Financial snapshot has no clinical/customer payload. Restricted-runtime/concurrency/SQL source guarantees remain evidenced by T128/T136/T142/T144, not claimed rerun by these two cases.
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-browser-qa.ps1 run test-browser -k LocalCashSaleBrowserTests --failfast
Initial2026-11-15:2/2 passed in42.387s; final2026-11-16 after fixture import alias:2/2 passed in59.670s, exit0. Actual Windows Chromium1248 with separate disposable PostgreSQL16 optics-rebuild-payment-browser-pg loopback55434,512MB shm/label local-sale-browser-20261115. Customer page to inclusive pricing/line+document discounts/order save+confirmation through real UI, then explicitly named test-only financial source bridge with default activation rejection, then actual partial/full cash payment, full delivery, partial resalable return/refund93.15 and shift close193.15 with saved count and linked-ledger matching. Desktop1440 and phone390 without JavaScript, no body overflow; order table remains horizontally scrollable within panel on phone. Four final ignored screenshots local-sale-order/closed-{desktop,phone}.png visually inspected. This browser cycle does not exercise prescription or return correction UI; service cycle covers prescription/correction, and T144 retains correction UI acceptance.
Distinct relevant coverage18 (16 PostgreSQL including14 billing regressions +2 browser),4 new/14 retained. Repeated new2+2 cases are not summed again. No whole-suite/hosted CI claim. No failed business tests in this task; direct imported-case discovery was corrected without weakening assertions.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Both exit0 on2026-11-16: no system issues or migration drift. Test/docs-only task; no application, model, migration, grants, role templates, dependency or runtime image changes. No legacy files/database, media, secrets or deletions touched.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Both exit0 on2026-11-16 for existing healthy8100 runtime, volume/binding unchanged. Runtime read/no directory write/schema creation, non-root/secret exclusion, live/ready/invalid host, existing tenant login and detached two-curve checks passed. No actual authenticated runtime workflow seeded or executed, no new deployment/issuer trust.
Limits: local R10/M07 acceptance complete, with explicit fiscal fixture gap. Actual new invoice creation/credit-note/submission through HTTP remains closed under R13; this does not enable uninterrupted manual production checkout or prove ZATCA/Waseel compliance. Online-first, physical devices remain deferred. R11 discovery/milestone planning next; no push/remote change or provider call.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Passed2026-11-16 after completion/evidence updates: dependency/evidence/negative checks and781 legacy files/10 linked specifications/6 boundaries. No inventory refresh or deletion. Stopped only the two disposable QA containers after exact IDs and optics-rebuild.qa labels matched; retained runtime/legacy containers and volumes. Staged scope/local-secret scan required before local commit.

## T144 | passed
Task: R10
Step: R10-M07 return_posting_ui and linked_partial_returns (ADR0063); M07/R10 remain in_progress
Date: 2026-11-15
Command: copy changed allowlisted application files/tests/templates to ignored portable-linux-context/app; docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_return_approval_http sales_tests.test_return_review_http sales_tests.test_returns.SaleReturnTests.test_partial_multiple_returns_lifo_and_replay_keep_prefix_totals sales_tests.test_returns.SaleReturnTests.test_replay_after_closed_shift_and_permissions_rechecked sales_tests.test_returns.SaleReturnTests.test_correction_replay_after_closed_shift_and_child_journal_key_conflict --verbosity 2 --noinput --failfast
18/18 passed in287.381s, exit0:10 new real PostgreSQL HTTP approval/correction cases,5 review regressions,3 existing core replay/LIFO cases. Isolated disposable PostgreSQL16 optics-rebuild-portable-pg-20261114, label return-approval-ui-20261115,512MB shm/no host port/synthetic credentials. Review has no ERP write; actual signed preview to atomic stock/JE/cash return, forged POST prices/actor/source ignored, explicit confirmation/reason/eligible shift and signature/actor/expiry/stale-version denial. Intervening return requires fresh review, optional core expected_version rechecked under fence, absent version retains historical fingerprints. Exact request recovery after correction/closed shift and changed-reason denial, full correction confirmation/LIFO and no correction-of-correction. Live branch withdrawal/superuser/tenant/unknown denial before cash queries, readonly role history/detail with no ledger queries without ledger.read,21 records paginated20/1, GET-only details/no write and authenticated CSRF denials plus valid posts. Successful financial/stock posting real, only pre-existing fiscal invoice fixture gate isolated. T143 retains failed fixture invocation; no missing/empty suite counted as pass. Existing T142 zero/mixed/tracked/period/cash/concurrency/SQL proof retained, not rerun by this UI group.
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-browser-qa.ps1 run test-browser -k ReturnApprovalBrowserTests --failfast
2/2 passed in38.104s, exit0. Actual Chromium1248 on Windows with distinct PostgreSQL16 optics-rebuild-payment-browser-pg loopback55434,512MB shm/label return-approval-ui-browser-20261115. Desktop1440 and phone390 without JavaScript: real full cash payment230, delivery2, signed review/explicit approval/refund115, correction receipt115, original marked corrected and shift cash330 matching JE movement. No body overflow/audit-reason disclosure. Six ignored screenshots (review approval/detail/cash matching at both sizes) visually inspected; no correction-form screenshot claimed.
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-browser-qa.ps1 run test-browser -k ReturnReviewBrowserTests --failfast
2/2 retained browser regressions passed in33.484s, exit0. No simultaneous suites shared a database. Unique accepted relevant cases22 (18 PostgreSQL+4 browser),12 new/10 retained; earlier unretained output and T143 failed/empty attempts not counted.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Both exit0, no system issues/no schema drift. No new migrations, grants, roles, dependencies, legacy files/DB or deletions.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: preserve actual OSM_REBUILD_WEB_PORT binding; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web; restore process variable
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
All exit0, healthy8100 with independent volume/binding retained; runtime privileges, non-root/secrets exclusion, ready/live/invalid-host and tenant login plus two-curve detached check passed. No authenticated runtime sale fixture, actual deployment crypto trust, physical cash/printer/manual acceptance or fiscal issuance/submission claim.
Limits: fully paid single-register cash invoice and resalable goods only, current original-register custody/cash/open period, latest-active-return correction with stock still available. UI accepts local accounting return, not an issued fiscal credit note. Official gates/SDK T069 and provider issues remain R13; full end-to-end local-sale acceptance remains next. No push/hosted CI or production release.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
All passed2026-11-15 after task/evidence updates; discovery781 legacy files/10 linked specifications/6 boundaries, no inventory refresh or deletion. Exact two owned disposable QA container IDs and optics-rebuild.qa labels verified before docker stop; no runtime/legacy database or volume stopped/deleted. Staged scope/local-secret scan recorded before local commit; no push.

## T143 | failed
Task: R10
Step: R10-M07 return_posting_ui (ADR0063)
Date: 2026-11-15
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_return_approval_http sales_tests.test_return_review_http --verbosity 1 --noinput --failfast
Stopped after8 tests in164.114s, exit1:7 passed, role-withdrawal fixture errored because revoke_role accepts assignment_id, not user_id/role_code/branch_id. Fixed fixture to resolve the existing RoleAssignment and revoke through the real service; no authorization implementation/assertion weakened. This attempt is not acceptance.
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-browser-qa.ps1 run test-browser -k 'ReturnApprovalBrowserTests or ReturnReviewBrowserTests' --failfast
Selector mistake: Django -k treats this as a substring, selected0 cases (NO TESTS RAN). Not a passing verification even though command exited0. Reran each class explicitly; results recorded separately. Earlier unretained terminal output from initial native/browser attempts could not establish complete outcomes, so not counted as passes; waited for those processes to end before rerunning on the isolated servers.

## T142 | passed
Task: R10
Step: R10-M07 return_posting_core (ADR0062); linked_partial_returns remains in_progress
Date: 2026-11-15
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_returns --verbosity 2 --noinput --failfast
Initial10/10 passed in165.726s, exit0 before paid-line policy correction/0039; baseline atomic return/stock/cash/JE, LIFO/counters/replay/permissions/restricted runtime/additive preservation. Not final evidence for later small-rounding/tracked/zero cases; repeated in final group below. Failed T139–T141 retained separately.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run manage-migration test sales_tests.test_return_values --verbosity 1 --noinput
9/9 pure Windows cases passed in0.003s after correction preserving each frozen requested_gross. Net/VAT/cash use quantity prefixes and derived signed rounding, closing exactly; regression rejects shifting a halalah from one paid line to another. These9 repeat natively below, not additional distinct cases, not a DB/fiscal proof.
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_returns.SaleReturnTests.test_paid_line_values_preserved_with_positive_and_negative_document_rounding --verbosity 2 --noinput --failfast
1/1 passed in13.161s after0039 correction: actual positive/negative rounding invoice+payment+two partial returns/corrections, each cash credit equals saved gross. Pre-existing negative invoice guard now permits balanced ledger totals = payable+max(-rounding,0), AR stays payable. Target repeated in final group, not counted twice; T069 SDK/official credit-note issues remain unresolved.
Command: copy final return/models/services/readers/guards/role/migrations/tests to ignored allowlisted QA context; docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_returns sales_tests.test_return_values sales_tests.test_return_review_http sales_tests.test_payments.CashPaymentTests.test_runtime_grants_and_additive_migration_preserve_invoice sales_tests.test_payments.CashPaymentTests.test_refund_in_new_shift_preserves_original_close_and_cash_floor finance_tests.test_journals.JournalTests.test_runtime_executes_complete_posting_and_reversal_but_cannot_mutate_history sales_tests.test_reconciliation.ShiftReconciliationTests.test_cashier_has_no_ledger_queries_and_grant_is_explicit sales_tests.test_reconciliation.ShiftReconciliationTests.test_count_variance_approval_and_frozen_account_window sales_tests.test_delivery_http.SaleDeliveryHttpTests.test_correction_permission_confirmation_replay_and_source_history --verbosity 2 --noinput --failfast
Final39/39 passed in519.117s, exit0:19 new PostgreSQL return cases+11 affected PostgreSQL regressions+9 pure allocation cases. Isolated disposable PostgreSQL16 optics-rebuild-portable-pg-20261114 (label return-core-20261115,512MB shm/no host port/synthetic credentials). Actual full/partial/multiple/zero stock/non-stock/lot/serial returns and exact JE+cash/statement effects; resalable expiry denial; full single-register payment/mixed-register/period/custody/cash denial; idempotency/closed-shift correction replay/child-key conflict; independent same-key and competing return/correction serialization; audit/movement failure rollback including JE counter; immutable original/payment/delivery/invoice/generic-JE source fences; SQL orphan/wrong valuation/missing movement/late line/edit/raw source reversal rejection; independently restricted runtime positive write+update denial, additive original-history preservation/public absence. Original closed counts remain215 while later payout shift85/correction shift125; linked cash ledger matches and no ledger queries for cashier. Read/review now derives active prior quantities/net cash, returned item count and correction-link hiding. Successful stock/financial posting real, only pre-existing fiscal fixture gates isolated. No simultaneous suites shared native DB; no whole global-suite claim.
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-browser-qa.ps1 run test-browser -k SaleReturnBrowserTests --failfast
Initial2/2 passed in44.237s; repeated after0039 on final schema, final2/2 passed in49.048s, exit0. Actual Windows Chromium1248 and distinct disposable PostgreSQL16 loopback55434 optics_rebuild_cash_browser (label return-core-browser-20261115,512MB shm/synthetic credentials). Seed real source/payment/delivery/partial combined return only in test fixture, then actual desktop1440 and phone390 no-JS cash statement shows return payout, expected215 and linked ledger match, no audit-reason disclosure/body overflow; original-delivery correction link hidden while partial-return review remains available, next preview115 reflects actual prior return. Two ignored screenshots visually inspected. No approval UI exists yet and no authenticated real-data/manual/printer acceptance implied.
Unique accepted coverage41 (30 PostgreSQL,9 pure,2 browser),22 new/19 retained; earlier10/1/9/2 subsets repeated, not summed. Current scope fully paid single-register cash invoice/resalable goods; mixed or partly refunded original payments denied, explicit original rounding account required if needed. Last-active-return correction only, stock must remain available. No public return writer/fiscal credit note/provider/SDK/hosted CI proof; M07/R10 remain open for approve/correct UI and complete local sale.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Both exit0, system clean/no migration drift. Only additive new sales0037–0039/finance0012/inventory0005, existing applied0007 unchanged. No dependency/role-template/legacy file/database changes or deletions.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrate-all
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run configure-runtime
Command: preserve actual OSM_REBUILD_WEB_PORT; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web; restore process variable
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
All exit0. New schema/grants applied to independent rebuild tenant; existing volume and8100 binding retained. Restricted DDL/directory, non-root/excluded artifacts/live/ready/invalid host/tenant login and detached crypto smoke passed. No financial/return fixture seeded into runtime, actual authenticated manual acceptance or fiscal activation. QA cleanup only after exact container ID+label verification; no push/production release.


Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Passed2026-11-15 after core completion and next UI task recorded. Dependency/evidence guards and negative controls passed;781 tracked legacy files/10 source-linked acceptance specs/6 boundaries unchanged. No inventory refresh/deletion; whitespace clean (line-ending notices only). These static checks supplement executed database/browser evidence.
Command: python rebuild/.tools/check_staged_audit.py
Passed:38 explicitly staged source/documentation files, ignored-artifact/scope and local-secret scan clean.


## T141 | failed
Task: R10
Step: R10-M07 return_posting_core forward guard replacement
Date: 2026-11-15
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_returns.SaleReturnTests.test_paid_line_values_preserved_with_positive_and_negative_document_rounding --verbosity 2 --noinput --failfast
Failed1/1 during tenant migration in5.508s. New0039 extraction included an already-existing trigger function, causing DuplicateFunction sales_validate_invoice. Corrected extraction boundary to replace only sales_assert_invoice and finance_validate_journal. No invoice/return case passed; disposable test DB only, runtime untouched. Original applied0007 preserved.

## T140 | failed
Task: R10
Step: R10-M07 return_posting_core signed-rounding regression
Date: 2026-11-15
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_returns sales_tests.test_return_values sales_tests.test_return_review_http sales_tests.test_payments.CashPaymentTests.test_runtime_grants_and_additive_migration_preserve_invoice sales_tests.test_payments.CashPaymentTests.test_refund_in_new_shift_preserves_original_close_and_cash_floor finance_tests.test_journals.JournalTests.test_runtime_executes_complete_posting_and_reversal_but_cannot_mutate_history sales_tests.test_reconciliation.ShiftReconciliationTests.test_cashier_has_no_ledger_queries_and_grant_is_explicit sales_tests.test_reconciliation.ShiftReconciliationTests.test_count_variance_approval_and_frozen_account_window sales_tests.test_delivery_http.SaleDeliveryHttpTests.test_correction_permission_confirmation_replay_and_source_history --verbosity 2 --noinput --failfast
Stopped after8 cases in132.511s (7 passed,1 error), not a passing37-case suite. Tiny negative-rounding invoice fixture exposed pre-existing0007 guards comparing invoice payable with total ledger debits/credits. For negative rounding, both ledger totals are payable+abs(negative rounding); source receivable remains payable. Fixture failed before return posting. Added forward0039 correcting both invoice-assert and extended journal-source predicates, preserving historical migrations. This is local ledger correctness, not resolution of SDK T069/official negative-rounding compatibility. Isolated PostgreSQL only, no runtime migration yet.

## T139 | failed
Task: R10
Step: R10-M07 return_posting_core SQL execution
Date: 2026-11-15
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_returns.SaleReturnTests.test_combined_return_and_full_correction_preserve_originals_and_match_cash --verbosity 2 --noinput --failfast
Failed1/1 in14.266s: new unapplied0038 SQL used alias t colliding with unassigned PL/pgSQL record t in custody lookup. Tenant migrations compiled but first combined writer correctly failed/rolled back; not a passing posting test. Renamed SQL table alias to h, retained failure. Disposable PostgreSQL16 only; runtime/legacy DB untouched.

## T138 | passed
Task: R10
Step: R10-M07 return_review (ADR0061), linked_partial_returns still in_progress
Date: 2026-11-15
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run manage-migration test sales_tests.test_return_values --verbosity 1 --noinput
8/8 pure cases passed in0.003s, exit0, Windows. Integer-halalah post-document-discount net/group-VAT/rounding allocation, deterministic remainder ties/multiple groups, signed rounding/quantity partitions closing exactly, low Decimal precision/large values, zero/unregistered input, invalid/prior/source/group/payment failures and receivable-versus-cash-credit balance. Does not prove DB/session isolation or official credit-note compliance. Earlier8 repeat in native group below, not counted twice.
Command: copy return_values/review/views/template/delivery link/urls/tests to ignored allowlisted QA context; docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_return_values sales_tests.test_return_review_http sales_tests.test_delivery_http.SaleDeliveryHttpTests.test_correction_permission_confirmation_replay_and_source_history --verbosity 2 --noinput --failfast
14/14 passed in105.975s, exit0:8 pure cases +5 new HTTP/PostgreSQL +1 affected correction regression. Actual disposable PostgreSQL16 optics-rebuild-portable-pg-20261114, label return-review-20261115,512MB shm/no host port/synthetic credentials. Live role/branch/withdrawal/superuser/tenant/unknown scope before payment aggregate, corrected/correction-source conflict, exact source credit, prior full payment reversal cannot generate new cashback, strict invalid/partial-delivery cap, server-selected source despite forged price/actor/IDs, redaction, GET+POST no ERP/audit/stock/JE/payment writes, CSRF rejection then positive ephemeral preview. Original invoices/delivery/payment fixtures execute real services/SQL; only pre-existing fiscal-activation fixture boundaries isolated. Not an executed return writer/refund/reversal or preview reservation.
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-browser-qa.ps1 run test-browser -k ReturnReviewBrowserTests --failfast
2/2 passed in29.507s, exit0, actual Windows Chromium1248 and distinct loopback55434 disposable PostgreSQL16 optics_rebuild_cash_browser, label return-review-browser-20261115,512MB shm/synthetic credentials. Desktop1440 and phone390 no-JS navigate eligible delivery link, select partial quantity, POST actual preview, show115.00 and explicit no-approval/no-ERP-write notice, body no horizontal overflow. Two ignored full-page screenshots visually inspected. No successful financial posting mocked; no physical device/real customer data claim. Unique total16 cases:8 pure,6 PostgreSQL,2 browser (15 new+1 regression), not a new full global-suite/hosted CI/provider test.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Both exit0, no schema drift. No new migrations/grants/dependencies/role templates/fiscal activation, no legacy change/deletion/inventory refresh. User explicitly selected combined atomic return approval+cash refund, resalable goods only; damaged goods deferred. This stage completes review only; actual immutable stock/financial/cash writer, reversal, approval UI and complete-sale acceptance remain M07.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: preserve actual OSM_REBUILD_WEB_PORT; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web; restore process variable
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
All exit0. Independent rebuild volume/binding8100 preserved, non-root/restricted directory+DDL/excluded artifacts/live/ready/invalid host/tenant login and detached crypto smoke passed. No new runtime financial/delivery/return fixtures or authenticated manual acceptance. QA servers removed only after exact container ID+label checks, no legacy/development DB reset, no push or production release.


Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Passed2026-11-15 after review-only completion records updated. Plan/dependency/evidence guards/negative controls passed;781 tracked legacy files/10 source-linked acceptance specs/6 boundaries unchanged. No blind inventory refresh/deletions; whitespace clean (line-ending notices only). These static checks do not substitute for the executed pure/PostgreSQL/browser evidence.
Command: python rebuild/.tools/check_staged_audit.py
Passed:19 explicitly staged source/documentation files, ignored-artifact/scope and local-secret scan clean.


## T137 | passed
Task: R10
Step: R10-M07 delivery_ui (ADR0060)
Date: 2026-11-15
Command: copy delivery_read/delivery_views/invoice_views/urls/templates/static/test_delivery_http into ignored allowlisted portable context; docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_delivery_http --verbosity 2 --noinput --failfast
Initial10/10 HTTP/PostgreSQL cases passed in168.814s, exit0, disposable PostgreSQL16 optics-rebuild-portable-pg-20261114 (label delivery-ui-20261115,512MB shm/no host port/synthetic credentials). Real full-payment/stock/JE/service/SQL, only pre-existing closed fiscal fixture boundaries isolated. Partial/full/mixed stock/service success; unpaid/reversed/input/overdelivery failures without writes; actor/invoice/positions server-derived despite forged fields; authorized replay after exhausted quantities/correction/refund/financial reversal; correction permission/required confirmation/immutable original links; current branch withdrawal/superuser/unknown/tenant denial before aggregation, readonly accountant role without writer forms; redacted GET-only detail/no ERP writes, actual21/20 scoped history and materialized DTOs; CSRF denial then successful delivery and correction. Final affected-suite evidence below; initial subset repeated and not counted twice.
Command: copy final scoped correction template/CSS to portable QA context; docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_delivery_http sales_tests.test_invoices.InvoiceCoreTests.test_http_read_only_scope_privacy_and_generic_reverse_block sales_tests.test_invoices.InvoiceCoreTests.test_activation_closed_without_writes_or_counter_consumption --verbosity 2 --noinput --failfast
Final12/12 passed in175.416s, exit0:10 new HTTP cases+2 affected invoice/fiscal-gate regressions. Final UI source, current source/scope/data and activation-denial checks preserved. Combined with4 distinct browser cases below:16 distinct relevant cases (12 new/4 regressions), not initial10+12+2+4 added together, no new global-suite result.
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-browser-qa.ps1 run test-browser -k SaleDeliveryBrowserTests --failfast
Initial2/2 actual Chromium cases passed in52.764s, exit0. Visual review found checkbox alignment needed a scoped style adjustment; no business writer changed.
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-browser-qa.ps1 run test-browser -k SaleDeliveryBrowserTests -k InvoiceRecordBrowserTests --failfast
Final4/4 passed in74.264s, exit0 (2 new delivery flows+2 existing invoice browser regressions). Desktop1440 and phone390 without JavaScript: invoice link, unpaid state/no delivery form, real full cash payment then partial/full stock issue, redacted detail/history, explicit checkbox correction, original/correction navigation and corrected quantity never reopening remaining. No horizontal body overflow; six ignored full-page screenshots visually reviewed (delivery-workspace/confirm/corrected desktop+phone), with final aligned checkbox. Independent disposable loopback55434 PostgreSQL16 optics_rebuild_cash_browser (label delivery-ui-browser-20261115,512MB shm/synthetic credentials), not shared with native HTTP tests. Successful payment/stock/accounting not mocked. Earlier2 repeated in final4, not additive unique coverage; no physical printer/driver, real customer data, fiscal provider, hosted CI or full global-suite claim.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: preserve actual OSM_REBUILD_WEB_PORT; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web; restore process variable
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
All exit0. Web8100 recreated preserving actual binding/independent DB volume; runtime restricted directory/DDL, non-root/excluded artifacts, live/ready/invalid host/tenant login and detached crypto smoke passed. No schema/grant/dependency changes or actual runtime money/stock/delivery fixtures. No authenticated real-data/manual/printer acceptance, production activation or push. Both disposable QA servers removed only after exact container ID and QA label verification, development DB/volume untouched.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Both exit0, clean system checks/no migration drift. No schema/grant/dependency/role-template or fiscal-gate changes; UI delegates all writes to T136 core. Logistical correction does not refund money or create credit note/re-reservation. M07/R10 remain open for linked partial financial returns and complete local-sale acceptance.


Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Passed2026-11-15 after UI completion records updated. Dependency/evidence guards/negative controls passed; discovery baseline781 tracked legacy files/10 source-linked acceptance specs/6 boundaries unchanged. Clean whitespace (line-ending notices only); no legacy change/deletion/inventory refresh. These static checks supplement actual HTTP/PostgreSQL/browser evidence.
Command: python rebuild/.tools/check_staged_audit.py
Passed:22 explicitly staged source/documentation files, ignored-artifact/scope and local-secret scan clean.


## T136 | passed
Task: R10
Step: R10-M07 delivery_core (ADR0059)
Date: 2026-11-15
Command: copy delivery/models/invoice/role/migrations/test sources into ignored allowlisted portable QA context; docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_deliveries --verbosity 2 --noinput --failfast
Initial11/11 passed in159.081s, exit0, isolated disposable PostgreSQL16 optics-rebuild-portable-pg-20261114, QA label delivery-core-20261115,512MB shm/no host port/synthetic credentials. Real invoices/payment/stock/services/SQL, only the existing fiscal-activation fixture boundary isolated. Additive preservation, partial/multi-line stock and service delivery, full logistical correction, immutable history and no new financial JE; input/unpaid/reversed denial; permissions/withdrawal/superuser/tenant; replay/child preclaim and audit rollback; competing deliveries/corrections; tracked lot expiry and exact restored position; owner and independently restricted DB role; orphan/late-line/overdelivery/detached order issue SQL denial. T134/T135 retain failed initial encoding/SQL compile attempts. Additional pure-service correction, same-key concurrent recovery, direct unpaid SQL and forged event/correction-source checks added for final acceptance; first subset does not prove these added paths.
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_deliveries sales_tests.test_invoices.InvoiceCoreTests.test_reversal_preserves_original_and_prevents_order_cancel_and_generic_reverse sales_tests.test_invoices.InvoiceCoreTests.test_reversal_replay_and_rollback_and_permissions sales_tests.test_invoices.InvoiceCoreTests.test_reversal_gate_closed_and_late_reversal_line_corruption_rejected sales_tests.test_payments.CashPaymentTests.test_partial_full_collection_posting_and_no_fiscal_stock_side_effect sales_tests.test_payments.CashPaymentTests.test_refund_is_full_immutable_accounting_reversal_and_requires_permission sales_tests.test_orders.CashOrderTests.test_cashier_confirm_and_cancel_without_general_inventory_permission inventory_tests.test_reservations.ReservationTests.test_partial_issue_release_cancel_and_reverse_preserve_history inventory_tests.test_reservations.ReservationTests.test_permissions_rechecked_even_on_replay_and_inverse_owner_only --verbosity 2 --noinput --failfast
Final22/22 passed in326.733s, exit0:14 new delivery cases +8 affected invoice/payment/order/reservation regressions. Added service-only correction/no stock events, same-operation concurrent recovery/one effect, direct SQL unpaid delivery rejection, unrelated stock event and malformed correction membership rejection; scoped correction lookup precedes access. Initial11-case subset repeated, not counted twice. No parallel suites shared the QA DB; no successful financial/stock posting mocked. Independent restricted runtime role successfully delivered/corrected under fixed-search-path deferred sealing trigger, while UPDATE/DELETE remained denied. Complete headers reject late lines even after explicit constraints flush. Device/HTTP/browser/partial financial return acceptance remains pending; no full global suite/CI/SDK/provider/compliance claim.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrate-all
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run configure-runtime
Command: preserve actual OSM_REBUILD_WEB_PORT; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web; restore process variable
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
All exit0. Applied0035/0036 and restricted grants to independent rebuild tenant, web8100 healthy; same binding/DB volume retained, no data reset/seed or actual runtime sale/payment/delivery added. Non-root/excluded artifacts, live/ready/invalid host/tenant login/restricted DDL and detached crypto smoke passed. Core locally done only; no new UI/HTTP/printer/manual authenticated acceptance. No legacy files/DB/migrations changed/deleted, inventory refresh, push or release; official fiscal gates remain R13. Disposable QA container removal requires exact ID+QA label check.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Both exit0, no migration drift and system checks clean after explicit UTF8 repair. New unapplied migrations0035/0036 only; no legacy migrations modified/deleted. User explicitly confirmed full payment before delivery. No HTTP/browser or fiscal/financial-return activation in this core step; M07/R10 remain open. Final22-case evidence above supersedes initial subset; M07/R10 remain open for UI, partial financial returns and whole local sale acceptance.


Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Passed2026-11-15 after core completion records updated: dependency/evidence guards and negative controls,781 tracked legacy files/10 source-linked acceptance specs/6 boundaries, clean whitespace (line-ending notices only). No legacy inventory refresh/deletions. These static checks supplement actual PostgreSQL evidence.
Command: python rebuild/.tools/check_staged_audit.py
Passed:16 explicitly staged source/documentation files, ignored-artifact/scope and local-secret scan clean.


## T135 | failed
Task: R10
Step: R10-M07 delivery_core SQL compilation
Date: 2026-11-15
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_deliveries --verbosity 2 --noinput --failfast
Failed1/1 attempted case during tenant fixture migration in5.090s, ProgrammingError: PL/pgSQL IF CASE-expression required parentheses in new unapplied0036. No business test passed; public migrations alone did not exercise tenant SQL. Added parentheses, retained failed attempt. Isolated disposable PostgreSQL16 QA only; production/development DB untouched.

## T134 | failed
Task: R10
Step: R10-M07 delivery_core preparation
Date: 2026-11-15
Command: Python source/ADR edits using Path.read_text/write_text without explicit encoding
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Failed: Windows cp1256 default wrote the newly added Arabic invoice-denial literal as non-UTF8; ADR update also raised UnicodeEncodeError and truncated its new uncommitted file. Django checks failed with SyntaxError in sales/invoices.py; no database migration/application test had run or passed. Restored tracked invoice source from HEAD bytes, reapplied only the authorized addition with explicit UTF8, rewrote the new ADR from the design, and validated all touched Python files as UTF8. Both commands rerun exit0 (no changes detected/system check clean). No legacy/runtime DB or existing documentation content lost. Later PostgreSQL evidence recorded separately; initial failed checks are retained.

## T133 | passed
Task: R10
Step: R10-M06 register_payment_reconciliation (ADR0058)
Date: 2026-11-15
Command: copy reconciliation/shift views, URLs, templates, CSS and test_reconciliation into ignored allowlisted QA context; docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_reconciliation --verbosity 2 --noinput --failfast
11/11 passed in141.909s, exit0, real PostgreSQL16 in disposable optics-rebuild-portable-pg-20261114 (label shift-reconciliation-20261115,512MB shm/no host port/synthetic credentials). Empty/partial/multiple collection/full refund and exact two-line linked JE matching; no ERP/audit writes on read; cashier has no finance_journal queries or ledger totals; explicit ledger grant; handover after payment/pending rejection/recipient acceptance; saved variance and explicit approval without JE, count-time account cutoff; later-shift refund preserving original count; other same-branch cash JE warning excluded from physical expected, foreign-branch exclusion; low Decimal precision/materialized20-row movement pages; unknown/revoked/superuser/tenant denial before aggregate; GET-only/redacted HTTP and conditional link; competing read/payment and close/payment coherent outcomes. Only the pre-existing closed fiscal fixture boundary is isolated; successful payments/JEs/services/SQL are real.
Command: copy final test_reconciliation (added actual21-event/21-other-JE pagination case) to allowlisted QA context; docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_reconciliation sales_tests.test_payments sales_tests.test_shifts --verbosity 1 --noinput --failfast
Final46/46 passed in617.532s, exit0:12 new reconciliation cases +14 cash-payment +20 shift service/HTTP regressions, same disposable PostgreSQL16 server. Added actual21-event handover/cancel history and21 unlinked cash JEs, scoped totals105,20/1-page boundaries, redacted safe projection and independent plain HTTP pagination; final app source unchanged from browser acceptance. No simultaneous suites shared this DB. Earlier11-case subset repeated here, not counted twice. Combined with4 distinct browser cases below:50 distinct relevant cases (14 new,36 regressions), not a full global suite.
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-browser-qa.ps1 run test-browser -k ShiftReconciliationBrowserTests --failfast
2/2 passed in26.051s, exit0, actual Chromium1248 with separate disposable PostgreSQL16 loopback55434/optics_rebuild_cash_browser,512MB shm/synthetic credentials. Desktop1440 matched count/close and phone390 no-JS variance submission/explicit approval through actual forms, statement navigation/redaction/no horizontal body overflow. Two ignored full-page screenshots visually inspected: shift-reconciliation-desktop.png and shift-reconciliation-phone.png. No mocked payment/journal posting or physical printer proof.
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-browser-qa.ps1 run test-browser -k CashShiftBrowserTests --failfast
2/2 existing shift-browser regressions passed in30.184s, exit0: actual two-session handover/acceptance/balanced close and mobile-no-JS variance/disable guard/supervisor approval. Separate browser QA server removed only after exact container ID and QA label verification; development DB/volume untouched.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: preserve actual OSM_REBUILD_WEB_PORT; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web; restore process variable
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
All exit0. Existing8100 binding and independent rebuild DB volume retained; restricted runtime/DDL, non-root/excluded artifacts, health/readiness/invalid host/tenant login and detached crypto smoke passed. No migrations/new grants/runtime sale fixtures. This is development-container smoke, not authenticated real-data/manual acceptance or production deployment.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Both exit0: no migration changes; system check clean. No dependency, schema, role template or fiscal-gate changes. Statement matches linked shift movements, not whole-account/bank balances; other account entries require independent review. Opening custody and approved variance do not automatically post to GL. No runtime cash fixtures, real customer data, full global suite/hosted CI, SDK/provider/compliance proof or push. M06 completed locally with T126–T128/T132/T133; R10 remains in_progress for M07 delivery/returns, and official gates remain R13. No files deleted or legacy inventory refreshed. Exact-ID/QA-label verification precedes removal of the disposable native QA server; development database/volume retained.


Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Passed2026-11-15 after completion records updated. Plan/dependency/evidence guard and negative controls passed; discovery baseline781 tracked legacy files/10 source-linked acceptance specs/6 boundaries unchanged. Diff whitespace clean (line-ending notices only). Command: python rebuild/.tools/check_staged_audit.py
Passed:19 explicitly staged source/documentation files; ignored artifacts/scope and local-secret scan clean. These static checks do not replace the executed PostgreSQL/browser evidence.


## T132 | passed
Task: R10
Step: R10-M06 cash_payment_ui_and_receipts (ADR0057)
Date: 2026-11-15
Command: copy payment_views/invoice_views/urls/templates/static/test_payment_http into existing ignored allowlisted QA app context; docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_payment_http --verbosity 2 --noinput
Initial7/7 HTTP cases passed in80.931s, exit0. After review, added display of zero collectible balance/no collection form for a financially reversed invoice, preserving original financial amount/history. Earlier combined9 cases112.957s passed before that addition. Those repeated subsets do not increase unique coverage.
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_payment_http sales_tests.test_invoices.InvoiceCoreTests.test_activation_closed_without_writes_or_counter_consumption sales_tests.test_invoices.InvoiceCoreTests.test_http_read_only_scope_privacy_and_generic_reverse_block --verbosity 2 --noinput
Final10/10 passed in114.348s, exit0, real isolated PostgreSQL16/private Docker server optics-rebuild-portable-pg-20261114, label payment-ui-20261115,512MB shm/no host port, synthetic credentials.8 new HTTP cases +2 existing invoice/fiscal-gate regressions. Coverage: actual partial collection/full refund/independent receipts and amounts, immutable original amount after refund; repeated POST recovery after closed shift without new posting; overpayment/malformed amount/unknown shift and server-selected actor/invoice despite forged fields; pending custody and access revoked after form; lookup/permission before payment queries/counts; tenant/unknown IDs, conditional ledger links and source/operation/reason/contact/clinical/account redaction; GET-only receipts/no ERP writes; scoped21-record history with20/page; authenticated CSRF deny then valid positive POST; no collection of reversed invoice/zero displayed collectible balance. Successful money/JE/SQL not mocked; only existing closed fiscal invoice/correction fixture boundaries isolated. Logs ignored payment-ui-http-initial.log/http-final.log/http-accepted.log.
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-browser-qa.ps1 run test-browser -k CashPaymentBrowserTests -k InvoiceRecordBrowserTests --failfast
4/4 actual Chromium cases passed in35.301s after correcting the print fixture (2 new+2 existing invoice browser cases). Subsequent visual review found the no-JS print button needed explicit author-CSS hidden handling; scoped print/footer styling and HTMX removal of receipt body class were also verified in the affected flow.
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-browser-qa.ps1 run test-browser -k CashPaymentBrowserTests --failfast
Final affected2/2 passed in25.744s, exit0: desktop1440 actual collection/refund with print counter0→1 and print-media hiding navigation, real HTMX sidebar navigation preserving window marker/removing receipt style, and phone390 no-JS collection/refund with hidden JS-only print control/browser-menu fallback and no body overflow. Windows Chromium1248 uses a distinct disposable loopback PostgreSQL server55434/optics_rebuild_cash_browser,512MB shm/synthetic credentials, not the HTTP server's DB. No successful payment/refund mocked.7 ignored screenshots (collection/receipt/refund desktop+phone and print-media) visually inspected after final render. Logs ignored payment-ui-browser-final.log/browser-accepted.log. T129–T131 retain failed fixture assertions; not erased or counted as passing runs.
Unique relevant acceptance:14 cases,10 PostgreSQL HTTP and4 Chromium/PostgreSQL (10 new+4 regressions), NOT repeated7/9/4/2 subsets added together. No physical printer/driver/PDF export or payment-terminal proof; device choice remains deferred. No new schema, dependency, role template, issuance/submission/correction activation, SDK/provider evidence, actual customer data or runtime seed. UI uses existing cash services; reconciliation remains pending, M06 in_progress. Dedicated cash receipts require an existing posted financial record and do not open financial/tax invoice creation or a bypass of fiscal gates. No global full-suite/hosted CI rerun/push; hosted resources remain deferred R14-M01.


Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: preserve actual OSM_REBUILD_WEB_PORT binding; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web; restore process variable
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
All exited0 on final source. Rebuilt/recreated web only, preserved8100 and existing rebuild volume. Runtime restricted-role/DDL checks, non-root/excluded-secret/artifact checks, live/ready/invalid-host/tenant login and existing detached crypto roundtrip passed. No new migrations or grants; actual authenticated money workflow not exercised on operational data. Read-only runtime stdin verified all4 cash routes resolve to sales.payment_views and fiscal readiness remains false in1 ready tenant.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Final source checks passed2026-11-15, exit0, line-ending notices only. No model drift; discovery unchanged781 legacy files/10 source-linked acceptance specs/6 boundaries. Verified exact IDs and labels before docker stop of only the two disposable QA servers; --rm cleanup leaves runtime volume untouched. No inventory refresh, tracked-file deletion, legacy changes or reset. Staged scope/ignored-artifact/local-secret scan passed before local commit. Next reconciliation and unchanged official/hosted-CI blockers recorded in STATUS; no push.

## T131 | failed
Task: R10
Step: R10-M06 cash_payment_ui_and_receipts, print-scope browser assertion
Date: 2026-11-15
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-browser-qa.ps1 run test-browser -k CashPaymentBrowserTests --failfast
Stopped after1 case/13.659s: test expected overview heading to equal its navigation label, but existing overview H1 is the user greeting. Corrected locator to wait for /account/ and the actual greeting, retaining HTMX marker preservation and receipt-body-class removal assertions. Payment/refund/accounting logic unchanged. Ignored payment-ui-browser-print-final.log retained; not acceptance evidence.

## T130 | failed
Task: R10
Step: R10-M06 cash_payment_ui_and_receipts, intermediate browser fixture
Date: 2026-11-15
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-browser-qa.ps1 run test-browser -k CashPaymentBrowserTests -k InvoiceRecordBrowserTests --failfast
3 cases executed in25.621s:2 existing invoice browser cases passed, new desktop case failed print count2 vs1. App handler rebinding protection did not fix the fixture issue: Playwright evaluate auto-invokes a returned function from the assignment-expression mock. Confirmed separately in real Chromium: initial counter1 with assignment expression,0 with a wrapped setup function. Fixed setup and added an explicit initial-zero assertion, without weakening single-click count1. Ignored payment-ui-browser-fixed.log retained.

## T129 | failed
Task: R10
Step: R10-M06 cash_payment_ui_and_receipts, initial browser fixture
Date: 2026-11-15
Environment: Windows PDM/Chromium1248; synthetic test env and DB credentials, dedicated PostgreSQL server optics-rebuild-payment-browser-pg, loopback55434, database optics_rebuild_cash_browser/test_optics_rebuild_cash_browser,512MB shm. Separate server from native HTTP QA, no concurrent suites on one DB.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser -k CashPaymentBrowserTests --failfast
1 case failed in16.702s at print mock count2 vs1. Later confirmed fixture evaluation already invoked the returned mock once before click; no duplicate cash posting or proven app double-print defect. Initial attribution to HTMX rebinding was corrected. Fixture root cause/final proof in T130/T132. Ignored payment-ui-browser-initial.log retained. No actual printer/production data/provider called.

## T128 | passed
Task: R10
Step: R10-M06 cash_collection_and_reversal final open-period SQL guard (ADR0056)
Date: 2026-11-15
Review follow-up: service already required an open refund period, but the direct SQL refund insertion needed the same creation-time guard. Added forward sales0034 (0033 was already deployed; never rewrote it). The new trigger checks the refund JE period on INSERT only, preserving historical refunds after later period closure.
Command: copy0034/test_payments.py/db_roles.py into ignored QA context; docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_payments.CashPaymentTests.test_closed_refund_period_rejected_by_service_and_direct_sql sales_tests.test_payments.CashPaymentTests.test_refund_is_full_immutable_accounting_reversal_and_requires_permission sales_tests.test_payments.CashPaymentTests.test_refund_in_new_shift_preserves_original_close_and_cash_floor sales_tests.test_payments.CashPaymentTests.test_runtime_grants_and_additive_migration_preserve_invoice --verbosity 2 --noinput
4/4 passed in45.867s, exit0, a fresh disposable PostgreSQL server with the same isolated QA network/DB name and512MB shm (label cash-refund-period-20261115). One new negative service/direct-SQL case rejects closed refund period with the exact new SQL error and no reversal/cash change; three repeated positive refund/new-shift/runtime/additive-migration cases verify the new guard does not block valid work. No mocked successful accounting. Total across T126–T128:63 distinct passing PostgreSQL cases,14 new and49 regressions; repeated executions not additional coverage. No failed automated attempt.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run migrate-all
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run configure-runtime
Command: preserve current OSM_REBUILD_WEB_PORT binding; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web; restore process variable
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
All exited0. Applied0034 forward and granted new function, image/role/smoke healthy; existing8100 binding and rebuild volume retained. No cash fixtures, actual payments, issuer keys or fiscal activation introduced. Logs: ignored cash-payments-period-build.log/period-tests.log/period-runtime-build.log/migrate.log/grants.log/up.log. Core cash milestone accepted only; dedicated UI/receipts/reconciliation remain M06 pending. Official release gates remain R13-M01, hosted CI deferred R14-M01, no push.


Command: read-only Django stdin via docker compose run -T --rm admin pdm run python -
Confirmed0034 applied in the one ready tenant, no runtime cash payment/refund fixtures and fiscal readiness false. Earlier0033 verification also confirmed both new cash tables absent in public. Verified exact IDs/labels before stopping each disposable QA container (initial cash-payments-20261115 and final cash-refund-period-20261115); --rm removed only their synthetic QA resources, no rebuild runtime volume touched.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
All final checks passed2026-11-15, exit0; line-ending notices only. Discovery unchanged:781 legacy tracked files,10 source-linked acceptance specs,6 boundary checks. No inventory refresh, file deletion or migration removal. Staged scope/ignored-artifact/local-secret scan passed before local commit; no push. Next task and unchanged official/hosted-CI blockers retained in STATUS.

## T127 | passed
Task: R10
Step: R10-M06 cash_collection_and_reversal regressions/ledger HTTP/runtime; local M05 acceptance (ADR0056)
Date: 2026-11-15
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_invoices.InvoiceCoreTests sales_tests.test_shifts.ShiftWorkflowTests finance_tests.test_journals.JournalTests --verbosity 2 --noinput
49/49 passed in643.032s, exit0:16 invoice-core,16 custody/shift and17 manual-journal cases, actual isolated PostgreSQL on the same private QA server after T126 destroyed its test DB. Includes preserved manual/invoice sources and migrations, accounting/reversal/counter/concurrency/period/rollback/permission/runtime constraints, initial fiscal activation still denied, branch/company/HTTP and old custody/count behavior. No unrelated full crypto/SDK/browser suite rerun. Log: ignored cash-payments-regressions.log.
Command: copy journal_views.py and extended test_payments.py into ignored QA app context; docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_payments.CashPaymentTests.test_ledger_http_hides_generic_reverse_and_rejects_forged_cash_reverse sales_tests.test_invoices.InvoiceCoreTests.test_http_read_only_scope_privacy_and_generic_reverse_block finance_tests.test_journals.JournalTests.test_scoped_http_lists_lookups_revision_branch_choices_and_csrf --verbosity 2 --noinput
3/3 passed in64.411s, exit0. One new PostgreSQL-backed HTTP case proves no generic manual reversal form for payment JE, forged reverse POST403, cashier ledger access403 and unchanged payment/cash after rejection. Two existing invoice/manual-ledger HTTP regressions repeated after guard change, not additional distinct coverage. Logs: ignored cash-payments-http-build.log/cash-payments-http.log. Total T126/T127:62 distinct passing PostgreSQL cases (13 new+49 existing), not64 or preliminary10 extra. Dedicated payment UI/receipts and browser acceptance still pending. No failed automated test attempt in this task.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run migrate-all
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run configure-runtime
Command: preserve actual docker port binding via OSM_REBUILD_WEB_PORT; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web; restore process variable
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
All exited0. Applied finance0009–0011/sales0032–0033 forward, configured runtime and recreated only web, preserving current8100 binding and existing rebuild database volume. Runtime restricted-directory/DDL denial, non-root/live/ready/invalid-host, excluded secrets/artifacts, detached-crypto and tenant-login checks passed. No actual payment fixture or fiscal key/config/activation seeded in runtime. Logs: ignored cash-payments-runtime-build-final.log/migrate.log/grants.log/up.log.
User direction2026-11-15 explicitly authorized fixing order/continuing daily functions. M05 now local invoice/accounting acceptance using retained T066 plus these16 current invoice regressions. The unfinished official_validation (blocked/T069) and final_artifact_atomic_completion (pending) objects moved intact into R13-M01. No failure/evidence erased, no fiscal gate or SQL archive INSERT opened, no official compliance claim. M06 remains in_progress; only cash_collection_and_reversal completed. Next: dedicated scoped payment/refund screens and redacted receipts, then register reconciliation and M07. Hosted CI remains deferred R14-M01; no push.

## T126 | passed
Task: R10
Step: R10-M06 cash_collection_and_reversal, PostgreSQL core (ADR0056)
Date: 2026-11-15
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_payments --verbosity 2 --noinput --failfast
Initial10/10 passed in124.507s. Then added concurrent refund, nil/child-key and shift-capacity boundaries and strengthened SQL revalidation of later refund-line changes. This preliminary subset is not additional distinct coverage; no failed test attempt.
Command: copy changed finance/sales/directory source, additive migrations and test_payments.py only into existing ignored allowlisted QA app context; docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: docker run -d --rm --name optics-rebuild-portable-pg-20261114 --network optics-rebuild_default --shm-size=512m --label optics-rebuild.qa=cash-payments-20261115 -e POSTGRES_USER=optics_rebuild_owner -e POSTGRES_PASSWORD=synthetic-portable-owner-only -e POSTGRES_DB=optics_rebuild_portable_linux postgres:16
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_payments --verbosity 2 --noinput
12/12 core cases passed in148.182s, exit0, actual isolated PostgreSQL16/test_optics_rebuild_portable_linux on private Docker network,512MB shm/no host port/synthetic credentials. Logs: ignored cash-payments-tests-initial.log, cash-payments-build-final.log, cash-payments-tests-final.log. No concurrent suites on that DB. Tests isolate ONLY existing closed fiscal invoice creation/correction gates in synthetic accounting fixtures, not payment services/JE/SQL. No SDK/compliance proof or production bypass.
Covers positive partial/full collections with explicit JournalEntry.payment and exact cash-debit/receivable-credit (no duplicate revenue/VAT/stock/invoice); no overpayment, invalid money/zero/nil key, preclaimed child key or expected-cash overflow; same-key replay after shift close but current branch authorization before replay; custody/pending handover/closed period; one full auditable reversal requiring payment.reverse, no superuser bypass, sufficient cash and original register in a new shift after original closure without rewriting old counts; restored invoice balance after refund; audit/line failure rollback of cash records/JE/lines/operations/audit/counter; concurrent collection and refund; unknown/foreign tenant denial; active-payment block on invoice reversal, generic journal reversal denial; owner SQL orphan/overpayment/immutability and late original/refund line corruption rejection; independently restricted runtime positive collection/refund plus UPDATE/DELETE denial; additive migrations preserve existing invoice digest/JE count and no cash table in public. User-authorized local acceptance split moves unfinished official_validation/final_artifact_atomic_completion unchanged into R13-M01, not done.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Both exited0. A read-only runtime migration-history query confirmed0033 applied tenant count0 before finalizing its tested source; no applied runtime migration rewritten.
Limits: internal cash core only. Dedicated collection/refund UI/receipt/reconciliation acceptance remains pending and M06 in_progress. No card/bank/change/partial refund/prepayment/credit-sales workflow or fiscal credit note/stock return implemented. Fiscal issuance/submission/correction stay closed. No legacy DB/files, resets, secret/raw SDK copy, migration removal, push or production activation. Relevant existing invoice/shift/manual-journal and new ledger-route HTTP checks are recorded separately before completion.

## T125 | passed
Task: R10
Step: scope/order review requested by user; documentation verification only, no functional milestone completion
Date: 2026-11-14
Command: inspect PLAN.md/STATUS.json, ADR0054/0055, current archive/invoice services and R10 acceptance
Found integration preparation expanded inside M05 while M06/M07 remain pending. Declared step graph is acyclic, but acceptance has a semantic cycle: M05 waits on official integration evidence assigned to R13, and R13 is sequenced after R10 through R11/R12. This review does not invalidate passing implementation tests or claim an executed runtime defect. Added a concise current-status section before historical PLAN entries and recorded recommended local-acceptance vs official-activation separation. User direction requested before altering dependencies; existing atomic writer and payments milestones remain pending. No new preparatory milestone or business code added.
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
All passed2026-11-14, exit0 (line-ending notices only). Discovery unchanged:781 legacy tracked files,10 source-linked acceptance specs,6 boundaries. Static graph checks validate declared dependencies only; they do not detect the semantic acceptance cycle above. No functional/DB/browser tests required or claimed for this documentation-only review. No migrations, runtime config, data, gates, remotes or legacy files changed. Staged scope/local-secret scan passed before local commit; no push. Next: user's scope choice, then one concrete functional milestone with PostgreSQL evidence; blockers remain recorded in STATUS.

## T124 | passed
Task: R10
Step: R10-M05 final_artifact_checkpoint_policy (ADR0055), requirements portion before atomic writer
Date: 2026-11-14
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k CompletionPolicyTests -k FinalArtifactLifecycleTests -k EgsContractTests -k FiscalXmlTests --failfast
40/40 passed on Windows in0.083s, exit0:10 new checkpoint cases plus30 existing pure lifecycle/EGS/XML regressions. Explicit unused database skip, no SQLite or PostgreSQL proof. Covers distinct generation/buyer checkpoints, required guards integrated into real proposal, elapsed24h UTC/subsecond/midnight/DST and malformed/naive/overflow timestamp rejection, unknown response identity preservation, rejected-generation/new identity/current predecessor/correction date requirements without duplicate financial posting, verification still required for success, explicit blocked303 exception, wrong-route/raw HTTP/SDK/generic acceptance/warning/bool rejection, immutable closed authority flags and no file/process effects. No failed automated test run in this step.
Command: copy completion_policy.py/finalization_contract.py/test_completion_policy.py into existing ignored allowlisted QA app context; docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_completion_policy sales_tests.test_finalization_contract sales_tests.test_egs_contract sales_tests.test_fiscal_xml.FiscalXmlTests --verbosity 2 --noinput
40/40 passed in0.045s on actual Linux, exit0, same40 distinct cases, NOT80. QA image manifest6dc0bdec6c6ab0059a81aecdda9bfca00f6ed501a16e72ad80518a18fa4838dc. No DB setup/contact/SDK/engine/signing/provider calls. Main web image/config/port8100 remains unchanged from T123; no runtime deployment needed for these pure requirements, no migrations/model/grant changes. Ignored logs completion-policy-windows.log/completion-policy-build.log/completion-policy-linux.log.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python -c "import sys; from sales.completion_policy import CompletionPolicy; assert 'standard_generation_is_not_zatca_clearance' in CompletionPolicy('standard').generation_guards; assert not any(n=='django' or n.startswith('django.') for n in sys.modules); print('PASS: standalone policy imports no Django')"
Passed independent standard-library policy import, no Django initialized.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Both exited0: no model drift/system issues.
Source verification: web search/open of official ZATCA guides/security reference; web PDF-reader timeouts for detailed guides retained as retrieval limitations. Direct urllib.request.urlopen official technical PDF (30s timeout,15MB cap, PDF signature check), SHA256313393cc506191449fab44e2db1a930801676d172f214533e1995ca91e2487ab,3986582bytes/81pages/cover Nov2022. Bundled pypdf extracted selected text after pdftotext was unavailable; Poppler rendered pages48/78 and both were visually reviewed. Existing May2023 ZS02 hash55b7dfb481b8732078ee8fa6264a42a7293ac555b0682a8458a75f634e4ff2e4 rechecked unchanged. Public PDF/text/images stay ignored; no package/dependency change or real credentials/sample data. ZS08 is a separate older technical guide, not an SDK upgrade or current API contract. SOURCES.json and COMPLETION_CHECKPOINTS.md record precise scope, differences on duplicate submission and blocked303/current-adapter evidence.
Limits/next: checkpoint requirements defined, implementation authority NOT verified. Pure CommittedArtifact remains hypothetical. No authenticated correlated provider record, official issuer/profile/QR proof, final archive saved, writer/receipt reader, outbox/network, slot release or actual second document. SQL/grants remain closed. T069/T091/T094/QR/trust/sandbox and current API exception/retry requirements remain open. Atomic completion milestone pending, M05 in_progress/M06 pending; hosted CI deferred R14-M01. No full-suite/browser/DB acceptance rerun, no legacy files/database/reset/deletion/migration removal, no push or real activation.


Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Final checks passed2026-11-14, exit0; line-ending notices only. Discovery unchanged at781 tracked legacy files,10 source-linked acceptance specs,6 boundary checks. Staged scope/ignored-artifact/local-secret scan passed before local commit. No inventory refresh or deletions.

## T123 | passed
Task: R10
Step: R10-M05 final_artifact_storage_foundation (ADR0054)
Date: 2026-11-14
Command: copy0030/0031 and test_archive_foundation.py into the existing ignored allowlisted QA app context; docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_archive_foundation --verbosity 2 --noinput
Final11/11 passed in190.044s, exit0, actual PostgreSQL16 on disposable private-network optics-rebuild-portable-pg-20261114 with512MB shm, synthetic credentials and separate test_optics_rebuild_portable_linux. No concurrent suite on that DB. Logs: ignored archive-foundation-build-final.log and archive-foundation-tests-final.log. Covers genesis same/different-key concurrency/idempotency/payload conflict, atomic audit rollback, explicit provider/company/branch grants and withdrawal/replay, superuser/cross-tenant denial, saved source/context binding outside atomic and reauthorization/live-claim recovery, no private-key/process/read-side writes, raw SQL production/stale profile/non-genesis/source mismatch denial, unconditional final INSERT checkpoint even for owner, restricted runtime no archive writes/head changes, additive migration preserving source/candidate/input allocation bytes and no public application tables. Regression reproduces applied0030 wrong id-column failure then upgrades0031 and verifies key=1/missing-lock denial without live rollback. Existing candidate fixture boundaries are synthetic; no official engine/issuer acceptance from this suite. Cannot prove mutation of a persisted archive because INSERT is intentionally unavailable; no positive archive save or chain advancement claimed.
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_artifact_proofs.ArtifactProofTests.test_postgresql_guard_runtime_grants_and_additive_migration sales_tests.test_generation_reservations.GenerationReservationTests.test_atomic_initial_claim_replay_no_counter_or_sdk_and_abandonment_blocked sales_tests.test_configured_verification.ConfiguredVerificationTests.test_configured_context_records_selected_pins_and_replay_rotation_conflict sales_tests.test_finalization_contract sales_tests.test_egs_contract sales_tests.test_fiscal_xml.FiscalXmlTests --verbosity 2 --noinput
33/33 regressions passed in56.638s, exit0:3 PostgreSQL cases cover existing restricted grants/additive migration, unchanged initial-reservation exclusivity/abandonment and pinned context/replay rotation;30 pure cases cover lifecycle/EGS/XML. Ran after the11-case suite destroyed its test DB. Log: ignored archive-foundation-regressions.log. Total44 distinct passing cases for this step,14 PostgreSQL and30 pure; repeated failed/preliminary subsets are not additional coverage. Host execution stalled during a device pause, then completed; no test failure/timeout in the final runs. No new official SDK/cryptographic acceptance claim.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
All exited0; no model drift, system issues or dependency/lock change.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run migrate-all
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run configure-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait --no-deps web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
All exited0. Live history read-only check found0029/0030 already applied to one ready independent rebuild tenant; restored historical0030 and applied forward0031 to public/tenant instead of rewriting migration history. Existing database volume and actual current port8100 preserved. Runtime restricted-role checks, non-root live/ready/invalid-host checks, detached two-curve crypto and tenant login passed; no authenticated manual business test. Synthetic QA resources stay ignored; no real manifest/private keys, issuance or network/provider integration activated.
Limits/next: writer/atomic head advance/reservation completion/audit and historical receipt reader remain unimplemented, source counter1/unit one-to-one guards retained. Resolve approved kind-specific checkpoint/profile/issuer evidence before opening archive INSERT or claiming a second DB document. T069/T091/T094/QR/trust/sandbox remain open, M05 in_progress/M06 pending. No full-suite/browser/hosted CI rerun, push, legacy files/database, reset, cleanup deletion or migration removal.


Command: read-only Django stdin query via docker compose run -T --rm admin pdm run python -
Confirmed0031 applied in the one ready tenant and final archive table empty. Verified disposable QA container exact ID and optics-rebuild.qa label before docker stop optics-rebuild-portable-pg-20261114; --rm removed only that synthetic QA container, no runtime volume touched.
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Final checks passed2026-11-14, exit0 (Git line-ending notices only). Discovery unchanged:781 tracked legacy files,10 source-linked acceptance specs,6 boundary checks. No inventory refresh or deletions. Staged scope/ignored-artifact/local-secret scan passed before local commit; no push.

## T122 | failed
Task: R10
Step: R10-M05 final_artifact_storage_foundation (ADR0054), intermediate fixture run
Date: 2026-11-14
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_archive_foundation --verbosity 2 --noinput
10 cases executed in179.729s on isolated PostgreSQL16;6 passed,1 failure and3 errors. Corrected test fixtures: role revocation uses keyword-only assignment_id; profile revision uses current expected_version; audit rollback baseline excludes the separately audited unit creation. No production guard or assertion weakened. Log: ignored archive-foundation-tests-fixed.log. This temporary QA image repaired0030 in place; a subsequent read-only live history check found0029/0030 already applied to one independent rebuild tenant, so historical0030 was restored and a forward0031 repair added before final verification/deployment. This run is not completion evidence.

## T121 | failed
Task: R10
Step: R10-M05 final_artifact_storage_foundation (ADR0054), initial PostgreSQL run
Date: 2026-11-14
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_archive_foundation --verbosity 2 --noinput --failfast
Stopped after1 case/18.123s with1 error: new0030 head trigger referenced AccessLock.id instead of key. No genesis persisted; test DB destroyed. Log: ignored archive-foundation-tests-initial.log. Fixed forward in0031 after confirming0030 already applied in the independent rebuild DB; never deleted a migration or reset the runtime database. Isolated QA PostgreSQL server has512MB shm, private Docker networking and synthetic credentials; no legacy DB or real SDK/sample values used.

## T120 | passed
Task: R10
Step: R10-M05 final_artifact_lifecycle_contract (ADR0053), pure structural scope only
Date: 2026-11-14
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k FinalArtifactLifecycleTests --failfast
Initial13/13 cases passed in0.005s. Added the serializer bridge case and tightened known-receipt/head-conflict coverage before final validation. Preliminary combined30 cases/0.028s and native30/0.024s also passed; these repeat cases, not extra distinct coverage. No failed test attempt in this task.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k FinalArtifactLifecycleTests -k EgsContractTests -k FiscalXmlTests --failfast 2>&1 | Tee-Object -FilePath rebuild/.tools/finalization-contract-final-windows.log
Final30/30 Windows cases passed in0.024s, exit0:14 new lifecycle cases +16 existing EGS/XML regressions. Explicit unused-DB skip, NOT missing-runtime/SQLite proof. Tests cover genesis and canonical raw32-byte Base64 successor PIH, unfinished-slot blocking/no expiry, strict UUID/digest/int/bool/limit rejection, independent financial/fiscal identity, scope/counter/predecessor mismatches, current-vs-attempt claim comparison, same-input recovery, stable intent excluding moving head, lost-reply/higher-head receipt recovery, source/candidate/context conflicts, partial/forked/active-completed-state rejection, exhausted-counter replay, context rotation without reset, kind-specific guard obligations and all authority flags false. Hypothetical counter2/PIH serializes through existing XML builder; current DB allocation remains counter1 only. Pure claim/scope consistency is NOT actor/tenant authorization, SQL fencing, row existence or ledger-ancestry proof.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python -c "import sys; from uuid import UUID; from sales.finalization_contract import ChainKey,ChainHead,plan_next_input; result=plan_next_input(ChainHead(ChainKey(UUID(int=1),UUID(int=2),UUID(int=3)),0), unfinished_reservation_id=None); assert result.counter==1 and not result.can_finalize; assert not any(n=='django' or n.startswith('django.') for n in sys.modules); print('PASS: standalone contract imports no Django; no database/process/approval dependency')"
Passed standalone import/execution without Django/model initialization. FIRST_PIH moved unchanged into fiscal_constants and re-exported through fiscal_xml for existing callers; no XML/SDK profile change. In-process tests also reject file/process I/O during planning and cannot enable flags via constructor/replace.
Command: copy only finalization_contract.py/fiscal_constants.py/fiscal_xml.py/test_finalization_contract.py into the existing ignored T119 allowlisted QA context; docker build -t optics-rebuild-portable-qa:local -f rebuild/.tools/portable-linux-context/Dockerfile rebuild/.tools/portable-linux-context
Passed final local QA build (manifest list5663bfafb405b2c7586e8285d13dbbdd2c3584155e9cc17d4f41942184007a11). No new resource/binary/dependency/private material or real .env copied; earlier approved local context restrictions retained. Runtime web image not rebuilt or deployed by this pure step.
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_finalization_contract sales_tests.test_egs_contract sales_tests.test_fiscal_xml.FiscalXmlTests --verbosity 2 --noinput 2>&1 | Tee-Object -FilePath rebuild/.tools/finalization-contract-linux-final.log
Final30/30 actual Linux cases passed in0.029s, exit0. Same30 distinct cases, NOT60; no DB setup, external engine/SDK/signing/provider calls or fresh compliance evidence in this run. No permissions/concurrency/atomic persistence/session isolation claim. No full current suite/browser/hosted CI rerun. Current unit reservation/input guards, roles, models, migrations and runtime approval/configuration remain unchanged; no archive was saved, source overwritten, counter consumed, reservation released or actual second DB document allocated. Standard/simplified completion checkpoints remain official-evidence requirements, not inferred from QA signing. Historical receipt retrieval obligations deliberately separate authorization/receipt identity from fresh-work profile/verification gates.
Next: additive PostgreSQL storage foundation and saved-record binding/fences with real DB proof before any operational completion or slot release. M05 stays in_progress/M06 pending; official T069/T091/T094/QR/trust/sandbox and user-deferred hosted R14-M01 remain open. No cleanup/deletion of source/migrations/legacy/database/volume, no push/remotes/upload, no new HTTP/UI/endpoints or operator authority.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
All exited0: Django config valid, no model changes, lock current, dependencies/completion evidence valid, legacy discovery unchanged781 files/10 specifications/6 boundaries (static only, no inventory refresh). No new runtime deployment/configuration or current-DB tests were required for this pure-value step; no passing database/compliance claim inferred from these checks.
Command: git diff --cached --check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python -c "import os,runpy; os.chdir('..'); runpy.run_path('rebuild/.tools/check_staged_audit.py',run_name='__main__')"
Both exited0;14 explicit source/docs files only, ignored artifact/local-secret scan passed. No raw SDK, .env, keys/certificates, generated QA context/image/logs or unrelated edits staged. No migration/role/template/session changes or push. Closed flags and proposed states are not capabilities, including when callers construct the pure values themselves.

## T119 | passed
Task: R10
Step: R10-M05 regression_verification_portability LOCAL scope (ADR0052; hosted CI deferred by user)
Date: 2026-11-14
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run verify-resources
Passed actual Windows/compose preflight after T118 bootstrap correction; output prerequisites_passed/sdk3.0.8 with can_issue_invoice/production_ready=false. Validated pinned CLI/rules/schema tree/usage and3 references, actual Java11/OpenSSL/xmllint/xmlsec execution and exact C14N1.1 vector. No private SDK keys/certificates or provider calls used. Does not prove full-suite/CI/compliance success.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k VerificationResourceTests --failfast
8/8 new boundary cases passed in0.091s, exit0; unused DB skipped explicitly. Invalid/empty/relative overrides never fall back; missing tools/unknown transport and argument boundaries, pins/tampering/missing files/malformed contracts, process failure/timeout/output bound, version/vector rejection and sanitized CLI exit1/closed authority flags. Stubs in these boundary tests are not engine evidence; actual engine evidence follows.
Command: save DB_NAME; set optics_rebuild_portable_windows; pdm.ps1 run manage-migration test sales_tests.test_stamp_crypto.StampCryptoTests.test_real_openssl_cli_bidirectional_signatures_for_both_curves sales_tests.test_signed_info.SignedInfoTests.test_actual_local_sdk_legacy_specimen_can_pass_sdk_but_not_strict_profile sales_tests.test_reference_verification.ReferenceVerificationTests.test_actual_valid_references_both_curves_but_no_policy_qr_trust_or_finalization sales_tests.test_signature_policy.SignaturePolicyTests.test_valid_policy_both_curves_independent_xmlsec_and_etsi_properties_schema sales_tests.test_ubl_schema.UblSchemaTests.test_complete_invoice_current_policy_signature_envelope_and_explicit_schema_profiles --verbosity 2 --noinput; restore DB_NAME in finally.
5/5 actual Windows/compose/OpenSSL/Java SDK controls passed in111.381s, exit0, no DB setup. Preserved legacy SDK limitation, independent two-curve math/references/policy and explicit original-vs-QA schema outcomes; no profile/trust approval.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python .tools/stage_portable_linux.py
Command: docker build -t optics-rebuild-portable-qa:local -f rebuild/.tools/portable-linux-context/Dockerfile rebuild/.tools/portable-linux-context
Passed local QA image build (manifest list e786dd1e3b5b959b20bbaae131824216af1e23ada65574b1f2246ca619e737cb). Context407 rebuild source files (tracked plus explicit new helper/test), excluding .env*, legacy, media/staticfiles/.tools/.venv/generated caches/private-key files; contract only from docs.20 allowlisted SDK inputs including generated version-only global.json, CLI/rules/usage/XSD and3 pinned public references. No raw SDK/sample certificates/keys/CSR/XML or real environment copied. Image extends existing tested local runtime/dependency image, adds Temurin11.0.33+10 and OpenSSL3.0.22; NOT a new clean dependency install/full project CI proof. Context/image remain ignored/local and were not uploaded. No change to production image.
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run verify-resources
Actual native Linux preflight passed with explicit /qa-resources SDK/reference roots, /opt/java/openjdk/bin/java and /usr/bin/openssl. Wrapper runs disposable QA containers with fixed synthetic configuration only, no real .env or keys. Native commands use the same PDM Python interpreter and /usr/bin XML tools, without Docker-inside-container or local compose.env dependence. Preflight passed before test PostgreSQL existed; no application data queries/migrations.
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test foundation_tests.test_verification_resources sales_tests.test_stamp_crypto sales_tests.test_signed_info sales_tests.test_reference_verification sales_tests.test_signature_policy sales_tests.test_ubl_schema sales_tests.test_qr_source sales_tests.test_proof_bundle sales_tests.test_signed_candidate sales_tests.test_protected_signing --verbosity 2 --noinput
55/55 Linux cases passed in518.712s, exit0, unused DB skipped. Includes new8 boundary tests and actual SDK/C14N/OpenSSL/XMLsec/schema/QR/protected encrypted-file composition checks, both curves and negative/tamper/unsupported/atomic/material limits. These remain synthetic QA math/source evidence, not issuer or provider approval. Original SDK/QA schema distinctions and closed production gates retained.
Command: docker run -d --rm --name optics-rebuild-portable-pg-20261114 --label optics-rebuild.qa=portable-20261114 --network optics-rebuild_default --shm-size=512m --env POSTGRES_USER=optics_rebuild_owner --env POSTGRES_PASSWORD=synthetic-portable-owner-only --env POSTGRES_DB=optics_rebuild_portable_linux --health-cmd="pg_isready -U optics_rebuild_owner -d optics_rebuild_portable_linux" --health-interval=3s --health-timeout=3s --health-retries=20 postgres:16
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test sales_tests.test_generation_hashes.GenerationHashTests.test_hash_actual_docker_engine_and_additive_migration sales_tests.test_artifact_candidates.ArtifactCandidateTests.test_candidate_actual_engine_excluded_data_is_not_approval_and_tampering_rejected sales_tests.test_artifact_validation.ArtifactValidationTests.test_actual_sdk_exact_candidates_standard_pass_and_unsigned_simplified_fail sales_tests.test_signed_worker.ProtectedSignedWorkerTests.test_signed_worker_actual_full_pipeline_atomically_pairs_candidate_proof_and_replay sales_tests.test_signed_worker.ProtectedSignedWorkerTests.test_signed_worker_recovery_and_role_revocation_before_publish_reject_all_new_rows --verbosity 2 --noinput
5/5 PostgreSQL integration cases passed in122.626s, exit0, fresh test_optics_rebuild_portable_linux created/migrated/destroyed normally on disposable server with synthetic credentials/no host port/no application volume. Actual canonical adapters and additive migration, candidate tampering/excluded fields, exact SDK candidate stage semantics, actual protected signed-worker source-to-candidate/proof pairing and replay, recovery/role withdrawal rejection before writes. No SQLite or real provider evidence. Some revocation fixture engines remain explicit storage/signing stubs; actual worker case separately exercised full native pipeline.
Command: run-portable-qa.ps1 pdm run python -c "import os;os.environ['OSM_REBUILD_QA_SDK_ROOT']='relative-sensitive-marker';from scripts.verification_resources import main;raise SystemExit(main())"
Expected negative CLI exited1 with blocked/OSM_REBUILD_QA_SDK_ROOT/production_ready=false; marker/path/process output absent. Not counted as passing SDK validation or skipped check.
Total60 distinct relevant cases (55 Linux boundary/crypto +5 PostgreSQL); Windows8+5 are repeated compatibility executions, not extra distinct coverage. No full529-case suite, browser rerun or GitHub result claimed from this task. Business/models/roles/migrations/runtime secret settings unchanged. User selected local checks; approved hosted resource delivery/full CI now tracked R14-M01 instead of claimed complete. Workflow prerequisites/preflight prepared but hosted resources unprovisioned, so missing inputs explicitly fail.
Command: verify Docker container ID equals7c43c3359eb5815b682bdfa7a5c33f78b2df8742dbc63b4504bf5dd70eb034cc; docker stop optics-rebuild-portable-pg-20261114
Before stop, PostgreSQL catalog confirmed0 matching test database. Passed stop of only owned disposable server; --rm removes its anonymous test volume. Existing application/legacy containers and named volumes untouched. Runtime container_smoke passed afterward (runtime-only/non-root, no secret artifacts, live/ready/invalid-host, tenant login, detached crypto). User's independent RUNBOOK.md edits preserved and excluded from this change. No push/remotes or uploads.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
All exited0; no model changes, lock current, legacy discovery unchanged781 files/10 specifications/6 boundaries (static only; no refresh).
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
First documentation check exited1/Invalid task step because the newly deferred hosted item used unsupported R14-CI01 naming. Corrected uncommitted references to supported R14-M01 throughout this change without modifying/weakening the validator. Final check exited0, including dependency/completion/evidence negative controls. Hosted item remains pending, not falsely completed.
Command: git diff --check
Command: git diff --cached --check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python -c "import os,runpy; os.chdir('..'); runpy.run_path('rebuild/.tools/check_staged_audit.py',run_name='__main__')"
All exited0. Staged23 explicit source/docs/workflow files; local secret and ignored-artifact scan passed, narrow reviewed workflow allowlist retained. No SDK binary, QA image/context/log, .env, sample/private material or user RUNBOOK edits staged. No public application authorization or financial/stock/model code import of QA resolver; only test/operator tooling. No push or remote changes.

## T118 | failed
Task: R10
Step: R10-M05 initial verify-resources CLI bootstrap
Date: 2026-11-14
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run verify-resources
Exited1 before resource validation: SDK module imports application modules and Django settings had not been initialized. No database/tests/business operation ran; not a passing preflight. Original portable-preflight-windows.log retained. CLI now initializes Django consistently and returns sanitized QA_APP_CONFIGURATION for malformed configuration; final real preflights and8 new failure-path tests passed T119. No runtime/business code changed to hide the error.

## T117 | passed
Task: R10
Step: R10-M05 consolidated LOCAL audit and unique-case evidence reconciliation
Date: 2026-11-14
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python .tools/verify_audit_coverage.py
Passed reconciliation of all521 distinct discovered case IDs against the four completed T115 logs and exact3 T116 retries. Required each shard's observed unique IDs and Ran count to equal its original partition; required no overlap between shards, no missing/extra/skipped cases, only the3 documented TimeoutExpired errors in T115, exact equality of those IDs with T116 and final latest result ok for every ID. 518 passed in the full retry plus3 passed on targeted rerun; do NOT add retries as new coverage or reclassify T115 as passed. Sorted normalized case-ID SHA25622e92b3e09afe2394358d65d7699362e7421b48f7718bd6f8e7ec949a869b437. Persisted partitions/endpoints/counts/durations/error IDs and explicit uninterrupted_green_run=false in audit/2026-11-14-regression-shards.json. This is consolidated full-case LOCAL coverage after environmental retries, NOT an uninterrupted green suite or CI run. Initial T112–T115 outcomes remain intact. T077 collision-era results are superseded by fresh, independently named test databases; none of those old shared-DB results reused.
Together with T111, verified coverage is521 Django cases,46 browser cases and48 policy cases. No source business behavior changed during the audit; Docker resource/server isolation was corrected. Scoped source review and remaining closure gates documented in VALIDATION_AUDIT.md. This closes only consolidated_validation_audit; M05 remains in_progress and M06 pending. Clean-checkout verification portability is a separate pending task; official SDK/profile/trust/sandbox/final lifecycle/chain gates remain unverified. Resource enlargement does not prove PostgreSQL engine fault recovery or production capacity.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait db
Passed recreation of only the development db service with existing named volume retained. Actual df -h /dev/shm reported512M for both db and independent audit-db. No image rebuild/model/migration needed; existing web8101/other8100 service port unchanged.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Both passed after resource change: runtime read-only directory/DDL/write denial, non-root/runtime-only image boundaries, live/ready/invalid-host, existing tenant login and two-curve detached crypto. No real issuance/provider keys activated; no full manual-data reconciliation claimed after T114 server recovery.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T audit-db psql -U optics_rebuild_owner -d postgres -Atc "SELECT count(*) FROM pg_database WHERE datname LIKE 'test_optics_rebuild_audit2_g%_20261114'"
Returned0: all four fresh retry databases destroyed by Django normally. On development server, verified exact leftover first-run test_optics_rebuild_audit_g3_20261114 owner and zero connections, then DROP of that name only exited0; other first-run test databases destroyed normally. See CLEANUP.md. No legacy access/reset, source deletion, migration removal, volume deletion or push/remotes change.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml --profile test stop audit-db
Passed stop of audit server only, named volume retained; runtime container smoke repeated afterward and passed, proving web/main db remain available independently. Both temporary execution-state helper processes exited0 with their requests cleared after test processes finished. No persistent power configuration changed.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml config --quiet
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
All exited0. No model changes; committed lock remains current. Dependency/completion checks passed including audit evidence; discovery remains781 tracked legacy files/10 specifications/6 boundaries, static only and no inventory refresh. CI workflow shm option is configuration-only here; GitHub workflow has not run and no push authorized.
Command: git diff --check
Command: git diff --cached --check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python -c "import os,runpy; os.chdir('..'); runpy.run_path('rebuild/.tools/check_staged_audit.py',run_name='__main__')"
All exited0. Staged12 explicitly selected files only; narrow scope checker additionally permits the reviewed .github/workflows/rebuild.yml resource option alongside rebuild/docs paths. Ignored SDK/cache/log/private material excluded and existing local secret values not present in staged blobs; no secret values printed. Line-ending warnings only. Scope reviewed: Docker/CI resource isolation, audit evidence/plan/runbook/cleanup metadata; no financial/model/business behavior or legacy changes.

## T116 | passed
Task: R10
Step: R10-M05 exact retry of3 standby-interrupted external-tool cases
Date: 2026-11-14
Command: save OSM_REBUILD_DB_NAME/PORT; set optics_rebuild_audit_timeouts_20261114/55433; pwsh -NoProfile -File rebuild/pdm.ps1 run manage-migration test sales_tests.test_signature_policy.SignaturePolicyTests.test_resigned_policy_identifier_or_digest_substitution_rejected sales_tests.test_qr_source.QrSourceTests.test_real_signature_reference_source_and_qr_association sales_tests.test_reference_verification.ReferenceVerificationTests.test_independent_xmlsec_core_verification_and_empty_coverage_attack_rejection --verbosity 2 --noinput 2>&1 | Tee-Object -FilePath rebuild/.tools/full-audit-timeout-retest.log; preserve child exit and restore both env overrides in finally.
3/3 passed in104.457s, exit0. Actual local Docker C14N/XMLsec controls with unchanged30s process bounds; no timeout increase, skip, result override or business-code patch. User confirmed keeping machine awake. These are SimpleTestCase controls; runner explicitly skipped unused DB setup, so no new PostgreSQL proof from this rerun alone. Mathematical/reference/source/policy checks remain QA-only, not official profile/trust/QR/provider acceptance. Exact failed IDs from T115 only, no additional coverage count.

## T115 | failed
Task: R10
Step: R10-M05 complete fresh-server521-case retry, with3 workstation standby tool timeouts
Date: 2026-11-14
Command: pwsh -NoProfile -File rebuild/.tools/run_audit_retry.ps1 -Shard N (N=1..4). Helper saves DB_NAME/PORT, sets PORT55433 and NAME optics_rebuild_audit2_gN_20261114, runs pdm.ps1 run manage-migration test with the corresponding committed manifest group labels and --verbosity 2 --noinput, retains child exit/log and restores overrides in finally. Labels/counts in audit/2026-11-14-regression-shards.json; no failfast and no same-test-DB concurrency.
Group1:128 tests/8491.671s/errors1/exit1. Group2:128 tests/8608.352s/errors1/exit1. Group3:128 tests/4818.809s/OK/exit0. Group4:137 tests/8666.903s/errors1/exit1. All521 ran;518 passed,3 errored, no assertion failures. All399 database-enabled cases completed successfully on the dedicated PostgreSQL16.15 server; errors are3 SimpleTestCase Docker canonicalization subprocess.TimeoutExpired records during confirmed workstation standby/resume, including negative remaining timeout values around-3387s. System Kernel-Power506/507 and observation of clock jumps retained locally; a temporary wake request did not prevent all standby events. Wall durations are not performance measurements. No recurrence of shared-memory exhaustion, native PG crash, closed-connection cascade or migration failure on512MB audit-db. Do not mark this run passed; exact3 failures retried in T116 after user confirmed keeping device awake. Logs full-audit-retry-gN.log retained, source/constraints/timeouts unchanged.

## T114 | failed
Task: R10
Step: R10-M05 full PostgreSQL audit, first isolated-database shards on shared development server
Date: 2026-11-14
Command: pwsh -NoProfile -File rebuild/.tools/run_audit_shard.ps1 -Shard N (N=1..4), using labels in audit/2026-11-14-regression-shards.json, OSM_REBUILD_DB_PORT=55432 and optics_rebuild_audit_gN_20261114.
All4 commands exited1. Group1:128 tests/6430.303s/errors62; group2:127 tests/6556.221s/errors61 (128 discovered; class setup also failed); group3:128 tests/6289.418s/errors57; group4:137 tests/6555.624s/errors70. These are error records including teardown cascades, NOT250 independent business defects or a passing aggregate. Original logs full-audit-gN.log retained. Wall times include workstation standby events confirmed from System Kernel-Power506/507; temporary system-only execution-state helper requested while verified test processes remain alive, without persistent power-plan/display changes.
First database failures include psycopg.errors.DiskFull resizing32MB PostgreSQL dynamic shared-memory segments. Actual Docker /dev/shm limit64MB verified using df. PostgreSQL16.15 server logs subsequently show signal11/Segmentation fault, termination of other backends, recovery and readiness; resulting closed connections/recovery failures invalidate full-suite verification. Do not infer a fixed PostgreSQL engine defect from a larger resource limit alone. Existing runtime container smoke passed after recovery, including tenant login/live/ready/runtime-only/crypto; not a full reconciliation of any manually entered data.
Changed compose db shm_size to512mb and CI PostgreSQL service --shm-size=512m. Added opt-in audit-db profile on127.0.0.1:55433, distinct named volume and512MB shm; verified healthy and actual512M /dev/shm. Full retry uses fresh optics_rebuild_audit2_gN_20261114 databases on that separate server; same unchanged521-case set. No financial code, migration, role model, official gate or provider resource altered to make tests pass. Retry result remains outstanding; T077/M05/audit not closed by this entry. CI resource limit updated but clean-checkout Windows/tool/SDK resource gap remains unverified, and no CI run/push is claimed.

## T113 | failed
Task: R10
Step: R10-M05 audit shard invocation setup, corrected before database test runs
Date: 2026-11-14
Command: pwsh -NoProfile -File rebuild/.tools/run_audit_shard.ps1 -Shard N (N=1..4)
Initial helper preflight rejected discovered labels containing the rebuild namespace; after permitting the namespace, each invocation failed importing rebuild from manage.py's working directory (1 loader error, no database setup, exit1). Discovery helper also initially needed rebuild added to sys.path. Corrected command labels strip only the leading rebuild namespace, retaining the same test class/method set. Initial failed logs retained as full-audit-gN-label-failure.log; none counted as application-test success. Final runs use the corrected labels from audit/2026-11-14-regression-shards.json, whose groups have128+128+128+137 cases; pre-launch equality checked all521 normalized case IDs exactly once. No production/source behavior changed to address invocation errors.

## T112 | blocked
Task: R10
Step: R10-M05 sequential full PostgreSQL audit, superseded by isolated shards
Date: 2026-11-14
Command: save OSM_REBUILD_DB_NAME; set optics_rebuild_full_audit_20261114; pwsh -NoProfile -File rebuild/pdm.ps1 run test 2>&1 | Tee-Object -FilePath rebuild/.tools/full-audit-tests.log; preserve child exit; restore DB override in finally.
521 cases discovered, no failfast. Sequential run deliberately interrupted after progress through foundation/access/workspace/clinical and into catalog; no final test summary, therefore NOT a passing full-suite result and does not close T077. Monitoring connection timed out/restarted; durable log and live Python/database activity checked before action. Only verified manage.py test process20416 stopped; runtime and legacy databases not touched. Complete unchanged case set restarted across four independent test_optics_rebuild_audit_gN_20261114 databases to reduce elapsed time. Full original log retained with explicit incomplete marker; no successful-case count from it included in final totals.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T db psql -U optics_rebuild_owner -d postgres -Atc "SELECT datname,pg_get_userbyid(datdba),(SELECT count(*) FROM pg_stat_activity a WHERE a.datid=d.oid) FROM pg_database d WHERE datname='test_optics_rebuild_full_audit_20261114'"
Verified exact generated test database, expected optics_rebuild_owner, zero connections before cleanup.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T db psql -v ON_ERROR_STOP=1 -U optics_rebuild_owner -d postgres -c "DROP DATABASE test_optics_rebuild_full_audit_20261114"
Exited0/DROP DATABASE. Only interrupted scratch database removed, without FORCE or terminating other sessions. Runtime/legacy/other test DBs untouched; logs retained.

## T111 | passed
Task: R10
Step: R10-M05 consolidated audit — complete browser and policy regression only
Date: 2026-11-14
Command: save OSM_REBUILD_DB_NAME; set optics_rebuild_browser_audit_20261114; pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser 2>&1 | Tee-Object -FilePath rebuild/.tools/full-audit-browser.log; append FULL_BROWSER_EXIT from child LASTEXITCODE; restore previous DB override in finally.
46/46 actual Chromium browser tests passed in553.250s; exit0. Dedicated test_optics_rebuild_browser_audit_20261114 created/migrated/destroyed normally. Complete desktop/mobile/no-JS workflows exercised: accounting, billing, candidate diagnostics, catalog, clinical attachments, buyer document types, fiscal setup, inventory/barcodes/matrix/reservations/transfer/count/tracking, invoices, journal/reversal, orders, registers, reports, shifts, taxes, invitations/workspace. Synthetic fixtures only; no runtime data or real providers/keys activated. Broken-pipe request diagnostic during catalog navigation did not fail the test suite.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-policy 2>&1 | Tee-Object -FilePath rebuild/.tools/full-audit-policy.log
48/48 policy/unit cases passed in0.006s; exit0. Pure policy results do not prove database/session isolation.
Limit: full PostgreSQL Django suite (521 discovered tests) still running separately at time of this entry; this evidence does NOT close T077, consolidated_validation_audit, M05 or any official compliance gate. See VALIDATION_AUDIT.md for review scope and confirmed clean-checkout CI resource/Windows-path gap. No push, remotes, legacy code/database, migrations, runtime setup or production gates changed.

## T110 | passed
Task: R10
Step: R10-M05 authorized candidate diagnostics list/readiness/history UI (ADR0051)
Date: 2026-11-14
Command: save OSM_REBUILD_DB_NAME; set optics_rebuild_candidate_ui; pwsh -NoProfile -File rebuild/pdm.ps1 run test -k CandidateDiagnosticViewTests --failfast 2>&1 | Tee-Object -FilePath rebuild/.tools/candidate-ui-tests.log; retain child exit; restore previous override in finally.
Final3/3 PostgreSQL HTTP cases passed in61.461s after T107/T109 fixture-only corrections. Dedicated test_optics_rebuild_candidate_ui created/migrated/destroyed normally. Server chooses live recovered claim despite old claim_id query, local history10/page and independent SDK page, invalid/out-of-range page handling, redacted HTML/no main action controls, POST405, same audit/business/candidate/proof/diagnostic counts measured AFTER login. Scope/link checks owner vs cashier, grant and branch withdrawal, unknown/cross-company404, obsolete profile scope empty before counts/details404, generic409 suppresses raw validation message. Evidence creation uses explicit SDK/bundle storage stubs; no fresh provider/crypto approval from UI data. Existing live-claim/source guard retained, not a general abandoned/reversed history reader.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run playwright install chromium
Passed installation of matching Chromium/headless1248 (Chrome for Testing156.0.8078.4), FFmpeg1013/Winldd1007 into user browser cache; no project dependency/lock change. T108 missing-runtime result retained as blocked, not pass.
Command: save OSM_REBUILD_DB_NAME; set optics_rebuild_candidate_browser; pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser -k CandidateDiagnosticBrowserTests --failfast 2>&1 | Tee-Object -FilePath rebuild/.tools/candidate-browser-tests.log; retain child exit; restore previous override in finally.
2/2 actual Chromium cases passed in29.169s on dedicated test_optics_rebuild_candidate_browser, destroyed normally. Authenticated synthetic tenant flow invoice->list->readiness, current/historical local evidence and all3 SDK labels/closed gates, native details visible, no main forms/buttons/raw hidden reason/schema metadata, no horizontal overflow at1440desktop and390phone with JS disabled. Screenshots .tools/ui-artifacts/candidate-diagnostics-desktop.png and candidate-diagnostics-phone.png visually reviewed: readable RTL, wrapped fingerprint, spaced panels, no clipping. Synthetic financial activation isolated in test fixture; no runtime/production invoice activation or actual keys. Browser fixtures use stubs for saved diagnostic observations, not live SDK/provider calls.
Command: save OSM_REBUILD_DB_NAME; set optics_rebuild_invoice_ui_regression; pwsh -NoProfile -File rebuild/pdm.ps1 run test -k validation_history_http --failfast 2>&1 | Tee-Object -FilePath rebuild/.tools/invoice-ui-regression.log; retain child exit; restore previous override in finally.
2/2 prior invoice-history PostgreSQL HTTP regression cases passed in38.407s on dedicated test_optics_rebuild_invoice_ui_regression, destroyed normally. Pagination/redaction/empty/no-side-effects/status/unsafe metadata/scope preserved with new conditional invoice link. Total7 distinct final cases:5 new (3HTTP+2browser) and2regression. Earlier failed/blocked attempts T107–109 not counted; no SQLite/same-test-DB concurrency/full-suite/CI claim. T077 clean full-suite rerun remains outstanding.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
All exited0; no model/migration/role/session/dependency changes. GET-only view scope and paged values prevent raw reports/XML/private context from reaching new HTML; current claim comes from server, generic409 on invalid evidence. No key/config/tool access or signing/resumption/issuance/submission/download endpoints added. Immutable role templates and no superuser bypass retained.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Passed, manifest list cd1dde12caff5618328b50036693642e3f86ecb284dd957c70218d481eb4129c (manifest e5cfaaa6fdaac28f64027dd6f7135ce14e99e4c65c3791deb59ab620bf39da47). Browser runtime/screenshots/raw caches/secret material excluded.
Command: save OSM_REBUILD_WEB_PORT; set8101; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait web; restore previous override in finally.
Updated web8101 healthy; existing DB volume retained, other8100 process untouched; no migrations required.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Both passed runtime restrictions/non-root/runtime-only/no secrets-artifacts, ready/live/invalid-host/crypto and existing tenant login page. New authenticated UI exercised on isolated test server, not seeded into runtime DB/manual user flow. No actual deployment manifest/key or official/finalization/chain/production gates enabled. Next final-artifact lifecycle and official evidence gates recorded in STATUS.json. No push/remotes/legacy changes.


Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
All exited0. Rebuild dependency/completion-evidence checks passed; discovery unchanged781 tracked legacy files/10 specifications/6 boundaries (static only). No legacy edits/deletions/inventory refresh or migration cleanup. Diff line-ending warnings only. No push/remotes changed.

## T109 | failed
Task: R10
Step: R10-M05 candidate diagnostics UI read-only measurement (ADR0051)
Date: 2026-11-14
Command: dedicated OSM_REBUILD_DB_NAME=optics_rebuild_candidate_ui; pwsh -NoProfile -File rebuild/pdm.ps1 run test -k CandidateDiagnosticViewTests --failfast; restore previous override in finally.
Rerun stopped after2 in40.243s: fixture measured audit count before login, then observed one authentication audit after login. Diagnostic page content/pagination assertions passed, but read-only count assertion failed. Moved baseline after successful login so reads/GET-only POST rejection, not authentication, are measured; no application audit behavior suppressed. DB destroyed normally; final rerun required.

## T108 | blocked
Task: R10
Step: R10-M05 candidate diagnostics browser verification runtime (ADR0051)
Date: 2026-11-14
Command: dedicated OSM_REBUILD_DB_NAME=optics_rebuild_candidate_browser; pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser -k CandidateDiagnosticBrowserTests --failfast; restore previous override in finally.
Collected2, stopped after first in16.837s: Playwright headless Chromium1248 executable absent. Browser verification blocked, not passing/skip; no visual review claimed. Requested matching runtime with pwsh -NoProfile -File rebuild/pdm.ps1 run playwright install chromium. Test DB destroyed normally. Final real browser rerun required.

## T107 | failed
Task: R10
Step: R10-M05 candidate diagnostics UI initial HTTP fixture (ADR0051)
Date: 2026-11-14
Command: dedicated OSM_REBUILD_DB_NAME=optics_rebuild_candidate_ui; pwsh -NoProfile -File rebuild/pdm.ps1 run test -k CandidateDiagnosticViewTests --failfast 2>&1 | Tee-Object -FilePath rebuild/.tools/candidate-ui-tests.log; restore previous override in finally.
Collected3; first obsolete-source case passed, second failed during fixture setup (AttributeError: valid_sdk helper missing), stopped after2 in40.493s. Added the fixture helper alias and made username input explicit; no application rule relaxed. DB destroyed normally. Completion requires rerun; initial failure is not passing UI evidence.

## T106 | passed
Task: R10
Step: R10-M05 saved candidate readiness/recovery diagnostic projection (ADR0050)
Date: 2026-11-14
Command: save OSM_REBUILD_DB_NAME; set optics_rebuild_candidate_readiness; pwsh -NoProfile -File rebuild/pdm.ps1 run test -k CandidateReadinessTests --failfast 2>&1 | Tee-Object -FilePath rebuild/.tools/candidate-readiness-tests.log; retain child exit; restore previous override in finally.
3/3 PostgreSQL cases passed in383.127s, dedicated test_optics_rebuild_candidate_readiness created/migrated/destroyed normally. Missing/current local proof, SDK failed/blocked/passed, no-SDK marker, recovery with historical local/SDK indicators and current-claim recheck sequencing covered. Old-claim read denied. Candidate/proof/diagnostic/audit and financial/stock counts unchanged by reads; tool mocks not called. Same-source distinct candidate counts isolated; unknown UUIDs denied. Superuser flag alone cannot bypass, role/branch revocation and cross-company access denied before proof counts. These tests seed immutable evidence through explicit storage-boundary SDK/bundle stubs, NOT actual new SDK/math/provider acceptance; real signed pipeline remains T105. No network/key/config/engine reads by readiness, no automatic claim/recovery transition. Long returned runtime recorded without performance/full-suite inference; T077 clean full-suite/CI rerun outstanding.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k CandidateReadinessBoundaryTests --failfast
1/1 passed in0.000s. Malformed report/source binding, mismatched candidate and unsupported authority bits/types rejected without raw values. Pure helper case is not SQL/session/tenancy evidence. Added after initial PostgreSQL runner collected3; combined4 distinct new cases, no repeated/double-counted result.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
All exited0, no system/pending model/lock changes, no new migrations/roles/HTTP/CLI/session behavior. Read-only means no persistent row changes, with a SELECT FOR UPDATE access fence to serialize authorization/evidence writers. Projection does not execute cryptographic validation or attest current file/secret/provider availability. All readiness/issuer/provider/finalization/chain/production gates stay closed even for saved local proof plus SDK passed.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Passed, manifest list bc71afeb764322245a536aa050d709b64a5048e7e15de6fe16aaaf039b2f15ad (manifest c7c06c1fc9ffcf7bfde9d28adaf31f11f9b8f8c2e84c62e3d0c1617ee8631d1b). No actual deployment secrets/raw cache/test artifacts embedded.
Command: save OSM_REBUILD_WEB_PORT; set8101; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait web; restore previous override in finally.
Updated web8101 healthy, existing volume retained, other8100 process untouched; no migrations required.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Both passed runtime privilege/non-root/runtime-only/no secrets-artifacts, ready/live/invalid-host/crypto and existing tenant login page. Direct Django import of CandidateReadiness/candidate_readiness_for and constant closed-gate assertions passed. Not a new UI or authenticated manual readiness flow; no actual manifest/key enabled. Next authorized presentation/history and official/final lifecycle gates recorded in STATUS.json. No legacy/push/remotes changes.


Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
All exited0. Rebuild dependency/completion evidence checks passed. Discovery unchanged781 legacy files/10 specifications/6 boundaries (static only); no legacy edits/deletions/inventory refresh/migration cleanup. Diff line-ending warnings only. No push/remotes changed.

## T105 | passed
Task: R10
Step: R10-M05 protected SignedInfo composition and atomic local signed candidate/proof worker (ADR0049)
Date: 2026-11-14
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k SignedCandidateTests --failfast 2>&1 | Tee-Object -FilePath rebuild/.tools/signed-candidate-tests.log; retain child exit.
2/2 passed in70.816s. Actual new application composer (no copied SDK/test XML template) builds scaffold/certificate/policy/properties/references from checked exact unsigned source, uses protected encrypted synthetic key, signs C14N1.1 SignedInfo with DER-to-raw64 conversion, builds explicit QA QR and verifies full identical bytes. Real Docker canonical engines and pinned full-invoice QA XSD plus genuine ECDSA/reference/policy/source checks for simplified/secp256k1 and standard/secp256r1. Independent xmlsec1 verifies2/2 for both. Known QR seller/VAT/UTC timestamp and total115.00/VAT15.00 constants asserted independently; raw64 length and unchanged financial canonical digest checked. Wrong exact source/hash and atomic invocation rejected before key access. All provider/issuer/full-XAdES/QR approval/finalization/production flags false. Original SDK/relative-transform/schema/QA representation compatibility gates not closed.
Command: save OSM_REBUILD_DB_NAME; set optics_rebuild_signed_worker; pwsh -NoProfile -File rebuild/pdm.ps1 run test -k ProtectedSignedWorkerTests --failfast 2>&1 | Tee-Object -FilePath rebuild/.tools/signed-worker-tests.log; retain child exit; restore previous override in finally.
3/3 PostgreSQL cases passed in209.925s on dedicated test_optics_rebuild_signed_worker, created/migrated/destroyed normally. Genuine stored unsigned source/generation hash/baseline candidate to selected public context/external encrypted key/full actual composition and verification, atomically saved new candidate/local proof with exact source hashes; independent xmlsec1 refs2/2 on persisted bytes. Public Linux engine bytes copied into temporary host fixture only to match deployment pin while cross-platform test adapters execute that engine in Docker; no canned positive engine result. Replay returns same pair with one composer call, financial/stock effects unchanged, candidate remains unverified. Separate storage-boundary stubs exercise audit rollback of both rows, a barrier forces two distinct random raw outputs under one operation intent and one pair commits; recovery/revocation/cross-company scope prevents publication. Stubs are not cryptographic/provider evidence. No caller XML/digest/keys/config on worker API; all processing outside DB transaction and existing SQL current-claim fences used inside paired write. No shared DB collision/SQLite/full-suite/CI claim; T077 outstanding.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k ProtectedSigningTests -k VerificationContextTests -k StampCryptoTests --failfast
16/16 relevant regression cases passed in1.442s, including actual two-curve encrypted provider/independent OpenSSL primitive checks and context/bounds/secret failures. Total21 distinct local cases:5 new and16 regression,3 PostgreSQL. No new provider/sandbox/official certificate calls or real secret material. Synthetic private fixtures outside repository cleaned by test harness; no raw key/password copied to tracked files/DB/manifest/logs.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
All exited0; no system issues/pending model/lock changes or new migrations. Existing0027/0028 latest; no role-template/auth/session/HTTP/CLI changes. No financial/counter/chain/final artifact operations introduced.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Passed, manifest list6848d663ef6402c73fbf2134fe9f9bb9b9fa324f38336828116b1332e7e10bb5 (manifest118a59146dcadba77cab4de4f3255cba3c965b2ce63d6f263c9d8e45dd7d945f). No actual secrets/raw cache/test artifacts embedded.
Command: save OSM_REBUILD_WEB_PORT; set8101; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait web; restore previous override in finally.
Healthy updated web8101, existing DB volume retained, other8100 process untouched, no migrations required.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Both passed runtime privilege restrictions/non-root/runtime-only/no secret-artifacts, ready/live/invalid-host/crypto and existing tenant login page. Direct Django import of sales.signed_worker succeeded; boolean-only assertion confirmed empty verification manifest/pin and both signing roots. No actual deployment signing configuration or authenticated manual flow claimed. Signed candidates/proofs remain local QA diagnostics, not official final artifacts/issuer trust or issuance/chain advancement. Next readiness/recovery/official gates recorded in STATUS.json. No push/remotes/legacy changes.


Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
All exited0. Rebuild dependency/completion evidence checks passed; discovery unchanged781 tracked legacy files/10 specifications/6 boundaries, static only. No legacy edits/deletions/inventory refresh or migration cleanup. Diff line-ending warnings only. No push/remotes changed.

## T104 | passed
Task: R10
Step: R10-M05 external encrypted test signing-material boundary / fixed-domain probe (ADR0048)
Date: 2026-11-14
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k ProtectedSigningTests --failfast
Initial4/4 passed in0.169s. Fresh synthetic encrypted PKCS8/key/password fixtures created in randomized temporary home directories outside repository, cleaned automatically. Not real/provider material. No secrets printed/copied into tracked files.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k ProtectedSigningTests -k VerificationContextTests -k StampCryptoTests --failfast
Final16/16 passed in0.870s (4 new material and12 existing context/primitive regressions), after application-root handling reviewed for flattened /app image layout vs host rebuild directory. Earlier16 passed1.095s, not counted twice. Actual encrypted PKCS8 ECDSA/prehashed verification on secp256k1/r1, existing independent OpenSSL bidirectional controls, password/key/cert/identity mismatch, plaintext key/missing/bounded files, repository/nested/overlapping roots, context/digest/atomic rejection and sanitized public-only outputs. Windows ACLs not tested/claimed.
Command: save OSM_REBUILD_DB_NAME; set optics_rebuild_signing_probe_final; pwsh -NoProfile -File rebuild/pdm.ps1 run test -k SigningProbeTests --failfast 2>&1 | Tee-Object -FilePath rebuild/.tools/signing-probe-final.log; retain child exit and restore previous override in finally.
3/3 PostgreSQL cases passed in51.440s on dedicated test_optics_rebuild_signing_probe_final, created/migrated/destroyed normally. Real external encrypted test material signing and independent signature verification; fixed-domain challenge changes after claim recovery. Access/current claim/source SQL fence and audit-only effects, candidate remains unverified, no FiscalArtifactProof/financial/stock effects. Recovery and role revocation after real signing discard response; cross-company rejected before signer. Missing secrets, corrupted signature response and audit rollback publish no successful probe/audit. No engine/secret access under database locks. Total19 distinct cases (7 new,12 regression),3 PostgreSQL. T103 unavailable initial session is not passing evidence. No full-suite/CI/T077 rerun or production/issuer/provider compliance claimed.
Runtime recovery: initial Docker API named pipe absent and execution session lost per T103. Requested Docker Desktop startup with hidden window, then docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait db; passed without volume/reset/database deletion. Read-only checks after final tests found no original test_optics_rebuild_signing_probe DB and no .optics-signer-qa-* temporary directories in test home. No broad cleanup performed.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
Final commands exited0, no system/pending model/lock changes. Earlier migration-check while Docker unavailable exited0 WITH a migration-history connection-timeout warning; it is not DB passing evidence, clean rerun after recovery succeeded without warning. No new models/migrations/role templates or HTTP/CLI. Existing auth/tenancy constraints unchanged.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Passed; manifest list c7c2a4ee1edb2d88f5042999f31fef5920801ebba0f8d0b6b706966bf9120676 (manifest afe271a476d4bb3b309d5f6da888f2bdd6205337389877163c66f93d9074c439). No actual secret/key/public manifest or raw SDK/schema cache embedded.
Command: save OSM_REBUILD_WEB_PORT; set8101; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait web; restore previous override in finally.
Healthy updated web8101; existing volume retained, other8100 process untouched; no migrations required.
Command: Get-Content -Raw -LiteralPath rebuild/.tools/container_protected_signing_control.py | docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -
Actual Linux container control passed for both curves with freshly generated temporary encrypted PKCS8/password outside /app,0600 permissions; changing key to0644 rejected, application-root secret path rejected. Temporary files cleaned. Public synthetic context constructed in control only; no deployed worker certificate/issuer verification claimed. Root layout correction is exercised by successful /tmp vs rejected /app control. All configured signing roots and public manifest settings asserted empty; no actual deployment secrets enabled. Ignored control script contains synthetic generation code only, not retained private material.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Both passed runtime privilege restrictions/non-root/runtime-only/no secrets-artifacts, readiness/live/invalid-host, crypto and existing tenant login page. Not authenticated manual ERP flow or real invoice signing. File adapter is exportable encrypted material in memory; no HSM/KMS/nonexportability/secure zeroization/Windows ACL/host attestation. Trusted read-only deployment and claim renewal on rotation remain requirements; mathematical signing cannot be rolled back though stale/unauthorized probe result is not returned. Next exact SignedInfo signing/assembly work and unresolved official gates recorded in STATUS.json. No push/remotes/legacy changes.


Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
All exited0. Rebuild dependency/completion evidence checks passed; discovery unchanged781 tracked legacy files/10 specifications/6 boundaries (static only). No legacy edits/deletions/inventory refresh or cleanup of migrations. Diff line-ending warnings only. No push/remotes changed.

## T103 | blocked
Task: R10
Step: R10-M05 protected test signing-material probe initial runtime interruption (ADR0048)
Date: 2026-11-14
Command: dedicated OSM_REBUILD_DB_NAME=optics_rebuild_signing_probe; pwsh -NoProfile -File rebuild/pdm.ps1 run test -k SigningProbeTests --failfast; restore previous override in finally.
Initial runner collected3 and began PostgreSQL setup/first case. Execution session33584 subsequently became unavailable (Unknown process id), so no completion/pass evidence retained. Docker API check then failed: dockerDesktopLinuxEngine named pipe absent. Initial PostgreSQL verification is blocked/unknown, never passing. Requested Docker Desktop startup without resetting/removing databases or volumes. Pure encrypted-material/crypto/context16 cases separately passed; final PostgreSQL rerun required with durable ignored output log.

## T102 | passed
Task: R10
Step: R10-M05 deployment-owned public verification context and configured evidence worker (ADR0047)
Date: 2026-11-13
Session closed: 2026-11-14 after staged scope/local-secret scan passed16 files and cached diff check exited0; verification dates above retained.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k VerificationContextTests --failfast
Initial4/4 passed in0.358s. Then corrected a test helper that rewrote supplied malformed manifests, ensuring malformed-shape cases exercise exact pinned bytes rather than only pin mismatch. Final combined run below includes all4 cases and is counted once.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k VerificationContextTests -k QrTlvTests -k FiscalXmlTests -k CanonicalHashBoundaryTests -k SdkProtocolTests --failfast
34/34 passed in0.384s:4 new context cases and30 transport/financial/hash/protocol regressions. New cases cover synthetic actual DER leaf preflight/expiry/curve, canonical public cert Base64/pin, manifest/raw hash/engine byte pin, explicit company/unit/test scope, missing file/no fallback, duplicated targets/JSON keys, wrong bool version, unknown/private-key fields, unsupported representations, malformed/deep/oversized input and sanitized errors. Engine fixture is deliberately non-executable bytes: only fingerprint preflight is tested, NOT new process/schema/provider evidence.
Command: save OSM_REBUILD_DB_NAME; set optics_rebuild_verification_context; pwsh -NoProfile -File rebuild/pdm.ps1 run test -k test_configured_context --failfast; restore previous override in finally.
Final3/3 PostgreSQL cases passed in37.312s after T101 fixture-only teardown fix. Dedicated test_optics_rebuild_verification_context created/migrated/destroyed normally, no shared DB collision. Actual pinned temporary manifest/certificate selection by saved company/test unit/time; storage verifier stubs explicitly test configured argument forwarding/engine-result pin/replay/manifest rotation conflicts. Missing/wrong-unit context, stale claim recovered during filesystem work and cross-company scope denied before verifier. Returned engine mismatch cannot persist evidence. These stubs do not prove actual signing/schema/provider acceptance; genuine exact-byte persisted bundle evidence remains T100. Test class now reuses only fixture helpers, avoiding inherited full-suite case duplication. Initial passing3 and repeated reruns not double-counted; failed T101 retained.
Command: save OSM_REBUILD_DB_NAME; set optics_rebuild_context_regression; pwsh -NoProfile -File rebuild/pdm.ps1 run manage-migration test sales_tests.test_artifact_proofs.ArtifactProofTests.test_evidence_exact_source_replay_rollback_and_failed_or_blocked_no_row --noinput --verbosity 2; restore previous override in finally.
1/1 PostgreSQL low-level evidence/replay/rollback/failure/blocked regression passed in15.045s on dedicated test_optics_rebuild_context_regression, destroyed normally. Optional deployment bindings are omitted from request fingerprint when absent, preserving existing trusted-worker operation inputs. Total38 distinct local cases:7 new and31 regression,4 PostgreSQL. No SQLite or full-suite/CI/session isolation claim; T077 rerun outstanding.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
All exited0; no new migrations/models/dependencies/role templates/HTTP/CLI or pending schema changes. No private keys, manifest or real deployment values created/configured; no remote/provider calls. Certificate preflight is not issuer trust. File/engine ownership/ACL/TOCTOU and online revocation are not established; trusted read-only deployment and claim renewal during rotation required. See ADR0047.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Passed, manifest list a6e8463350fb6a750e562549ea32a399c323018b5a548539e273e27ca6967c99 (manifest f555f334e0937ccf8395abd2967fa346da16162487d9998a2ec1d9bc919052ce). Test helpers excluded; public raw caches/manifest/cert/key not embedded.
Command: save OSM_REBUILD_WEB_PORT; set8101; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait web; restore previous override in finally.
Healthy updated web8101, existing DB volume retained; no migrations needed or other8100 process stopped.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Both passed runtime privilege restrictions, non-root/runtime-only/no secrets-artifacts, ready/live/invalid-host, two-curve crypto and existing tenant login page. Additional direct Django settings assertion in web confirmed VERIFICATION_MANIFEST and VERIFICATION_MANIFEST_SHA256 empty; passed with boolean-only output, no values printed. No configured worker success against a real deployment manifest or authenticated manual flow claimed. Protected private-signing material and official/finalization gates remain next, recorded in STATUS.json.


Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
All exited0. Dependency/completion evidence checks passed; discovery unchanged781 legacy files/10 specifications/6 boundaries, static only. No legacy edits/deletions/inventory refresh. Diff line-ending warnings only. No push/remotes changed.

## T101 | failed
Task: R10
Step: R10-M05 deployment verification context, isolated test fixture cleanup (ADR0047)
Date: 2026-11-13
Command: dedicated OSM_REBUILD_DB_NAME=optics_rebuild_verification_context; pwsh -NoProfile -File rebuild/pdm.ps1 run test -k test_configured_context --failfast; restore previous override in finally.
Initial inherited-fixture run3/3 passed in40.278s. Refactored the new test class to reuse only helpers, avoiding inherited test duplication in future full suites. That rerun collected3 but stopped after1 in12.357s with TypeError in aliased tearDown: zero-argument super() referred to the old base class. Explicit local tearDown now restores public schema and calls its actual parent. No application/authorization rule changed to pass. Dedicated DB destroyed normally. Final rerun required; this failed attempt is not completion evidence.

## T100 | passed
Task: R10
Step: R10-M05 persisted locally successful exact-byte proof evidence (ADR0046)
Date: 2026-11-13
Command: save OSM_REBUILD_DB_NAME; set optics_rebuild_proof_evidence; pwsh -NoProfile -File rebuild/pdm.ps1 run test -k ArtifactProofTests --failfast; restore previous override in finally.
11/11 PostgreSQL cases passed in1530.168s on dedicated test_optics_rebuild_proof_evidence, destroyed normally. Initial collection was4 new storage cases plus7 inherited reservation/claim regressions; two later cases executed separately below. Replay/context conflict, exact saved byte/context forwarding, no engine inside atomic, no success rows for failed/blocked, rollback including audit, stale recovery/post-engine revoked role/current-claim read/replay checks/cross-company denial, same-key concurrency, multiple attempts, SQL report/source/false-gate guards, stale direct insert, runtime insert/select and delete denial, owner update/delete rejection, additive0027/0028 and no public proof table. Storage engine stubs are explicitly NOT cryptographic/provider approval. Long runtime recorded as returned, no performance inference/full-suite claim.
Command: save OSM_REBUILD_DB_NAME; set optics_rebuild_proof_actual; pwsh -NoProfile -File rebuild/pdm.ps1 run test -k actual_signed_saved_candidate -k source_profile_change_during_verification --failfast; restore previous override in finally.
2/2 PostgreSQL cases passed in86.855s on dedicated test_optics_rebuild_proof_actual, destroyed normally. Corrected T099 synthetic SigningTime then recomputed SignedProperties digest and genuinely re-signed. Built candidate from saved unsigned bytes with fresh synthetic leaf/key; actual Docker canonical hash persisted/staged, actual C14N1.1/ECDSA/references/policy/QR/whole-invoice pinned QA XSD verification executed outside transaction, real local proof persisted and source hashes checked. No sample credentials, real patients, official certificate or provider call. Second case changed current fiscal profile during verification: source recheck denied persistence, no proof row. Combined13 distinct PostgreSQL cases (6 new and7 inherited); initial T099 failure retained, not counted as passing. Both test DBs independent of each other and existing runtime/shared test DB; no SQLite or concurrent same-DB tests.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k QrTlvTests -k FiscalXmlTests -k CanonicalHashBoundaryTests -k SdkProtocolTests --failfast
30/30 passed in0.136s. Combined43 distinct local cases; T077 full-suite/CI rerun not claimed. All QR/full-XAdES/provider/issuer/finalization/production gates remain false, candidate remains unverified; SQL source shape checks do not verify math. Failed/blocked engine results propagate with no success proof row; this is not complete verification-attempt history.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
All exited0, no pending model/lock changes or system issues. Models/migrations0027/0028 are additive; tenant auth/session architecture and role templates unchanged.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Build passed; image manifest list69db3bc0d03a6c5175590c3fd91f1203d6cde518864c6193fbee7dd26dca0df9 (manifest d80888d0802b16baa4cf092a7e16ce27070cf6461b41572946c43e415b32c46f). No dependency changes/raw caches/keys/test data included.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run migrate-all
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run configure-runtime
Both passed on independent rebuild DB,0027/0028 applied; existing volume retained.
Command: save OSM_REBUILD_WEB_PORT; set8101; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait web; restore previous override in finally.
Web recreated healthy8101; no other port8100 process stopped.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Both passed: non-root runtime-only/no secrets/artifacts; live/ready/invalid-host, two-curve detached crypto and existing tenant login page. No authenticated manual-user flow or new HTTP proof route. Next deployment-owned protected verification/signing context and remaining gates recorded in STATUS.json; no chain advance/production issuance/push.


Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
All exited0. Dependency/completion-evidence checks passed. Discovery unchanged781 tracked legacy files/10 acceptance specifications/6 boundaries; static only. No legacy edits/deletions/inventory refresh. Diff line-ending warnings only. No push/remotes changed.

## T099 | failed
Task: R10
Step: R10-M05 persisted bundle evidence, real signed fixture initial attempt (ADR0046)
Date: 2026-11-13
Command: dedicated DB override OSM_REBUILD_DB_NAME=optics_rebuild_proof_actual; pwsh -NoProfile -File rebuild/pdm.ps1 run test -k actual_signed_saved_candidate -k source_profile_change_during_verification --failfast; restore previous override in finally.
Collected2, stopped after first test in1417.456s with SignedInfoError: Signing time differs from expected immutable source context. Synthetic template retained a fixed SigningTime even after its fixture instant was updated to the saved preparation. The verifier correctly refused; no proof success claimed. Corrected the test fixture SigningTime to saved canonical UTC-Z time before refreshing SignedProperties digest and genuine re-signing. No verifier rule relaxed. Dedicated test database was destroyed normally; repeat required.

## T098 | passed
Task: R10
Step: R10-M05 exact-byte diagnostic proof orchestration (ADR0045)
Date: 2026-11-13
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k ProofBundleTests --failfast
4/4 passed in66.318s after T097 adapter correction. Complete synthetic signed simplified invoice: actual Docker xmllint full UBL QA schema, canonical SignedInfo/properties/invoice, actual ECDSA/reference/policy/QR/source checks and independent xmlsec1 refs2/2. Source SHA256 shared across component proofs, full reference equality and explicit schema/QR profile binding, all finalization/trust/provider/full-XAdES/QR approval gates false. Test fixture QR moved before cac:Signature for valid UBL ordering; original signed financial bytes/digests retained under excluded-node transforms. No production signer or generated business output added.
Actual negative controls: original SDK schema fails V2, alternate expected policy rejected, excluded QR key mutation rejected despite intact math. Boundary stubs separately reject source/reference/profile stitching, propagate unavailable schema, and reject mutable buffers/empty input/atomic before engines. Boundary stubs are not actual schema/cryptographic/provider evidence. No imported report API.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k QrTlvTests -k FiscalXmlTests -k CanonicalHashBoundaryTests -k SdkProtocolTests --failfast
30/30 passed in0.105s. Total34 distinct local cases, initial failed T097 not counted as passing. No database setup or new DB/schema/HTTP/roles/dependencies; pure tests do not prove permissions/session/tenancy or current claim. No full-suite/CI run, T077 outstanding. No external business/provider calls or official compliance claim. T069/T091/T094 and QA profile/provider/issuer gates preserved.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Exited0, no issues. No container rebuild/restart or database writes;8101 current image remains T094, these internal helpers are not deployed in that image. Next authorized persistent bundle evidence service and blockers recorded in STATUS.json. No production signing/final artifact/chain advancement/issuance enabled.


Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
All exited0. Rebuild dependency/completion evidence checks passed; discovery unchanged781 legacy files/10 source-linked acceptance specifications/6 boundaries, static only. No legacy edits/deletions/inventory refresh. Diff line-ending warnings only. No push or remote changes.

## T097 | failed
Task: R10
Step: R10-M05 exact-byte proof orchestration (ADR0045), initial test adapter
Date: 2026-11-13
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k ProofBundleTests --failfast
First collected4 cases, stopped after1 in17.339s with TypeError: UblSchemaResult received init=False envelope_structure_verified from serialized Docker report. This was an actual failed test, not passing engine/application acceptance. Corrected only the test adapter to construct explicitly init=True dataclass fields; positive schema checks continue to use actual Docker xmllint, not canned data. Rerun required before milestone completion.

## T096 | passed
Task: R10
Step: R10-M05 independent financial source / signature / QR association (ADR0044)
Date: 2026-11-13
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k QrSourceTests --failfast
5/5 passed in170.670s; runner collected original5 cases before the independent standard/second-curve case was added. Real Docker xmllint C14N1.1 transports used, fresh ECDSA verification/reference digest checks, independent xmlsec1 verifies2/2 on complete synthetic signed simplified invoice. Source snapshot regenerated and exact raw source proof correlated. Mutation of excluded QR seller/total/hash/signature/key/certificate-signature bytes rejected after intact reference/signature verification. Changed trusted financial source and candidate financial tampering rejected; certificate substitution, explicit-profile/no-fallback and nonindependent QR-bearing context rejected. Base64 versions of raw QA hash/signature refused. All private material freshly generated synthetic, no sample/provider credentials.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k standard_invoice_other_supported_curve --failfast
1/1 passed in38.735s: complete synthetic standard invoice with explicit commercial buyer/payment/supply context, secp256r1, fields1–8 only. First5 cases used secp256k1/simplified. These independent cases use actual engine invocations; no shared DB or business writes. Combined6 new cases, not double-counted. Mathematical/profile association only, not SDK/schema/full-XAdES/provider/trust approval; certificate.signature bytes are matched, not issuer-verified. Tag7 signs SignedInfo, not independently tag6.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k QrTlvTests -k FiscalXmlTests -k CanonicalHashBoundaryTests -k SdkProtocolTests --failfast
30/30 passed in0.142s (6 transport and24 financial/hash/protocol regressions). Total36 distinct local cases. Existing boundary stubs are not additional actual SDK evidence. No database setup, no PostgreSQL/session/authorization proof inferred, no new DB models/migrations/role/HTTP/dependencies. Full-suite/CI/T077 rerun not claimed; T069/T091/T094 and QR representation/issuer trust remain open.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Exited0, no issues. No Docker rebuild/restart: current8101 image remains T094, not these internal new helper modules. Primary ZS03 URL found via official-domain search; existing local PDF SHA2569049935ee34f9d491c592151506984944d036b5f946f77b443321bf580e704d4 rechecked unchanged. Source section4.1 tag interpretation reviewed; no claim of provider representation or sandbox. No external business/provider calls, chain advance or issuance. Next task/blockers recorded in STATUS.json.


Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
All exited0. Dependency/completion-evidence checks passed; discovery unchanged781 tracked legacy files/10 acceptance specifications/6 boundary checks. Static only, no inventory refresh/deletions/legacy changes. Diff line-ending warnings only. No push/remotes changed.

## T095 | passed
Task: R10
Step: R10-M05 QR TLV transport / explicit expected-byte binding (ADR0043)
Date: 2026-11-13
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k QrTlvTests --failfast
6/6 passed in0.030s. Full synthetic unsigned financial invoices contain opaque artificial binary cryptographic fields, NOT genuine signatures/certificates. Both explicit document kinds, Arabic UTF8 octet bounds, binary preservation, every tag substitution, canonical Base64/length/order/truncation/duplicates/missing/trailing/UTF8/control rejection, wrapped/duplicate/missing root QR, MIME/nested markup/DTD and malformed expected context covered. All approval/trust/finalization flags remain false.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k QrTlvTests -k FiscalXmlTests -k CanonicalHashBoundaryTests -k SdkProtocolTests --failfast
30/30 passed in0.090s:6 new and24 regression controls, no database setup; first probe not counted twice. Existing process-boundary stubs in regression tests are not new real-engine/SDK approval. No DB/permissions/session changes and no PostgreSQL tenancy evidence inferred. No full-suite/CI/provider/sandbox verification; T077 outstanding. No Docker rebuild required for this internal unexposed helper; existing8101 image remains T094 and does not yet contain this module.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Exited0; no system-check issues. No dependencies/models/migrations/financial or stock writes. Primary source review: ZS03 pinned PDF SHA2569049935ee34f9d491c592151506984944d036b5f946f77b443321bf580e704d4 unchanged, section4.1 pp25–26 extracted text reviewed. Live official URL returned502; no substitute source or provider call. Transport matching does not settle cryptographic representations, source semantics or trust. Next work recorded in STATUS.json.


Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
All exited0. Rebuild dependency/evidence checks passed; discovery unchanged781 tracked legacy files/10 specifications/6 boundary checks, static evidence only. No legacy edits or deletions/inventory refresh. Diff check has line-ending warnings only. No push or remote changes.

## T094 | passed
Task: R10
Step: R10-M05 restricted UBL signature envelope and whole-invoice XSD diagnostics (ADR0042)
Date: 2026-11-13
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k complete_invoice_current_policy_signature_envelope --failfast
Initial1/1 integration probe passed in26.354s: full synthetic financial invoice assembled with proper UBL scaffold, genuine current-policy/SignedPropertiesV2 ECDSA signature/references, UTC-Z retained and canonical financial-source digest unchanged. xmlsec1 independently verifies2/2 references, policy proof and schema report bind identical raw source SHA256. Original pinned SDK schema tree failed V2, separate explicit QA-derived UBL/ETSI201601 schema tree passed. This is an expected profile contrast, not a failed application test or an official SDK update/provider acceptance. Original SDK files never modified; no silent fallback or financial/time rewrite.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k UblSchemaTests -k StampCryptoTests -k CanonicalHashBoundaryTests -k FiscalXmlTests -k SdkProtocolTests --failfast
37/37 passed in99.217s:5 new UBL cases and32 regressions, no DB setup. New coverage includes full-document real XSD pass/failure, malformed date/missing supplier, scaffold/context ID/method/apex substitutions, external schema hints/xml:base/DTD/unsupported root rejection; cache hash tampering and matched-hash import escape rejected; atomic invocation blocked; missing process/timeout/compile exit cannot pass. Schema versions explicitly identified, not mixed into provider approval. Engine failure stubs only test blocked boundaries; positive/negative full XSD controls use real Docker xmllint, and xmlsec1 mathematical verification is real. Repeated initial probe not counted twice.
Source/schema evidence:15 public files2996593bytes original tree105440b9be6e3d817dfe8ba1bfba3fc968064c1c6cbb8841209b13dc1244db02; QA-derived tree b066b615332444c26e3e08912f99561a16c3c3afc48e57eccae464965be6a8b1. Explicit named profile replaces only the public old XAdES132 schema in the in-memory QA copy with pinned ETSI201601 bytes, rerouting its single DSIG import locally. Actual original/derived/source file hashes and change in zatca/UBL_SCHEMA_PROFILES.json. Not a new official SDK, not modifying the user-supplied package, not approval of a provider profile.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python .tools/ubl_schema_metadata.py
Public profile metadata export succeeded. First attempted metadata export with ambient python failed ModuleNotFoundError:django before output; rerun under PDM succeeded. Ambient failure is not verification evidence and no Django/runtime substitution used for tests. Tracked test fixture code reproduces both profile derivations; ignored helper only writes sanitized hashes/labels/results.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
All exited0, no issues/schema/lock changes. New functions/CLI operate on supplied bytes and trusted local schema context, not tenant records, financial/stock operations or role grants. No PostgreSQL/session/authorization proof inferred from pure controls. Clean full-suite/CI not run; T077 and explicit tool/cache setup remain outstanding.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Build passed, manifest0f9eda216583930d972194d13289e3cabe4803b7a2b598dc53a7693a27d9d7d3. No dependency/lock changes. SDK/public raw schema/.tools/keys are excluded; an explicit accessible read-only pinned cache is needed for actual operator CLI use.
Command: $env:OSM_REBUILD_WEB_PORT='8101'; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python manage.py canonical_invoice_hash --controls
Command: (Invoke-WebRequest -Uri http://127.0.0.1:8101/health/ready/).StatusCode
All passed, non-root/secret exclusion/runtime denial/live/ready/invalidHost/two-curve primitive/existing tenant login checks;8/8 exact canonical controls, readiness200. Existing PostgreSQL volume retained; no migration/admin/business writes or credentials changed; port override restored; no authenticated workflow claim.
Limits: XSD diagnostics are for the named pinned profile, not EN/KSA/business rules, all lax extension semantics, complete XAdES/QR/PKIX or provider acceptance. Schema-pass metadata permanently closes cryptographic/full-XAdES/trust/provider approval/finalization/production flags; source SHA must be matched with separate signature/policy evidence. Original cache incompatibility is retained, not hidden by QA profile. No production signer/key vault/live-claim workflow, final artifact approval/chain progression/second document/issuance. M05 in_progress/M06 pending; T069/T091/profile/approval and R13 trust/sandbox gates remain. No cleanup deletions/push/remotes/legacy files/DB changes or production deployment.
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Final checks passed2026-11-13: dependency/completion evidence;781 legacy files/10 specifications/6 boundaries, diff exit0 with line-ending warnings only.


## T093 | passed
Task: R10
Step: R10-M05 explicit policy and data-object-format binding (ADR0041)
Date: 2026-11-12
Command: Invoke-WebRequest -Uri 'https://www.w3.org/TR/2008/REC-xmldsig-core-20080610/xmldsig-core-schema.xsd' -OutFile rebuild/.tools/zatca-reference/xmldsig-2008.xsd
Exact imported public W3C schema cached unchanged,10293bytes, SHA25635cf8197da812c85e40d57891b35c94187569ed474a2dac813ce5090dafcd35c. Existing ETSI201601 cache pinned by SHA2565d491d4031fc98cdc2b515810c70578e9c52dfdc132f1ffa4a267a51084fcb68; original trusted schema files remain ignored, not bundled/committed.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k SignaturePolicyTests --failfast
5/5 passed in185.312s after T092 failed attempt. Same unchanged30s Docker timeout, no skip/retry success masking or SDK/XML alteration workaround. URI guards also hardened for empty userinfo, control bytes and malformed port; unrelated to the earlier timeout. New cases cover both curves with actual references/signatures, explicit policy URI/raw SHA256 pinned to public ZS03 bytes, invoice Reference Id and text/xml binding, frozen proof/permanent false approval/trust/finalization gates; re-signed/substituted policy URI/hash and valid references cannot override expected context; different/external ObjectReference/MimeType/duplicates, implied/unknown/transformed policy, missing data/invalid Id/structure rejected. Dictionary/report context, non-HTTPS/userinfo/query/fragment/controls/wrong digest lengths rejected without URI resolution.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k valid_policy_both_curves_independent_xmlsec --failfast
1/1 positive integration case repeated in45.182s after adding explicit false policy_approval_verified and both schema hash assertions. Same source data passes xmlsec1 SignedInfo+2/2 references and official ETSI SignedProperties XSD for BOTH curves. Independent xmllint uses original ETSI201601 and imported W3C2008 schemas through a temporary known XML catalog and --nonet; no network lookup during validation. Invalid empty transforms/unknown properties rejected by the XSD in full5-case run. This validates a fragment in QA, not a runtime full invoice/UBL schema or PKIX policy approval. Only fresh synthetic keys/certificates and public source docs; no user/provider keys/credentials or raw process logs. Repeat not counted twice.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k StampCryptoTests -k CanonicalHashBoundaryTests -k FiscalXmlTests -k SdkProtocolTests --failfast
32/32 prior pure regressions passed in0.511s. Total37 unique passing local cases (5+32), not full suite or CI; no DB setup/isolation/permissions claims from pure helpers. Existing reference/SignedInfo helpers are invoked by new actual integration cases; no production signing or local SDK rerun claimed. T077 remains outstanding, and clean CI requires explicit local-tool/cache setup, not verified here.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
All exited0; no issues/migration/lock changes. Tool execution delayed while retrieving this command, later completion explicitly observed; not inferred as passing during stall.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Final image built successfully, manifestab4719ff9cf772c926aa34ba9e3ca7dbc0c194b38baf42be3a9ab5aaa7c67f78. No dependency/PDM lock or database schema changes. Raw SDK/.tools/policy/XSD caches/key files excluded from image.
Command: $env:OSM_REBUILD_WEB_PORT='8101'; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python manage.py canonical_invoice_hash --controls
Command: (Invoke-WebRequest -Uri http://127.0.0.1:8101/health/ready/).StatusCode
All passed: runtime denial/non-root/secrets exclusion/live/ready/invalidHost/two-curve crypto/existing tenant login checks,8/8 canonical invoice controls, readiness200. No migration/admin/business writes; PostgreSQL volume retained, port override restored, no authenticated workflow claimed.
Limits: matching expected policy context is not approval of that policy URI/hash by ZATCA. No network fetch or policy transforms, default/implied policy or imported report. No full invoice/UBL/XAdES schema, QR/PKIX/revocation/EGS identity or key-vault/live-claim signing workflow, finalization/chain release/next document/production issuance. PolicyProof's composed ReferenceProof retains its own scope; approval/full-XAdES/invoice-schema/trust/finalization gates remain false. M05 in_progress/M06 pending; T069/T091 compatibility gates remain. No cleanup deletions/push/remotes/legacy files/DB changes or production deployment.
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Final checks passed2026-11-12: dependency/completion evidence;781 legacy files/10 specifications/6 boundaries, diff exit0 with line-ending warnings only.

## T092 | failed
Task: R10
Step: R10-M05 policy/data-format controls initial run
Date: 2026-11-12
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k SignaturePolicyTests --failfast
Stopped after3 tests in314.760s,1 error: subprocess.TimeoutExpired while docker compose exec ... canonical_signed_info was recomputing a synthetic signature fixture. Python reported negative remaining timeout (-210.703s) coincident with approximately245s tool-output stall. No cause asserted beyond observed execution timeout; application correctness/performance not inferred. First two cases passed but the run is failed, not acceptance evidence. Subsequent Docker xmlsec version and readiness200 observed before retry. No timeout increase, skip or XML transformation bypass. Successful actual rerun is T093.


## T091 | passed
Task: R10
Step: R10-M05 restricted reference digest and SignedProperties leaf/time binding (ADR0040)
Date: 2026-11-12
Command: Invoke-WebRequest -Uri 'https://uri.etsi.org/01903/v1.3.2/XAdES01903v132-201601.xsd' -OutFile rebuild/.tools/zatca-reference/xades132-201601.xsd
ETSI public schema selected through primary namespace index; web content-type unsupported, fetched directly. Reviewed SigningCertificateV2/CertDigest type/namespace only. Size24094, SHA2565d491d4031fc98cdc2b515810c70578e9c52dfdc132f1ffa4a267a51084fcb68; raw public caches ignored, not a full schema review.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k ReferenceVerificationTests -k SignedInfoTests -k StampCryptoTests -k CanonicalHashBoundaryTests -k FiscalXmlTests -k SdkProtocolTests --failfast
44/44 passed in207.209s, including6 new reference cases and38 prior controls. No database setup. Actual C14N1.1 inside Docker, signatures produced from fresh synthetic keys/certificates. Both curves positive references; changed invoice/property/digest rejected; re-signed changed leaf certificate/time still rejected against expected immutable context; re-signed global XPath/wrong namespaces/XSLT/hash/canonicalization unsupported; invalid expected time; excluded synthetic QR may change but qr_verified/full_xades/can_finalize remain false. Actual xmllint XPath demonstrates global/relative expressions are not equivalent on the same document/root.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k independent_xmlsec_core_verification --failfast
1/1 new independent oracle case passed in40.470s after adding xmlsec1 to Docker. Both curves pass independent SignedInfo and2/2 reference verification; changed invoice fails. Only freshly generated public synthetic certificate and XML enter temporary container files. --insecure disables chain checks ONLY for these self-signed QA controls; --enabled-reference-uris empty,same-doc restricts references, --id-attr:Id explicitly registers SignedProperties. No private-key input to xmlsec or real/provider material. Raw process errors suppressed. A re-signed global XPath fixture with empty node-set digest passes generic xmlsec checks2/2 but is explicitly REJECTED by the application's transform profile. Mathematical core verification alone is not business coverage/issuer trust.
Total45 unique passing local cases across44+1 commands, not a single45-case/full-suite run;6 original new reference cases plus1 independent oracle,38 regressions. Existing actual SDK negative control from T090 reran within44; no new complete canonical provider-compatible signature claimed. No passing result inferred from missing tools/skips.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
All exited0; no schema/dependency-lock changes. No DB/ERP entrypoint/role/financial/stock changes, so pure controls do not claim PostgreSQL/session isolation or new business authorization. T077 full-suite collision rerun outstanding; no CI/full-suite claim.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Final build passed; manifest3095145645e1ad8f7d14ca7f59a82ff7cc345094bad4156b0d58d72fe45e5bc2. Added Debian xmlsec1/libxmlsec1/libxmlsec1-openssl1.2.37-2 and libxslt1.1 (1.1.35-1+deb12u4), alongside existing libxml2-utils2.9.14+dfsg-1.3~deb12u6. PDM lock unchanged, non-root runtime retained. SDK/private/raw caches excluded.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web /usr/bin/xmlsec1 --version
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web /usr/bin/xmlsec1 --help-verify
Observed xmlsec1 1.2.37 (openssl). Consulted installed primary CLI help for --id-attr, --pubkey-cert-der, --enabled-reference-uris and --insecure after upstream web manual was inaccessible; no third-party technical source substituted.
Command: $env:OSM_REBUILD_WEB_PORT='8101'; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python manage.py canonical_invoice_hash --controls
Command: (Invoke-WebRequest -Uri http://127.0.0.1:8101/health/ready/).StatusCode
All passed; runtime denial/non-root/secrets exclusion/live/ready/invalidHost/two-curve primitive/existing tenant login checks,8/8 exact canonical invoice controls and readiness200. No migrations/admin/business writes; existing PostgreSQL volume retained, port override restored, no authenticated workflow claim.
Limits: explicit supported W3C-relative transform profile only. Leading-// ZS03 example is not silently equated to it and remains an official/provider-profile compatibility gate, not a claim of provider acceptance or a general assessment of all ZATCA implementations. Proof verifies local references and leaf digest/expected-time binding only; no signature policy/DataObjectFormat/full schema/XAdES/QR/PKIX/revocation/EGS identity or actual signing-time attestation. Protected key/live-claim workflow and finalization/chain advancement/next document/production issuance absent. M05 in_progress/M06 pending; T069 retained. No cleanup deletions/push/remotes/legacy files/DB changes or production deployment.
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Final checks passed2026-11-12: dependency/completion evidence;781 legacy files/10 specifications/6 boundaries, diff exit0 with line-ending warnings only.


## T090 | passed
Task: R10
Step: R10-M05 restricted SignedInfo signature verification (ADR0039)
Date: 2026-11-12
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python .tools/xades_probe.py
Ignored local synthetic controller invoked sign_synthetic_control with legacy_time_control=True, fresh ephemeral key/certificate and public SDK3.0.8 bundle only. It extracted public signature/reference metadata, canonicalized SignedInfo in its inherited namespace context with actual Docker xmllint and tried explicit mathematical controls. Observed DER71bytes, ds:SignatureProperties Type, verification against SHA256(invoice_digest)=true, against prehashed invoice digest=false, against canonical SignedInfo=false. No raw XML/key/certificate/log saved. Sanitized evidence: zatca/SDK_308_SIGNED_INFO.json, actual CLI package SHA256. Probe JSON was exported via ConvertFrom-Json/ConvertTo-Json; full behavior is now reproducible in the tracked test_actual_local_sdk_legacy_specimen_can_pass_sdk_but_not_strict_profile case.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k SignedInfoTests -k StampCryptoTests -k CanonicalHashBoundaryTests -k FiscalXmlTests -k SdkProtocolTests --failfast
Final38/38 passed in33.503s:6 new SignedInfo cases and32 existing primitive/XML/parser regressions. No database setup. Initial38 passed in28.437s, expanded actual SDK coverage6/6 passed in28.261s; final run adds XML-whitespace and content/order guards, repeats are not double counted.
New cases exercise exact expected C14N1.1 bytes with comments/attributes/default namespace; real Docker fragment engine, both curve signatures and OpenSSL CLI verification over actual canonical SignedInfo, immutable proof and false reference/trust/finalization flags; intentional changed invoice outside SignedInfo still yields a partial mathematical proof (NOT invoice integrity); changed SignedInfo/whitespace/in-scope namespace binding rejected, comments excluded; duplicate/empty IDs, Type/Target/algorithms/URI/xml:base/nested signature text/unexpected SignedInfo children/non-XML whitespace rejected; wrong expected certificate and DER instead of raw64 signature rejected.
Actual SDK3.0.8 own legacy-time specimen still passed its local validate_xml, then strict profile rejected it. Test independently confirmed mathematical verification against SHA256(invoice_digest) and rejection against actual canonical SignedInfo. This is an expected negative control, not a failed test or validated invoice. Source toolkit behavior is not copied into the application; no verification fallback added. Only own newly generated keys/certs; no raw SDK/user keys or provider calls. No new complete UTC-Z XAdES/QR/SignedProperties digest or certificate trust proof.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
All exited0, no issues/changes. No dependency/schema/ERP route/role/financial or stock change, and no PostgreSQL/session isolation claim from these pure tests. T077 full-suite collision rerun remains outstanding; no full suite/CI claim.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Final build passed, manifest36eef5d62e1902ead45ff857a3cbeb9bd1d2014298151f1fa454007826d7b4ac. No SDK/host .tools/keys copied into image. New CLI canonical_signed_info is local operator-supplied fragment canonicalization only; it returns canonical fragment Base64/metadata, not tenant records or signing approval.
Command: $env:OSM_REBUILD_WEB_PORT='8101'; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python manage.py canonical_invoice_hash --controls
Command: (Invoke-WebRequest -Uri http://127.0.0.1:8101/health/ready/).StatusCode
All passed: runtime denial/non-root/secrets exclusion/live/ready/invalidHost, two-curve detached primitive and existing tenant login page;8/8 actual invoice canonical controls after shared engine refactor, readiness200. Existing PostgreSQL volume retained, no migration/admin/business writes. Port override restored, no authenticated workflow claim.
Limits: SignedInfo signature proof only, reference_digests_verified=false permanently. Does not establish invoice content integrity, SignedProperties digest correctness, schema, QR, PKIX/revocation or real signing time/key authorization. T069 extended with additional local SDK coverage/encoding incompatibility, not resolved or generalized to all versions/providers. Full XML assembly and protected material/live-claim workflow remain future work. M05 in_progress, M06 pending; no finalization/chain release/next document/production issuance. No cleanup deletions/push/remotes/legacy files/DB or production deployment.
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Final checks passed2026-11-12: dependency/completion evidence and discovery781 files/10 specifications/6 boundaries; diff exit0, line-ending warnings only.


## T089 | passed
Task: R10
Step: R10-M05 detached digest crypto primitive (ADR0038)
Date: 2026-11-12
Command: pwsh -NoProfile -File rebuild/pdm.ps1 add 'cryptography>=46,<49'
Command: pwsh -NoProfile -File rebuild/pdm.ps1 add 'cryptography>=48.0.1,<49'
PDM generated/tested lock; final floor matches tested version48.0.1. Added cryptography48.0.1/cffi2.1.1/pycparser3.12, no unrelated package updates/removals. No hand-edited lock.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k StampCryptoTests -k CanonicalHashBoundaryTests -k FiscalXmlTests -k SdkProtocolTests --failfast
32/32 passed in0.862s:8 new primitive cases and24 XML/hash/SDK-parser regressions, no database setup. Actual crypto operations, not mocks. Both explicit secp256k1/secp256r1 roundtrips, frozen public-only result/permanent false trust/finalization flags, digest/raw-vs-hex and DER/PKCS8 bounds, wrong/mismatched keys/curves/passwords/encryption, multiple PEM blocks, trailing DER, RSA/CA/non-signing/missing extensions, expired/not-yet-valid/naive times and offset equivalence/inclusive validity boundaries, changed signatures/digests/certificates and accidental double hashing rejected. Certificates and keys freshly generated in each test.
Actual OpenSSL CLI at C:/Program Files/Git/usr/bin/openssl.exe verified library-produced signatures and produced signatures verified by the primitive for BOTH curves, via pkeyutl -sign/-verify with digest:sha256 and32-byte prehashed input. Own ephemeral synthetic key files only in TemporaryDirectory; no sample/user keys, raw key/certificate/password or subprocess output logged/committed. CLI version3.5.7 and cryptography backend OpenSSL4.0.1, both9 Jun2026. Cross-control is independent execution/packaging, not algorithmic independence or certification.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
All exited0; no issues/migration changes. No new DB behavior/ERP authorization entrypoint, PostgreSQL isolation/role tests not claimed from pure primitive controls. No full-suite/CI rerun; T077 outstanding.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Final build passed from lock; manifest f89fb57924b8193d05b82fde4824d072d3bde832c5f2e1cdc318c7da5831c801. Docker reported a long provenance-output duration (2023.9s); not interpreted as application benchmark/failure or silently counted before completion. First image primitive roundtrip also passed on both curves via synthetic stdin probe; then added reproducible control to scripts.container_smoke and rebuilt.
Command: $env:OSM_REBUILD_WEB_PORT='8101'; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Command: (Invoke-WebRequest -Uri http://127.0.0.1:8101/health/ready/).StatusCode
All passed: runtime denial, non-root/secret exclusion, live/ready/invalidHost, new two-curve in-memory crypto sign/verify with false trust/finalization flags, existing tenant login page; readiness200. PostgreSQL volume retained, no migrations/admin/business writes. Port override restored. No authenticated workflow claimed.
Limits: detached primitive only, not XAdES/SignedInfo/SignedProperties/QR/PKIX/revocation/profile validity. Explicit caller time and curve do not establish issuer trust or real signing time. No protected key store or business-worker/claim binding yet; no private-key endpoint. No native Python memory-zeroization guarantee. T069 remains unresolved, M05 in_progress/M06 pending; no chain release/finalization/next document or production issuance. No deletion/push/remotes/legacy files/DB or production deployment.
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Final checks passed2026-11-12: dependency/completion evidence checks;781 legacy files/10 specifications/6 boundaries, diff exit0 with line-ending warnings only.


## T088 | passed
Task: R10
Step: R10-M05 persisted exact-artifact SDK diagnostics (ADR0037)
Date: 2026-11-12
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python manage.py makemigrations sales --name fiscalartifactvalidation
Generated0025 with additive0026 SQL guard; no legacy migration modifications/deletions.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python scripts/run_isolated_tests.py --database test_optics_rebuild_artifact_validation sales_tests.test_artifact_validation.ArtifactValidationTests
12/12 PostgreSQL cases passed in526.657s:5 new validation cases plus7 reservation regressions. Dedicated test database created/destroyed; no SQLite/shared/legacy DB. Actual SDK3.0.8/Java11 on host, own independent temporary config with blank private-key/certificate paths: standard candidate passed local validation; unsigned simplified candidate failed. Same exact stored bytes and stored PIH asserted at adapter invocation, SDK executes outside atomic. Source/candidate hashes generated by actual Docker C14N engine in this integration case; no SDK sample keys/certs or provider calls.
New storage cases cover audit rollback, same-key replay without rerunning SDK, changed request conflict, multiple attempts; missing XSD/PIH/QR/SIGNATURE cannot pass a simplified report, missing SDK and invalid metadata persisted as blocked; permanent false trust/finalization/issuance flags and candidate remains unverified. Recovery and role revocation during SDK prevent insert, revoked actor denied before SDK, current claim required for reads and cross-tenant denial; same-key concurrency; SQL raw source/size/report whitelist/required stages and false gate checks, stale worker rejection, immutability, restricted runtime create/delete denial, additive migration preserving candidate and absence from public.
Tool output retrieval stalled for approximately321s during parallel session progress, then was explicitly resumed. Exact runner duration retained above; not an application performance benchmark or passing result inferred while waiting. No current shared-suite acceptance claimed; T077 remains unresolved.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k CanonicalHashBoundaryTests -k FiscalXmlTests -k SdkProtocolTests --failfast
Check/migrations/lock exited0, no issues/changes.24/24 pure regressions passed in0.071s, no DB setup. Total36 unique relevant local cases; actual integration included, not double counted. No dependency change/full suite/CI claim.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm -T web pdm run python manage.py canonical_invoice_hash --controls
Build and8/8 actual engine controls passed; manifest6cbe50c19f00b3febc2a7fe3f18beeab43cdf5e269a9875e7428017c4902022d. SDK/raw user files remain excluded from image.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm -T admin pdm run migrate-all
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm -T admin pdm run configure-runtime
Both passed; applied0025/0026 to rebuild dev schemas, grants refreshed, volume retained. No business-data/credential or legacy DB changes.
Command: $env:OSM_REBUILD_WEB_PORT='8101'; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Command: (Invoke-WebRequest -Uri http://127.0.0.1:8101/health/ready/).StatusCode
All passed, readiness200, non-root/secret exclusion/invalidHost/runtime denial/existing tenant login checks. Port override restored; no authenticated workflow claim.
Limits: local SDK diagnostic only. No caller report or caller PIH/kind, no raw logs/XML/certificate/path stored in report. Supplied public certificate fingerprint does not verify trust: certificate_trust_verified and all finalize/issuance/production gates always false. Standard pass is not clearance; simplified unsigned failure is not verified signing. T069 canonical UTC signer and negative-rounding rules gaps remain unresolved, provider trust/sandbox are separate. No final artifact approval/release/chain advancement/second document or HTTP UI. M05 in_progress, M06 pending. No deletion/push/remotes/legacy changes or production deployment.
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Final checks passed2026-11-12: dependency/completion evidence checks and discovery781 legacy files/10 specifications/6 boundaries. Diff exit0 with line-ending warnings only.


## T087 | passed
Task: R10
Step: R10-M05 exact unverified artifact candidates (ADR0036)
Date: 2026-11-12
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python manage.py makemigrations sales --name fiscalartifactcandidate
Generated0023 plus additive0024 guard; no legacy migration edits/deletions.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python scripts/run_isolated_tests.py --database test_optics_rebuild_artifact_candidates sales_tests.test_artifact_candidates.ArtifactCandidateTests
13/13 PostgreSQL cases passed in233.034s:6 new candidate cases and7 inherited reservation regressions. Dedicated database created/destroyed, no shared-test/legacy/SQLite use. Covers exact bytes/raw checksum, append-only separate attempts, audit rollback, same-key replay without engine, changed-payload key rejection, recovery read and stale replay denial; parallel same-key staging; claim recovery and role revocation during hashing preventing insert; revoked superuser denied before engine, cross-tenant lookup; SQL raw/canonical/source/claim/engine/bounds guards, immutability, restricted runtime create/read/delete denial; additive migration preserving source hash/public absence. Actual Docker-engine source hashing and candidate staging preserves invalid synthetic excluded QR as unverified, rejects changed source UUID and forbidden/malformed XML/missing engine/invalid byte bounds/atomic invocation. No mock compliance claim.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python scripts/run_isolated_tests.py --database test_optics_rebuild_artifact_actual sales_tests.test_artifact_candidates.ArtifactCandidateTests.test_candidate_actual_engine_excluded_data_is_not_approval_and_tampering_rejected
After expanding adversarial controls,1/1 passed in28.714s on a separate database and updated image. Actual source/candidate engine runs; synthetic invalid QR AND Signature excluded content saved only as unverified. Independently changed UUID, ICV, PIH and payable amount all rejected; asserted each mutation changed source bytes. Raw XML preserved exactly. Same test repeated, not counted twice. No real signature/certificate/provider data used.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k CanonicalHashBoundaryTests -k FiscalXmlTests -k SdkProtocolTests --failfast
24/24 passed in0.068s, no DB setup. Total37 unique relevant local cases, no full-suite/CI claim. T077 shared-suite collision remains unresolved.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
All exited0, no issues or missing migrations, no dependency changes.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm -T web pdm run python manage.py canonical_invoice_hash --controls
Build and8/8 actual controls passed. Manifest e96a9ba99d7aced73a9c7812e28df987a00c0f9547f6d4a8ec8c5c6860c409cf. No SDK rerun or closure of T069.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm -T admin pdm run migrate-all
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm -T admin pdm run configure-runtime
Both passed; applied0023/0024 to rebuild dev schemas, runtime grants refreshed, volume retained. No business-data/credential changes or legacy DB access.
Command: $env:OSM_REBUILD_WEB_PORT='8101'; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Command: (Invoke-WebRequest -Uri http://127.0.0.1:8101/health/ready/).StatusCode
All passed, readiness200/non-root/secret exclusion/invalidHost/runtime denial/existing tenant login checks. Port override restored; no authenticated workflow claim.
Limits: internally supplied candidate bytes only, no HTTP/upload/download or caller-supplied report. Matching canonical hash does not verify excluded signature/QR/extensions, XSD, certificate trust or provider acceptance. SQL enforces immutable binding/digests/metadata, not C14N itself. Every candidate remains unverified; no final artifact approval, chain release/advancement, second unit document, signing or issuance. M05 in_progress, M06 pending, T069 blocked. No deletions/push/remotes/CI/legacy changes or production deployment.
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Final checks passed2026-11-12: dependency/completion evidence validation, discovery781 legacy files/10 specifications/6 boundaries, diff exit0 with line-ending warnings only.


## T086 | passed
Task: R10
Step: R10-M05 persisted canonical generation hash (ADR0035)
Date: 2026-11-12
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python manage.py makemigrations sales --name fiscalgenerationhash
Generated0021 followed by additive0022 SQL guard; no legacy migration modification/deletion.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python scripts/run_isolated_tests.py --database test_optics_rebuild_generation_hash sales_tests.test_generation_hashes.GenerationHashTests
17/17 PostgreSQL cases passed in273.333s:5 new result cases and12 inherited input/reservation regressions. Dedicated database created/destroyed, no shared-test/legacy/SQLite use. New cases cover real Docker C14N result stored for exact immutable input and additive migration preservation/public absence; engine execution outside atomic, missing/invalid engine result rejection, source/digest/encoding/metadata mismatch, audit rollback, same-key replay without rerunning engine, recovery read under current claim; concurrent same-key recording, conflict denial; recovery and role revocation during engine preventing insert; revoked actor prevented from starting engine and cross-tenant denial; SQL source/format/algorithm/size/stale-claim guards, immutable update/delete, independently restricted PostgreSQL role creation/read and delete denial. Storage stubs are not engine verification; actual-engine case invokes Docker CLI with byte-identical stored XML and no skip/fallback. No finalization authority.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k CanonicalHashBoundaryTests -k FiscalXmlTests -k SdkProtocolTests --failfast
24/24 pure cases passed in0.068s. Total41 unique relevant local cases; no full-suite/CI claim, T077 remains unresolved.

After successful run, changed fixture imports in test_generation_inputs/test_generation_hashes from imported TestCase aliases to module imports, retaining the same base classes and preventing accidental discovery of imported fixture classes. Executed unittest.defaultTestLoader.loadTestsFromModule for both modules: counts12/17, previously19/29. This corrects discovery duplication, not business behavior.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python scripts/run_isolated_tests.py --database test_optics_rebuild_hash_actual_repeat sales_tests.test_generation_hashes.GenerationHashTests.test_hash_actual_docker_engine_and_additive_migration
1/1 passed in15.820s after import cleanup, using updated running Docker image and a separate database; actual engine + storage/migration integration repeated, not added twice to unique case count.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
All exited0, no issues or missing migrations/dependency changes.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm -T web pdm run python manage.py canonical_invoice_hash --controls
Build and8/8 actual canonical controls passed. Build manifest9b0fd6375f04a95c5951bf5d3691a0f2e76c49ca24be40113bdf0ee94df6c32d. Existing SDK comparison evidence remains T084; SDK not rerun and T069 not resolved.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm -T admin pdm run migrate-all
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm -T admin pdm run configure-runtime
Both exited0; applied sales0021/0022 and runtime grants to rebuild dev schemas. Existing PostgreSQL volume retained; no business-record or credential changes.
Command: $env:OSM_REBUILD_WEB_PORT='8101'; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Command: (Invoke-WebRequest -Uri http://127.0.0.1:8101/health/ready/).StatusCode
All passed, readiness200; runtime restrictions/non-root/secrets exclusion/live/ready/invalidHost/existing tenant login checks. Port override restored. No authenticated workflow claim.
Limits: immutable canonical result for unsigned first test input only. SQL verifies binding/format/digest representations, not C14N calculation. No caller-supplied report, HTTP API, key/certificate, signature, provider call, artifact finalization, chain release or second document. M05 in_progress, M06 pending, T069 blocked. No deletions/push/remote/legacy DB changes or production deployment.
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Final checks passed2026-11-12: dependency/completion evidence checks; discovery781 files/10 specifications/6 boundaries. Diff check exit0, line-ending warnings only.


## T085 | passed
Task: R10
Step: R10-M05 immutable first test-generation input (ADR0034)
Date: 2026-11-12
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python manage.py makemigrations sales --name fiscalgenerationinput
Generated0019, followed by additive0020 guard. Initial PIH is88 characters, explicitly supported; no legacy migrations edited or deleted.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python scripts/run_isolated_tests.py --database test_optics_rebuild_generation_input sales_tests.test_generation_inputs.GenerationInputTests
12/12 PostgreSQL cases passed in212.045s (5 new input cases and7 inherited reservation regressions). Dedicated test database created/destroyed; no shared-test DB or SQLite. New cases cover atomic audit rollback, same-key replay/current authority, exact bytes/source SHA256/UUID/first ICV+PIH and no signature/financial/stock/SDK effects; preserved input after recovery, stale read/allocation denial; parallel allocation replay; SQL stale claim and wrong counter/PIH/hash/empty XML/reason rejection; immutability and restricted runtime read/create with update/delete denial; role revocation/superuser/foreign schema/unknown object; additive migration preserving reservation and no public input table. Existing reservation regressions include production denial, branch revocation, concurrency/CAS/recovery rollback, source-profile pause and mandatory first claim. No new HTTP/UI surface.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k CanonicalHashBoundaryTests -k FiscalXmlTests -k SdkProtocolTests --failfast
24/24 passed in0.089s, no DB setup. Total36 unique relevant local cases; no full-suite/CI claim. Existing T077 shared-suite collision remains unresolved.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
All exited0; no issues/missing migrations/lock changes. No dependency change.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm -T web pdm run python manage.py canonical_invoice_hash --controls
Build passed; actual C14N1.1 controls8/8 passed in new image. Not an SDK rerun, signing or schema acceptance. Build manifest31c450e605abc23022e533d079aca6c1edeb5fbe48af91ab8f231e86503416c2.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm -T admin pdm run migrate-all
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm -T admin pdm run configure-runtime
Both passed; applied sales0019/0020 to rebuild schemas and refreshed runtime grants. Existing volume retained; no legacy DB/business record/secret or owner credential changes.
Command: $env:OSM_REBUILD_WEB_PORT='8101'; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Command: (Invoke-WebRequest -Uri http://127.0.0.1:8101/health/ready/).StatusCode
All passed; HTTP200, non-root runtime, excluded secrets/owner environment, live/ready/invalidHost checks and existing tenant login page. Port override restored after command. No authenticated workflow claim.
Limits: exact unsigned first-test input only; raw SHA256 is NOT canonical invoice hash. SQL verifies digest/claim/bounds/first sequence, not semantic XML validity or canonicalization. No external engine under lock, final artifact/chain completion/second document/signing/provider call or production allocation. One reservation per unit remains enforced. T069 still blocked; M05 in_progress, M06 pending. No file deletions, push/remotes/CI or production deployment.
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Final checks passed2026-11-12: dependency/completion evidence rules;781 legacy files,10 specifications,6 boundaries. Diff check exit0 with line-ending warnings only. Static checks supplement executed tests.


## T084 | passed
Task: R10
Step: R10-M05 canonical invoice hash (ADR0033)
Date: 2026-11-12
Command: pwsh -NoProfile -File rebuild/pdm.ps1 add 'defusedxml>=0.7.1,<1'
Generated PDM lock, installed defusedxml0.7.1. Docker adds libxml2-utils2.9.14+dfsg-1.3~deb12u6.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k CanonicalHashBoundaryTests -k FiscalXmlTests -k SdkProtocolTests --failfast
24/24 passed in0.085s (10 new boundary tests,14 XML/SDK regressions). No DB setup; no tenancy/SQL proof claimed. Covers malformed/forbidden/oversized/deep XML, namespace exclusions, whitespace/comment/PI/CDATA preservation, missing engine/timeout/output/atomic rejection, Base64 encoding, immutable sanitized report, SDK protocol and original-byte/config boundary. Process mocks do not count as actual engine/SDK evidence.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Passed, PDM lock checked during build, non-root image includes real engine.
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm -T web pdm run python manage.py canonical_invoice_hash --controls
8/8 actual expected-canonical controls passed. Final source rechecked after recreating web.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python .tools/hash_compare.py
Ignored local controller built eight original synthetic invoice fixtures, called sdk_invoice_hash with real local SDK3.0.8/Java11 and sent identical bytes through docker compose exec -T web ... canonical_invoice_hash --stdin. 8/8 matched; also reran8/8 actual canonical controls. Sanitized persistent evidence: zatca/HASH_CONTROLS.json, SDK bundle hashes, engine version/executable hash and source hashes. No raw XML, sample credentials, keys/certs or SDK logs committed. Hash-only: not schema/signature/sandbox/compliance acceptance. T069 remains unresolved, M05 in_progress.
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
All exited0, no issues or migration changes.
Command: $env:OSM_REBUILD_WEB_PORT='8101'; docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Build/start/runtime and smoke passed; existing database volume retained, no migrations or tenant business writes. No push/CI/full suite/legacy changes or deletions.
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Final checks passed2026-11-12: completion/dependency/evidence checks and discovery781 files/10 specifications/6 boundaries; diff check exit0, line-ending warnings only.

## T083 | failed
Task: R10
Step: R10-M05 canonical hash boundary
Date: 2026-11-12
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k CanonicalHashBoundaryTests -k FiscalXmlTests -k SdkProtocolTests --failfast
Stopped after3 tests: malformed XML raised ElementTree.ParseError not covered by the sanitized parser boundary. Added explicit ParseError handling; successful rerun is T084. This failure is not passing evidence.


## T082 | passed
Task: R10
Step: R10-M05 (test generation reservations and recovery fencing)
Date: 2026-11-12
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python scripts/run_isolated_tests.py --database test_optics_rebuild_generation_work sales_tests.test_generation_reservations sales_tests.test_fiscal_preparations sales_tests.test_egs_contract sales_tests.test_isolated_runner
22/22 passed in258.506s:7 new PostgreSQL reservation/recovery cases,7 PostgreSQL preparation regressions,7 pure EGS-contract regressions and1 isolated-runner case. Dedicated test_optics_rebuild_generation_work created/destroyed by Django; no SQLite or shared-test database use. T081 retains the corrected SQL failure, T080 the initial unavailable-DB limitation; neither counted as passing.

New cases cover atomic reservation/initial claim and audit rollback, same-key replay, no financial/stock/counter or SDK effects, service+SQL abandonment prohibition and diagnostic sequence-input denial after reservation; CAS recovery and previous-claim links, stale-worker rejection via SQL fence, historical replay not granting current authority, profile change pausing recovery without deleting the slot; reservation/recovery concurrency and rollback; production reservation rejected in service+SQL, one reserved slot per unit and independent unit allowed; actor roles/superuser/branch/company/revocation; missing initial claim rejected at commit, version jumps and mutation rejected, complete reserve/resume/fence under independently restricted runtime role, denied delete, additive migration preserving preparation UUID and absent public tables. Prior preparation tests still pass for unreserved abandonment/successors and deterministic candidates.

No actual ICV/PIH is allocated, no final artifact or signing/provider operation exists, no timeout release or next document for the same reserved unit is implemented. SQL fence is a future artifact-write contract: it must run in the artifact's transaction; successful preflight alone is not publication permission. No browser/HTTP business UI change; no full-suite/SDK/production claim. T069 and shared-suite T077 rerun limitation remain.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Both exited0 after DB restart, no issues/no changes detected; migration-history connection restored.

Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run migrate-all
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run configure-runtime
Build and administration exited0; sales0017/0018 applied to rebuild dev schemas, runtime grants refreshed. Existing PostgreSQL volume retained; no account/password/business records or legacy changes made.

Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait web
Initial startup exited1 because host127.0.0.1:8100 was already occupied. Did not stop the other host process. Made the host port configurable with OSM_REBUILD_WEB_PORT (default8100); internal port and loopback binding unchanged.

Command: $env:OSM_REBUILD_WEB_PORT='8101'; docker compose --env-file rebuild/.env -f rebuild/compose.yaml config --quiet
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait web (with OSM_REBUILD_WEB_PORT=8101)
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Command: Invoke-WebRequest -Uri http://127.0.0.1:8101/health/ready/
All final commands exited0; external readiness HTTP200, web/db healthy, runtime PostgreSQL directory-read/create/write-denial checks and container non-root/secret-exclusion/Host checks passed. Existing tenant login page accessible; no authenticated workflow claimed. Port override limited to the tool process and restored afterward; RUNBOOK documents setting8101 for subsequent starts. No .env or secrets printed/copied; no dependency/lock or role-template change, file deletion, push/CI or production deployment. Only generation_reservation_fencing complete under ADR0032; M05 in_progress and M06 pending. Next work and blockers retained in STATUS.json.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Passed2026-11-12 after state updates; discovery781 tracked legacy files,10 source-linked specifications,6 boundaries. No inventory refresh or deleted files. Trailing documentation whitespace removed before final check. Static governance supplements the bounded PostgreSQL/container evidence; it is not full-suite or production acceptance.

## T081 | failed
Task: R10
Step: R10-M05 (generation reservation SQL guards)
Date: 2026-11-12
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python scripts/run_isolated_tests.py --database test_optics_rebuild_generation_work sales_tests.test_generation_reservations sales_tests.test_fiscal_preparations sales_tests.test_egs_contract sales_tests.test_isolated_runner
Stopped after1 test in14.302s with1 SQL error: new guard functions referred to access_accesslock.id, but the existing singleton primary key is key. Corrected the three new SQL lock statements to key=1; did not weaken locking, guard behavior or test assertions. Ephemeral isolated database destroyed by Django; the new migration had not been applied to development. Failed evidence retained; no passing app evidence from this run.

## T080 | blocked
Task: R10
Step: R10-M05 (generation reservation setup)
Date: 2026-11-12
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python manage.py makemigrations sales
Initial migration-history connection check timed out because the rebuild db container was stopped. Django generated sales0017 with a RuntimeWarning and exit0; this is not passing database verification. Confirmed compose db was not running, then started only the existing optics-rebuild db with up -d --wait db, preserving its volume. No tests or history validation counted as passed before restart. Subsequent verification is recorded separately.

## T079 | passed
Task: R10
Step: R10-M05 (independent fiscal document preparations)
Date: 2026-11-12
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python scripts/run_isolated_tests.py --database test_optics_rebuild_fiscal_preps sales_tests.test_fiscal_preparations sales_tests.test_egs_contract sales_tests.test_isolated_runner
15/15 passed in116.899s:7 new PostgreSQL preparation cases plus7 prior pure EGS contract cases and1 isolated-runner regression. Actual dedicated test_optics_rebuild_fiscal_preps created/destroyed; no SQLite or shared test database use. Covers distinct persistent electronic UUID and both kinds, exact deterministic unsigned XML using that UUID, source binding and no financial/stock/counter effects or SDK execution; abandonment replay/history and one successor, refusal of initial duplicate/unabandoned/forked/foreign predecessor or fake rejected-document input; stale/foreign unit, changed digest/profile and reversed accounting source rejection; live provider/invoice permissions, superuser denial, role/branch revocation before replay and other-tenant scope; same-key preparation concurrency, concurrent abandonment and successor collision, audit rollback of each record; SQL binding/kind/hash/UUID/foreign-unit/predecessor guards, immutable update/delete for both tables, complete prepare/abandon under restricted runtime with denied deletes; additive migrations preserving Invoice digest and EGS serial and absent public tables. Existing fiscal activation boundaries isolated only for synthetic accounting fixtures; not production issuance proof.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Both exited0; no issues/no changes detected.

Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run migrate-all
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run configure-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
All exited0. sales0015/0016 applied to rebuild dev schemas, runtime grants refreshed, web updated healthy, existing PostgreSQL container/volume retained. Actual runtime directory-read and create/write-denial checks passed; non-root/secret exclusion/live-ready/invalid-Host checks passed and existing tenant login page returned200. No authenticated workflow or browser test claimed, no company/password/business records created by this session. No dependency/lock or legacy change/deletion, no push/CI or production deployment.

This completes fiscal_document_preparations under ADR0031 only. These are pre-generation metadata/abandonment events, not generated tax documents, provider rejections, XML final-artifact storage, ICV/PIH allocation, signatures/certificates or SDK compliance. Diagnostic preview consumes no counter and cannot become an issued artifact without the future lifecycle. Before adding actual allocation, block abandonment once allocation starts and define recovery/finalization; no claim that this future guard exists now. T069 and the T077 shared-suite rerun limitation remain; M05 in_progress and M06 pending. Next work and blockers saved in STATUS.json.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Passed2026-11-12 after state updates; discovery781 tracked legacy files,10 source-linked specifications,6 boundaries. No inventory refresh/deletion. Trailing documentation whitespace corrected before passing. These static checks supplement the bounded PostgreSQL/container evidence, not the unresolved full-suite rerun.

## T078 | passed
Task: R10
Step: R10-M05 (tenant EGS preparation registry)
Date: 2026-11-12
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python scripts/run_isolated_tests.py --database test_optics_rebuild_egs_registry sales_tests.test_egs_registry sales_tests.test_egs_contract sales_tests.test_isolated_runner
14/14 passed in115.499s:6 new PostgreSQL registry cases,7 prior pure EGS contract cases,1 new isolated-runner guard case. Actual isolated test_optics_rebuild_egs_registry created and destroyed by Django, not SQLite or shared test database. Covers preparation in both scopes and multiple units, generated distinct IDs/serials, source fiscal revision/VAT and historical replay after source changes, missing/unregistered/stale/malformed input rejection, compound permissions without superuser bypass, company/foreign branch/public scope and revoked provider grant before replay; audit rollback, same-key concurrency and different-key code collision; SQL source/shape/nil serial/company checks and immutable update/delete, complete creation under independently restricted runtime role with denied modification; additive migration preserving fiscal history and no public table. Pure helper test rejects shared/development/legacy/malformed/overlength database names. No live SDK/provider or credential/chain proof.

T077 retains the failed shared test-DB collision. The independent full-suite process was not stopped or its result claimed. Broader shared-suite verification affected by that collision remains unresolved and requires a clean rerun; these14 passing cases prove only their bounded isolated scope. No default shared test command was rerun concurrently. No legacy/development reset or file deletion.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Both exited0 (no issues/no changes detected).

Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run migrate-all
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run configure-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
All exited0. sales0013/0014 applied to rebuild dev schemas, runtime grants refreshed, existing database container/volume retained and web recreated healthy from updated image. PostgreSQL runtime directory read/create/write denial checks passed. Container non-root/secret exclusion/health/Host checks passed; a ready tenant now exists and its login page returned200. No credentials printed or account/password/business data created by this session, and no authenticated user workflow claimed from login-page availability. No UI change/browser run, dependency/lock change, push/CI or production deployment. Only egs_preparation_registry complete under ADR0030; M05 in_progress, T069 blocked, M06 pending. Next work and verification limits retained in STATUS.json.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Passed2026-11-12 after status updates; discovery781 tracked legacy files,10 source-linked specifications,6 boundaries. No inventory refresh or file deletion. Trailing documentation whitespace removed before final check. Static checks supplement the isolated PostgreSQL and live container checks, not the unresolved full-suite rerun.

## T077 | failed
Task: R10
Step: R10-M05 (EGS preparation registry)
Date: 2026-11-12
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k EgsRegistryTests -k EgsContractTests --failfast
Test setup failed before application cases: existing shared test_optics_rebuild_dev was recreated by Django --noinput, then migration reported duplicate finance_journalentry.invoice_id. Inspection found an independently started full-suite process (parent/child Python processes, started09:41 local) using the same shared test database. No deliberate legacy/development database deletion or reset command executed. This run is not acceptance evidence; shared-suite results affected by the collision require a clean rerun. Do not stop the independently owned process. Added a bounded isolated test-runner helper selecting a distinct test_optics_rebuild_* database; it rejects the shared name and any development/legacy/malformed name. Verification now proceeds on test_optics_rebuild_egs_registry. Runtime Docker and development data remain separate and unchanged.

## T076 | passed
Task: R10
Step: R10-M05 (user-requested local container runtime support)
Date: 2026-11-12
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml config --quiet
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run check
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run migrate-all
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run configure-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml up -d --wait web
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run verify-runtime
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python -m scripts.container_smoke
Command: docker compose --env-file rebuild/.env -f rebuild/compose.yaml run --rm admin pdm run migrations-check

All exited0. Actual Linux build from existing PDM lock installed10 production packages; Python3.12.16/PDM2.29.7. Base image resolved sha256935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df, resulting image manifest947af295e05e917d72ed6ea4b016da9b8d2fc64fcb939f93d47ae67f40114457. No project dependency/lock changed. Django check passed, no pending migrations, runtime configured and PostgreSQL verified: directory reads allowed, schema/table creation and directory writes denied.

Automated container_smoke.py executed inside the running web container and passed non-root UID, runtime mode, absence of owner DB variables and owner password, excluded .env/.tools/legacy paths, live/ready HTTP200 and invalid Host400. Both web and db healthy. Existing volume optics-rebuild_rebuild_postgres retained, db service stayed running without recreation/reset/deletion. Web bound127.0.0.1:8100, DB internally db:5432 and host loopback55432. No network interaction with legacy databases or other Docker apps.

Smoke explicitly reported LIMIT: no ready local tenant. No default account/password/company or business data created. Tenant login/workflow verification requires user-run interactive provisioning; not counted as passed login. No browser, full business suite, SMTP, SDK, ZATCA, production deployment or R14 acceptance claimed. No code/media/env from legacy copied, no source bind mount, no raw secrets printed/committed. PDM remains the dependency source; .env is configuration, not a replacement. ADR0029/RUNBOOK document separate web and admin credentials, manual migrations and persistent data. Only development_container complete; next EGS work and main blockers unchanged.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Passed2026-11-12; discovery781 tracked legacy files,10 source-linked specifications,6 boundaries. No legacy edits or inventory refresh. Trailing documentation whitespace corrected before final check. Static governance does not substitute for the actual container/PostgreSQL checks above.

## T075 | passed
Task: R10
Step: R10-M05 (pure EGS identity and generation plan contract)
Date: 2026-11-12
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k EgsContractTests -k FiscalXmlTests -k SdkProtocolTests --failfast
21/21 passed in0.032s:7 new pure contract cases and14 existing XML/parser regressions. Django explicitly skipped unused database setup; no PostgreSQL, tenancy/session isolation, constraint, concurrency or actor-authorization proof claimed. Covers independently generated unit/serial UUIDs, scoped identity/VAT and bounded serial fields, injection/control-character/nil UUID rejection, immutability, route/stamp roles for both types and both internal scopes, company/branch consistency, distinct accounting/electronic/replacement identifiers, aware whole-second UTC across midnight, and refusal of credentials/counters/PIH/activation inputs. No live call, CSR, key, certificate, signature, chain, EGS registry or production consumer introduced. Existing diagnostic Invoice UUID behavior is unchanged and cannot be promoted to production by this plan.

Command: Invoke-WebRequest -Uri 'https://www.zatca.gov.sa/ar/E-Invoicing/SystemsDevelopers/Documents/20230519_ZATCA_Electronic_Invoice_Security_Features_Implementation_Standards_vF.pdf' -OutFile rebuild/.tools/zatca-reference/security-standard-20230519.pdf
Command: Invoke-WebRequest -Uri 'https://www.zatca.gov.sa/en/e-invoicing/introduction/guidelines/documents/e-invoicing_detailed__guideline.pdf' -OutFile rebuild/.tools/zatca-reference/detailed-guideline-202305.pdf
Command: python - (hashlib SHA256/size of the two downloaded public source files)
Command: bundled CodexPrimaryRuntime Python - (pypdf PdfReader text extraction for the two ignored public PDF files)
Both downloads succeeded; text extraction confirmed27/66 pages. ZS03 security737722 bytes SHA2569049935ee34f9d491c592151506984944d036b5f946f77b443321bf580e704d4; ZS02 guide1095156 bytes SHA25655b7dfb481b8732078ee8fa6264a42a7293ac555b0682a8458a75f634e4ff2e4. SOURCES.json and EGS_CONTRACT.md retain exact URLs, versions and bounded section/page review. Current official security page links19May2023 and displays10Aug2026 update. Web find calls on the detailed guide timed out; local extraction of the actual official download supplied the reviewed text, not fabricated contracts or commercial sources. This is source review, not provider/API or compliance verification.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Both exited0, no issues/no changes detected. No schema, dependency/lock, role, existing service/UI or legacy change/deletion. No browser/DB suite needed for this isolated pure contract; none claimed. No raw PDFs staged, no push/CI/deployment. Only egs_generation_contract complete; registry, generation persistence, sequencing/recovery, canonical hash verification and actual credential/provider paths remain separate work. T069 remains blocked, M05 in_progress, M06 pending; next task/blockers saved in STATUS.json.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Passed2026-11-12 after state updates:781 tracked legacy files,10 source-linked specifications,6 boundaries. No inventory refresh, deletions or unexplained legacy changes. Whitespace preparation removed a trailing documentation blank line. Governance supplements the pure tests and does not prove missing runtime EGS behavior.

## T074 | passed
Task: R10
Step: R10-M05 (diagnostic history UI)
Date: 2026-11-12
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k test_validation_history_http --failfast
2/2 new PostgreSQL/HTTP cases passed in26.342s on isolated test_optics_rebuild_dev. Covers empty state;11 stored attempts with newest-first pages of10/1; invalid/overflow page values; three local statuses; SDK-version sanitization; omission of raw tool messages, reason, operation key and payload digest; no writes/audits/journals or adapter execution on GET; POST405; revoked branch, unknown invoice and other tenant denied. No SQLite, no template-generated approval or new role grant.

Command: $env:PLAYWRIGHT_BROWSERS_PATH=Join-Path (Resolve-Path rebuild/.tools).Path 'browsers'
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser -k InvoiceRecordBrowserTests --failfast
2/2 augmented Chromium workflows passed in23.828s after T073 fixture correction. Desktop and390px phone without JavaScript display all three diagnostic statuses, explicit no-approval/no-submission notice, native details disclosure, wrapped hash, hidden reason and no action/form. Existing invoice amounts, clinical privacy and journal-link regression checks remain. Final screenshot-only scroll-to-top refinement rerun passed2/2 in18.461s; not counted twice. Visually inspected invoice-record-desktop.png and final invoice-record-phone.png. Full-page mobile capture initially included an offscreen fixed skip link after scrolling to details; capture now starts at scroll0 and does not mask totals. No global skip-link behavior or application logic changed for the capture.

Unique relevant cases4 (2 new PostgreSQL/HTTP and2 augmented browser). Adapter fixtures are synthetic; no new real SDK, signature, sandbox or compliance evidence. No HTTP endpoint to run SDK/import XML/report, issue or submit invoices. No new migration, dependency, role-template, legacy or cleanup change; no push/CI/deployment. Only validation_history_ui completes; M05 in_progress and official_validation blocked by T069. Next work and blockers retained in STATUS.json.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Both exited0 (no issues; no changes detected).

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Final governance passed2026-11-12; discovery781 tracked legacy files,10 source-linked specifications,6 boundaries. No inventory refresh or deletion. A trailing blank line in documentation was removed before final whitespace verification. Static checks supplement the executed HTTP/browser tests.

## T073 | failed
Task: R10
Step: R10-M05 (diagnostic history screen)
Date: 2026-11-12
Command: $env:PLAYWRIGHT_BROWSERS_PATH=Join-Path (Resolve-Path rebuild/.tools).Path 'browsers'
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser -k InvoiceRecordBrowserTests --failfast
Stopped after1 test in10.770s with1 fixture error before browser interaction: the existing financial-read fixture used a synthetic CRN with punctuation that is correctly rejected by the XML candidate builder. The newly added attempt setup reaches that builder. Supply a valid synthetic CRN through the source profile fixture before the quote/invoice snapshot is created; do not edit stored invoices or weaken CRN validation. Application/HTTP tests had passed2/2 separately; this failed browser run is not acceptance evidence.

## T072 | passed
Task: R10
Step: R10-M05 (persisted diagnostic validation attempts)
Date: 2026-11-12
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k StoredValidationTests -k FiscalXmlTests -k SdkProtocolTests --failfast

18/18 passed in2195.650s (actual runner wall time, not a performance benchmark):4 new PostgreSQL/Django cases and14 pure XML/parser regressions. Isolated test_optics_rebuild_dev; no SQLite. Covers saved passed/failed/blocked history; identical-key replay without another SDK invocation; changed-input rejection; concurrent same-key SDK execution outside locks with one stored attempt; tenant/branch denial before adapter and replay; revocation during SDK denied before insert; audit rollback; no invoice/journal/reserved-stock effects; refusal to start inside a transaction; PostgreSQL report-to-invoice binding, exact allowed report keys, bounded hash/size, closed production flags, immutable update/delete; complete service execution under independently restricted runtime role and denied update; additive migrations preserving existing invoice and absence of the new table in public. The temporary test role includes only the deployment-equivalent public directory read grants and tenant grants. T071 retains three fixture failures; no failure counted as a pass.

Adapter responses in these cases are synthetic; they verify service persistence and permissions, not real SDK acceptance or provider compliance. T069 remains blocked. No new HTTP/UI or browser workflow; no browser run claimed. No imported report/XML, EGS sequence allocation, signature certificate, or production approval introduced. Runtime cannot change/delete attempts; database shape guards are not cryptographic proof that SDK executed. Stored passed never opens invoice issuance/correction/submission.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrate-all
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run configure-runtime
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run verify-runtime
All exited0. sales0011/0012 applied to isolated rebuild dev configuration; runtime configured and verified. No lock/dependency change, legacy edits/deletions, raw SDK/Waseel content, remote change, push or deployment. Only persisted_validation_attempts complete under ADR0026. M05 in_progress, official_validation blocked, M06 pending; next work/blockers remain in STATUS.json.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Passed2026-11-12 after state updates; discovery781 tracked legacy files,10 source-linked specifications,6 boundaries. A trailing documentation blank line found during preparation was corrected before final whitespace pass. No inventory refresh; no deleted files. Static checks supplement the executed PostgreSQL tests.

## T071 | failed
Task: R10
Step: R10-M05 (persisted diagnostic attempts)
Date: 2026-11-12
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k StoredValidationTests --failfast
Stopped after1 test in41.238s with1 setup error: the new fixture adapter omitted the login helper required by shared workspace setup. No application acceptance obtained. Added the existing login/get/post fixture helpers and an independent tearDown using this class's super(), without weakening application constraints or assertions. The failed run is retained; rerun evidence follows separately.

Retry of the same command stopped after1 test in54.683s with1 fixture failure: login returned404 because the new test class did not apply the shared synthetic-host settings. Added the same bounded host/SSL/password-hasher overrides used by the source fixture classes. No application assertion or access policy changed; neither failed run is passing evidence.

Third run stopped after2 tests in64.506s with1 runtime-role fixture error. Concurrency/replay and scope test passed; the restricted-role fixture omitted the public directory read grant already provided by deployment and other runtime tests. Added only public schema usage and SELECT on directory_company to that temporary test role, matching the existing contract; no ERP superuser bypass or extra application write grant. Failed run retained.

## T070 | passed
Task: R10
Step: R10-M05 (read-only document validation report)
Date: 2026-11-12
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k InvoiceDocumentTests -k FiscalXmlTests -k SdkProtocolTests --failfast

25/25 passed, exit0:11 PostgreSQL/Django document cases (3 new report cases,8 regressions) and14 pure XML/parser regressions. Isolated test_optics_rebuild_dev; no SQLite. Runner reported37643.038s across2026-11-11/12 with prolonged tool-response interruptions. This is the actual recorded wall time, not a performance benchmark; cause of the interruption was not established.

New cases verify exact bytes passed to the adapter and matching SHA256/size, changed counter changing the hash, immutable copied SDK stages/hashes, all production flags false, no invoice/journal/reserved-stock/audit changes; exit0 semantic failure distinct from missing SDK; redaction of unavailable-tool messages and propagation of unexpected programming errors; revoked branch access, unknown invoice and other tenant denied before adapter; transaction rejected before SDK. Adapter responses are synthetic service-contract fixtures, not new real SDK or compliance evidence. T069 remains blocked; no canonical signature success claimed. No UI changes, so browser workflows were not rerun. No new persistence or migrations.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Both exited0 (no issues; no changes detected). No dependency/lock, legacy, role-template or cleanup changes. No push, remote changes or deployment. This completes only document_validation_report under ADR0025; M05 remains in_progress and M06 pending. Per-document trusted storage/issuance binding, compatible SDK and R13 environment/certification gates remain outstanding.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Passed2026-11-12; discovery781 legacy files,10 source-linked specifications,6 boundaries. Whitespace-only trailing blank line found during preparation was removed before passing. No inventory refresh or deleted files. Static checks supplement executed tests, not SDK acceptance.

## T068 | passed
Task: R10
Step: R10-M05 (document contract and XML candidates only)
Date: 2026-11-11
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k InvoiceCoreTests -k InvoiceDocumentTests -k FiscalXmlTests -k SdkProtocolTests -k test_additive_migration_preserves_tax_quote -k test_postgresql_constraints_runtime_and_additive_migration -k test_migration_preserves_chart_period_and_fiscal_profile_history -k test_migration_preserves_existing_fiscal_revision -k test_migration_preserves_existing_chart_period_and_ledger_history -k test_additive_migration_preserves_existing_catalog -k test_additive_shift_migration_preserves_register_configuration --failfast

45/45 passed in736.866s:31 PostgreSQL/Django (16 invoice core,8 new document,7 migration regressions) and14 pure XML/parser cases. Isolated test_optics_rebuild_dev, not SQLite. Covers both explicit buyer types, version history/replay, invalid/stale/foreign source, same-key concurrency and audit rollback, tenant/branch/client/role restrictions and CSRF, immutable runtime grants, deferred source binding, no financial/stock side effects, canonical UTC date handling, deterministic amounts/discount/base quantity, corrupt snapshots/control characters, unsupported fiscal contexts, semantic SDK parser false-success/duplicate-stage/redaction and missing-runtime/DTD/UTF8 boundaries. No Java under DB transactions. Existing migration tests restore all dependency graph leaves after cross-app additions; legacy migrations unchanged.

Earlier related runs passed: invoice core16 in316.795s; document/pure20 in140.852s; targeted HTTP/pure13 in21.983s; final pure14 in0.073s. These reruns do not increase unique counts. The closed issue/correction boundary remains isolated only in synthetic accounting-core tests, not bypassed in the application.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-policy
48/48 passed in0.006s, immutable role policy unchanged.

Command: $env:PLAYWRIGHT_BROWSERS_PATH=Join-Path (Resolve-Path rebuild/.tools).Path 'browsers'
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser -k InvoiceDocumentBrowserTests -k InvoiceRecordBrowserTests -k BillingPreparationBrowserTests -k CashOrderBrowserTests -k JournalBrowserTests --failfast
11/11 Chromium passed in157.975s. Includes two new document workflows: explicit registered-business fields and switching to consumer without changing history; consumer phone390 without JavaScript or buyer identifier. Nine regression cases cover invoice read, preparation, cash order and manual journal. Visually inspected ignored invoice-document-business-desktop.png and invoice-document-consumer-phone.png; responsive RTL form and bounded scrolling history table. No production data.

Unique relevant application cases104 =45+48+11, including24 new (8 PostgreSQL,14 pure,2 browser). This is a local related-suite result, not full CI or SDK acceptance. Real SDK controls remain blocked in T069 and are excluded from this count.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrate-all
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run configure-runtime
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run verify-runtime
All exited0. Additive sales0010/finance0008 applied to isolated rebuild dev database; restricted runtime grants verified. No dependency/lock or legacy changes. Deleted only two ignored synthetic probe private-key files, recorded in CLEANUP.md. No SDK sample keys used, no push/CI/merge/deployment. M05 remains in_progress; official_validation blocked by T069. Next work and unresolved blockers retained in STATUS.json.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
All passed2026-11-11 after documentation updates; discovery781 tracked legacy files,10 source-linked specifications,6 boundaries. Initial whitespace check flagged trailing blank lines in appended documentation, corrected before final pass. No inventory refresh or unexplained legacy deletions. Static governance is supplementary to executed tests.

## T067 | failed
Task: R10
Step: R10-M05 (exploratory local SDK controls)
Date: 2026-11-11
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python .tools/fiscal_probe.py
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python .tools/sign_fiscal_probe.py
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python manage.py verify_fiscal_xml --sdk-root zatca-envoice-sdk-203/zatca-envoice-sdk-203 --java rebuild/.tools/java11/jdk-11.0.33+10-jre/bin/java.exe --openssl 'C:/Program Files/Git/usr/bin/openssl.exe' --legacy-signer-control --report .tools/fiscal-xml-qa/compat-control-report.json

Exploratory helper paths ran from rebuild with resolved absolute SDK/Java paths; they are ignored local probes, not repeatable acceptance commands. Java exit0 and helper completion did not imply validation success. Initial XML passed XSD/EN but failed KSA for missing address/payment/security fields and net-price representation. Completed explicit buyer/address/supply/payment fields, used documented price base quantity, isolated PIH configuration with the documented initial hash, and official English reason text in XML while retaining Arabic saved classifications. No source amounts, VAT, quantity or units changed to satisfy the tool. Ordinary VAT candidates now explicitly reject O/export and unsupported buyer-dependent contexts rather than fabricate contracts.

The first 13-control compatibility deck had four unmet positive expectations: negative rounding, Z/E reason text, and O. Corrected Z/E text; O is explicitly outside the supported contract, with rejection tests. The negative-rounding failure remains. The signer also rejected UTC Z; only a separately flagged synthetic QA specimen removes Z. Final canonical output retains Z. No sample credentials/certificates/keys used; temporary synthetic keys only. Failed probes remain failed evidence; final bounded SDK outcome is T069, application acceptance T068.

## T069 | blocked
Task: R10
Step: R10-M05 (official_validation)
Date: 2026-11-11
Command: $sdk=(Resolve-Path 'zatca-envoice-sdk-203/zatca-envoice-sdk-203').Path; $java=(Get-ChildItem 'rebuild/.tools/java11/*/bin/java.exe' | Select-Object -First 1).FullName
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python manage.py verify_fiscal_xml --sdk-root $sdk --java $java --openssl 'C:/Program Files/Git/usr/bin/openssl.exe' --report .tools/fiscal-xml-qa/strict-control-report.json
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python manage.py verify_fiscal_xml --sdk-root $sdk --java $java --openssl 'C:/Program Files/Git/usr/bin/openssl.exe' --legacy-signer-control --report .tools/fiscal-xml-qa/final-compat-control-report.json

Both commands exited1. Strict mode status=blocked: seven ordinary standard examples passed XSD/EN/KSA/PIH; negative rounding failed BR-KSA-F-04; unsigned simplified failed as expected; signer could not sign canonical UTC-Z XML. Compatibility mode status=failed: 13 controls,12 expectations met, negative rounding still unmet. Its separately modified synthetic simplified specimen passed XSD/EN/KSA/QR/SIGNATURE/PIH using a freshly generated temporary self-signed certificate, not a ZATCA certificate. canonical_simplified_signature_verified=false, production_ready=false, can_issue_invoice=false, can_submit_to_zatca=false. Invalid schema, inconsistent totals, unsigned simplified and altered signature were rejected semantically despite Java exit0. No API/sandbox/clearance/reporting/onboarding verified.

Actual sanitized reports copied unchanged to zatca/SDK_308_STRICT.json and SDK_308_CONTROLS.json; latter timestamp2026-11-11T16:15:15UTC. SDK3.0.8 CLI SHA256 e0a250bf8871d085ef616ad9865dae70a19c2d3a83d40517a8808561bf403bf2; component and XSD-tree hashes retained in the report. SDK_COMPATIBILITY.md compares the local20210819 rule with official2023 XML Standard sections. User confirms no newer local package and asks to continue documenting the gap. official_validation remains blocked, M05 in_progress, issuance/correction closed; compatibility specimen is not canonical-signature evidence. No passing-test count includes these incomplete SDK controls.
>>>>>>> codex/r03-foundation

## T061 | passed
Task: R10
Step: R10-M04
Date: 2026-11-11
Command: GitHub Actions Rebuild foundation — pdm run check; pdm run migrations-check; pdm run migrate-shared; pdm run configure-runtime; pdm run verify-runtime
Command: pdm run test
Command: pdm run test-policy
Command: pdm run test-browser
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1

نجح التشغيل الكامل https://github.com/Elhussin/osm/actions/runs/42997368170 للـcommit266bbebcd46114f605d84dd947a9ba2270ff14cd، job130444701870. تحققت من completed/success واستخرجت العد والزمن من سجل المهمة:282 Django/PostgreSQL خلال2354.386s، و48 سياسة خلال0.006s، و38 Chromium خلال242.904s؛ المجموع368 حالة فريدة. نجحت جميع خطوات الإعداد والـlock والترحيل والمنح والمتصفح وفحص الخطة والحصر؛ لا خطوة فاشلة. يشمل ذلك21 حالة M04 جديدة مع كل الوحدات السابقة، وترحيلات sales.0005–0007 والكود النهائي الذي راجع بصريًا.

أغلقت R10-M04 وحدها وفق ADR0021 وT060/T061؛ R10 تبقى in_progress، والتالي M05 للفواتير والترحيل المحاسبي. أبقي T059 للفشل المصحح، ولا تضاعف إعادات التشغيل المحلية عدد الحالات. لا فاتورة أو تحصيل أو صرف أو قيد مالي أو اتصال مزود من M04؛ حفظ الطلب وحجزه لا يثبتان امتثال ZATCA أو SDK. بوابات Z01–Z06 واختيار الأجهزة في مراحلها، ولا بيانات حقيقية أو أسرار أو حذف أو تغيير legacy أو تبعيات أو دمج main أو نشر إنتاج. تحديث الإغلاق توثيقي فقط؛ مرجع الكود المختبر مثبت أعلاه.

## T060 | passed
Task: R10
Step: R10-M04
Date: 2026-11-11
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k CashOrderTests --failfast

نجحت18/18 حالة خلال537.373s على PostgreSQL بقاعدة الاختبار المستقلة test_optics_rebuild_dev. يشمل ذلك المسودة والتأكيد والإلغاء والتكرار والمفاتيح الفرعية المحجوزة مسبقًا وآخر كمية وrollback وتغيّر العميل والسعر والتصنيف والفحص والوردية، وصورة الفحص وغيابها، والخدمة وعدسة التصنيع، والتتبع المنتهي والبحث المقيد، وعزل الشركة والفرع والعميل وغياب الجداول من public، والمنح وتشغيل تأكيد/إلغاء تحت runtime مقيد. لم تضف صلاحيات مخزون عامة للكاشير، ومنعت خدمات المخزون اليدوية من تغيير حجز الطلب.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k test_foreign_patient_bindings_and_sql_hold_transition_guards -k ReservationTests --failfast

نجحت14/14 خلال391.548s:13 اختبار حجز سابق تثبت بقاء الصرف والتحرير والعكس والتنافس والتكرار والصلاحيات وHTTP/CSRF والمنح والذرية، واختبار M04 إضافي يرفض عميلًا أو فحصًا لعميل آخر، ويثبت خطأ order hold scope mismatch لحجز فرع/بند غير مطابق وخطأ invalid order transition لمحاولة إعادة فتح الطلب المؤكد. إجمالي M04 الجديد حتى هذه النقطة19 حالة PostgreSQL/HTTP؛ لا يحتسب أي تشغيل T059 الفاشل نجاحًا.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser -k CashOrderBrowserTests -k RetailTaxBrowserTests --failfast

نجحت4/4 Chromium خلال98.956s: تدفق طلب سطح المكتب من العميل بلا معرف خارجي إلى التسعير والمسودة وإعادة التسعير230 والتأكيد والإلغاء، وهاتف390 دون JavaScript حتى التأكيد، واختبارا M03 السابقان للتصنيف والخصمين. الصور الصناعية المستبعدة cash-order-desktop-confirmed.png وcash-order-phone-confirmed.png راجعت بصريًا؛ الجداول داخل تمرير أفقي ولا تجاوز عرض body.

المراجعة كشفت عرض التأكيد كخيار افتراضي بعد التأكيد؛ صحح GET ليعرض الإلغاء فقط، مع بقاء إعادة طلب التأكيد المحفوظ عبر POST للخدمة التي تعيد التفويض. أعيد اختبار HTTP ذي الصلة1/1 خلال30.760s، ومتصفح الطلب2/2 خلال50.441s مع تأكيد اختيار cancel بعد التأكيد، وأعيدت مراجعة الصورتين. لا تغيير محرك الحساب أو المخزون من تصحيح العرض. الإجمالي المحلي36 حالة فريدة مرتبطة بالتغيير، منها21 حالة M04 جديدة و15 حالة سابقة؛ إعادة التشغيل لا تضاعف العد.

ضبطت تسمية confirmed إلى «مؤكد» حتى لا يوحي الطلب غير المخزني بحجز فعلي أو تنفيذ جاهز؛ القيم المخزنة draft/confirmed/cancelled ثابتة. ولد وطبق ترحيل وصف الحقل sales.0007، ونجح migrations-check، وأعيد متصفح الطلب2/2 خلال60.415s ثم مراجعة صورتي سطح المكتب والهاتف النهائيتين. أعيد configure-runtime وverify-runtime بعد آخر ترحيل بنجاح. يثبت الحجز من OrderHold وأحداث المخزون، وليس من تسمية الحالة.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k test_http_customer_without_identifier_order_csrf_and_forgery --failfast
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser -k CashOrderBrowserTests --failfast

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrate-all
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run configure-runtime
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run verify-runtime
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check

نجحت الإعدادات وNo changes detected والـlock والمنح وفحص الخطة والحصر781 و10 مواصفات و6 حدود تصنيف والمسافات. طبق sales.0005/0006 على قاعدة التطوير المستقلة، ثم حدثت المنح ونجح verify-runtime. لا تغيير legacy أو تبعيات أو حذف أو أسرار. هذا إثبات محلي محدد؛ M04 تبقى in_progress إلى التحقق الشامل، دون فاتورة أو تحصيل أو SDK أو اتصال بالهيئة.

## T059 | failed
Task: R10
Step: R10-M04
Date: 2026-11-11
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run manage makemigrations sales
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run python manage.py makemigrations sales
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k CashOrderTests
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k test_cashier_confirm_and_cancel_without_general_inventory_permission --failfast
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k CashOrderTests --failfast

أمر توليد الترحيل الأول استخدم اسم script غير موجود manage؛ صحح إلى run python manage.py، ونجح التوليد وفحص Django. أول13 حالة انتهت152.642s بأخطاء إنشاء مخطط الاختبار: تعبير CASE في حارس PL/pgSQL احتاج أقواسًا داخل IF؛ لا حالات وظيفية ناجحة من هذا التشغيل. صححت الصياغة، ثم نجح مسار التأكيد والإلغاء المنفرد1/1 خلال28.306s.

تشغيل failfast التالي توقف بعد6 حالات خلال188.747s بخطأ اختبار العزل: helper جلب نموذج الشركة A داخل B قبل استدعاء الخدمة. صحح الاختبار لاستدعاء الخدمة بمعرف المستند مباشرة، مع توقع PermissionDenied. تشغيل تالٍ توقف بعد9 حالات خلال276.335s بسبب NoReverseMatch لعرض إصدار الطلب؛ أضيف القالب أثناء تشغيل العملية التي كانت قد حملت URLs القديمة. لا يحتسب هذا التشغيل نجاحًا للكود النهائي؛ جمدت الكود والقوالب والروابط وأعدت المجموعة من عملية جديدة متسقة. ظلت M04 in_progress؛ نتائج التحقق النهائي تسجل منفصلة بعد ظهورها.

## T058 | passed
Task: R10
Step: R10-M03
Date: 2026-11-11
Command: GitHub Actions Rebuild foundation — pdm run check; pdm run migrations-check; pdm run migrate-shared; pdm run configure-runtime; pdm run verify-runtime
Command: pdm run test
Command: pdm run test-policy
Command: pdm run test-browser
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1

نجح التشغيل الكامل https://github.com/Elhussin/osm/actions/runs/42977551766 للـcommit c19ec3f0e1fc1fe26466c083fb1def0603d7625f، job130380057977. استخرجت العد والزمن من سجل المهمة بعد completed/success:263 Django/PostgreSQL خلال1915.547s، و48 سياسة خلال0.006s، و36 Chromium خلال224.564s؛ المجموع347 حالة فريدة. نجحت جميع خطوات الإعداد والـlock والترحيل والمنح وفحص الخطة والحصر؛ لا خطوة فاشلة. يشمل ذلك اختبارات الوحدات السابقة مع24 حالة M03 الجديدة، وتصحيح الواجهة النهائي.

التشغيل الأول42976260775 للـcommit3d7d1e8 ألغي بعد استبداله بتصحيح الواجهة؛ نتيجته cancelled وليست passed أو فشل اختبار. لا يحتسب ضمن نجاح الإصدار النهائي. أبقي T056 للفشل المصحح وT057 للأدلة المحلية. أغلقت R10-M03 التقنية وحدها، وR10 تبقى in_progress؛ التالي M04 للطلب والعميل والوصفة والتسعير والحجز.

القيود: معاينة SAR وتصنيف داخلي وحساب ضمن ADR0020 وحد فرق التقريب ±0.01. لا مصفوفة أصناف حقيقية معتمدة أو صحة تسجيل أو XML/SDK/توقيع/اتصال هيئة أو بيع/ترحيل/تحصيل من هذا الجزء؛ Z01 جزئية وZ02–Z06 مفتوحة في مراحلها. لا تعديل legacy أو حذف أو أسرار أو تبعيات أو دمج main أو نشر إنتاج. تحديث الإغلاق توثيقي فقط؛ مرجع الكود المختبر مثبت أعلاه.

## T056 | failed
Task: R10
Step: R10-M03
Date: 2026-11-11
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k RetailAmountsTests
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k RetailAmountsTests -k RetailTaxTests
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k test_invalid_sources_dates_and_row_limits_leave_no_quote -k test_classification_http_append_and_forged_branch_rejected -k test_runtime_immutability_and_database_constraints

المحاولة الأولى10 حالات/0.047s فشلت بخطأين: بيانات اختبار هللات كتبت .03/.04 بدل صيغة الإدخال الصريحة0.03/0.04. المحاولة التالية20 حالة/126.187s فشلت بخطأ توقيع grant_tenant_runtime في الاختبار وبعرض إجمالي بفاصل محلي مختلف عن تفاصيل البنود. صحح توقيع helper ووحّد عرض المبالغ المحفوظة. إعادة20 حالة نجحت126.233s (T057). إضافة3 حالات تحقق انتهت39.815s بخطأ اختبار واحد: تقييم queryset كسول بعد خروج طلب HTTP إلى public. صحح الاختبار لفحص خيارات HTML المرسومة، بدل استعلام خارج tenant_context. بقيت نتائج الفشل محفوظة، ولم تعتبر نجاحًا. الاختبار المتصفح اللاحق لهذا الأمر لم يبدأ بسبب exit غير صفر.

## T057 | passed
Task: R10
Step: R10-M03
Date: 2026-11-11
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k RetailAmountsTests -k RetailTaxTests
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k test_invalid_sources_dates_and_row_limits_leave_no_quote -k test_classification_http_append_and_forged_branch_rejected -k test_runtime_immutability_and_database_constraints
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k test_classification_http_append_and_forged_branch_rejected
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser -k RetailTaxBrowserTests

20/20 Django خلال126.233s، ثم نجحت حالتا المدخلات والمنح من تشغيل3 حالات39.815s (فشله محفوظ T056)، وأعيدت حالة HTTP المصححة فنجحت1/1 خلال11.567s. بعد اكتمال الحالات الجديدة شغلت المجموعة موحدة على الكود النهائي:22/22 نجحت خلال147.286s. الإجمالي22 حالة جديدة فريدة، تشمل10 حساب و12 PostgreSQL/HTTP. الدور المقيد نفذ إلحاق تصنيف وإنشاء معاينة فعلية؛ رفض تعديل/حذف السجلات، وقيود SQL رفضت الشكل والمجاميع المخالفة. ثبت غياب الجداول من public والعزل والتنافس والذرية والتكرار وسحب الصلاحيات حتى superuser، وحجب معاينة العميل بعد إزالة رابطه، وترحيل إضافي يحفظ الكتالوج، وثبات اللقطات وعدم ترحيل مخزون/دفتر.

المتصفح2/2 خلال19.138s على Chromium المحلي، مع PLAYWRIGHT_BROWSERS_PATH إلى rebuild/.tools/browsers. سطح المكتب يحسب115 وخصم بند10% ثم خصم إجمالي11.50 إلى92 (80+12)، ويحفظ المعاينة بعد حظر تصنيف لاحق. الهاتف390 دون JavaScript يضيف بندًا دون فقد القيم ويحسب بندين وخصم إجمالي23 إلى184، دون تجاوز عرض body. راجعت صورتَي retail-tax-desktop.png وretail-tax-phone.png المحليتين المستبعدتين؛ الجدول داخل تمرير أفقي، والمجاميع والنصوص واضحة. لا أجهزة فعلية أو SDK أو XML أو بيئة هيئة من هذه الأدلة.

مراجعة صورة النموذج كشفت تسمية فرع بمعرف داخلي وأخطاء تحقق مبكرة عند إضافة بند. صححت تسمية الخيار للاسم والرمز، وإضافة السطر باستعادة قيم أولية دون تحقق قبل الحفظ، مع رفض عدد صفوف مزور. أعيدت حالتا HTTP ذات الصلة فنجحتا2/2 خلال24.962s، والمتصفح2/2 خلال19.516s مع تأكيد اسم الفرع وغياب أخطاء الحقول بعد الإضافة. تغير الواجهة فقط؛ أعيد check وmigrations-check والمسافات بنجاح. التشغيل الأول CI42976260775 يخص الكود قبل هذا التصحيح، ولا يعتبر تحققًا للكود النهائي.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrate-all
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run configure-runtime
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run verify-runtime
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
Command: git diff --check

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1

نجحت الإعدادات وNo changes detected وlock والمسافات وفحص الخطة والحصر781 و10 مواصفات و6 حدود تصنيف؛ طبق sales.0004 على قاعدة التطوير المستقلة، ثم حدثت المنح ونجح runtime. الأسعار القديمة صافية دون تحويل بيانات. المصادر الرسمية بقيت SHA256 مطابقة بعد القراءة فقط. لا تغيير legacy أو تبعيات أو حذف أو أسرار. تبقى M03 in_progress إلى التحقق الشامل؛ حد دعم فرق التقريب ±0.01 موثق، لا ادعاء امتثال أو اتصال.

لا توجد نتائج اختبارات للتطبيق الجديد بعد. نتائج فحص خطة العمل تسجل هنا بعد تشغيلها. فشل تشغيل Python المحلي لوحظ في 2026-11-09؛ لم تُشغّل اختبارات Django أو قاعدة البيانات.

## T000 | passed
Task: R00
Date: 2026-11-09
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1

البيئة: Windows / PowerShell، لا يتطلب Python أو PostgreSQL.
النتيجة: exit code 0. نجح فحص الملفات المطلوبة والخطة والتبعيات والتنظيف، ونجحت 9 حالات للمدقق: رفض إنجاز بلا دليل، وتبعية مجهولة، وتبعية غير منجزة، ودورة، ومعرف مكرر، وحالة مجهولة، وغياب نتيجة، وقبول دليل صحيح، ورفض دليل يخص مهمة أخرى.
القيود: هذه اختبارات سير العمل فقط؛ لا تثبت عمل Django أو سلامة وحدات legacy أو جاهزية ERP. المدقق يفحص سجل الأدلة ولا يشغّل اختبارات التطبيق نيابة عن منفذ المهمة.

## T001 | passed
Task: R01
Date: 2026-11-09
Command: pwsh -NoProfile -File scripts/check-discovery.ps1

البيئة: Windows / PowerShell / Git، دون تشغيل النظام القديم أو قاعدة بياناته.
النتيجة: exit code 0. تطابق الحصر مع 781 ملف legacy متتبع موجود؛ اكتمال 10 مواصفات قبول وربطها بمصادر موجودة وanchors فعلية؛ نجاح 6 اختبارات حدود تصنيف تشمل الأسرار والترحيل والبيانات والسكربتات التشغيلية. ولّد الحصر أولًا باستخدام -RefreshInventory ثم تحقق منه بالأمر أعلاه دون إعادة توليد.
القيود: هذه اختبارات اتساق الحصر والمواصفات، وليست تنفيذًا لسيناريوهات ERP. أسئلة الأجهزة وoffline ومصدر التأمين ما زالت مفتوحة ومربوطة بالمراحل المعنية. PDM غير ظاهر في PATH؛ لم نعتبر وجود lock نجاحًا في التشغيل. تحقق origin محليًا فقط؛ لا اتصال أو تعديل للمستودع البعيد.

## T002 | passed
Task: R00
Date: 2026-11-09
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1

بعد إغلاق R01 كشف فحص المدقق أن عينة النجاح المصطنعة تستبدل سجل الأدلة بالكامل، فتفقد دليل T001. عُدلت العينة لتضيف سجلها المصطنع إلى السجل الحقيقي دون تعديل الملفات. أعيد التشغيل: exit code 0، ونجحت جميع حالات الرفض والقبول التسع مع وجود مهمتين مكتملتين. لم يتغير شرط وجود دليل نجاح لكل مهمة. أعيد تشغيل check-discovery.ps1 دون refresh ونجح أيضًا.

## T003 | passed
Task: R01
Date: 2026-11-09
Command: pwsh -NoProfile -File scripts/check-discovery.ps1

بعد إدراج إجابات المستخدم ونطاق وصيل: exit code 0؛ بقي الحصر مطابقًا لـ781 ملفًا، ونجح تحقق 10 مواصفات قبول ومصادرها، بما فيها S08/S09 المنقولان إلى INSURANCE_WORKFLOW.md. نجحت اختبارات حدود التصنيف الستة، وcheck-rebuild.ps1 وحالاته التسع، وgit diff --check.
الحدود: تحقق توثيق ومواصفات فقط؛ لا اتصال بوصيل ولا اختبار وظيفي للأهلية أو الموافقات أو المطالبات. الأجهزة مؤجلة والنسخة الأولى متصلة بالإنترنت.

## T004 | passed
Task: R01
Date: 2026-11-09
Command: & 'C:/Users/Hussam/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe' scripts/check_waseel_docs.py

ثم الأمر بنفس المفسر: scripts/test_waseel_docs.py. البيئة: Windows مع Python المرفق بتبعيات التطبيق؛ السكربتان يعتمدان على مكتبة Python القياسية فقط. ولّد الحصر أولًا باستخدام --refresh، ثم أعيد فحصه دون إعادة توليد.

النتيجة: exit code 0؛ تطابق بصمات وبنية 9 ملفات مصدر و17 طلب Postman و18 ورقة و5 أمثلة JSON. نجحت 7 اختبارات: حجب القيم الخاصة، التمييز بين null/zero/false/empty، حجب الاعتماد وقيم query ومعرف المزود، رفض مضيف غير مراجع، وسم JSON غير الصالح، تحقق Vision وحالات partial/pended/Error من المصادر، وتحقق أن الأصول مستبعدة وغير متتبعة في Git.

نجح check-discovery.ps1 (781 ملفًا و10 مواصفات و6 حدود تصنيف)، وcheck-rebuild.ps1 وحالاته التسع. كشف diff --check اختلاف نهايات الأسطر في .gitignore؛ وحد الملف إلى LF وأعيد الفحص بنجاح. لا حذف أو تعديل لمواد وصيل الأصلية، ولا اتصال بالشبكة أو اختبار صلاحية قيم الدخول، ولا إثبات اتصال أو امتثال أو إنجاز R12/R13.

## T005 | passed
Task: R02
Date: 2026-11-09
Command: & 'C:/Users/Hussam/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe' -m unittest discover -s rebuild/tests -v

البيئة: Windows / Python المرفق بتبعيات التطبيق، مكتبة قياسية فقط؛ دون Django أو قاعدة بيانات. القرار استند لإجابة المستخدم: كل حساب يتبع شركة واحدة فقط.

النتيجة: exit code 0، نجح 44 اختبارًا (P01–P40 وأربعة اختبارات سجل وسياسة). شملت رفض اختلاف شركة المستخدم أو المورد أو المنحة، وفروع غير مخولة أو معطلة، وإلغاء منحة، ونقل مخزون يحتاج الفرعين، وفصل صلاحية تكوين وصيل عن إرسال طلباته، ورفض الأفعال والأدوار المجهولة، واستقلال التقييم المتعاقب. أعيد التشغيل دون -v ونجح أيضًا.

نجح check-discovery.ps1 وcheck-rebuild.ps1 وgit diff --check. نجح تحقق حصر وصيل دون refresh ولم تتغير مصادره. لم تتغير ملفات legacy ولا حصرها، ولا حذف إضافي. أضيف تجاهل cache Python الجديد فقط.

المخرجات: ADR 0003 وACCESS_MODEL.md وACCESS_VERIFICATION.md وaccess-matrix.json والسياسة في rebuild/access/policy.py. حُسم Q06، والتالي R03. حدود الإثبات: R02 مرحلة تصميم وسياسة مجردة مكتملة؛ I01–I20 اختبارات قاعدة/HTTP وتشغيل ما زالت planned لمراحلها. لم تُنشأ migrations أو جداول أو مسارات مصادقة، ولا يُستدل من هذه النتيجة على تحقق عزل PostgreSQL والجلسات فعليًا.

## T006 | failed
Task: R03
Date: 2026-11-09
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test

أول تشغيل PostgreSQL: نجحت فحوص المخططات والمصادقة والجلسات، لكن فشل tearDownClass لاختبار health لأن patch استهدف connection proxy وأفسد غلاف منع الاتصال الخاص بـSimpleTestCase (AttributeError: function has no attribute wrapped). عزل فحص الجاهزية في database_ready وتعديل mock لاستهدافه أصلح الاختبار دون إضعاف حظر قاعدة البيانات في SimpleTestCase. لا تُحسب هذه المحاولة نجاحًا.

## T007 | passed
Task: R03
Date: 2026-11-09
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test

البيئة: Windows، Python3.12.14/PDM2.29.7، حاوية PostgreSQL16 جديدة optics-rebuild-db-1 على 127.0.0.1:55432. Django5.2.19 وdjango-tenants3.14.0 وpsycopg3.3.8 من pdm.lock جديد. اكتمل التثبيت الأول على .venv فارغة، ونجح lock --check وsync --clean اللاحقان.

النتيجة: exit code 0، 9 اختبارات أساس؛ اختبار TransactionTestCase واحد يتضمن ستة فحوص فعلية (pg_tables لـpublic وشركتين، نفس اسم الدخول بكلمتي مرور مستقلتين، فصل session store، رفض نطاق مجهول، استعادة schema_context بعد استثناء، ورفض شركة معلقة). دمر Django test_optics_rebuild_dev بعد الانتهاء. اختبارات الإعداد تمنع fallback إلى DB_* القديمة وترفض اسم قاعدة خارج optics_rebuild_* وتثبت اختيار runtime افتراضيًا. اختبارات health تثبت liveness دون قاعدة و503 منقحًا عند الخطأ ورفض host غير مسموح.

فحوص أخرى ناجحة:
- pdm run check وmigrations-check: لا مشاكل ولا تغييرات ترحيل غير مولدة.
- pdm run migrate-shared: ترحيل جديد على optics_rebuild_dev فقط.
- pdm run configure-runtime ثم verify-runtime: دور runtime يقرأ الدليل ويُرفض CREATE schema/table وUPDATE الدليل، دون طباعة كلمات المرور.
- pdm run test-policy: 44 اختبارًا ناجحًا بعد تثبيت البيئة الجديدة.
- تشغيل pdm run dev --noreload بحساب runtime، ثم Invoke-RestMethod على /health/live/ و/health/ready/: HTTP ناجح وalive/ready فعليًا.
- نجحت فحوص الخطة والحصر وgit diff --check وفحص تجاهل أسرار وأدوات البيئة. أُوقف خادم التطوير بعد اختبار HTTP؛ بقيت حاوية قاعدة التطوير الجديدة متاحة دون تغيير الحاويات الأخرى.

القيود: لا login UI أو أدوار/فروع مخزنة أو provisioning إنتاج كامل بعد. اختبارات المخططات لا تغطي كامل I01–I20. أضيفت .github/workflows/rebuild.yml لكن لم تدفع التغييرات أو يشغل GitHub Actions؛ شرط CI الأخضر ما زال مفتوحًا، ولذلك R03 لم تُغلق. لا SQLite ولا اتصال بقواعد أو بيانات legacy أو وصيل ضمن هذه الاختبارات.

## T008 | passed
Task: R03
Date: 2026-11-09
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs/42575805281/jobs

أذن المستخدم صراحة بالـcommit والدفع في هذه الجلسة. أُنشئ الفرع codex/r03-foundation ودفع commit 67a30e0299f73bead0d9bd5a430d907e1b2efac3 إلى Elhussin/osm. راجعنا 72 ملفًا مجهزًا: لا بيئات خاصة أو ملفات وصيل خام أو قيم أسرار .env الجديدة. أضيف .gitattributes لتوحيد نهايات الأسطر في ملفات البناء والتوثيق والاختبارات، ونجح diff --cached --check بعد ذلك.

الدليل البعيد: https://github.com/Elhussin/osm/actions/runs/42575805281 — status completed / conclusion success، وjob foundation وجميع خطواته success. شمل Ubuntu/PostgreSQL16، تثبيت PDM2.29.7، تثبيت من lock دون تحديثه، check/migrations-check/migrate-shared/configure-runtime/verify-runtime، واختبارات Django والسياسة وفحوص الخطة والحصر. قُرئ الدليل عبر GitHub REST باستخدام مصادقة Git القائمة دون عرض الاعتماد.

بهذا اكتملت بوابة R03 وأصبحت المهمة التالية R04. لا دمج في main، ولا نشر إنتاج أو استخدام بيانات legacy. بيانات CI صناعية. هذا الدليل لا يثبت متطلبات R04 التي لم تنفذ بعد.

## T009 | passed
Task: R04
Date: 2026-11-09
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test

البيئة: PostgreSQL16 المستقل وtest_optics_rebuild_dev، Django5.2.19 وPython3.12/PDM2.29.7. النتيجة: 33 اختبارًا ناجحًا خلال 143.818 ثانية. تشمل 9 اختبارات الأساس السابقة و24 حالة R04 لعمليات الإنشاء واستئنافه، جلسات وكلمات مرور مستقلة، CSRF وأعلام cookie، صلاحيات فروع وتعيينات حية، تعطيل حساب/فرع، عدم تجاوز superuser، قيود DB، دعوة/reset أحاديا الاستخدام ومقيدان بالشركة والغرض والوقت، إلغاء session بعد تغيير كلمة المرور، ملكية متزامنة، طلبات شركتين متزامنة، task context، provider scope، وaudit منقح غير قابل للتعديل والحذف لدور DB محدود.

أعيدت أربع حالات HTTP مستهدفة بعد تحويل الفروع والتدقيق إلى HTML بدل JSON ونجحت. وأعيدت ثلاث حالات بعد إضافة منح وصول فرع للمحاسب دون منحه صلاحيات كاشير، وخدمة تعطيل الفرع، وتأكيد SQLSTATE=42501 في منع تعديل/حذف audit؛ نجحت الحالات الثلاث. لا تُضاف هذه الإعادات إلى عدد الحالات الفريدة (33).

أثناء المراجعة صُحح تمييز تفويض دور شركة يحتوي أفعالًا فرعية عن تفويض عملية على مستند فرع؛ الاختبار الجديد يثبت منح accountant من المالك واستعادة المالك لكلمة مروره دون السماح لـcompany_admin برفع نفسه أو إعادة كلمة مرور المالك. قوالب الأدوار ثابتة؛ لا محرر أدوار مخصص غير مختبر.

نجح test-policy (44 اختبارًا إضافيًا؛ إجمالي فريد 77)، وcheck وmigrations-check وlock --check وconfigure-runtime/verify-runtime وcheck-discovery وdiff --check. طُبقت ترحيلات التطوير الجديدة دون إنشاء شركة أو كلمة مرور افتراضية في قاعدة التطوير. البيانات الصناعية والمخططات أنشئت في قاعدة الاختبار التي دمرت بعد كل تشغيل. اختبارات التزامن استخدمت اتصالات PostgreSQL منفصلة؛ لم يستخدم SQLite.

الحدود: الشاشات HTML أولية، دون اختبار بصري بمتصفح؛ تصميم وتجربة إدارة المستخدمين وتسليم الدعوات وإعداد البريد R05. لا قناة بريد فعلية أو queue أو اتصال وصيل. اختبارات الوحدات المالية/المخزون والتصدير تستكمل في مراحلها. R04 ينتظر CI على التغييرات الجديدة قبل إغلاق سجل هذه الجلسة؛ لا نستخدم نجاح CI القديم كدليل على الكود الجديد.

## T010 | passed
Task: R04
Date: 2026-11-09
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs/42594132931/jobs

دفع commit 74553dc7647a7978d9fcf50347874fbe07a4d62d إلى فرع المراجعة codex/r03-foundation ضمن مسار الحفظ والدفع المأذون. فحص 48 ملفًا مجهزًا أكد استبعاد ملفات البيئة والأدوات المحلية وقيم الأسرار الفعلية.

الدليل: https://github.com/Elhussin/osm/actions/runs/42594132931 — job foundation وجميع خطواته success. نجح التثبيت من lock والترحيل وقيود runtime ثم مجموعة Django/PostgreSQL والسياسة وفحوص الخطة والحصر على Ubuntu/PostgreSQL16. الكود يتضمن 33 حالة Django/PostgreSQL و44 سياسة (77 فريدة)؛ الاختبارات المتكررة محليًا ليست حالات إضافية.

أغلقت R04 للخدمات وحدود HTTP المحددة في ADR 0005 وR04_CHECKLIST، والتالي R05. لا دمج في main أو نشر إنتاج أو إرسال بريد أو اتصال وصيل. التحقق البصري وقناة تسليم الدعوات وواجهة الإدارة الموسعة لم تختبر هنا وتبقى ضمن R05، واختبارات بيانات الأعمال ضمن مراحلها.

## T011 | failed
Task: R05
Date: 2026-11-09
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser

فشلت المحاولة الأولى بسبب اسم label الذي تضمن علامة الحقل المطلوب، ثم كشف Chromium رفض POST الدخول 403 بسبب meta referrer=no-referrer. صُححت labels وReferrer-Policy إلى same-origin دون تخفيف CSRF. وبعد نجاح المتصفح الأول كشفت المراجعة البصرية تمدد RTL من عنصر sr-only في عمود جدول خارج العرض؛ ثبت موضع العنصر وأضيف فحص x=0 وعرض viewport الفعلي. هذه حالات فشل أصلحت وأعيد اختبارها، ولا تُعد نجاحًا أوليًا.

اختبار outbox الأول رفض رمز البريد لأن الاختبار قرأ URL-encoded token دون فك ترميزه؛ أُصلح الاستخراج وأعيد إثبات استهلاك الرمز الذي يعيد العامل تكوينه. لم تُطبع رموز خاصة أو ترسل رسائل حقيقية.

## T012 | passed
Task: R05
Date: 2026-11-09
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test

النتيجة: 48 حالة Django/PostgreSQL ناجحة خلال 71.902 ثانية، ثم أضيف وشغل اختبار عاملين متزامنين مستقل خلال 1.740 ثانية ونجح؛ الإجمالي الفريد الحالي 49 حالة Django/PostgreSQL (33 سابقة و16 R05). لم نعد كامل المجموعة لمجرد إضافة الحالة المستقلة؛ CI يشغل المجموعة الكاملة الجديدة. نجحت أيضًا 44 حالة سياسة مجردة، وأربع حالات Chromium بعد آخر تعديل خلال 11.656 ثانية؛ الإجمالي الفريد المحلي 97.

تشمل R05 منع التصعيد وتغيير بريد المالك وتفعيل الدعوة قبل قبولها، رفض معرفات الشركة الأخرى، البحث والتصفح وHTMX/no-store، تحقق الفروع وتعديلها، الملكية وكلمة المرور، استعادة موحدة ومحدودة المحاولات، إخفاق SMTP وإعادة محاولته وحدها الأقصى وإلغاء الرابط المستبدل وعزل outbox، عدم حفظ bearer token، قبول الرمز المعاد تكوينه، وخروج المعاملة قبل الشبكة وحجز عامل واحد للمهمة. SMTP في الاختبارات locmem أو mock، وليس مزودًا حقيقيًا.

المتصفح: تشغيل فعلي ببيانات صناعية عبر خادم Django وPostgreSQL، دخول وCSRF، تنقل HTMX يحتفظ بسياق الصفحة، بحث وحالة فارغة، دعوة SMTP queued ثم قبول وتسجيل دخول ورفض إدارة الأعضاء، dialog للهاتف بلوحة المفاتيح وEscape واستعادة التركيز والتخطي، عرض390/768/1440، ونموذج دون JavaScript مع خطأ ثم حفظ. فحصت صور سطح المكتب والهاتف، بلا overflow عام وبتمرير داخلي للجدول. الصور المحلية في .tools مستبعدة ولا تشمل صفحة رمز دعوة. لم يطلب المتصفح أصولًا خارجية.

نجح check وmigrations-check وlock --check وجمع خمسة ملفات static وبصمة HTMX. طبق migrate-all ترحيل identity.0003 على قاعدة التطوير المستقلة، وconfigure-runtime/verify-runtime نجحا، وأمر mail-worker --limit1 أنهى بصفر مهمات في الوضع اليدوي. جميع اختبارات البيانات في test_optics_rebuild_dev ودمرها Django؛ لا SQLite أو قاعدة legacy أو SMTP/وصيل/ZATCA حقيقي. الاختبار لا يثبت حمل إنتاج أو WCAG شاملًا أو متصفحات أخرى. R05 تنتظر CI الحالي قبل الإغلاق.

## T013 | passed
Task: R05
Date: 2026-11-09
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs/42635412157/jobs

دفع commit fe41f3bffdbfceb5e1c2fdb2194bfdadf656a591 على codex/r03-foundation بعد مراجعة 61 ملفًا جديدًا/معدلًا وثلاثة محذوفة، وفحص استبعاد الأسرار الفعلية والبيئات والأدوات المحلية. الدليل: https://github.com/Elhussin/osm/actions/runs/42635412157 — job foundation وجميع خطواته success.

شمل Ubuntu/PostgreSQL16 وتثبيت PDM من lock والترحيل ومنح runtime، والمجموعة الكاملة الحالية (49 Django/PostgreSQL و44 سياسة)، وتثبيت Chromium ثم أربع حالات متصفح، وفحوص الخطة والحصر. الإجمالي 97 حالة فريدة؛ نجاح الحالات المتكررة لا يضاف إلى العدد. لا اتصال SMTP حقيقي أو وصيل أو نشر إنتاج، ولا دمج main.

اكتملت بوابة R05 وفق ADR 0006 وR05_CHECKLIST. التالي R06 للعملاء والفحوص والوصفات وتاريخها؛ ما زال pending ولم تنفذ وظائفه ضمن هذه المرحلة.

## T014 | failed
Task: R06
Date: 2026-11-09
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k ClinicalTests

أول تشغيل: 18 حالة، نجحت17 وفشلت حالة عرض الصفر بسبب فصل عشري محلي (0,00 بدل0.00). صحح عرض القياسات بالنقطة، ثم كشفت المراجعة البصرية أن unlocalize يحول None إلى نص؛ عُكس ترتيب default_if_none/unlocalize وأضيف فحص عدم ظهور >None< وفحص الخلية الفارغة في Chromium. لا خطأ في حفظ الصفر/NULL بقاعدة البيانات؛ الفشل كان في العرض. صورة الهاتف الأولى أظهرت skip-link خارج viewport أثناء full-page capture بعد scroll؛ صُفر scroll قبل التقاط الصورة النهائية دون تغيير سلوك الرابط.

## T015 | passed
Task: R06
Date: 2026-11-09
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test

البيئة: Django5.2.19 وPostgreSQL16 المستقل وPython3.12/PDM2.29.7، Pillow12.3.0 من lock مجدد عبر PDM. النتيجة: 67 اختبار Django/PostgreSQL ناجحًا خلال307.060 ثانية (49 سابقة و18 R06). بعد تحسين التنبيه ورسائل التحقق وفحص public وإزالة metadata/ذيل HTML أُعيدت ست حالات متأثرة ونجحت خلال25.985 ثانية؛ لا تضاف الإعادات إلى العدد الفريد. لم نعد اختبارات غير متأثرة محليًا بعد تحسيناتها، وCI سيشغل المجموعة الأخيرة كاملة.

R06: عملاء وحقول اختيارية وتطبيع أرقام/تاريخ/وثيقة فريدة للشركة، scoping قبل العدد والبحث وlookup، مشاركة بيانات العميل دون فحوص الفرع الآخر، منع الكاشير من القياسات والصور، معرفات شركة أخرى وanonymous وmedia العامة، سحب الدور وتعطيل الفرع، Decimal وصفر/فراغ، تحقق القياسات وتاريخ الفحص وقيود DB وrollback، صورة اختيارية أو توثيق صورة فقط، إعادة ترميز وإزالة metadata والذيل HTML ورفض الصور المزوّرة وSVG والحجم والأبعاد الزائدة، headers خصوصية، تصحيح يحتفظ بالقيم والصور واللقطة وتعريف العميل القديم، إبقاء/إزالة/استبدال الصورة للإصدار الجديد، سباق تصحيحين وقبول واحد، ومنع runtime من UPDATE/DELETE على revision/image (SQLSTATE42501). جداول clinical غائبة من public.

نجح test-policy:44 حالة. نجح test-browser:سبع حالات خلال34.790 ثانية بعد آخر تغيير، تشمل ثلاث R06 لإنشاء العميل والفحص مع صورة وعرضها وتصحيحها والرجوع للتاريخ والبحث HTMX، وللهاتف390/768/1440 وحفظ فحص دون صورة ودون JavaScript وتعديل العميل، ولمنع الكاشير من الصورة. فحصت صور سطح المكتب والهاتف الصناعية بصريًا بعد التصحيحات؛ لا overflow عام، وجدول القياسات يحفظ الصفر والفراغ بشكل صحيح. الصور .tools/ui-artifacts مستبعدة؛ لا تصوير لبيانات حقيقية أو رموز حسابات. الإجمالي الفريد118 (67+44+7).

نجح check وmigrations-check وlock --check وفحوص الخطة والحصر وdiff --check. نُفذ migrate-all على optics_rebuild_dev المستقلة ثم configure-runtime/verify-runtime وcollectstatic؛ لا إنشاء عملاء حقيقيين أو شركة افتراضية في التطوير. كل بيانات الاختبار في test_optics_rebuild_dev التي دمرها Django، وصور الاختبار مولدة. لا SQLite أو قاعدة legacy أو OCR أو بيع أو API وصيل/ZATCA ضمن الإثبات. حدود الإدخال برمجية وليست اعتمادًا طبيًا؛ النشر وحد الجسم في proxy والحمل وسعة الصور والنسخ والاستعادة ما زالت R14. R06 تنتظر CI على الكود الجديد قبل الإغلاق.

## T016 | passed
Task: R06
Date: 2026-11-09
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs/42648591494/jobs

دفع commit c4862029e9a6fa2803bbb9aa057fc00bf04bf93c على codex/r03-foundation بعد مراجعة40 ملفًا مجهزًا وفحص عدم وجود صور/بيانات حقيقية أو قيم أسرار البيئة أو أدوات مولدة. الدليل: https://github.com/Elhussin/osm/actions/runs/42648591494 — job foundation وجميع خطواته success.

نجح تثبيت PDM/lock على Ubuntu وPostgreSQL16، check/migrations-check والترحيل والمنح وverify-runtime، والمجموعة الكاملة الحالية67 Django/PostgreSQL و44 سياسة، وتثبيت Chromium ثم سبع حالات متصفح، وفحوص الخطة والحصر. الإجمالي118 حالة فريدة؛ الإعادات المحلية ليست حالات إضافية.

أغلقت R06 وفق ADR 0007 وR06_CHECKLIST، بما فيها صورة فحص اختيارية خاصة وإصدارات وتاريخ ولقطة ثابتة. التالي R07 للمنتجات والمتغيرات والتسعير ومراجعة بيانات الملاءمة. لم يبدأ R07 أو ربط طلب بيع بوصفة ضمن هذا التغيير. لا دمج main أو نشر إنتاج أو نقل بيانات legacy أو اختبار طبي/امتثال أو OCR أو اتصال وصيل/ZATCA.

## T017 | passed
Task: R07
Date: 2026-11-09
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test

البيئة: Python3.12/Django5.2.19/PDM2.29.7 وPostgreSQL16 المستقل، دون تغيير اعتماديات. نجحت89 حالة Django خلال333.160 ثانية، منها22 جديدة لـR07 (16 PostgreSQL وخدمات/HTTP و6 مخططات نقية). سبق أن نجحت الحالات22 وحدها خلال69.073 ثانية. بعد توسيع حالة SKU لتشمل حفظ وتسعير stock/RX/contact على PostgreSQL أعيدت الحالة ونجحت خلال4.834 ثانية. لا تُضاف الإعادات للعدد الفريد.

تغطي الحالات الأنواع السبعة، القيم الصفرية والسالبة صفرًا، الطلاءات وترتيبها، الوحدات وعدم التحويل الضمني، قيود SKU/باركود/مواصفات، الاحتفاظ بالأصفار البادئة، رفض قيم JSON/قوى/محور/دقة غير صالحة، فصلاً بين شركات وغياب catalog من public، search/pagination/count مع علاقات متعددة، تعديل متزامن قديم وثبات هوية المتغير، عدم تجاوز superuser، أولوية العميل/الفرع/العام وحد الكمية، السعر الصفري وDecimal totals، فترتي التاريخ الشاملتين والقناة، رفض التداخل وحجز طلبين متزامنين وقبول واحد، رفض تعادل قواعد أُدرجت مباشرة خارج الخدمة، نطاق العميل والفرع، لقطة سابقة لا تتغير وإيقاف دون حذف، وسحب الدور/تعطيل الفرع والمنتج. اختبر دور DB محدود منع UPDATE/DELETE للهوية والمواصفات ومحتوى قاعدة السعر، والسماح بأعمدة السعر/الحالة المصرح بها.

نجحت44 سياسة. نجحت جميع10 حالات Chromium خلال56.035 ثانية بعد آخر تعديل: ثلاث R07 جديدة لإنشاء منتج/متغير/سعر عميل صفري وإيقافه والبحث بالباركود، وrefresh بلا حفظ مع مدخلات صالحة، ومتغير زوج عدسات على الهاتف دون JavaScript ورفض المكرر وإجمالي19.99×3=59.97، وقارئ دليل بلا إدارة/أسعار عملاء/معاينة فرع. شملت المراجعة عرض390/768/1440 وصور QA الصناعية لسطح المكتب والهاتف بعد ترتيب المواصفات وفق مخططها. أعيدت رحلات R05/R06 كذلك بعد تغيير busy-handler؛ لا صور لبيانات حقيقية. الإجمالي الفريد143 (89+44+10).

أثناء المراجعة عولج إسقاط اسم زر submit عند تعطيله: يُحفظ الأمر مؤقتًا ثم يُنظف عند pageshow/إرسال جديد، فلا يتحول refresh إلى إنشاء قاعدة ولا يبقى أمر قديم بعد الرجوع. اختُبر سلوك refresh في المتصفح مع JavaScript مفعّل، والحفظ بدونه. كذلك ثُبت count distinct وترتيب المواصفات وصفر موحد، ورسائل تعارض عربية دون أسماء قيود داخلية. هذه نتائج مراجعة وتصحيح؛ لم نسجل فشلًا اختباريًا لم يحدث.

نجح check/migrations-check/lock --check وcheck-rebuild/check-discovery/diff --check. نُفذ migrate-all على optics_rebuild_dev ثم configure-runtime/verify-runtime وجمع الأصول. اختبارات البيانات في test_optics_rebuild_dev التي دمرها Django؛ لا SQLite أو legacy أو أسعار حقيقية. صور catalog-*.png الصناعية في .tools مستبعدة. لا مخزون/فاتورة/حجز أو التزام بضريبة أو بيع جملة أو تكامل خارجي. القيود والمفاضلات ومراجعة حقول الملاءمة في ADR 0008 وR07_CHECKLIST. R07 تنتظر CI الحالي قبل الإغلاق.

## T018 | passed
Task: R07
Date: 2026-11-09
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs/42654940007/jobs

دفع commit b2b550f08bae9ee0c482c9651c4fdc916dcb8a09 على codex/r03-foundation بعد مراجعة36 ملفًا وفحص استبعاد الصور والأدوات وقيم أسرار البيئة الفعلية. الدليل: https://github.com/Elhussin/osm/actions/runs/42654940007 — job foundation وجميع خطواته success.

نجح تثبيت lock على Ubuntu/PostgreSQL16 ثم check/migrations-check والترحيل ومنح runtime وverify-runtime، ومجموعة89 حالة Django (تشمل اختبارات المخططات النقية) و44 سياسة، وتثبيت Chromium ثم10 حالات متصفح، وفحوص الخطة والحصر. الإجمالي143 حالة فريدة؛ لا تُضاف الإعادات المحلية إلى العدد.

أغلقت R07 وفق ADR 0008 وR07_CHECKLIST، وأصبح التالي R08 للمخزون والحجز والتحويل والجرد والتزامن. لا حركة مخزون أو طلب بيع أو احتساب ضريبة أو ترحيل مالي ضمن R07. لا دمج main أو نشر إنتاج أو نقل بيانات legacy أو اتصال وصيل/ZATCA.

## T019 | failed
Task: R08
Date: 2026-11-09
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k MatrixStockTests -k MatrixShapeTests

أول تشغيل17 حالة خلال73.602 ثانية: فشل واحد وثلاثة أخطاء. أخطاء عرض المصفوفة من استعمال context باسم template تعارض مع argument دالة page؛ غُير إلى lens_template. اختبار انتهاء المعاينة كان يرقع signing.loads المشتركة فكسر قراءة session وأعاد403 بدل422؛ استبدل بتقديم ساعة التوقيع901 ثانية، وبقيت الجلسة صالحة واختبر انتهاء المعاينة نفسها.

التشغيل التالي18 حالة خلال88.832 ثانية: بقي فشل budget (108 استعلامات بدل أقل من100) وخطأ تقييم queryset بعد انتهاء طلب وإعادة الاتصال إلى public. جُمعت فحوص التفويض في snapshot واحد داخل AccessLock بدل إعادة ORM لكل فعل، دون تخزينها بين الطلبات. أُصلح الاختبار ليقيم choices في tenant_context الصحيح؛ صفحة HTTP كانت قد عرضت الخيارات داخل السياق الصحيح. أعيدت الحالات الثلاث المتأثرة ونجحت خلال86.632 ثانية.

فحص الخطة الأول بعد إضافة الخطوات اعتبر null steps خطوة فارغة وأبلغ Duplicate step ID؛ صُفيت null قبل العدّ. أضيفت حالات رفض للخطوة المكتملة دون دليل أو دون خاصية evidence ولأصل مكتمل له خطوة معلقة، وحالة قبول خطوة بدليل مطابق، ونجح الفحص بعد التصحيح.

نجحت أول ثلاث حالات متصفح خلال26.166 ثانية، لكن المراجعة البصرية كشفت تزاحم رأس الجدول في الهاتف؛ عُدل عرض الأعمدة وlayout وأضيف assert لعرض الرأس قبل إعادة المتصفح الكامل. لا نعد فحص الصورة الأول نجاحًا بصريًا نهائيًا، ولا نعيد تصنيف الفشل على أنه نجاح لمجرد وجود الكود.

## T020 | passed
Task: R08
Date: 2026-11-09
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test

نطاق الإثبات R08-M01 فقط. نجحت107 حالات Django خلال629.844 ثانية، منها18 جديدة للمصفوفة (مخططان نقيان و16 قاعدة/خدمات/HTTP). نجحت الحالتان الموسعتان للعكس المتزامن ومعرفات شركة أخرى بعد ذلك خلال13.889 ثانية؛ لا تضاف الإعادات للعدد. نجحت46 حالة سياسة، منها حالتان جديدتان لstock.receive وstock.reverse ونطاق الفرع.

يشمل الجديد: تجميع العائلة وفصل المادة/الطلاءات/الوحدة، backfill يحفظ SKU والسعر، التحقق من القوى/الكمية/النافذة، متغيرات ناقصة بصلاحية وإذن صريح ولخلايا موجبة فقط، معاينة بلا أثر، توقيع/مدة/فاعل/شركة، تأكيد يعيد التفويض ويرفض قالبًا قديمًا، رفض تكرار مفتاح بمحتوى مختلف، receipt replay بلا زيادة، إضافتان متزامنتان دون ضياع، عكس متزامن مطابق مرة واحدة، rollback بعد فشل الحركة يشمل المتغيرات الجديدة والأرصدة، منع عكس كمية مستخدمة/محجوزة، قيود أرصدة وحركات غير سالبة ومتسقة، snapshot قديم ومستند عكس مستقل، ومنح DB تمنع تعديل/حذف المستندات والحركات وهوية المصفوفة. لا جداول inventory في public ولا رصيد/مستند شركة أو فرع آخر.

نجحت13 حالة Chromium بعد آخر تغيير خلال104.206 ثانية، منها ثلاث للمصفوفة: لصق فعلي من الحافظة بـControl+V، block صالح ثم block سلبي مرفوض دون تغيير جزئي، تنقل بالأسهم، معاينة ثم رجوع يحفظ القيم ثم اعتماد وعرض وفصل عائلات وعكس؛ هاتف390/768/1440 وتمرير داخلي برأس ثابت لا يتزاحم، وحفظ الموجود دون JavaScript؛ ومنع قارئ كتالوج مجرد أو فرع غير مخول. فُحصت صورة lens-matrix-mobile بعد تعديل layout. إجمالي الحالات الفريد166 (107+46+13)، عدا فحوص الخطة الإضافية. جميع الصور والبيانات صناعية تحت .tools المستبعدة.

نجح check/migrations-check/lock --check وفحص الخطة والحصر وdiff --check. أضيف إلى فحص الخطة رفض خطوة مكتملة دون دليل/خاصية evidence ورفض أصل مكتمل بخطوة معلقة، وقبول خطوة بدليل مطابق. الحصر القديم781 لم يتغير. طبقت catalog.0002 وinventory.0001 على optics_rebuild_dev فقط ثم configure-runtime/verify-runtime وجمع6 أصول محلية. كل بيانات الاختبارات في test_optics_rebuild_dev التي دمرها Django؛ لا SQLite أو legacy أو بيانات/Excel حقيقية.

الحدود: query budget ناجح ليس benchmark حمل. رصيد reserved الافتراضي0 ولا توجد عمليات حجز/صرف حتى الآن؛ تعديل reserved/on_hand في الاختبار فقط يحاكي حالة مستقبلية لمنع العكس غير الآمن. التحويل والجرد والدفعات والصلاحية والتسلسلات R08-M02–M04 ما زالت pending. لا تقييم مالي أو فاتورة شراء أو OCR أو واجهات API تكامل. R08-M01 تنتظر CI، وR08 ككل تبقى in_progress.

## T021 | failed
Task: R08
Date: 2026-11-09
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs/42673309187/jobs

المحاولة الأولى للـcommit868263deea0839c0e3844a7f787c5eb16d23e403 انتهت failure دون jobs أو check-runs؛ suite115578501243 أحدث تحققاته0. بدأت في2026-11-09T18:21:24Z وانتهت18:22:14Z. لم تصل إلى تثبيت أو ترحيل أو اختبار، ولا توجد رسالة سبب عبر REST؛ لا نفترض فاتورة/حصة أو عيب كود من هذه النتيجة.

طلبت إعادة تشغيل واحدة عبر POST actions/runs/42673309187/rerun (HTTP201) على الكود نفسه دون تعديل workflow أو إعدادات أو أسرار. بدأت المحاولة الثانية job129351937434 فعليًا ونجحت تهيئة البيئة وفحوص الإعدادات/الترحيلات قبل دخول الاختبارات. نتيجتها النهائية ستسجل كدليل منفصل، لا يستبدل هذا الفشل.

## T022 | passed
Task: R08
Date: 2026-11-09
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs/42673309187/jobs

نطاق الإثبات R08-M01. نجحت المحاولة الثانية للـcommit 868263deea0839c0e3844a7f787c5eb16d23e403: https://github.com/Elhussin/osm/actions/runs/42673309187/attempts/2 — job129351937434 foundation وجميع خطواته success. المحاولة الأولى المسجلة T021 لم تشغّل jobs، وأعيد التشغيل مرة واحدة دون تغيير الكود أو workflow أو الإعدادات. لا يُحذف دليل الفشل السابق.

شمل Ubuntu/PostgreSQL16، تثبيت lock وفحص وترحيل ومنح runtime،107 حالات Django وقاعدة/مخططات و46 سياسة، وتثبيت Chromium ثم13 حالة متصفح، وفحص الخطة الموسع للخطوات والحصر781. الإجمالي166 فريدة؛ الإعادات المحلية ليست حالات إضافية. راجعنا47 ملفًا مجهزًا قبل الدفع دون صور/Excel أو أسرار حقيقية أو ملفات بيئة/أدوات.

اكتملت R08-M01 للمصفوفة والإضافة والعكس فقط؛ R08 تبقى in_progress وخطوات M02–M04 pending. التالي R08-M02 للحجز والصرف والتحرير والإلغاء. لا حجز أو جرد أو تحويل أو دفعات/صلاحية أو تسلسلات منفذ من هذه الأدلة، ولا تقييم مالي أو شراء أو تكامل خارجي أو نشر إنتاج أو دمج main.

## T023 | failed
Task: R08
Date: 2026-11-09
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k ReservationTests

التشغيل الأول لـ11 اختبار حجز على PostgreSQL انتهى بفشل assertion واحد وخطأ إعداد واحد خلال54.165 ثانية: التاريخ احتوى5 أحداث صحيحة بينما توقع الاختبار6، والدور التجريبي لم يُمنح قراءة public.directory_company اللازمة لحل الشركة قبل الوصول إلى جداول الحجز. صحح العدّ ومنح الاختبار USAGE public وSELECT دليل الشركات فقط، دون توسيع runtime الفعلي أو تجاوز التفويض. نجحت الإعادة11/11 خلال41.265 ثانية مع صرف وعكس فعليين تحت SET LOCAL ROLE المحدود؛ إغلاق المرحلة ينتظر مجموعة الاختبارات الكاملة والمتصفح وCI.

إنشاء الترحيل الأول نجح لكن فحص تاريخ DB حُجب داخل sandbox (Permission denied إلى127.0.0.1:55432)، ولم يحتسب دليل DB. تشغيل migrations-check المصرح على PostgreSQL نجح لاحقًا: No changes detected. لا SQLite أو قاعدة legacy.

بعد نجاح المجموعة الشاملة119/119 خلال428.641 ثانية، أضيف بحث قائمة الأصناف المحدود واختبار مستقل له. إعادة13 اختبارًا انتهت بخطأ إعداد واحد خلال70.578 ثانية: بيانات الاختبار حاولت إضافة101 صف قوى في مستند واحد، فتصدت لها حدود M01 الصحيحة (41 صفًا). صححت العينة إلى34 صفًا ×3 أعمدة،102 خلية ضمن الحدود؛ لا تخفيف لقواعد المصفوفة. بقيت12 حالة أخرى ناجحة، ولا يعد اختبار البحث ناجحًا قبل إعادة تشغيله.

## T024 | passed
Task: R08
Date: 2026-11-09
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test

نطاق الإثبات R08-M02 محليًا. نجحت119 حالة Django/PostgreSQL خلال428.641 ثانية، ثم أضيف البحث المحدود وأعيدت13 حالة حجز:12 ناجحة وخطأ عينة البحث المسجل T023. بعد تصحيح العينة وحدها نجح الأمر `pwsh -NoProfile -File rebuild/pdm.ps1 run test -k choice_search_is_bounded` خلال5.547 ثانية (1/1)، دون تغيير قواعد الخدمة. بذلك تغطى120 حالة Django فريدة؛ لا نحتسب الإعادات حالات جديدة ولا نخفي نتيجة13 السابقة. المجموعة الكاملة120 ستنفذ على CI قبل الإغلاق.

نجح `pwsh -NoProfile -File rebuild/pdm.ps1 run test-policy`:47/47. نجح `pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser` مع PLAYWRIGHT_BROWSERS_PATH الموجه إلى rebuild/.tools/browsers:15/15 Chromium خلال92.615 ثانية؛ تشمل صرف/تحرير بأزرار مسماة وJavaScript، متاح المصفوفة بعد الحجز، وإلغاء/عكس على هاتف390 دون JavaScript، ورفض موظف الفرع الآخر. راجعت صورتي reservation-desktop.png وreservation-mobile-nojs.png بصريًا؛ محفوظتان محليًا في .tools المستبعدة. الإجمالي182 حالة فريدة مغطاة محليًا، وليس benchmark حمل أو اعتماد إنتاج.

نجحت check وmigrations-check وlock --check، وmigrate-all طبق inventory.0002 على optics_rebuild_dev فقط، ثم configure-runtime وverify-runtime. أثبت اختبار SET LOCAL ROLE منع UPDATE/DELETE للأحداث وهوية الحجز، مع صرف وعكس ناجحين بنفس الدور المحدود. بيانات الاختبار الصناعية في test_optics_rebuild_dev المستقلة ودمرتها Django؛ لا SQLite أو legacy أو بيانات عملاء حقيقية.

نجح فحص الخطة والحصر781 وdiff --check. راجعت26 ملفًا مجهزًا دون ملفات بيئة/صور/أدوات/وثائق وصيل خام أو مطابقة أسرار البيئة المحلية. لا حذف ملفات أو ترحيلات قديمة. تحدد ADR 0010 معنى التحرير والإلغاء والعكس؛ لا انتهاء تلقائي أو طلب بيع/قيد مالي أو دفعات/تسلسلات. R08-M02 تبقى in_progress حتى CI؛ التالي بعدها M03 للتحويل والجرد وM04 للتتبع، وليس R09.

## T025 | blocked
Task: R08
Date: 2026-11-09
Command: git push origin codex/r03-foundation

لم ينفذ الأمر: رفضت المراجعة الآلية الأمر المركب الذي شمل commit/push قبل بدء العملية، لأن التصريح السابق المسجل في README لم يعتبر إذنًا صريحًا حديثًا في رسائل المستخدم الموثوقة، وفق قيد AGENTS على الدفع. لم يحدث push أو تشغيل CI لهذا التغيير، ولا إعادة محاولة ملتفة على الرفض. طلب تأكيد المستخدم للوجهة Elhussin/osm والفرع codex/r03-foundation؛ يبقى التحقق المحلي T024 صالحًا وتبقى M02 in_progress حتى الإذن والدفع ونجاح CI. الحفظ المحلي منفصل عن إرسال الكود إلى GitHub.

تحديث بعد رد المستخدم الصريح «نعم، ادفع إلى هذا المستودع والفرع»: نجح push للـcommit667a0bdd6a4b9afbd2f6c2cb5792ad4f96bbc900 إلى Elhussin/osm على codex/r03-foundation. زال مانع الإذن، وبدأ التشغيل42681586976؛ نتيجته تسجل منفصلة بعد اكتمالها. لا دمج أو نشر.

## T026 | passed
Task: R08
Date: 2026-11-09
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs/42681586976/jobs

نجح التشغيل https://github.com/Elhussin/osm/actions/runs/42681586976 للـcommit667a0bdd6a4b9afbd2f6c2cb5792ad4f96bbc900، وجميع مراحل job129377247505 success. تحقق run مستقلًا: completed/success والـhead_sha مطابق. قراءة السجل الأولى تعثرت HTTP401 عند تحويل رابط التخزين؛ نجحت القراءة مع حذف Authorization من الطلب المحول، دون طباعة مفاتيح أو روابط تخزين موقعة أو السجل الكامل. ملخصه الفعلي:120 اختبار Django/PostgreSQL في189.245 ثانية،47 سياسة في0.004 ثانية،15 Chromium في37.689 ثانية؛182 حالة فريدة.

شمل CI تثبيت lock وفحوص الإعدادات والترحيلات، migrate-shared ومنح runtime والتحقق منه، ثم الاختبارات والمتصفح وفحص الخطة والحصر781. لا إعادة تشغيل للتحايل على فشل اختبار، ولا SQLite أو أسرار/صور/وثائق وصيل خام ضمن التغيير. الإذن الصريح حسم مانع T025 مع الاحتفاظ بسجله التاريخي.

أغلقت R08-M02 فقط بدليلي T024/T026، وبقيت R08 in_progress؛ next_step هو R08-M03 للتحويل والجرد ثم M04 للدفعات والصلاحية والتسلسلات. نجح `pwsh -NoProfile -File scripts/check-rebuild.ps1` و`pwsh -NoProfile -File scripts/check-discovery.ps1` و`git diff --check` بعد تحديث الإغلاق التوثيقي. لا محاسبة أو بيع مالي أو ربط إنتاج خارجي أو دمج main أو نشر؛ لا تعاد الاختبارات الوظيفية لتغييرات الوثائق وحدها.

## T027 | failed
Task: R08
Date: 2026-11-09
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser -k transfer_count -k mobile_nojs_zero_count

نجحت14 حالة خدمة/قاعدة للتحويل والجرد أولًا خلال62.274 ثانية، ثم فشل اختبارا Chromium الجديدان خلال34.104 ثانية عند العثور على حقل الكمية: StyledForm ضبط aria-label قبل تغيير label بحسب التحويل/الجرد، فبقي الاسم المتاح لقارئ الشاشة «الكمية». صحح widget aria-label بالتوازي مع label، وحد min للتحويل في widget وvalidator؛ لا تغيير لقواعد الترحيل المخزني بسبب فشل الواجهة.

كشفت المراجعة أيضًا أن روابط الحجز القديمة والتحويل الجديدة أدرجت بترميز Windows داخل قالب UTF-8 بسبب أداة تحرير Python اعتمدت الترميز الافتراضي. أصلح المقطع بكتابة UTF-8 صريحة دون تغيير بقية القالب، وأضيف تحقق للترميز وروابط عربية في المتصفح. أدوات الإصلاح المحلية في .tools مستبعدة. تشغيل migrations-check غير المصعد أظهر تحذير رفض اتصال sandbox رغم No changes detected؛ لا يحتسب دليل تاريخ DB، ويعاد بالاتصال المصرح قبل الإغلاق.

الإعادة الثانية لاختباري المتصفح: نجح الهاتف وفشل سطح المكتب خلال14.610 ثانية بعد اعتماد التحويل؛ اسم الجدول كان على حاوية التمرير دون عنصر table، فلم يجد locator الجدول باسمه. أضيفت أسماء مباشرة للجداول لتحسين الوصول وتثبيت الاختبار؛ لا تغيير لكميات أو مستندات التحويل. تسجل النتيجة الكاملة لاحقًا بعد إعادة المتصفح.

## T028 | passed
Task: R08
Date: 2026-11-10
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test

نطاق الإثبات R08-M03 محليًا. نجحت134 حالة Django/PostgreSQL خلال1063.133 ثانية في تشغيل بدأ2026-11-09 وانتهى2026-11-10 بتوقيت الرياض. شملت النقل والجرد والتنافس والعكس والمنح وترحيل تاريخ فعلي. بعد بدء المجموعة أضيف اختبار سقف استعلامات القائمة وقُوّي اختبار مصدر الحركة؛ نجح الأمر `pwsh -NoProfile -File rebuild/pdm.ps1 run test -k operation_list_is_paginated -k database_constraints_and_runtime_immutability_allow_real_transfer_and_count` 2/2 خلال8.620 ثانية. إحداهما جديدة والأخرى إعادة؛ الإجمالي135 حالة Django فريدة، وستنفذ كاملة على CI قبل الإغلاق. يعرض اختبار القائمة20 من21 رصيدًا بأقل من100 استعلام؛ ليس benchmark حمل إنتاج.

نجح `pwsh -NoProfile -File rebuild/pdm.ps1 run test-policy`:48/48. نجح `pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser` مع PLAYWRIGHT_BROWSERS_PATH=مسار rebuild/.tools/browsers:17/17 Chromium خلال88.808 ثانية. تشمل تحويلًا وعكسه وجردًا وعكسه على سطح المكتب، وجرد0 على هاتف390 دون JavaScript، ورفض فرع آخر، وروابط عربية فعلية من قائمة المخزون. راجعت بصريًا stock-count-desktop.png وstock-count-mobile-nojs.png؛ صور صناعية في .tools المستبعدة. الإجمالي200 حالة فريدة مغطاة محليًا؛ لا نحتسب الإعادات حالات إضافية أو نمحو فشل T027.

نجحت check وlock --check وmigrations-check باتصال PostgreSQL مصرح. طبق migrate-all inventory.0003 على optics_rebuild_dev فقط، ثم configure-runtime وverify-runtime. اختبار downgrade/forward بين inventory.0002 و0003 حافظ على هوية وكميات ولقطات حركات receipt وissue واشتق branch؛ لم يعدل ترحيل سابق أو قاعدة legacy. اختبار SET LOCAL ROLE منع UPDATE/DELETE على StockOperation والحركات، مع نقل وعكس وجرد فعليين بالدور المحدود. كل بيانات الاختبار صناعية في test_optics_rebuild_dev المستقلة التي دمرتها Django؛ لا SQLite.

نجح فحص الخطة والحصر781 وdiff --check، وفحص UTF-8 وغياب ملفات البيئة/الأدوات/الصور/الوثائق الخام ومطابقة أسرار البيئة المحلية في30 ملفًا مجهزًا. لا ملفات محذوفة. يبقى M03 in_progress حتى CI، وR08 ككل in_progress؛ التالي بعدها M04 للتتبع وليس R09. حدود ADR 0011: نقل فوري لصنف واحد، وجرد لرصيد قائم، لا شحن/استلام مؤجل أو اعتماد ثنائي أو تجميد جرد كامل أو تقييم/ترحيل مالي أو مزود خارجي أو نشر.

## T029 | passed
Task: R08
Date: 2026-11-10
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs/42700119188/jobs

نجح التشغيل https://github.com/Elhussin/osm/actions/runs/42700119188 للـcommitaf75ad92c8ff5f3abe1d65e5d33d4cf71f37fd5e، وجميع مراحل job129442291901 success. تحقق run مستقلًا: completed/success والـhead_sha مطابق. استخرجت الملخص العددي فقط من السجل دون مفاتيح أو روابط تخزين موقعة أو السجل الكامل:135 اختبار Django/PostgreSQL خلال403.942 ثانية،48 سياسة خلال0.009 ثانية،17 Chromium خلال65.355 ثانية؛200 حالة فريدة كاملة على CI.

شمل تثبيت lock وفحوص الإعدادات والترحيلات، migrate-shared ومنح runtime والتحقق منه، والاختبارات والمتصفح وفحص الخطة والحصر781. لا إعادة تشغيل CI أو تخفيف اختبار لتجاوز فشل؛ إخفاقات الواجهة المحلية محفوظة في T027، وتصحيحها مختبر في T028 وعلى CI. لا SQLite أو بيانات حقيقية أو ملفات بيئة/صور/أدوات/وثائق وصيل خام في التغيير.

أغلقت R08-M03 فقط بدليلي T028/T029؛ بقيت R08 in_progress والتالي R08-M04 للأصناف المخزنية المتبقية والدفعات/الصلاحية والتسلسلات، وفق بوابة النطاق المضافة إلى R08_CHECKLIST. لا محاسبة أو تقييم مالي أو شحن/استلام مؤجل أو دمج main أو نشر. نجحت `pwsh -NoProfile -File scripts/check-rebuild.ps1` و`pwsh -NoProfile -File scripts/check-discovery.ps1` و`git diff --check` أيضًا لتحديث الإغلاق التوثيقي؛ لا إعادة للاختبارات الوظيفية لتغييرات الوثائق وحدها.

## T030 | passed
Task: R08
Date: 2026-11-10
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k Label

نطاق الإثبات المحلي R08-M05 الجديدة المستقلة عن التتبع، وفق طلب المستخدم ومعايير ADR 0012. نجحت8 حالات PostgreSQL/صورة خلال26.337 ثانية: SVG بلا DTD خارجي أو نص غير موثوق، حد العدد/القالب والهوية الملتبسة، تفضيل barcode ثم SKU، وصلاحيات الشركة وسحب الدور/CSRF وعدم أثر على الرصيد، وملصقات الإطارات/الملحقات/اللاصقة/الأجهزة مع استبعاد الخدمة وRX. التشغيل الأول7/7 خلال20.923 ثانية ثم أضيف اختبار الأنواع الذي نجح1/1 خلال7.437 ثانية قبل إعادة8 النهائية؛ الإعادات ليست حالات إضافية.

نجح `pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser` 19/19 Chromium خلال88.274 ثانية مع PLAYWRIGHT_BROWSERS_PATH الموجه إلى rebuild/.tools/browsers. فك zxing-cpp صورة Code128 الفعلية وصنفها وطابق LENS-0، وفحص النداء الصريح للطباعة وprint media وإخفاء الأدوات وقياس90×43 و270×43mm و13 نسخة على صفحتين عادية و5 على صفحتين عريضة، وهاتف390 دون JavaScript.

راجعت صور barcode-labels-print/wide-print/mobile-nojs بصريًا، ثم قدمت SPH/CYL ومواصفات التمييز إلى أول سطر الملصق حتى تظهر في العرض الصغير. بعد هذا التعديل نجحت8 حالات القاعدة المذكورة و`pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser -k barcode_labels` 2/2 خلال7.958 ثانية، مع فك الرمز وقياسات القالبين. الصور صناعية في .tools المستبعدة. لا فشل مخفي أو قارئ من المولد نفسه؛ لا اختبار جهاز فعلي أو spool ورقي أو GS1.

نجحت check وmigrations-check وlock --check؛ لا ترحيل DB أو تغيير أدوار. أضيف python-barcode0.16.1 أساسيًا وzxing-cpp3.1.1 في مجموعة browser فقط عبر PDM، ولم تتغير بقية نسخ lock. نجح فحص الخطة والحصر781 وdiff --check. لا حذف أو قراءة قاعدة legacy أو بيانات حقيقية أو نسخ أسرار أو assets قديمة. نتائج اختبارات R08 السابقة T028/T029 محفوظة؛ لا ندعي إعادة135 اختبار قاعدة و48 سياسة محليًا. بعد حماية الهوية الإضافية أدناه، المجموعة الكاملة المرتقبة على CI هي144 Django و48 سياسة و19 متصفحًا،211 حالة؛ M05 تبقى in_progress حتى الدليل النهائي، وM04 pending والتالية بعد الملصقات.

أُخفي زر الطباعة دون JavaScript مع بقاء أمر المتصفح والتعليمات، ونجحت إعادة اختباري الملصقات2/2 خلال8.794 ثانية. أضيف أيضًا منع تعارض جديد عابر SKU/barcode تحت AccessLock إلى إنشاء الكتالوج والمصفوفة، مع اختبار مستقل للتعارضين وrollback المصفوفة؛ عينات التعارض التاريخي تُدرج بدور مالك DB للاختبار فقط. لم تتغير هوية محفوظة أو منح runtime. نتيجة التشغيل النهائي للحماية وسقف استعلامات المصفوفة تسجل أدناه.

نجح التشغيل النهائي `pwsh -NoProfile -File rebuild/pdm.ps1 run test -k Label -k bulk_matrix_creates_twelve`:10/10 خلال33.035 ثانية؛9 حالات للملصقات والهوية وحالة المصفوفة السابقة لسقف الاستعلامات. تأكدت حماية الإنشاء الجديد ورفض التعارض القديم وبقاء إدخال12 خلية تحت100 استعلام. لا إعادة واسعة لاختبارات سابقة بعد هذا التحقق؛ CI سيعيد المجموعة الكاملة قبل اعتماد M05.

## T031 | failed
Task: R08
Date: 2026-11-10
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs/42705570409/jobs

التشغيل42705570409 للـcommite9d49f26f035435ebe333af0a6673b26801f4345 انتهى failure في job129461332414. نجح تثبيت lock وفحص الإعدادات/الترحيلات والمنح، و144 Django/PostgreSQL خلال392.743 ثانية و48 سياسة خلال0.008 ثانية. شغّل Chromium19 حالة خلال65.802 ثانية، وفشل اثنتان: قياس الملصق العريض أعاد201.015625px بدل1020.4724px، وفحص viewport الهاتف أظهر overflow. تخطى فحص الخطة والحصر بسبب فشل مرحلة المتصفح؛ لا يسجل التشغيل ناجحًا من نتيجة القاعدة وحدها.

أضيف انتظار اكتمال load ووجود ورقتي CSS عبر link.sheet والخطوط قبل قياسات الطباعة/الهاتف في الاختبار. ناتج فك الرمز وقياس القالب العادي نجحا قبل الفشل؛ الاشتباه سباق تحميل التنسيق، ويحتاج إثبات CI بعد التصحيح. لم تزد مهلة عشوائية أو تتسع سماحية المقاس أو تحذف assertions. محاولة قراءة CI الأولى لم تنفذ لانتهاء مهلة المراجعة الآلية؛ نجحت إعادة قراءة واحدة، وليس ذلك فشل اختبار إضافيًا أو إعادة تشغيل CI.

## T032 | blocked
Task: R08
Date: 2026-11-10
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser -k barcode_labels

محاولة إعادة اختباري الملصقات بعد إضافة انتظار CSS لم تصل إلى تشغيل الحالات: توقفت عند إنشاء قاعدة الاختبار، وأظهر Django تعذر الاتصال بقاعدة postgres. فحص `docker ps --filter name=optics-rebuild-db-1` و`pg_isready` أكد غياب pipe محرك Docker Desktop Linux. بدأ Desktop من مساره المعروف دون تغيير إعدادات/حذف بيانات، لكن المحرك لم يعد عند إعادة الفحص. أوقفت الاختبار وطلب حالة Desktop العالق بـCtrl+C؛ لا نتيجة اختبار ناجحة من هذه المحاولة ولا SQLite بديلًا.

الاختبارات المحلية السابقة T030 كانت قبل إضافة انتظار التنسيق، و144/48 اختبارات قاعدة/سياسة نجحت في T031 لكن المتصفح فشل. سيختبر CI التعديل الجديد على PostgreSQL/Chromium مستقلين؛ يبقى M05 in_progress حتى النتيجة. لم تستخدم قاعدة legacy أو بيانات حقيقية أو تعاد تهيئة Docker/volumes لإزالة المانع.

## T033 | passed
Task: R08
Date: 2026-11-10
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs/42750090649/jobs

نجح التشغيل https://github.com/Elhussin/osm/actions/runs/42750090649 للـcommit5881ae72eecbcb97442eda5efb9d65452724a287، وجميع مراحل job129611402391 success. تحقق run مستقلًا completed/success مع head_sha مطابق، واستخرج ملخص السجل فقط دون مفاتيح أو رابط تخزين موقع أو سجل كامل:144 Django/PostgreSQL خلال411.643 ثانية،48 سياسة خلال0.007 ثانية،19 Chromium خلال69.233 ثانية؛211 حالة فريدة كاملة.

نجحت اختبارات الملصقات بالمقاسات نفسها وسماحية0.3px وفك مستقل للرمز، مع انتظار load وورقتي CSS والخطوط. لم يحذف assertion أو تضف مهلة عشوائية لتجاوز الفشل. اجتاز CI تثبيت lock وفحوص الإعدادات والترحيلات والمنح والاختبارات والمتصفح والخطة والحصر781؛ لا SQLite أو اختبار طابعة حقيقية أو GS1. حفظ فشل T031 وتعذر الإعادة المحلية T032؛ لم تنفذ حالات إعادة التحقق المحلية عند تصحيح مزامنة الاختبار بسبب غياب المحرك، والإثبات النهائي لهذا التصحيح من CI مستقل.

أغلقت R08-M05 فقط بدليلي T030/T033. بقيت R08 in_progress وM04 pending، والتالية للأصناف المخزنية المتبقية والدفعات/الصلاحية والتسلسلات. يجب إعادة فحص محرك Docker المحلي قبل اختبارات M04. لا دمج main أو نشر أو حذف legacy أو تغيير هوية محفوظة أو أرصدة بسبب الطباعة. نجحت `pwsh -NoProfile -File scripts/check-rebuild.ps1` و`pwsh -NoProfile -File scripts/check-discovery.ps1` و`git diff --check` لتحديث الإغلاق التوثيقي؛ لا تعاد الاختبارات الوظيفية لتغييرات الوثائق وحدها.

## T034 | failed
Task: R08
Date: 2026-11-10
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k TrackingTests

فحص Docker الأول داخل sandbox رفض pipe، ثم الفحص المصرح أظهر المحرك متاحًا والحاوية optics-rebuild-db-1 متوقفة. شغلت الحاوية القائمة فقط، دون حذف أو إنشاء volumes أو قواعد legacy. نفذت15 حالة PostgreSQL للتتبع خلال75.641 ثانية:14 ناجحة وخطأ واحد، إذ طلب اختبار موضع من فرع آخر بلا رصيد للصنف فأرجعت الخدمة StockBalance.DoesNotExist بدل ValidationError. صححت مسار غياب الرصيد إلى تحقق واضح دون إنشاء رصيد أو تخفيف إذن.

نجحت الإعادة15/15 خلال156.296 ثانية، مع مطابقة الإجمالي/الحركات/الحجوزات وتفصيل التتبع. تغطي الأصناف غير المتتبعة والدفعات والصلاحية والتسلسل والعكس والتزامن والمنح والترحيل. الأدلة الكاملة والمتصفح وCI لازمة قبل الإغلاق؛ لا يستبدل هذا السجل فشل المحاولة الأولى.

## T035 | passed
Task: R08
Date: 2026-11-10
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser

نجحت مجموعة Chromium كاملة21/21 خلال154.744 ثانية مع PLAYWRIGHT_BROWSERS_PATH الموجه إلى rebuild/.tools/browsers، على PostgreSQL مستقل. تشمل الحالتين الجديدتين الدخول من قائمة المخزون، واستلام دفعة وحجزها وصرفها وإلغاء المتبقي ونقلها وجردها وعكسهما، والهاتف390 دون JavaScript للإطار والدفعة المنتهية والجهاز ذي التسلسل الطويل وتاريخ الفرع بعد انتقاله. راجعت صورتَي tracking-lot-desktop.png وtracking-serial-mobile-nojs.png الصناعيتين؛ لا تجاوز عرض الهاتف، والجدول داخل منطقة تمرير. الملفات محلية مستبعدة ولا بيانات حقيقية.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k migration_backfills_receipt -k backfill_preserves_existing -k bulk_matrix_creates_twelve -k replays_and_changed_payloads -k replays_changed_payloads -k reversal_rejects_used -k runtime_cannot_change_or_delete_posted -k signed_preview_confirm_edit_and_repeat -k database_balance_and_movement_constraints

نجحت9/9 اختبارات انحدار موجهة خلال115.392 ثانية، تشمل استعادة أحدث migration بعد اختبار التاريخ، ومفاتيح طلبات M01–M03 القديمة والقيود والمنح وميزانية استعلامات المصفوفة. لا تعد إعادة هذه الحالات إضافة إلى العدد الفريد. نجح check وmigrations-check وlock --check؛ وشغلت migrate-all وconfigure-runtime وverify-runtime على قاعدة إعادة البناء التطويرية المستقلة بنجاح. لا مساس بقاعدة legacy أو إعادة تهيئة volumes. نجح فحص الخطة والحصر781 وgit diff --check. M04 تبقى قيد التنفيذ حتى الدليل النهائي على CI؛ لا تدعي هذه النتيجة تشغيل المجموعة الوظيفية كاملة محليًا.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k TrackingTests

نجحت المجموعة النهائية15/15 خلال130.838 ثانية بعد تقوية فحص سحب الصلاحية على replay ناجح للموظف، وقيود وحدانية الدفعة/الفرع والمنح. تشمل اختبار انتقال تسلسل واحد وسلسلة عكسه دون استبداله بوحدة أخرى، وتنافس آخر وحدة/تسلسل ومفتاح مطابق. تحفظ T034 المحاولة الأولى الفاشلة وتصحيحها. لم يعتمد نتيجة إعادة موجهة فقد مخرجها؛ هذه إعادة المجموعة النهائية ذات النتيجة المحفوظة محليًا. الإجمالي المحلي لهذه الدفعة45 حالة فريدة موجهة:15 تتبع و9 انحدار و21 متصفح؛ المجموعة الكاملة تنتظر CI.

## T036 | passed
Task: R08
Date: 2026-11-10
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs?branch=codex%2Fr03-foundation&per_page=5

نجح التشغيل https://github.com/Elhussin/osm/actions/runs/42767528416 للـcommit1133eb8a608ef1f2b6d26aecf1f9215c5d1d48a2؛ تحقق completed/success وhead_sha مطابق. لا دمج main أو نشر إنتاج. استخرجت ملخص الاختبارات فقط من سجل job129667411137 عبر GET actions/jobs/129667411137/logs مع إزالة Authorization عند redirect، دون طباعة مفاتيح أو روابط تخزين موقعة أو سجل البيئة:159 Django/PostgreSQL خلال585.354 ثانية،48 سياسة خلال0.008 ثانية،21 Chromium خلال91.254 ثانية؛ الإجمالي228 حالة فريدة كاملة.

نجح CI بتثبيت lock وفحوص الإعدادات والترحيلات والمنح والاختبارات والمتصفح والخطة والحصر. T035 يوثق التحقق المحلي الموجه، وT034 يحتفظ بالفشل الأول وتصحيحه. لا SQLite أو بيانات حقيقية أو اختبار طابعة فعلية أو تقييم محاسبي ضمن النتيجة. اكتملت معايير M04 في R08_CHECKLIST وADR 0013؛ أغلقت R08 بجميع M01–M05 بعد الأدلة. المهمة التالية R09 لنواة المحاسبة؛ تبقى قرارات الصندوق/الأجهزة وقواعد المال النهائية مفتوحة في OPEN_QUESTIONS، وفجوات وصيل R13 في REVIEW. عائق Docker المحلي السابق زال دون حذف بيانات.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1

أعيد فحص الخطة والحصر وgit diff --check عند إغلاق التوثيق. تغييرات الإغلاق توثيقية فقط؛ لا تعاد الاختبارات الوظيفية بلا تعديل كود.

## T037 | blocked
Task: R09
Date: 2026-11-10
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run manage-migration makemigrations finance

وُلد finance.0001 بنجاح، لكن فحص اتساق سجل الترحيلات أظهر Permission denied على اتصال PostgreSQL127.0.0.1:55432 من sandbox. توليد الملف ليس دليل نجاح الترحيل أو عزل DB؛ يعاد الفحص والاختبار باتصال مصرح على قاعدة إعادة البناء فقط. لا SQLite أو قاعدة legacy بديلًا. توثيق المصادر ZATCA راجع رسميًا؛ تعذر جلب XML PDF عبر الويب مرتين وذُكر كفجوة Z01 دون ادعاء قراءته.

## T038 | failed
Task: R09
Date: 2026-11-10
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k Fiscal

نفذت8 حالات على PostgreSQL خلال86.012 ثانية وانتهت errors=7؛ إجراءات الحالات مرّت لكن tearDown المستعار من WorkspaceTests استخدم super() مع صنف مختلف، فأفشل نتيجة المجموعة. لا تسجل نجاحًا. استبدل tearDown بدالة محلية تعيد الاتصال إلى public وتستدعي super الخاص بصنف الاختبار الصحيح، وصحح النظير في اختبار المتصفح قبل تشغيله. لم تتغير assertions أو صلاحيات خدمة الملف. الإعادة واجبة لتوثيق نجاح كامل.

## T039 | passed
Task: R09
Date: 2026-11-10
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k Fiscal

نجحت8/8 حالات خلال94.501 ثانية على PostgreSQL مستقل بعد تصحيح tearDown؛ تحفظ T038 النتيجة الفاشلة السابقة. تشمل النسخ واللقطات وعدم تفعيل الإرسال مع اكتمال الملف، والتسجيل والبنية ورفض حقول اتصال حرة، والتكرار وإعادة التفويض بعد سحب الدور حتى مع superuser، وتنافس المفتاح/الإصدار وrollback والعزل وغياب جدول finance من public. اختبرت قيود DB بتغيير واحد لكل حالة مع إصدار ومفتاح جديدين كي لا تخفي الوحدانية سبب الرفض، ودور PostgreSQL مقيد ينشئ نسخة ثم يمنع UPDATE/DELETE.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser -k FiscalBrowserTests

نجحت2/2 Chromium خلال22.149 ثانية مع PLAYWRIGHT_BROWSERS_PATH إلى .tools/browsers. سطح المكتب: دخول من القائمة وإكمال ملف مسجل مع بقاء حالة غير مفعل. الهاتف390 دون JavaScript: حفظ أولي وتصحيح بإصدار جديد وبقاء الأصل ومنع وصول الكاشير. لا overflow للجسم. راجعت صورتَي fiscal-setup-desktop.png وfiscal-setup-mobile-nojs.png الصناعيتين المستبعدتين؛ لا بيانات منشأة حقيقية.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrate-all
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run configure-runtime
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run verify-runtime

فحوص lock والإعداد والترحيلات ناجحة، وترحيل finance.0001 طبق على قاعدة إعادة البناء التطويرية القائمة دون legacy أو حذف volume؛ حدثت المنح وفحص runtime. هذا يستكمل فحص الاتساق المتعذر في T037. أضيف finance_tests إلى أمر test العام، دون اعتماديات جديدة. لا اختبار XML أو SDK أو sandbox/simulation/إنتاج أو حساب VAT/زكاة أو إصدار فاتورة؛ هذه أدلة إعداد محلي فقط. M01 تبقى in_progress إلى نتيجة CI الكاملة، وM02–M04 معلقة.

## T040 | passed
Task: R09
Date: 2026-11-10
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs?branch=codex%2Fr03-foundation&per_page=5
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs/42805028665/jobs
Command: GET https://api.github.com/repos/Elhussin/osm/actions/jobs/129791848002/logs

نجح التشغيل https://github.com/Elhussin/osm/actions/runs/42805028665 للـcommit806b8147b69b30d063ced26168d3ebb1e526c2cb؛ تحقق completed/success وSHA مطابق، وجميع مراحل job129791848002 ناجحة. استخرجت أعداد الاختبارات ومدتها فقط من السجل مع إزالة Authorization عند redirect، دون إخراج مفاتيح أو روابط تخزين موقعة أو سجل البيئة:167 Django/PostgreSQL خلال653.740 ثانية،48 سياسة خلال0.005 ثانية،23 Chromium خلال100.254 ثانية؛238 حالة فريدة كاملة.

اجتاز CI تثبيت lock وفحوص الإعدادات والترحيلات والمنح والمجموعة الكاملة والخطة والحصر. أغلقت R09-M01 فقط بعد T039/T040؛ لا إغلاق R09، والتالي R09-M02 للحسابات والفترات. يحفظ T037 تعذر فحص السجل الأول وT038 فشل tearDown، ولا يطمسهما نجاح الإعادة. لا اختبار XML أو توقيع أو SDK أو sandbox/simulation أو إنتاج أو صحة تسجيل منشأة؛ المتبقي Z01–Z06 في zatca/REVIEW. اكتمال الملف أو238 حالة لا يثبت امتثال ZATCA. لم تفعّل فواتير أو اتصال هيئة أو تدمج main أو تنشر إنتاجًا.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1

فحص الخطة والحصر وgit diff --check أعيد عند إغلاق التوثيق. تحديثات الإغلاق توثيقية فقط ولا تغير الكود الذي اختبره CI.

## T041 | blocked
Task: R09
Date: 2026-11-10
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run manage-migration makemigrations finance

تولد finance.0002 إضافيًا، لكن فحص تاريخ الترحيلات داخل sandbox تعذر بسبب Permission denied لاتصال PostgreSQL127.0.0.1:55432. لا يعتبر توليد الملف نجاح ترحيل؛ التحقق يعاد باتصال مصرح على قاعدة إعادة البناء المستقلة. لا حذف/إعادة كتابة ترحيلات أو SQLite أو legacy.

## T042 | passed
Task: R09
Date: 2026-11-10
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k AccountingSetupTests

نجحت12/12 حالة PostgreSQL خلال209.642 ثانية: الشجرة والتصنيف والطبيعة المقابلة والعمق والحالات والإصدارات، والفترات الشاملة والتجاور والتداخل حتى بعد الإغلاق، وإعادة الفتح، والتكرار والتنافس وrollback والعزل وCSRF والمنح وترحيل تاريخ الملف الضريبي. قيد EXCLUDE USING gist فعلي على daterange مع &&؛ لا SQLite أو extension إضافي في migration.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k period_close_reopen_version_and_history -k replays_and_revoked_accountant_and_admin_flags -k http_scopes_choices_permissions_forged_identity_and_csrf -k postgres_constraints_and_runtime_immutable_identity

بعد تقوية assertions نجحت4/4 خلال85.999 ثانية: replay إغلاق ناجح وإعادة تفويض بعد سحب دور المحاسب، ومنع معرف شركة أخرى وغياب الجداول من public، وإنشاء فترة جديدة بدور PostgreSQL المقيد. لا تضاف الحالات المعادة للعدد الفريد.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k http_scopes_choices_permissions_forged_identity_and_csrf
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser -k AccountingSetupBrowserTests

اختيار الأب النهائي بالرمز وlookup فريد محدود داخل الشركة؛ نجحت إعادة HTTP1/1 خلال20.420 ثانية بعد تعديله، وChromium2/2 خلال33.795 ثانية مع PLAYWRIGHT_BROWSERS_PATH إلى .tools/browsers. إعادة المتصفح الأولية2/2 خلال52.762 ثانية لا تعتمد لإثبات تعديل الأب الأخير؛ الإعادة النهائية من عملية جديدة بعد التعديل. سطح المكتب أنشأ مجموعة وحسابًا بطبيعة مقابلة وغيّر الاسم واختبر منع تعطيل المجموعة قبل الابن ثم تفعيلهما والبحث بالمسار. هاتف390 دون JavaScript بحساب محاسب أنشأ فترة ورفض تداخل الحد الأخير وأغلق وأعاد الفتح وحفظ التاريخ، مع رفض الكاشير. راجعت accounting-chart-desktop.png وaccounting-period-mobile-nojs.png الصناعيتين المستبعدتين؛ لا تجاوز عرض الجسم والجدول داخل تمرير أفقي. العدد المحلي الفريد للجزء14 حالة، وليس مجموع الإعادات.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrate-all
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run configure-runtime
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run verify-runtime

نجحت فحوص lock والإعداد والترحيلات. طبق finance.0002 على قاعدة التطوير المستقلة، ثم حدثت منح runtime ونجح التحقق؛ لا legacy أو حذف volume أو إعادة كتابة ترحيل. يستكمل ذلك فحص التاريخ المتعذر في T041. نجح فحص الخطة والحصر781 وgit diff --check. لا ترحيل قيد أو رصيد افتتاحي أو ميزان مراجعة أو اختبار إغلاق/ترحيل متزامن قبل M03، ولا امتثال أو اتصال ZATCA. M02 تبقى in_progress حتى CI الكامل؛ M03/M04 لم تنفذا.

## T043 | passed
Task: R09
Date: 2026-11-10
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs?branch=codex%2Fr03-foundation&per_page=5
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs/42811623939/jobs
Command: GET https://api.github.com/repos/Elhussin/osm/actions/jobs/129814218374/logs

نجح التشغيل https://github.com/Elhussin/osm/actions/runs/42811623939 للـcommit23ca02b8f67be12a374f615a9abbefaf2f26b3cf؛ تحقق completed/success وSHA مطابق، وجميع مراحل job129814218374 ناجحة. استخرجت أعداد الاختبارات ومدتها فقط من السجل مع إزالة Authorization عند redirect، دون طباعة أسرار أو رابط تخزين موقع أو سجل البيئة:179 Django/PostgreSQL خلال827.288 ثانية،48 سياسة خلال0.008 ثانية،25 Chromium خلال130.900 ثانية؛252 حالة فريدة كاملة.

نجحت مراحل تثبيت lock والإعدادات والترحيلات والمنح والمجموعة الكاملة والمتصفح والخطة والحصر. أغلقت R09-M02 وفق معايير R09_CHECKLIST وADR 0015 وأدلة T042/T043، مع حفظ تعذر الفحص الأول T041. لا إغلاق R09 كلها؛ التالي M03 للقيود والترحيل والعكس. مسار تصحيح/إلغاء فترة لم تستخدم بعد ما زال متبقيًا في M03، مع فحص علاقتها بأي قيد والتنافس؛ لا ادعاء تنفيذه أو جواز تعديل تاريخ مستخدم. لا أرصدة افتتاحية أو قيد مرحل أو ميزان مراجعة أو اختبار SDK/هيئة أو إنتاج من هذا الجزء. لا SQLite أو بيانات حقيقية أو تغييرات legacy أو دمج main أو نشر.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1

أعيد فحص الخطة والحصر وgit diff --check عند إغلاق التوثيق. الإغلاق توثيقي فقط؛ لا تغيير للكود المختبر على CI ولا إعادة للمجموعة الوظيفية بسبب تحديث الوثائق وحده.

## T044 | failed
Task: R09
Date: 2026-11-10
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k Journal

نفذت20 حالة على PostgreSQL خلال206.607 ثانية:19 ناجحة وخطأ واحد في test_scoped_http_lists_lookups_revision_branch_choices_and_csrf. الاختبار قيّم queryset خيارات الفرع بعد انتهاء HTTP وإعادة الاتصال إلى public، فظهرت relation access_branch does not exist. تصحيح الاختبار لفحص خيارات HTML التي رُسمت بالفعل داخل سياق الشركة؛ لا إعادة استعمال queryset خارج سياقه أو تغيير middleware لإبقاء مخطط الشركة بعد الطلب. النتيجة ليست نجاح مجموعة كاملة وتلزم إعادة الحالة.

نجحت حالات التوازن المؤجل عند commit ورفض رأس بلا أسطر/تغيير مجموع أو حذف أسطر، والمنح الفعلية تحت دور محدود، والعكس والتكرار والتزامن والإغلاق/الترحيل والإلغاء/إنشاء المسودة والذرية والتاريخ. تبقى الإعادة والمتصفح وCI قبل إغلاق M03؛ لا ترحيل إلى legacy أو بيانات حقيقية.

## T045 | passed
Task: R09
Date: 2026-11-10
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k Journal

نجحت الإعادة النهائية20/20 خلال111.621 ثانية من عملية جديدة بعد تصحيح اختبار HTML وإضافة حماية المسودة النهائية:3 حالات نقية للمبالغ و17 قاعدة/HTTP/تزامن على PostgreSQL مستقل. تشمل Decimal تحت precision عالمي منخفض ورفض float والقيم الخاصة/الدقة الزائدة/تجاوز السعة، والمسودة غير المتوازنة والإصدارات والترحيل واللقطات والعكس في فترة لاحقة بحساب معطل، والتكرار وسحب الدور/الفرع حتى replay، والتنافس على النشر/الإلغاء/الأرقام والعكس وإغلاق/ترحيل وإلغاء فترة/إنشاء مسودة، وrollback للعداد والحالة والأسطر والعملية والتدقيق. SQL عند commit يرفض رأسًا بلا أسطر وتعديل مجموع/حذف أسطر، والمنح تمنع تعديل السجل المرحل، ومشغل حالة المسودة يرفض ردّ المرحل/الملغى إلى draft تحت runtime. ترحيل تاريخ M01/M02 محفوظ. يحفظ T044 الخطأ الأول ولا يعدل middleware لإخفائه.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k scoped_http_lists_lookups_revision_branch_choices_and_csrf -k migration_preserves_existing_fiscal_revision -k postgres_constraints_and_runtime_immutable_identity
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser -k JournalBrowserTests -k AccountingSetupBrowserTests

نجح التحقق الموجه السابق3/3 خلال19.980 ثانية، و5/5 متصفح خلال39.013 ثانية؛ يشمل حالتي انحدار DB وحالتي متصفح لدليل الحسابات/الفترات السابق، ولا تضاف الإعادات إلى العدد الفريد. لا يعتمد التشغيل المبكر وحده لإثبات حماية الحالة النهائية التي أضيفت؛ الإعادة النهائية20 حالة أعلاه ومجموعة المتصفح التالية هما إثبات النسخة النهائية.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser -k JournalBrowserTests

نجحت الإعادة النهائية3/3 Chromium خلال23.251 ثانية مع PLAYWRIGHT_BROWSERS_PATH إلى .tools/browsers. سطح المكتب: رفض ترحيل غير المتوازن ثم إصدار مصحح وترحيل ولقطة حساب ثابتة بعد إعادة التسمية، وإغلاق الفترة الأصلية وعكس في لاحقة. هاتف390 دون JavaScript: إضافة سطر دون حفظ مع بقاء البيانات، وترحيل3 أسطر وعكس، وإلغاء مسودة وحفظ الإصدارات، وإلغاء فترة غير مستخدمة وإنشاء بديلة ورفض فترة مستخدمة، وحجب معرفات فرع آخر. راجعت journal-posted-desktop.png وjournal-reversal-mobile-nojs.png الصناعيتين؛ الجسم لا يتجاوز390px والجداول داخل تمرير أفقي. الصور والسجلات مستبعدة؛ لا بيانات حقيقية. الحالات الجديدة الفريدة23، والانحدار السابق4 حالات إضافية لا يغير العدد الكلي المتوقع على CI.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrate-all
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run configure-runtime
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run verify-runtime
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check

نجحت فحوص الإعداد/الترحيلات/lock، وطبق finance.0003/0004 على قاعدة التطوير المستقلة ثم حدثت المنح ونجح runtime. لا legacy أو حذف volumes أو إعادة كتابة ترحيل قديم أو بيانات حقيقية. لا تقارير ميزان/دفتر أستاذ M04 أو ربط تلقائي للفاتورة/المخزون/الضريبة أو ZATCA من هذا الجزء. تبقى M03 in_progress إلى CI الكامل. ستعاد فحوص الخطة والحصر وgit diff --check قبل الحفظ.

## T046 | passed
Task: R09
Date: 2026-11-10
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs?branch=codex%2Fr03-foundation&per_page=5
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs/42863298461/jobs
Command: GET https://api.github.com/repos/Elhussin/osm/actions/jobs/129994863471/logs

نجح التشغيل https://github.com/Elhussin/osm/actions/runs/42863298461 للـcommit dbd459d045fcbef144cf1ef8ff1dd796f59cc289؛ تحقق completed/success وSHA مطابق، وجميع مراحل job129994863471 ناجحة دون مرحلة فاشلة. استخرجت أعداد الاختبارات ومدتها فقط مع إزالة Authorization عند redirect، دون طباعة أسرار أو سجل البيئة:199 Django/PostgreSQL خلال1212.601 ثانية،48 سياسة خلال0.008 ثانية،28 Chromium خلال159.502 ثانية؛275 حالة فريدة كاملة.

نجحت مراحل تثبيت lock والإعداد والترحيلات والمنح واختبارات القاعدة والسياسات والمتصفح والخطة والحصر. أغلقت R09-M03 وحدها وفق ADR 0016 وR09_CHECKLIST وأدلة T045/T046، مع حفظ فشل T044 المصحح. R09 تبقى in_progress؛ التالي M04 لدفتر الحسابات وميزان المراجعة والمطابقة، ومعاييرها موثقة دون ادعاء تنفيذها. لا SQLite أو بيانات حقيقية أو تغييرات legacy أو حذف ملفات/ترحيلات، ولا اتصال/امتثال ZATCA أو تأمين أو دمج main أو نشر.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check

فحوص إغلاق التوثيق تسجل نتيجتها بعد التنفيذ أدناه. لا تغيير للكود الوظيفي المختبر على CI في إغلاق الوثائق.

نجحت فحوص الإغلاق: check-rebuild بكل حالات الحماية، وcheck-discovery مع781 ملف legacy و10 مواصفات قبول و6 حدود تصنيف، وgit diff --check دون أخطاء مسافات. فحص الحصر ثابت وليس بديلًا للاختبارات الوظيفية الناجحة أعلاه.

## T047 | failed
Task: R09
Date: 2026-11-10
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k LedgerReportTests

التشغيل الأول9 حالات على PostgreSQL انتهى FAILED(errors=9) خلال4969.337 ثانية كما أبلغ مشغل الاختبار. نجحت التحققات داخل الحالات لكن فشلت tearDown في الحالات التسع: استعارة دالة JournalTests.tearDown التي تستعمل super() لصنف غير وارث منه أدت TypeError. صححت دالة تنظيف مستقلة تعيد الاتصال إلى public ثم super().tearDown() في الصنف الفعلي، دون تغيير سلوك التقارير لإخفاء الفشل. النتيجة ليست نجاحًا؛ تلزم إعادة المجموعة كاملة وإثبات runtime والمتصفح وCI قبل إغلاق M04.

## T048 | failed
Task: R09
Date: 2026-11-10
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser -k LedgerReportBrowserTests

فشل أول تشغيل Chromium بحالتين خلال34.147 ثانية، بسبب توقع النقطة العشرية حرفيًا 123.45 بينما تنسيق Django العربي يعرض 123,45 بمنزلتين. الأرقام المحاسبية مطابقة في اختبارات PostgreSQL؛ صحح اختبار العرض لقبول الفاصل المحلي دون تغيير الحسابات أو إخفاء فشل التشغيل. تلزم إعادة حالتي المتصفح كاملة وروابط المصدر والهاتف والتحقق البصري قبل الإغلاق.

## T049 | passed
Task: R09
Date: 2026-11-10
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k LedgerReportTests

نجحت الإعادة الكاملة10/10 خلال100.263 ثانية على PostgreSQL مستقل بعد إصلاح تنظيف الاختبار T047. تشمل المثال المرجعي: تمويل200 في أول نوفمبر ومصروف30 في آخره وعكس في آخر ديسمبر، وافتتاحي/ختامي/حركة وحدود شاملة؛ بقاء الأصل وعكسه وحساب معطل ذي تاريخ وصفري بعد حركة، ومنع المسودات والفروع المحجوبة والمستقبل من التجميع. المجموع19999999999999999.98 من مستندين صالحين دقيق تحت Decimal عالمي precision2؛ طبيعة حساب المصروف المخالفة لا تقلب حركة القيد. دفتر21 سطرًا يثبت رصيد الصفحات2.00 ثم2.10 وترتيبًا ثابتًا، والبحث يرشح صف الميزان دون تغيير مجاميع النطاق. عزل شركتين وفروع وسحب وصول ودور حتى superuser ورفض فلاتر/تواريخ/رمز حقن وPOST، وقراءة تحت دور PostgreSQL المقيد دون تعديل أي مستند/سطر/عملية. نشر متزامن وقراءات متعددة تنتج كل مرة لقطة متوازنة كاملة قبل أو بعد، مع تعليمة WITH واحدة لكل تقرير أرقام دون SELECT FOR UPDATE أو أثر كتابة.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k ledger_opening_inclusive_dates_and_later_reversal_reference_example -k http_permissions_company_scope_bad_filters_and_get_only

نجحت الإعادة النهائية الموجهة2/2 خلال18.232 ثانية بعد تعزيز إثبات فترة بلا حركة ذات افتتاحي وختامي200، وصفحة دفتر أولية دون أخطاء قبل إدخال الحساب. تحفظ تواريخ الميزان الافتراضية في روابط الصفحات؛ لم يتغير حساب SQL بعد الإعادة الكاملة. لا تضاف الإعادات إلى العدد الفريد.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser -k LedgerReportBrowserTests

نجحت الإعادة بعد تصحيح الفاصل المحلي2/2 خلال15.688 ثانية، ثم الإعادة النهائية2/2 خلال14.462 ثانية بعد تحسين عرض المرشحات للهاتف وإضافة assertion عرض حقل الفرع>=240px. PLAYWRIGHT_BROWSERS_PATH إلى .tools/browsers. سطح المكتب يبحث الميزان ثم ينتقل لدفتر الحساب ولمصدره دون كشف فرع آخر؛ هاتف390 دون JavaScript يثبت افتتاحي123.45 وعكس ديسمبر ورصيدًا صفريًا، وعدم تجاوز عرض الجسم، ورفض المدة المعكوسة دون عرض تقرير قديم. راجعت trial-balance-desktop.png وledger-mobile-nojs.png الصناعيتين المستبعدتين؛ مرشحات الهاتف كاملة العرض والجدول داخل تمرير أفقي. T048 يحفظ الفشل الأول، ولا يدعى نجاحه.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run verify-runtime
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check

نجحت فحوص lock والإعداد والترحيلات (No changes detected) وruntime، والخطة والحصر781 وفحص المسافات. لا تغييرات نماذج أو ترحيلات جديدة أو ملفات legacy أو حذف أو بيانات حقيقية.12 حالة جديدة فريدة؛ الإغلاق ينتظر CI الكامل ولا يعد هذا تشغيلًا كاملًا للوحدات السابقة. M04 وR09 تبقيان in_progress، لا SDK/امتثال/اتصال هيئة أو فاتورة أو تقييم مخزون تلقائي من التقارير. حدود عدد الحسابات/التصدير/الأداء الأوسع موثقة ADR0017 وR14.

## T050 | passed
Task: R09
Date: 2026-11-11
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs?branch=codex%2Fr03-foundation&per_page=5
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs/42889136078/jobs
Command: GET https://api.github.com/repos/Elhussin/osm/actions/jobs/130085281629/logs

نجح التشغيل https://github.com/Elhussin/osm/actions/runs/42889136078 للـcommit707b0815b930170f6608f2efd16167d8ce5be9d7؛ تحقق completed/success وSHA مطابق، وجميع مراحل job130085281629 ناجحة دون مرحلة فاشلة. استخرجت أعداد الاختبارات ومدتها فقط من السجل مع إزالة Authorization عند redirect ودون طباعة أسرار/سجل البيئة/رابط تخزين موقع:209 Django/PostgreSQL خلال917.340 ثانية،48 سياسة خلال0.006 ثانية،30 Chromium خلال132.253 ثانية؛287 حالة فريدة كاملة.

نجحت مراحل lock والإعداد والترحيلات والمنح ومجموعة PostgreSQL والسياسات والمتصفح والخطة والحصر. أغلقت R09-M04 وفق ADR0017 وR09_CHECKLIST وT049/T050، ثم R09 بعد اكتمال كل M01–M04 وتبعيتها R08. فشل T047/T048 محفوظ بإصلاحاته وإعاداته؛ لا تحسب إعادات الاختبارات ضمن العدد الفريد. التالي R10 للبيع النقدي والفوترة وفق بوابات التصنيف الضريبي؛ حسم المستخدم Q05 عند الإغلاق: وردية للصندوق بعهدة كاشير وتسليم موثق، والتنفيذ R10. الأجهزة مؤجلة وبوابات Z01–Z06/W01–W07 مستمرة. لا SQLite أو تغييرات legacy/حذف/ترحيلات جديدة/بيانات حقيقية أو نشر/دمج main أو ادعاء امتثال أو اتصال هيئة/تأمين.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check

إغلاق توثيقي بعد تثبيت الكود المختبر؛ تسجل نتيجة فحوص الإغلاق التالية بعد تنفيذها، ولا تعاد مجموعة الأعمال بسبب الوثائق وحدها.

نجحت فحوص إغلاق التوثيق: check-rebuild بكل حالات الحماية، وcheck-discovery مع781 ملف legacy و10 مواصفات قبول و6 حدود تصنيف، وgit diff --check دون أخطاء مسافات. حسم Q05 قرار متطلبات مستقبلي فقط، دون تغيير الكود المثبت على CI أو إضافة ورديات غير مختبرة.

## T051 | passed
Task: R10
Date: 2026-11-11
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k CashRegisterTests

نجحت12/12 خلال107.806 ثانية على PostgreSQL مستقل. تشمل رمزًا مطبعًا وفريدًا داخل الفرع وحسابًا مخصصًا لا يشارك حتى بعد التعطيل، ورفض حساب مجموعة/مصروف/أصل بطبيعة دائنة أو غير نشط أو ذي أب معطل، وإعادة فحص التفعيل، والتاريخ الثابت قبل/بعد، وعدم إنشاء قيود أو أرصدة. اختبرت إعادة الطلب المطابق وتعارض المحتوى والإصدار القديم والإجراءات والمدخلات غير الصالحة، وجمع company_admin وaccountant مع وصول الفرع، وسحب الوصول والدور حتى replay وsuperuser. HTTP يثبت نطاق الفرع والشركة والاختيارات والبحث و404 وCSRF وعدم تعديل الهوية بمدخلات مزورة. PostgreSQL يثبت الوحدانية والعملة والإصدار والرمز ومنح runtime الفعلية (إنشاء وتسمية مسموحان، وتعديل الهوية/حذف الصندوق/تغيير أو حذف العمليات ممنوع)، وغياب الجداول من public. اختبارات التنافس لمفتاح مشترك وتعديل إصدار واحد وتخصيص الحساب لصندوقين، وrollback كامل عند فشل التدقيق. ترحيل sales.0001 الإضافي يحفظ دليل الحسابات والفترة والقيود والأسطر السابقة؛ الرجوع عن ترحيل sales في اختبار معزول خال من الصناديق فقط، لا عملية تنظيف أو legacy.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser -k CashRegisterBrowserTests

نجحت2/2 Chromium خلال28.749 ثانية مع PLAYWRIGHT_BROWSERS_PATH إلى .tools/browsers. سطح المكتب ينشئ ويسمي ويعرض التاريخ ويبحث ويرفض فرعًا محجوبًا وكاشيرًا غير مخول لإعداد الربط. هاتف390 دون JavaScript يرفض تخصيص الحساب مرتين ثم يحفظ بحساب بديل، ويعطل ويفعل مع ثلاث عمليات تاريخية، دون تجاوز عرض الجسم. راجعت register-desktop-history.png وregister-mobile-nojs.png الصناعيتين المستبعدتين؛ النماذج مناسبة والجداول داخل تمرير أفقي.14 حالة جديدة فريدة دون ادعاء تنفيذ الورديات أو التحصيل.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrate-all
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run configure-runtime
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run verify-runtime
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check

نجحت الإعدادات (0 مشكلات) والترحيلات (No changes detected) وlock؛ طبق sales.0001 على قاعدة التطوير المستقلة ثم حدثت المنح ونجح runtime. نجح فحص الخطة والحصر781 و10 مواصفات و6 حدود تصنيف وفحص المسافات. لا تبعيات جديدة أو تغيير lock أو قوالب أدوار أو ملفات legacy أو حذف أو نسخ أسرار/بيانات/وسائط. R10-M01 وR10 تبقيان in_progress إلى CI الكامل. التالي M02 للورديات والعهدة والتسليم والإغلاق، وحارس منع تعطيل صندوق ذي وردية يجب إثباته عند وجود النموذج في M02؛ غير منفذ هنا. M03–M07 وبوابات الضريبة/الفواتير والاتصال ما زالت مطلوبة؛ لا امتثال أو اتصال ZATCA/تأمين أو دمج main أو نشر إنتاج.

## T052 | passed
Task: R10
Date: 2026-11-11
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs?branch=codex%2Fr03-foundation&per_page=5
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs/42955925012/jobs
Command: GET https://api.github.com/repos/Elhussin/osm/actions/jobs/130310880236/logs

نجح التشغيل https://github.com/Elhussin/osm/actions/runs/42955925012 للـcommit06e88e7b037e4d0059fa96e52caadb695dcfa1a1؛ تحقق completed/success وSHA مطابق، وجميع مراحل job130310880236 ناجحة دون مرحلة فاشلة. استخرجت أعداد الاختبارات ومدتها فقط مع إزالة Authorization عند redirect ودون أسرار أو سجل البيئة أو رابط تخزين موقع:221 Django/PostgreSQL خلال1371.290 ثانية،48 سياسة خلال0.008 ثانية،32 Chromium خلال184.566 ثانية؛301 حالة فريدة كاملة.

نجحت مراحل lock والإعداد والترحيلات والمنح ومجموعة PostgreSQL والسياسات والمتصفح والخطة والحصر. أغلقت R10-M01 فقط وفق ADR0018 وR10_CHECKLIST وأدلة T051/T052 بعد اكتمال تبعيتها R09. R10 تبقى in_progress؛ التالي M02 للورديات والعهدة والتسليم والإغلاق، ومعايير M02–M07 موثقة لكنها غير منفذة. سؤال Q10 عن إدخال سعر التجزئة مطروح ولم تجب عنه المحادثة بعد؛ يبقى مفتوحًا قبل جزء التسعير دون افتراض تغيير أسعار الكتالوج قبل الضريبة، ولا يمنع تصميم الورديات. الأجهزة وبوابات Z01–Z06/W01–W07 مستمرة. لا SQLite أو تغيير legacy أو حذف أو نسخ بيانات/أسرار/وسائط أو تغيير قوالب أدوار أو دمج main/نشر إنتاج أو ادعاء امتثال/اتصال هيئة/تأمين.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check

إغلاق الوثائق دون تغيير الكود الوظيفي المثبت على CI؛ تسجل نتيجة فحوص الإغلاق التالية بعد تنفيذها. لا تعاد المجموعة الوظيفية بسبب تحديث الوثائق وحده.

نجحت فحوص الإغلاق: check-rebuild بكل حالات حماية التبعيات والأدلة وإغلاق parent، وcheck-discovery مع781 ملف legacy و10 مواصفات و6 حدود تصنيف، وgit diff --check دون أخطاء مسافات. فحص الحصر ثابت ولا يحل محل المجموعة الوظيفية الناجحة أعلاه.

## T053 | passed
Task: R10
Date: 2026-11-11
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check

توثيق إجابة المستخدم على Q10: إدخال سعر التجزئة النهائي شاملًا للضريبة عند انطباقها؛ تحديث المتطلبات والخطة ومعايير M03 والحالة فقط. لا كود وظيفي أو تغيير مبالغ أو تحويل أسعار أو إغلاق M03؛ الأدلة الوظيفية السابقة T051/T052 محفوظة دون إعادة كتابة تاريخها. تسجل نتيجة الفحوص التالية بعد تنفيذها.

نجحت فحوص الخطة والتبعيات والأدلة والحصر781 و10 مواصفات و6 حدود تصنيف وفحص المسافات؛ تحقق توثيقي فقط، دون إعادة الاختبارات الوظيفية أو ادعاء تنفيذ حساب الضريبة.

## T054 | passed
Task: R10
Date: 2026-11-11
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k ShiftWorkflowTests
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k ShiftHttpTests
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k ShiftWorkflowTests -k ShiftHttpTests

نجح التشغيل الأول15/15 خدمات/قاعدة خلال120.267 ثانية، و4/4 HTTP/ترحيل خلال30.881 ثانية، ثم المجموعة النهائية المعززة20/20 خلال158.920 ثانية على PostgreSQL مستقل؛ لا تجمع الإعادات كحالات جديدة. تشمل فتح العهدة للنفس، وطلب/قبول/رفض/إلغاء التسليم وعدم نقل الحائز قبل القبول، وسحب صلاحية المستلم، وتجميد الجرد ومراجعة نقص/زيادة واعتماد مشرف مستقل دون قيد مالي. اختبرت الصفر وسعة18 خانة وفرق-0.01 تحت Decimal عالمي precision2، والحساب المعطل، واستعادة عهدة حائز معطل دون تقمصه، واللقطة التاريخية بعد تغيير اسم الصندوق، ورفض تعديل الوردية المغلقة.

PostgreSQL يثبت التنافس على الفتح بمفتاح مشترك/مختلف، والقبول مقابل الإلغاء، والفتح مقابل تعطيل الصندوق، والجرد مقابل طلب التسليم، وrollback للرأس والحدث والتدقيق. SQL عند commit يرفض رأسًا بلا حدث أو انتقال إصدار بلا حدث، والفرع غير المطابق وتغيير الحائز دون تسليم وتعطيل صندوق ذي عهدة غير مغلقة وتعديل الجرد/الحالة النهائية. دور runtime مقيد نفذ دورة فتح وتسليم وجرد واعتماد فعلية، ومنعت منح الأعمدة تعديل الهوية والعهدة الافتتاحية والحذف وتغيير/حذف الأحداث. الجداول غائبة عن public. الترحيل الإضافي إلى sales.0002/0003 يحفظ الصناديق وأحداث إعداداتها السابقة في اختبار معزول.

HTTP يثبت الفرع والشركة والعد والبحث والاختيارات و404/403 وCSRF وعدم كشف حساب الربط، وتجاهل هويات فاعل/حائز/فرع/عملة مزورة، وreplay ناجح لفتح بعد شغل الصندوق ولإغلاق بعد تغير الحالة، وإعادة تفويض بعد سحب الدور/الوصول حتى superuser. تغير الحالة لا يمنع إعادة الطلب المطابق، ولا يعيد انتقالًا قديمًا.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser -k CashShiftBrowserTests

نجحت2/2 Chromium خلال19.827 ثانية مع PLAYWRIGHT_BROWSERS_PATH إلى .tools/browsers. سطح المكتب بحسابي sara وahmed في سياقي متصفح مستقلين: فتح100 وطلب تسليم وقبول المستلم، وفقد الحائز السابق زر العمل، وجرد متطابق وإغلاق وأربع أحداث، ومنع فرع آخر. هاتف390 دون JavaScript: طلب ثم إلغاء ثم جرد97 مقابل100، ومنع الكاشير من اعتماد الفارق، ورفض تعطيل الصندوق خلال review، واعتماد مدير مخول مع بقاء فرق-3 وخمس أحداث، دون تجاوز عرض الجسم. راجعت shift-desktop-handover-closed.png وshift-mobile-nojs-approved.png الصناعيتين المستبعدتين؛ الجداول داخل تمرير أفقي والنماذج والتاريخ واضحة.22 حالة جديدة فريدة.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrate-all
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run configure-runtime
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run verify-runtime
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check

نجحت الإعدادات والترحيلات (No changes detected) وlock، وطبق sales.0002/0003 على قاعدة التطوير المستقلة ثم حدثت المنح ونجح runtime. نجح فحص الخطة والحصر781 و10 مواصفات و6 حدود تصنيف وفحص المسافات. لا تغيير قوالب أدوار أو تبعيات أو ملفات legacy أو حذف أو نسخ أسرار/وسائط/بيانات حقيقية. M02 وR10 تبقيان in_progress إلى CI الكامل. المتوقع النقدي هنا العهدة الافتتاحية فقط؛ ربط الدفعات والمطابقة مع الدفتر ووقف التحصيل أثناء التسليم يثبت مجددًا في M06. M03–M07 وبوابات الضريبة/الفوترة والاتصال ما زالت مطلوبة؛ لا تسوية دفتر تلقائية أو امتثال/اتصال هيئة أو تأمين أو دمج main أو نشر إنتاج.

## T055 | passed
Task: R10
Date: 2026-11-11
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs?branch=codex%2Fr03-foundation&per_page=5
Command: GET https://api.github.com/repos/Elhussin/osm/actions/runs/42962912458/jobs
Command: GET https://api.github.com/repos/Elhussin/osm/actions/jobs/130333419012/logs

نجح التشغيل https://github.com/Elhussin/osm/actions/runs/42962912458 للـcommit ae551f951bfad195ca7c6a609e71883c0987c996؛ تحقق completed/success وSHA مطابق، وجميع مراحل job130333419012 ناجحة دون مرحلة فاشلة. استخرجت أعداد الاختبارات ومدتها فقط مع إزالة Authorization عند redirect ودون أسرار أو سجل البيئة أو رابط تخزين موقع:241 Django/PostgreSQL خلال1615.748 ثانية،48 سياسة خلال0.008 ثانية،34 Chromium خلال209.505 ثانية؛323 حالة فريدة كاملة.

نجحت مراحل lock والإعداد والترحيلات والمنح والمجموعة الكاملة والسياسات والمتصفح والخطة والحصر. أغلقت R10-M02 فقط وفق ADR0019 وR10_CHECKLIST وT054/T055، بعد اكتمال M01. R10 تبقى in_progress؛ التالي M03 للمبالغ والتصنيف الضريبي والأسعار النهائية الشاملة عند الانطباق. لا دفع بيع أو تغير توقع من دفعات قبل M06، ولا قيد تسوية تلقائي من اعتماد الفرق. لا SQLite أو تغييرات legacy أو حذف أو بيانات/أسرار/وسائط حقيقية أو تغيير قوالب أو دمج main/نشر أو ادعاء امتثال/اتصال هيئة/تأمين.

متابعة قراءة مستقلة أثناء انتظار CI: نجح جلب XML Standard وData Dictionary من رابطَي الهيئة الرسميين في zatca/SOURCES.json باستخدام Invoke-WebRequest -TimeoutSec 45 إلى rebuild/.tools/zatca-reference؛ تحقق توقيع PDF وحاوية ZIP وحجم كل ملف وSHA256 مع السجل ببرنامج Python المرفق. PDF1078080 بايت، وXLSX179857 بايت. أداة الويب قرأت إصدار XML1.2 وفهرسه؛ XLSX غير مدعوم فيها، فاستُخدمت مهارة Spreadsheets وأداة artifact-tool المرفقة قراءةً فقط للمقدمة Introduction!A1:D10 وB9:C14 وعناوين Data dictionary!A1:AB3. ثبت الإصدار1.2 بتاريخ2023-05-19، وبقيت البصمة مطابقة بعد القراءة. الملفات والمفتش المرحلي مستبعدة من Git؛ التتبع الملتزم metadata وروابط وبصمات ونطاق قراءة محدود فقط. لم تقرأ كل صفوف/أمثلة القاموس أو تحول القواعد لاختبارات ولم يشغل SDK؛ Z01/M03 ما زالت مفتوحة. هذا التحضير ليس من323 اختبارًا ولا يغير الكود المثبت على CI.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check

إغلاق توثيقي دون تغيير الكود الوظيفي المثبت على CI؛ تسجل نتيجة فحوص الإغلاق التالية بعد تنفيذها. لا تعاد المجموعة الوظيفية بسبب الوثائق وحدها.

نجحت فحوص الإغلاق: check-rebuild بكل حالات حماية التبعيات والأدلة وإغلاق parent، وcheck-discovery مع781 ملف legacy و10 مواصفات و6 حدود تصنيف، وgit diff --check دون أخطاء مسافات. سجل مصادر الهيئة يثبت إتاحة ونطاق قراءة محدودًا، وليس امتثالًا أو اختبار SDK.


## T062 | passed
Task: R10
Step: R10-M05 (SDK negative control only)
Date: 2026-11-11
Command: python rebuild/.tools/sdk_probe.py
Outcome: CLI3.0.8 executed with portable Java11. Help exit1. Deliberately invalid synthetic UBL returned exit0 with XSD FAILED and GLOBAL VALIDATION RESULT = FAILED, as expected. This is a negative control only, not a valid invoice pass. No sample keys used. See zatca/SDK_LOCAL_REVIEW.md. Posting setup/model changes remain untested drafts; no functional task completed.

Governance checks 2026-11-11: pwsh -NoProfile -File scripts/check-rebuild.ps1 PASS; pwsh -NoProfile -File scripts/check-discovery.ps1 PASS (781 legacy files, 10 specifications, 6 boundaries); git diff --check exit0 (line-ending warnings only). These checks do not test the unfinished posting application changes.


## 2026-11-11 — Sandbox source review (no functional completion)
Web open https://sandbox.zatca.gov.sa/IntegrationSandbox: HTTP403. Official developer manual indexed API descriptions reviewed; no Swagger contract downloaded, login, CSID issuance or invoice API request executed. Sandbox connectivity verification remains pending. Documentation-only update; prior posting drafts remain untested.

2026-11-11 documentation verification: pwsh -NoProfile -File scripts/check-rebuild.ps1 PASS; pwsh -NoProfile -File scripts/check-discovery.ps1 PASS (781 files, 10 specifications, 6 boundaries); git diff --check exit0, line-ending warnings only. No application or provider connectivity test performed in this source-review update.


## T063 | failed
Task: R10
Step: R10-M05
Date: 2026-11-11
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k BillingPreparationTests
PostgreSQL test_optics_rebuild_dev; 11 tests in101.244s, 1 failure and6 errors. Financial projection incorrectly required branch-scoped invoice.read without a branch, rejecting legitimate readers; corrected to scoped visible branches. Prescription fixture used unsupported arguments; corrected to the established measurement service contract. Failed evidence retained; no functional milestone closed. check and migrations-check separately passed.

T063 retry: same command, 11 tests in107.346s, FAILED (1 failure,1 error). Authorization and prescription fixture corrections passed. Remaining fixture issues: direct inconsistent TaxQuote header rejected by PostgreSQL check; catalog update audit included in no-preview-write baseline. Corrected fixtures without weakening database constraints or assertions.

T063 third run: same command, 14 tests in142.718s, FAILED (1 error). Added rounding, zero, nonregistered service, holds and HTML tests passed; ancestor fixture attempted an operation correctly rejected by finance setup. Test now asserts that rejection and uses migration-role corruption to verify preview also fails closed. Application constraint unchanged.

## T064 | passed
Task: R10
Step: R10-M05 (posting setup and preview only)
Date: 2026-11-11
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k BillingPreparationTests -k CashOrderTests

33/33 PostgreSQL/Django tests passed in335.471s on isolated test_optics_rebuild_dev:14 new billing preparation cases plus19 order regression cases. Covers profile history/effective blocking, replay/revocation, stale/concurrent revisions, rollback, account classification and cash-account rejection, inactive ancestors, VAT setup, closed periods, saved amount/header mismatch, changed seller/tax, missing reservations, both rounding directions, zero/nonregistered services, no posting side effects, redacted cashier results, accountant without medical/catalog grants, query inspection excluding clinical snapshot/image loads, tenant/branch/client isolation, additive migration preservation, runtime immutability, HTTP/CSRF and forged fields. Includes prior-day confirmed order reviewed today without repricing and malformed branch GET. No SQLite.

Earlier14/14 preparation tests passed in142.031s before final current-day source review/branch-input refinement; not counted twice. T063 retains failed runs and their corrections.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-policy
48/48 passed in0.005s; existing immutable role policy unchanged.

Command: $env:PLAYWRIGHT_BROWSERS_PATH=Join-Path (Resolve-Path rebuild/.tools).Path 'browsers'; pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser -k BillingPreparationBrowserTests -k CashOrderBrowserTests -k WorkspaceBrowserTests
8/8 Chromium tests passed in71.108s:2 new posting setup/financial preview workflows,2 order regressions and4 workspace regressions, including keyboard/mobile/HTMX/no-JavaScript behavior.

Command: $env:PLAYWRIGHT_BROWSERS_PATH=Join-Path (Resolve-Path rebuild/.tools).Path 'browsers'; pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser -k BillingPreparationBrowserTests
2/2 passed in15.548s after scoped CSS refinement. Visual review of ignored billing-preview-desktop.png and billing-preview-phone.png showed mobile journal columns initially required horizontal scroll; scoped billing-journal layout now displays all three columns at390px. Added table-width assertion; final phone/desktop screenshots re-inspected. This rerun does not increase the unique count.

Unique relevant local cases:89 (33 PostgreSQL/Django,48 policy,8 browser), including16 new cases. Not a full-suite CI run.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrate-all
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run configure-runtime
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run verify-runtime
All exited0; sales.0008 applied to isolated rebuild dev configuration; restricted runtime validation passed. No dependency/lock change. No legacy DB, files or migrations changed or deleted. No network calls in business transactions, no SDK sample credentials used.

Only posting_setup and posting_preview milestones are complete locally. R10-M05 and R10 remain in_progress; immutable invoice, atomic invoice posting/reversal, XML/QR/positive SDK and provider-environment verification remain outstanding. No invoice issue, journal creation, payment, stock issue or ZATCA submission is activated by this preparation. SDK negative control T062 and source review are separate evidence, not compliance proof. Next work and blockers saved in STATUS.json.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Final governance checks passed2026-11-11; discovery781 tracked legacy files,10 source specifications,6 classification boundaries. git diff --check exit0 with line-ending warnings only. These static checks supplement the executed tests above.

## T065 | failed
Task: R10
Step: R10-M05
Date: 2026-11-11
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k InvoiceCoreTests --failfast
Expanded16-case suite stopped after6 tests in59.417s with1 failure: Arabic locale formatted model Decimal totals with a comma, unlike the fixed two-decimal SAR snapshots used by the financial view/test. New invoice templates now explicitly unlocalize amounts; no arithmetic or test assertion weakened. Initial12 accounting-core cases had passed in122.785s before read-only HTTP coverage was added; that is not a full acceptance result. Failed evidence retained. Fiscal issue/reversal boundaries remain closed; tests isolate only those boundaries and do not prove SDK/compliance.

## T066 | passed
Task: R10
Step: R10-M05 (internal invoice accounting core only)
Date: 2026-11-11
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k InvoiceCoreTests -k BillingPreparationTests -k CashOrderTests -k JournalTests --failfast

66/66 passed in742.218s on isolated PostgreSQL test_optics_rebuild_dev:16 new invoice-core cases,14 preparation regressions,19 order regressions and17 manual-journal regressions. Covers default activation rejection without writes/counters; immutable financial snapshot; explicit one-to-one invoice JE source; separate numbering; same/different-key concurrency and replay/withdrawal; stale order, shift and period rejection; audit/line failure rollback of both counters and all records; preclaimed child keys; full reversal/rollback/replay and permissions; later-period reversal with disabled original accounts; SQL rejection of orphan headers, wrong source, late line mutation and order cancellation; restricted-runtime complete post/reverse and immutable grants; additive migration preserving manual JE data and independent counter values; historical financial read without clinical/contact snapshots; tenant/branch/client boundaries and public-schema absence; GET-only HTTP/CSRF/privacy and generic reversal denial. Earlier manual-journal and order migration/regression tests passed with the new source guards. No SQLite.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test -k InvoiceCoreTests.test_http_read_only_scope_privacy_and_generic_reverse_block -k InvoiceCoreTests.test_atomic_invoice_explicit_source_amounts_and_financial_snapshot --failfast
2/2 passed in20.559s after freezing branch name/code in the financial snapshot, showing original branch labels, excluding invoiced orders from pending review and redirecting their review to the fixed record. Verifies branch rename does not replace the saved document header. No new amount calculation or SQL changes in this refinement. These two reruns do not increase the unique count.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run test-policy
48/48 passed in0.005s; immutable role templates unchanged.

Command: $env:PLAYWRIGHT_BROWSERS_PATH=Join-Path (Resolve-Path rebuild/.tools).Path 'browsers'; pwsh -NoProfile -File rebuild/pdm.ps1 run test-browser -k InvoiceRecordBrowserTests -k BillingPreparationBrowserTests -k CashOrderBrowserTests -k JournalBrowserTests --failfast
9/9 Chromium cases passed in84.651s, including2 new read-only financial invoice cases and7 previous preparation/order/manual-journal cases. Phone390 without JavaScript and desktop1440: saved SKU/product/unit/net/totals, no customer name/contact/clinical data or account names in invoice view, ledger link permission, no invoice write form and no generic reverse button on invoice JE. All three table columns fit the phone width. Visually inspected ignored invoice-record-desktop.png and invoice-record-phone.png after tests; no body overflow.

Unique relevant local cases:123 (66 PostgreSQL/Django,48 policy,9 browser), including18 new cases. Initial12-case core pass122.785s and reruns are not counted twice. T065 retains the earlier locale display failure; explicit unlocalize fixed the SAR display without changing arithmetic.

Command: pwsh -NoProfile -File rebuild/pdm.ps1 run check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrations-check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 lock --check
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run migrate-all
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run configure-runtime
Command: pwsh -NoProfile -File rebuild/pdm.ps1 run verify-runtime
All exited0. Applied sales.0009 and finance.0005–0007 to the isolated rebuild dev configuration; runtime validation passed. No dependency/lock change, legacy files/DB/migrations, media, secrets, resets or deletions touched.

Limits: post_invoice activation and correction activation remain closed; tests isolate those boundary functions in synthetic PostgreSQL fixtures to exercise the accounting core. Default denial is tested separately. This is not a positive XML/SDK test, ZATCA approval, sandbox connection or production activation. No UI/HTTP write endpoint or environment bypass added. Financial reversal is not a fiscal credit note, stock release, refund or return. Internal core milestone only is verified; R10-M05 and R10 remain in_progress. Next: document/type/buyer contract, XML and real SDK controls, with EGS/signing/QR/provider/production gates retained for their stages. No new CI run, push, merge or deployment.

Command: pwsh -NoProfile -File scripts/check-rebuild.ps1
Command: pwsh -NoProfile -File scripts/check-discovery.ps1
Command: git diff --check
Final checks passed2026-11-11. Discovery:781 tracked legacy files,10 source-linked acceptance specifications,6 classification boundaries. git diff --check exit0 (line-ending warnings only); migrations-check repeated with no changes. These static checks supplement the executed tests; they do not validate SDK or compliance.

Final local audit2026-11-18 (T213): `pwsh -NoProfile -File scripts/check-rebuild.ps1` passed plan/dependency/evidence/cleanup and boundary controls; `pwsh -NoProfile -File scripts/check-discovery.ps1` passed781 tracked legacy classifications/10 specifications/6 boundaries (static only). `git diff --check`, `git diff --cached --check`, and `python rebuild/.tools/check_staged_audit.py` passed32 staged files: permitted rebuild/docs scope, no ignored artifacts or local secret values. `pdm run migrations-check` through portable QA repeated after final76-case run: exit0, No changes detected. Verified exact QA container ID and optics-rebuild.qa ownership label, then stopped only disposable optics-rebuild-portable-pg-20261114; user8100 runtime retained healthy. No legacy changes/deletions, push, remotes or legacy database access. Next task and remaining gates recorded in STATUS.json.

## T214 | failed
Task: R11
Step: R11-M05 standalone_issue_cost_review (ADR0090), not accepted
Date: 2026-11-18
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_issue_cost --verbosity 2 --noinput --failfast
Result: exit1,10 selected/4 attempted in105.720s,3 passed/1 error. Synthetic contact-lens fixture incorrectly used piece instead of supported box unit; catalog correctly rejected setup before review. Corrected fixture to box, kept device piece. No acceptance from this failed run; rerun full current module plus relevant original controls. No application policy weakened, production command or provider claim.

## T215 | failed
Task: R11
Step: R11-M05 standalone_issue_cost_review (ADR0090), not accepted
Date: 2026-11-18
Command: pwsh -NoProfile -File rebuild/.tools/run-issue-review-final.ps1
Result: exit1,19 selected/11 attempted in300.751s,10 passed/1 error, retained8 not reached. SELECT-only synthetic SQL role lacked EXECUTE on the existing native reservation-history verifier, so reconciliation correctly failed closed. Updated disposable test role with explicit EXECUTE on the three readonly saved-history verifiers, no business write permissions; added negative revoked-proof control. No application/production grant change or validator fallback. Final complete current19-case run required; this failed run is not acceptance.

Final local audit2026-11-18 (T216): `pwsh -NoProfile -File scripts/check-rebuild.ps1` passed plan/dependency/evidence/cleanup and boundary checks. `pwsh -NoProfile -File scripts/check-discovery.ps1` passed781 legacy classifications/10 source-linked specifications/6 boundaries (static only). `git diff --check`, `git diff --cached --check`, and `python rebuild/.tools/check_staged_audit.py` passed11 intended files, permitted docs/rebuild and rebuild scope with no ignored artifacts/local secret values. Verified exact QA container ID and optics-rebuild.qa label before stopping only disposable optics-rebuild-portable-pg-20261114. Read-only `docker inspect --format '{{.State.Health.Status}}' optics-rebuild-web-1` returned healthy; existing user runtime/volume unchanged. No migration/grant/runtime deployment/public route/legacy change/deletion/push or remote change. STATUS records next standalone_issue_cost_source and outstanding native/correction/capacity/concurrency/cutover gates; only readonly review accepted.

## T217 | failed
Task: R11
Step: R11-M05 standalone_issue_cost_source, ADR0091 (not accepted)
Date: 2026-11-18
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_issue_posting.ValuedIssuePostingTests.test_actual_issue_cogs_correction_replay_and_retirement --verbosity 2 --noinput
Result: exit1,1 test/11.781s, tenant setup rejected0024 because the protected delivery pending-source predicate occurs twice (events and lines), not once. Migration failed atomically before any new source. Corrected expected exact occurrence count to2 for delivery and return; no guard disabled or historical migration edited. Rerun required.

## T218 | failed
Task: R11
Step: R11-M05 standalone_issue_cost_source, ADR0091 (not accepted)
Date: 2026-11-18
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_issue_posting.ValuedIssuePostingTests.test_actual_issue_cogs_correction_replay_and_retirement --verbosity 2 --noinput
Result: exit1,1 test/11.774s, tenant setup rejected protected return predicate count:3 occurrences including pool-version headroom, not only2 event/line budgets. Corrected exact expected count3 for return and2 for delivery; no source accepted, no fallback/bypass or production migration.

## T219 | failed
Task: R11
Step: R11-M05 standalone_issue_cost_source, ADR0091 (not accepted)
Date: 2026-11-18
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_issue_posting.ValuedIssuePostingTests.test_actual_issue_cogs_correction_replay_and_retirement --verbosity 2 --noinput
Result: exit1,1 test/23.457s. Native account-ancestor query alias p collided with the PL/pgSQL pool record. Renamed alias and bounded ancestor traversal with cycle/depth/group checks. Actual new source transaction rolled back; no acceptance or runtime changes.

## T220 | passed
Task: R11
Step: R11-M05 standalone_issue_cost_source initial core probe, not full acceptance
Date: 2026-11-18
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_issue_posting.ValuedIssuePostingTests.test_actual_issue_cogs_correction_replay_and_retirement --verbosity 2 --noinput
Result: exit0,1 PostgreSQL test/24.168s. Actual issue/asset-COGS/source seal/replay/exact correction/reconciliation/retirement passed. Overlaps later full regression; remaining native/runtime/failure/concurrency/tracking/capacity/migration controls still required. No parent completion or user-runtime change.

## T221 | failed
Task: R11
Step: R11-M05 standalone_issue_cost_source, ADR0091 (not accepted)
Date: 2026-11-18
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run migrations-check
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_issue_posting --verbosity 2 --noinput --failfast
Result: migrations-check exit0/No changes detected; test exit1,18 selected/15 attempted in446.265s,14 passed/1 error. Actual native generic-financial reversal denial and typed HTML notice passed, but HTTP middleware restored the test connection to public before the subsequent private-service assertion. Corrected test to re-enter tenant_context after HTTP. Also refined pool inverse counting to count delivery value lines rather than allocations (physical steps counted separately), and strengthened readonly archive SQL-denial/financial-loss/live reverse-role controls. Full current regression required; partial failed run is not acceptance.

## T223 | failed
Task: R11
Step: R11-M05 standalone_issue_cost_source mixed boundary and retained storage (not accepted)
Date: 2026-11-19
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_issue_posting.MixedIssueDeliveryReturnTests.test_issue_delivery_return_and_all_saved_corrections_use_last_physical_slots inventory_tests.test_delivery_cost_storage inventory_tests.test_return_cost_storage --verbosity 2 --noinput --failfast
Result: exit1,12 selected/4 attempted in130.007s,3 passed/1 assertion failure. Mixed eight-step physical-version boundary passed; old delivery corruption probe expected latest0024 migration still applied after attempted downgrade. With no issue history,0024 and its nullable financial layer may safely unwind before protected0023 refuses loss of retained delivery/return history. Updated storage checks to assert owning protected0023 stage and unchanged native history gates BEFORE cleanup/reapply; restore latest0024 after each probe before current-model use. No application/native guard weakening or production downgrade. Re-run complete12-case mixed/storage suite; partial failed run not acceptance. T22263 current application-code regression independently passed1949.176s (18new/45retained); full source awaits final retained controls/runtime evidence.

Final local audit2026-11-19 (T222/T224/T225): `pwsh -NoProfile -File scripts/check-rebuild.ps1` passed plan/dependency/evidence/cleanup and negative boundary controls. `pwsh -NoProfile -File scripts/check-discovery.ps1` passed781 tracked legacy classifications/10 source-linked specifications/6 classification boundaries (static only). `git diff --check`, `git diff --cached --check` and `python rebuild/.tools/check_staged_audit.py` passed30 intended staged files, permitted rebuild/docs scope, no ignored artifacts or local secret values. Verified exact disposable QA container ID4a15de8d85c290873166c89b8f1d4b16eb502a757ff604323038a58e36d9ee3f and optics-rebuild.qa=business-delivery-plan-20261117 before stopping only optics-rebuild-portable-pg-20261114. `docker port optics-rebuild-web-1 8100/tcp` returned127.0.0.1:8100 and metadata-only health inspection healthy; user volume/binding retained. No legacy edits/deletions, inventory refresh, legacy DB access, push or remote change. STATUS records next standalone_receipt_boundary and unresolved adapter/production/cutover/provider gates; source only done, events/book/M05/R11 still in_progress.

## T226 | failed
Task: R11
Step: R11-M05 standalone_receipt_boundary, ADR0092 (not accepted)
Date: 2026-11-19
Command: docker build -t optics-rebuild-portable-qa:local rebuild/.tools/portable-linux-context
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_receipt_boundary --verbosity 2 --noinput --failfast
Result: exit1,9 selected/8 attempted in347.666s,7 passed/1 error. Positive unvalued inverse under constrained SQL role exposed existing SELECT FOR UPDATE on immutable StockReceipt header, which requires UPDATE permission withheld by runtime policy. Removed unnecessary header row lock (shared AccessLock and source reversal uniqueness remain; actual balances/positions still locked), no new grants. Added actual receipt/opening race and same-key inverse contention plus valued matrix confirmation422 control. Re-run full current10 new cases and affected retained controls; no acceptance from partial failed run or user runtime change.

## T227 | failed
Task: R11
Step: R11-M05 standalone_receipt_boundary, ADR0092 (not accepted)
Date: 2026-11-19
Command: pwsh -NoProfile -File rebuild/.tools/run-receipt-boundary-final.ps1
Result: exit1,39 selected/6 attempted in258.240s,5 passed/1 assertion failure. Actual valued matrix confirmation returned422 with the intended domain message; comparison incorrectly included the legitimate login audit recorded between snapshots. Capture HTTP baseline AFTER authentication, still compare all stock/catalog/receipt/value/financial/audit state across rejected POST. No application-policy change; full39 current cases required. Receipt/opening and inverse contention passed within this failed attempt but are not acceptance evidence.

Final local audit2026-11-19 (T228): `pwsh -NoProfile -File scripts/check-rebuild.ps1` passed plan/dependency/evidence/cleanup and boundary controls; `pwsh -NoProfile -File scripts/check-discovery.ps1` passed781 tracked legacy classifications/10 source-linked specifications/6 boundaries (static only). `git diff --check`, `git diff --cached --check` and `python rebuild/.tools/check_staged_audit.py` passed17 intended docs/rebuild and rebuild files, no ignored artifacts or local secret values. Verified exact disposable QA container ID and optics-rebuild.qa=business-delivery-plan-20261117 label before stopping only optics-rebuild-portable-pg-20261114. User web metadata:127.0.0.1:8100/healthy, prior volume retained;1 ready tenant, unchanged inventory0024/finance0017, runtime receipt SELECT/INSERT without any column UPDATE and all three native stock fences enabled. No schema/grant/operational source command, legacy edits/deletions, inventory refresh, legacy database access, push or remote change. STATUS records transfer_cost_review and remaining parent/cutover/official blockers; only standalone_receipt_boundary done.

Runtime2026-11-19 (T229): `docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web` and `pwsh -NoProfile -File rebuild/.tools/deploy-transfer-review.ps1` exited0. Code-only refresh preserved actual127.0.0.1:8100 binding/volume; verify-runtime and container_smoke passed runtime-only least-privilege web, live/ready/invalid-host/login and detached crypto diagnostics. Metadata-only admin read:1 ready tenant, unchanged inventory0024/finance0017, receipt SELECT/INSERT without any-column UPDATE, three native stock fences enabled. No migration/grant/operational source command or user-data seed. `docker port optics-rebuild-web-1 8100/tcp` and health metadata returned127.0.0.1:8100/healthy. Provider/fiscal certification and whole-app acceptance are not inferred.

Final local audit2026-11-19 (T229/T230): `pwsh -NoProfile -File scripts/check-rebuild.ps1` passed plan/dependency/evidence/cleanup and negative state boundaries; `pwsh -NoProfile -File scripts/check-discovery.ps1` passed781 legacy classifications/10 source-linked specifications/6 static boundaries. `python -m py_compile rebuild/inventory/transfer_cost.py rebuild/inventory_tests/test_transfer_cost.py`, `git diff --check`, `git diff --cached --check` and `python rebuild/.tools/check_staged_audit.py` passed12 intended rebuild/docs files, no ignored artifacts or local secret values. Exact owned QA ID4a15de8d85c290873166c89b8f1d4b16eb502a757ff604323038a58e36d9ee3f, name optics-rebuild-portable-pg-20261114 and label optics-rebuild.qa=business-delivery-plan-20261117 verified immediately before stopping only that container. User web remains127.0.0.1:8100/healthy; volume retained. No legacy edits/deletions, inventory refresh, legacy DB access, push or remote changes. STATUS records next transfer_accounting_contract and unresolved full-writer/count/purchase/production/composed cutover/provider/fiscal/hosted gates; parent events/book/M05/R11 stay in_progress.

Runtime2026-11-19 (T232): `docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web` and `pwsh -NoProfile -File rebuild/.tools/deploy-transfer-contract.ps1` exited0. Code-only refresh preserved actual127.0.0.1:8100 binding/volume/schema/grants; verify-runtime/container_smoke passed non-root runtime-only web, live/ready/invalid-host/login and detached crypto diagnostics. Metadata-only admin read:1 ready tenant, unchanged inventory0024/finance0017, receipt SELECT/INSERT without any-column UPDATE and three native stock fences enabled. No migration/grant/operational source/seed command or new UI/authenticated business acceptance.

Final local audit2026-11-19 (T232): `pwsh -NoProfile -File scripts/check-rebuild.ps1` passed state/dependency/evidence/cleanup and negative boundary controls; `pwsh -NoProfile -File scripts/check-discovery.ps1` passed781 legacy classifications/10 source-linked specifications/6 static boundaries. `python -m py_compile rebuild/inventory/transfer_accounting.py rebuild/inventory_tests/test_transfer_accounting.py`, `git diff --check`, `git diff --cached --check` and `python rebuild/.tools/check_staged_audit.py` passed13 intended rebuild/docs files with no ignored artifacts or local secret values. Verified exact QA ID4a15de8d85c290873166c89b8f1d4b16eb502a757ff604323038a58e36d9ee3f/name/optics-rebuild.qa=business-delivery-plan-20261117 immediately before stopping only owned disposable PostgreSQL. User web8100 healthy and volume retained. No legacy edits/deletions, inventory refresh, legacy DB access, push or remote changes. STATUS records next transfer_accounting_setup; source/writer/count/purchase/production/composed cutover/provider/fiscal/hosted gates and parent events/book/M05/R11 remain open.

Runtime2026-11-19 (T235/T236): `docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web` and `pwsh -NoProfile -File rebuild/.tools/deploy-transfer-setup.ps1` exited0. Applied `pdm run migrate-all` and `pdm run configure-runtime`, retained actual binding127.0.0.1:8100 and existing independent volume, then verify-runtime/container_smoke passed runtime-only non-root web/live/ready/invalid-host/login/detached crypto diagnostics. Metadata-only admin read:1 ready tenant, inventory0025/finance0017, config SELECT/INSERT only with no UPDATE/DELETE/TRUNCATE/column UPDATE, six new guards and three stock fences enabled. Migration creates no account/config/source/seed or financial/stock posting. No new UI/authenticated business or official/provider acceptance. Transport reset during waiting; inspected completed log/metadata and original successful session rather than repeat deployment.

Final local audit2026-11-19 (T235/T236): `pwsh -NoProfile -File scripts/check-rebuild.ps1` passed plan/dependency/evidence/cleanup and negative state boundaries; `pwsh -NoProfile -File scripts/check-discovery.ps1` passed781 tracked legacy classifications/10 source-linked specifications/6 static boundaries. Final `pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration makemigrations --check --dry-run` returned0/No changes detected. Python py_compile of changed services/models/migration/tests, `git diff --check`, `git diff --cached --check` and `python rebuild/.tools/check_staged_audit.py` passed19 intended rebuild/docs files, no ignored artifacts or local secret values. Exact QA container ID4a15de8d85c290873166c89b8f1d4b16eb502a757ff604323038a58e36d9ee3f/name/optics-rebuild.qa=business-delivery-plan-20261117 verified immediately before stopping only owned disposable PostgreSQL; stopped state confirmed. User web binding127.0.0.1:8100/healthy confirmed, prior volume retained. No legacy edits/deletions, inventory refresh, legacy DB access, push or remote change. STATUS records next transfer_cost_source full typed paired writer/correction acceptance and unresolved count/purchase/production/composed cutover/fiscal/provider/hosted gates; parent events/book/M05/R11 remains in_progress.

Runtime2026-11-19 (T237/T238/T239): `docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web` and `pwsh -NoProfile -File rebuild/.tools/deploy-transfer-storage.ps1` exited0. `pdm run migrate-all` applied inventory0026 with finance0017 unchanged, followed by `pdm run configure-runtime`. Preserved actual127.0.0.1:8100 binding/existing volume; verify-runtime/container_smoke passed runtime-only non-root web/live/ready/invalid-host/login/detached crypto diagnostics. Metadata-only admin read:1 ready tenant, two new transfer tables SELECT only with no table or column INSERT/UPDATE and no DELETE/TRUNCATE, four source-storage gates plus existing setup/stock fences enabled. No new source/config/account/seed data command, public UI/HTTP writer or authenticated business acceptance. No real transfer financial/stock effects or provider/fiscal acceptance inferred from schema/runtime health.

Final local audit2026-11-19 (T237/T238/T239): `pwsh -NoProfile -File scripts/check-rebuild.ps1` passed plan/dependency/evidence/cleanup and negative completion controls; `pwsh -NoProfile -File scripts/check-discovery.ps1` passed781 tracked legacy classifications/10 source-linked specifications/6 static boundaries. Final `pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration makemigrations --check --dry-run` returned0/No changes detected. Python py_compile of models/migration/roles and new/updated tests, `git diff --check`, `git diff --cached --check` and `python rebuild/.tools/check_staged_audit.py` passed18 intended rebuild/docs files, no ignored artifacts or local secret values. Exact disposable QA ID4a15de8d85c290873166c89b8f1d4b16eb502a757ff604323038a58e36d9ee3f/name/optics-rebuild.qa=business-delivery-plan-20261117 verified immediately before stopping only owned PostgreSQL; stopped state confirmed. User web127.0.0.1:8100/healthy and existing volume retained. No legacy edits/deletions, inventory refresh, legacy DB access, push or remote change. Only child transfer_cost_storage done; next transfer_cost_atomic_writer pending and parent transfer_cost_source/events/book/M05/R11 remains in_progress. Full paired physical/value/financial writer/correction/capacity/concurrency/public cutover/provider/fiscal/hosted gates remain open.

Runtime2026-11-19 (T240): `docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web` and `pwsh -NoProfile -File rebuild/.tools/deploy-transfer-preparation.ps1` exited0. Code-only refresh retained actual127.0.0.1:8100/volume/schema/grants; no migrate-all, configure-runtime or operational source/config/seed command. verify-runtime/container_smoke passed runtime-only non-root web/live/ready/invalid-host/login/detached crypto diagnostics; metadata-only admin read:1 ready tenant, inventory0026/finance0017, paired source tables SELECT only/no column writes, four storage gates and existing config/stock fences enabled. No new UI/authenticated business or actual transfer/fiscal/provider acceptance.

Final local audit2026-11-19 (T240): `pwsh -NoProfile -File scripts/check-rebuild.ps1` passed plan/dependency/evidence/cleanup and negative completion controls; `pwsh -NoProfile -File scripts/check-discovery.ps1` passed781 legacy classifications/10 specifications/6 static boundaries. `pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration makemigrations --check --dry-run` exited0/No changes detected. Python py_compile of changed helper/private preparation/tests, `git diff --check`, `git diff --cached --check` and `python rebuild/.tools/check_staged_audit.py` passed14 intended rebuild/docs files, no ignored artifacts or local secret values. Exact disposable QA ID4a15de8d85c290873166c89b8f1d4b16eb502a757ff604323038a58e36d9ee3f/name/optics-rebuild.qa=business-delivery-plan-20261117 verified immediately before stopping only owned PostgreSQL; stopped state confirmed. Main user web127.0.0.1:8100/healthy and prior volume retained. No migration/grant/operational source/config/seed command, legacy edits/deletions, inventory refresh, legacy DB access, push or remote change. Only nested transfer_command_preparation done; transfer_cost_atomic_writer and parent transfer_cost_source/events/book/M05/R11 remain in_progress. Next full typed native paired completion/actual writer/recovery/saved correction/shared capacity/runtime/concurrency/history acceptance; storage/preparation does not close those or public/fiscal/provider/hosted gates.

## T241 | failed
Task: R11
Step: R11-M05 transfer_cost_atomic_writer, ADR0098 (in progress)
Date: 2026-11-20
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_transfer_posting.TransferPostingTests --verbosity 2 --noinput --failfast
Result: 1 attempted in12.508s, migration failed with PL/pgSQL CASE expression syntax at tracking-count IF; no business command ran. Disposable owned PostgreSQL only; runtime8100/schema/grants unchanged.

## T242 | failed
Task: R11
Step: R11-M05 transfer_cost_atomic_writer, ADR0098 (in progress)
Date: 2026-11-20
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_transfer_posting.TransferPostingTests --verbosity 1 --noinput --failfast
Result: 1 attempted in12.514s, migration failed at unparenthesized CASE in journal-number IF; no business command ran. Disposable owned PostgreSQL only; runtime8100/schema/grants unchanged.

## T243 | failed
Task: R11
Step: R11-M05 transfer_cost_atomic_writer, ADR0098 (in progress)
Date: 2026-11-20
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_transfer_posting.TransferPostingTests --verbosity 1 --noinput --failfast
Result: 1 attempted in27.019s; existing opening setup exposed a local record/SQL alias collision in finance_gate_transfer_family before transfer posting. Renamed SQL alias; no acceptance. Disposable owned PostgreSQL only; runtime8100/schema/grants unchanged.

## T244 | passed
Task: R11
Step: R11-M05 transfer_cost_atomic_writer, ADR0098 (in progress)
Date: 2026-11-20
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_transfer_posting.TransferPostingTests --verbosity 1 --noinput --failfast
Result: 1 actual PostgreSQL case in29.036s passed forward paired posting, actor-bound replay, company value conservation and saved-cost full correction. This single path is preliminary evidence only; full writer acceptance remains open. Disposable owned PostgreSQL only; runtime8100/schema/grants unchanged.

## T245 | failed
Task: R11
Step: R11-M05 transfer_cost_atomic_writer, ADR0098 (in progress)
Date: 2026-11-20
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_transfer_posting.TransferPostingTests inventory_tests.test_transfer_storage.TransferStorageTests --verbosity 2 --noinput --failfast
Result: 11 selected/3 attempted in90.966s;2 passed and clerk revocation assertion failed because baseline included the legitimate revocation audit. Moved baseline after revocation; application authorization already denied replay. Disposable owned PostgreSQL only; runtime8100/schema/grants unchanged.

## T246 | failed
Task: R11
Step: R11-M05 transfer_cost_atomic_writer, ADR0098 (in progress)
Date: 2026-11-20
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_transfer_posting.TransferPostingTests inventory_tests.test_transfer_storage.TransferStorageTests inventory_tests.test_transfer_preparation.TransferPreparationTests --verbosity 2 --noinput --failfast
Result: 23 selected/7 attempted in202.696s;6 passed, tracked fixture used piece instead of required box for contact lenses. Corrected fixture unit. Prior partial results are not full acceptance. Disposable owned PostgreSQL only; runtime8100/schema/grants unchanged.

## T247 | failed
Task: R11
Step: R11-M05 transfer_cost_atomic_writer, ADR0098 (in progress)
Date: 2026-11-20
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_transfer_posting.TransferPostingTests inventory_tests.test_transfer_storage.TransferStorageTests inventory_tests.test_transfer_preparation.TransferPreparationTests --verbosity 2 --noinput --failfast
Result:30 selected/8 attempted in241.696s;7 passed, mixed source test wrongly tried releasing a fully consumed hold after saved issue correction (existing policy returns issued quantity to available and increases released, not held). Transfer/issue and both saved corrections succeeded; replace invalid release with accepted zero-held cancellation to exercise final shared version slot. Native guards also strengthened to bind saved correction asset/config and actual catalog command snapshots. Disposable PostgreSQL only; no full acceptance or runtime update.

## T248 | failed
Task: R11
Step: R11-M05 transfer_cost_atomic_writer, ADR0098 (in progress)
Date: 2026-11-20
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_transfer_posting.TransferPostingTests inventory_tests.test_transfer_storage.TransferStorageTests inventory_tests.test_transfer_preparation.TransferPreparationTests --verbosity 2 --noinput
Result:30 actual PostgreSQL cases in920.730s;29 passed/1 error. The exact last reversible physical-version pair exposed double-counted forward version headroom in fresh group validation: version was pre-incremented while extra=2 already counted forward+inverse. Pass current versions to the shared budget; retain extra2 for forward and extra0 for saved correction consuming its original claim. Add opposite no-inverse-space rejection proof. Full current31-case rerun T249 required; prior partial successes (including saved correction/archive/runtime/tracking/SQL/migrations) do not close parent. Production runtime8100 still unchanged.

## T249 | passed
Task: R11
Step: R11-M05 transfer_cost_atomic_writer, ADR0098 (full acceptance pending current history guard regression)
Date: 2026-11-20
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_transfer_posting.TransferPostingTests inventory_tests.test_transfer_storage.TransferStorageTests inventory_tests.test_transfer_preparation.TransferPreparationTests --verbosity 2 --noinput
Result:31 actual PostgreSQL cases passed in977.779s (16 new writer cases,6 retained storage,9 retained preparation). Exact final reversible physical slots and opposite no-inverse-space denial passed after budget correction. Actual forward/zero/partial/full/different maps/branch trial balances, saved corrections after average/config/catalog changes and retirement/closed-period replay, tracked lot births/existing lot/same serial, restricted runtime, paired rollback/missing journal/audit/forged plan, native immutable group/leg, old-unvalued denial and independent key/version/correction races passed. Retained additive/lossy storage controls, source constraints and preparation current scope/resource locks also passed. Subsequent review added permanent StockOperation and late movement/financial-operation history protection under AccessLock and archive SQL probes; final current43-case T250 must pass before source closure/deployment. This is not full-app/cutover/production/provider/fiscal/hosted acceptance; runtime8100 remains unchanged.

## T250 | failed
Task: R11
Step: R11-M05 transfer_cost_atomic_writer, ADR0098 (current source passes; affected migration controls require correction)
Date: 2026-11-20
Command: pwsh -NoProfile -File rebuild/.tools/run-transfer-regression.ps1
Result:43 actual PostgreSQL cases in1359.427s;41 passed/2 errors. All16 current writer cases passed, including permanent StockOperation/StockMovement/JournalOperation history fences, actual actor-bound inverse replay and archive late append/mutation denials.25 retained controls individually passed; the two old issue/delivery downgrade probes correctly refused history loss at their protected stages, but then reused current CostValueEvent models against the temporarily older schema (UndefinedColumn transfer_id). Add finally restoration to all current graph leaves before current model/service reads; explicitly retain original protected-stage migration checks. Apply same harness fix to affected return downgrade probe and execute it too. No production posting code changed for this correction. T251 rechecks all16 writer cases (with strengthened accountant/SQL readonly archive scope) and3 affected issue/delivery/return migration controls. T250 remains an overall failed run, not a clean full-suite or deployment result.
Selection: all inventory_tests.test_transfer_posting.TransferPostingTests (16 cases), plus the following27 retained cases:
- inventory_tests.test_issue_posting.ValuedIssuePostingTests.test_actual_issue_cogs_correction_replay_and_retirement
- inventory_tests.test_issue_posting.ValuedIssuePostingTests.test_two_actual_partial_issues_exhaust_and_restore_saved_different_averages
- inventory_tests.test_issue_posting.ValuedIssuePostingTests.test_faults_missing_journal_native_after_seal_rollback_and_same_key_retry
- inventory_tests.test_issue_posting.ValuedIssuePostingTests.test_native_forged_plan_line_and_direct_pool_or_source_mutation_denied
- inventory_tests.test_issue_posting.ValuedIssuePostingTests.test_restricted_runtime_positive_issue_correction_and_immutable_history
- inventory_tests.test_issue_posting.ValuedIssuePostingTests.test_independent_same_key_competing_version_and_correction_exactly_once
- inventory_tests.test_issue_posting.ValuedIssuePostingTests.test_lossy_issue_and_financial_downgrade_refused_before_guard_removal
- inventory_tests.test_issue_posting.ValuedIssuePostingTests.test_decimal_context_and_archive_without_current_stock_catalog_queries
- inventory_tests.test_issue_posting.ValuedIssuePostingTests.test_safe_upgrade_roundtrip_preserves_existing_neutral_source_and_public_absence
- inventory_tests.test_issue_posting.ValuedIssuePostingTests.test_actual_lot_serial_expiry_and_inactive_saved_correction
- inventory_tests.test_issue_posting.MixedIssueDeliveryReturnTests.test_issue_delivery_return_and_all_saved_corrections_use_last_physical_slots
- inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests.test_real_cashier_delivery_and_exact_saved_cost_correction_reconcile
- inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests.test_restricted_runtime_positive_post_and_correction_immutable_cost_and_no_generic_je_reverse
- inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests.test_real_valued_history_blocks_lossy_downgrade_and_late_sql_changes
- inventory_tests.test_return_posting.ValuedReturnPostingTests.test_actual_return_refund_asset_cogs_and_exact_correction_reconcile
- inventory_tests.test_return_posting.ValuedReturnPostingTests.test_runtime_positive_and_permanent_immutable_source_history
- inventory_tests.test_return_posting.ValuedReturnPostingTests.test_archived_retired_source_with_readonly_role_denied_current_stock_catalog
- inventory_tests.test_book_lifecycle.CurrentBookLifecycleTests.test_admit_after_actual_issue_then_correct_and_retire_original_sources_once
- inventory_tests.test_book_lifecycle.CurrentBookLifecycleTests.test_restricted_runtime_current_admission_retirement_and_direct_pool_edit_denied
- inventory_tests.test_reservation_workflow.ReservationWorkflowTests.test_cashier_confirm_cancel_binds_real_parent_and_hold_without_stock_or_cost_grants
- inventory_tests.test_reservation_workflow.ReservationWorkflowTests.test_restricted_runtime_and_archive_denied_current_stock_catalog
- finance_tests.test_journals.JournalTests.test_unbalanced_revision_then_balanced_posting_and_frozen_account_snapshot
- finance_tests.test_journals.JournalTests.test_concurrent_post_same_key_and_different_keys_post_once
- finance_tests.test_journals.JournalTests.test_runtime_executes_complete_posting_and_reversal_but_cannot_mutate_history
- inventory_tests.test_transfer_setup.TransferSetupTests.test_strict_inputs_global_cost_maps_cash_tree_and_version_fail_closed
- inventory_tests.test_transfer_setup.TransferSetupTests.test_positive_restricted_runtime_append_and_negative_sql_mutations
- inventory_tests.test_transfer_cost.TransferCostReviewTests.test_actual_old_unvalued_transfer_is_not_costed_and_generic_new_transfer_stays_fenced

## T251 | passed
Task: R11
Step: R11-M05 transfer_cost_atomic_writer / transfer_cost_source, ADR0098
Date: 2026-11-20
Command: pwsh -NoProfile -File rebuild/.tools/run-transfer-final-controls.ps1
Command expansion: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_transfer_posting.TransferPostingTests inventory_tests.test_issue_posting.ValuedIssuePostingTests.test_lossy_issue_and_financial_downgrade_refused_before_guard_removal inventory_tests.test_delivery_posting.ValuedDeliveryPostingTests.test_real_valued_history_blocks_lossy_downgrade_and_late_sql_changes inventory_tests.test_return_posting.ValuedReturnPostingTests.test_lossy_source_or_financial_downgrade_refuses_before_guard_removal --verbosity 2 --noinput
Result:19 actual PostgreSQL cases passed in607.758s: all16 current new writer cases plus3 retained issue/delivery/return downgrade controls. Current native permanent header/movement/financial-operation fences, shared AccessLock, typed paired completion, zero/nonzero/same/different maps, full/partial/saved corrections, live BOTH-branch scope before recovery, stock clerk no financial grants/cost DTO, inverse and forward replay, conflicting/stale intents, rollback on either side, missing required records/forged plan, actual lot birth/existing lot/same serial, runtime least privileges, independent same-key/competing-version/source-once correction and shared last-slot protection passed. Real archives reject late edits/appends even to an unvalued third branch. Actual accountant without stock.read and restricted SQL role denied SELECT on current balances/positions/reservations/catalog successfully reconciled saved transfer history after retirement, account/config/catalog changes and closed period; no new broader reader privilege. Migration probes now restore all current graph leaves before current model/service use, retain original protected-stage assertions, preserve actual source history and refuse loss before removal.
Coverage accounting:59 distinct related PostgreSQL cases now have successful individual results across T249/T250/T251:16 new writer and43 retained. T249 passed31 at its recorded stage; T250 passed41 individual cases but remains FAILED overall because of2 older migration harness errors; those2 were corrected and re-executed here, with the affected return migration probe added. Current16 writer cases are all re-executed here, including strengthened archive permission proof. Repeats and T244 are excluded from the distinct total. This is targeted incremental verification, NOT a clean whole-app/full-CI or production-load/composed cutover/provider/fiscal result. No legacy database or source reset used.
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration makemigrations --check --dry-run --noinput
Result: exit0, No changes detected. Current Python compilation of18 changed application/migration/test files passed. Main image build succeeded; local deployment/metadata and required root checks are recorded separately below.

Runtime2026-11-20 (T251): `docker compose --env-file rebuild/.env -f rebuild/compose.yaml build web` and `pwsh -NoProfile -File rebuild/.tools/deploy-transfer-posting.ps1` exited0. Additive inventory0027/0028 and finance0018 applied via `pdm run migrate-all`; `pdm run configure-runtime` installed constrained grants. Existing127.0.0.1:8100 binding and independent volume retained. `pdm run verify-runtime` and `pdm run python -m scripts.container_smoke` passed non-root/runtime-only/no schema creation or directory write, live/ready/invalid-host/login and detached crypto diagnostics (no issuer trust or issuance authority). Metadata-only admin checks:1 ready tenant; inventory0028/finance0018; paired source SELECT/INSERT and group sealed-only column UPDATE, no table UPDATE/DELETE/TRUNCATE or leg column UPDATE; native completion/storage/operation-history functions and exact EXECUTE, existing setup/stock gates enabled. No operational source/config/seed command, no authenticated business UI or public valued/fiscal/provider activation inferred. `docker inspect --format '{{.State.Health.Status}}' optics-rebuild-web-1` returned healthy; `docker port optics-rebuild-web-1 8100/tcp` returned127.0.0.1:8100.

Final local checks2026-11-20 (T249/T251): `pwsh -NoProfile -File scripts/check-rebuild.ps1` passed plan/dependency/evidence/cleanup and negative state controls; its existing depth10 serialization warnings are retained in the local log. `pwsh -NoProfile -File scripts/check-discovery.ps1` passed781 tracked legacy classifications/10 source-linked specifications/6 static boundaries. Verified exact QA container ID4a15de8d85c290873166c89b8f1d4b16eb502a757ff604323038a58e36d9ee3f and optics-rebuild.qa=business-delivery-plan-20261117 before stopping ONLY optics-rebuild-portable-pg-20261114 after tests. User web remains healthy/127.0.0.1:8100. No legacy edits/deletions, inventory refresh, legacy DB access, push or remote changes. STATUS closes only private transfer source/writer, records next count_cost_review/count_cost_source and unfinished parent/cutover/production/provider/fiscal/hosted work.

Staged audit2026-11-20: `git diff --check`, `git diff --cached --check` and `python rebuild/.tools/check_staged_audit.py` passed27 intended rebuild/docs files with no ignored artifacts or local secret values. Parsed successful test identifiers from T249/T250/T251 confirm exactly59 distinct cases, with failed-run status and corrected probes retained. Local commit only on codex/r03-foundation; no push/remotes changed.

## T252 | failed
Task: R11
Step: R11-M05 count_cost_review, ADR0099 (not accepted)
Date: 2026-11-20
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_count_cost.CountCostReviewTests --verbosity 2 --noinput
Result:8 actual PostgreSQL cases in228.953s;7 passed/1 fixture error. Unknown-pool frame fixture lacked mandatory optical specifications (color/eye_size/bridge/temple), so it never reached the review. Use sanitized FRAME fixture. Current review was also separated from delivery COGS context to validate only the inventory asset/current period, explicitly not treating COGS as a gain/loss account; add unrelated disabled-COGS control, explicit known-zero/redaction test, tracked aggregate/expiry checks and canonical halalah delta naming. Full current9 new cases plus3 retained controls required in T253. No schema/grant/write/UI change or runtime deployment acceptance from this failed run.

## T253 | passed
Task: R11
Step: R11-M05 count_cost_review, ADR0099 (readiness hardening recheck pending)
Date: 2026-11-20
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_count_cost.CountCostReviewTests inventory_tests.test_operations.OperationTests.test_counts_increase_decrease_zero_and_unchanged_readings inventory_tests.test_operations.OperationTests.test_permissions_cover_both_branches_count_is_manager_and_replay_rechecks inventory_tests.test_transfer_posting.TransferPostingTests.test_actual_pair_replay_and_saved_cost_correction --verbosity 2 --noinput
Result:12 actual PostgreSQL cases passed in355.404s:9 new count-review and3 retained actual count/permission/valued-transfer controls. Real loss/residual/exhaustion, gain explicit canonical total/explanation/zero, no-change non-revaluation, known-zero versus unknown pool, strict/stale snapshots/versions, reservation protection, lot-local delta against whole variant average and tracked aggregate/serial/expiry, inactive asset/closed period and unrelated disabled COGS behavior, manager redaction/current revocation/company scope, restricted SELECT-only SQL role plus AccessLock UPDATE, old unvalued correction denial and frozen generic valued count/no effects proved. Before acceptance, readiness API hardened to accept physical inputs only and perform no gain valuation, preventing acquisition-capacity errors from exposing hidden pool values. Current9-case T254 recheck required; repeats excluded from distinct12 count. No schema/grant/posting/public UI or provider/fiscal activation.

## T254 | passed
Task: R11
Step: R11-M05 count_cost_review, ADR0099 (accepted)
Date: 2026-11-21
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_count_cost.CountCostReviewTests --verbosity 2 --noinput
Result: 9 actual PostgreSQL cases passed in 264.363s. All 9 CountCostReviewTests passed: actual loss/exhaustion/gain/zero/unchanged, strict input/unknown-gain/stale-snapshot/version rejection, reserved stock loss denial and old snapshot invalidation, manager redaction/current revocation/other-company/no-financial-grants, old unvalued count no saved correction and generic valued count closed, restricted SELECT-only SQL role, tracked position delta against whole variant average with lot/serial/expiry, closed period/inactive account/unknown pool denial, known zero pool and readiness errors without cost disclosure. All 9 cases previously passed in T253 (12-case run with retained controls); T254 is the full 9-case targeted recheck required before acceptance. No schema/grant/HTTP change. count_cost_review accepted; count_cost_source remains pending.
Log: rebuild/.tools/count-cost-T254.log

## T255 | passed
Task: R11
Step: R11-M05 count_cost_review smoke test, ADR0099
Date: 2026-11-21
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_count_cost.CountCostReviewTests.test_actual_loss_exhaustion_gain_zero_unchanged_and_no_effects --verbosity 2 --noinput
Result: 1 actual PostgreSQL case passed in 27.199s. Smoke recheck on actual loss, exhaustion, gain, zero, and unchanged readings in isolated PostgreSQL environment prior to writer implementation.
Log: rebuild/.tools/count-cost-T255.log

## T256 | passed
Task: R11
Step: R11-M05 count_cost_source, ADR0100
Date: 2026-11-23
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_count_posting --verbosity 2 --noinput
Result: 12 actual PostgreSQL cases passed in 622.042s. All 12 CountPostingTests passed: loss count posting with COGS/expense journal and moving average calculation; gain count posting with explicit acquisition cost and gain journal; unchanged count posting preserving balance version and no journal entry; zero count posting; strict input and version qualification rejection; stale snapshot and concurrent race rejection; reserved stock protection; lot, serial, and expiry tracking deltas against whole variant average; native trigger guard verification (inventory_guard_cost_pool, inventory_fence_opening_stock, inventory_assert_current_book, finance_validate_journal); deferred constraint trigger execution (inventory_value_event_complete, inventory_count_deferred) at pg_trigger_depth > 1; atomic rollback on failure; audit logging and operation history protection. No schema widening, no unvalued cost fabrication.

## T257 | passed
Task: R11
Step: R11-M05 count_cost_source / count_cost_review regression, ADR0100
Date: 2026-11-23
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_count_cost --verbosity 2 --noinput
Result: 9 actual PostgreSQL regression cases passed in 276.962s. Retained count cost review controls verified against updated models and database triggers: actual loss/exhaustion/gain/zero/unchanged, strict input/unknown-gain/stale-snapshot/version rejection, reserved stock loss denial and old snapshot invalidation, manager redaction/current revocation/other-company/no-financial-grants, old unvalued count no saved correction and generic valued count closed, restricted SELECT-only SQL role, tracked position delta against whole variant average with lot/serial/expiry, closed period/inactive account/unknown pool denial, known zero pool and readiness errors without cost disclosure. All 9 cases cleanly passed. Combined with T256 (12 cases), 21/21 distinct PostgreSQL test cases passed.

## T258 | passed
Task: R11
Step: R11-M05 valued_stock_and_sales_adapters, ADR0101
Date: 2026-11-23
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test inventory_tests.test_valued_adapters --verbosity 2 --noinput
Result: 6 actual PostgreSQL cases passed in 212.127s. All 6 valued adapter test cases passed:
- test_is_branch_valued_helper_lifecycle: Verified is_branch_valued helper across branch lifecycle (False before seeding, True after seeding CostEpoch, False after opening retirement).
- test_reservation_and_issue_adapters_lifecycle: Verified unified reservation hold, standalone issue consuming moving average, exact saved-cost reversal of issue, and partial release and cancellation via reserve_valued_stock, issue_valued_stock, reverse_valued_issue, release_valued_stock, cancel_valued_stock, reconciling source_match, pool_match, and ledger_match via epoch_detail.
- test_transfer_adapter_lifecycle_and_exact_saved_reversal: Verified paired branch transfer posting and exact saved-cost reversal via transfer_valued_stock and reverse_valued_transfer, maintaining quantity conservation and dual-branch ledger reconciliation.
- test_count_adapter_lifecycle_gain_loss_unchanged_and_reversal: Verified physical count variance posting (loss, gain with explicit acquisition value, unchanged reading) and exact saved-cost reversals via count_valued_stock and reverse_valued_count. Expanded epoch_detail in cost_book.py to recognize cost_count events and reconcile ledger_net.
- test_sales_delivery_and_return_adapters: Verified sales delivery and customer return adapters via deliver_valued_sale, post_valued_return, reverse_valued_return, and reverse_valued_delivery, reconciling source_match, pool_match, and ledger_match across full cycle.
- test_generic_routes_stay_strictly_fenced: Proved unadapted generic public routes (post_operation for transfer, change_reservation for issue, receive_matrix) continue to fail closed with IntegrityError via database trigger inventory_fence_opening_stock on valued branches (no freeze release yet per milestone 6 cutover requirements).
Retained regression checks verified:
- test_actual_pair_replay_and_saved_cost_correction & test_issue_delivery_return_and_all_saved_corrections_use_last_physical_slots (2 cases passed in 67.117s).
- inventory_tests.test_count_posting (12 cases passed in 399.707s).
Combined verification proved zero regressions across transfer, count, issue, and return cost sources.

## T259 | passed
Task: R11
Step: R11-M05 combined_purchase_posting, ADR0102
Date: 2026-11-24
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test purchasing_tests.test_posting --verbosity 2 --noinput
Result: 8 actual PostgreSQL cases passed in 403.345s. All 8 CombinedPurchasePostingTests passed:
- test_combined_purchase_positive_posting: Verified atomic combined purchase posting creating immutable PurchaseInvoice and lines, physical stock receipt with tracking (contact lens lot and expiry, device serial number), moving average cost pool increase with automatic empty coverage admission, and mathematically balanced double-entry financial journal entry (Debit Inventory Asset, Debit Input VAT, Credit Supplier Payable).
- test_idempotency_and_cancelled_draft_rejection: Verified exact replay idempotency returning the same PurchaseInvoice instance for matching operation key and payload digest, closed failure on payload mismatch, and fail-closed rejection of cancelled purchase drafts.
- test_normalized_reference_duplicate_rejection: Verified NFKC normalized reference uniqueness per supplier (rejecting whitespace and casing variations across identical supplier invoices, while allowing same reference across distinct suppliers).
- test_purchase_detail_structure: Verified structured read-only purchase detail endpoint displaying invoice header, line totals, VAT recovery bases, physical lots/serials, reversing capability, and journal breakdown.
- test_reversal_rejected_when_stock_insufficient: Verified fail-closed refusal of purchase reversal when available stock is insufficient (using reserve_valued_stock to hold physical stock).
- test_saved_cost_reversal_and_clean_book_reconciliation: Verified exact saved-cost reversal (reverse_combined_purchase) creating reversing PurchaseInvoice and swapping journal entry debit/credit lines, reducing stock and cost pool quantities/values by the exact original acquisition amounts, protecting against double reversal and reversing a reversal, and reconciling epoch_detail (source_match, pool_match, ledger_match).
- test_unresolved_tax_basis_pending_rejection: Verified strict rejection of drafts with unresolved ('pending') VAT basis prior to posting.
- test_zero_total_sample_posting_and_reversal: Verified zero-total promotional vendor sample posting and reversal admitting stock and pool quantities with zero acquisition value and zero financial journal entry.
Retained regression checks verified:
- purchasing_tests.test_drafts: 13 cases passed in 365.049s.
- inventory_tests.test_valued_adapters: 6 cases passed in 212.199s.
- inventory_tests.test_count_posting: 12 cases passed in 402.140s.
Combined verification across 39 PostgreSQL test cases proved zero regressions and complete lifecycle integrity for combined purchase posting and reversal.

## T260 | passed
Task: R11
Step: R11-M05 purchase_posting_workspace, ADR0103
Date: 2026-11-25
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run manage-migration test purchasing_tests.test_workspace --verbosity 2 --noinput
Result: 15 actual PostgreSQL cases passed in 531.148s (7 new / 8 retained). All PurchasePostingWorkspaceTests and PurchaseWorkspaceTests passed:
- test_post_purchase_positive_and_invoice_detail_view: Verified complete workspace lifecycle for posting purchase draft to immutable PurchaseInvoice, generating balanced double-entry journal entry, redirecting to structured invoice detail view, reflecting posted non-editable state across draft views, and filtering posted invoices in the listing.
- test_idempotent_post_replay_and_changed_reason_rejected: Verified exact idempotent replay returning 302 redirect to the same invoice for duplicate operation key, and fail-closed 422 rejection when replay attempts to alter the reason.
- test_stale_expected_version_and_cancelled_draft_rejected: Verified fail-closed 422 rejection when attempting to post with mismatched expected_version or posting a cancelled draft.
- test_reverse_purchase_and_reversal_invoice_detail: Verified full reversal workflow in workspace: posting purchase, reversing via UI form to create reversing PurchaseInvoice with swapped debit/credit entries, rendering reversal and reversed invoice detail views with proper badges and form hiding, and rejecting double-reversal and reversal-of-reversal attempts with 422.
- test_reversal_rejected_when_stock_insufficient: Verified fail-closed 422 rejection with clear Arabic error message when attempting to reverse a purchase whose physical stock has been reserved/depleted.
- test_permissions_and_unauthorized_access_denials: Verified role-based access control denying post and reverse actions to unauthorized roles (cashier 403), and preventing cross-branch invoice detail access (403).
- test_authenticated_csrf_for_post_and_reverse: Verified strict CSRF protection denying unauthenticated/missing-token POST requests (403) and permitting authenticated submissions with valid CSRF tokens for both post and reverse endpoints.
Retained workspace test suite checks verified:
- test_authenticated_csrf_for_save_add_preview_cancel_and_no_extra_effects
- test_cancel_required_confirmation_replay_after_disable_and_changed_intent_rejected
- test_create_add_preserves_inputs_edit_archived_read_and_authority_not_from_body
- test_invalid_amount_tracking_management_action_and_required_fields_never_save
- test_list_filters_paging_redaction_history_and_unknown_sources
- test_live_permissions_reader_no_stock_or_choices_tenant_and_owner_withdrawal
- test_live_preview_stamp_detects_stock_change_and_never_posts_or_reserves
- test_preview_expired_tampered_other_source_and_old_revision_stamps_rejected
Retained regression checks verified:
- purchasing_tests.test_posting: 8 cases passed.
- purchasing_tests.test_drafts: 13 cases passed.
Combined regression execution (21 cases) passed in 669.157s. Total 36 PostgreSQL cases verified zero regressions and complete workspace integrity for purchase posting and reversal.

Review2026-11-25: static inspection of HEAD1eef3c4 and pending ADR0104 routing; findings recorded in PLAN_AUDIT_2026-11-25.md. `docker ps -a --filter name=optics-rebuild-portable-pg --format ...` returned no disposable QA container. Business verification unavailable in this session; no PostgreSQL/HTTP/browser/cutover pass claimed. No runtime deploy, source edit, deletion, remote change or legacy database access. Prior evidence retained at original scope. Independent approval for each count variance recorded as binding user decision and cutover prerequisite.

Audit checks2026-11-25: `pwsh -NoProfile -File scripts/check-rebuild.ps1` exited0. `pwsh -NoProfile -File scripts/check-discovery.ps1` FAILED with Inventory is stale. Independent CSV/tracked-existing path set comparison found781 identical paths, zero absent/extra paths; remaining row/order/representation cause unresolved. No -RefreshInventory used. `git diff --check -- docs/rebuild` passed. These static results do not establish business acceptance.


## T261 | passed
Task: R11
Step: R11-M05 valued_cutover_acceptance corrective work, ADR0105
Date: 2026-11-25
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run python manage.py test inventory_tests.test_count_posting.ValuedCountPostingTests.test_actual_loss_posts_variance_and_reduces_pool_atomically --noinput --verbosity 1
Result: 1 PostgreSQL case passed in49.856s on the initial corrective snapshot. Proved real distinct recorder/approver loss posting and stock/pool/value/journal effects. Subsequent guard/UI/physical-only changes require their own final evidence; this is not the final-source or cutover acceptance.
Environment: newly created, synthetic-only PostgreSQL16-alpine container optics-rebuild-portable-pg-20261114, ID13f4674b01a5e31b947540755b491e565a7105ff68a88d2f1b6cb783c45b7570, purpose label optics.rebuild.purpose=synthetic-audit-20261125,512MB shm. Separate from optics-rebuild-db-1 and every legacy DB. PDM commands in the portable QA image; no SQLite/provider/CI/operational deployment.

## T262 | failed
Task: R11
Step: R11-M05 valued_cutover_acceptance first corrective integration attempt
Date: 2026-11-25
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run python manage.py test inventory_tests.test_count_approval inventory_tests.test_count_posting inventory_tests.test_cutover inventory_tests.test_valued_adapters --noinput --verbosity 2
Result: failed/unfinished, deliberately stopped after observed errors and retained count regression progress, before final-source reruns on separate QA engines. No complete-suite pass or complete case count claimed. Failures included invalid test_cutover receive_stock import (confirmed by a separate import control), missing runtime EXECUTE on inventory_check_purchase_value (actual PostgreSQL error), and an error in the unauthorized-reviewer test fixture. Corrections retained for subsequent tests. The attempted SIGINT did not stop the PDM child; the verified task-owned test container vibrant_hodgkin was stopped with docker stop --time 5. Local raw output retained in ignored rebuild/.tools/audit-suite-1.log; no operational container stopped.
Environment: same synthetic QA PG as T261. Later source changes are outside this attempt; old results are retained, not relabelled as acceptance.


## T263 | failed
Task: R11
Step: R11-M05 valued_cutover_acceptance corrective acceptance, ADR0104/ADR0105
Date: 2026-11-25
Command: pwsh -NoProfile -File rebuild/.tools/run-audit-qa.ps1 counts pdm run python manage.py test inventory_tests.test_count_approval inventory_tests.test_count_posting --noinput --verbosity 2
Result: Superseded/unfinished24-case attempt, not a pass. The HTTP fixture queried pool.balance after a client request had reset the tenant context; PostgreSQL reported relation inventory_stockbalance does not exist in public. Moved the fixture read before the client request; no application tenancy bypass was added. Task-owned test container dreamy_morse was stopped after observed approval progress to run the corrected controls. Raw local output: audit-counts.log.


## T264 | passed
Task: R11
Step: R11-M05 valued_cutover_acceptance corrective acceptance, ADR0104/ADR0105
Date: 2026-11-25
Command: pwsh -NoProfile -File rebuild/.tools/run-audit-qa.ps1 cutover pdm run python manage.py test inventory_tests.test_cutover inventory_tests.test_valued_adapters --noinput --verbosity 2
Result: 17 PostgreSQL cases passed in1639.379s on QA image97780cf8240efe09ce9e303a57d86e7213f501e638fa77ae07c2721a7a9ad852. Actual public reserve/release/cancel/issue/correction, transfer/tracked destination versions, count/independent approval/correction, delivery/return and receipt denial, saved-source/pool/ledger reconciliation, unvalued compatibility, typed replay after retirement, authorization before adapter reads, direct SQL denial and additive migration preservation. This precedes subsequent scope/list/tracking-HTML refinements; retained narrower evidence, not final all-source acceptance.


## T265 | passed
Task: R11
Step: R11-M05 valued_cutover_acceptance corrective acceptance, ADR0104/ADR0105
Date: 2026-11-25
Command: pwsh -NoProfile -File rebuild/.tools/run-audit-qa.ps1 operations pdm run python manage.py test inventory_tests.test_operations purchasing_tests.test_posting --noinput --verbosity 2
Result: 24 PostgreSQL cases passed in2195.740s on the same97780cf QA snapshot. Includes actual unvalued two-person count and correction, same-key/competing version concurrency, transfer balances, source/movement/audit rollback, live branch/tenant/CSRF controls, native/runtime immutability, conservative migration, and combined supplier invoice/receipt/value/payable/JE posting/correction including zero sample and unresolved tax denial. Later list-scope/query changes are separately rechecked below; no full-app/CI/production tax acceptance.


## T266 | passed
Task: R11
Step: R11-M05 valued_cutover_acceptance corrective acceptance, ADR0104/ADR0105
Date: 2026-11-25
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run python manage.py test inventory_tests.test_count_approval inventory_tests.test_cutover.PublicInventoryCutoverTests.test_http_transfer_requires_bound_review_and_csrf_before_posting inventory_tests.test_cutover.PublicInventoryCutoverTests.test_public_tracked_transfer_requires_reviewed_destination_position inventory_tests.test_cutover.PublicInventoryCutoverTests.test_reviewed_versions_source_family_replay_and_permission_before_adapter_reads inventory_tests.test_cutover.PublicInventoryCutoverTests.test_additive_approval_migration_preserves_existing_sources_without_fabrication inventory_tests.test_operations.OperationTests.test_unvalued_count_cannot_bypass_independent_approval inventory_tests.test_operations.OperationTests.test_database_constraints_and_runtime_immutability_allow_real_transfer_and_count inventory_tests.test_count_posting.ValuedCountPostingTests.test_correction_reversal_restores_saved_cost_and_reverses_journal inventory_tests.test_count_posting.ValuedCountPostingTests.test_zero_gain_explained_has_no_journal_entry --noinput --verbosity 2 --failfast
Result: 20 PostgreSQL cases passed in1787.131s on QA imagee0fa656f394c10379c07cc953b1253436c43e61def3d00c613c556d97cc124b2. Strengthened native request/source linkage, SQL missing/forged approver/history denial, actual restricted runtime, early and late audit failure rollback including JE/counter/audit, same-request and competing-request independent connections, matching self-recording, independent zero-value quantity correction, conservative/lossy migration, HTTP/CSRF request/approval and signed transfer review, stale/tracking/retired history. Subsequent scope/performance/tracking-HTML changes have their own controls below.


## T267 | failed
Task: R11
Step: R11-M05 valued_cutover_acceptance corrective acceptance, ADR0104/ADR0105
Date: 2026-11-25
Command: pwsh -NoProfile -File rebuild/.tools/run-audit-qa.ps1 counts pdm run python manage.py test inventory_tests.test_count_approval.IndependentCountApprovalTests.test_actual_http_request_and_independent_approval_enforce_csrf inventory_tests.test_count_approval.IndependentCountApprovalTests.test_actual_restricted_role_can_approve_but_not_rewrite_history inventory_tests.test_count_approval.IndependentCountApprovalTests.test_stock_only_reviewer_cannot_load_valued_source_or_cost_book inventory_tests.test_count_approval.IndependentCountApprovalTests.test_withdrawn_requester_and_unauthorized_reviewer_cannot_post_or_replay inventory_tests.test_count_approval.IndependentCountApprovalTests.test_matching_count_does_not_require_an_unrequested_second_person inventory_tests.test_count_approval.IndependentCountApprovalTests.test_zero_value_quantity_gain_requires_two_people_and_separate_correction_request inventory_tests.test_count_posting.ValuedCountPostingTests.test_correction_reversal_restores_saved_cost_and_reverses_journal inventory_tests.test_operations.OperationTests.test_operation_list_is_paginated_and_permissions_do_not_query_per_row inventory_tests.test_operations.OperationTests.test_unvalued_count_cannot_bypass_independent_approval inventory_tests.test_operations.OperationTests.test_database_constraints_and_runtime_immutability_allow_real_transfer_and_count --noinput --verbosity 2 --failfast
Result: Failed after8 cases in802.774s (7 passed,1 failure), image5bbf9bf2e7a7310f84b53b346975fd0d9c48b45258ba117c980cecdda89cf74c. The stock-only/withdrawal/runtime/HTTP controls passed; list query-budget case measured130 queries against unchanged limit<100. Fixed repeated authorization-state reads by resolving one fresh server-side state and deriving the read predicates once. No threshold weakening or global authorization cache; mutations still reauthorize under AccessLock. Both remaining cases and budget are rechecked below.


## T268 | passed
Task: R11
Step: R11-M05 valued_cutover_acceptance corrective acceptance, ADR0104/ADR0105
Date: 2026-11-25
Command: pwsh -NoProfile -File rebuild/.tools/run-audit-qa.ps1 cutover pdm run python manage.py test inventory_tests.test_operations.OperationTests.test_operation_list_is_paginated_and_permissions_do_not_query_per_row inventory_tests.test_cutover.PublicInventoryCutoverTests.test_tracked_html_transfer_count_and_independent_saved_cost_correction inventory_tests.test_count_posting.ValuedCountPostingTests.test_correction_reversal_restores_saved_cost_and_reverses_journal inventory_tests.test_count_approval.IndependentCountApprovalTests.test_zero_value_quantity_gain_requires_two_people_and_separate_correction_request inventory_tests.test_count_approval.IndependentCountApprovalTests.test_actual_http_request_and_independent_approval_enforce_csrf inventory_tests.test_count_approval.IndependentCountApprovalTests.test_stock_only_reviewer_cannot_load_valued_source_or_cost_book inventory_tests.test_cutover.PublicInventoryCutoverTests.test_http_transfer_requires_bound_review_and_csrf_before_posting inventory_tests.test_tracking.TrackingTests.test_lot_transfer_count_and_inverse_update_identity_and_aggregate inventory_tests.test_tracking.TrackingTests.test_serial_count_zero_one_and_later_count_invalidate_old_inverse inventory_tests.test_tracking.TrackingTests.test_database_constraints_and_runtime_identity_protection_with_real_workflows --noinput --verbosity 2 --failfast
Result: 10 PostgreSQL/HTTP cases passed in569.622s on image19449fc5ad8a64be4c4aa1a72e1658e1a0548528d1a380cac253733728069247. Budget<100 passed without changing threshold; real tracked HTML transfer/destination-position review, independent count and saved-cost correction reconcile the book. Plain transfer signature/CSRF, counted-position/serial0/1 and stale inverse, native/runtime identity guards and count/value/period/source effects passed. This includes corrected reversal before-quantity/current-period code. Later saved tracking-label/physical reversal projection and final hidden-current-branch controls are below.


## T269 | passed
Task: R11
Step: R11-M05 valued_cutover_acceptance corrective acceptance, ADR0104/ADR0105
Date: 2026-11-25
Command: pwsh -NoProfile -File rebuild/.tools/run-audit-qa.ps1 counts pdm run python manage.py test inventory_tests.test_cutover.PublicInventoryCutoverTests.test_tracked_html_transfer_count_and_independent_saved_cost_correction inventory_tests.test_tracking.TrackingTests.test_lot_transfer_count_and_inverse_update_identity_and_aggregate inventory_tests.test_count_approval.IndependentCountApprovalTests.test_actual_http_request_and_independent_approval_enforce_csrf inventory_tests.test_count_approval.IndependentCountApprovalTests.test_stock_only_reviewer_cannot_load_valued_source_or_cost_book --noinput --verbosity 2 --failfast
Result: 4 PostgreSQL/HTTP cases passed in210.661s on imaged7ee67aa2d0a36777d4ae07d1ae2b654d9018c94447e52e287eb9e429a30d280. Explicit tracked identity display, position-specific physical correction snapshot (not aggregate quantity), named variance account options, displayed zero-gain justification and independently authorized gain posting, stock-only hidden button/list/source denial and CSRF checked. This predates only the subsequent legacy-epoch denial and history-detail metadata scoping refinements.


## T270 | passed
Task: R11
Step: R11-M05 valued_cutover_acceptance corrective acceptance, ADR0104/ADR0105
Date: 2026-11-25
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run python manage.py test inventory_tests.test_count_approval.IndependentCountApprovalTests.test_pending_unvalued_correction_cannot_cross_a_new_valuation_epoch --noinput --verbosity 2 --failfast
Result: 1 PostgreSQL case passed in55.181s on imagec5a9c86dffc25469691c3bf66772aca5adcd451ef9d0fc613c7447c1fa6aa5db. A physical-only correction prepared before a new valued opening is explicitly denied without effects; the exact completed unvalued count still replays as history, with no fabricated CostCount or old cost.


## T271 | failed
Task: R11
Step: R11-M05 valued_cutover_acceptance corrective acceptance, ADR0104/ADR0105
Date: 2026-11-25
Command: pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run python manage.py test inventory_tests.test_tracking.TrackingTests.test_historical_transfer_detail_does_not_read_current_identity_in_hidden_branch inventory_tests.test_cutover.PublicInventoryCutoverTests.test_tracked_html_transfer_count_and_independent_saved_cost_correction --noinput --verbosity 2 --failfast
Result: Failed after1 case in34.714s (fixture error). The new history-detail fixture reused a serial object with its old branch before its second transfer; stock service correctly denied wrong branch identity. Refresh the synthetic object before the next transfer. No guard weakened; corrected final-source rerun T272.


## T272 | passed
Task: R11
Step: R11-M05 valued_cutover_acceptance corrective acceptance, ADR0104/ADR0105
Date: 2026-11-25
Command: pwsh -NoProfile -File rebuild/.tools/run-audit-qa.ps1 cutover pdm run python manage.py test inventory_tests.test_tracking.TrackingTests.test_historical_transfer_detail_does_not_read_current_identity_in_hidden_branch inventory_tests.test_cutover.PublicInventoryCutoverTests.test_tracked_html_transfer_count_and_independent_saved_cost_correction --noinput --verbosity 2 --failfast
Result: 2 PostgreSQL/HTTP cases passed in81.697s on final application/test imagefb5e1c6e9897e2597cf6860f879db2b0a24ec994811abe8ee0d52bbb8354e742. A user with historical transfer branch access A/B, but not current branch C, reads the saved document without selecting current identity quantities from C; captured SQL scopes identity metadata to authorized branches and only necessary columns. Complete tracked HTML transfer/count/independent correction and source/pool/ledger reconciliation revalidated on final source.


Corrective environment and limits2026-11-25: PostgreSQL16.16 x86_64 Linux-musl, Python3.12/PDM in disposable QA containers,512MB shm per engine. All data/credentials/domains synthetic. Three independent engines/databases ran concurrently, NEVER concurrent suites on the same DB: counts (9fbb9cd40d0b8be05eeeeb0fa091b2c3836c42b8fd1335be01ae38b0feb51957 / optics_rebuild_audit_counts), cutover (9160d5de0bec79e1e2dd92afa395a174e3b145b85d3f47bbb63dba9ba4774ec2 / optics_rebuild_audit_cutover), operations (b5a1df84036c85f191eb42d624e9df4a28e01f9138261a8101190d75b1a66aa3 / optics_rebuild_audit_operations); names optics-rebuild-audit-pg-<group>-20261125, label optics.rebuild.purpose=synthetic-audit-20261125. T261/T262/T266/T270/T271 use the separate portable engine13f4674... described above. Django test_* databases were created/reset/destroyed only on these owned disposable engines. Main optics-rebuild-db-1, its volume and every legacy database were untouched.

63 DISTINCT relevant PostgreSQL/HTTP cases passed across T264/T265/T266/T268/T269/T270/T272 (78 executions including reruns; do not add duplicates). Initial narrower T261 and failed/unfinished T262/T263/T267/T271 are excluded from this accepted distinct count. Source changed incrementally: exact source scopes and final affected rechecks are recorded above, not a fresh full-suite result. Existing synthetic sales fixtures retain their pre-existing fiscal-release isolation only; stock/value/refund/ledger effects are real. No hosted CI, I01-I20 rerun, browser/desktop/mobile/no-JS visual acceptance, production capacity/load, deployment, official tax/insurance validation or public operational cutover acceptance inferred. M05/R11 remain in_progress.

Final static controls2026-11-25 on imagefb5e1c6...: `pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run check` passed (no issues); `pwsh -NoProfile -File rebuild/.tools/run-portable-qa.ps1 pdm run migrations-check` passed (No changes detected). Finance posted-entry constraint expression was normalized to its persisted migration's associatively/commutatively identical Q tree; the equality control ran before replacement. No finance schema or constraint semantics changed. The final repository/discovery/diff checks are recorded with session completion below.


Session completion2026-11-25: `pwsh -NoProfile -File scripts/check-rebuild.ps1` passed, including its negative fixtures (existing depth10 serialization warnings occur in those fixture controls; actual STATUS JSON parses); `pwsh -NoProfile -File scripts/check-discovery.ps1` passed781 classified records,10 source-linked specifications,6 classification and4 inventory-comparison boundaries; `git diff --check` passed. Legacy-tree diff is empty. After final functional-source verification, only repository documentation and the stale prospective test-module evidence marker were corrected. No application logic changed after T272. Three verified synthetic audit-group PG containers were stopped with `docker stop --timeout 5` to release resources, without deleting their volumes; portable QA PG13f4674 remains available. Operational web/db remain unchanged and healthy. Next task and unresolved browser/composed/capacity gates recorded in STATUS.json; no push/remotes, legacy reset/database, operational deployment or fiscal/provider activation.


## T273 | passed
Task: R11
Step: R11-M05 valued_cutover_acceptance browser new-flow slice, ADR0104/ADR0105
Date: 2026-11-26
Command: pwsh -NoProfile -File rebuild/.tools/run-browser-cutover.ps1 pdm run python manage.py test browser_tests.test_valued_cutover_browser --noinput --verbosity 2 --failfast
Result: 2 real Chromium/PostgreSQL cases passed in65.150s: desktop1440 JavaScript-enabled and phone390 JavaScript-disabled. Three separate browser contexts prove recorder/approver separation and stock-only reader404 without private values. Native form interactions execute signed plain/tracked transfer review, stale count rejection without posting, fresh independently approved deficits and corrections, transfer reversals and explained zero-value quantity gain/correction. Final SQL verifies six count sources have distinct actual requesting/approving users, ten stock operations, original pool quantities/values restored, no zero-value JE, source_match/pool_match/ledger_match on both epochs, and no external browser requests.
Visual review: 16 workflow screenshots (8 desktop/8 phone), body width bounded by viewport and html dir=rtl asserted at captures; inspected both contact sheets. Actual original screenshots and desktop/phone contact sheets are retained locally under rebuild/.tools/ui-artifacts/cutover-browser-20261125/. No clipping observed in the captured primary workflows; this is not full accessibility certification.
Environment: existing synthetic portable PostgreSQL16.16 engine only; main/legacy databases and operational container untouched. PDM locked browser group installed in cached optics-rebuild-browser-qa image because the previous portable image lacked playwright; code overlay in optics-rebuild-browser-source:local. Runtime setup/download time is separate from65.150s test duration. Host Python lacked Pillow for contact-sheet composition; generated sheets with existing Pillow inside QA instead, without installing host dependencies. No application code or lock changes in this slice.
Limits: new flow acceptance only. Static review identified old direct self-post count expectations/selectors in retained test_inventory_browser/test_tracking_browser; not executed or declared passed here. Updating/running those affected cases is the next bounded slice. Browser gate/M05 remain in_progress; no capacity/load/full-suite/hosted CI/deployment/fiscal/provider acceptance.

T273 runtime pin: Playwright1.64.1 / Chromium156.0.8078.4 (v1248); source imagee3c5898aa8abc80cfea2740f64449234f45d3f424771dcbdef3702b80e607afe. Final checks2026-11-26: check-rebuild.ps1 passed (existing depth10 warnings belong to negative fixtures), check-discovery.ps1 passed781 records and boundaries, git diff --check passed. No application/lock/legacy file changes or operational deployment in this browser slice. EXECUTION_POLICY.md records the user's efficiency preference without changing acceptance requirements.


## T274 | passed
Task: R11
Step: R11-M05 valued_cutover_acceptance retained browser adaptation, ADR0104/ADR0105
Date: 2026-11-27
Command: pwsh -NoProfile -File rebuild/.tools/run-browser-cutover.ps1 pdm run python manage.py test browser_tests.test_inventory_browser.InventoryBrowserTests.test_transfer_count_and_reversals_on_desktop browser_tests.test_inventory_browser.InventoryBrowserTests.test_mobile_nojs_zero_count_and_other_branch_denial browser_tests.test_tracking_browser.TrackingBrowserTests.test_lot_receive_reserve_issue_transfer_count_and_reversals browser_tests.test_tracking_browser.TrackingBrowserTests.test_mobile_nojs_frame_expiry_serial_and_branch_history --noinput --verbosity 2 --failfast
Result: 4 retained real Chromium/PostgreSQL cases passed on first execution in148.468s. Updated current button selectors and replaced obsolete direct self-post count assumptions with independent recorder/approver contexts and saved correction requests. Existing quantity, movement, reservation/issue, expiry, serial identity, reverse, mobile-width and cross-branch history/denial assertions retained. Added persisted StockOperation/count-request actor separation checks. Restricted clerk remains unchanged; separate counter receives explicit branch-manager/catalog roles only, with no financial grant for these physical-only counts.
Environment: cached Playwright1.64.1/Chromium156, browser source imageac85180914c329fe5b98cc2e5e9bceb37e2502189ac2dd627cbdd96b66877af1; existing synthetic portable PostgreSQL16.16 engine and disposable test DB only, no concurrent suite on that DB. No runtime reinstall, application code, lock, operational/legacy DB, push or provider changes. Test setup/shared browser actions only.
Visual: reviewed stock-count-desktop.png, stock-count-mobile-nojs.png, tracking-lot-desktop.png and tracking-serial-mobile-nojs.png through retained-browser-contact-sheet.png under rebuild/.tools/ui-artifacts/cutover-browser-20261125/. Captured screens show readable RTL layout, zero count and long serial wrapping; mobile width assertions passed. Screenshots are synthetic/local and ignored by Git.
Scope: with T273, the specified new and retained count/transfer/tracking browser journeys now have6 passing browser cases. Not a full browser/full-app/CI/accessibility certification or production-capacity result. M05 stays in_progress for fuller mixed-source/composed and capacity/load acceptance. Mandatory final repository/discovery/diff checks recorded below.

T274 final checks2026-11-27: check-rebuild.ps1 exit0; check-discovery.ps1 exit0 (781 tracked legacy files,10 specifications,6 classification and4 comparison boundaries); git diff --check exit0. Existing JSON depth10 fixture warnings retained; no inventory refresh.


## T275 | failed
Task: R11
Step: R11-M05 valued_cutover_acceptance composed purchase/issue/count and mixed-branch slice, ADR0104/0105
Date: 2026-11-27
Command: pwsh -NoProfile -File rebuild/.tools/run-browser-cutover.ps1 pdm run python manage.py test inventory_tests.test_composed_cutover --noinput --verbosity 2 --failfast
Result: first case errored in60.511s; second case not run because failfast. New test incorrectly dereferenced approve_count result as a CostCount; actual return is StockOperation. Corrected only the assertion/correction input to use returned operation.created_by_id/pk, retaining actual independent actor and correction checks. No application change and no passing claim. Raw local log: rebuild/.tools/composed-cutover-T275.log. Same isolated synthetic PostgreSQL/cache environment as T274; no operational database or deployment.


## T276 | passed
Task: R11
Step: R11-M05 valued_cutover_acceptance composed purchase/issue/count and mixed-branch slice, ADR0104/0105
Date: 2026-11-27
Command: pwsh -NoProfile -File rebuild/.tools/run-browser-cutover.ps1 pdm run python manage.py test inventory_tests.test_composed_cutover --noinput --verbosity 2 --failfast
Result: 2 real PostgreSQL composed cases passed in121.528s after the test-return-type correction recorded in failed T275. No application code changed. Public combined purchase (plain, lot and serial) -> public reserve/issue -> independently requested/approved count -> independent count correction -> saved issue correction -> purchase correction. Exact main-pool quantity/value checkpoints: 7/77.50, 5/55.36, 4/44.29, 5/55.36, 7/77.50, 2/20.00. Stock/reserved balances, source_match/pool_match/ledger_match and balanced journal headers verified at every checkpoint. Tracked pools return to zero after purchase correction. Self-approval denied without business/audit effects. Exact original purchase, issue and approved-count replay after corrections returns saved IDs with no duplicate effects.
Mixed boundary: actual simultaneous unvalued branch receipt/reservation/issue/correction remains physical-only; no new value events/JEs or invented cost pool. Transfers valued->unvalued and unvalued->valued both fail with reviewed actual balance versions and unchanged stock/pool/movement/operation/value/journal/audit state. Valued purchase book remains reconciled.
Environment: cached PDM image/source overlay sha256:12360bf4f7ae8a693569da13a19c8d38695bd77ff7002d49128fca26dd8a97ed; existing isolated synthetic PostgreSQL16.16 engine, disposable test_optics_rebuild_portable_linux DB; one suite only,512MB shm. Raw local log rebuild/.tools/composed-cutover.log; no dependency reinstall, schema/application/lock changes, operational or legacy database, screenshots/UI changes, push, deployment or official provider activation.
Limits: this slice composes purchase/standalone issue/count and live mixed-valued boundary only; fuller purchase+paid-sale delivery/return/refund composition and archived/reopened epoch boundaries remain before bounded capacity/load acceptance. Existing module results are not new full-suite/CI/browser/production-scale evidence. M05 and R11 remain in_progress.

T276 final checks2026-11-27: check-rebuild.ps1 exit0 (existing JSON depth10 fixture warnings); check-discovery.ps1 exit0 (781 records,10 source-linked specifications,6 classification and4 comparison boundaries); git diff --check exit0. No inventory refresh or legacy-file change in this slice.


## T277 | passed
Task: R13
Step: R13-M01 matheel_sandbox_screening (user-authorized independent pre-evaluation, no step dependencies; parent R13/R12 integration order unchanged)
Date: 2026-11-27
Command: python -m unittest discover -s rebuild/provider_checks -p test_matheel_probe.py -v
Result:4 offline control tests passed in0.002s: allowlisted redacted output/no signature claim, wrong UUID/amount/currency/status/errors/missing QR/hash rejected, DTD rejected, network/429/5xx stops without retry or secret error-code leakage. Pure probe controls only; no database/tenancy/accounting/provider proof from these mocks.
Command: docker run --rm --read-only --cap-drop ALL --security-opt no-new-privileges --network bridge --pids-limit 64 --memory 256m --cpus 1 --user 65534:65534 --tmpfs /tmp:rw,noexec,nosuid,size=16m --volume "${checks}:/checks:ro" --volume "${package}:/package:ro" --workdir /tmp --entrypoint python optics-rebuild-browser-source:local -I -S /checks/matheel_probe.py --package-root /package --live-sandbox
Result: exit0;3 actual HTTPS requests through pinned matheel-zatca0.2.0 (no mocks): invalid type422/invalid; simplified VAT-inclusive115 returns reported; standard100+15 returns cleared. Both XML documents match caller UUID, SAR net100/tax15/payable115; hash+QR present, zero warnings. Sanitized report in zatca/MATHEEL_SANDBOX_020.json; no raw XML/PDF/tokens/certificates stored. These are PROVIDER-returned statuses, not independent ZATCA receipt/signature verification.
Preparation: downloaded PyPI0.2.0 wheel using stdlib urllib, SHA256 pinned73823badd8e0c5b8a5d96e73d40ede750cce6912a535b187e1eeae3394dd02cd verified before extracting only reviewed matheel_zatca/__init__.py into ignored rebuild/.tools/matheel-review/package. checks resolves rebuild/provider_checks; package resolves that ignored package directory. Cached source image12360bf4f7ae8a693569da13a19c8d38695bd77ff7002d49128fca26dd8a97ed, no image rebuild or package install. Container has only read-only probe/package mounts, no workspace/database mounts or supplied application credentials. Keyless shared test taxpayer, synthetic items/buyer only, no device onboarding, retry or production request. Network mode bridge, outside application network. Total preparation/run command8.583s including local controls/container startup; not a load benchmark.
Limits: no project XML validation, local SDK gap closure, signature/schema/trust/math re-verification, PDF review, negative-rounding/discount/exempt/mixed-tax/credit-note coverage, own EGS/chain/timeout-recovery/idempotency/tenant acceptance or adoption. R13 parent remains pending on R12; official_validation blocked and final lifecycle pending. R11-M05 composed sale/return/epoch work resumes, with no operational database, legacy, application/lock, push or deployment changes.

T277 final checks2026-11-27: check-rebuild.ps1 exit0; check-discovery.ps1 exit0 (781 legacy records,10 specifications,6 classification and4 comparison boundaries); git diff --check exit0. No inventory refresh. Existing depth10 fixture warnings retained.


## T278 | failed
Task: R11
Step: R11-M05 valued_cutover_acceptance composed sale/return/epoch slice, ADR0075/0104
Date: 2026-11-27
Command: pwsh -NoProfile -File rebuild/.tools/run-browser-cutover.ps1 pdm run python manage.py test inventory_tests.test_composed_sales_cutover --noinput --verbosity 2 --failfast
Result:2 cases in141.032s, overall FAILED/errors1. Old unvalued delivery/refund -> sealed opening -> unchanged historic replay and denied correction -> retirement -> physical corrections -> fresh epoch/replay case PASSED. Purchase+paid-sale case stopped during draft preparation because new fixture passed due_on=None although supplier invoice due date is mandatory. Corrected fixture to explicit same-day due date and canonical two-decimal tax amount (the earlier tax string also had excess trailing decimal places); no application behavior/acceptance relaxed. Only purchase case needs rerun: the passing old-source case never calls the changed purchase helper. Raw failed whole-run log retained at rebuild/.tools/composed-sales-T278.log. No complete green module claim or new source/financial acceptance from the errored case.
Environment:cached isolated PDM/Linux source overlay, synthetic portable PostgreSQL16.16/disposable test DB,512MB shm; operational/legacy DB and running app untouched. No provider calls, lock/dependency/schema changes, deployment or push. Main valued_cutover_acceptance/M05/R11 remain in_progress.


## T279 | failed
Task: R11
Step: R11-M05 valued_cutover_acceptance composed sale/return/epoch slice
Date: 2026-11-27
Command: pwsh -NoProfile -File rebuild/.tools/run-browser-cutover.ps1 pdm run python manage.py test inventory_tests.test_composed_sales_cutover.ComposedSalesCutoverTests.test_purchase_paid_sale_changed_average_refund_corrections_and_new_epoch_replay --noinput --verbosity 2 --failfast
Result:1 case FAILED in73.008s. Purchase/paid delivery/second purchase/saved17.80 return/refund/active-return denial/return correction reached the permission assertion successfully, but the test assumed cashier was unprivileged even though the reused refund fixture explicitly assigns branch_manager (payment.reverse). Public delivery correction correctly permitted that authorized actor; this is a fixture expectation error, not evidence of a permission bypass. Corrected the test to revoke the branch_manager grant through access.services before the denied attempt, assert no effects, then restore it explicitly before remaining authorized archive replay. Immutable policy/application unchanged. Failed log retained rebuild/.tools/composed-sales-T279.log. No passing module/parent claim; unchanged old-source case T278 not repeated.


## T280 | passed
Task: R11
Step: R11-M05 valued_cutover_acceptance composed purchase/paid-sale/refund/archived-new-epoch slice, ADR0075/0104
Date: 2026-11-27
Command: pwsh -NoProfile -File rebuild/.tools/run-browser-cutover.ps1 pdm run python manage.py test inventory_tests.test_composed_sales_cutover.ComposedSalesCutoverTests.test_purchase_paid_sale_changed_average_refund_corrections_and_new_epoch_replay --noinput --verbosity 2 --failfast
Result:1 actual PostgreSQL case passed in77.095s after fixture corrections recorded in T278/T279. Public purchase+paid-sale/delivery -> second purchase changing moving average -> original-cost return+cash refund -> return correction -> delivery correction -> both purchase corrections -> epoch retirement -> new valued opening -> exact replay of original purchase/delivery/return and both sales corrections. Quantity/value checkpoints5/89.00 held1,4/71.20,5/117.20,6/135.00,5/117.20,6/135.00,5/89.00,2/20.00, then new epoch2/30.00. Return restores saved17.80 despite current23.44 average; cash100 after refund and215 after correction. Every checkpoint proves physical/reserved quantity, source_match/pool_match/ledger_match and balanced JE headers. Active return prevents delivery inverse without partial effects. Actual branch-manager grant revoked through access.services causes cashier correction denial with unchanged business/audit state; explicit grant restore permits remaining authorized historic replay. Old epoch stays inactive and its pools unchanged after fresh opening and source recovery; replay does not create movements/value/JE/audit/cash changes.
Coverage:with the PASSED old-unvalued case inside overall FAILED T278,2 distinct composed sale/epoch cases now have passing evidence. The unchanged old case proves original physical-only delivery/refund replay under current opening; correction of unknown historic cost denied without effects; after retirement physical-only corrections resume, with no invented valued source; fresh opening/replay leaves archived book reconciled. Only the purchase helper/case changed after T278, so the old-source case was not repeated. No uninterrupted green-module/full-suite claim; T278/T279 remain failed in the record. T276's two composed purchase/issue/count/mixed-branch cases remain earlier evidence, not rerun here.
Environment:cached PDM/Linux source overlay, existing synthetic PostgreSQL16.16 and disposable test_optics_rebuild_portable_linux DB only,512MB shm, one suite at a time. New test code only; no dependency/lock, application/schema/runtime-grant, main/legacy DB, push/deployment or provider call. Billing fixtures isolate the existing fiscal issuance gate for local accounting sources; this is not a fiscal issuance/production cycle. Raw final log rebuild/.tools/composed-sales.log; earlier failed logs retained separately. Source image pin recorded below.
Limits:specified composed lifecycle cases only, no new UI/browser, full I01-I20/hosted CI, load/recovery/production capacity or provider/fiscal acceptance. valued_cutover_acceptance/M05/R11 remain in_progress; next bounded task is operational capacity/load characterization and review of remaining cutover criteria before closure/deployment.

T280 source image sha256:cf36595c0ccb45275754c4378f273e67e2ca8d8f3a45901c9d552744be563d5f. Final checks2026-11-27: check-rebuild.ps1 exit0; check-discovery.ps1 exit0 (781 legacy records,10 source-linked specifications,6 classification and4 comparison boundaries); git diff --check exit0. Existing depth10 fixture warnings retained; no inventory refresh or legacy-file change.


## T281 | blocked
Task: R11
Step: R11-M05 valued_cutover_acceptance bounded load characterization
Date: 2026-11-27
Command: pwsh -NoProfile -File rebuild/.tools/run-browser-cutover.ps1 pdm run python manage.py test inventory_tests.test_load_characterization inventory_tests.test_operations.OperationTests.test_operation_list_is_paginated_and_permissions_do_not_query_per_row --noinput --verbosity 2 --failfast
Result:verification incomplete, no pass or valid timing claim. Tool execution handle disappeared while attached container ran; only migrations/system-check output retained, no final assertions/report/exit status. During diagnosis container showed Up41minutes and one active QA connection, then auto-removed; disposable test DB was gone afterward. Cause not established (do not assert application deadlock, host standby or successful tests). No concurrent test suite started. Retry required with detached retained container and direct Docker log/exit collection. Raw partial log rebuild/.tools/load-characterization-T281-incomplete.log. Main/legacy DB and app untouched; parent acceptance remains open.


## T282 | passed
Task: R11
Step: R11-M05 valued_cutover_acceptance bounded operational load characterization, ADR0075/0104
Date: 2026-11-27
Command: pwsh -NoProfile -File rebuild/.tools/run-load-durable.ps1 pdm run python manage.py test inventory_tests.test_load_characterization inventory_tests.test_operations.OperationTests.test_operation_list_is_paginated_and_permissions_do_not_query_per_row --noinput --verbosity 2 --failfast
Command: docker logs optics-rebuild-load-20261127
Command: docker inspect optics-rebuild-load-20261127 --format 'status={{.State.Status}} exit={{.State.ExitCode}} finished={{.State.FinishedAt}}'
Result:2 real PostgreSQL cases passed in95.321s, retained container exited/exit0 at2026-11-27T18:11:47.195843225Z. Detached wrapper is existing run-browser-cutover.ps1 with --rm replaced by --detach --name optics-rebuild-load-20261127 --label optics.rebuild.retained=load-characterization; same isolated DB/cache/settings. T281 missing capture remains blocked, not counted or timed. Raw final log rebuild/.tools/load-characterization-T282.log; sanitized structured metrics CAPACITY_SAMPLE_2026-11-27.json and interpretation CAPACITY_REVIEW_2026-11-27.md.
Functional result:10 complete public valued reserve/issue/saved correction cycles,60 service calls including matching same-key replays, independent worker backends and native guards active. Exactly30 reservation/value events,20 physical movements and20 financial JEs beyond baseline, no leftover held/issued quantity, restored22/SAR250/reserved0 and source/pool/ledger reconciliation after each phase. All JE headers balanced. Separate held AccessLock transaction proves actual pg_stat_activity Lock wait and pending writer, then normal completion/cancellation; deliberate0.2s delay excluded from phase throughput. Existing operations-list query test passes unchanged with21 records/page20 and strict <100 queries. No new permission/fault/tenant isolation claim from load; earlier targeted evidence retained.
Metrics:1 worker/2 cycles1.039s,1.925cycles/s, mean cycle515.336ms;4 workers/8 cycles4.599s,1.739cycles/s, mean2258.959ms. Each cycle includes3 business operations and3 replays, not invoice/HTTP throughput. AccessLock SQL p95 including wait0.363ms versus503.625ms (24/96 nested lock-query observations). Tiny sequential phases with growing history on shared hardware are diagnostic, not scaling/SLO/production estimates. Book2/8/32/34 events uses40/46/46/46 epoch_detail SQL queries; measured calls including physical assertions44.566/47.955/58.168/55.867ms. No proof at large history.
Environment:cached source image sha256:eb1855c0d15c1a37c84714f78feb2f6bd10911ab5525ac8d54b0beeb63cd443b; Docker Desktop16 CPUs/8149164032 bytes shared engine memory; isolated PostgreSQL16.16/512MB shm, no explicit DB CPU/memory limit. Migration-owner role, no restricted-role throughput claim. One disposable test DB, no concurrent suite. QA container retained stopped for evidence; main/legacy DB and operational app untouched. No dependency reinstall, application/lock/schema/grant changes, provider call, push or deployment.
Gate limits:static review confirms500-pool/2000-event/80000-line reconciliation bounds and native forward/inverse/retirement/empty-coverage headroom; forward work may be refused before the nominal event ceiling. Not an executed2000-event boundary/load test. Whole-history reconciliation and company AccessLock require explicit scale/epoch-lifecycle review. Do not raise/remove caps, skip source checks or spend correction capacity to claim success. Parent valued_cutover_acceptance/M05/R11 remains in_progress, next capacity-contract/growth review before closure; R14 production load/recovery remains separate.

T282 final checks2026-11-27: check-rebuild.ps1 exit0; check-discovery.ps1 exit0 (781 tracked legacy records,10 specifications,6 classification and4 comparison boundaries); git diff --check exit0. Existing depth10 fixture warnings retained. No inventory refresh, legacy file change or operational deployment.


## T283 | failed
Task: R11
Step: R11-M05 capacity_growth_contract static review tooling
Date: 2026-11-27
Command: python rebuild/.tools/review-capacity-contract.py
Result:local review helper failed to parse because its source-anchor string used nested single quotes. No review assertions or application/database operations executed. Corrected helper quoting only; retained as failed, not ERP defect or scale evidence.

## T284 | passed
Task: R11
Step: R11-M05 valued_cutover_acceptance/capacity_growth_contract, ADR0106 (architecture only)
Date: 2026-11-27
Command: python rebuild/.tools/review-capacity-contract.py
Result:static source/architecture/profile review passed:8 actual source files checked for existing epoch/pool identity,500/2000/80000 whole-book bounds, active-epoch dependency, real opening correction/retirement, native shared inverse/version headroom, opening and empty-pool caps. Source fingerprints and anchors retained locally in rebuild/.tools/capacity-contract-review.json. Confirmed profile arithmetic8 branches x40-70 daily invoices=320-560/company;4000-10000 products x3-5 variants=12000-50000 shared variants. ADR0106 contains C01-C13 future implementation acceptance controls. This is NOT an executed database/financial/stock behavior test or capacity result; no new functional application task closed from it.
Decision result:compared arbitrary opening rollover, constant increases and continuous epoch segmentation. Selected continuous original epoch/pool identity, linked immutable history with PostgreSQL source-derived verified progress, original-source correction routing/headroom, fixed-head full batched audit, separate atomic large-opening/admission manifest, additive conservative migration and unchanged AccessLock. No automatic retirement/zero-fill/history rewrite, trusted client JSON, limit increase or runtime activation. Exact future schema/SQL is the next storage slice, not implemented here. Existing T282 load/boundary limitations and all prior failures remain.
Scope:capacity_growth_contract alone completed as a reviewed architecture decision. Existing valued_cutover_acceptance/M05/R11 stay in_progress. Next capacity_segment_storage depends on the contract and remains pending until models/native storage/real PG runtime/concurrency/rollback/migration evidence. Future prefix verification, typed atomic append, batched audit, catalogue growth and target-scale reacceptance explicitly ordered in ADR0106. No application/schema/grant/lock/dependency/runtime/legacy DB changes, no provider calls, push or deployment. Peak concurrency, active branch inventory/tracking density, basket size, retention and latency SLO are unknown, not inferred from daily volume.

T284 final checks2026-11-27: check-rebuild.ps1 exit0; check-discovery.ps1 exit0 (781 legacy records,10 source-linked specifications,6 classification and4 comparison boundaries); git diff --check exit0. Existing depth10 fixture warnings retained. No inventory refresh or deployment. Documentation/architecture review only, not runtime growth acceptance.


## T285 | failed
Task: R11
Step: R11-M05 capacity_segment_storage, ADR0107
Date: 2026-11-27
Command: pwsh -NoProfile -File rebuild/.tools/run-segment-storage-qa.ps1 pdm run python manage.py test inventory_tests.test_book_segment_storage --noinput --verbosity 2 --failfast
Result:4 actual PostgreSQL cases in180.901s, overall FAILED/errors1. Additive roundtrip/tenant scope, independent insert-denial/late financial-stock rollback, and SELECT-only runtime/native fences/actual retained issue+correction all PASSED. Negative privileged-row/downgrade fixture errored while re-enabling its NEW storage trigger because the injected row still had deferred FK trigger events. Fixed only negative fixture helper to complete pending constraints before re-enabling the deny gate, then restore deferred mode; no application/native guard relaxed. Only that affected case needs rerun; no full green-module claim. Raw retained Docker log rebuild/.tools/segment-storage-T285.log; exited1. No operational database/app changes.
Command: pwsh -NoProfile -File rebuild/.tools/run-browser-cutover.ps1 pdm run python manage.py makemigrations --check --dry-run --noinput
Result:No changes detected (before T285). Source/schema agree; this alone does not accept storage behavior.


## T286 | passed
Task: R11
Step: R11-M05 valued_cutover_acceptance/capacity_segment_storage, ADR0107 under ADR0106
Date: 2026-11-27
Command: pwsh -NoProfile -File rebuild/.tools/run-segment-storage-retry.ps1 pdm run python manage.py test inventory_tests.test_book_segment_storage.BookSegmentStorageTests.test_negative_only_rows_cannot_mutate_or_be_lost_by_downgrade --noinput --verbosity 2 --failfast
Command: docker logs optics-rebuild-segment-storage-retry-20261127
Command: docker inspect optics-rebuild-segment-storage-retry-20261127 --format 'status={{.State.Status}} exit={{.State.ExitCode}} finished={{.State.FinishedAt}}'
Result:1 actual PostgreSQL case passed in44.841s, retained retry container exited0 at2026-11-27T20:17:33.339820979Z. Controlled negative-only rows in all3 NEW closed tables cannot be updated/deleted/truncated; downgrade refuses retained segment/order/progress before removing gates/table/migration record. Owner-only fixture disables only each NEW deny gate, completes deferred FK checks, re-enables the gate and rolls back every injected metadata row. Existing financial/stock guards never disabled. These plausible rows are corruption probes, NOT accepted segment/order/verified-prefix or financial data.
Combined evidence:4 distinct latest-pass storage cases across T285/T286. The3 unchanged cases PASSED inside overall FAILED T285 (180.901s whole run); only the fourth uses the corrected owner_corruption helper, and passed here. No uninterrupted full-green module or duplicate case count. T285 failure retained. Passed controls include6 native deny gates, SECURITY INVOKER function, owner plausible insert/forged progress/TRUNCATE rejection; SELECT-only SQL runtime including revoked pre-existing column UPDATE, denied write/DDL and actual existing public valued reserve/issue/saved-cost correction+book reconciliation under restricted grants. Empty additive migration roundtrip preserves actual opening/pool/events/stock/financial entries/lines/counters and native guards, no PUBLIC tables, second-tenant tables stay inaccessible to first-tenant SQL role, no public segment route. Independent backend PIDs both reject insert with23514; late denied metadata insertion rolls back actual issue/correction/stock/value/JE/counter/audit in one outer transaction.
Implementation:3 additive tenant models CostBookSegment/CostBookEventOrder/CostBookProgress, inventory0033 new-table gates/lossy reverse guard; runtime grants explicitly SELECT only with column-level mutation privilege revocation. No legacy migrations or historical event/source/pool schema rewritten; no existing events assigned an order. Model/migration check No changes detected recorded in T285, model/schema unchanged by the fixture-only retry fix. Scope C01/C03/C06/C10/C11 STORAGE subset only: no successful sequence append/race, contiguity/source verifier, full I01-I20, source publication, historical backfill, prefix trust, public writer/reader, larger500/2000/80000/native inverse/version capacity or workload/production/provider readiness accepted.
Environment:cached PDM/Linux source overlay, isolated synthetic PostgreSQL16.16/disposable test_optics_rebuild_portable_linux only,512MB shm, migration-owner plus separately restricted SQL role, one suite at a time. Both QA containers retained stopped; raw logs rebuild/.tools/segment-storage-T285.log and segment-storage-T286.log. No dependency/lock, legacy DB, actual operational schema/runtime grants/app update, push/deployment or network provider calls. Applied0033 only to disposable QA tenants, not the running application database. Image pin recorded below.
Closure:capacity_segment_storage only is done; parent valued_cutover_acceptance/M05/R11 remain in_progress. Next capacity_prefix_verification begins with a readonly actual retained-source/ordering-proof contract, before any publication or storage-gate replacement. Default progress remains absent/untrusted; current cost book/native guards and AccessLock remain authoritative and unchanged.

T286 source image sha256:07da46a8888b38def151656fcb6d575c501bfef26360e96726c20f77d62b9a17. Final checks2026-11-27: check-rebuild.ps1 exit0; check-discovery.ps1 exit0 (781 tracked legacy files,10 source-linked specifications,6 classification and4 comparison boundaries); git diff --check exit0. Existing depth10 fixture warnings retained. No inventory refresh, legacy file deletion or app deployment.


## T287 | blocked
Task: R11
Step: R11-M05 capacity_prefix_verification readonly opening/reservation graph slice, ADR0108
Date: 2026-11-28
Command: pwsh -NoProfile -File rebuild/.tools/run-retained-graph-qa.ps1 pdm run python manage.py test inventory_tests.test_retained_graph --noinput --verbosity 2 --failfast
Result:initial run intentionally stopped before completion after review identified inventory_assert_opening can seal an unsealed source header. Added explicit actual opening-source existence/sealed precheck before any native verifier can run; this guarantees that branch is never used to complete a header in the readonly inspector. No old native guard changed or operational source touched. Partial run has3 pure graph cases and the first PG readonly/native/budget case passed, but no final module result/timing accepted. Later partial lines not counted; entire final source requires rerun. Named isolated QA container label checked, stopped only that container; partial log retained rebuild/.tools/retained-graph-T287-incomplete.log. No concurrent suites/main/legacy DB changes.


## T288 | passed
Task: R11
Step: R11-M05 capacity_prefix_verification initial readonly opening/standalone-reservation dependency inspection, ADR0108
Date: 2026-11-28
Command: pwsh -NoProfile -File rebuild/.tools/run-retained-graph-final.ps1 pdm run python manage.py test inventory_tests.test_retained_graph --noinput --verbosity 2 --failfast
Command: docker logs optics-rebuild-retained-graph-final-20261128
Command: docker inspect optics-rebuild-retained-graph-final-20261128 --format 'status={{.State.Status}} exit={{.State.ExitCode}} finished={{.State.FinishedAt}}'
Result:8 cases passed as one complete final-source module in312.740s:5 real PostgreSQL cases and3 pure graph controls. Retained final container exited0 at2026-11-28T06:02:52.255932104Z. Initial intentionally stopped T287 retained incomplete and not added to the count. Duration includes tenant setup, not inspector throughput.
PG proof:actual sealed opening/public standalone reserve/issue/saved correction, snapshot fingerprint equality and strict inputs/smaller budget, no stock/pool/source/audit/storage writes. Actual SQL role has SELECT on business tables, UPDATE only AccessLock for row fencing and EXECUTE on functions (isolated test role only); business UPDATE denied, native assertion runs without writes. Revoking actual native reservation-history EXECUTE produces incomplete/native_verification_unavailable, not success. Current company/branch cost+ledger scope precedes source SQL; cashier/superuser without scope, revoked accountant and foreign-tenant actor denied; authorized accountant has actor-bound distinct fingerprint. Real purchase gives incomplete/source_family_not_yet_verified, with no effects or completion invocation. Actual writer waits on PostgreSQL Lock while reader holds authorized inspection snapshot; old fingerprint becomes stale after legitimate reserve, without extra effects. Retired corrected book remains consistent/fingerprint-stable across a new30-SAR epoch under a SQL role denied SELECT on current stock/positions/reservation/catalogue.
Pure graph controls:independent frontier without total ordering and input permutation invariance; multi-pool cycle despite locally contiguous version chains; missing parent, duplicate branch/fork, version gap, quantity mismatch and foreign pool rejection. These artificial graphs are not database posting/tenancy proof.
Implementation:inventory.retained_graph authorizes under AccessLock, bounds500 pools/2000 events/80000 lines, validates dependency DAG and actual source/pool state, calls existing native sealed opening/reservation/history/active current-book and readonly saved-book reconciliation. Returns diagnostic consistent_readonly/incomplete/invalid plus actor/company/epoch-bound manifest fingerprint, ALWAYS can_publish=false/global_order_assigned=false. ID sorting is canonical hashing only, not historical chronology. Explicit actual opening existence/sealed precheck prevents inventory_assert_opening's unfinished-header sealing branch; no completion/writer function is called. Archive omits live-physical current-book verifier. New segment/order/progress tables are not queried or written. No public route, saved ordering/trusted prefix, new native function, schema/grant/role-template, writer routing, capacity or dependency/lock change.
Limits:only opening/correction and standalone reservation sources supported. Order-owned holds, empty admission, delivery/return, paired transfer, count and purchase remain incomplete until individually reviewed native historical checks and real tests; active current-book whole-history/native inverse limits remain. A fingerprint is not native head/evidence/publication authority. No full I01-I20/session/browser, large catalogue, new load/production capacity or fiscal/provider acceptance. capacity_prefix_verification and valued_cutover_acceptance/M05/R11 remain in_progress; next readonly historical purchase proof review, never inventory_complete_purchase_value (it mutates pools), then remaining families and separate trusted publication.
Environment:cached PDM/Linux source overlay and isolated synthetic PostgreSQL16.16/disposable test_optics_rebuild_portable_linux,512MB shm, no concurrent suite. Stopped initial/final QA containers retained; raw logs retained locally. Operational app/database and legacy DB untouched; no dependencies install, migration/schema deployment, push or provider calls. Source image pin recorded below.

T288 source image sha256:3f2f90db3bd35fdf831aa3352264e79ed71b1fd550f503f66c05ab3ce0758e98. Final checks2026-11-28: check-rebuild.ps1 exit0; check-discovery.ps1 exit0 (781 legacy records,10 source-linked specifications,6 classification and4 comparison boundaries); git diff --check exit0. Existing depth10 fixture warnings retained. No inventory refresh, legacy file deletion or operational deployment.


## T289 | blocked
Task: R11
Step: R11-M05 capacity_prefix_verification readonly purchase history, ADR0109
Date: 2026-11-28
Command: pwsh -NoProfile -File rebuild/.tools/run-purchase-history-qa.ps1 pdm run python manage.py test purchasing_tests.test_history inventory_tests.test_retained_graph.RetainedGraphTests.test_real_purchase_history_is_verified_without_completion --noinput --verbosity 2 --failfast
Result:initial run intentionally stopped before final result after review added an explicit branch filter before purchase payload collection. The collector now follows only invoice IDs actually belonging to the authorized epoch branch, including all dependent query sets. Added a real second-branch/epoch negative control so a wrong purchase link cannot load another branch's payload. Initial tracked/tax/packet case passed, but partial output is not counted as final evidence. No DB guard, business writer or operational data changed. Full final-code targeted module rerun required; raw partial log retained rebuild/.tools/purchase-history-T289-incomplete.log.


## T290 | failed
Task: R11
Step: R11-M05 capacity_prefix_verification readonly purchase history, ADR0109
Date: 2026-11-28
Command: pwsh -NoProfile -File rebuild/.tools/run-purchase-history-final.ps1 pdm run python manage.py test purchasing_tests.test_history inventory_tests.test_retained_graph.RetainedGraphTests.test_real_purchase_history_is_verified_without_completion --noinput --verbosity 2 --failfast
Result:2 PG cases in128.262s, overall FAILED/errors1. Real tracked/tax packet +8 pure adversarial packet controls and unbound-account control PASSED. Mixed purchase/issue/changed-average correction/retired readonly-history checks reached the new second-branch setup, which errored because the test file omitted timezone import. Added test import only; application code unchanged. Affected mixed/cross-branch case and2 not-yet-run zero/native/ACL and changed-inspector cases need execution; unchanged tracked case is not repeated. Failed final-attempt Docker log retained rebuild/.tools/purchase-history-T290.log. No source/financial failure inferred from fixture NameError, no complete green-module claim or operational changes.


## T291 | passed
Task: R11
Step: R11-M05 capacity_prefix_verification readonly purchase history, ADR0109
Date: 2026-11-28
Command: pwsh -NoProfile -File rebuild/.tools/run-purchase-history-retry.ps1 pdm run python manage.py test purchasing_tests.test_history.PurchaseHistoryTests.test_saved_cost_after_average_change_corrections_archive_and_readonly_role purchasing_tests.test_history.PurchaseHistoryTests.test_zero_native_unavailable_and_live_scope_before_purchase_reads inventory_tests.test_retained_graph.RetainedGraphTests.test_real_purchase_history_is_verified_without_completion --noinput --verbosity 2 --failfast
Command: docker logs optics-rebuild-purchase-history-retry-20261128
Result:3 actual PostgreSQL cases passed in177.618s, retained retry container exit0. With the unchanged tracked/tax case PASSED inside overall FAILED T290,4 distinct relevant PG cases have latest passing evidence across runs. T290 NameError/test-import failure retained; production implementation unchanged between T290/T291, so tracked case not repeated. T289 intentionally stopped partial run retained incomplete/not counted. No uninterrupted full-green module or extra case count from embedded packet controls.
Positive proof:actual plain purchase+issue+second purchase changes average; readonly evidence remains consistent, then saved issue correction and both purchase corrections restore source values; retired epoch reads under SQL role denied current stock/position/reservation/catalogue/account/supplier SELECT. Actual second branch/opening/epoch rejects first-branch purchase ID with empty payload/evidence sets and no effects. Real lot/serial+cost/recoverable-VAT source subset passes; whole epoch remains incomplete because empty-admission family is unreviewed. Actual zero purchase has no JE; missing native purchase-journal EXECUTE returns incomplete; owner/superuser without scope, withdrawn accountant and foreign-tenant actor denied before purchase payload SQL. Existing changed inspector plain-purchase regression passes consistent_readonly; can_publish always false and new storage rows remain absent. Actual readonly SQL role cannot UPDATE purchase headers; all evidence inspection snapshots preserve stock/value/source/journal/audit/storage state. Role membership audit changes in ACL test are intentional.
Embedded pure controls use copies of an actual PG packet (not forged database postings):missing/signed-wrong movement, wrong cost delta, line amount, missing/unbalanced JE, wrong correction parent and changed variant snapshot all rejected; absent frozen account binding raises unbound/incomplete semantics. These8 invalid-packet controls and1 unbound control are not9 extra PG cases or native financial guard proof.
Implementation:purchasing.history collects source evidence only after parent cost/ledger/purchase/supplier authorization, explicitly filters authorized epoch branch BEFORE invoice payload and dependent query collection. Exact schema1 revision/header/row money, source digest/actor/key, saved line/tracking identity, grouped movement and pool transition, immutable original correction, JE header/lines/typed operation/audit and frozen opening-config account ID/code consistency. No live account/stock/catalogue/supplier revaluation. Inspector fingerprints actual checked records and calls existing readonly native purchase header/journal assertions; never inventory_complete_purchase_value. Unbound historical account map stays incomplete, not guessed from latest setup. Other families stay incomplete. No native function/guard, schema/migration/grant/role template, cap, writer or public route changed.
Limits:diagnostic source consistency only, not native prefix/chronology/publication authority or independently certified creation/tracking authorization. No full I01-I20/session/browser/load/large catalogue/production/provider claim. Static review found broad historical purchase predicates in inventory0031 physical helper and minimal native purchase header assertion; no SQL bypass proven or guard hardening claimed here. Next bounded priority is ACTUAL native mutation/forgery boundary tests (posted vs pending source and incomplete/forged source rollback), then required fixes before public cutover, followed by remaining readonly families. Parent prefix/valued_cutover_acceptance/M05/R11 stay in_progress.
Environment:cached PDM/Linux source overlay, isolated synthetic PostgreSQL16.16/disposable test_optics_rebuild_portable_linux,512MB shm, owner+separate business-readonly SQL role, one suite at a time. Retained stopped QA containers/logs; no dependency reinstall, legacy/main DB/app changes, push/deployment or provider calls. Source image/finish and mandatory checks recorded below.

T291 source image sha256:640967315b0a8bcde0b9e0f5102b945230bd5819a2f20b01350f684d590df198, exited0 at2026-11-28T17:17:10.497833568Z. Final checks2026-11-28: check-rebuild.ps1 exit0; check-discovery.ps1 exit0 (781 legacy records,10 source-linked specifications,6 classification and4 comparison boundaries); git diff --check exit0. Existing depth10 fixture warnings retained. No inventory refresh, legacy deletion or operational deployment.


## T292 | failed
Task: R11
Step: R11-M05 purchase source write fence regression
Date: 2026-11-28
Command: pwsh -NoProfile -File rebuild/.tools/run-purchase-fence-baseline.ps1 pdm run python manage.py test purchasing_tests.test_source_fence.PurchaseSourceFenceTests.test_posted_purchase_cannot_authorize_unsourced_balance_change --noinput --verbosity 2 --failfast
Result:1 PostgreSQL regression FAILED in35.508s: restricted runtime balance UPDATE after an actual sealed purchase did not raise IntegrityError. Reproduces the historical-purchase predicate granting unsourced physical mutation. Probe outer transaction explicitly rolls back even on unexpected acceptance; synthetic test DB destroyed, no operational/legacy change. Raw baseline retained rebuild/.tools/purchase-fence-T292.log. This is a confirmed native boundary defect, not a fixture error; requires implementation fix, not another standalone inspector.


## T293 | failed
Task: R11
Step: R11-M05 purchase_source_fence, ADR0110
Date: 2026-11-28
Commands: pwsh -NoProfile -File rebuild/.tools/run-purchase-fence-fixed.ps1 pdm run python manage.py test purchasing_tests.test_source_fence --noinput --verbosity 2 --failfast
Retry command: same arguments via run-purchase-fence-fixed2.ps1.
Retry command: pwsh -NoProfile -File rebuild/.tools/run-purchase-fence-fixed3.ps1 pdm run python manage.py test purchasing_tests.test_source_fence purchasing_tests.test_posting.CombinedPurchasePostingTests.test_saved_cost_reversal_and_clean_book_reconciliation purchasing_tests.test_posting.CombinedPurchasePostingTests.test_zero_total_sample_posting_and_reversal --noinput --verbosity 1 --failfast
Retry command: same selection via run-purchase-fence-fixed4.ps1 (expanded source-fence module).
Result: all four attempts exit1, failfast after first case. First: SQL CASE expression syntax during migration,17.597s. Second: unassigned forward-path original record,33.288s. Third: ambiguous movement SQL alias versus PL/pgSQL record,33.471s. Fourth: native tracked position serial NULL versus saved empty serial comparison,37.280s. Fixed CASE parentheses, typed original records, distinct movement variable and explicit NULL/empty serial normalization. These are failed implementation iterations, not passing acceptance. Retained logs rebuild/.tools/purchase-fence-fixed[2/3/4].log and stopped matching containers. Isolated synthetic PostgreSQL16.16, disposable database destroyed after each; main/legacy DB and operational app unchanged.

## T294 | passed
Task: R11
Step: R11-M05 purchase_source_fence, ADR0110; M06 functional progression
Date: 2026-11-28
Command: pwsh -NoProfile -File rebuild/.tools/run-purchase-fence-fixed5.ps1 pdm run python manage.py test purchasing_tests.test_source_fence purchasing_tests.test_posting.CombinedPurchasePostingTests.test_saved_cost_reversal_and_clean_book_reconciliation purchasing_tests.test_posting.CombinedPurchasePostingTests.test_zero_total_sample_posting_and_reversal --noinput --verbosity 1 --failfast
Command: pwsh -NoProfile -File rebuild/.tools/run-purchase-fence-final.ps1 pdm run python manage.py test purchasing_tests.test_source_fence.PurchaseSourceFenceTests.test_cashier_and_foreign_tenant_cannot_post_or_correct_source purchasing_tests.test_history.PurchaseHistoryTests.test_saved_cost_after_average_change_corrections_archive_and_readonly_role --noinput --verbosity 1 --failfast
Command: pwsh -NoProfile -File rebuild/.tools/run-purchase-fence-modelcheck.ps1 pdm run python manage.py makemigrations --check --dry-run
Result:7 PostgreSQL cases passed258.058s, followed by2 added/affected cases passed70.153s; both retained containers exit0.9 distinct relevant cases, not a full-suite claim. Model check exit0 No changes detected. Earlier confirmed defect T292 and four implementation failures T293 retained.
Positive proof: actual limited-runtime receipt of plain/lot/serial items inside outer transaction and nested service savepoints; native top-transaction claim matches actual pg_current_xact_id. Saved full correction succeeds, physical tracking restored. Original saved-cost and genuine zero purchase/correction cases pass. New deferred source checks complete exact immutable revision/header/rows, movements, grouped cost transition, frozen accounting/actual journal/operation/audit before service return. Native purchase value completion is flushed only in writer, never readonly. Forward cost setup must match active epoch.
Negative proof: restricted role rejects old sealed-source balance change (T292 regression now green), same-transaction sealed source balance/lot-position changes, late lines/movement and direct claim fabrication; claim UPDATE/DELETE/TRUNCATE privileges absent. Incomplete invoice fails native completion and rolls back claim/source. Late audit exception after stock/value/journal restores captured financial/stock/source state. Independent same-key requests create exactly one source and native claim. Actual cashier denied purchase and correction, foreign tenant actor denied before posting. Existing archived readonly history with current stock/catalog/account/supplier SQL SELECT revoked remains valid; actual mixed sources/changed average/corrections and other-branch exclusion retained.
Migration proof: empty downgrade to purchasing0003 preserves existing opening, then genuine old purchase is posted using old-schema native financial/value guards (test only skips the TWO newly absent source constraint flushes). Upgrade validates retained actual source and backfills NO transaction claim. Lossy downgrade refuses retained purchase before weakening guard; saved correction of the original old purchase succeeds after upgrade with one new claim only. No false old transaction IDs or history publication invented.
Environment: cached PDM/Linux source overlay, synthetic isolated PostgreSQL16.16/disposable test_optics_rebuild_portable_linux,512MB shm, independent runtime role/connections. No dependency reinstall, legacy files/deletions or operational DB/image/migration changes; no push/provider call. Local QA only. M05 scale/prefix/cutover stays open; standalone inspectors deferred in favor of M06 actual settlement/return functions after Q17 payment-source decision. Raw logs retained rebuild/.tools/purchase-fence-T294.log and purchase-fence-final.log; stopped QA containers retained.

T294 final checks2026-11-28: `pwsh -NoProfile -File scripts/check-rebuild.ps1` exit0 (existing depth10 fixture warnings), `pwsh -NoProfile -File scripts/check-discovery.ps1` exit0 (781 records,10 linked specs,6 classification/4 comparison boundaries; inventory not refreshed), `git diff --check` exit0 (existing line-ending warnings), py_compile on migration/posting/new tests exit0. No legacy file deletions.

## T295 | failed
Task: R11
Step: R11-M06 supplier_invoice_workspace, ADR0111
Date: 2026-11-28
Command: pwsh -NoProfile -File rebuild/.tools/run-supplier-invoices.ps1 pdm run python manage.py test purchasing_tests.test_statements --noinput --verbosity 2 --failfast
Result: first2 actual PG/HTTP cases passed; third failed unchanged service query budget (98 queries, required less than65) in117.742s total. Fourth branch/tenant case not run. Failure is repeated authorization-state queries, not totals/pagination mismatch. Replaced repeated live-state queries with one fresh policy snapshot inside the existing AccessLock transaction; no cross-request cache or relaxed threshold. Entire four-case selection must rerun after this change. Retained log rebuild/.tools/supplier-invoices-T295.log and stopped QA container. Isolated synthetic PostgreSQL16.16/PDM cached image; no operational/legacy change.

## T296 | passed
Task: R11
Step: R11-M06 supplier_invoice_workspace, ADR0111
Date: 2026-11-28
Command: pwsh -NoProfile -File rebuild/.tools/run-supplier-invoices-final.ps1 pdm run python manage.py test purchasing_tests.test_statements --noinput --verbosity 1 --failfast
Result:4 PostgreSQL/HTTP cases passed in151.127s, retained container exit0. Final source after policy-read optimization; T295 failed98-query run retained. Unchanged less-than65 query budget passes, exact full-result count22/value SAR253.00 across20+2 stable rows, no query-budget relaxation.
Actual services create posted ordinary/zero purchases and saved complete correction, plus genuine unposted draft, second supplier and second branch/opening/epoch/purchase. Original-only filtered count/value excludes draft, other supplier/branch and inverse as new invoice; original corrected invoice remains linked to saved inverse. Due filters cover previous-day/today/future relative to read date, zero totals and inactive supplier retained history. Aggregate34.50/all and23.00/unreversed for4 actual original invoices; no paid/unpaid or historical-as-of claim.
Current accountant with company role and explicit first-branch access sees only that branch. Other, nonexistent and malformed branch IDs deny BEFORE supplier/invoice payload SQL; real branch revocation and foreign tenant actor deny before purchase SQL. HTTP authenticated GET renders escaped script-shaped reference, supplier entry link and actual invoice links; bad filter400, bad branch403, POST405, cashier403 before purchase SQL. Source/claim/stock/value/reservation/journal/lines/counters/audit snapshots unchanged by reads. Existing immutable roles unchanged. One fresh authorization_state under AccessLock reused only in the current read, never cached across requests.
Environment: cached PDM/Linux source overlay and isolated synthetic PostgreSQL16.16/disposable test_optics_rebuild_portable_linux;512MB shm. Raw rebuild/.tools/supplier-invoices-T296.log/stopped container retained. No new schema/migration/grant, dependency reinstall, legacy deletion/DB use, operational deployment or push. Browser acceptance recorded separately. This accepts invoice viewing only, not settlement, account configuration, payment balance or purchase returns; M06 and M05 scale/cutover remain open. Q17 explicitly resolved by user to bank AND independent treasury outside retail shifts; no bank transfer/API performed.

## T297 | passed
Task: R11
Step: R11-M06 supplier_invoice_workspace browser, ADR0111
Date: 2026-11-28
Command: pwsh -NoProfile -File rebuild/.tools/run-supplier-invoices-browser.ps1 pdm run python manage.py test browser_tests.test_supplier_invoices_browser --noinput --verbosity 1 --failfast
Result:1 real Chromium/PostgreSQL case passed23.618s; single case exercises desktop1440 and phone390 with JavaScript disabled. Actual posted original and saved correction, supplier-detail entry, active/reversed/today GET filters, inverse/original links.4 screenshots captured; inspected active-phone and reversed-desktop. Review found date text could split inside the date on phone; scoped time-element no-wrap/layout fix applied afterward and browser case rerun separately. No change to service/policy/financial results from this display fix. Initial retained log rebuild/.tools/supplier-invoices-T297.log; no operational deployment. Final visual evidence follows T298; not a second distinct browser case.

## T298 | passed
Task: R11
Step: R11-M06 supplier_invoice_workspace final responsive browser, ADR0111
Date: 2026-11-28
Command: pwsh -NoProfile -File rebuild/.tools/run-supplier-invoices-browser-final.ps1 pdm run python manage.py test browser_tests.test_supplier_invoices_browser --noinput --verbosity 1 --failfast
Result:1 actual Chromium/PostgreSQL case passed20.339s after scoped date layout fix; desktop1440 and phone390-noJS, supplier entry/current/inverse/original navigation and GET filters all pass, body width within viewport.4 final screenshots retained rebuild/.tools/ui-artifacts/supplier-invoices-20261128; active-phone and reversed-desktop visually inspected, date no longer splits. This repeats T297's SAME case after presentation change, not an additional distinct case. T296's4 service/HTTP cases unchanged by time-tag/scoped CSS layout change;5 distinct relevant latest-pass cases across T296/T298. No full suite/CI/production/provider claim.
Environment: cached PDM/Linux source overlay, isolated synthetic PostgreSQL16.16,512MB shm; real services create opening/epoch/original/correction, actual browser login and server-rendered GET navigation. Retained log rebuild/.tools/supplier-invoices-T298.log/stopped containers. No new runtime dependencies, schema/grant/migration changes, legacy data/deletions, operational app deployment or push. Q17 bank+independent treasury is a user decision, not executed payment proof; next explicit source policy/configuration, then allocated settlement/reversal.

T298 final mandatory checks2026-11-28: `pwsh -NoProfile -File scripts/check-rebuild.ps1` exit0 (existing depth10 fixture warnings), `pwsh -NoProfile -File scripts/check-discovery.ps1` exit0 (781 records,10 linked specs,6 classification/4 comparison boundaries; inventory not refreshed), `git diff --check` exit0, py_compile on statement/view/new test modules exit0. Legacy files untouched; no cleanup deletions.

## T299 | incomplete
Task: R11
Step: R11-M06 payment_source_configuration, ADR0112
Date: 2026-11-28
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-sources.ps1 pdm run python manage.py test purchasing_tests.test_payment_sources.PaymentSourceTests --noinput --verbosity 1 --failfast
Command: docker stop --time 5 optics-rebuild-payment-sources-20261128
Result: intentionally stopped before a complete case result. Review found the reused stock snapshot included audit counts, while saving configuration intentionally adds audit. Corrected test to compare monetary/stock state independently and audit explicitly for rollback. No passing claim from this attempt. Raw rebuild/.tools/payment-sources-T299.log retained. Interrupted synthetic disposable test DB was discarded by the next --noinput run, never an operational or legacy DB.

## T300 | passed
Task: R11
Step: R11-M06 payment_source_configuration initial PG stage, ADR0112
Date: 2026-11-28
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-sources-final.ps1 pdm run python manage.py test purchasing_tests.test_payment_sources.PaymentSourceTests --noinput --verbosity 1 --failfast
Result:5 actual PostgreSQL/HTTP cases passed211.274s; retained container exit0, raw rebuild/.tools/payment-sources-T300.log. Initial native source/role/runtime/revision/snapshot/stock-and-money-no-effect, audit rollback, account/register separation, same-key and competing requests, accountant read/revocation/foreign scope, migration empty reverse/refused loss and authenticated CSRF controls pass at this source stage.
Limits: during this run, final source was strengthened with predicate-only account occupation reads, native SALES posting-role separation in both directions, earlier HTTP write authorization, extra invalid-account/profile controls and genuine retained purchase in migration case. These changes are NOT claimed verified by this earlier stage. Full final5-case selection plus actual desktop/phone browser rerun separately T301. No config deployed or payment/funding/custody enabled. Cached PDM/Linux image, synthetic PostgreSQL16.16/512MB shm, one suite at a time, no operational/legacy DB, push or external request.

## T301 | passed
Task: R11
Step: R11-M06 payment_source_configuration, ADR0112 final source
Date: 2026-11-28
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-sources-accepted.ps1 pdm run python manage.py test purchasing_tests.test_payment_sources.PaymentSourceTests browser_tests.test_payment_sources_browser --noinput --verbosity 1 --failfast
Command: pwsh -NoProfile -File rebuild/.tools/run-source-modelcheck.ps1 pdm run python manage.py makemigrations --check --dry-run
Result:6 actual final-source cases passed222.940s (5 PG/HTTP +1 Chromium covering desktop1440/phone390-noJS); retained container exit0. Model check exit0 No changes detected (no model changes after this check). Entire final selection green; T300 earlier5-case pass is overlapping prior source stage, not5 extra accepted cases; T299 stopped/incomplete retained.
Positive proof: actual owner designates distinct bank/treasury accounts per branch, exact account/tenant/branch/kind/SAR/version snapshots, same-key replay, immutable append/block/history; account rename yields needs_review until refresh; current configured account cannot disable, blocked unused one may. No stock/value/journal/counter effect from source configuration; expected config/account audit separate. Independent same-key and competing-version requests create exactly one accepted revision per intent/version. Actual accountant reads only authorized branch, cannot configure before source payload SQL, then loses read after real BranchAccess revocation; foreign tenant actor denied. Owner HTTP CSRF and stale-version422, accountant read-only/no-submit/POST403 pass.
Native boundaries: limited runtime successful source INSERT with exact invoker EXECUTE grants; no history UPDATE/DELETE privilege. Owner/raw SQL UPDATE/DELETE/TRUNCATE immutable, forged saved snapshot and inactive leaf account rejected, late missing audit rolls back source/effects/audit. Native later cash-register and sales-profile assignments of reserved bank account rejected with source-specific error; current source account raw disable denied. Real retail/cost/sales-role, wrong-kind, group and disabled account candidates denied by service; no negative or fake positive financial posting was used. Cost/clearing native guard branches are installed and regular cost setup succeeds in fixtures; this run does not separately assert every possible reverse-role mutation variant.
Migration: actual opening/epoch and genuine posted purchase retained across empty purchasing0005 reverse/reapply; source history0 before/after, no manufactured account or funds. After a genuine source config, downgrade refuses before dropping guards/history, configuration remains readable. Tenant-local model/additive migration only; no operational database migration/grants/deploy.
Browser: actual existing purchase/correction plus source accounts, owner enters both kinds, appends block, sees preserved history; accountant independent session reads without form. Same workflow repeated desktop1440 and phone390 with JavaScript disabled, viewport width bounded.6 source screenshots captured under rebuild/.tools/ui-artifacts/payment-sources-20261128; bank-phone and blocked-desktop visually inspected. Source entry is linked from supplier invoice screen. No bank API, payment, opening balance, available-funds claim or retail shift was created.
Environment: cached PDM/Linux source overlay, isolated synthetic PostgreSQL16.16/512MB shm, independent SQL role/connections, one suite at a time. Raw rebuild/.tools/payment-sources-T301.log and stopped QA containers retained. No dependency reinstall, legacy file deletion/DB use, push, external transfer or operational app update. Dedicated source-read/configure permissions only; payment record/reverse, actual availability/custody and allocated settlement/return writers remain required. M06/M05 capacity/cutover/official gates stay open.

T301 final checks2026-11-28: `pwsh -NoProfile -File scripts/check-rebuild.ps1` exit0 (existing depth10 fixture warnings), `pwsh -NoProfile -File scripts/check-discovery.ps1` exit0 (781 legacy records,10 linked specifications,6 classification/4 comparison boundaries; no inventory refresh), `git diff --check` exit0, py_compile on source service/view/migration/new tests exit0. No legacy cleanup deletions.

## T302 | incomplete
Task: R11
Step: R11-M06 supplier_payment_preparation, ADR0113
Date: 2026-11-29
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-review.ps1 pdm run python manage.py test purchasing_tests.test_payment_review --noinput --verbosity 1 --failfast
Command: docker stop --timeout 5 optics-rebuild-payment-review-20261129
Result: manually stopped after discovery found9 cases instead of intended3: importing a fixture TestCase class exposed its6 unrelated cases to module discovery. One dot observed, no completed labelled case/overall success claimed. Replaced class import by module-qualified fixture and final command selects intended class explicitly; added genuine zero-invoice denial control before rerun. Raw rebuild/.tools/payment-review-T302.log retained; next --noinput discards only interrupted disposable synthetic test DB. No business implementation failure or operational/legacy DB change claimed from this stopped attempt. Policy questions on funds limit and independent treasury approval remain unanswered; disbursement not enabled.

## T303 | passed
Task: R11
Step: R11-M06 supplier_payment_preparation, ADR0113
Date: 2026-11-29
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-review-final.ps1 pdm run python manage.py test purchasing_tests.test_payment_review.PaymentReviewTests browser_tests.test_payment_review_browser --noinput --verbosity 1 --failfast
Result:4 actual cases passed139.014s (3 PostgreSQL/HTTP plus1 Chromium desktop1440/phone390-noJS), retained container exit0. Raw rebuild/.tools/payment-review-T303.log. T302 stopped discovery-expanded run retained, not counted.
Positive proof: genuine posted purchase/source configurations; actual manual funding JE SAR100 in selected branch,55 in another branch and77 dated tomorrow. Review includes only100 today, projects95.44 for4.56 partial and88.50 for11.50 full; same exact values under Decimal precision2. Uses actual original JE payable ID, never latest cost-map repricing. Treasury with zero activity explicitly reports no recorded entries and arithmetic negative projection, never approval/funds/overdraft. All source/stock/value/JE/counter/draft/revision/audit snapshots unchanged by successful/failed reviews. Real zero purchase cannot prepare a payment.
Negative/current-state proof: zero/negative/over-nominal/excess-precision/nonfinite/float/bool inputs fail; actual source block/restore/renamed stale configuration and closed current period fail, refreshed source version reread, saved invoice inverse and original corrected invoice deny. Actual cashier denied before invoice/JE SQL, accountant can prepare but can_finalize always false; inaccessible branch/revocation/foreign tenant denied. Authenticated owner GET/POST CSRF, exact0.01 input and escaped script-shaped reference, over-limit422 pass without effects. No new financial permission or schema.
Browser proof: real original/correction plus source configuration, invoice entry link, bank partial review and treasury full review at desktop and phone without JavaScript. No finalization button.4 screenshots captured; inspected partial-phone and full-desktop. Visual review found RTL moved the negative sign to the right of the amount; bdi dir=ltr grouping applied afterward ONLY to displayed amounts/date and browser case rerun T304. This pass does not claim the corrected final numeric presentation; server behavior unchanged by that markup fix.
Limits: proposal amount bounded by NOMINAL invoice value, not an allocated outstanding balance; no stored payment/reference claim, reservation, settlement, journal source, custody or disbursement authority. Required Q19 funds-limit and Q20 independent treasury approval questions unanswered. Both policy choices and actual atomic typed writer/allocations/availability/concurrency/reversal remain required before enabling payment. M06/M05 scale/official/production gates open. Cached PDM/Linux image, isolated synthetic PostgreSQL16.16/512MB shm, one suite at a time; no operational/legacy DB, deployment, push or external payment.

## T304 | passed
Task: R11
Step: R11-M06 supplier_payment_preparation final numeric presentation, ADR0113
Date: 2026-11-29
Command: pwsh -NoProfile -File rebuild/.tools/run-payment-review-browser-final.ps1 pdm run python manage.py test browser_tests.test_payment_review_browser --noinput --verbosity 1 --failfast
Result:1 actual Chromium/PostgreSQL case passed21.365s after displayed amount/date bdi dir=ltr fix. Same browser case as T303, not a fifth distinct case;4 distinct latest-pass cases total across T303/T304 (3 PG/HTTP unchanged business logic +1 browser rerun after markup-only change). Desktop1440/phone390-noJS partial bank/full treasury proposed review, actual invoice navigation, no finalization button, viewport width bounded.4 final screenshots retained rebuild/.tools/ui-artifacts/payment-review-20261129; partial-phone and full-desktop visually inspected, negative sign and ISO date now ordered correctly. Raw rebuild/.tools/payment-review-T304.log/stopped containers retained.
Limits: readonly proposed payment only, no actual allocated outstanding balance or writer activation. Q19/Q20 questions still unanswered; no overdraft/custody/approval policy inferred. No actual disbursement, bank confirmation/API, source claim or opening balance created. Cached PDM/Linux source overlay, isolated synthetic PostgreSQL16.16/512MB shm; no dependency reinstall, schema/grant/role change, legacy deletion/DB use, operational deployment or push. M06/M05 capacity/official/cutover gates remain open.

T304 final checks2026-11-29: `pwsh -NoProfile -File scripts/check-rebuild.ps1` exit0 (existing depth10 fixture warnings), `pwsh -NoProfile -File scripts/check-discovery.ps1` exit0 (781 records,10 linked specs,6 classification/4 comparison boundaries; no inventory refresh), `git diff --check` exit0, py_compile on review service/view/new test modules exit0. No legacy cleanup deletions.

## T305 | passed
Task: R11
Step: R11-M06 supplier_settlement_workflow initial actual writer smoke, ADR0114
Date: 2026-11-29
Command: pwsh -NoProfile -File rebuild/.tools/run-settlement-smoke.ps1 pdm run python manage.py test purchasing_tests.test_payments.SupplierPaymentTests --noinput --verbosity 1 --failfast
Command: pwsh -NoProfile -File rebuild/.tools/run-settlement-modelcheck.ps1 pdm run python manage.py makemigrations --check --dry-run
Result:1 real PG case passed35.898s, exit0. Actual funded bank payment4.56 then6.94 exhaust11.50 invoice; saved first correction restores bank93.06 and effective paid6.94, exact JE inverse, no stock/value effects. Model check No changes detected. Initial private writer stage only; subsequent authorization/UI/statement/migration-test changes require later final acceptance. No extra distinct case count from repeats.
Build note: Windows default cp1256 reading of two finance source files caused temporary Arabic mojibake before generation. Recovered original literals with explicit UTF-8 and removed unrelated generated choice-only alterations from NEW unapplied0022; AST comparison against HEAD confirms all existing Arabic finance model/journal literals retained. Existing migrations never edited/deleted for cleanup. Newly generated0021 is an explicit no-op cross-app coordinator, with constraint removal/field addition/replacement atomic in0022 to avoid a weakened-schema gap. No runtime deployment or legacy files affected.

## T306 | failed
Task: R11
Step: R11-M06 supplier_settlement_workflow core boundaries, ADR0114
Date: 2026-11-29
Command: pwsh -NoProfile -File rebuild/.tools/run-settlement-core.ps1 pdm run python manage.py test purchasing_tests.test_payments.SupplierPaymentTests --noinput --verbosity 1 --failfast
Result: overall FAILED after4 cases160.443s; first3 actual bank/correction, current role+safe migration/loss refusal and independent concurrency cases passed at that source stage. Native tamper case incorrectly expected existing financial guards to reject harmless UPDATE id=id; existing finance guards permit identical updates. Changed probes to actual source reason/JE reference/line monetary mutations; threshold/invariants unchanged. Remaining replay/reference/invoice-inverse/saved-map statement cases not executed by failfast. Prior source-key lookup was additionally restricted to branch, shared detail state now recognizes effective payments, and old-stage fixture publication/schema restoration adapted for new nullable finance FK before final rerun. Raw rebuild/.tools/settlement-T306.log retained; this is no-op test expectation failure, not evidence of changed financial mutation acceptance.

## T307 | failed
Task: R11
Step: R11-M06 supplier_settlement_workflow final primary selection, ADR0114
Date: 2026-11-29
Command: pwsh -NoProfile -File rebuild/.tools/run-settlement-final.ps1 pdm run python manage.py test purchasing_tests.test_payments.SupplierPaymentTests purchasing_tests.test_payment_http.SupplierPaymentHttpTests browser_tests.test_supplier_payments_browser --noinput --verbosity 1 --failfast
Result: overall FAILED after4 cases163.617s. First3 final-business-source cases (actual bank partial/full/saved inverse, current role+safe migration/loss refusal and independent invoice/source races) passed; native mutation probe now passed real UPDATE changes, then truncate was denied by PostgreSQL FK with NotSupportedError rather than the test's expected IntegrityError. Corrected to DatabaseError (both are rejection, no successful deletion); no production financial guard relaxed. Failed/unrun remainder targeted next; unchanged heavy first3 not repeated. Raw rebuild/.tools/settlement-T307.log.

## T308 | passed
Task: R11
Step: R11-M06 supplier_settlement_workflow affected/unrun primary cases, ADR0114
Date: 2026-11-29
Command: pwsh -NoProfile -File rebuild/.tools/run-settlement-retry.ps1 pdm run python manage.py test purchasing_tests.test_payments.SupplierPaymentTests.test_native_runtime_tamper_incomplete_source_and_late_failure_rollback purchasing_tests.test_payments.SupplierPaymentTests.test_replay_remaining_funds_duplicate_reference_and_purchase_inverse_guard purchasing_tests.test_payments.SupplierPaymentTests.test_saved_correction_after_blocked_renamed_source_and_statement_totals purchasing_tests.test_payment_http.SupplierPaymentHttpTests browser_tests.test_supplier_payments_browser --noinput --verbosity 1 --failfast
Result:6 actual PG/HTTP/Chromium cases passed256.697s, exit0. With first3 unchanged business-source passes in overall FAILED T307,9 distinct primary cases have latest passing evidence across runs, not an uninterrupted9-case green module. T306/T307 failures retained. Raw rebuild/.tools/settlement-T308.log.
Native proof: actual limited-runtime payment succeeds. Source monetary/reason/header/JE/line tamper and FK-protected truncate deny; incomplete header has no JE and cannot complete; forged saved balance rejects; missing audit and exception after JE restore source/counter/lines/operations/audit snapshots. Actual unrelated90.00 bank withdrawal reduces95.44 to5.44; proposed6.00 remains within invoice outstanding6.94 yet native source guard rejects insufficient funds. Treasury0 service disbursement rejected without effects. Replay source once, changed intent/duplicate normalized reference/overpay deny; actual paid invoice reverse denied both service and native copied header; after exact receipt correction invoice full inverse succeeds. Saved correction after bank rename/config block mirrors original accounts/line snapshots and restores paid/outstanding totals.
HTTP/browser proof: strict CSRF, tampered token, changed bank funding after review and actor-bound token deny before effects; server ignores submitted actor override, owner/accountant direct recording, identical confirmation/correction replay returns same receipt. Receipt escapes reference, protected correction restores allocation. Chromium actual funded bank partial and treasury full, invoice paid state/statement and both corrections on1440 desktop and390 phone-noJS,8 real receipts (including inverses) and no cost pool changes.6 screenshots captured. Initial bank-phone receipt and paid-desktop statement inspected. Checkbox layout subsequently normalized using established workspace fields; final visual rerun follows separately. Generic finance GET/POST flags and direct native generic-inverse probe added/verified in retained selection, not claimed from this earlier UI source.
Limits: single invoice allocation per voucher, SAR/date-today, no grouped transfers/advance/bank API/official/CI/production capacity acceptance. No main app/DB update, deployment, push or legacy deletion; synthetic PostgreSQL16.16/512MB shm and cached PDM runtime only. Supplier returns/M06 and M05 capacity/cutover remain open.

## T309 | failed
Task: R11
Step: R11-M06 affected retained migration/financial scenarios, ADR0114
Date: 2026-11-29
Command: pwsh -NoProfile -File rebuild/.tools/run-settlement-retained.ps1 pdm run python manage.py test purchasing_tests.test_payments.SupplierPaymentTests.test_native_generic_journal_cannot_undo_payment_allocation purchasing_tests.test_payment_http.SupplierPaymentHttpTests.test_csrf_tamper_stale_review_real_confirmation_receipt_and_correction purchasing_tests.test_source_fence.PurchaseSourceFenceTests.test_additive_migration_preserves_genuine_old_purchase_without_claim_backfill purchasing_tests.test_payment_sources.PaymentSourceTests.test_additive_migration_preserves_book_and_refuses_retained_source_loss purchasing_tests.test_statements purchasing_tests.test_posting.CombinedPurchasePostingTests.test_combined_purchase_positive_posting purchasing_tests.test_posting.CombinedPurchasePostingTests.test_zero_total_sample_posting_and_reversal finance_tests.test_journals.JournalTests.test_unbalanced_revision_then_balanced_posting_and_frozen_account_snapshot finance_tests.test_journals.JournalTests.test_reversal_in_later_period_preserves_disabled_accounts_and_original --noinput --verbosity 1 --failfast
Result: overall FAILED after3 cases134.266s. Direct native generic inverse negative probe passed with source-specific error and rollback (not just service denial), actual AP GL balance6.94 equals remaining after4.56 receipt. Updated finance typed-source UI/CSRF/confirmation/receipt/correction case passed. Third old-schema fixture failed because its tracked new-variant admission invoked a CURRENT opening reader while supplier_payment column was intentionally absent in downgraded schema.
Fixture correction: preserve genuine old purchase creation using a covered ordinary variant and the test-only applied-schema publisher (historical persisted fields/models plus real native financial/value completion, current compatible returned object for op FK). It does not bypass old native guards. Current tracked purchase/zero/source preservation retained separately. Restore full current leaf graph after stage roundtrips; old-schema proof reads stage-appropriate raw counts rather than requesting nonexistent new nullable columns. No production fallback/old-reader weakening or fabricated posted source. T309 first2 passes unchanged; remaining failed/unrun10 cases targeted next. Raw rebuild/.tools/settlement-T309.log retained; no full retained-suite passing claim yet.

## T310 | passed
Task: R11
Step: R11-M06 supplier settlement affected retained retry, ADR0114
Date: 2026-11-29
Command: pwsh -NoProfile -File rebuild/.tools/run-settlement-retained-retry.ps1 pdm run python manage.py test purchasing_tests.test_source_fence.PurchaseSourceFenceTests.test_additive_migration_preserves_genuine_old_purchase_without_claim_backfill purchasing_tests.test_payment_sources.PaymentSourceTests.test_additive_migration_preserves_book_and_refuses_retained_source_loss purchasing_tests.test_statements purchasing_tests.test_posting.CombinedPurchasePostingTests.test_combined_purchase_positive_posting purchasing_tests.test_posting.CombinedPurchasePostingTests.test_zero_total_sample_posting_and_reversal finance_tests.test_journals.JournalTests.test_unbalanced_revision_then_balanced_posting_and_frozen_account_snapshot finance_tests.test_journals.JournalTests.test_reversal_in_later_period_preserves_disabled_accounts_and_original --noinput --verbosity 1 --failfast
Command: pwsh -NoProfile -File rebuild/.tools/run-settlement-final-modelcheck.ps1 pdm run python manage.py makemigrations --check --dry-run
Result:10 actual PostgreSQL/HTTP retained cases passed439.203s, exit0. Current model check exit0 No changes detected. Raw rebuild/.tools/settlement-T310.log. Combined with unchanged direct native generic inverse and updated typed finance UI/HTTP cases PASSED inside overall FAILED T309, all12 selected retained scenarios have latest passing evidence; T309 failed fixture retained, no uninterrupted12-case claim.
Historical proof: test-only applied-schema publisher persists actual older finance fields/models under original native journal/value/source guards, then returns a compatible current object for operation FK, never a fabricated financial source. A genuine covered ordinary old purchase is posted at purchasing0003, native guards validated on upgrade, no claim backfill, saved current inverse and refused lossy source downgrade retained. Scope is one covered historical variant; current real ordinary/lot/serial positive purchase and zero receipt/saved inverse separately retained. Source-config roundtrip preserves real opening/epoch/purchase/funding data using stage-appropriate raw counts while new nullable finance column absent, restores full current leaf schema before modern ORM checks, and refuses retained config loss.
Current retention: supplier original/reversed/zero/other-branch/other-supplier/date/current ACL/CSRF/escaping/no-effects projections pass, with exact new paid/outstanding totals and unchanged<65 service query threshold, stable22-record pages. Original mixed ordinary/lot/serial acquisition/input VAT/payable JE and zero-total no-JE correction pass. Manual financial unbalanced draft to balanced frozen-snapshot posting and saved generic inverse into later period with disabled original accounts still pass under new typed source XOR/native hook. No original migrations changed or deleted; new0021 coordinator intentionally no-op and actual finance field/constraint replacement is one0022 transaction.
Limits:20 distinct relevant latest-pass cases across T307/T308/T309/T310 before final repeat (10 new financial/native/HTTP/browser +10 affected older scenarios); count includes named individual successes from failed whole runs, whose failures/final affected retries are preserved. No all-suite/hosted CI, all old migration families, production scale/provider/official assertion. All synthetic isolated PG16.16/512MB/PDM; no operational migration/grants/seed/deploy or push.

## T311 | passed
Task: R11
Step: R11-M06 supplier settlement final responsive receipt and confirmation, ADR0114
Date: 2026-11-29
Command: pwsh -NoProfile -File rebuild/.tools/run-settlement-browser-final.ps1 pdm run python manage.py test browser_tests.test_supplier_payments_browser --noinput --verbosity 1 --failfast
Result:1 real Chromium/PostgreSQL case passed24.765s, exit0, after markup-only shared checkbox layout, actual branch label/read-only select_related and confirmation-bank-transfer notice. This repeats T308's SAME browser case;20 distinct latest-pass scenarios remain, not21. Desktop1440 and phone390 with JavaScript disabled: actual funded bank partial and treasury full, signed CSRF confirmation, recorded receipt, invoice paid state, supplier paid/outstanding statement and exact corrections restore original allocations/source funds; cost pool records unchanged.6 final screenshots under rebuild/.tools/ui-artifacts/supplier-payments-20261129, bank-phone receipt and saved-correction desktop visually inspected; standard checkbox20px aligned with label and correct branch/code printed. Raw rebuild/.tools/settlement-T311.log/stopped QA containers retained.
User-visible outcome: actual invoice-linked payment and saved correction, not preparation-only. Explicit user-approved no-overdraft bank/treasury policy and direct authorized accountant voucher/audit; no external bank API/transfer/cancellation. Source record/correction and statement update are atomic, source-specific inverse only. Current authority/key-binding and exact immutable/native effects proven by earlier cases; signed HTML alone never authorizes a financial source. Source config/proposal inspection's old can_pay/can_finalize flags are non-authoritative, separate actual confirmation service revalidates all business facts.
Environment: cached source overlay/PDM, isolated synthetic PostgreSQL16.16/512MB shm, one suite at a time; no dependency reinstall, source bind into operational app, operational DB reads/writes or deployment/push. Read-only Docker metadata confirms web image optics-rebuild-app:local has no mounts and was not rebuilt/restarted. No legacy source/delete/inventory refresh. Parent supplier returns/M06/M05 capacity/cutover/official/CI gates stay open.

T311 final mandatory checks2026-11-29: `pwsh -NoProfile -File scripts/check-rebuild.ps1` exit0 (existing depth10 fixture warnings), `pwsh -NoProfile -File scripts/check-discovery.ps1` exit0 (781 records,10 linked specs,6 classification/4 comparison boundaries; inventory not refreshed), `git diff --check` exit0, py_compile on new/changed finance/purchasing service/view/model and stage adapter modules exit0. No legacy files deleted or changed. Model check No changes detected recorded T310.


## T312 | passed (arithmetic increment only)
Task: R11
Step: R11-M06 purchase_return_workflow / ADR0115, IN PROGRESS
Date: 2026-11-29
Command: `pdm run python -m unittest purchasing_tests.test_return_amounts -v` (cwd C:/code/osm/optics_tenant/rebuild)
Result:4 pure tests passed in0.011s, exit0. Both saved VAT bases, each two-part partition for quantities1–14, independent-rounding imbalance, explicit zero goods, large exact values under Decimal precision2, malformed/inconsistent saved columns and invalid/boolean/over-return quantities. Derives payable/acquisition/recoverable from allocated net/tax and conserves all original columns on full cumulative return. Uses current PDM environment, no dependency installation.
Limits: amount helper only, no database used or database behavior claimed. No return posting/UI/permissions/tenant/stock/tracking/concurrency/refund/correction acceptance. Q21 pending, parent milestone remains in_progress. No SQL/schema/operational container/legacy data/deletion/push or official gate changes.

T312 mandatory-check first attempt: `pwsh -NoProfile -File scripts/check-rebuild.ps1` exit1, Invalid current or next task: current_task mistakenly contained a milestone description instead of root task ID. Fixed current_task=R11; milestone remains in_progress in its own record. `pwsh -NoProfile -File scripts/check-discovery.ps1` exit0 (781 records/10 specifications/6+4 boundaries, no inventory refresh); `git diff --check` and PDM py_compile for both new Python files exit0.
`T312 final: pwsh -NoProfile -File scripts/check-rebuild.ps1 rerun exit0 after current_task correction; all plan/dependency/evidence checks passed (existing depth10 fixture warnings). Functional purchase_return_workflow remains in_progress; next atomic writer and screens depend on unanswered Q21, with PostgreSQL/native/permissions/concurrency proof still required.


## T313 | passed (decision/document consistency only)
Task: R11
Step: R11-M06/Q21 resolution, ADR0115
Date: 2026-11-29
Commands (repository root): `pwsh -NoProfile -File scripts/check-rebuild.ps1`; `pwsh -NoProfile -File scripts/check-discovery.ps1`; `git diff --check`.
Results: all exit0. Plan dependency/evidence validation passed with existing depth10 fixture warnings; discovery781 tracked legacy records/10 specifications/6 classification+4 comparison checks; no inventory refresh or deletions.
Change: explicit user option1 recorded; excess paid supplier credit retained until separate later refund, no automatic incoming bank/treasury funds or cross-invoice offset. Removed Q21 blocker; current task stays R11 and purchase_return_workflow in_progress. Exact analytical examples and remaining typed writer/native/payment/correction/UI acceptance recorded.
Limits: documentation-only decision adoption; no application/schema/SQL/runtime change, no business tests rerun, no new financial or PostgreSQL acceptance. T312 remains pure arithmetic evidence only. Next actual writer/screens under the approved policy; no push/deployment or parent/official/scale gate closure.


## T314 | passed after three failed smoke attempts
Task: R11
Step: R11-M06/ADR0116 initial original-line purchase return writer smoke
Date: 2026-11-29
Commands: `pwsh -NoProfile -File rebuild/.tools/run-return-smoke.ps1 pdm run python manage.py test purchasing_tests.test_returns.PurchaseReturnTests.test_paid_credit_real_stock_cost_ledger_and_saved_correction --noinput --verbosity 1 --failfast`; same command through run-return-smoke2.ps1, run-return-smoke3.ps1 and run-return-smoke4.ps1.
Results: first failed18.043s at native migration CASE comparison parsing; second failed38.868s at PL/pgSQL branch alias conflicting with record variable; third failed37.329s because StockBalance PK is bigint, not UUID. Fixed the comparisons/alias/cast. Fourth actual PG case passed37.865s, exit0. New source changes stock/original acquisition and typed JE/audit atomically, T11.50/P4.56/full original-line return leaves0 due and4.56 supplier receivable; replay once and saved inverse restore original quantity/value and6.94 due. No cash/bank receipt is created by the return.
Limits: initial smoke only, subsequently extended source validation/positive monetary JE row filtering/current-book and UI need final acceptance. Raw QA container logs retained. No operational schema/deploy/push, official compliance or parent completion.

## T315 | failed (six PG/HTTP cases passed before browser failure)
Task: R11
Step: R11-M06/ADR0116 original-line return acceptance
Date: 2026-11-29
Command: `pwsh -NoProfile -File rebuild/.tools/run-return-accept2.ps1 pdm run python manage.py test purchasing_tests.test_returns.PurchaseReturnTests browser_tests.test_purchase_returns_browser purchasing_tests.test_statements.SupplierInvoiceWorkspaceTests purchasing_tests.test_payments.SupplierPaymentTests.test_actual_bank_partial_full_and_saved_inverse --noinput --verbosity 1 --failfast`
Result: failed1/7 executed in286.747s, exit1. Six new actual PostgreSQL/HTTP tests passed: paid-credit saved correction, tracked partial cumulative rounding/LIFO/current book, runtime/incomplete-source/generic-JE denial/payment correction, same-key/competing quantity concurrency, cashier/foreign permission+mutation/atomic rollback, CSRF/signed tamper/stale review/escaping/actual HTTP inverse. Browser reached actual return receipt/credit but failed on supplier statement: new analytical amounts existed in service but intended template insertion had not matched existing indentation. Applied explicit template patch and added mixed invoice zero monetary JE rows, retained credit low precision and additive migration/dual authority/refused loss/closed period controls. Final confirmation remains pending T316; first six passes are not an overall passing suite or final-code certification.
The earlier run-return-accept.ps1 attempt had two incorrect retained test labels and was intentionally stopped before acceptance; no passing outcome assigned. The next Django runner recreated only its recognized disposable synthetic test database; no legacy/operational DB was used. Raw rebuild/.tools/return-T315.log and stopped synthetic QA containers retained.


## T316 | failed (nine cases passed before retained expectation failure)
Task: R11
Step: R11-M06/ADR0116 original-line return final source and browser acceptance
Date: 2026-11-29
Command: `pwsh -NoProfile -File rebuild/.tools/run-return-accept3.ps1 pdm run python manage.py test purchasing_tests.test_returns.PurchaseReturnTests browser_tests.test_purchase_returns_browser purchasing_tests.test_statements.SupplierInvoiceWorkspaceTests.test_exact_totals_due_boundaries_saved_reversal_zero_and_supplier_scope purchasing_tests.test_statements.SupplierInvoiceWorkspaceTests.test_full_result_aggregates_and_stable_pagination purchasing_tests.test_payments.SupplierPaymentTests.test_actual_bank_partial_full_and_saved_inverse --noinput --verbosity 2 --failfast`
Result: failed1/10 executed421.959s, exit1. All8 new PostgreSQL/HTTP cases and1 actual desktop/phone-noJS browser case passed. New native source/credit/cost/stock/JE/audit, typed generic-inverse denial, positive limited SQL runtime, missing audit and incomplete header rollback, same-key/competing source commands, signed CSRF/stale/escaping/actual inverse, partial tracked cumulative rounding/LIFO/current book, mixed invoice zero JE components/free serial, actual dual-role actor/branch withdrawal/closed period, existing-source migration downgrade/reapply preservation and retained-source refused-loss all passed. New source IDs/counters/effects are real PostgreSQL, not mocks of successful posting. Native missing-audit negative uses deliberate audit omission; interrupted service negative separately verifies rollback.
The next retained statement case failed only exact dictionary shape: expected summary lacked newly added returned_total and supplier_receivable_total. Added explicit Decimal0 expectations for both, preserving all original value/filter/reversal/zero/source assertions and query limit. Remaining retained cases were not executed. Raw rebuild/.tools/return-T316.log retained. No whole-suite pass or hosted/official/scale/operational deployment claim.

## T317 | passed
Task: R11
Step: R11-M06/ADR0116 final affected cases and full-paid credit boundary
Date: 2026-11-29
Command: `pwsh -NoProfile -File rebuild/.tools/run-return-final.ps1 pdm run python manage.py test purchasing_tests.test_returns.PurchaseReturnTests.test_full_paid_credit_no_bank_receipt_reserved_denial_and_native_invoice_fence browser_tests.test_purchase_returns_browser purchasing_tests.test_statements.SupplierInvoiceWorkspaceTests.test_exact_totals_due_boundaries_saved_reversal_zero_and_supplier_scope purchasing_tests.test_statements.SupplierInvoiceWorkspaceTests.test_full_result_aggregates_and_stable_pagination purchasing_tests.test_payments.SupplierPaymentTests.test_actual_bank_partial_full_and_saved_inverse --noinput --verbosity 2 --failfast`
Result:5 passed340.511s, exit0. New full-paid11.50 return retains11.50 receivable, exact bank source funds unchanged; actual full reservation denies return without effects, actual release permits it. Direct SQL invoice inverse is denied while a return remains even after its payment is corrected. Native omitted-audit rejection rolls back source, movements, pools, entries, complete JournalCounter values and JournalOperation records.
Final browser repeats T316's SAME case after markup-only monetary decimal formatting, primary buttons and page title focus. Actual bank partial payment then return/credit/statement, saved return correction and payment correction on1440 desktop and390 phone with JavaScript disabled. Six PNGs under rebuild/.tools/ui-artifacts/purchase-returns-20261129; desktop review, phone statement and final phone receipt inspected visually. Decimal separator consistent, checkbox aligned, no horizontal overflow; exact original pool quantities/values restored (audit/version history retained). Retained original invoice zero/full correction/source filters, full-result totals/stable22-row pagination/<65 query limit and original bank partial/full/saved-payment inverse pass.
Across T316/T317:13 distinct latest-pass relevant scenarios, not14 (browser repeated). T314/T315 overlap and their failures remain recorded. Source models/atomic migration/permissions preserve old behavior; no full-suite/CI/all I01-I20/provider/production capacity assertion. Final weighted-average acquisition-unavailable boundary remains separate T318.
Environment: cached Linux/PDM and PostgreSQL16.16 synthetic dedicated test database,512MB shm; one suite at a time, no dependency reinstall. No operational image/schema/grant/data update, external transfer, legacy changes/deletions/inventory refresh or push. Raw rebuild/.tools/return-T317.log retained.


## T318 | passed
Task: R11
Step: R11-M06/ADR0116 original acquisition unavailable boundary
Date: 2026-11-29
Command: `pwsh -NoProfile -File rebuild/.tools/run-return-cost-boundary.ps1 pdm run python manage.py test purchasing_tests.test_returns.PurchaseReturnTests.test_original_acquisition_unavailable_after_real_weighted_average_issue --noinput --verbosity 2 --failfast`
Result:1 passed74.487s, exit0. Real original return and saved inverse remain in the current book, then a real new SAR100 original purchase, actual valued reservation/weighted-average issue consume all but one physical unit. Exactly one unit is available while remaining pool value is less than the original acquisition100; native return header rejects original acquisition unavailable before any source/stock/value/JE/audit/counter/operation effects. Complete before/after snapshots match. Demonstrates original acquisition basis rather than repricing the supplier return to today's lower average, with new typed return history accepted by subsequent actual daily stock operations.
Final evidence scope:14 distinct relevant latest-pass scenarios across T316/T317/T318 (10 new PostgreSQL/HTTP,1 new browser journey,3 retained payment/statement cases). Earlier failed overall runs remain failed; counts include named successful individual cases in T316. Not an uninterrupted14-case run/full suite/CI/all I01-I20, every old migration family, production scale or provider/official verification. Arithmetic T312 and smoke T314 are not extra distinct final functional cases. Only final declaration/import cleanup in test module avoids accidentally rediscovering imported fixture TestCase classes; no application semantics changed after T316 financial validation, and T317 validates final markup.
Final model check: `pwsh -NoProfile -File rebuild/.tools/run-return-migrations.ps1 pdm run python manage.py makemigrations --check --dry-run` exit0, No changes detected. PDM py_compile on new return service/views/tests, migrations, cost book and browser module exit0. Readonly Docker metadata: operational optics-rebuild-web-1 still optics-rebuild-app:local, no source mounts; no rebuild/restart/migration/grants or operational data writes. No legacy changes/deletion or push. Raw rebuild/.tools/return-T318.log retained.
Next: actual separate supplier-credit refund receipt/correction with native protection against consuming refunded credits, then composed M06 acceptance; Q21 stays resolved, no automatic refund/cross-invoice offset. Grouped multi-line vouchers are an efficiency extension, not implemented by this single-original-line voucher.

T318 final mandatory checks2026-11-29: `pwsh -NoProfile -File scripts/check-rebuild.ps1` exit0 (existing depth10 fixture warnings); `pwsh -NoProfile -File scripts/check-discovery.ps1` exit0 (781 legacy records/10 specifications/6 classification+4 comparison boundaries, no refresh); `git diff --check` exit0; `pdm run python -m py_compile` on all changed/new purchasing, inventory, finance, role/grant/URL/label and browser modules/migrations exit0. No legacy files deleted. STATUS retains purchase_return_workflow in_progress with next actual supplier-credit refund/correction and remaining M06 composed acceptance; no further Q21 question.


## T319 | passed after two failed smoke attempts
Task: R11
Step: R11-M06/ADR0117 actual supplier refund smoke
Date: 2026-11-29
Commands: `pwsh -NoProfile -File rebuild/.tools/run-refund-smoke.ps1 pdm run python manage.py test purchasing_tests.test_refunds.SupplierRefundTests.test_actual_partial_full_bank_treasury_and_saved_corrections --noinput --verbosity 2 --failfast`; same through run-refund-smoke2.ps1 and run-refund-smoke3.ps1.
Results: first failed41.558s because payable account DTO omitted explicit id; fixed full saved-account shape. Second failed38.821s at native helper parameter data conflicting with supplier.data; renamed parameter packet. Third actual PG case passed43.496s, exit0. Bank4.56 plus treasury6.94 exhaust actual invoice credit11.50; saved inverses restore it. Purpose payment remains exactly11.50 rather than miscounting incoming refund allocations; stock/value sources unchanged.
Limits: initial receipt/correction smoke only; composed/HTTP/native/concurrency/migration/browser/retained acceptance follows. Raw stopped QA container logs retained; no production/external funds/compliance claim.

## T320 | failed (five new cases passed before fixture-contract error)
Task: R11
Step: R11-M06/ADR0117 full supplier credit receipt acceptance
Date: 2026-11-29
Command: `pwsh -NoProfile -File rebuild/.tools/run-refund-accept.ps1 pdm run python manage.py test purchasing_tests.test_refunds.SupplierRefundTests browser_tests.test_supplier_refunds_browser purchasing_tests.test_payments.SupplierPaymentTests.test_actual_bank_partial_full_and_saved_inverse purchasing_tests.test_returns.PurchaseReturnTests.test_partial_tracked_cumulative_rounding_lifo_and_current_book purchasing_tests.test_statements.SupplierInvoiceWorkspaceTests.test_full_result_aggregates_and_stable_pagination purchasing_tests.test_statements.SupplierInvoiceWorkspaceTests.test_exact_totals_due_boundaries_saved_reversal_zero_and_supplier_scope --noinput --verbosity 2 --failfast`
Result: failed1/6 executed268.024s, exit1. Actual composed purchase/payment/return/partial bank+treasury refund/all saved inverses/original invoice correction matched AP debit/credit and original opening pool20.00/current-book sources/ledger; fixed existing voided-invoice analytical balance to0 rather than displaying an extinguished gross obligation. Real historical payment was created under pre-purpose physical schema using historical header model, unchanged actual native guards, actual typed journal/operation/counter/audit and checked completion; after additive upgrade purpose=payment and credit_before=NULL, preserving unknown historical credit. The only in-memory adapter supplies existing historical header PK to unchanged current finance FK; no old native bypass or production fallback. Actual accountant receipt/branch withdrawal/closed period/refused retained refund loss passed. HTTP CSRF/tamper/stale signed credit/escaping/actor override ignored/purpose-specific receipt/actual saved inverse, independent same-key/competing credit, and limited-runtime/native dependency/audit/incomplete source/generic inverse/immutability passed.
Sixth case reached insufficient correction-funds denial and then failed fixture call blocking a destination with account_code='' instead of the existing contract's None. Corrected fixture to None; no source policy change. Remaining browser/retained cases were not run. Before retry added explicit native wrong-purpose inverse/cashier checks, a graceful422 and invoice link for an unavailable/voided refund preparation, and explicit branch scope on refund history. Raw rebuild/.tools/refund-T320.log retained. No overall passing suite or operational deployment.


## T321 | passed
Task: R11
Step: R11-M06/ADR0117 final supplier refund, composed closure and affected acceptance
Date: 2026-11-29
Command: `pwsh -NoProfile -File rebuild/.tools/run-refund-final.ps1 pdm run python manage.py test purchasing_tests.test_refunds.SupplierRefundTests.test_actual_partial_full_bank_treasury_and_saved_corrections purchasing_tests.test_refunds.SupplierRefundTests.test_native_runtime_credit_dependencies_purpose_and_atomic_audit purchasing_tests.test_refunds.SupplierRefundTests.test_stale_reference_saved_blocked_destination_and_insufficient_correction_funds browser_tests.test_supplier_refunds_browser purchasing_tests.test_payments.SupplierPaymentTests.test_actual_bank_partial_full_and_saved_inverse purchasing_tests.test_returns.PurchaseReturnTests.test_partial_tracked_cumulative_rounding_lifo_and_current_book purchasing_tests.test_statements.SupplierInvoiceWorkspaceTests.test_full_result_aggregates_and_stable_pagination purchasing_tests.test_statements.SupplierInvoiceWorkspaceTests.test_exact_totals_due_boundaries_saved_reversal_zero_and_supplier_scope --noinput --verbosity 2 --failfast`
Result:8 passed353.956s, exit0. Actual partial bank/full treasury refunds and full saved correction cycle, original stock/value/AP/ledger restoration and voided-invoice no balance; unavailable refund preparation422 with invoice navigation. Typed source-purposes cannot switch through an UPDATE or new inverse; current cashier/foreign actor denied. Native direct service-check bypass still prevents consuming refunded credit from payment/return inverse. Positive limited SQL runtime; exact incomplete/audit/generic inverse negatives roll back source/lines/counter/operations. Same-key exact replay, changed payload/duplicate permanent source reference/stale prepared state/over-refund denial, real withdrawal causing insufficient correction funds, explicit funding and saved-account correction after configuration blocked all pass.
Browser: actual desktop1440 and phone390-noJS CSRF payment -> original return -> bank2.00 + treasury2.56 receipt -> statement -> both refund inverses -> return inverse -> payment inverse; final paid/returned/refunded/credit0 and original pool quantities/values restored. Six screenshots in rebuild/.tools/ui-artifacts/supplier-refunds-20261129; phone bank receipt and desktop saved correction inspected. Found currency token wrapping at phone width; subsequent style-only .money nowrap fix requires T322 repeat. No financial semantics changed by that fix.
Retained: original outgoing bank partial/full/saved inverse, original tracked partial return/rounding/LIFO/current book, full-result22-row pagination with unchanged<65 query budget, original statement totals/due boundaries/source filtering/zero/correction/deactivated supplier all pass with explicit refunded_total0 in retained exact summary.
Across T320/T321:11 distinct latest-pass relevant scenarios (6 new PostgreSQL/HTTP,1 new browser,4 retained). Actual/historical/HTTP/concurrency/native individual passes in overall-failed T320 are identified there; final affected8 pass together. Not an uninterrupted11-case/full-suite/CI/all I01-I20/production scale/official/provider result. T319 smoke repeats the same actual receipt scenario, not an additional case. Raw rebuild/.tools/refund-T321.log retained; no operational deployment, legacy change/deletion/inventory refresh, external bank transfer or push.
Model check: `pwsh -NoProfile -File rebuild/.tools/run-return-migrations.ps1 pdm run python manage.py makemigrations --check --dry-run` exit0, No changes detected. Readonly Docker metadata still optics-rebuild-app:local and no source mounts; no operational DB reads/writes or migrations.


## T322 | passed
Task: R11
Step: R11-M06/ADR0117 final mobile receipt presentation
Date: 2026-11-29
Command: `pwsh -NoProfile -File rebuild/.tools/run-refund-browser-final.ps1 pdm run python manage.py test browser_tests.test_supplier_refunds_browser --noinput --verbosity 1 --failfast`
Result:1 repeated Chromium/PostgreSQL browser case passed31.986s, exit0. Markup/CSS only adds inline-block nowrap to new refund money tokens, so phone credit2.56 SAR stays together; no financial/source changes. Same desktop1440 and phone390-noJS actual bank+treasury receipts/statement/saved corrections/return and outgoing-payment inverses as T321. Final phone bank receipt re-inspected; six screenshots retained under rebuild/.tools/ui-artifacts/supplier-refunds-20261129. Counter/history increments intentionally persist; exact source pool quantities/values and zero effective paid/returned/refunded/credit after the browser cycle still match. Raw rebuild/.tools/refund-T322.log retained.
Count remains11 distinct relevant latest-pass scenarios across T320/T321/T322, not12; browser repeats. Failed whole T320 and earlier smoke failures retained. Final static labels correction places supplier refund and purchase-return audit labels in EVENT_LABELS (permissions remain in ACTION_LABELS); PDM import assertions for all6 keys passed, no financial or permission semantic change. No tests invented for label-only dictionary correction, and no full suite/CI/official/scale assertion.
Acceptance: R11-M06 first per-invoice settlement/per-original-line return/SAR supplier credit+actual separate refund/source reconciliation scope completed locally; next R11-M07 credit/wholesale terms. Parent R11 and unfinished M05 large-catalogue/long-history/prefix/cutover, production and official/provider gates remain open. No operational deploy/migrate/grants/seed, legacy deletion/inventory refresh, external bank call or push.

T322 final mandatory checks2026-11-29: `pwsh -NoProfile -File scripts/check-rebuild.ps1` exit0 including actual completed M06 dependency/evidence checks (existing depth10 fixture warnings); `pwsh -NoProfile -File scripts/check-discovery.ps1` exit0 (781 legacy records/10 specifications/6 classification+4 comparison boundaries, inventory not refreshed); `git diff --check` exit0; `pdm run python -m py_compile` on all new/changed purchasing services/views/models/migrations/tests, finance source kind migration/model, roles/grants/URLs/labels and browser module exit0. STATUS ends with M06/purchase_return_workflow done locally and next R11-M07 pending; unresolved M05 scale/cutover/official/hosted/deployment gates retained. No legacy file or existing migration deletion.

## T323 | passed
Task: R11
Step: R11-M07/ADR0118 initial commercial directory/terms source smoke
Date: 2026-11-29
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-smoke.ps1 pdm run python manage.py test wholesale_tests.test_customers.TradeCustomerTests.test_actual_profile_terms_revision_and_read --noinput --verbosity 2 --failfast`
Result:1 PostgreSQL case passed38.090s, exit0, synthetic tenant schemas/container optics-rebuild-trade-smoke-20261129. Actual create/revise/read, exact terms and preserved stock/JE/clinical state. Initial source only; later final-source assertions/privacy and native/HTTP/browser acceptance recorded separately. Repeated actual-profile case does not add a distinct scenario. No operational/legacy database, deployment or push.

## T324 | failed
Task: R11
Step: R11-M07/ADR0118 directory, terms, native guards, HTTP and browser acceptance
Date: 2026-11-29
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-accept.ps1 pdm run python manage.py test wholesale_tests.test_customers.TradeCustomerTests browser_tests.test_trade_customers_browser --noinput --verbosity 2 --failfast`
Result:6 cases ran247.918s, overall FAILED(errors=1), exit1. Five actual PostgreSQL/HTTP cases passed: profile/strict terms/failure/no posting; branch removal/current replay/history/limit privacy/accountant no clinical SQL/foreign actor; real CSRF/escaping/owner write/22-row stable pagination<65 queries; positive limited SQL runtime and missing audit/incomplete/malformed/immutable/refused-loss rollback; same-key/changed-intent/stale/independent simultaneous revisions. Browser desktop create/edit/read/deactivation passed before phone startup failed on hidden workspaces navigation link with JavaScript disabled (Locator.click timeout at test line33). No application source failure established by this timeout. Retained desktop screenshots and raw rebuild/.tools/trade-T324.log.
Correction: phone test enters /trade-customers/ directly, matching established no-JS functional-screen tests; desktop still follows real nav. Shared mobile menu requires JS and its no-JS accessibility is not claimed. Only affected browser case rerun in T325; five passing database cases remain individually identified, not a claimed uninterrupted full six-case pass. No retail/price/exposure/credit/posting/provider/operational deployment changed.

## T325 | passed
Task: R11
Step: R11-M07/ADR0118 affected desktop/phone-noJS directory browser repeat
Date: 2026-11-29
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-browser-final.ps1 pdm run python manage.py test browser_tests.test_trade_customers_browser --noinput --verbosity 2 --failfast`
Result:1 Chromium/PostgreSQL browser case passed28.237s, exit0. Actual desktop1440 navigation and phone390-noJS direct screen entry; owner create2500SAR/45days, revise3000, saved reason/version, branch reader no configured limit/edit/history, deactivate/read,2 masters/6 revisions, no clinical customers/stock movement/JE. Six final screenshots retained under rebuild/.tools/ui-artifacts/trade-customers-20261129; phone form/owner detail and desktop reader inspected, no horizontal overflow and money stays together. Shared mobile menu depends on JS, so no-JS menu accessibility is not claimed. Browser fixture entry only changed after T324; application source unchanged. Raw rebuild/.tools/trade-T325.log retained.
Across T324/T325: six distinct latest-pass cases (five actual PG/HTTP + one browser); T323 smoke repeats one. Overall T324 remains failed, no uninterrupted full-six-case/full-suite/CI/all I01–I20/scale/provider result. Model check2026-11-29: `pwsh -NoProfile -File rebuild/.tools/run-trade-migrations.ps1 pdm run python manage.py makemigrations --check --dry-run` exit0, No changes detected.
Directory/terms increment accepted locally only. Q18 configured shared limit/hard-block contract resolved; no actual exposure/credit-sale/collection writer. M07 stays in_progress; next typed commercial-specific pricing preserving existing quote priority/retail source snapshots. No existing migrations/legacy files deleted, no inventory refresh, secrets copied, operational DB/migrate/grants/seed/deploy, external financial call or git push. M05 large-catalogue/long-history/prefix/cutover, R13 official/provider and R14 hosted gates remain as recorded.

T325 final mandatory checks2026-11-29: pwsh -NoProfile -File scripts/check-rebuild.ps1 exit0 (existing depth10 fixture warnings); pwsh -NoProfile -File scripts/check-discovery.ps1 exit0 (781 legacy records/10 specifications/6 classification+4 comparison boundaries; no inventory refresh). PDM py_compile17 new/changed wholesale/config/access/roles/workspace/browser files exit0. Initial git diff --check exit1 for one new trailing blank line in workspace/nav.html; removed only that blank line, then git -c core.safecrlf=false diff --check exit0. No functional source change or extra test run needed for EOF whitespace. STATUS retains M07 in_progress with next commercial pricing and unresolved M05/official/hosted/deployment gates.

## T326 | passed
Task: R11
Step: R11-M07/ADR0118 typed commercial pricing and retained catalog acceptance
Date: 2026-11-29
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-pricing.ps1 pdm run python manage.py test wholesale_tests.test_pricing browser_tests.test_trade_pricing_browser catalog_tests.test_catalog.CatalogTests.test_price_precedence_quantity_and_zero_special_price catalog_tests.test_catalog.CatalogTests.test_channels_date_endpoints_and_exact_decimal_totals catalog_tests.test_catalog.CatalogTests.test_customer_branch_and_quote_permissions_are_live catalog_tests.test_catalog.CatalogTests.test_rule_disabled_without_deletion_and_snapshot_does_not_change catalog_tests.test_catalog.CatalogTests.test_runtime_grants_protect_identity_and_rule_content_but_allow_price_and_disable --noinput --verbosity 2 --failfast`
Result:10 passed449.658s, exit0, synthetic PostgreSQL16/Chromium in optics-rebuild-trade-pricing-20261129. Four new PostgreSQL/HTTP cases: shared precedence/customer→branch→general→base, quantity/date-inclusive endpoints/zero price/19.99×3 exact59.97 tax-exclusive, typed snapshot version and no clinical SQL; live actor/customer/branch/foreign/revoked scope, wrong-rule disable, no clinical linkage, CSRF and submitted scope overrides; old-rule forward preservation, native shape/uniqueness/limited runtime positive and refused commercial-loss migration; independent overlapping writers one saved/one rejected, direct ambiguous equal ranks fail closed. Deactivated customer refuses create/quote, still permits scoped rule disable. Saving/quoting adds no stock/JE/patient/prescription source.
Browser case: authenticated owner creates price19.99 from2 units, previews3/59.97, branch reader quotes without management/list, owner stops saved row and preview falls back to300.00 for3 units. Desktop1440 and phone390 without JS using direct profile entry, both reach price screen by actual profile link. Two retained disabled rules, no medical/JE/stock source. Six screenshots in rebuild/.tools/ui-artifacts/trade-pricing-20261129; raw rebuild/.tools/trade-pricing-T326.log retained. Shared mobile menu still needs JS; no no-JS menu claim.
Five retained actual catalog cases: clinical/customer/branch/general/quantity/zero priority, channel/date/exact totals, live clinical/branch quote permissions, disabled-rule/saved snapshot behavior, SQL runtime immutable rule content with allowed active-only change. This is10 targeted scenarios, not full-suite/hosted CI/scale/official/provider or M08 credit exposure/reservation/collection evidence.
Model check: `pwsh -NoProfile -File rebuild/.tools/run-trade-price-migrations.ps1 pdm run python manage.py makemigrations --check --dry-run` exit0, No changes detected. `pdm run python -c` py_compile of8 new/changed catalog/services/wholesale/views/pricing/tests/browser/config/migration files exit0.
Acceptance: M07 complete locally for directory/terms/pricing/exposure policy (directory evidence T324/T325 and original failed T324 preserved). Next M08 actual credit-sale confirmation/exposure across branches/due balances/allocated collection with native source/concurrency/reversal proof. Existing fully-paid retail delivery unchanged. No existing migration/legacy deletion, inventory refresh, operational DB use/migrate/grants/deploy/seed, external calls or push. Existing dirty work preserved; official/provider/M05 scale/prefix/cutover and hosted gates remain open.

T326 visual review: final phone owner and branch-reader previews plus desktop disabled-rule fallback inspected; no horizontal overflow, exact currency stays together, reader receives no rule management/form/list. No presentation change or repeat test required.

T326 mandatory check first attempt: pwsh -NoProfile -File scripts/check-rebuild.ps1 exit1, No passing step evidence, because completed M07 inherited overall-failed T324 in its completion evidence array. Removed T324 from completion-only evidence (kept exact failed run, five individually passing cases and limitations in TEST_LOG/progress); completion array uses passed T323/T325/T326. No test outcome reclassified and no checker weakened. Final repeat below.

T326 final checks2026-11-29: pwsh -NoProfile -File scripts/check-rebuild.ps1 repeat exit0 with existing depth10 test-fixture warnings; pwsh -NoProfile -File scripts/check-discovery.ps1 exit0 (781 legacy records/10 specifications/6 classification+4 inventory comparison boundaries, no refresh); git -c core.safecrlf=false diff --check exit0. Eight Python files compile and model drift check pass as above. STATUS next_step R11-M08, M06/M07 dependencies done locally, M08 pending until its implementation turn; unresolved M05 capacity/prefix/cutover and official/provider/hosted/deployment gates retained. No legacy or migration deletion.

## T327 | passed
Task: R11
Step: R11-M08/ADR0119 independent commercial credit order drafts
Date: 2026-11-29
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-orders.ps1 pdm run python manage.py test wholesale_tests.test_orders browser_tests.test_trade_orders_browser sales_tests.test_tax_amounts --noinput --verbosity 2 --failfast`
Result:15 passed233.358s, exit0, synthetic PostgreSQL16/Chromium optics-rebuild-trade-orders-20261129. Four PG/HTTP scenarios: actual draft/save/revise/replay/cancel/history, exact200.00 including26.09 VAT after line10/document20 discount, saved100 unit source remains after current120 price edit; unknown seller/missing or blocked tax/bad fields/excess discount failures, current cashier+catalog reader and real foreign/revoked scope, CSRF and posted branch/customer/state/payable cannot replace server scope/totals; positive limited SQL runtime and native master/revision immutability, incomplete/missing audit/invalid confirmed state/refused downgrade preserve rows; independent same-key one revision and competing expected-version one success/one stale. No clinical SQL needed for draft save and no patient/prescription/JE/stock/shift/retail order/quote effects.
Browser: actual authenticated profile→order list→new multi-line draft; add second line without JS, save315.00 from two units100 plus one unit100 at15% less line10/document20; revise document discount30→305.00, cancel preserves version3 and removes edit control. Desktop1440 and phone390-noJS direct profile entry; two masters/six revisions, no patient/JE/stock/shift/retail order. Six screenshots in rebuild/.tools/ui-artifacts/trade-orders-20261129; raw rebuild/.tools/trade-orders-T327.log retained. Shared mobile navigation still needs JS; no no-JS menu claim.
Ten retained pure tax/discount arithmetic cases pass, separate from actual PostgreSQL source claims. No full-suite/hosted CI/scale/official/provider or global credit-reservation/concurrency claim. Native draft checks are not price-source certification for financial posting; actual confirmation must revalidate source/terms/tax and acquire exposure.
Model check2026-11-29: `pwsh -NoProfile -File rebuild/.tools/run-trade-price-migrations.ps1 pdm run python manage.py makemigrations --check --dry-run` exit0, No changes detected. PDM py_compile12 new/changed wholesale/model/service/views/native migration/PG/browser/policy/roles/URLs/labels files exit0.
Acceptance is draft-only: M08 stays in_progress, next actual source-native confirm/global customer exposure reservation and saved release/inverse, then invoice/due transfer/allocated collection. M06/M07 done dependencies retained. No operational migrate/grants/seed/deploy, legacy DB/files/migration deletion/inventory refresh, external financial/provider call or git push. M05 scale/prefix/cutover and official/provider/hosted gates stay open.

## T328 | passed
Task: R11
Step: R11-M08/ADR0119 final phone cancellation field presentation
Date: 2026-11-29
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-orders-final.ps1 pdm run python manage.py test browser_tests.test_trade_orders_browser --noinput --verbosity 1 --failfast`
Result:1 repeated browser case passed27.079s, exit0. T327 screenshots showed raw narrow cancellation input; presentation-only template change adds existing control class and paragraph grouping. No service/model/native/policy change. Actual desktop1440 and phone390-noJS add-line/save315.00/edit305.00/cancel version3, exact2 masters/6 revisions and zero patient/stock/JE/shift/retail orders repeated successfully. Final saved phone screenshot re-inspected: full-width usable reason field, money and source rows within viewport. Six artifacts retained under rebuild/.tools/ui-artifacts/trade-orders-20261129; raw rebuild/.tools/trade-orders-T328.log.
Count remains15 distinct latest-pass cases across T327/T328 (4 new PG/HTTP,1 repeated browser,10 retained pure amounts), not16. No full suite/CI/scale/global credit-source approval or official/provider claim. Initial Python source-edit helper quote errors performed no write; corrected using structured patch, no verification result reclassified.
Final checks2026-11-29: `pwsh -NoProfile -File scripts/check-rebuild.ps1` exit0 (existing depth10 fixture warnings); `pwsh -NoProfile -File scripts/check-discovery.ps1` exit0 (781 legacy records/10 specifications/6 classification+4 inventory comparison boundaries; inventory not refreshed); `git -c core.safecrlf=false diff --check` exit0. PDM compile12 and migration model check passed in T327; no Python/model change after those checks. No existing migration or legacy deletion, runtime update, operational migration/grant/seed/deploy or push.
STATUS remains R11-M08 in_progress, next actual confirmation/source-native global exposure reservation and auditable release/correction, then due invoice transfer without double count/allocated collection and composed acceptance. M05 scale/prefix/cutover and official/provider/hosted gates remain open. Retail fully-paid delivery unchanged.

## T329 | failed
Task: R11
Step: R11-M08/ADR0120 initial company-wide credit acceptance
Date: 2026-11-30
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-credit.ps1 pdm run python manage.py test wholesale_tests.test_credit browser_tests.test_trade_credit_browser wholesale_tests.test_orders.TradeOrderTests.test_actual_draft_versions_snapshot_replay_cancel_and_no_posting wholesale_tests.test_orders.TradeOrderTests.test_native_runtime_audit_incomplete_and_retained_loss --noinput --verbosity 2 --failfast`
Result:5 ran230.520s, overall FAILED(failures=1), exit1. Four PG cases passed individually: actual amount/percentage reserve/release/saved source/replay, competing branches/exact limit/released capacity, current sources/role/foreign/revoked/CSRF/action resubmit, independent same-key approval. Fifth native case failed test line113 DatabaseError not raised: UPDATE on an empty release table affects zero rows and invokes no row trigger. No application guard escape established by that expectation. Replaced the empty UPDATE assertion with actual statement-level TRUNCATE guard; retained UPDATE on the nonempty commitment table. Browser and retained cases did not run because failfast. Raw rebuild/.tools/trade-credit-T329.log retained.
Also added explicit catalog0003 dependency to wholesale0003: native credit pricing requires typed trade_customer column, and retained rollback-test restoration must restore that prerequisite. No financial/service/native function change after initial run. T330 reruns affected native case, browser and retained draft/native cases, not the four already-passing cases. Whole T329 remains failed; no uninterrupted8-case result claimed.

## T330 | passed
Task: R11
Step: R11-M08/ADR0120 native company-wide commercial credit commitments
Date: 2026-11-30
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-credit-final.ps1 pdm run python manage.py test wholesale_tests.test_credit.CreditTests.test_native_bypass_amount_limit_audit_order_fence_and_loss browser_tests.test_trade_credit_browser wholesale_tests.test_orders.TradeOrderTests.test_actual_draft_versions_snapshot_replay_cancel_and_no_posting wholesale_tests.test_orders.TradeOrderTests.test_native_runtime_audit_incomplete_and_retained_loss --noinput --verbosity 2 --failfast`
Result:4 passed174.371s, exit0, synthetic PostgreSQL16/Chromium optics-rebuild-trade-credit-final-20261130. Affected native case: positive restricted SQL runtime reserve/release, raw order source edit/cancel fence, direct service-check bypass still rejects overlimit and deliberately understated draft1.00 versus actual200, missing audit/release cancellation rollback and refused retained-source downgrade. Alongside four PG/HTTP passes in overall-failed T329: discounted200.00 and percentage93.15 exact source reservation/release/replay, source/terms/price stale rejection, current manager minimal DTO/cashier/foreign/revoked/CSRF/route scope/tamper/action replay, independent cross-branch115+115 at limit200 one approval/one refusal and released capacity, formal230 exact equality, independent same-key one source. Eight distinct latest-pass cases across T329/T330 (5 new PG/HTTP,1 browser,2 retained), not an uninterrupted8-case result.
Browser: authenticated owner review115.00→reserve credit→no draft edit, branch reader no release control, owner explicit release+saved cancel. Desktop1440 and phone390-noJS direct order entry;2 commitments/2 releases/4 saved order revisions, no clinical customer/stock movement/JE. Six screenshots under rebuild/.tools/ui-artifacts/trade-credit-20261130 and raw rebuild/.tools/trade-credit-T330.log. Shared mobile menu still needs JS; no no-JS menu claim.
Two retained PG cases: original draft create/edit/saved-source/replay/cancel/no posting; native draft/runtime/audit/incomplete/confirmed-state/loss protections. Updated only migration-test cleanup to restore current wholesale0003 leaf after expected refused0002 downgrade, preserving original strict historical guard and source assertions. No existing migration file changed or removed.
Native amount proof covers current payable source and held credit conservation, not full fiscal net/VAT posting certification. There is no commercial invoice/debt writer yet; no fake overdue ledger/seed or claim of overdue invoice acceptance. Future actual due/open-balance/transfer gate required before invoice activation. No stock/delivery/JE/invoice/payment/retail rule changes, official/provider/scale/full-suite/hosted CI result or operational migration/deploy/grants/seed/push.
Checks2026-11-30: `pwsh -NoProfile -File rebuild/.tools/run-trade-price-migrations.ps1 pdm run python manage.py makemigrations --check --dry-run` exit0, No changes detected. PDM py_compile13 changed/new source/model/native migration/view/policy/role/URL/PG/browser files exit0. `pwsh -NoProfile -File scripts/check-discovery.ps1` exit0 (781 legacy records/10 specifications/6 classification+4 inventory comparison boundaries; no inventory refresh). No legacy/migration deletion or operational DB use.

T330 final visual review2026-11-30: actual phone review/held state and desktop saved release inspected; readable amount and reason, no horizontal overflow, no other-branch balances or unauthorized release/edit controls. No presentation fix or repeat needed.
Final mandatory checks2026-11-30: `pwsh -NoProfile -File scripts/check-rebuild.ps1` exit0 including dependency/evidence checks and existing depth10 serialization fixture warnings; `pwsh -NoProfile -File scripts/check-discovery.ps1` exit0 as recorded above; `git -c core.safecrlf=false diff --check` exit0. Final PDM py_compile13 files repeated after migration-edge/test correction and passed. Model drift check repeated with explicit catalog0003 dependency and passed No changes detected. New migration only, no old migration/legacy deletion or inventory refresh.
STATUS ends R11-M08 in_progress with T330 passing completion evidence and historical T329 failure/individual passes preserved in TEST_LOG/progress. Next due-invoice/debt/overdue/commitment-transfer and collection source remain unimplemented; no stock/delivery/invoice/official/payment activation or operational deployment. Existing M05 capacity/prefix/cutover, provider/hosted and runtime-release gates remain unresolved. No push/remotes/legacy database action.

## T331 | passed
Task: R11
Step: R11-M08/ADR0121 commercial due invoice financial review
Date: 2026-11-30
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-invoice-review.ps1 pdm run python manage.py test wholesale_tests.test_invoice_review browser_tests.test_trade_invoice_review_browser sales_tests.test_billing.BillingPreparationTests.test_preview_balanced_frozen_prices_no_side_effects_and_cashier_redaction sales_tests.test_billing.BillingPreparationTests.test_rounding_both_directions_zero_and_nonregistered_service --noinput --verbosity 2 --failfast`
Result:7 passed311.092s, exit0, synthetic PostgreSQL16/Chromium optics-rebuild-trade-invoice-review-20261130. Four new PG/HTTP cases: original saved30-day due proposal after formal current7-day revision, frozen100 price despite current999/deactivation,200 balanced AR/revenue173.91/VAT26.09, no catalogue/clinical/inventory queries and full business state unchanged; accountant with explicit branch access, cashier/foreign/revoked denial before confidential payload; missing mapping/closed period/blocked mapping/missing VAT/current changed or restored tax/released source fail, adversarial preserved payable with malformed net fails full financial recomputation; actual GET ignores date/money/branch input and POST405, no state change.
Browser: owner then accountant with no catalogue/medical grants review each115.00 held order, proposed today+30 due, configured AR/VAT/revenue lines and no main posting button, cashier403. Desktop1440 and phone390-noJS direct order entry follow actual order link. Two commitments remain/two original drafts, no releases/JE/financial operation/counter. Six screenshots in rebuild/.tools/ui-artifacts/trade-invoice-review-20261130; raw rebuild/.tools/trade-invoice-review-T331.log. Shared mobile menu still needs JS; no no-JS menu claim.
Two retained actual retail PG cases pass: frozen-price balanced preview/cashier accounting redaction, both positive credit/negative debit rounding, zero refusal and nonregistered service. Shared posting_lines helper produces unchanged source/line behavior; no retail policy or native gate change.
Runtime-role fixture initially reused runtime grant then revoked table-level writes; existing column grants could remain. Tightened fixture to brand-new role with SELECT-only business grants plus AccessLock UPDATE, and rerun only that affected case in T332. Application source unchanged; no false inference that table privilege revocation erases column grants. This first result proves observed no-write/state/query boundaries, while T332 is the strict limited-role evidence. No missing runtime or false passing result.
No invoice/debt/JE/sequence/source consumption, release/delivery/collection/official writer, native source-kind relaxation or schema change. Proposed due date is not a persisted invoice due date or overdue proof. Next actual native invoice+balanced JE source/inverse/commitment transfer/overdue and release fence; M08 stays in_progress. No legacy DB/cleanup deletion/migration removal/inventory refresh, operational deploy/migrate/grants/seed, external/provider call or git push.

## T332 | passed
Task: R11
Step: R11-M08/ADR0121 final strict SELECT-only business role
Date: 2026-11-30
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-invoice-review-role-final.ps1 pdm run python manage.py test wholesale_tests.test_invoice_review.InvoiceReviewTests.test_accountant_sql_readonly_no_catalog_medical_stock_and_permissions --noinput --verbosity 2 --failfast`
Result:1 repeated actual PostgreSQL case passed44.384s, exit0, optics-rebuild-trade-invoice-review-role-final-20261130. Fresh NOLOGIN role receives schema USAGE/SELECT only, AccessLock UPDATE for SELECT FOR UPDATE, no business column/table write or sequence grants. SELECT revoked on all current clinical/catalogue/inventory tables. Authorized actual accountant review returns200.00; full persisted commitment/release/order/revision/audit/JE/operation/counter state identical. Cashier/revoked/foreign denials retained. Actual class/fixture code executes; no mocked isolation proof.
Count stays7 distinct latest-pass scenarios across T331/T332, not8 and not full-suite/CI/official/scale/overdue/production acceptance. No application source/permission/schema change after first run, only stricter verification fixture. Model drift check passed No changes detected; exact mandatory checks below. Final screenshots owner phone/accountant phone/desktop were inspected; no horizontal overflow, account/money/due proposal readable, no main posting buttons or cashier financial data.

T332 final checks2026-11-30: `pwsh -NoProfile -File scripts/check-rebuild.ps1` exit0 with existing depth10 serialization fixture warnings; `pwsh -NoProfile -File scripts/check-discovery.ps1` exit0 (781 legacy records/10 source specifications/6 classification+4 inventory comparison boundaries, inventory not refreshed); `git -c core.safecrlf=false diff --check` exit0. `pwsh -NoProfile -File rebuild/.tools/run-trade-price-migrations.ps1 pdm run python manage.py makemigrations --check --dry-run` exit0, No changes detected. PDM `python -c` py_compile11 new/changed sales posting helper/retail preview, wholesale financial adapter/view/order DTO, URLs/labels/policy, fixture/PG/browser modules exit0; no schema/dependency/package change. No deletion of legacy files or existing migration, no operational deploy or push.
STATUS ends R11-M08 in_progress, next dedicated invoice/JE native writer plus saved due/open debt/overdue/commitment-transfer/consumption fence and auditable inverse. No further separate review milestone before that writer. M05 capacity/prefix/cutover and official/provider/hosted gates retained. Seven distinct latest-pass cases across T331/T332, not8; strict-role repeat overlaps first scenario. No invoice posting, overdue claim or completed M08 from a proposed due date.

## T333 | failed
Task: R11
Step: R11-M08/ADR0122 actual invoice source smoke
Date: 2026-11-30
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-invoice-smoke.ps1 pdm run python manage.py test wholesale_tests.test_invoices.TradeInvoiceTests.test_actual_post_due_transfer_saved_inverse_and_native_overdue_boundary --noinput --verbosity 2 --failfast`
Result:1 ran40.086s, FAILED(errors=1), exit1. New-tenant provisioning failed to compile the native invoice account-kind IF/CASE expression. Parenthesized SQL CASE comparisons; no invoice source passed or production schema changed. Raw rebuild/.tools/trade-invoice-T333.log retained. Synthetic PG only; no legacy/operational DB, official/provider/compliance/stock/deployment/push claim.

## T334 | failed
Task: R11
Step: R11-M08/ADR0122 actual invoice source smoke
Date: 2026-11-30
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-invoice-smoke2.ps1 pdm run python manage.py test wholesale_tests.test_invoices.TradeInvoiceTests.test_actual_post_due_transfer_saved_inverse_and_native_overdue_boundary --noinput --verbosity 2 --failfast`
Result:1 ran70.330s, FAILED(errors=1), exit1. Fixture credit reservation failed: raw Django/psycopg JSONB scalar result was a string, not a dictionary (string indices must be integers). Added explicit JSON decoding in credit_status and return numeric exposure as text to avoid float precision; no passing invoice result. Qualified native arithmetic column aliases independently, and normalized returned model values via refresh_from_db. Raw rebuild/.tools/trade-invoice-T334.log retained. Synthetic PG only; no legacy/operational DB, official/provider/compliance/stock/deployment/push claim.

## T335 | failed
Task: R11
Step: R11-M08/ADR0122 actual invoice source smoke
Date: 2026-11-30
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-invoice-smoke3.ps1 pdm run python manage.py test wholesale_tests.test_invoices.TradeInvoiceTests.test_actual_post_due_transfer_saved_inverse_and_native_overdue_boundary --noinput --verbosity 2 --failfast`
Result:1 ran75.452s, FAILED(errors=1), exit1. Actual invoice insertion hit PL/pgSQL record c has no field parent_id: recursive ancestor table alias collided with CreditCommitment record variable. Renamed recursive alias to ancestor. Source/JE transaction rolled back; no passing invoice result. Raw rebuild/.tools/trade-invoice-T335.log retained. Synthetic PG only; no legacy/operational DB, official/provider/compliance/stock/deployment/push claim.

## T336 | failed
Task: R11
Step: R11-M08/ADR0122 actual local invoice source acceptance
Date: 2026-11-30
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-invoices.ps1 pdm run python manage.py test wholesale_tests.test_invoices browser_tests.test_trade_invoices_browser wholesale_tests.test_orders.TradeOrderTests.test_native_runtime_audit_incomplete_and_retained_loss finance_tests.test_journals.JournalTests.test_unbalanced_revision_then_balanced_posting_and_frozen_account_snapshot --noinput --verbosity 2 --failfast`
Result:6 ran446.252s, overall FAILED(failures=1), exit1. All5 new PostgreSQL cases passed individually: accountant restricted runtime/role/revoked/foreign/CSRF/replay, actual200.00 AR/net173.91/VAT26.09 saved due/transfer/inverse/release and real source native due boundary, independent same-key posting and post/release race, source/native amount/audit/line rollback/loss/inverse-consumption controls, percentage/largest-remainder positive rounding. Browser posted real desktop115.00 successfully then failed at test line37 expecting decimal115.00 on existing Arabic-localized GL page, which renders115,00. No wrong amount/source established. Two retained cases did not run due failfast. Raw rebuild/.tools/trade-invoice-T336.log and initial desktop source screenshot retained.
Fix: browser expects existing localized115,00 on GL only (new local invoice page still115.00). Actual UI inspection found generic reverse advertised for new typed source; hide it in finance journal view and refuse direct generic POST early, with native typed-source fence independently retained. Added direct raw generic-JE inverse bypass assertion and actual negative native rounding .06 payable/.07 JE alongside existing positive rounding case. No accounting/native SQL change after this run; T337 reruns affected native/rounding, browser and retained draft/native/manual accounting cases. Passing earlier5 cases remain individually recorded; whole T336 remains failed, not relabelled passed.
Migration staging: new0026 generated preparatory node kept as no-op; removal/replacement of both financial constraints moved together into atomic0027. New wholesale0004 source is write-gated until0005 native installation. Existing migrations unchanged and none deleted. Corrected rollback fixture restores current0005 dependencies after expected refused historical loss; never relaxed original source guard. No operational DB or migration/deploy/grant/seed/push, official/provider/stock/collection or production claim.

## T337 | passed
Task: R11
Step: R11-M08/ADR0122 final actual local due-invoice writer/inverse acceptance
Date: 2026-11-30
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-invoices-final.ps1 pdm run python manage.py test wholesale_tests.test_invoices.TradeInvoiceTests.test_native_source_rollback_amount_generic_inverse_release_and_loss wholesale_tests.test_invoices.TradeInvoiceTests.test_percentage_and_largest_remainder_group_tax_native_matches browser_tests.test_trade_invoices_browser wholesale_tests.test_orders.TradeOrderTests.test_native_runtime_audit_incomplete_and_retained_loss finance_tests.test_journals.JournalTests.test_unbalanced_revision_then_balanced_posting_and_frozen_account_snapshot --noinput --verbosity 2 --failfast`
Result:5 passed422.111s, exit0, synthetic PostgreSQL16/Chromium optics-rebuild-trade-invoices-final-20261130. Affected native case verifies full source/audit/JE-line/counter rollback, deliberately wrong balanced net/VAT rejection, service generic reverse AND independent direct raw reversed JE+valid JournalOperation native refusal, direct consumed-release/update/loss refusal. Monetary group case retains percentage/largest-remainder .01 credit rounding and adds actual .06 payable/.07 JE debit+credit with -.01 debit rounding. No rounding tolerance weakened.
Browser: actual accountant review→POST115.00 local source+saved due→GL localized115,00 with generic inverse hidden→saved invoice correction/open0→owner release/cancel order. Desktop1440 and phone390-noJS direct order entry;4 TradeInvoice/4 JE/2 credit releases, no patient or stock movement. Six screenshots in rebuild/.tools/ui-artifacts/trade-invoices-20261130; phone posted/corrected and desktop released inspected, no horizontal overflow. Shared mobile menu still requires JS; no no-JS menu claim. Raw rebuild/.tools/trade-invoice-T337.log retained.
Retained actual PG cases pass: draft native/runtime/audit/incomplete/confirmed-state/loss protection with current0005 migration restore, original manual unbalanced draft→balanced post and frozen account snapshot under new source constraints. Existing manual/retail/supplier/stock condition remains nested unchanged with trade_invoice NULL; only new typed kind added. No fake clinical/retail/manual invoice source.
Across T336/T337:8 distinct latest-pass scenarios (5 new PG/HTTP,1 browser,2 retained). T337 repeats and strengthens2 T336-passing cases, not additional distinct cases; whole T336 remains failed at browser locale expectation. T333–T335 failed smoke runs remain recorded, none relabelled passed. Not uninterrupted8-case/full-suite/CI/scale/official acceptance.
Actual temporal evidence uses a real posted invoice and saved due date in native credit_status(customer,as_of): due day is not overdue, due+1 is overdue, actual invoice inverse removes active debt and restores held exposure, saved release frees capacity. Gate calls server-local today; no user backdate or mock overdue ledger. Backend wall clock was not advanced. Initial invoices have full outstanding because collection source does not exist yet; future actual collection MUST update native exposure/overdue/open amounts and correction-consumption fences before enabling collection. No claim of paid/part-paid behavior yet.
Accounting only: local TW-reference derives from actual JE counter, no official invoice number/XML/send. No physical reservation/delivery/COGS/collection/provider call, legacy DB/use/reset/deletion, existing migration removal, inventory refresh, operational deploy/migrate/grants/seed or push. M08 stays in_progress for collection/returns/delivery/composed acceptance; official/M05 large-catalogue/long-history/prefix/cutover/hosted gates remain open.

T337 final mandatory checks2026-11-30: `pwsh -NoProfile -File scripts/check-rebuild.ps1` exit0 including actual dependency/evidence/cleanup boundaries (existing depth10 serialization fixture warnings); `pwsh -NoProfile -File scripts/check-discovery.ps1` exit0 (781 legacy records/10 specifications/6 classification+4 inventory comparison boundaries; no inventory refresh). `git -c core.safecrlf=false diff --check` exit0. `pwsh -NoProfile -File rebuild/.tools/run-trade-price-migrations.ps1 pdm run python manage.py makemigrations --check --dry-run` exit0, No changes detected. PDM py_compile23 new/changed source/model/native migrations/view/policy/roles/URLs/PG/browser files exit0 after final fixture/UI changes. No existing migration or legacy file deletion; new preparatory0026 retained as no-op so constraint replacement remains atomic0027.
Final STATUS: R11-M08 in_progress, T337 passing source evidence with failed T333–T336 and individually passing earlier cases preserved. Next allocated collection with actual source-based outstanding/exposure/overdue/invoice-correction fences, then returns/stock delivery/composed acceptance. M05 large-catalogue/long-history/prefix/cutover and official/provider/hosted gates stay open; operational image/database/deployment unchanged. No full-suite/CI/provider/compliance/wall-clock advancement claim and no push.


## T338 | passed
Task: R11
Step: Allocated commercial collection first PostgreSQL smoke
Date: 2026-11-30
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-collections-smoke.ps1 pdm run python manage.py test wholesale_tests.test_collections.CollectionTests.test_actual_partial_full_exposure_due_and_saved_corrections --noinput --verbosity 2 --failfast`
Result:1 passed77.778s, exit0, synthetic PostgreSQL16 in optics-rebuild-trade-collections-smoke-20261130. Fresh additive source/financial migrations applied; actual bank50 + treasury150 on payable200, global exposure150 then0, saved due+1 overdue clears on full payment and returns on saved correction. Fully paid invoice consumes original commitment; no held-credit resurrection. Invoice correction refuses active receipts; correction uses saved treasury account after configuration blocked, then both receipts corrected and invoice inverse succeeds with open0. No external/provider call, legacy database, operational deploy or full-suite claim. Broader HTTP/native/concurrency/browser acceptance pending T339.


## T339 | passed
Task: R11
Step: Actual allocated commercial collections targeted acceptance
Date: 2026-11-30
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-collections-final.ps1 pdm run python manage.py test wholesale_tests.test_collections browser_tests.test_trade_collections_browser wholesale_tests.test_invoices.TradeInvoiceTests.test_native_source_rollback_amount_generic_inverse_release_and_loss wholesale_tests.test_credit.CreditTests.test_native_bypass_amount_limit_audit_order_fence_and_loss wholesale_tests.test_orders.TradeOrderTests.test_native_runtime_audit_incomplete_and_retained_loss finance_tests.test_journals.JournalTests.test_unbalanced_revision_then_balanced_posting_and_frozen_account_snapshot --noinput --verbosity 2 --failfast`
Result:10 passed1033.760s, exit0, synthetic PostgreSQL16/Chromium in optics-rebuild-trade-collections-final-20261130. Five new PG/HTTP cases, one actual desktop/phone-noJS browser journey, four affected retained PG scenarios. T338 smoke overlaps one T339 case:10 distinct latest-pass cases, not11. Raw log rebuild/.tools/trade-collection-T339.log.
Actual bank50/treasury150 allocate invoice200: exposure150 then0; saved due/+1 overdue clears on full collection and returns on correction. Paid invoice still consumes commitment; correcting allocations restores outstanding and saved invoice inverse restores hold. Due boundary uses real source and native as_of, not advanced backend clock. Current source configured version/open amount/ref checks and permanent normalized uniqueness. Saved inverse keeps original accounts/snapshot after source blocked. Real manual withdrawal drains bank, both service and bypassed-service native correction refuse; inverse withdrawal restores funds and correction succeeds.
Restricted SQL runtime accountant forward receipt, current tenant/branch/member/revocation/cashier/foreign permission paths and real CSRF/route-bound customer/invoice/account protection. Same key returns one source/JE; independent competing receipts one save/one stale rejection, receipt-vs-invoice inverse one winner. Missing audit or wrong JE line rolls back source/line/counter/op/audit, native overcollection and invoice-inverse fences survive service-check bypass. Immutable update/delete/loss and generic service/raw native journal inverse refuse. No posted source deleted.
Browser accountant partial40 bank then full75 treasury on actual115 invoice, receipt/source/original AR/remaining, paid invoice actions hidden, both saved corrections restore115 and invoice inverse action, cashier403. Desktop1440 and phone390-noJS direct invoice entry, six snapshots with overflow assertions. No no-JS shared-menu claim. Four retained cases preserve invoice native/math/generic inverse/loss, credit native/source/audit/loss, draft runtime/incomplete/audit/loss and original manual unbalanced draft to balanced post/frozen snapshot. Migration-test cleanup restores current0007 after deliberately refused old-source rollback. No existing migration removed or tolerance relaxed.
Checks2026-11-30: `pwsh -NoProfile -File rebuild/.tools/run-trade-price-migrations.ps1 pdm run python manage.py makemigrations --check --dry-run` exit0 No changes detected. PDM py_compile21 touched Python source/view/native-migration/policy/role/URL/test files exit0. `pwsh -NoProfile -File scripts/check-rebuild.ps1` exit0, existing depth10 fixture serialization warnings; `pwsh -NoProfile -File scripts/check-discovery.ps1` exit0,781 tracked legacy records/10 linked specifications/6 classification and4 inventory comparison boundaries, no inventory refresh. `git -c core.safecrlf=false diff --check` exit0. Final checks repeated after documentation update as recorded below.
Scope: local single-invoice SAR incoming bank/independent treasury allocation only; shared configured source adapter, no supplier payment or shift created, no external bank call/transfer. No official invoice/XML/send, clinical/stock/delivery change, legacy DB/reset, existing migration deletion, operational image/database update, push, full-suite/hosted CI/provider/compliance/scale acceptance. M08 remains in_progress for original-invoice returns/refunds, delivery and composed acceptance; M05/official/provider/hosted/deployment gates remain.

T339 final documentation checks2026-11-30: `pwsh -NoProfile -File scripts/check-rebuild.ps1` exit0 after updated PLAN/STATUS/README/CHANGELOG/acceptance/access/ADR; existing depth10 fixture warnings only. `pwsh -NoProfile -File scripts/check-discovery.ps1` exit0,781 records/10 specifications/6+4 boundaries, no inventory refresh. `git -c core.safecrlf=false diff --check` exit0. Inspected desktop partial receipt, phone full receipt/open0, phone restored invoice/open115 images; all readable with browser overflow assertions. Final next_step R11-M08 and explicit returns/refunds then delivery/composed next_work retained; official/M05/hosted/deployment blockers remain. No operational update or push.


## T340 — Commercial statement first targeted run, FAILED
Date: 2026-11-30
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-statements-final.ps1 pdm run python manage.py test wholesale_tests.test_statements browser_tests.test_trade_statements_browser --noinput --verbosity 2 --failfast`
Result:1 case attempted112.106s, errors1, exit1, synthetic PostgreSQL16 optics-rebuild-trade-statements-final-20261130. Initial summary aggregate reused outstanding as an aggregate alias before overdue referenced the annotated outstanding; Django raised FieldError Cannot compute Sum(outstanding): outstanding is an aggregate. No passing functional result or subsequent cases claimed. Fixed aliases with *_total before DTO translation; same acceptance cases to rerun T341. Raw rebuild/.tools/trade-statement-T340.log retained. No financial writer/schema/operational/legacy change.


## T341 — Commercial statement targeted rerun, overall FAILED
Date: 2026-11-30
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-statements-verified.ps1 pdm run python manage.py test wholesale_tests.test_statements browser_tests.test_trade_statements_browser --noinput --verbosity 2 --failfast`
Result:2 attempted250.058s, one passed/one error, exit1, PostgreSQL16 optics-rebuild-trade-statements-verified-20261130. Actual balances/filter/due-day/+1/receipt and invoice corrections/22-invoice20+2 pagination/no-write/fixed3-query case PASSED after aggregate alias fix. Scope case failed at test helper calling actor object instead of actor.pk: ValidationError UUID conversion; changed test calls only. Browser not reached. Keep first functional pass, rerun only failed scope case and browser T342; no service/accounting tolerance weakened. Raw rebuild/.tools/trade-statement-T341.log. No broader acceptance claim.


## T342 | passed
Task: R11
Step: Branch commercial due statement
Date: 2026-11-30
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-statements-scope-ui.ps1 pdm run python manage.py test wholesale_tests.test_statements.StatementTests.test_current_branch_tenant_membership_sql_readonly_http_and_scope_forgery browser_tests.test_trade_statements_browser --noinput --verbosity 2 --failfast`
Result:2 passed188.159s exit0, optics-rebuild-trade-statements-scope-ui-20261130, synthetic PostgreSQL16/Chromium. Final run:one PG/HTTP scope case plus one desktop1440/phone390-noJS browser journey. Together with the T341 individually-passing actual-balance case:3 distinct latest-pass scenarios. Whole T340/T341 failed runs remain recorded; not an uninterrupted3-case pass. The following actual-balance/pagination/date assertions passed in T341; production source unchanged since its aggregate fix. Actual200 invoice receives50 then150; partial/full/receipt inverse/invoice inverse correctly change selected summaries and filters. Corrected original still shows original200 but zero active debt/collections.21 additional actual invoices produce22 original sources across20+2 disjoint pages and4200 active outstanding. Fixed3 invoice aggregate/count/page queries, no per-invoice collection-query loop; no load/long-history performance claim. Real saved due and due+1 tested by controlling reader-localdate only; backend wall clock not advanced, no fabricated debt and no source date mutation.
Actual other-branch invoice excluded even for owner route; current accountant read under SQL SELECT-only role (AccessLock UPDATE only) with no current catalogue/clinical/inventory reads. Cashier, foreign schema, unauthorized branch, revoked access and removed current commercial branch membership denied. HTTP invalid due422 and service invalid state/settlement/due rejected; query branch/customer/as_of ignored; POST405. No source/JE/operation/counter/audit changes from service reads. Explicit DTO excludes global exposure/limit/raw snapshots/reasons.
Browser profile→statement→partial filter (one actual115 invoice,40 collected/75 outstanding)→actual invoice→actual receipt; paid filter selects other115 invoice, overdue+paid empty; cashier403. Four screenshots retained in rebuild/.tools/ui-artifacts/trade-statements-20261130 with mobile overflow assertions; shared menu no-JS not claimed. Source code compilation6 touched Python files passed. Final mandatory checks and inspected screenshots recorded below. Raw log rebuild/.tools/trade-statement-T342.log.
No migration/account/model/financial-posting/provider/stock change, legacy data/reset/deletion, operational image/database update or push; no full-suite/CI/scale/official compliance claim. R11-M08 stays in_progress. Q22 resolved retained credit then later separate refund. Delivery precedes physical return, which must reference actual delivered line and saved original cost. M05/official/provider/hosted/deployment gates remain.


## T343 | passed
Task: R11
Step: Commercial statement final responsive presentation
Date: 2026-11-30
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-statements-ui-final.ps1 pdm run python manage.py test browser_tests.test_trade_statements_browser --noinput --verbosity 2 --failfast`
Result:1 passed55.495s exit0, PostgreSQL16/Chromium optics-rebuild-trade-statements-ui-final-20261130. Final presentation-only changes: existing control/field classes plus statement-scoped responsive grid, whole-date nowrap. Same desktop/phone-noJS profile→filtered statement→invoice→receipt/paid/empty/cashier403 journey; no financial query or source change after individually passing balance case T341 and scope case T342. Three distinct latest-pass scenarios across T341/T342; T343 overlaps browser, not fourth scenario. Failed whole T340/T341 retained. Four final screenshots replace earlier UI snapshots at rebuild/.tools/ui-artifacts/trade-statements-20261130; final phone partial/date/control and desktop empty inspected. Mobile overflow assertions pass. Raw rebuild/.tools/trade-statement-T343.log retained.
No schema/model migration/operational deployment or legacy change; no full-suite/CI/provider/scale claim. Final6 touched Python files compile with PDM after test-helper correction. Check commands and status below.

T343 final checks2026-11-30 after PLAN/STATUS/README/CHANGELOG/acceptance/access/ADR updates: `pwsh -NoProfile -File scripts/check-rebuild.ps1` exit0 (existing depth10 serialization fixture warnings only); `pwsh -NoProfile -File scripts/check-discovery.ps1` exit0 (781 legacy records/10 specifications/6 classification+4 inventory comparison boundaries, no refresh); `git -c core.safecrlf=false diff --check` exit0. No model/schema edits, so no new migration expected or claimed. Final STATUS R11-M08 in_progress; next actual commercial delivery then source-linked physical return/retained customer credit/separate refund/composed acceptance. Q22 resolved; M05/official/provider/hosted/deployment blockers remain. Operational image/DB unchanged; no push.


## T344 — Commercial delivery first PostgreSQL smoke FAILED
Date: 2026-11-30
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-delivery-smoke.ps1 pdm run python manage.py test wholesale_tests.test_deliveries.DeliveryTests.test_actual_partial_full_saved_cost_inverse_and_invoice_fence --noinput --verbosity 2 --failfast`
Result:1 attempted52.379s, errors1 exit1 synthetic PostgreSQL16 optics-rebuild-trade-delivery-smoke-20261130. New0008 schema/native trigger migration applied; fixture configure_book stopped at account code TD-INVENTORY_ASSET, underscores forbidden by existing chart validator. Fixed fixture codes to hyphens, no business validator relaxed. No delivery assertion passed/claimed. Raw rebuild/.tools/trade-delivery-T344.log; no operational or legacy change.


## T345 — Commercial delivery second PostgreSQL smoke FAILED
Date: 2026-11-30
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-delivery-smoke2.ps1 pdm run python manage.py test wholesale_tests.test_deliveries.DeliveryTests.test_actual_partial_full_saved_cost_inverse_and_invoice_fence --noinput --verbosity 2 --failfast`
Result:1 attempted61.742s, errors1 exit1 PostgreSQL16 optics-rebuild-trade-delivery-smoke2-20261130. Source guard reached real nested reserve/issue but current-xid epoch reconstruction treated own savepoint subtransaction xid greater than parent's xid as prior wrap, producing future xid DataError. Local rolled-back TEMP-only SQL probe established subtransaction xmin differs and snapshot xmax may equal parent's xid; use nearest epoch within half32-bit distance from current xid, then visible-row in-progress transaction status. This retains same-transaction proof, no old-source fallback. Full nested service and committed-source refusal still require tests T346 onward; no passing delivery acceptance claimed. Raw rebuild/.tools/trade-delivery-T345.log.


## T346 | passed
Task: R11
Step: Actual commercial valued delivery targeted acceptance
Date: 2026-11-30
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-delivery-final.ps1 pdm run python manage.py test wholesale_tests.test_deliveries browser_tests.test_trade_deliveries_browser wholesale_tests.test_invoices.TradeInvoiceTests.test_native_source_rollback_amount_generic_inverse_release_and_loss wholesale_tests.test_collections.CollectionTests.test_native_atomic_rollback_wrong_journal_immutable_invoice_and_generic_inverse wholesale_tests.test_credit.CreditTests.test_native_bypass_amount_limit_audit_order_fence_and_loss wholesale_tests.test_orders.TradeOrderTests.test_native_runtime_audit_incomplete_and_retained_loss inventory_tests.test_issue_posting.ValuedIssuePostingTests.test_actual_issue_cogs_correction_replay_and_retirement --noinput --verbosity 2 --failfast`
Result:10 passed602.245s exit0, synthetic PostgreSQL16/Chromium optics-rebuild-trade-delivery-final-20261130. Four new PG/HTTP cases, one browser, five retained source scenarios. T344/T345 failed first-case smoke runs remain failed; neither counted as passing delivery acceptance. Raw rebuild/.tools/trade-delivery-T346.log.
Actual invoice200/quantity2 remains unpaid; stock5/value50 dispatch1+1 cost10 each produces stock3/value30, delivered2, customer exposure200 unchanged. Saved inverses restore5/value50/delivery capacity and then invoice inverse succeeds. Invoice inverse denied service and independently native with service check bypassed. Explicit zero known cost produces no JE/counter increment on dispatch/inverse; actual serial delivery consumes exact original identity and restores same serial on inverse. Moving-average/stock/value/native issue-JE kernel reused, no SaleDelivery/retail/clinical/manual COGS surrogate or changed stock/value/JE XOR constraint.
Accountant lacking stock/catalogue denied; explicit catalogue reader+branch inventory clerk actual forward under restricted SQL role succeeds. Current actor/key/revoked/cashier/foreign-schema protections pass. Changed-key content/oversupply/stale quantity fail, native cap survives service count bypass. Missing trade audit or deliberately wrong cost1 versus actual10 rolls back all source/reserve/issue/value/stock/pool/JE/counter/audit. Generic linked standalone inverse fails at commit with preserved state. Retained update/downgrade deny; direct late attachment of an already-committed unrelated issue, matching physical/accounting facts with a new source audit, fails current-transaction proof. Subsequent unrelated standalone inverse allowed. Exact native scope/source/audit/issue history checks retained; no mutation/deletion to correct postings.
Independent same key yields one source; competing remaining quantity one save/one stale rejection; dispatch versus invoice inverse one winner. HTTP actual CSRF403 then saved inverse302 ignores posted quantity999/foreign invoice. Browser owner invoice→line dispatch1→receipt10→cost GL without generic reverse→invoice shows unavailable delivery/invoice inverse→saved correction→capacity link restored; desktop1440 and phone390-noJS, cashier403. Final four screenshots at rebuild/.tools/ui-artifacts/trade-deliveries-20261130; phone posted and desktop corrected inspected, no horizontal overflow. Shared menu no-JS not claimed.
Retained actual invoice, collection, credit and draft native/audit/generic inverse/loss tests restore current0008 after expected older-source downgrade refusal. Existing standalone real issue/COGS/inverse/replay/retirement passes with new cost-event fence. New additive schema and native guards install atomically in wholesale0008. No old migration deletion/edit, legacy DB/reset/deletion, inventory refresh, operational image/database/grants update or push. No grouped dispatch/nonstock service completion, full-suite/CI/scale/provider/compliance acceptance. M08 remains in_progress for actual original-delivery returns, retained credit/separate refund Q22 and composed acceptance; M05/official/hosted/deployment gates open.
Checks: `pwsh -NoProfile -File rebuild/.tools/run-trade-price-migrations.ps1 pdm run python manage.py makemigrations --check --dry-run` exit0 No changes detected. PDM py_compile17 touched Python source/model/native migration/role/policy/labels/views/URLs/test files exit0 after final code. Final mandatory checks recorded below.

T346 final mandatory checks2026-11-30: `pwsh -NoProfile -File scripts/check-rebuild.ps1` exit0 after README/PLAN/STATUS/CHANGELOG/acceptance/access/ADR updates, existing depth10 fixture warnings only; `pwsh -NoProfile -File scripts/check-discovery.ps1` exit0,781 tracked legacy records/10 specifications/6 classification+4 inventory comparison boundary checks, no refresh; `git -c core.safecrlf=false diff --check` exit0. Last post-build native-file edit was explanatory SQL comments only; executable native logic tested unchanged. Final next_step R11-M08 remains in_progress for original-delivery physical return/retained credit/separate refund/composed acceptance with native consumption bounds before writer opens. M05/official/provider/hosted/deployment blockers remain. Operational image/DB/grants unchanged; no push.


## T347 | passed
Task: R11
Step: Original commercial return amounts and readonly review
Date: 2026-11-30
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-return-review-final.ps1 pdm run python manage.py test wholesale_tests.test_return_review sales_tests.test_return_values --noinput --verbosity 2 --failfast`
Result:13 passed103.025s exit0, PostgreSQL16 optics-rebuild-trade-return-review-final-20261130. Two new pure allocation cases, two actual PG/HTTP cases, nine retained retail return-value cases. Real TradeInvoice200/qty2→TradeDelivery2/cost20 with stock3/value30; unpaid proposed1 credit100 leaves100 due, actual bank160 then proposed1 leaves0 due/60 customer credit, proposed2 leaves160 credit. Stock projections4/value40 and5/value50; actual native exposure40 and source/stock/cost/JE/counter/audit state remain unchanged by review. Not posted return/credit proof.
Frozen original data still gives same monetary/financial-account proposal after live variant price999/inactive, reviewed tax blocked and latest posting map blocked. Unused rounding snapshot falls back to original immutable profile CI-ROUND. Corrected delivery refused. Strict bool/float/zero/excess/noncanonical quantities rejected. Current authorized accountant under SQL SELECT+required invoker functions, no table INSERT/UPDATE/DELETE/sequences except AccessLock UPDATE; explicit finance JE INSERT privilege false. Service read succeeds and exact state unchanged. Actor still has existing accountant/stock business template grants; no new read-only user role claimed. Cashier/foreign branch/tenant/revoked scope denied, POST405 and invalid quantity422, query paid/cost/prior/invoice/branch ignored.
Pure invoice200 grouped VAT allocation: first net86.95/VAT13.04/credit100/rounding+.01 and second86.96/13.05/100/-.01; each original component conserved at decimal context precision2. Cost.01/quantity2 gives HALF_UP .01 then0, independently conserved. Invalid money/cost/payment/quantities/corrupt totals fail. Prior-prefix values here are pure test inputs, not proof of a posted return store; no native return concurrency claim. Nine retained cases keep group VAT, multiple categories, both rounding signs, paid/refund balances, zero/unregistered, largest-remainder/source corruption and quantity/large money boundaries. Raw rebuild/.tools/trade-return-review-T347.log.

## T348 | passed
Task: R11
Step: Commercial return review desktop and phone
Date: 2026-11-30
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-return-review-browser.ps1 pdm run python manage.py test browser_tests.test_trade_return_review_browser --noinput --verbosity 2 --failfast`
Result:1 passed32.063s exit0, PostgreSQL16/Chromium optics-rebuild-trade-return-review-browser-20261130. Desktop1440 and phone390-noJS original delivery→GET review→source quantity error→cashier403. Two real115 invoices/deliveries with actual bank80 and115 collections: full-return proposals show80 and115 customer credit, original cost10 and stock3/value30→proposed4/value40; no approval button or physical/financial posting. Source/header/collection/movement/JE/pool state unchanged through browser flow. Four screenshots at rebuild/.tools/ui-artifacts/trade-return-review-20261130; both proposals inspected, mobile overflow assertions pass. Shared no-JS menu not claimed. Raw rebuild/.tools/trade-return-review-T348.log.
Across T347/T348:14 distinct targeted cases, no full-suite/CI/scale/official result. No schema/migration/native writer/financial permission widening or legacy DB/reset/deletion, inventory refresh, operational image/database update or push. M08/return workflow stay in_progress. Current server prior-return quantity is zero because no writer/store exists; before writer activation replace with effective committed history and all native balance/exposure/collection/refund/source-inverse fences. Q22 separate refund remains unimplemented. Final checks below.

T348 final checks2026-11-30 after README/PLAN/STATUS/CHANGELOG/acceptance/access/ADR updates: `pwsh -NoProfile -File scripts/check-rebuild.ps1` exit0, existing depth10 fixture serialization warnings only; `pwsh -NoProfile -File scripts/check-discovery.ps1` exit0,781 legacy records/10 source-linked specifications/6 classification+4 inventory comparison boundaries, no inventory refresh; `git -c core.safecrlf=false diff --check` exit0. `pdm run python -m compileall -q wholesale/return_amounts.py wholesale/return_review.py wholesale/return_review_views.py wholesale/delivery_views.py access/policy.py workspace/labels.py config/urls.py wholesale_tests/test_return_review.py browser_tests/test_trade_return_review_browser.py` from rebuild exit0, nine Python files. No model/schema changes or new migration claimed. Final STATUS R11-M08 in_progress, next actual immutable return writer+saved inverse/actual history/native balances-consumption then separate refund/composed acceptance. Operational image/DB unchanged; M05/official/provider/hosted gates remain; no push.


## T349 | failed
Task: R11
Step: Atomic commercial return first smoke FAILED
Date: 2026-11-30; result reviewed2026-12-01
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-return-smoke.ps1 pdm run python manage.py test wholesale_tests.test_returns.TradeReturnTests.test_actual_paid_partial_full_prefixes_credit_cost_and_saved_inverses --noinput --verbosity 2 --failfast`
Result:1 attempted49.162s, errors1 exit1 PostgreSQL16 optics-rebuild-trade-return-smoke-20261130. New additive source/FK/strict-XOR/native migrations installed; native header stopped on ambiguous alias b.id (StockBalance PL/pgSQL variable versus branch alias). Renamed branch_scope; no validator relaxed and no passing posting result claimed. Original raw log retained.


## T350 | passed
Task: R11
Step: Atomic commercial return PostgreSQL smoke
Date: 2026-12-01
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-return-smoke-20261201.ps1 pdm run python manage.py test wholesale_tests.test_returns.TradeReturnTests.test_actual_paid_partial_full_prefixes_credit_cost_and_saved_inverses --noinput --verbosity 2 --failfast`
Result:1 passed55.227s exit0, synthetic PostgreSQL16 optics-rebuild-trade-return-smoke-20261201. Actual invoice200/paid160/delivery2 cost20, returns1+1 credit100 each/net-VAT opposite residual rounding, stock restored5/value50, credit160, source/pool/ledger reconciliation passes. LIFO correction and active-return delivery fence, saved inverses restore stock3/value30/debt40/overdue source boundary. T349 failed alias run retained. Broader native/runtime/HTTP/concurrency/tracking/zero/browser and retained verification pending; no milestone closure or deployment. Raw rebuild/.tools/trade-return-T350.log.


## T351 | failed
Task: R11
Step: Targeted return suite invalid retained label FAILED
Date: 2026-12-01
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-returns-final.ps1 pdm run python manage.py test wholesale_tests.test_returns browser_tests.test_trade_returns_browser wholesale_tests.test_return_review wholesale_tests.test_statements wholesale_tests.test_collections.CollectionTests.test_native_atomic_rollback_wrong_journal_immutable_invoice_and_generic_inverse wholesale_tests.test_invoices.TradeInvoiceTests.test_native_source_rollback_amount_generic_inverse_release_and_loss wholesale_tests.test_deliveries.DeliveryTests.test_permissions_runtime_http_rollback_generic_inverse_and_retained_loss purchasing_tests.test_returns.PurchaseReturnTests.test_actual_partial_full_and_saved_correction inventory_tests.test_issue_posting.ValuedIssuePostingTests.test_actual_issue_cogs_correction_replay_and_retirement --noinput --verbosity 2 --failfast`
Result:1 loader-error case0.000s, exit1; nonexistent retained supplier-return method, no functional body executed. Correct label is test_paid_credit_real_stock_cost_ledger_and_saved_correction. Django had already reported FAILED(errors=1) and destroyed the disposable test database when the own-container stop was issued; no passing acceptance or live migration interruption claimed. T352 reruns corrected suite. Operational container/legacy DB untouched. Raw rebuild/.tools/trade-return-T351.log retained.


## T352 | passed
Task: R11
Step: Atomic original-delivery commercial return final local acceptance
Date: 2026-12-01
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-returns-verified.ps1 pdm run python manage.py test wholesale_tests.test_returns browser_tests.test_trade_returns_browser wholesale_tests.test_return_review wholesale_tests.test_statements wholesale_tests.test_collections.CollectionTests.test_native_atomic_rollback_wrong_journal_immutable_invoice_and_generic_inverse wholesale_tests.test_invoices.TradeInvoiceTests.test_native_source_rollback_amount_generic_inverse_release_and_loss wholesale_tests.test_deliveries.DeliveryTests.test_permissions_runtime_http_rollback_generic_inverse_and_retained_loss purchasing_tests.test_returns.PurchaseReturnTests.test_paid_credit_real_stock_cost_ledger_and_saved_correction inventory_tests.test_issue_posting.ValuedIssuePostingTests.test_actual_issue_cogs_correction_replay_and_retirement --noinput --verbosity 2 --failfast`
Result:18 passed928.367s exit0, synthetic PostgreSQL16 and cached Chromium source image, container optics-rebuild-trade-returns-verified-20261201. Six new return PG cases, one actual desktop/phone-noJS browser case, four original-return-review cases (two pure/two PG), two statements and five retained collection/invoice/delivery/supplier-return/standalone-issue cases. T350 smoke overlaps; not19 distinct. T349 SQL alias and T351 loader failure retained. Raw rebuild/.tools/trade-return-T352.log.
Actual partial/full posted returns, independent line/delivery prefix money-VAT-rounding/cost conservation, retained credit, exact stock/value/JE/audit and source/book/pool/ledger reconciliation, LIFO saved inverse and debt/overdue restoration, collection inverse clamp/current collection native cap, effective history/statements, known-zero/no invented JE and serial identity. Native missing-audit/wrong-JE rollback, restricted runtime/tenant/revoked scope/CSRF/replay, same-key and competing remaining quantity/return-vs-delivery-inverse, source immutability/late stock write/generic JE bypass/loss refusal and original-source consumption fences. Existing read review has no side effects. Inspected posted phone and corrected desktop screenshots; readable, browser overflow assertions passed.
Source-model drift previously returned No changes detected. Final `pdm run python -m compileall -q wholesale wholesale_tests browser_tests/test_trade_returns_browser.py wholesale/positions.py inventory/cost_book.py finance/journals.py` from rebuild exit0. After image pinning, invoice_position customer-credit unary negation changed to copy_negate to preserve exact low ambient Decimal precision: `pdm run python .tools/check-return-position-precision.py` exit0 checks exact1111111010.35 with precision3 against the actual extracted function and controlled reader dependencies. This isolated arithmetic check is not PostgreSQL evidence; T352 ran otherwise identical normal-context position behavior.
No full regression/capacity/CI/I01–I20/official/provider/operational acceptance. No legacy DB, deletion, push or operational container/database/grants update. M08 remains in_progress: next actual separate same-branch bank/treasury customer-credit refund+saved inverse and consumption fences, then composed acceptance; M05 and other explicit gates retained.

T352 final mandatory checks2026-12-01 after README/PLAN/STATUS/CHANGELOG/acceptance/access/ADR updates: `pwsh -NoProfile -File scripts/check-rebuild.ps1` exit0, existing depth10 fixture serialization warnings only; `pwsh -NoProfile -File scripts/check-discovery.ps1` exit0,781 tracked legacy records/10 source-linked specifications/6 classification+4 inventory comparison boundaries, no inventory refresh; `git -c core.safecrlf=false diff --check` exit0. No legacy files deleted or changed by this task. Final STATUS R11-M08 in_progress; actual return writer accepted, next independent customer-credit refund+saved inverse/native consumption fences, then composed acceptance. Existing operational image/database/grants not updated; M05/official/provider/hosted gates retained.

## T353 | failed
Task: R11
Step: R11-M08/ADR0128 actual customer-credit refund smoke
Date: 2026-12-02
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-refund-smoke.ps1 pdm run python manage.py test wholesale_tests.test_refunds.TradeRefundTests.test_actual_partial_full_exact_credit_bank_ar_and_saved_source_correction --noinput --verbosity 2 --failfast`
Result:1 error79.086s exit1, synthetic PostgreSQL16 container optics-rebuild-trade-refund-smoke-20261202. Partial/full actual refund and balances/statement/source-consumption assertions reached; fixture passed empty string instead of None to blocked source configuration, rejected by existing validation. Fixed fixture only; source guard not relaxed. No complete acceptance. Raw rebuild/.tools/trade-refund-T353.log. T354 reruns corrected new and affected cases, operational container/legacy DB untouched.

## T354 | passed
Task: R11
Step: R11-M08/ADR0128 actual customer-credit refund targeted acceptance
Date: 2026-12-02
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-refunds-final.ps1 pdm run python manage.py test wholesale_tests.test_refunds browser_tests.test_trade_refunds_browser wholesale_tests.test_returns.TradeReturnTests.test_native_rollback_runtime_replay_scope_late_write_generic_inverse_and_loss wholesale_tests.test_collections.CollectionTests.test_native_atomic_rollback_wrong_journal_immutable_invoice_and_generic_inverse wholesale_tests.test_statements wholesale_tests.test_return_review.ReturnAmountTests --noinput --verbosity 2 --failfast`
Result:11 passed553.941s exit0 on isolated PostgreSQL16/Chromium. Four new actual-refund PG/HTTP cases, one new desktop/phone-noJS browser, retained native return and collection cases, two statement and two pure return-money cases. Partial/full refunds and inverse with blocked replacement source; exact bank/AR/customer credit/statement and unchanged stock/value/collection totals. Runtime accountant/tenant/branch/customer/revoked/cashier/CSRF/forged fields/stale source-credit-funds/reference/replay, independent same-key/competing-credit/refund-vs-return correction. Native exact amount/funds caps, missing-audit/wrong-JE rollback, generic inverse/source mutation/loss rejection, return consumption and separately funded collection consumption bypass rejection; actual treasury refund/inverse. Partial-return review subtracts already-refunded credit. Browser screenshots posted phone and corrected desktop inspected, readable; overflow assertions passed. T353 fixture failure retained. Raw rebuild/.tools/trade-refund-T354.log.
Limit: this pinned image precedes the final native current-original-account/ancestor activation guard and its disabled/reactivated-account test. T355 targets that addition; no final ADR0128 acceptance until it passes. Not a full regression/CI/scale/official/provider/operational result. Operational image/DB/grants and legacy DB untouched.

## T355 | passed
Task: R11
Step: R11-M08/ADR0128 final native original-account activation guard
Date: 2026-12-02
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-refunds-accounts.ps1 pdm run python manage.py test wholesale_tests.test_refunds.TradeRefundTests.test_actual_partial_full_exact_credit_bank_ar_and_saved_source_correction wholesale_tests.test_refunds.TradeRefundTests.test_failure_native_amount_funds_audit_journal_consumption_and_loss --noinput --verbosity 2 --failfast`
Result:2 passed117.915s exit0, synthetic PostgreSQL16 container optics-rebuild-trade-refunds-accounts-20261202. Final native guard requires both original bank and receivable accounts active/non-group with active ancestors for forward/inverse. Actual blocked-source then disabled-original-bank inverse denied by service and direct native header; reactivation permits saved inverse with original account snapshots despite newer account version. Normal partial/full and saved source correction and all native rollback/amount/funds/consumption/generic/loss/treasury boundaries rerun and pass. Raw rebuild/.tools/trade-refund-T355.log. Two cases overlap T354, so11 distinct latest-pass relevant cases across T354/T355, not13. T354 browser/runtime/concurrency/statement and retained cases were on the immediately preceding image; only native current-account guard and its specific failure test changed afterward. No full-suite/scale/CI/official/production claim.
Additional checks2026-12-02: `pwsh -NoProfile -File rebuild/.tools/run-trade-price-migrations.ps1 pdm run python manage.py makemigrations --check --dry-run` exit0, No changes detected, after new model/schema generation and before guard-only addition (no subsequent model edits). `pdm run python -m compileall -q wholesale wholesale_tests browser_tests/test_trade_refunds_browser.py finance/models.py finance/journals.py finance/journal_views.py finance/migrations/0032_remove_journalentry_finance_posted_entry_valid_and_more.py finance/migrations/0033_journalentry_trade_refund_and_more.py directory/db_roles.py access/policy.py workspace/labels.py config/urls.py` from rebuild exit0 on final source; `git -c core.safecrlf=false diff --check` exit0 before final docs. Existing tracked migrations retained unchanged; newly generated preparation0032 remains no-op and constraints replace atomically in0033; source0011 gated until0012. No legacy deletion/inventory refresh, operational deployment, DB/grant update or push.
Final state: refund writer accepted locally; R11-M08 remains in_progress for composed actual order-to-credit/reservation/invoice/due/collection/delivery/return/refund/saved-correction acceptance and cross-branch credit/source/stock/value/ledger/statement reconciliation, then M09. M05 scale/prefix/cutover and official/provider/hosted/deployment gates retained.
T355 final mandatory checks2026-12-02 after README/PLAN/STATUS/CHANGELOG/acceptance/access/ADR updates: `pwsh -NoProfile -File scripts/check-rebuild.ps1` exit0 (existing depth10 fixture serialization warnings only); `pwsh -NoProfile -File scripts/check-discovery.ps1` exit0 (781 tracked legacy records/10 source-linked specifications/6 classification+4 inventory comparison boundaries, no inventory refresh); `git -c core.safecrlf=false diff --check` exit0. Final next_step R11-M08 and composed acceptance next_work recorded, M08 remains in_progress; original operational image/database/runtime grants unchanged. No cleanup deletion or push.

## T356 | failed
Task: R11
Step: R11-M08/ADR0129 composed commercial cycle test loader
Date: 2026-12-02
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-cycle.ps1 pdm run python manage.py test wholesale_tests.test_cycle browser_tests.test_trade_cycle_browser --noinput --verbosity 2 --failfast`
Result:1 loader error0.000s exit1, no functional test body. Runner started before asynchronous source-image build completed and pinned prior image c439d7ff without new cycle modules. Build then completed at71ad5fde; corrected orchestration waits for source build completion before starting T357. No passing acceptance, no operational/legacy database action. Raw rebuild/.tools/trade-cycle-T356.log.

## T357 | failed
Task: R11
Step: R11-M08/ADR0129 composed cycle first functional run
Date: 2026-12-02
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-cycle-verified.ps1 pdm run python manage.py test wholesale_tests.test_cycle browser_tests.test_trade_cycle_browser --noinput --verbosity 2 --failfast`
Result:1 error63.296s exit1 on isolated PostgreSQL16. New cross-branch fixture requested payment_days0 for enabled credit, rejected by existing1–3650 policy before cycle actions. Corrected fixture to1 and explicit due/+1 read boundaries without backend clock advancement. No production validation relaxed. T358 reruns all3 new cases (remaining2 unreached), also strengthens actual post-issue selected-price change and numeric-zero browser assertion. Raw rebuild/.tools/trade-cycle-T357.log. Operational/legacy database unchanged.

## T358 | passed
Task: R11
Step: R11-M08/ADR0129 composed commercial sale acceptance
Date: 2026-12-02
Command: `pwsh -NoProfile -File rebuild/.tools/run-trade-cycle-corrected.ps1 pdm run python manage.py test wholesale_tests.test_cycle browser_tests.test_trade_cycle_browser --noinput --verbosity 2 --failfast`
Result:3 passed180.026s exit0 on isolated PostgreSQL16 and cached Chromium, container optics-rebuild-trade-cycle-corrected-20261202. Two new composed PG cases and one new desktop1440/phone390-noJS browser case. Failed T356 loader and T357 invalid zero-day fixture preserved; no old production policy relaxed. Raw rebuild/.tools/trade-cycle-T358.log.
Actual case1 starts from master/catalogue/tax/accounts/explicit valued opening, commercial customer price90, draft/edit final177, hold177 then invoice177 without double exposure; dispatch before collection stock5/value50 to3/value30, bank140 leaves37; original-line returns88.50+88.50 and refunds20+31.50+88.50 settle customer credit and bank. Missing-return-audit rolls back source/stock/value/JE state. Ordered saved inverses restore debt37 then177, physical stock5/reserved0/value50, invoice inverse restores hold177 and release clears exposure. Current catalogue changed120, old rule disabled and replacement selected price130; saved inverses retain original price/account/cost. Every source-book/pool/ledger check passes; final per-branch/per-account net balances equal initial opening baseline, corrected statement zero active amounts, immutable sources/history retained. Clinical and retail-shift/order counts unchanged.
Actual case2: saved1-day terms and native as_of due/due+1 boundaries (not advanced backend clock); invoiceA200/collection100 leaves100 global debt. Independent branch approvals115 each compete under300 limit, exactly one wins. After release and actual invoiceB115, returnA200 creates credit100 while B debt115 remains visible; refundA100 does not free extra credit headroom. A new held115 gives used230; refund+return corrections restore used330, so subsequent new approval is refused. Current cashier posting, accountant selected-branch/no other-branch/revoked access, foreign tenant and refusal state verified in composed history. Corrections/release restore global exposure0 and exact per-account baseline in both branches.
Browser starts with no commercial draft/invoice sources, enters profile->draft->credit->invoice->dispatch before collection->partial bank80->original return115->independent refund80->refuses consumed-return correction->saved refund/return/collection/delivery/invoice inverses->hold release/cancel. Both desktop and phone with JavaScript disabled execute actual CSRF forms; cashier historical refund403. Persisted source counts4 each (two original/inverse pairs), bank/AR ledger baseline, pool5/value50, source/pool/ledger match and exposure0 verified. Inspected refund phone and restored desktop screenshots; readable and overflow assertions passed. Shared no-JS navigation menu not claimed; initial profile entered by direct scoped URL, subsequent workflow links/forms and saved source URLs used.
Final `pdm run python -m compileall -q wholesale_tests/test_cycle.py browser_tests/test_trade_cycle_browser.py` from rebuild exit0. No application model/schema/adapter/source-authority change, new migration, production grant, cleanup deletion or operational/legacy DB action in this increment; isolated QA source image updated only. M08 closure is local initial commercial scope with retained ADR0119–0128 source/native/runtime/concurrency evidence, not a new full-suite/CI/capacity/I01–I20/official/provider result. Next M09 combined purchasing/commercial acceptance; M05 scale/prefix/cutover, official/hosted/operational gates remain.
T358 final mandatory checks2026-12-02 after README/PLAN/STATUS/CHANGELOG/acceptance/access/ADR updates: `pwsh -NoProfile -File scripts/check-rebuild.ps1` exit0 (existing depth10 fixture serialization warnings only), including M08 done with all historical passing evidence; `pwsh -NoProfile -File scripts/check-discovery.ps1` exit0 (781 tracked legacy records/10 source-linked specifications/6 classification+4 inventory comparison boundaries, no refresh); `git -c core.safecrlf=false diff --check` exit0. Historical T338/T339/T342/T343/T346/T347/T348 passing headings normalized to registry format with Task/Step after checking their recorded passing results; commands/dates/results/limitations and failed attempts unchanged. STATUS M08 done locally, next_step M09 pending, parent R11 still in_progress; current progress condensed with history retained in ADRs/TEST_LOG. Explicit M05/official/provider/hosted/operational blockers retained. Operational container/image/database/grants unchanged; no deletion or push.

## T359 | passed
Task: R11
Step: R11-M09/ADR0130 combined purchasing and commercial acceptance
Date: 2026-12-02
Command: `pwsh -NoProfile -File rebuild/.tools/run-purchase-commercial.ps1 pdm run python manage.py test purchasing_tests.test_commercial_cycle browser_tests.test_purchase_commercial_browser purchasing_tests.test_posting.CombinedPurchasePostingTests.test_saved_cost_reversal_and_clean_book_reconciliation --noinput --verbosity 2 --failfast`
Result:4 passed276.479s exit0, isolated PostgreSQL16/Chromium container optics-rebuild-purchase-commercial-20261202. Two new combined PG cases, one new desktop/phone-noJS full purchase+sale+supplier-return/refund/correction flow, one retained original purchase reversal/book/tracking case. Actual opening5/value50 plus purchase3/acquisition60 gives8/value110; wholesale issue2 cost27.50 and browser issue1 cost13.75; original customer cost restored and original supplier return removes60, both bank settlements/refunds and source/stock/value/book/per-account ledger/statement baseline match after saved corrections. Independent supplier-return3 versus commercial-delivery7 from stock8 permits exactly one, corrected winner restores exact baseline. Missing supplier-refund audit rolls back source/JE/funds/counters; accountant alone denied stock return, restricted SQL accountant refund positive, current branch revocation/cashier/foreign tenant and same-key/content-conflict proof in composed history.
Implemented service fix: reverse_combined_purchase checked existing inverse before looking up same operation_key, incorrectly refusing a saved successful retry. Current branch/tenant/permissions and original source resolution still precede key lookup, digest still binds actor/company/branch/purchase/reason; only new reversal requests proceed to consumption/existing-inverse/current-state checks. Saved retry returns same row with no source/stock/JE/audit/counter changes. No native authority/schema/grant changed. Existing commercial browser flow mechanically extracted as a reusable test helper, exercised twice by new combined browser; no application UI change.
Raw rebuild/.tools/purchase-commercial-T359.log. Inspected supplier-refund phone and restored purchase desktop screenshots; readable and overflow assertions passed. Final period-closure/new-write versus saved-replay extension is test-only and follows in T360; no broad repeated suite or final M09 closure before that targeted check. Not full regression/CI/scale/official/provider or operational acceptance. Operational/legacy DB untouched, no push.

## T360 | passed
Task: R11
Step: R11-M09/ADR0130 final period and saved-retry boundary in combined cycle
Date: 2026-12-02
Command: `pwsh -NoProfile -File rebuild/.tools/run-purchase-commercial-period.ps1 pdm run python manage.py test purchasing_tests.test_commercial_cycle.PurchaseCommercialCycleTests.test_shared_weighted_cost_both_settlements_returns_refunds_and_saved_baseline --noinput --verbosity 2 --failfast`
Result:1 passed65.462s exit0, isolated PostgreSQL16 container optics-rebuild-purchase-commercial-period-20261202. Full combined weighted-cost/both-settlements/customer+supplier returns/refunds/inverse baseline rerun with real accounting-period close: new purchase inverse rejected and source/stock/value/JE/audit/counter state unchanged. Reopen permits original request, later close still permits same-key saved result with no changes; changed intent/current cashier/foreign tenant denied; reopened final book/pool/ledger and branch balances match initial stock5/value50 plus explicit bank200 funding. Existing immutable roles restrict purchase.prepare to owner, so service _access still requires current owner authority before replay; no additional permission/template change introduced.
T359's other cases and browser remain relevant: production service source unchanged after its4-case image; only final period test extended. Four distinct latest-pass cases across T359/T360, not5. Raw rebuild/.tools/purchase-commercial-T360.log. `pdm run python -m compileall -q purchasing/posting.py purchasing_tests/test_commercial_cycle.py browser_tests/test_purchase_commercial_browser.py browser_tests/test_trade_cycle_browser.py` from rebuild exit0 on final files. No model/schema edits/new migration claimed or needed, no grant/policy/public authority/provider change, no legacy database/deletion, push or operational deployment. No full-suite/CI/scale/official acceptance.
M09 functionally complete in first supported scope with retained M05/M06/M08 native/source/tracking/rounding/period/permission evidence; parent R11 remains in_progress because M05 retained family coverage/native trusted prefix publication/capacity/cutover gates remain open. Next capacity_prefix_verification under R11-M05, preserving existing denied publication/scale gates and confirmed capacity profile. Official/hosted/device choices/deployment blockers unchanged.
T360 final mandatory checks2026-12-02 after README/PLAN/STATUS/CHANGELOG/acceptance/access/ADR updates: `pwsh -NoProfile -File scripts/check-rebuild.ps1` exit0 (existing depth10 fixture serialization warnings only, M09 done evidence/dependency checks included); `pwsh -NoProfile -File scripts/check-discovery.ps1` exit0 (781 tracked legacy records/10 source-linked specifications/6 classification+4 inventory comparison boundaries, no refresh); `git -c core.safecrlf=false diff --check` exit0. Final STATUS M09 done functionally/local, parent R11 and M05 in_progress; next_step R11-M05/capacity_prefix_verification with remaining family/native publication/scale/cutover work explicit. Existing official/provider/hosted/device/deployment blockers retained; operational image/container/database/grants unchanged. No legacy deletion or push.
