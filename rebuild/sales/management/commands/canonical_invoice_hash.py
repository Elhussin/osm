from dataclasses import asdict
import base64
import hashlib
import json
from pathlib import Path
import sys
from django.core.management.base import BaseCommand, CommandError
from sales.canonical_hash import canonical_invoice_hash, CanonicalizerUnavailable, MAX_XML
from sales.hash_controls import canonical_controls


class Command(BaseCommand):
    help = "Bounded local canonical invoice hash or original synthetic controls; never issues/submits invoices."
    requires_system_checks = []

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group(required=True)
        mode.add_argument("--stdin", action="store_true")
        mode.add_argument("--controls", action="store_true")
        parser.add_argument("--engine", default="/usr/bin/xmllint")
        parser.add_argument("--report")

    def handle(self, **options):
        try:
            if options["stdin"]:
                result = canonical_invoice_hash(sys.stdin.buffer.read(MAX_XML+1), executable=options["engine"])
                report = dict(status="passed", **asdict(result))
            else:
                cases = []
                for name, xml, expected in canonical_controls():
                    result = canonical_invoice_hash(xml, executable=options["engine"])
                    digest = hashlib.sha256(expected).digest()
                    cases.append(dict(case=name, expectation_met=result.invoice_hash == base64.b64encode(digest).decode("ascii")
                        and result.canonical_size == len(expected), **asdict(result)))
                report = dict(status="passed" if all(row["expectation_met"] for row in cases) else "failed", cases=cases, production_ready=False)
        except (CanonicalizerUnavailable, ValueError) as exc:
            report = dict(status="blocked" if isinstance(exc, CanonicalizerUnavailable) else "failed", production_ready=False)
        report["limits"] = ["Hash transform only, not schema/signature/provider verification", "No counter allocation or issuance authority"]
        output = json.dumps(report, ensure_ascii=False, indent=2)
        if options.get("report"):
            Path(options["report"]).write_text(output+"\n", encoding="utf-8")
        self.stdout.write(output)
        if report["status"] != "passed":
            raise CommandError("Canonical hash verification incomplete; issuance remains closed.")
