# Matheel — isolated provider screening

Date: 2026-11-27. User requested evaluating `from matheel_zatca import Matheel, MatheelError` and then authorized continuing the isolated experiment. This is bounded pre-evaluation in R13-M01, not a dependency waiver, provider adoption or fiscal release. Parent R13 remains pending on R12; resume R11-M05 next. ADR0056 and the existing official gates remain binding.

## Result and evidence

T277: four offline probe controls passed, followed by three real keyless HTTPS sandbox requests in a disposable restricted container. [Sanitized report](MATHEEL_SANDBOX_020.json).

| Case | Observed result |
|---|---|
| Invalid document type | HTTP422, code `invalid` |
| Simplified, price115 VAT-inclusive | Provider status `reported`, XML net100/VAT15/payable115 SAR, matching UUID |
| Standard, price100 VAT-exclusive | Provider status `cleared`, same amounts/currency and matching UUID |

Both positive responses contained XML, invoice hash and QR with zero warnings. The probe parsed XML and checked these selected fields; presence of a hash/QR does not prove either is valid. It did not verify XAdES, certificate trust, schema/rule completeness, QR encoding or an independently obtained official receipt. The live client path was not mocked. Offline probe tests are explicitly separate and do not prove remote behavior.

Client pinned to PyPI0.2.0, wheel SHA256 `73823badd8e0c5b8a5d96e73d40ede750cce6912a535b187e1eeae3394dd02cd`, verified before reading/extracting only its reviewed Python source. No dependency added to pyproject/PDM lock. Package source is ignored locally; no vendor credentials, sample keys or raw returned XML/PDF stored. Probe source lives in `rebuild/provider_checks/`; explicit `--live-sandbox` is required, endpoint/environment fixed, no API key, no onboarding or automatic retry, maximum three requests. Requests use newly generated UUIDs and synthetic buyer/item values. Network/unknown outcomes stop the run; repeated invocation creates new test documents and is not a retry-recovery test.

## Suitability decision

Candidate for a later adapter evaluation. It is a hosted intermediary generating/signing/filing its own XML from invoice data, not a local payment simulator or an independent validator for this application's canonical XML. The shared sandbox does not establish the company's own EGS, certificate or production readiness. Existing SDK3.0.8/canonical-signing/profile gaps remain open.

Do not copy the vendor's database-row-lock-across-network example into this ERP. A future adapter must use persisted intent/outbox, one serialized device delivery workflow, stable document identity, current-claim fences, short local transactions, durable artifact/result capture and explicit unknown-outcome recovery. Do not let remote recalculation silently alter frozen ERP prices, VAT, discounts or rounding. A timeout cannot justify assigning a new UUID or resubmitting a different document. Selecting this vendor's generation model would require a separate reviewed decision about artifact authority, device chain, keys, evidence and portability.

Before adoption: purchase/sale discounts and rounding parity (including negative rounding), mixed/exempt/zero VAT, notes/refunds, PDF and QR/signature verification, actual own-device chain/renewal, duplicate/timeout/unknown-outcome recovery, tenant/branch routing, provider failure/rate limits, authority/archive integration and commercial/data-handling review. No adoption decision or additional provider implementation is included in T277.

## Sources reviewed

- [PyPI0.2.0](https://pypi.org/project/matheel-zatca/0.2.0/) and its pinned wheel source; Python client, MIT license, API/error/retry surface.
- [Publisher documentation](https://matheel.app/en/docs), [API reference](https://matheel.app/llms.txt), [source repository](https://github.com/matheel-app/matheel-python). Vendor describes the shared sandbox as reaching the developer portal; this was not independently observed upstream.
- The API reference retrieved on2026-11-27 says the last response is retained encrypted for up to7 days; earlier wording reviewed in chat said nothing was stored. Treat vendor retention/contract claims as versioned statements requiring confirmation before adoption, not guarantees established by this probe.

No official approval, company-specific acceptance, production throughput or provider availability guarantee follows from these three requests. Exact commands, runtime and mandatory final checks are retained in TEST_LOG.md/T277.
