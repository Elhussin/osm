# Generation and delivery checkpoints

Checked2026-11-14; ADR0055. Selected requirements only, not full compliance or API review.

| Official reference | Selected finding |
|---|---|
| [Technical Guidelines v2 Nov2022](https://zatca.gov.sa/en/E-Invoicing/Introduction/Guidelines/Documents/E-invoicing-Detailed-Technical-Guideline.pdf), pp48–50 | Generation has one sequence per EGS across kinds; rejected documents remain linked. Standard clearance returns a stamped document; simplified reporting returns confirmation. |
| Same, pp71–72,77–78 | Rejection correction uses a new fiscal identity/counter/hash and current predecessor. Simplified transaction date stays; standard date changes. |
| [Detailed Guidelines v2 May2023](https://www.zatca.gov.sa/en/e-invoicing/introduction/guidelines/documents/e-invoicing_detailed__guideline.pdf), §4.2.2 p18, §6.4 | Simplified generation requires EGS stamp/QR, immediate buyer sharing and reporting within24 hours of generation. Standard sharing follows clearance. |
| [Security Features v1.2 May2023](https://zatca.gov.sa/ar/E-Invoicing/SystemsDevelopers/Documents/20230519_ZATCA_Electronic_Invoice_Security_Features_Implementation_Standards_vF.pdf), §3 p25 | PIH uses the stamp transform and SHA256, distinct from raw XML byte hash. |

Downloaded technical PDF directly from official URL after web-reader timeouts:3986582bytes,81pages, SHA256 `313393cc506191449fab44e2db1a930801676d172f214533e1995ca91e2487ab`. Cover says Nov2022; this is a distinct document from the66-page May2023 guideline, not a newer release. Extracted with bundled pypdf and visually reviewed pages48/78 using Poppler; PDFs/text/images remain in ignored cache. Existing source pins unchanged. SOURCES.json identifies it as ZS08.

## Application decision and remaining proof

ADR0055 infers a generation commit before delivery, with independent buyer-release and provider-response records. CompletionPolicy and OutcomePlan describe obligations; they accept no approval and cannot issue, submit, advance the chain or release a document. A projection of a receipt proves no database membership or authorization.

Unknown delivery means reconcile the existing identity; it does not imply rejection or authorize automatic duplicate submission. The two official guides phrase duplicate submission differently. Current adapter/sandbox correlation and retry behavior must resolve that before activation. The technical guide's303 clearance-disabled case is an explicit exception to verify, not a blanket fallback or authority to treat standard reporting as clearance. Raw HTTP status and generic acceptance/warnings cannot establish a trusted outcome.

Writer remains pending: atomic generation/head/reservation/audit, immutable response/cleared-artifact storage, durable outbox and receipt-aware replay need their own migrations and PostgreSQL proof. Official schema/transform/QR/profile and issuer trust are still unverified in the implementation. T069/T091/T094 and R13 gates stay open; neither this document nor local SDK/policy tests approve a candidate or open SQL storage.
