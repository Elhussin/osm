# QR transport boundary

2026-11-13 — ADR0043/T095. `sales.qr_tlv.decode_tlv` reads strict canonical Base64 TLV; `bind_qr_transport` binds the single root embedded payload to an explicitly supplied trusted expected byte mapping and the exact raw XML SHA256. No encoding/generation of production QR or barcode image is added.

Source: [ZS03 v1.2 section4.1 pp25–26](https://zatca.gov.sa/ar/E-Invoicing/SystemsDevelopers/Documents/20230519_ZATCA_Electronic_Invoice_Security_Features_Implementation_Standards_vF.pdf), pinned PDF9049935ee34f9d491c592151506984944d036b5f946f77b443321bf580e704d4. Live fetch502; pinned local text reviewed. Source states hash6 is32bytes; existing SDK signature/SignedInfo differences and representation compatibility require explicit follow-up rather than guesses. This transport helper deliberately treats6–9 as opaque expected bytes; a match cannot resolve representation or mathematical validity.

The supported application profile requires fields1–8 standard or1–9 simplified, exactly in order, nonempty, one-byte lengths and total Base64<=700 characters. Text1–5 uses strict UTF8 without C0/C1 controls. No whitespace Base64 normalization, Unicode normalization, omitted fields, unknown fields or payload fallback. Expected identifiers/types/bytes are validated independently before comparison. Output contains hashes, kind, field count and narrow matching state only. All QR approval/trust/issuance flags remain false, even when expected bytes match.

Tests use generated synthetic financial invoices and explicit artificial opaque cryptographic fields; those fields are not signatures or certificates. Tests must not be described as verifying a valid stamped invoice. No HTTP or new permission boundary exists. A future authorized service must derive expected values independently from immutable context/proofs and recheck live claim before persisting evidence. No finance/stock writes, no schema migration or key storage.

Reproduce: `pwsh -NoProfile -File rebuild/pdm.ps1 run test -k QrTlvTests --failfast`. Missing/failing test execution is not acceptance. See TEST_LOG for actual result and outstanding cryptographic/source/profile work.
