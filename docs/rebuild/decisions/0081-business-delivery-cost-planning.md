# ADR0081 — Business-authorized shared delivery cost planning

2026-11-17; R11-M05 sale_delivery_cost_source / business_delivery_cost_plan, after ADR0080/T178. The actual typed source writer remains pending; its business_delivery_cost_plan prerequisite is accepted by T180. This prerequisite shares the exact planner between the financial review and future automatic delivery costing, preserving existing cashier business authority without granting financial visibility.

## Authorization and confidential boundaries

`review_sale_delivery_cost` keeps its current company catalog.read and branch cost.read/ledger.read/invoice.read/invoice.confirm/stock.read/stock.issue/ledger.post intersection. Neither superuser nor business delivery authority grants that financial review or epoch_detail access.

The private `_prepare_sale_delivery_cost` acquires AccessLock in an atomic transaction and resolves the invoice through BOTH currently visible invoice.read and invoice.confirm branches before reading any cost source. It derives branch and active sealed epoch on the server. No caller-supplied branch, cost epoch, price, cost, snapshot/hash or authorization override is accepted. Role/member/branch/company state is evaluated afresh each call. An accountant without invoice.confirm or a cashier whose branch/role is withdrawn cannot read the private plan. The private function returns confidential cost facts ONLY to the owning server service; it is not an HTTP endpoint or a response to a cashier.

`delivery_cost_readiness` is a readonly business-scoped service shell returning only authorized invoice/branch IDs, selected positions/quantities, and false delivery/posting/effect flags. No cost, account, pool, SKU, source version/snapshot/hash or clinical/contact data is returned. Validation failures are normalized to a generic message instead of leaking detailed accounting errors. PermissionDenied remains denied. No HTTP, template, role, grant or session change is added.

## Shared calculation and reconciliation

Extract `_plan` from the accepted ADR0080 financial review, with unchanged current paid/unreversed confirmed invoice checks, current matching active epoch/setup/account/period, exact physical/reservation/tracking/expiry checks and aggregate per-variant issue/prefix line allocation. Financial expected_snapshot matching remains on the financial shell only. Private results are freshly calculated inputs, never a signed permission or a persisted posting receipt.

Extract private `_epoch_detail` from the existing authorized epoch_detail shell so a trusted business service can reconcile the same book internally without pretending the cashier has ledger.read/cost.read. Public epoch_detail still authorizes cost/ledger scope before reading the book; historical reader redaction is retained. Both private helpers require a transaction and document that their owning caller must hold AccessLock and authorize its workflow; that transaction assertion alone is not an authorization mechanism. All supported callers acquire the access fence. Existing stock mutation guards remain unchanged.

## Acceptance and limits

PostgreSQL must prove a real ordinary cashier with no catalog.read/cost.read/ledger.read/ledger.post/stock.read/stock.issue can obtain a private internally computed plan matching the financial calculation, while the business response exposes only the exact allowlisted fields. Live role/branch/company/superuser failures must precede cost lookup, and direct financial review/history remain denied. Missing epoch, unpaid invoice, forged inputs/current account failure, same-variant residual allocation and a SELECT-only business-table role with access-fence lock must fail or succeed appropriately without physical/financial/delivery/audit writes. Retain the financial review, full source-event reconciliation/SQL/runtime/concurrency regressions, ordinary delivery/correction and default fiscal-activation rejection.

Tests reuse real PostgreSQL invoice/payment/reservation/GL fixtures isolating ONLY the closed fiscal activation predicate. No local fixture establishes official fiscal acceptance. A test-only exception injection checks error redaction; it is not evidence of financial posting. No model/migration/dependency/grant changes, actual source writer, immutable initial delivery allocations, stock/value/COGS write, reversal or daily cutover is implemented here. These remain the next required part of sale_delivery_cost_source; parent book/events/M05/R11 remain in_progress. No user-runtime financial/source commands or secrets are used.

Accepted T180:27 distinct PostgreSQL cases in846.621s (6new/21retained), all passed after failed fixture attempt T179. Readonly business planning only; actual source writer remains pending. Runtime verification and container smoke passed, no new schema/grants or user financial/source commands.

Follow-up ADR0082 adds typed delivery/allocation storage with write gates still closed. sale_delivery_cost_source starts implementation but is not accepted; private planning is not yet an actual stock/value/COGS writer.
