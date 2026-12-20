# R11-M05 — bounded operational capacity characterization

2026-11-27, ADR0075/0104, evidence T282. This completes one diagnostic slice, not production capacity acceptance or public deployment. Parent valued_cutover_acceptance/M05/R11 remains in_progress.

## Executed sample

Two actual PostgreSQL cases passed in95.321s: a new concurrent public valued-stock workload and the retained operations-list query budget. [Machine-readable sample](CAPACITY_SAMPLE_2026-11-27.json).

Starting from an actual combined purchase, stock/cost22 units/SAR250, each cycle calls public reserve -> issue -> saved-cost correction, replaying every request with the same key. Ten cycles across independent connections execute60 service calls, resulting in exactly30 reservation/value events,20 physical movements and20 balanced financial entries, not duplicates. Original quantities/value/reserved balance are restored after each phase and source_match/pool_match/ledger_match remain true. Distinct PostgreSQL backend PIDs are asserted for concurrent workers; no mocked accounting or locks.

| Sample | Connections | Cycles | Phase seconds | Cycles/second | Mean cycle including replays | AccessLock query p95 |
|---|---:|---:|---:|---:|---:|---:|
| Sequential baseline | 1 | 2 | 1.039 | 1.925 | 515.336ms | 0.363ms |
| Same-company concurrent | 4 | 8 | 4.599 | 1.739 | 2258.959ms | 503.625ms |

Increasing concurrency did not improve throughput in this sample. The deliberately shared company AccessLock serialized requests; a separate held-transaction test observed `pg_stat_activity.wait_event_type=Lock`, proved the writer stayed pending, then released it and cancelled the resulting hold normally. That deliberate delay is excluded from phase timing. The measured AccessLock SQL duration includes roundtrip and waiting, not isolated server wait duration. Do not remove the authorization fence based on these numbers.

Epoch book samples at2/8/32/34 events used40/46/46/46 SQL queries. Measured book calls including physical assertion queries took44.566/47.955/58.168/55.867ms. Small-history query count stabilized here; this does not establish bounded runtime at large history. The retained list test used21 actual records and a20-row page, with its existing budget strictly under100 queries unchanged.

Environment: Docker Desktop reports16 CPUs/~8.15GB available to the shared engine; existing PostgreSQL16.16 container has512MB shm and no explicit CPU/memory limit. Other existing containers remained running; no operational app/DB was changed. One disposable synthetic test database, one suite at a time, migration-owner role with native constraints enabled, cached PDM source image. No browser/network/provider calls or dependency install. Not a restricted-runtime-role, cross-tenant/branch throughput, sustained-load, resource-exhaustion, crash/restart or recovery benchmark. Tiny samples and increasing history prevent a fair hardware scaling/SLO claim; p95 of two cycles is simply their maximum.

T281 lost its tool handle/final output; it is blocked/incomplete, not a passing run or timing sample. T282 used a detached retained QA container, collected Docker logs directly and confirmed exited/exit0. Logs and stopped QA container remain local. No claim about the cause of the interrupted capture.

## Explicit cutover limits discovered in review

These are static current-code/native-contract findings, not a test that posted2000 events:

- `inventory/cost_book.py::_epoch_detail` bounds reads to501 pools/2001 events/80001 lines and treats more than500/2000/80000 respectively as an unsuccessful source match. History is reconciled as a whole despite paginated display.
- `delivery_cost.py` and `count_cost.py` require successful full-book source/pool/ledger reconciliation before preparing work. These history bounds therefore affect workflows, not merely presentation.
- PostgreSQL guards independently enforce capacity and reserve space for inverse sources, retirement and future empty coverage. For example inventory0028's `inventory_transfer_capacity` expression includes `n+501-p+pending+inverse+2*held>2000`. The usable forward-operation limit can be lower than2000;2000 events is not2000 sales. Do not bypass the guard or spend correction headroom.
- Opening review/native opening guards also limit500 lines and2000 tracked positions. Empty-pool admission has its own500-pool guard. Large lens matrices/long-lived branches need an explicit supported scale/lifecycle contract before acceptance; this small sample does not resolve it.

## Next bounded work

Review the existing capacity and epoch lifecycle contract against realistic branch/variant/history requirements; select a source-preserving approach for growth, verification and archive access before changing code. Assess controlled epoch continuation/rollover and bounded incremental verification with explicit native invariants, inverse capacity, immutable saved costs and old-source routing. No silent limit increases, skipped source reconciliation, periodic deletion, rewritten history or removal of AccessLock. Implement only after the chosen contract and acceptance boundaries are recorded, then test PostgreSQL boundaries/concurrency/rollback and targeted load again.

This is a specific remaining R11 cutover gate, not provider work or an expansion into unrelated modules. Production load/recovery/monitoring and hosted evidence remain separately open under R14. No M05 closure, database migration, runtime activation or production sizing decision follows from T282.


Follow-up ADR0106/T284: user confirmed8 branches,4000–10000 shared products/12000–50000 derived variants and40–70 invoices per branch daily (320–560/company). Accepted direction preserves epoch/pool identity with linked native-verified history segments and separate atomic large-opening/admission manifests. Decision/acceptance only; no storage, guard or capacity change. See CAPACITY_TARGETS.json and ADR0106 C01–C13.
