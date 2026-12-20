# ADR0105 — Immutable count request and independent variance approval

Date: 2026-11-25. Corrective scope inside `valued_cutover_acceptance`, R11-M05; does not close the parent milestone. Binding user decision: every count difference changing quantity or value requires another authorized employee, including a quantity difference valued at zero.

## Decision

CountRequest stores the complete intent and reviewed snapshot, company-local in the tenant schema, with the real requesting identity, request UUID and digest. PostgreSQL forbids changing, deleting or truncating this history. There is no client-submitted approver identity. The authenticated actor who publishes StockOperation (and CostCount for valued stock) is the approver. A difference requires that actor to differ from the requester. A matching count can be recorded by the same employee because it changes neither quantity nor value.

For valued stock the request includes explicit acquisition value/reason for gains, a variance account, and balance, pool and tracking versions. Its private snapshot binds the actual setup, accounts, period, product and variant versions as well. Current count/cost/ledger read authorization is checked for both people; no broad role is granted automatically. For physical-only stock, a recorder with catalog/stock read and stock.count can submit without cost/ledger access. Correction requests use count authority; the approving actor also needs stock.reverse. Immutable role templates and owner-only reversal policy remain unchanged.

Approval rechecks live authority and the complete stored intent/snapshot inside the common AccessLock transaction. It calls the existing typed source writer; stock, pool/value event, journal, source seal and audit succeed together. A stale request is rejected rather than silently receiving current versions. Concurrent approval of the same request recovers its exact result; competing requests for the same reviewed versions cannot both post. A correction needs its own independently approved request and the exact post-count versions, even if intervening operations returned the quantity to the same number.

CountRequest is consumed once by StockOperation; a valued operation also has a one-to-one CostCount link to the same request. Native insert guards verify identity, version/intent binding and actual typed source linkage. New physical-only counts cannot bypass this rule. Missing account, gain value, reviewed versions or approval fail closed, with no invented zero/account or adapter lookups. Zero-valued loss/correction has no journal entry and still needs independent approval when quantity changes. Amount conversion uses integer cents, never floating point.

The additive migration keeps old request links null, without manufacturing historic approvals or rewriting source costs. Existing completed sources remain read-only recoverable under current actor authority. Downgrade refuses retained request history. Runtime receives SELECT/INSERT on requests and sealed-only UPDATE on CostCount, plus execution of the exact native count and purchase guards used by the source chain. These controls do not claim protection from the deployment database owner.

## Workflow and acceptance

Dedicated HTML count entry saves a request; its review page shows the immutable count, variance, applicable valuation/account inputs and versions. The recorder shares the internal link with the reviewing employee. No message or email is sent automatically. Approval is a separate CSRF-protected POST. Lists show recent requests; completed requests link to the saved stock operation. Physical-only screens do not expose valuation snapshots.

Required evidence: actual PostgreSQL success/failure/permissions, self-approval and revoked-access denial, changed intent/snapshot, zero-value quantity variance, same-request and competing-request independent connections, early/late fault rollback, SQL immutability/missing request, restricted runtime role, conservative migration and HTTP/CSRF. UI browser/mobile and composed capacity/production deployment remain ADR0104 acceptance gates. A model or test file alone is not acceptance.
