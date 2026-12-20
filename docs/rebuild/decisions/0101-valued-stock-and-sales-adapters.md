# ADR0101 — Valued stock and sales adapters & multi-source reconciliation

2026-11-23; valued_stock_and_sales_adapters implementation under R11-M05 and existing ADR0075 obligations.

### Context & Milestone Boundary
Under ADR0075, R11-M05 is phased into six milestones:
1. `operating_cost_contract` (ADR0075 / T165 — pure arithmetic contract)
2. `operating_value_book` (ADR0076–ADR0100 / T170, T196, T256 — private typed value kernels for seed, empty coverage, delivery, return, issue, receipt boundary, transfer, and count)
3. **`valued_stock_and_sales_adapters`** (Current milestone — unified valued adapters, multi-source lifecycle reconciliation, cross-branch and tracking conservation, source-once limits, old-unvalued compatibility, and confirmation that database trigger fences remain active; **no freeze release yet**)
4. `combined_purchase_posting` (atomic supplier invoice, goods receipt, payable, and stock valuation)
5. `purchase_posting_workspace` (dedicated confirmation, reconciliation, and CSRF/live-ACL UI)
6. `valued_cutover_acceptance` (full source matrix composed cutover, operational readiness labels, and source-aware replacement of fences)

### Scope of valued_stock_and_sales_adapters
The purpose of this milestone is to unify all private valued kernels into an explicit adapter layer (`inventory.valued_adapters`), and prove that all stock and sales valuation sources interact correctly, conserve value and physical units to the exact halalah, and maintain total ledger reconciliation when combined.

1. **Unified Valued Adapters Interface (`inventory.valued_adapters`):**
   - `is_branch_valued(branch_id)`: Checks whether `CostEpoch.objects.filter(opening__branch_id=branch_id, opening__correction__isnull=True, sealed=True).exists()`.
   - `deliver_valued_sale(actor_id, **kwargs)`: Delegates to `_deliver_valued_sale`.
   - `reverse_valued_delivery(actor_id, **kwargs)`: Delegates to `_reverse_valued_delivery`.
   - `post_valued_return(actor_id, **kwargs)`: Delegates to `_post_valued_return`.
   - `reverse_valued_return(actor_id, **kwargs)`: Delegates to `_reverse_valued_return`.
   - `reserve_valued_stock(actor_id, **kwargs)`: Delegates to `_reserve_valued_stock`.
   - `release_valued_stock(actor_id, **kwargs)`: Delegates to `_release_valued_stock`.
   - `cancel_valued_stock(actor_id, **kwargs)`: Delegates to `_cancel_valued_stock`.
   - `issue_valued_stock(actor_id, **kwargs)`: Delegates to `_post_valued_issue`.
   - `reverse_valued_issue(actor_id, **kwargs)`: Delegates to `_reverse_valued_issue`.
   - `transfer_valued_stock(actor_id, **kwargs)`: Delegates to `post_transfer_cost`.
   - `reverse_valued_transfer(actor_id, **kwargs)`: Delegates to `reverse_transfer_cost`.
   - `count_valued_stock(actor_id, **kwargs)`: Delegates to `post_count_cost`.
   - `reverse_valued_count(actor_id, **kwargs)`: Delegates to `reverse_count_cost`.

2. **Full Lifecycle Multi-Source Reconciliation:**
   - In a single active `CostEpoch`, execute a sequence containing ALL valued sources on the same balance/pool:
     Opening seed -> Hold reservation -> Delivery (COGS + Asset) -> Return (Cost restored from delivery allocation) -> Standalone issue -> Paired branch transfer -> Physical count loss -> Physical count gain -> Count unchanged -> Exact saved-cost corrections.
   - At every transition, `epoch_detail` must verify:
     - `source_match = True`
     - `pool_match = True`
     - `ledger_match = True`
   - Exact halalah value conservation and version tracking (`version`, `balance_version`, `pool_version`).

3. **Tracking & Position Conservation:**
   - Position-tracked variants (lots, serials, expiries) moving through the adapters maintain synchronization between `StockPosition`, `StockBalance`, and `CostPool`.

4. **Old-Unvalued History Compatibility:**
   - Historical unvalued deliveries and returns retain their uncosted history.
   - Old unvalued movements cannot be retrovalued using current average costs or adopted into active epochs.

5. **Trigger Fences Remain Strictly Active ("no freeze release yet"):**
   - The PostgreSQL trigger fence `inventory_fence_opening_stock` continues to block unadapted generic routes (`post_operation(kind='transfer')`, `change_reservation(kind='issue')`, `post_sale_return(coverage=None)`) from performing stock movements without value lines on valued branches.
   - The public cutover lifting or adapting these fences is reserved for milestone 6 (`valued_cutover_acceptance`).

6. **Restricted Runtime & Concurrency:**
   - Constrained SQL runtime role cannot directly modify value or source tables.
   - Concurrent operations across branches respect `AccessLock` and balance version increments.
