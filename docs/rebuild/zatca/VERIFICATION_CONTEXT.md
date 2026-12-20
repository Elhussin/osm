# Public verification context for the diagnostic worker

ADR0047 introduces `sales.verification_context.record_configured_artifact_proof`. The caller supplies only authorized saved record identities and operation/reason; public certificate, curve, policy, schema profile/pin, envelope identifiers and engine path/pin are selected from deployment settings. This is not a private signing-material provider or official certificate registration.

The default is unavailable. A deployment operator must provide a reviewed local read-only manifest and its raw SHA256 through OSM_REBUILD_VERIFICATION_MANIFEST / OSM_REBUILD_VERIFICATION_MANIFEST_SHA256 to a trusted worker process. No manifest, certificate, key, settings values or new Compose mounts have been created automatically. There is no UI or public endpoint for changing these settings.

Manifest root has exactly `version` (integer1) and `entries` (list1–100). Every entry has exactly these fields:

| Fields | Meaning |
|---|---|
| company_id, egs_preparation_id, scope | Canonical UUIDs of the tenant/company and saved unit; scope must be test |
| certificate_base64, certificate_sha256, curve | Public DER leaf only; canonical Base64, SHA256 and explicit supported EC curve |
| policy_identifier, policy_sha256 | Explicit expected HTTPS policy identifier and SHA256; not approval |
| qr_profile | qa-rawhash-raw64-spki-certsig-v1 only |
| schema_root, schema_tree_sha256, schema_profile | Absolute local pinned public schema cache; no automatic SDK replacement |
| signature_information_id, business_signature_id | Expected bounded printable envelope identifiers |
| executable, engine_sha256 | Absolute local engine path and expected binary SHA256 |

JSON keys/target pairs must not repeat; unknown/private-key fields or production entries cause rejection. Reads are bounded and errors suppress raw values. Certificate preflight proves local leaf/curve/time/usage only. Engine bytes are checked at selection and returned engine fingerprint is required to agree before saving proof. Existing schema engine validates the schema snapshot independently. No networking or secret-provider call occurs during selection.

Filesystem ownership/ACL/read-only mounts and environment pin integrity are deployment responsibilities. Direct manifest/engine symlinks are rejected, but this is not filesystem attestation or protection against a privileged process replacing the executable. Paths must make sense in the actual worker environment (container paths differ from Windows host paths). Keep public schema caches outside the image, pinned and read-only. No real environment has been configured by the tests.

Selection authorizes before reading files and again after reading. The evidence service reauthorizes and uses the SQL current-claim fence before persisting. Configuration is a per-call snapshot, not an online revocation service; renew the claim when rotating/deploying to fence older workers. The manifest pin participates in idempotency; reusing an old operation key with a changed pin is refused. Low-level trusted-worker compatibility remains internal.

Tests use temporary synthetic public certificates/manifests and a non-executable byte fixture for engine-pin checks, then PostgreSQL storage-boundary verifier stubs. They do not claim actual process execution or official/provider verification from those fixtures. T100 separately records genuine signed exact-byte engine evidence. Next: a protected private-signing-material interface and worker lifecycle, keeping claim checks and disabled issuance until all official gates are met.
