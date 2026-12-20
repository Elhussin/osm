# ADR0104 — Valued Cutover Acceptance & Public Stock Operations Routing

2026-11-25; IN PROGRESS. Milestone 6 (`valued_cutover_acceptance`) under R11-M05. This is an acceptance contract and work in progress, not evidence of closing M05/R11 or deploying the public cutover.

### Context & Milestone Boundary
Under ADR0075, R11-M05 was structured into six sequential milestones:
1. `operating_cost_contract` (ADR0075 / T165 — pure arithmetic contract)
2. `operating_value_book` (ADR0076–ADR0100 / T170, T196, T256 — private typed value kernels for seed, empty coverage, delivery, return, issue, receipt boundary, transfer, and count)
3. `valued_stock_and_sales_adapters` (ADR0101 / T258 — unified domain adapters facade with trigger fences active)
4. `combined_purchase_posting` (ADR0102 / T259 — atomic supplier invoice, goods receipt, payable, and moving-average pool valuation)
5. `purchase_posting_workspace` (ADR0103 / T260 — UI workspace, posting and reversal actions, invoice detail view, CSRF, and permissions controls)
6. **`valued_cutover_acceptance`** (Current milestone — operational cutover routing generic public stock and sales services through valued adapters on valued branches, preserving unvalued branches, maintaining database trigger fences against direct SQL bypass, with parent R11-M05 remaining open until acceptance)

### Problem & Architectural Goal
Prior to this cutover, private valued kernels and unified adapters (`inventory.valued_adapters`) existed and passed extensive isolated testing, but generic public service entry points (`sales.deliveries.deliver_sale`, `sales.returns.post_sale_return`, `inventory.reservations.reserve_stock`, `inventory.reservations.change_reservation`, `inventory.operations.post_operation`) remained unadapted. As a result, calling generic public functions on branches with sealed active `CostEpoch` hit the database trigger fence `inventory_fence_opening_stock` and failed with `IntegrityError` ("no freeze release yet").

Public routing resolves existing authorized source history before the current branch epoch. A completed unvalued request remains unvalued history; a typed source remains typed after epoch retirement. New requests use the active branch epoch:
1. **Valued Branches (`is_branch_valued == True`):**
   - Automatically route operations through the verified valued adapter kernels (`inventory.valued_adapters`), creating immutable value events, value lines, updating moving-average cost pools, and generating balanced double-entry financial journal entries.
2. **Unvalued Branches (`is_branch_valued == False`):**
   - Preserve 100% transparent legacy behavior without touching cost pools or creating financial entries.
3. **Trigger Fence Retention:**
   - The PostgreSQL trigger fence `inventory_fence_opening_stock` remains active in the database schema as a fail-closed guard preventing rogue direct SQL inserts or unadapted mutations on valued branches.
4. **Supplier Receipts on Valued Branches:**
   - Standalone unvalued receipts (`receive_stock`, `receive_matrix`) are forbidden on valued branches and fail closed with a clear Arabic ValidationError directing users to the combined purchase posting workflow (`purchase-post`).

### Service Routing Architecture

1. **Sales Delivery (`sales.deliveries`):**
   - `deliver_sale`: Checks `is_branch_valued(invoice.order.branch_id)`. If valued, invokes `deliver_valued_sale`, booking COGS and Inventory Asset journal entries. If unvalued, executes existing unvalued delivery.
   - `reverse_delivery`: Checks `is_branch_valued(original.invoice.order.branch_id)`. If valued, invokes `reverse_valued_delivery` using exact saved cost. If unvalued, executes existing unvalued reversal.

2. **Sales Return (`sales.returns`):**
   - `post_sale_return`: Checks `is_branch_valued(delivery.invoice.order.branch_id)`. If valued, invokes `post_valued_return`, restoring exact delivery allocation cost. If unvalued, executes existing unvalued return.
   - `reverse_sale_return`: Checks `is_branch_valued(original.delivery.invoice.order.branch_id)`. If valued, invokes `reverse_valued_return`. If unvalued, executes existing unvalued reversal.

3. **Inventory Reservations (`inventory.reservations`):**
   - `reserve_stock`: Checks `is_branch_valued(branch_id)`. If valued, invokes `reserve_valued_stock`, keeping `CostPool.held` synchronized with physical balance.
   - `change_reservation`: Checks `is_branch_valued(reservation.branch_id)`:
     * `kind == 'release'`: routes to `release_valued_stock`.
     * `kind == 'cancel'`: routes to `cancel_valued_stock`.
     * `kind == 'issue'`: routes to `issue_valued_stock`, consuming moving average cost and booking COGS journal entry.
     * `kind == 'reverse_issue'`: routes to `reverse_valued_issue` using exact saved cost.

4. **Inventory Operations (`inventory.operations`):**
   - `post_operation`:
     * `kind == 'transfer'`: If source or destination branch is valued, requires both branches to be valued and routes to `transfer_valued_stock` (two balanced branch journal entries).
     * `kind == 'count'`: If source branch is valued, routes to `count_valued_stock` (variance accounting with gain/loss accounts).
   - `reverse_operation`:
     * reversed transfer: routes to `reverse_valued_transfer`.
     * reversed count: routes to `reverse_valued_count`.

5. **Direct Stock Receipts (`inventory.receiving`, `inventory.services`):**
   - `receive_stock` and `receive_matrix`: Check `is_branch_valued(branch_id)`. If valued, fail closed with `ValidationError` to enforce commercial purchase invoice posting.

### Verification & Acceptance Criteria
1. Full source matrix tests covering delivery, return, hold, release, cancel, standalone issue, paired transfer, physical count (gain, loss, match), and reversals through public service interfaces.
2. Complete reconciliation check via `epoch_detail`: `source_match = True`, `pool_match = True`, `ledger_match = True`.
3. Unvalued branch compatibility: identical public service calls on unvalued branches succeed with zero cost events and zero journal entries.
4. Raw direct SQL attempts without valued source context continue to be blocked by `inventory_fence_opening_stock`.
5. Retained regression verification across `inventory_tests.test_valued_adapters`, `purchasing_tests.test_workspace`, and `purchasing_tests.test_posting`.


### Corrective contract following the 2026-11-25 audit
- ADR0105 binds every quantity/value variance (also zero-value quantity changes and corrections) to an immutable CountRequest and a different currently authorized posting actor. Matching counts do not require a second person. Existing sources keep null approval references as history; no fabricated backfill. New physical and valued writers are guarded in PostgreSQL.
- Public count commands carry the reviewed balance/pool/position versions, explicit variance account and gain acquisition value/reason, and request ID. Saving a request has no physical/value/JE effect; approval and all posting effects commit together. The dedicated HTML request page supports authorized review and CSRF-protected approval.
- Public valued transfers require both reviewed balance versions and all applicable source/destination tracking versions. Reversals use versions in the original header branch orientation; adapters reverse that orientation explicitly for the typed kernel. Adapters never look up current versions or source branches to fill omitted inputs.
- Generic requests reach their typed recovery owner before any legacy digest comparison. Authorization precedes source or cost lookup, including exact history recovery. Existing unvalued replay stays unchanged.
- HTML transfers use a signed, actor/source/destination/input-bound 15-minute review confirmation. Current versions are captured during review and preserved through posting, not refreshed inside adapters.
- Runtime grants include the precise count/purchase guard functions invoked by the composed trigger chain. CountRequest has SELECT/INSERT only, CostCount has sealed-only UPDATE; immutable/truncate/native source guards remain active.
- `test_cutover` uses actual CostValueEvent lineage (`lines__pool`, `reservation_event`) and the receiving service's real import. Missing inputs/approvals cannot be replaced by fixture defaults.

Acceptance remains separate from implementing these corrections: retain exact PostgreSQL results in TEST_LOG, current-source/history/SQL-role/concurrency/rollback/HTTP evidence, browser/RTL/mobile review and operational capacity gates. No production, hosted-CI, ZATCA or insurance acceptance is inferred from local runs. The running operational container and its database are not changed by these QA corrections.

2026-11-27 acceptance follow-up: T276 composes purchase/standalone issue/independent count and saved corrections plus mixed-valued branch denial. T278's old-unvalued sale/return epoch-boundary case passed; its purchase case failed fixture preparation, and T279 retained a mistaken privilege expectation. T280 passes the corrected purchase/paid-sale/delivery/second-purchase/return/refund/correction/retirement/new-epoch replay case. These are two distinct passing composed sale/epoch cases across runs, not an uninterrupted green module. No application change or activation is inferred; operational capacity/load assessment remains pending before parent closure.
