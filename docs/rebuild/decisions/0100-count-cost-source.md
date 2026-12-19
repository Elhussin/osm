# ADR0100 — Atomic physical-count valuation and cost source

2026-11-23; count_cost_source implementation under R11-M05 and existing ADR0075 obligations. This provides the private typed cost source and native atomic writer for inventory count adjustments and their saved-cost reversals.

### Accounting Policy & Gain/Loss Contract
1. **Separation from COGS and Opening:** Count variances (differences between book quantity and counted physical quantity) represent physical inventory discrepancy, not cost of sales or initial capitalization. No account is inferred from `cogs`, `opening_offset`, `clearing`, or `base_price`.
2. **Explicit Account Validation:**
   - **Loss (Deficit / عجز الجرد):** Requires an active expense/loss account (`kind='expense'`, `normal_side='debit'`), non-group, depth < 8 in company hierarchy. Line 1: Debit Loss Account for exact calculated cost; Line 2: Credit `inventory_asset` for exact calculated cost.
   - **Gain (Surplus / زيادة الجرد):** Requires an active income/gain account (`kind='revenue'`, `normal_side='credit'`), non-group, depth < 8. Line 1: Debit `inventory_asset` for explicit acquisition total; Line 2: Credit Gain Account for explicit acquisition total.
   - **Explained Zero Gain:** If found units have approved zero acquisition value (`gain_value = 0.00`), no JournalEntry is created (zero monetary transfer; `JournalEntry` requires `total_debit > 0`), but `StockOperation` and `CostValueEvent` record the quantity change.
   - **Unchanged (مطابق):** `delta = 0`, no stock movement, no value delta, no journal entry. `CostCount` records the verified physical audit snapshot and binds `StockOperation` without altering the cost pool or general ledger.
3. **Atomic Execution & Source-Once Idempotency:**
   - All state modifications (`StockOperation`, `StockBalance`, `StockPosition` if tracked, `CostValueEvent`, `CostValueLine`, `CostPool`, `JournalEntry` if non-zero, `JournalOperation`) execute in a single database transaction (`transaction.atomic`).
   - Every posting is uniquely identified by `operation_key`. Replay with identical payload digest returns the previously posted result idempotently. Replay with conflicting payload fails closed.
4. **Saved-Value Correction & Version Safety:**
   - Reversal consumes the exact saved cost from the original `CostCount` and `CostValueEvent`, never recomputing at current moving average.
   - Reversal requires the original `StockOperation` to be unreversed and checks that the balance version has not experienced intervening movements.
   - History is permanently protected against direct SQL edits, deletions, or unvalued retrofits.

### Acceptance Criteria
- Full PostgreSQL verification in portable QA container.
- Concurrency, idempotency, atomicity, and rollback proofs.
- Restricted SQL runtime role cannot directly insert or modify count source tables.
- Migration safe round-trip preserving history.


2026-11-25 correction: T256/T257 retain their private writer scope and do not establish the user's independent approval requirement. ADR0105 supersedes the incomplete approval contract: immutable CountRequest, a different authorized actor for each quantity/value variance (also zero-value quantity changes and correction), strict saved post-count versions and current-period correction, atomic source/stock/pool/JE/audit completion and native request binding. The restricted runtime can INSERT only a fully backed source completed through these guards; this is not permission for an unbacked SQL insert or broad source UPDATE. Old records retain null approval links without manufactured backfill. Public cutover remains subject to ADR0104 and exact corrective verification evidence.
