# Canonical invoice hash — ADR0033

2026-11-12 — ADR0036/T087 stages exact candidate XML bytes only after matching the stored canonical result. Invalid excluded QR/Signature content deliberately remains unverified: matching invoice_hash is not cryptographic/schema approval. Actual engine rejects changed UUID, ICV, PIH and payable amount. Candidate staging does not finalize or advance the chain.

2026-11-12 update — ADR0035/T086 persists the internally computed result for the exact stored unsigned test input, with engine metadata and a current-claim SQL fence. Engine runs outside atomic; permissions/source/claim are checked again before insert. SQL enforces source binding, encoding consistency and metadata bounds, not canonicalization itself. Actual Docker-engine storage integration tested; no signed/final artifact or chain advancement.

2026-11-12, T084. ZS03 security standard §2.3.3 pp20–21 and §3 p25 specify the transform/exclusions and C14N1.1 URI. See SOURCES.json for primary references.

`source_sha256` binds original UTF8 XML bytes; `invoice_hash` is Base64 of raw SHA256 digest of canonical bytes, not Base64 of hexadecimal text. Exclude ext:UBLExtensions, cac:Signature and cac:AdditionalDocumentReference with direct cbc:ID string-value exactly QR, using namespace URI identity. Preserve whitespace, prefixes and namespace declarations. Remove comments explicitly because xmllint --c14n11 retains them. No noblanks/format, XML2 canonicalizer substitute, timestamp or amount changes.

Bounded defusedxml0.7.1 rejects DTD/entities/external references, malformed XML, unsupported encoding/version and excessive structure before subprocess. XML1.0/UTF8/UBL Invoice only. Process execution is forbidden inside atomic; timeout and missing/failed engine fail closed. CLI accepts operator-supplied bytes, reads no tenant records and exposes no HTTP permission bypass. No database/session isolation claim from pure tests.

Actual Linux libxml2-utils2.9.14+dfsg-1.3~deb12u6 engine, runtime version20914; executable SHA256 and per-case hashes retained in HASH_CONTROLS.json. Docker build manifest c30ec082f4eb3a9e98d636f0d0c57ffc4a5196bfe92d4fac720c60aa696df09d. Executable hash alone does not attest linked libraries.

Eight original expected-canonical vectors passed actual engine: attributes/empty elements, Arabic/CDATA/line ends, comments/PI, namespace aliases/exclusion whitespace, PIH and nonexact QR ID retention, QR XPath string-value, wrong namespace retention, xml attributes. Eight separate generated invoice comparisons matched local SDK3.0.8: simplified, standard, discounts, fractional quantities, positive/negative rounding, zero and exempt tax. Same original bytes sent to both engines; SDK uses independent temporary configuration with blank key/certificate paths, no sample credentials or provider calls. These hash comparisons do not validate XML schema or signing, and do not resolve T069 negative-rounding schema/canonical UTC signing gaps.

Reproduce engine controls:
`docker compose --env-file rebuild/.env -f rebuild/compose.yaml exec -T web pdm run python manage.py canonical_invoice_hash --controls`

For supplied XML, use --stdin with byte-preserving input. Windows without a real engine remains blocked, not skipped/passed. Report contains digests and metadata, no raw XML. No ICV/PIH allocation, final-artifact persistence, signing, QR cryptography or production issuance authority. Next stage must persist exact artifact and fence the current claim in the same atomic chain-advance transaction.
