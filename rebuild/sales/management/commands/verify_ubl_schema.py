from dataclasses import asdict
import json
import sys
from django.core.management.base import BaseCommand, CommandError
from sales.canonical_hash import MAX_XML
from sales.ubl_schema import validate_ubl_schema, SchemaUnavailable


class Command(BaseCommand):
    help = "Offline pinned UBL XSD diagnostics on supplied bytes; no tenant records or issuance."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--schema-root",required=True)
        parser.add_argument("--tree-sha256",required=True)
        parser.add_argument("--profile",required=True)
        parser.add_argument("--signature-information-id",required=True)
        parser.add_argument("--business-signature-id",required=True)
        parser.add_argument("--engine",default="/usr/bin/xmllint")

    def handle(self, **options):
        try:
            result = validate_ubl_schema(sys.stdin.buffer.read(MAX_XML+1),schema_root=options["schema_root"],expected_tree_sha256=options["tree_sha256"],
                profile=options["profile"],signature_information_id=options["signature_information_id"],business_signature_id=options["business_signature_id"],executable=options["engine"])
            report = dict(asdict(result),ubl_schema_verified=result.ubl_schema_verified)
        except (SchemaUnavailable,ValueError) as error:
            report = dict(status="blocked" if isinstance(error,SchemaUnavailable) else "failed",ubl_schema_verified=False,can_finalize=False,production_ready=False)
        self.stdout.write(json.dumps(report))
        if report["status"]!="passed":raise CommandError("UBL schema verification incomplete; issuance remains closed.")
