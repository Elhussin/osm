# ADR0075 — Operating valuation contract and staged M05 acceptance

2026-11-17; after R11-M04/T164. R11-M05 is in progress. Only operating_cost_contract is implemented in this slice: pure transfer/count/correction calculations plus the source-aware persistence/cutover contract below. No table, grant, migration, HTTP writer, COGS posting or freeze release is implemented or accepted here.

## Source-aware operating book — contract for the next milestone

A future tenant-only operating book has one current pool per branch/variant/cost epoch, with exact quantity/halalah and monotonically increasing version; lot/serial selection remains physical stock authority. Initialize an epoch from an authorized sealed active opening and complete stock/position versions, including explicit zero. A genuinely empty variant starts0/0 only after locked physical coverage proves empty. Positive unknown stock never starts at zero. Existing immutable opening lines remain original evidence, not a mutable operating pool.

Every value transition needs an immutable document and typed relational source/line links to opening, combined purchase receipt, stock operation/reservation issue or sale delivery/return. A generic user-supplied source string/JSON or a session flag is insufficient posting authority. Persist before/after pool quantity/value/version, exact signed delta, physical movement/position links, source lineage, actor, period/account snapshots, request UUID/fingerprint, and reversal/source-consumption links. Quantity-neutral reservation events require validated physical coverage but no value delta/JE. Source-completion guards require matching full physical/value/journal effects at commit; prevent orphan/duplicate/late lines, direct pool drift and source history changes. Zero-value events remain auditable without fabricated zero JEs. Runtime grants and SQL must be exercised positively and negatively on actual PostgreSQL.

Authorize live tenant/branch/actions before source lookup/count/recovery; transfer requires both branches and both pool epochs ready. Accountants reading saved cost documents do not gain current-stock access. Persisted command recovery is actor/intent-bound, reauthorized before returning old results; stale state cannot be resubmitted as new intent. Use shared access fence, deterministic branch/variant/position lock order and current physical/cost version comparisons. No network calls under locks. Source, quantity, value, JE/counter, audit and completion commit atomically; injected failure anywhere rolls everything back. Concurrent same-key returns one source; different-key competing versions and duplicate reversal/return consumption cannot overdraw.

## Arithmetic implemented now

inventory.cost_transitions builds on ADR0067 integer arithmetic. Transfer issues at the source moving average, preserving its halalah residual; destination receives exactly that saved cost regardless of destination average. An exact transfer correction removes the saved quantity/value from destination and restores it at origin, never recomputing current average. Reject insufficient quantity/value, capacity overflow and empty quantity with stranded value. Physical availability/reservations, source-once eligibility, branch identity and source/period authority are later adapter obligations, not proved by a Python value object.

A physical count loss issues at current moving average; complete exhaustion consumes the entire remaining value. Found stock requires an explicit acquisition total, including explicit approved zero: unknown is rejected, never inferred from sale price or current average. Its operator explanation, reviewed gain/loss account policy and approvals must be implemented before a count writer. No-change count cannot revalue. Count correction requires unchanged saved post-count quantity/value and, in the future adapter, exact saved physical/pool versions (equal amounts cannot detect intervening round trips). It restores saved pre-count values, not a recalculated average. Invalid saved loss/no-change facts are rejected. Pure dataclasses are calculations, never trusted persisted source receipts.

## Coverage that must precede daily cutover

| Current source path | Required valued behavior and acceptance |
|---|---|
| inventory.services receive_matrix/reverse_receipt and item receipts | Old R08 receipt is not a supplier invoice. Define explicit compatible valuation source or deny in valued epochs; never silently invent cost. Reverse only saved eligible source cost. |
| inventory.reservations reserve/change/issue/reverse | Holds/releases have zero value; issue consumes current cost once, reversal restores saved cost with physical availability and source consumption guards. |
| inventory.operations transfer/count/reverse | Both-branch same-value transfer, explicit found cost/current-average loss, versioned correction, tracking/reservation conservation and correct branch JE accounts/periods; missing map or epoch fails. |
| sales.deliveries deliver_sale/reverse_delivery | Delivery physical issue and inventory asset/COGS posting together; saved delivery cost per line and cumulative source consumption. Reversal restores exact saved cost. Preserve full-payment delivery rule. |
| sales.returns post_sale_return/reverse_sale_return | Preserve existing atomic approve+resalable return+refund. Add original-delivery cost restoration with cumulative prefix allocation, never current cost; correction removes saved restored cost. Existing sales/VAT/refund accounting stays distinct from inventory/COGS. |
| purchasing future combined posting | Locked current draft/supplier/tracking/tax/maps/period, unique company+supplier+normalized invoice ref, supplier invoice+receipt+value+payable+JE source atomically; draft receipt is not authority. No GRNI/separate pre-invoice receipt. |

Older unvalued deliveries/receipts/returns retain history; do not reconstruct historical COGS or label them valued. Before cutover, define and test explicit denial or separately reviewed forward treatment for every legacy-source reversal/return, including interactions with a new opening epoch. No unknown-value fallback. Setup currently maps inventory/payable/COGS/opening/rounding/input VAT, not a reviewed stock gain/loss role: count accounting must resolve this before its adapter. Input VAT proposals are not tax authority; posting requires separate reviewed tax contract.

## Milestones and closure evidence

1. operating_cost_contract: source contracts/coverage and executed pure transfer/count/failure/conservation/correction tests; no DB or activation acceptance.
2. operating_value_book: additive tenant models, immutable typed sources/pools/epoch lineage, atomic service and actual PostgreSQL constraints/grants/migration/rollback/concurrency/live ACL proof. Stock stays frozen; no production pool seeded.
3. valued_stock_and_sales_adapters: complete table above, saved return/correction allocation, old-unvalued compatibility and physical/value/JE reconciliation. Cross-branch and tracking concurrency, source-once/partial return limits, missing map/closed period/revoked scope, runtime denials; no freeze release yet.
4. combined_purchase_posting: atomic supplier source/receipt/JE/payable, duplicate invoice/source guards, tax review, restricted runtime/concurrency/rollback and auditable exact reversal path. No supplier payment assumption (Q17 remains).
5. purchase_posting_workspace: dedicated explicit review/confirmation/history/reconciliation, CSRF/live ACL/staleness, desktop/phone-no-JS and composed real PostgreSQL writes.
6. valued_cutover_acceptance: full source matrix including mixed epochs/old sources; clear readiness labels; migrations/runtime/direct-SQL and operational composed tests, then explicit source-aware replacement of fences. No environment/configuration bypass or settings-only activation. Parent M05 stays open until all six pass.

The current inventory0009 frozen-opening SQL remains unchanged. This slice neither persists an operating pool nor touches an existing opening, stock, financial document or running UI. No external/provider evidence, full-suite or CI inferred.

Follow-up2026-11-17 ADR0076: operating_value_book is split into opening_epoch_seed (typed opening lineage, immutable initial pools and PostgreSQL seed acceptance) and operating_value_events (typed movements/source consumption, lawful versioned pool transitions and source/journal completion). Seed does not close operating_value_book or release frozen stock.
