# External encrypted test signer

ADR0048 adds an internal encrypted-file provider and a claim-bound material probe. Neither is an invoice signer or an HSM/key-vault integration. No actual deployment key/password or configuration has been created.

The trusted worker uses two separate deployment settings, OSM_REBUILD_SIGNING_KEY_ROOT and OSM_REBUILD_SIGNING_PASSWORD_ROOT. Roots must be absolute existing directories outside the repository, non-overlapping, with trusted read-only ownership/mounts. Files are selected by the public context using:

```
<key root>/<company UUID hex>/<EGS preparation UUID hex>/<certificate SHA256>.pk8.pem
<password root>/<company UUID hex>/<EGS preparation UUID hex>/<certificate SHA256>.password
```

The key must be encrypted PKCS8 PEM, max20KB; password bytes are read exactly,1–4096bytes without stripping newline. A trailing newline is part of the password. The public verification manifest contains no private-key/password material. The adapter checks certificate/time/curve and key match, symlink/path/file/size bounds and (on POSIX) rejects group/other permission bits. Windows ACLs and host ownership are not attested. Actual worker read permissions must be provisioned externally; the application does not chmod/relax permissions or generate real keys.

Both secrets are accessible in the signing process; separate roots alone do not isolate them from that process or a privileged host. This is an exportable encrypted-file test backend, not non-exportable hardware signing. Python memory is not guaranteed zeroized. Secrets/paths are absent from error/result/audit data. No secret reads or signing occur inside DB transactions.

`probe_signing_material` exposes only saved actor/reservation/claim/candidate identities to a trusted worker. It signs a fixed-domain challenge that binds source and context/current claim, never a supplied digest or invoice. It freshly verifies the signature, then reauthorizes/fences and audits before returning public probe metadata. A recovered or revoked worker receives no successful probe; mathematical signing already done cannot be rolled back. Repeated calls create separate audit events, not financial postings or artifact approvals.

Candidate/source documents remain unchanged/unverified. No new artifact/proof/ICV/PIH/finalization, no HTTP/CLI or issuer trust. Default secret settings remain empty in the runtime image; no mounts enabled. Rotation requires renewing the generation claim. Next: exact canonical SignedInfo composition/signing and candidate verification under this boundary, alongside the still-open T069/T091/T094/QR/provider and R13 gates.

Update2026-11-14 ADR0049/T105: the restricted test worker now composes/signs canonical SignedInfo and stages a locally checked candidate/proof atomically. The fixed-domain probe remains diagnostic. No production/provider/issuer/final-artifact/chain authority was added, and no real deployment context or material enabled.
