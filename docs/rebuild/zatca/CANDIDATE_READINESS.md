# Saved candidate readiness and recovery

ADR0050 exposes an internal `candidate_readiness_for` service for actor/reservation/current-claim/candidate IDs. It reads saved evidence under the existing worker authorization/current-source/claim fence, without accessing deployment files, keys, SDK or canonical/signing engines. No HTTP endpoint or UI screen is introduced.

| Saved state | Suggested next action |
|---|---|
| No local proof, or proof from an older claim | record_local_evidence |
| Current local proof; SDK absent or historical | run_sdk_diagnostic |
| Current SDK failure | review_sdk_failure |
| Current SDK blocked | restore_sdk_verifier |
| Current local proof and current passed SDK | review_external_gates |

The action does not execute anything. Every row still has blocked readiness and false finalize/advance-chain/issue/submit/production gates. Candidate remains unverified. Historical local evidence may still mathematically describe the same bytes, but cannot authorize a current worker publication. Resumption is still an explicit separately authorized operation; callers must use its new claim, and old-claim reads fail.

Projection fields are limited to candidate/claim IDs, raw candidate SHA256, counts, latest evidence IDs, local state/SDK status/current-claim marker, next action and fixed unverified-gate codes. No XML, raw report, code/stage details, certificate, operation/reason/actor or file/config/secret values. Stored report bindings and false-authority flags are checked before projecting. Current local evidence alone does not prove that a particular signing backend or official provider approved it.

Counts/latest selections share the tenant access fence with writers; memory use is limited to latest records/aggregate counts. The service writes no rows/audit events and never signs/rechecks/runs SDK automatically. Its current-source authorization remains the existing test-generation boundary; it is not a general financial-history reader for abandoned/reversed or profile-obsolete work.

Tests on a dedicated PostgreSQL DB cover states/recovery, no writes/tool calls, same-source candidate isolation and access withdrawal. SDK/bundle stubs in these storage tests are not compliance evidence; T105 retains real signed candidate/engine/math checks. No new deployment configuration is enabled. Next: authorized presentation and final-lifecycle/provider gate work; T069/T091/T094 and R13 remain unresolved.

Update2026-11-14 ADR0051/T110: an authorized GET-only invoice-linked list/readiness/history UI now consumes the projection. Histories paginate10 and contain no raw reports/XML/config; server chooses current claim, and all actions/gates remain disabled. The earlier ADR0050 description concerns the internal service at its original milestone.
