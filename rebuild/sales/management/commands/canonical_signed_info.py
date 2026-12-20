import base64
import hashlib
import json
import sys
from django.core.management.base import BaseCommand, CommandError
from sales.canonical_hash import canonical_signed_info, canonical_signed_properties, CanonicalizerUnavailable, MAX_XML


class Command(BaseCommand):
    help = "Local bounded SignedInfo fragment canonicalization; no tenant data, keys or approval."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--engine", default="/usr/bin/xmllint")
        parser.add_argument("--kind", choices=("info", "properties"), default="info")

    def handle(self, **options):
        try:
            operation = canonical_signed_info if options["kind"] == "info" else canonical_signed_properties
            canonical, version, engine_hash = operation(sys.stdin.buffer.read(MAX_XML+1), executable=options["engine"])
        except (ValueError, CanonicalizerUnavailable):
            raise CommandError("SignedInfo canonicalization blocked; raw XML and process details suppressed.") from None
        self.stdout.write(json.dumps(dict(canonical_base64=base64.b64encode(canonical).decode("ascii"),
            sha256=hashlib.sha256(canonical).hexdigest(), engine_version=version, engine_sha256=engine_hash, production_ready=False)))
