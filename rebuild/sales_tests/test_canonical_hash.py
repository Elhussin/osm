import base64
from dataclasses import FrozenInstanceError
import hashlib
from io import StringIO
import json
from pathlib import Path
from types import SimpleNamespace
import subprocess
from unittest.mock import patch
from django.test import SimpleTestCase
from django.core.management import call_command, CommandError
from sales.canonical_hash import canonical_invoice_hash, filtered_invoice_xml, CanonicalizerUnavailable, MAX_XML
from sales.fiscal_xml import NS
from sales.hash_controls import canonical_controls
from sales.sdk_hash import parse_sdk_hash, sdk_invoice_hash
from sales.sdk_validation import SDKUnavailable


XML = f'<Invoice xmlns="{NS[""]}"><Item/></Invoice>'.encode()
CANONICAL = f'<Invoice xmlns="{NS[""]}"><Item></Item></Invoice>'.encode()


class CanonicalHashBoundaryTests(SimpleTestCase):
    def test_namespace_exclusions_preserve_whitespace_and_non_qr_references(self):
        controls = {name: (source, expected) for name, source, expected in canonical_controls()}
        source, expected = controls["exclusions_preserve_whitespace_and_namespace_bindings"]
        filtered = filtered_invoice_xml(source)
        self.assertNotIn(b"omit", filtered)
        self.assertIn(b"\n\n\n\n", filtered)
        self.assertIn(b'xmlns:x=', filtered)
        self.assertIn(b"SYNTHETIC", filtered)
        source, _ = controls["pih_and_nonexact_qr_id_retained"]
        self.assertIn(b">PIH<", filtered_invoice_xml(source))
        self.assertIn(b"> QR <", filtered_invoice_xml(source))
        source, _ = controls["wrong_namespace_signature_retained"]
        self.assertIn(b">keep<", filtered_invoice_xml(source))

    def test_comments_removed_and_processing_instructions_cdata_and_prefixes_preserved(self):
        controls = {name: source for name, source, expected in canonical_controls()}
        filtered = filtered_invoice_xml(controls["comments_and_processing_instructions"])
        self.assertNotIn(b"<!--", filtered)
        self.assertIn(b"<?probe before?>", filtered)
        self.assertIn(b"<?probe after?>", filtered)
        self.assertIn(b"<![CDATA[", filtered_invoice_xml(controls["unicode_cdata_lineends"]))
        self.assertNotIn(b"AdditionalDocumentReference", filtered_invoice_xml(controls["qr_string_value_with_cdata"]))

    def test_forbidden_and_malformed_xml_rejected_before_engine_without_raw_details(self):
        invalid = (b'<!DOCTYPE Invoice [<!ENTITY x SYSTEM "file:///private-data">]>'+XML,
            b'<!DOCTYPE Invoice SYSTEM "https://example.invalid/private-data">'+XML, b'\xff\xfe', b'<Other/>', b'<Invoice>',
            XML.replace(b'<Invoice', b'<?xml version="1.1"?><Invoice'),
            XML.replace(b'<Invoice', b'<?xml version="1.0" encoding="iso-8859-1"?><Invoice'))
        with patch("sales.canonical_hash.subprocess.run") as engine:
            for value in invalid:
                with self.subTest(value=value[:30]), self.assertRaises(ValueError) as error:
                    canonical_invoice_hash(value, executable="missing")
                self.assertNotIn("private-data", str(error.exception))
            engine.assert_not_called()

    def test_size_depth_nodes_and_timeout_bounds(self):
        deep = f'<Invoice xmlns="{NS[""]}">'.encode()+b'<x>'*65+b'</x>'*65+b'</Invoice>'
        broad = f'<Invoice xmlns="{NS[""]}">'.encode()+b'<x/>'*10_001+b'</Invoice>'
        for value in (b"", b"x"*(MAX_XML+1), "not bytes", deep, broad):
            with self.assertRaises(ValueError):
                filtered_invoice_xml(value)
        for value in (0, True, 31):
            with self.assertRaises(ValueError):
                canonical_invoice_hash(XML, timeout=value)

    def test_missing_engine_and_atomic_execution_are_blocked_not_skipped(self):
        with self.assertRaises(CanonicalizerUnavailable):
            canonical_invoice_hash(XML, executable="missing/synthetic")
        with patch("sales.canonical_hash.connection", SimpleNamespace(in_atomic_block=True)), patch("sales.canonical_hash.subprocess.run") as process:
            with self.assertRaises(CanonicalizerUnavailable):
                canonical_invoice_hash(b"not even parsed")
            process.assert_not_called()

    def test_semantic_engine_failure_timeout_version_and_invalid_output(self):
        version = SimpleNamespace(returncode=0, stdout=b"", stderr=b"xmllint: using libxml version 20914")
        bad = SimpleNamespace(returncode=1, stdout=b"", stderr=b"private-data")
        invalid = SimpleNamespace(returncode=0, stdout=b"not XML private-data", stderr=b"")
        with patch("sales.canonical_hash.Path.is_file", return_value=True):
            for effects in ([bad], [version, bad], [version, invalid], [subprocess.TimeoutExpired("synthetic", 1)]):
                with patch("sales.canonical_hash.subprocess.run", side_effect=effects), self.assertRaises(CanonicalizerUnavailable) as error:
                    canonical_invoice_hash(XML, executable="synthetic")
                self.assertNotIn("private-data", str(error.exception))

    def test_explicit_c14n11_args_hash_encoding_and_immutable_report(self):
        version = SimpleNamespace(returncode=0, stdout=b"", stderr=b"xmllint: using libxml version 20914")
        result = SimpleNamespace(returncode=0, stdout=CANONICAL, stderr=b"")
        with patch("sales.canonical_hash.Path.is_file", return_value=True), patch("sales.canonical_hash.Path.read_bytes", return_value=b"synthetic engine"), \
            patch("sales.canonical_hash.subprocess.run", side_effect=[version, result]) as engine:
            report = canonical_invoice_hash(XML, executable="synthetic")
        self.assertEqual(engine.call_args.args[0], ["synthetic", "--nonet", "--c14n11", "-"])
        self.assertEqual(engine.call_args.kwargs["input"], filtered_invoice_xml(XML))
        self.assertEqual(report.invoice_hash, base64.b64encode(hashlib.sha256(CANONICAL).digest()).decode())
        self.assertEqual(report.source_sha256, hashlib.sha256(XML).hexdigest())
        self.assertNotEqual(report.source_sha256, report.canonical_sha256)
        self.assertFalse(report.production_ready)
        self.assertNotIn("<Invoice", repr(report))
        with self.assertRaises(FrozenInstanceError):
            report.invoice_hash = "modified"

    def test_sdk_hash_parser_requires_one_successful_uncontradicted_digest(self):
        digest = base64.b64encode(bytes(range(32))).decode()
        output = f"2026-11-12 [INFO] HashGenerationService -  *** INVOICE HASH = {digest}\n"
        self.assertEqual(parse_sdk_hash(output, 0), digest)
        for value, code in (("", 0), (output, 1), (output+output, 0), (output+"\n[ERROR] private-data", 0), (output.replace(digest, "!"*44), 0)):
            with self.assertRaises(SDKUnavailable) as error:
                parse_sdk_hash(value, code)
            self.assertNotIn("private-data", str(error.exception))

    def test_sdk_receives_original_xml_and_no_key_or_certificate_paths(self):
        digest = base64.b64encode(bytes(range(32))).decode()
        files = {name: Path("synthetic")/name for name in ("xsd", "en", "ksa", "usage", "cli")}
        def run(args, **kwargs):
            work = Path(kwargs["cwd"])
            config = json.loads((work/"config.json").read_text())
            self.assertEqual(config["privateKeyPath"], "")
            self.assertEqual(config["certPath"], "")
            self.assertEqual((work/"invoice.xml").read_bytes(), XML)
            self.assertIn("-generateHash", args)
            return SimpleNamespace(returncode=0, stdout=f"[INFO] HashGenerationService - *** INVOICE HASH = {digest}", stderr="")
        with patch("sales.sdk_hash.bundle_info", return_value=(Path("synthetic"), "3.0.8", files, {"cli": "a"*64})), \
            patch("sales.sdk_hash.Path.is_file", return_value=True), patch("sales.sdk_hash.subprocess.run", side_effect=run):
            value, info = sdk_invoice_hash(XML, sdk_root="synthetic", java="synthetic")
        self.assertEqual(value, digest)
        self.assertEqual(info["version"], "3.0.8")

    def test_missing_engine_command_reports_blocked(self):
        output = StringIO()
        with self.assertRaises(CommandError):
            call_command("canonical_invoice_hash", controls=True, engine="missing/synthetic", stdout=output)
        report = json.loads(output.getvalue())
        self.assertEqual(report["status"], "blocked")
        self.assertFalse(report["production_ready"])
        self.assertNotIn("synthetic", output.getvalue())
