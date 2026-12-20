# ADR0067 — Moving-average arithmetic contract; setup/posting draft

2026-11-16; R11-M03 started after M02/T150. User chose moving weighted average. The method and pure arithmetic contract below are accepted for development; configuration, opening and financial posting remain unimplemented drafts. No active valuation method is persisted or enabled by this module. Q16 opening values/date and account mappings remain pending configuration and review.

## Accepted arithmetic contract

The cost pool is ultimately scoped by tenant/branch/variant; this pure module carries only an explicit quantity and total acquisition value, not IDs or authorization. Physical lot/serial identity stays a separate caller obligation. Persisted totals use exact integer halalah within current SAR ledger capacity, quantities within the existing bigint stock capacity. Receipt adds explicit total acquisition cost to the pool. Issue takes HALF_UP(pool value × issued quantity / quantity on hand); remaining value is subtraction, and final exhaustion leaves exactly zero quantity/value. Never multiply a six-decimal displayed average back into ledger amounts.

Original issue cost is the return source even after later purchases change the average. Partial returns allocate cumulative HALF_UP prefixes of that saved source quantity/value, so all portions close to original cost; callers must load/authorize the persisted source and active prior-return quantity. An exact return correction removes its saved quantity/value, not current average. It rejects unavailable quantity/value and zero quantity with stranded value; any future variance/revaluation alternative requires a separate decision rather than rewriting historical COGS.

Unknown opening cost is rejected. Explicit zero value is arithmetically valid but still needs approval/reason in the later opening workflow. Pools/results are immutable values; none is evidence of posting authority, SQL constraints, idempotency, branch access or consumed-return tracking.

## Verified implementation boundaries

- inventory.StockBalance has branch/variant, on_hand/reserved/version; it has no acquisition value. StockMovement preserves quantities and exact lot/serial identity, not cost. R10 delivery/return services do not post inventory valuation/COGS.
- inventory.tracking explicitly distinguishes physical lots/serials from ordinary stock. Existing expiry/identity rules remain binding. A financial cost method must not silently choose a different physical lot or permit expired stock.
- finance.Account supports asset/liability/equity/revenue/expense and normal-side/account-tree validation; AccountingPeriod gates posting. sales.billing_setup.validate_accounts shows the existing explicit role/account pattern, not purchase authorization or purchase cost configuration.
- No old average_cost, last_purchase_price or catalog selling price is an approved opening value. No real legacy DB or runtime cost data was inspected or imported for this review.

## Method-independent requirements to carry into implementation

1. All persisted monetary totals remain exact SAR amounts, with deterministic residual allocation; a displayed average unit cost is not an independent authoritative total. Quantity, value and source identity must reconcile after complete issue/return/reversal cycles. Define precision and allocation tests with the selected method before posting code.
2. Physical stock selection and financial valuation are separate inputs. Preserve original tracking and saved original cost for returns/corrections; do not recompute a historic return using the latest selling price or unapproved historic average.
3. An opening proposal requires an explicit effective date, approved values and expected quantity/version from a real current stock snapshot. Missing value is not zero; an explicitly approved zero value needs its own valid business explanation. Later movement invalidates an unposted snapshot.
4. Opening affects value accounting only, not physical on_hand/reserved or old documents. The opening source and its JE must commit atomically with version/idempotency/audit, proper period/account mapping and restricted SQL guards. No cost activation from a preview or a setup flag alone.
5. Existing sale/stock history is not retrospectively regenerated or rewritten. Before enabling valued stock flows, define the supported boundary for older unvalued deliveries/returns, future issues/transfers/counts/reversals and incomplete opening coverage; unknown original cost must fail explicitly rather than fabricate COGS.
6. Inventory asset, supplier payable, COGS, opening balancing and any tax/rounding roles require reviewed explicit account mappings. No default chart codes, fallback to a retail cash register, or inferred input-tax recovery. Details remain for setup acceptance and later purchase writer.
7. User choice Q15 remains binding: a future purchase posts supplier invoice, goods receipt, acquisition value, payable and JE together. No standalone receiving-awaiting-invoice or GRNI work is added by this cost policy.

## Acceptance stages

- cost_policy_contract: selected moving weighted average and the arithmetic rules above; completion requires executed pure failure/residual/conservation tests. Pure tests never prove database authorization, concurrency or accounting posting.
- purchase_cost_setup_core: explicit live permissions/branch scope, immutable configuration revisions and strict account trees/date/version/replay, SQL/runtime grants and PostgreSQL failures/concurrency. Saving settings alone creates no cost balance or JE.
- purchase_cost_setup_ui: bounded setup/history/readiness, permissions and CSRF, desktop and phone without JS; warnings identify missing opening coverage rather than imply valuation is active.
- opening_cost_posting: real PostgreSQL exact quantity/version snapshot verification, independent source/JE, all-or-nothing rollback/counters/replay/concurrency, source/amount/identity guards and immutable reverse. No networks under locks.
- opening_cost_ui_and_reconciliation: explicit proposal/approval and original/correction records, matching value/stock/ledger and composed operational tests. Close M03 only after applicable financial acceptance is actually passed.

Next dependent work is explicit setup/account validation, then opening posting/UI/reconciliation. Opening dates and actual values will be required configuration inputs; this draft does not choose or seed them. Existing R10 deliveries/returns are not retrospectively valued and valued-stock writers must define their compatibility boundary before activation.

Evidence2026-11-16 T151:10 pure cases passed Windows/0.066s and native Linux/0.081s (same cases repeated,10 distinct). Integer residual/source-prefix/exhaustion/overflow/strict type/value/unknown opening/immutable pool and low Decimal context controls, with exhaustive small-pool conservation. cost_policy_contract complete only; no DB models/migrations/stock/accounting/permission/UI/provider/deployment changes. purchase_cost_setup_core/UI and opening writer/UI/reconciliation remain pending. File retains draft suffix because setup/posting activation policy is still unfinished.

Follow-up2026-11-17 ADR0075/T165: pure transfer/count/exact correction helpers supplement this arithmetic; source-aware operating book and adapter/cutover acceptance are staged in M05. No change to existing source-prefix return policy or opening freeze.
