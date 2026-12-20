from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase
from sales.egs_contract import EgsIdentity, FiscalGenerationPlan, new_egs_identity, plan_fiscal_generation


class EgsContractTests(SimpleTestCase):
    def identity(self, **changes):
        return new_egs_identity(**(dict(company_id=uuid4(), branch_id=uuid4(), manufacturer="Optics synthetic", model="Rebuild test",
            vat_number="300000000000003", deployment_scope="test") | changes))

    def values(self, **changes):
        return dict(invoice_id=uuid4(), document_uuid=uuid4(), kind="standard", issued_at=datetime(2026,11,12,12,tzinfo=timezone.utc)) | changes

    def test_identity_has_explicit_company_branch_scope_and_automated_distinct_unit_serial(self):
        identity = self.identity()
        other = self.identity(company_id=identity.company_id, branch_id=identity.branch_id)
        self.assertNotEqual(identity.unit_id, other.unit_id)
        self.assertNotEqual(identity.serial_id, other.serial_id)
        self.assertEqual(identity.egs_serial, f"1-Optics synthetic|2-Rebuild test|3-{identity.serial_id}")
        self.assertEqual(identity.deployment_scope, "test")
        with self.assertRaises(FrozenInstanceError):
            identity.branch_id = uuid4()

    def test_invalid_identity_and_serial_inputs_are_rejected_without_csr_claim(self):
        for changes in ({"company_id": UUID(int=0)}, {"branch_id": "bad"}, {"vat_number": "٣"*15}, {"vat_number": "100000000000001"},
            {"deployment_scope": "sandbox-url"}, {"manufacturer": ""}, {"model": " test"}, {"model": "x"*65}, {"model": "a|3-injected"},
            {"manufacturer": "bad\nname"}, {"model": "bad\u202ename"}):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                self.identity(**changes)
        with self.assertRaises(ValidationError):
            replace(self.identity(), serial_id=UUID(int=0))

    def test_routes_and_stamp_roles_are_explicit_and_never_enable_production(self):
        for scope in ("test", "production"):
            identity = self.identity(deployment_scope=scope)
            for kind, route, issuer in (("standard", "clearance", "authority"), ("simplified", "reporting", "egs")):
                plan = plan_fiscal_generation(identity, company_id=identity.company_id, branch_id=identity.branch_id, **self.values(kind=kind))
                self.assertEqual((plan.delivery_route, plan.stamp_issuer), (route, issuer))
                self.assertFalse(plan.can_issue_invoice or plan.can_submit_to_zatca)
                self.assertFalse(hasattr(plan, "counter") or hasattr(plan, "previous_hash"))

    def test_company_and_branch_mismatch_fail_consistency_not_actor_authorization(self):
        identity = self.identity()
        for company, branch in ((uuid4(), identity.branch_id), (identity.company_id, uuid4())):
            with self.assertRaises(ValidationError):
                plan_fiscal_generation(identity, company_id=company, branch_id=branch, **self.values())
        with self.assertRaises(ValidationError):
            plan_fiscal_generation(None, company_id=uuid4(), branch_id=uuid4(), **self.values())

    def test_generation_uuid_replacement_and_accounting_source_are_distinct(self):
        identity = self.identity()
        values = self.values()
        first = FiscalGenerationPlan(identity, **values)
        replacement = FiscalGenerationPlan(identity, **(values | {"document_uuid": uuid4(), "replacement_for": first.document_uuid}))
        self.assertEqual(replacement.invoice_id, first.invoice_id)
        self.assertNotEqual(replacement.document_uuid, first.document_uuid)
        self.assertEqual(replacement.replacement_for, first.document_uuid)
        for changes in ({"document_uuid": values["invoice_id"]}, {"replacement_for": values["document_uuid"]},
            {"replacement_for": values["invoice_id"]}, {"document_uuid": UUID(int=0)}, {"kind": "credit_note"}):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                FiscalGenerationPlan(identity, **(values | changes))
        with self.assertRaises(FrozenInstanceError):
            first.document_uuid = replacement.document_uuid

    def test_time_is_aware_whole_second_utc_without_mutating_original(self):
        original = datetime(2026,11,12,0,15,tzinfo=timezone(timedelta(hours=3)))
        plan = FiscalGenerationPlan(self.identity(), **self.values(issued_at=original))
        self.assertEqual(plan.issued_at.isoformat(), "2026-11-11T21:15:00+00:00")
        self.assertEqual(original.hour, 0)
        for invalid in ("2026-11-12", datetime(2026,11,12), original.replace(microsecond=1)):
            with self.assertRaises(ValidationError):
                FiscalGenerationPlan(self.identity(), **self.values(issued_at=invalid))

    def test_no_credential_sequence_or_activation_inputs_accepted(self):
        identity = self.identity()
        for extra in ({"can_issue_invoice": True}, {"counter": 1}, {"previous_hash": "invented"}, {"private_key": "synthetic"}, {"certificate": "synthetic"}):
            with self.assertRaises(TypeError):
                FiscalGenerationPlan(identity, **(self.values() | extra))
