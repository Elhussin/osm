# ADR0094 — Transfer accounting attribution (draft)

2026-11-19; R11-M05 transfer_accounting_contract in_progress. Depends on accepted transfer_cost_review ADR0093/T229/T230. Business reporting preference requested; neither alternative is selected or authorized for posting. No acceptance evidence yet.

## Verified repository constraints

- finance/models.py: JournalEntry.branch is required; JournalLine has no branch dimension. Existing source links and positive balanced totals do not support a typed two-branch transfer source.
- finance/reports.py: trial_balance and account_ledger select entries by current ledger.read branch scope. A single entry belongs wholly to its header branch in both reports. Assigning one transfer journal to the origin or destination cannot represent both branch stock changes in those reports.
- inventory/cost_setup.py: current configured roles are inventory_asset, supplier_payable, cogs, opening_offset, rounding, input_vat. No explicit interbranch account exists. Never reuse another role, auto-create a ledger account, or alter sealed opening setup to invent one.
- ADR0093 review knows both branch asset maps, current open periods and exact transferred source value, and deliberately emits no journal proposal. Current public/native transfer fences remain closed.

## Concrete decision presented to the user

A. Independently balanced branch books (recommended architecture for current branch-filtered reports): keep each JournalEntry single-branch and create a pair linked to one future typed transfer group, committed atomically. For a saved transfer cost of8.52, origin: debit explicitly configured interbranch clearing8.52, credit origin inventory8.52; destination: debit destination inventory8.52, credit the same configured clearing8.52. Same inventory account in both branches does not suppress either branch entry. At company scope, inventory change nets to zero for same maps and clearing nets to zero; different inventory maps reclassify exactly8.52 between those maps without cost gain/loss. Exact clearing-account classification and allowed roles require explicit validated configuration; none is selected in this draft.

B. Company-only accounting attribution: requires an explicit reporting/source model for company-level entries and branch authorization; current required header branch cannot silently mean company scope. Branch inventory value reports remain distinct from ledger trial balance. Do not implement by assigning an arbitrary branch, bypassing ledger.read, or making branch nullable without a reviewed schema/report/access contract.

Neither option changes moving-average cost, permits intercompany transfers, recognizes sales/COGS/tax from the transfer, or claims regulatory treatment. Those remain separate business workflows. This is a software attribution decision, not official accounting/tax certification.

## Required acceptance after a decision

Record the selected option and exact debit/credit, same/different inventory map, zero-value, period, reversal and configuration rules. The implementation must include meaningful tests for the selected policy and explicit failure paths. A pure calculation or this document alone cannot prove PostgreSQL posting or tenancy.

For option A, later storage/configuration must provide independently revisioned company/branch-scoped transfer-account mapping without rewriting CostSetupRevision or opening history, a typed immutable group linking both physical/value sources and both nonzero JEs, saved account/period/value snapshots and source-once correction. Configure access and cross-branch review separately from a stock clerk's business transfer permission; no broad financial grants or exposed cost. Both periods/accounts/maps must be valid at write time, with deterministic locks and no network calls under locks. Zero-value transfer has two linked physical/value effects but no fabricated zero JE. The full writer must prove exact paired completion natively, rollback if either side fails, idempotency/concurrency, account/history protection, constrained runtime and same-source inverse eligibility. Correct both sides using saved value/account sources in a valid correction period, never current averages. Public cutover remains a later composed acceptance.

For option B, first specify company entry ownership, access filtering, source linkage, report aggregation and migration compatibility, then prove those behaviors on PostgreSQL before a transfer writer. Do not implement both architectures speculatively.

## Current session boundary

No application/model/migration/grant/UI/operational data changes. transfer_accounting_contract remains in_progress pending the user's reporting preference and subsequent tested contract; parent events/book/M05/R11 remains open. Existing accepted readonly review is unchanged. Next action is resolve the displayed preference, finalize this decision and implement/test only the selected contract before full atomic transfer posting.
