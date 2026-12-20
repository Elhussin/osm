"""Independent examples in integer halalas. These do not certify ERP behavior."""
import unittest
from pathlib import Path
import json


def accepts(case, e):
    if case == "LT-01":
        return 0 <= e["reserved"] <= e["hand"] and e["winners"] == 1
    if case == "LT-02":
        return e["price"] == e["approved"] or (
            bool(e["reviewer"]) and e["reviewer"] != e["actor"] and e["authorized"])
    if case == "LT-03":
        return e["reviewer"] not in ("", e["seller"], e["returner"]) and e["authorized"]
    if case == "LT-04":
        return e["cash_delta"] == e["receipt"] == 0 and e["debt_before"]-e["offset"] == e["debt_after"]
    if case == "LT-05":
        return e["open"] == e["ordered"]-e["returned"]-e["kept"] == 0 and not e["queued"]
    if case == "LT-06":
        return e["before"]-e["credit"] == e["ledger"] == e["receivable"]
    if case == "LT-07":
        return len(e["costs"]) == e["lines"] and sum(e["costs"]) == e["expense"] == -e["stock_delta"]
    if case == "LT-08":
        return e["scope"] == e["ledger_scope"] and e["stock"] == e["ledger"]
    if case == "LT-09":
        return e["trace"] == ["received","measured","cut","assembled","qc","dispatched"]
    if case == "LT-10":
        return all(e[eye][key] > 0 for eye in ("R","L") for key in ("mono_pd","height"))
    if case == "LT-11":
        return e["before"] == e["after"] and not e["posted"]
    if case == "LT-12":
        return e["store"]+e["pos"] == 1 and e["shipments"] == 1 and e["duplicate_effects"] == 0
    raise ValueError(case)


class AuditExamples(unittest.TestCase):
    def test_boundary_pairs(self):
        path = Path(__file__).resolve().parents[2]/"docs/rebuild/lensetrack-audit/cases.json"
        cases = json.loads(path.read_text(encoding="utf8"))
        self.assertEqual(set(cases), {f"LT-{i:02}" for i in range(1,13)})
        for case, pair in cases.items():
            with self.subTest(case=case):
                self.assertTrue(accepts(case, pair["valid"]))
                self.assertFalse(accepts(case, pair["valid"] | pair["fault"]))
