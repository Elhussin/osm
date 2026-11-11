from dataclasses import asdict
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET
from django.core.management.base import BaseCommand, CommandError
from sales.fiscal_xml import build_invoice_xml, FIRST_PIH, NS
from sales.sdk_validation import validate_xml, SDKUnavailable
from sales.sdk_qa import sign_synthetic_control
from sales.tax_codes import treatment
from sales_tests.fiscal_fixtures import financial_snapshot, fiscal_context, commercial_buyer


class Command(BaseCommand):
    help = "Run synthetic real local SDK controls; does not activate issuance or prove production compliance."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--sdk-root", required=True)
        parser.add_argument("--java", required=True)
        parser.add_argument("--openssl", required=True, help="Only generates a fresh temporary self-signed test certificate.")
        parser.add_argument("--report", help="Write sanitized JSON evidence, never XML, keys, certificates or raw SDK output.")
        parser.add_argument("--legacy-signer-control", action="store_true", help="Explicit QA-only timezone-lexical compatibility specimen for old SDK signer; never canonical output.")

    def handle(self, **options):
        cases, info = [], None
        standard = fiscal_context(kind="standard", buyer=commercial_buyer(), supply_date=date(2026,11,11), payment_means="1")
        def check(label, xml, expected, *, certificate=None):
            nonlocal info
            result, info = validate_xml(xml, sdk_root=options["sdk_root"], java=options["java"], previous_hash=FIRST_PIH, certificate=certificate)
            cases.append(dict(case=label, expected_pass=expected, expectation_met=result.passed == expected,
                sdk_passed=result.passed, xml_sha256=hashlib.sha256(xml).hexdigest(), **asdict(result)))
        try:
            basic = build_invoice_xml(financial_snapshot(), standard)
            check("standard_basic", basic, True)
            check("standard_line_and_document_discount", build_invoice_xml(financial_snapshot(line_discount="11.50", document_discount="10.35"), standard), True)
            check("standard_fractional_unit_pair", build_invoice_xml(financial_snapshot(prices=("99.99",), unit="pair"), standard), True)
            check("standard_fractional_price_base_quantity", build_invoice_xml(financial_snapshot(prices=("99.99",), quantity=3, unit="pair"), standard), True)
            check("standard_positive_rounding", build_invoice_xml(financial_snapshot(prices=("0.04",)), standard), True)
            check("standard_negative_rounding", build_invoice_xml(financial_snapshot(prices=("0.03", "0.03"), basis="catalog_net"), standard), True)
            for category, code in (("Z", "VATEX-SA-35"), ("E", "VATEX-SA-29")):
                tax = treatment(category, code)
                check("standard_category_"+category, build_invoice_xml(financial_snapshot(tax=tax), standard), True)
            unsigned = build_invoice_xml(financial_snapshot(), fiscal_context())
            check("unsigned_simplified_rejected", unsigned, False)
            signed, certificate, cert_hash = sign_synthetic_control(unsigned, sdk_root=options["sdk_root"], java=options["java"], openssl=options["openssl"], legacy_time_control=options["legacy_signer_control"])
            check("signed_simplified_self_signed_legacy_specimen" if options["legacy_signer_control"] else "signed_simplified_self_signed_test", signed, True, certificate=certificate)
            corrupted = ET.fromstring(basic)
            corrupted.find("cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount", NS).text = "99.00"
            check("mismatched_totals_rejected", ET.tostring(corrupted, encoding="utf-8", xml_declaration=True), False)
            check("invalid_schema_rejected", b'<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"/>', False)
            corrupted = ET.fromstring(signed)
            signature = corrupted.find(".//{http://www.w3.org/2000/09/xmldsig#}SignatureValue")
            if signature is None:
                raise SDKUnavailable("SDK signed fixture has no signature; verification blocked.")
            signature.text = "A" * len(signature.text)
            check("corrupted_signature_rejected", ET.tostring(corrupted, encoding="utf-8", xml_declaration=True), False, certificate=certificate)
        except SDKUnavailable as exc:
            output = json.dumps(dict(status="blocked", cases=cases, sdk=info, canonical_simplified_signature_verified=False, can_issue_invoice=False, can_submit_to_zatca=False, production_ready=False), ensure_ascii=False, indent=2)
            if options.get("report"):
                Path(options["report"]).write_text(output+"\n", encoding="utf-8")
            self.stdout.write(output)
            raise CommandError(str(exc)) from None
        report = dict(status="passed" if all(case["expectation_met"] for case in cases) else "failed", checked_at=datetime.now(timezone.utc).isoformat(), sdk=info,
            certificate_origin="locally_generated_temporary_self_signed_synthetic", certificate_sha256=cert_hash,
            cases=cases, legacy_time_compatibility_control=options["legacy_signer_control"], canonical_simplified_signature_verified=not options["legacy_signer_control"], can_issue_invoice=False, can_submit_to_zatca=False, production_ready=False,
            limits=["User-supplied SDK provenance/currentness unverified", "Synthetic data and self-signed test certificate only", "No provider, CSID, onboarding, sandbox, clearance or reporting verified"])
        output = json.dumps(report, ensure_ascii=False, indent=2)
        if options.get("report"):
            Path(options["report"]).write_text(output+"\n", encoding="utf-8")
        self.stdout.write(output)
        if report["status"] != "passed":
            raise CommandError("Generated XML did not meet all SDK control expectations; issuance remains closed.")
