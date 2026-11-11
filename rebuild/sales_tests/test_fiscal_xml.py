from copy import deepcopy
from dataclasses import replace
from datetime import datetime, date, timezone, timedelta
from decimal import Decimal, localcontext
from xml.etree import ElementTree as ET
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase
from sales.fiscal_xml import build_invoice_xml, FiscalContext, NS, FIRST_PIH, snapshot_digest, xml_price, document_data
from sales.sdk_validation import parse_sdk_output
from .fiscal_fixtures import financial_snapshot, fiscal_context, commercial_buyer


class FiscalXmlTests(SimpleTestCase):
    def parsed(self, snapshot=None, context=None):
        return ET.fromstring(build_invoice_xml(snapshot or financial_snapshot(), context or fiscal_context()))

    def standard(self, **changes):
        return fiscal_context(kind="standard", buyer=commercial_buyer(), supply_date=date(2026, 11, 11), payment_means="1", **changes)

    def test_explicit_types_buyer_and_no_invented_identity_or_payment(self):
        consumer = self.parsed()
        self.assertEqual(consumer.find("cbc:InvoiceTypeCode", NS).attrib["name"], "0200000")
        self.assertEqual(list(consumer.find("cac:AccountingCustomerParty/cac:Party", NS)), [])
        self.assertIsNone(consumer.find("cac:PaymentMeans", NS))
        standard = self.parsed(context=self.standard())
        self.assertEqual(standard.find("cbc:InvoiceTypeCode", NS).attrib["name"], "0100000")
        self.assertEqual(standard.findtext("cac:AccountingCustomerParty/cac:Party/cac:PartyTaxScheme/cbc:CompanyID", namespaces=NS), commercial_buyer()["vat_number"])
        for context in (replace(self.standard(), buyer=None), replace(self.standard(), payment_means=None), replace(self.standard(), supply_date=None), fiscal_context(buyer=commercial_buyer())):
            with self.subTest(context=context.kind), self.assertRaises(ValidationError):
                self.parsed(context=context)

    def test_amounts_allowances_and_no_mutation(self):
        snapshot = financial_snapshot(line_discount="11.50", document_discount="10.35")
        before = deepcopy(snapshot)
        root = self.parsed(snapshot, self.standard())
        self.assertEqual(root.findtext("cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount", namespaces=NS), "81.00")
        self.assertEqual(root.findtext("cac:LegalMonetaryTotal/cbc:PayableAmount", namespaces=NS), "93.15")
        self.assertEqual(root.findtext("cac:AllowanceCharge/cbc:Amount", namespaces=NS), "9.00")
        self.assertEqual(root.findtext("cac:InvoiceLine/cac:AllowanceCharge/cbc:Amount", namespaces=NS), "10.00")
        self.assertIsNone(root.find("cac:AllowanceCharge/cbc:MultiplierFactorNumeric", NS))
        self.assertEqual(snapshot, before)

    def test_price_base_quantity_preserves_formula_and_unit(self):
        snapshot = financial_snapshot(prices=("99.99",), unit="pair")
        row = snapshot["quote"]["rows"][0]
        price, base = xml_price(row)
        self.assertEqual((price, base), ("86.95", 1))
        self.assertEqual(row["net_unit_price"], "86.947826086957")
        root = self.parsed(snapshot)
        self.assertEqual(root.find("cac:InvoiceLine/cbc:InvoicedQuantity", NS).attrib["unitCode"], "PR")
        self.assertEqual(root.findtext("cac:InvoiceLine/cbc:InvoicedQuantity", namespaces=NS), "1")
        self.assertEqual(Decimal(price)/base, Decimal(row["line_net"])+Decimal(row["line_allowance_net"]))
        snapshot = financial_snapshot(prices=("99.99",), quantity=3, unit="pair")
        row = snapshot["quote"]["rows"][0]
        self.assertEqual(xml_price(row), ("260.84", 3))

    def test_rounding_plus_minus_and_tax_categories(self):
        plus = self.parsed(financial_snapshot(prices=("0.04",)))
        minus = self.parsed(financial_snapshot(prices=("0.03", "0.03"), basis="catalog_net"))
        self.assertEqual(plus.findtext("cac:LegalMonetaryTotal/cbc:PayableRoundingAmount", namespaces=NS), "0.01")
        self.assertEqual(minus.findtext("cac:LegalMonetaryTotal/cbc:PayableRoundingAmount", namespaces=NS), "-0.01")
        from sales.tax_codes import treatment
        for tax in (treatment("Z", "VATEX-SA-35"), treatment("E", "VATEX-SA-29")):
            root = self.parsed(financial_snapshot(tax=tax))
            category = root.find("cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory", NS)
            self.assertEqual(category.findtext("cbc:TaxExemptionReasonCode", namespaces=NS), tax["reason_code"])
        with self.assertRaises(ValidationError):
            self.parsed(financial_snapshot(tax=treatment("O", "VATEX-SA-OOS", "Synthetic outside scope")))

    def test_deterministic_escaped_unicode_and_control_rejection(self):
        snapshot = financial_snapshot()
        snapshot["quote"]["sources"][0]["catalog"]["product"] = 'إطار <خاص> & "مميز"'
        first = build_invoice_xml(snapshot, fiscal_context())
        self.assertEqual(first, build_invoice_xml(deepcopy(snapshot), fiscal_context()))
        self.assertIn(b"&amp;", first)
        self.assertEqual(ET.fromstring(first).findtext("cac:InvoiceLine/cac:Item/cbc:Name", namespaces=NS), 'إطار <خاص> & "مميز"')
        snapshot["quote"]["sources"][0]["catalog"]["product"] = "Unsafe\x00"
        with self.assertRaises(ValidationError):
            build_invoice_xml(snapshot, fiscal_context())

    def test_corrupted_amounts_seller_source_and_zero_fail_closed(self):
        for field, value in (("net", "99.00"), ("vat", "14.00"), ("payable", "0.00")):
            snapshot = financial_snapshot()
            snapshot["quote"]["totals"][field] = value
            with self.assertRaises(ValidationError):
                self.parsed(snapshot)
        for field, value in (("registration_status", "not_registered"), ("vat_number", "123"), ("commercial_registration", "invalid-id"), ("street", "")):
            snapshot = financial_snapshot()
            snapshot["seller"][field] = value
            with self.assertRaises(ValidationError):
                self.parsed(snapshot)

    def test_security_context_cannot_be_derived_or_omitted(self):
        for changes in ({"counter": 0}, {"counter": True}, {"previous_hash": "bad"}, {"previous_hash": b"AAAA"}, {"qr": "!"}, {"document_uuid": "not-a-uuid"}, {"issued_at": datetime(2026, 11, 11)}, {"issued_at": datetime(2026,11,11,9,0,0,1,tzinfo=timezone.utc)}):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                self.parsed(context=fiscal_context(**changes))
        root = self.parsed()
        self.assertEqual(root.findtext("cac:AdditionalDocumentReference/cbc:UUID", namespaces=NS), "1")
        self.assertIsNone(root.find("cac:Signature", NS))

    def test_local_source_date_and_utc_wire_time_across_midnight(self):
        context = fiscal_context(issued_at=datetime(2026, 11, 11, 0, 15, tzinfo=timezone(timedelta(hours=3))))
        root = self.parsed(context=context)
        self.assertEqual(root.findtext("cbc:IssueDate", namespaces=NS), "2026-11-10")
        self.assertTrue(root.findtext("cbc:IssueTime", namespaces=NS).startswith("21:15:00"))
        self.assertTrue(root.findtext("cbc:IssueTime", namespaces=NS).endswith("Z"))
        with self.assertRaises(ValidationError):
            self.parsed(context=fiscal_context(issued_at=datetime(2026, 11, 9, tzinfo=timezone.utc)))

    def test_buyer_contract_rejects_unknown_fields_and_unsupported_jurisdictions(self):
        for buyer in (commercial_buyer() | {"company_id": "untrusted"}, commercial_buyer() | {"country": "XX"}, commercial_buyer() | {"vat_number": "٣"*15}):
            with self.assertRaises(ValidationError):
                document_data("standard", buyer, date(2026,11,11), "1")
        self.assertEqual(document_data("simplified", {}, None, "")["buyer"], {})
        self.assertNotEqual(snapshot_digest(financial_snapshot()), snapshot_digest(financial_snapshot(prices=("230",))))


class SdkProtocolTests(SimpleTestCase):
    def output(self, *, global_result="PASSED", stages=("XSD", "EN", "KSA", "PIH")):
        return "\n".join(f"2026-11-11 [INFO] ValidationProcessorImpl - [{stage}] validation result : PASSED" for stage in stages)+f"\n2026-11-11 [INFO] InvoiceValidationService -  *** GLOBAL VALIDATION RESULT = {global_result} \n"

    def test_exit_zero_does_not_override_failed_global_or_stage(self):
        self.assertFalse(parse_sdk_output(self.output(global_result="FAILED"), 0).passed)
        self.assertFalse(parse_sdk_output(self.output().replace("[EN] validation result : PASSED", "[EN] validation result : FAILED"), 0).passed)
        self.assertFalse(parse_sdk_output(self.output(), 1).passed)
        self.assertTrue(parse_sdk_output(self.output(), 0).passed)

    def test_missing_duplicate_and_malformed_results_fail_closed(self):
        for text in ("PASSED", self.output(stages=("XSD", "EN")), self.output()+self.output(), self.output()+"\n[INFO] ValidationProcessorImpl - [EN] validation result : FAILED"):
            self.assertFalse(parse_sdk_output(text, 0).passed)

    def test_error_values_are_not_exposed_in_structured_report(self):
        text = self.output(global_result="FAILED")+"\n[ERROR] CODE : BR-KSA-27, MESSAGE : confidential synthetic field value"
        result = parse_sdk_output(text, 0)
        self.assertEqual(result.codes, ("BR-KSA-27",))
        self.assertNotIn("confidential", repr(result))

    def test_missing_sdk_is_blocked_not_a_passing_check(self):
        from io import StringIO
        from django.core.management import call_command, CommandError
        import json
        output = StringIO()
        with self.assertRaises(CommandError):
            call_command("verify_fiscal_xml", sdk_root="missing/synthetic-secret", java="missing", openssl="missing", stdout=output)
        report = json.loads(output.getvalue())
        self.assertEqual(report["status"], "blocked")
        self.assertFalse(report["production_ready"])
        self.assertEqual(report["cases"], [])
        self.assertNotIn("synthetic-secret", output.getvalue())

    def test_dtd_entities_and_non_utf8_rejected_before_sdk_execution(self):
        from sales.sdk_validation import validate_xml
        from unittest.mock import patch
        with patch("sales.sdk_validation.subprocess.run") as process:
            for xml in (b'<!DOCTYPE Invoice [<!ENTITY x SYSTEM "file:///synthetic">]><Invoice/>', b'<!ENTITY x "test">', b'\xff\xfe'):
                with self.assertRaises(ValueError):
                    validate_xml(xml, sdk_root="missing", java="missing", previous_hash=FIRST_PIH)
            process.assert_not_called()
