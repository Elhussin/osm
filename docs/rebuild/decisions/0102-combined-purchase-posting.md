# ADR0102 — Atomic combined supplier invoice, goods receipt and payable posting

## Status
Accepted (2026-11-23)

## Context
Following ADR0065, ADR0073, ADR0074, and ADR0075 (step 4), procurement in this rebuild is unified: goods receipt and supplier commercial invoice are posted together in a single atomic transaction. No standalone goods receipt awaiting an invoice, GRNI account, purchase order, or asynchronous inventory/payable posting is introduced.

ADR0073 and ADR0074 established revisioned purchase drafts, commercial line calculations, unit-cost micro-SAR precision, and non-posting valuation preview. ADR0101 completed the unified stock and sales adapters. The current milestone (`combined_purchase_posting`) implements the atomic writer that converts an approved `PurchaseDraft` into:
1. An immutable commercial `PurchaseInvoice` and lines.
2. Physical stock receipt with tracking (`StockMovement`, `StockPosition`, `StockLot`).
3. Operating inventory valuation (`CostValueEvent`, `CostValueLine`, `CostPool` update via moving average).
4. Balanced double-entry financial posting (`JournalEntry`, `JournalLine`, `JournalOperation`).

## Decisions

### 1. Document Architecture & Normalization
* A posted purchase is recorded as an immutable `PurchaseInvoice` linked to its origin `PurchaseDraft` and `PurchaseRevision`.
* Supplier invoice reference is normalized using `NFKC`, uppercase, and collapsed whitespace.
* A strict database constraint enforces `(supplier_id, normalized_reference)` uniqueness across all non-reversal purchase records in the tenant, preventing duplicate supplier invoice entries anywhere in the company.

### 2. Tax Basis Resolution
* All lines in the purchase must have a resolved `vat_basis` (`'cost'` or `'recoverable'`). Any line with `'pending'` tax treatment blocks posting with `ValidationError`.
* When `'cost'` is selected, line tax is capitalized into the variant acquisition cost.
* When `'recoverable'` is selected, line tax is attributed to recoverable input VAT, and the `input_vat` account must be actively configured in the branch `CostSetupRevision`.

### 3. Financial Journal Attribution
* Every non-zero purchase posts a balanced double-entry `JournalEntry`:
  * **Debit**: `inventory_asset` for the total acquisition cost (`totals['acquisition']`).
  * **Debit**: `input_vat` for the total recoverable VAT (`totals['recoverable_vat']`), if greater than zero.
  * **Credit**: `supplier_payable` for the total invoice amount (`totals['payable']`).
* The journal entry is mathematically balanced to the exact halalah: Total Debit = Total Credit = Total Payable.
* For explicit zero-total purchases (e.g., approved promotional free samples), no financial journal entry is posted, while physical stock and pool quantity are admitted with zero value delta.

### 4. Valuation Pool Integration
* Physical stock increases `StockBalance.on_hand` and increments `StockBalance.version`.
* The branch must have an active sealed `CostEpoch`.
* Each variant's `CostPool` is updated using the established moving weighted-average kernel (`costing.receive`):
  * `quantity_after = pool.quantity + received_quantity`
  * `value_after = pool.value + acquisition_cost`
  * `pool.version += 1`, `pool.balance_version = balance.version`
* If a variant has no active `CostPool` in the epoch (initial admission of a newly purchased item), a new `CostPool` is seeded with the received quantity and acquisition cost.
* `CostValueEvent` and `CostValueLine` records are created and sealed, tracking the purchase event and version transitions.

### 5. Exact Saved-Cost Reversal
* An auditable reversal service (`reverse_combined_purchase`) reverses a posted purchase using exact saved acquisition costs:
  * Reduces `StockBalance.on_hand` by the exact received quantity (verifying physical availability; fails closed if on-hand is insufficient).
  * Reduces `CostPool.quantity` and `CostPool.value` by the exact saved quantities and acquisition values from the original purchase.
  * Creates an exact reversing `JournalEntry` swapping debit and credit accounts.
  * Creates a reversing `PurchaseInvoice` record referencing `reverses=original`.
  * Protects against double reversals.

## Consequences & Boundaries
* Supplier settlements and payments remain separate (Q17 remains deferred to R11-M06).
* Older unvalued receipts remain fenced and cannot be combined with valued purchase invoices.
* Public generic routes stay fenced until final cutover acceptance (milestone 6).
