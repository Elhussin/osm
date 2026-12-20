"""Offline probe controls only; these do not prove provider acceptance."""
import base64
import unittest
from unittest.mock import Mock

from matheel_probe import NS, run, summarize


def response(**changes):
    xml = f'''<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
      xmlns:cbc="{NS['cbc']}" xmlns:cac="{NS['cac']}">
      <cbc:UUID>synthetic</cbc:UUID><cbc:DocumentCurrencyCode>SAR</cbc:DocumentCurrencyCode>
      <cac:TaxTotal><cbc:TaxAmount currencyID="SAR">15.00</cbc:TaxAmount></cac:TaxTotal>
      <cac:LegalMonetaryTotal><cbc:TaxExclusiveAmount currencyID="SAR">100.00</cbc:TaxExclusiveAmount>
      <cbc:PayableAmount currencyID="SAR">115.00</cbc:PayableAmount></cac:LegalMonetaryTotal></Invoice>'''
    return dict(status='reported', invoice_xml=base64.b64encode(xml.encode()).decode(),
                invoice_hash='synthetic-hash', qr='synthetic-qr', errors=[], device_token='SECRET-CONTROL') | changes


class FakeError(Exception):
    def __init__(self, status, code):
        self.status, self.code = status, code


class ProbeTests(unittest.TestCase):
    def test_summary_has_no_raw_xml_tokens_or_claim_of_signature_proof(self):
        summary = summarize(response(), 'synthetic', 'reported')
        self.assertEqual(summary['amounts']['total'], '115.00')
        self.assertNotIn('SECRET-CONTROL', str(summary))
        self.assertNotIn('invoice_xml', summary)
        self.assertFalse(summary['signature_verified'])

    def test_wrong_uuid_amount_currency_status_error_and_missing_artifacts_fail(self):
        for original, changed in [('115.00', '114.99'), ('SAR', 'USD'), ('synthetic', 'other-id')]:
            data = response()
            xml = base64.b64decode(data['invoice_xml']).decode().replace(original, changed)
            with self.subTest(original=original), self.assertRaises(ValueError):
                summarize(data | {'invoice_xml': base64.b64encode(xml.encode()).decode()}, 'synthetic', 'reported')
        for changes in ({'status': 'cleared'}, {'errors': ['rejected']}, {'qr': ''}, {'invoice_hash': ''}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                summarize(response(**changes), 'synthetic', 'reported')

    def test_entity_xml_rejected(self):
        with self.assertRaises(ValueError):
            summarize(response(invoice_xml=base64.b64encode(b'<!DOCTYPE Invoice><Invoice/>').decode()), 'synthetic', 'reported')

    def test_network_unknown_and_rate_limit_stop_without_retry_and_redact_code(self):
        for status, code in [(0, 'network_error'), (429, 'sandbox_rate_limited'), (503, 'SECRET-CONTROL')]:
            client = Mock()
            client.file_invoice.side_effect = FakeError(status, code)
            result = run(client, FakeError)
            self.assertEqual(client.file_invoice.call_count, 1)
            self.assertEqual(result['outcome'], 'incomplete')
            self.assertNotIn('SECRET-CONTROL', str(result))
            self.assertFalse(result['production_ready'])


if __name__ == '__main__':
    unittest.main()
