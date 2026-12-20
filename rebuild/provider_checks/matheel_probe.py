"""Opt-in, keyless sandbox screening; never imported by the ERP application."""
import argparse
import base64
import hashlib
import json
from decimal import Decimal
from pathlib import Path
import sys
import uuid
import xml.etree.ElementTree as ET

NS = {'cbc': 'urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2',
      'cac': 'urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2'}
VERSION = '0.2.0'
WHEEL_HASH = '73823badd8e0c5b8a5d96e73d40ede750cce6912a535b187e1eeae3394dd02cd'


def summarize(result, invoice_id, expected_status):
    """Allowlist summary only: do not persist provider XML, tokens or raw errors."""
    if result.get('status') != expected_status or result.get('errors'):
        raise ValueError('Unexpected filing result')
    raw = base64.b64decode(result.get('invoice_xml', ''), validate=True)
    if not raw or len(raw) > 2_000_000 or b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():
        raise ValueError('Unsafe or missing XML')
    root = ET.fromstring(raw)
    if root.tag != '{urn:oasis:names:specification:ubl:schema:xsd:Invoice-2}Invoice':
        raise ValueError('Unexpected XML document')
    if root.findtext('cbc:UUID', namespaces=NS) != invoice_id:
        raise ValueError('UUID mismatch')
    if root.findtext('cbc:DocumentCurrencyCode', namespaces=NS) != 'SAR':
        raise ValueError('Currency mismatch')
    paths = {'net': 'cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount',
             'tax': 'cac:TaxTotal/cbc:TaxAmount',
             'total': 'cac:LegalMonetaryTotal/cbc:PayableAmount'}
    expected = {'net': Decimal('100.00'), 'tax': Decimal('15.00'), 'total': Decimal('115.00')}
    amounts = {}
    for name, path in paths.items():
        element = root.find(path, NS)
        if element is None or element.get('currencyID') != 'SAR' or Decimal(element.text) != expected[name]:
            raise ValueError('Amount mismatch: ' + name)
        amounts[name] = str(Decimal(element.text))
    if not result.get('invoice_hash') or not result.get('qr'):
        raise ValueError('Missing hash/QR')
    return {'status': expected_status, 'amounts': amounts, 'uuid_matches': True,
            'xml_bytes': len(raw), 'xml_sha256': hashlib.sha256(raw).hexdigest(),
            'warning_count': len(result.get('warnings') or []),
            'signature_verified': False, 'official_acceptance_independently_verified': False}


def run(client, error_type):
    rows = []
    # At most three HTTP requests; no automatic retries or device onboarding.
    cases = [('invalid_type', {'type': 'invalid-screening-type', 'uuid': str(uuid.uuid4())}, None),
             ('simplified_inclusive', {'type': 'simplified', 'uuid': str(uuid.uuid4()),
                'number': 'SYNTHETIC-MATHEEL-SCREEN-B2C', 'prices_include_vat': True,
                'line_items': [{'name': 'Synthetic optical test item', 'quantity': 1, 'price': '115.00'}]}, 'reported'),
             ('standard', {'type': 'standard', 'uuid': str(uuid.uuid4()),
                'number': 'SYNTHETIC-MATHEEL-SCREEN-B2B',
                'buyer': {'name': 'Synthetic sandbox buyer', 'vat_number': '300000000000003',
                          'address': {'street': 'Synthetic street', 'building_number': '1234',
                                      'district': 'Synthetic district', 'city': 'Riyadh', 'postal_code': '12345'}},
                'line_items': [{'name': 'Synthetic optical test item', 'quantity': 1, 'price': '100.00'}]}, 'cleared')]
    for name, invoice, expected_status in cases:
        row = {'case': name, 'invoice_uuid': invoice['uuid']}
        try:
            result = client.file_invoice(invoice, environment='sandbox', pdf=False)
            if expected_status is None:
                row.update(outcome='failed', reason='Invalid type unexpectedly accepted')
            else:
                row.update(outcome='passed', **summarize(result, invoice['uuid'], expected_status))
        except error_type as exc:
            # Codes are allowlisted too: a remote error string may contain secrets.
            code = exc.code if exc.code in {'network_error', 'invalid_response', 'invalid', 'missing_fields',
                    'validation_failed', 'zatca_rejected', 'sandbox_rate_limited', 'invalid_amount'} else 'other'
            passed = expected_status is None and exc.status == 422 and code in {'invalid', 'validation_failed', 'missing_fields'}
            row.update(outcome='passed' if passed else 'blocked', http_status=exc.status, code=code)
            rows.append(row)
            if exc.status == 0 or exc.status == 429 or exc.status >= 500:
                break  # unknown outcome/rate limit: do not create more requests
            continue
        except (ValueError, TypeError, ET.ParseError) as exc:
            row.update(outcome='failed', reason=type(exc).__name__)
        rows.append(row)
    return {'package_version': VERSION, 'wheel_sha256': WHEEL_HASH, 'environment': 'sandbox',
            'shared_test_taxpayer': True, 'cases': rows, 'planned_cases': 3,
            'outcome': 'passed' if len(rows) == 3 and all(r['outcome'] == 'passed' for r in rows) else 'incomplete',
            'production_ready': False, 'application_xml_verified': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live-sandbox', action='store_true', required=True)
    parser.add_argument('--package-root', type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.package_root.resolve()))
    import matheel_zatca
    if matheel_zatca.__version__ != VERSION:
        raise SystemExit('Unexpected package version')
    report = run(matheel_zatca.Matheel(key=None, base_url='https://matheel.app', timeout=25), matheel_zatca.MatheelError)
    print(json.dumps(report, indent=2))
    return 0 if report['outcome'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
