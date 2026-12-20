import unittest
import sys
import io
from contextlib import redirect_stdout
from agent import ROOT, affected, context, compact


class AgentTests(unittest.TestCase):
    def test_osm_skill_inventory(self):
        expected = {"osm-" + suffix for suffix in (
            "accounting database django finish insurance inventory lab optics "
            "pos review task testing ui zatca"
        ).split()}
        skills = ROOT / ".agents" / "skills"
        self.assertEqual({p.parent.name for p in skills.glob("osm-*/SKILL.md")}, expected)
        for name in sorted(expected):
            with self.subTest(skill=name):
                lines = (skills / name / "SKILL.md").read_text(encoding="utf8").splitlines()
                self.assertEqual(lines[0], "---")
                end = lines.index("---", 1)
                header = lines[1:end]
                self.assertIn("name: " + name, header)
                self.assertTrue(any(line.startswith("description: ") and
                                    line.split(":", 1)[1].strip(" \"'") for line in header))
                self.assertTrue("".join(lines[end + 1:]).strip())

    def setUp(self):
        self.s = dict(next_task="A",next_step="B", tasks=[
            dict(id="A",status="in_progress",steps=[
                dict(id="P",status="done"),
                dict(id="B",status="pending",depends_on_steps=["P"])])])

    def test_step(self):
        self.assertEqual(context(self.s)["next"],"B")
        self.assertEqual(context(self.s)["unmet"],[])

    def test_dependency(self):
        self.s["tasks"][0]["steps"][0]["status"]="blocked"
        self.assertEqual(context(self.s)["unmet"],["P"])

    def test_unknown(self):
        self.s["next_step"]="missing"
        with self.assertRaises(KeyError):
            context(self.s)

    def test_portable(self):
        del self.s["next_step"]
        self.assertEqual(context(self.s)["next"],"A")

    def test_union(self):
        self.assertEqual(affected(["a/x","b/y"],{"a/":["x"],"b/":["x","y"]},["all"]),["x","y"])

    def test_fallback(self):
        self.assertEqual(affected(["new"],{},["all"]),["all"])

    def test_failure(self):
        buf=io.StringIO()
        with redirect_stdout(buf):
            rc=compact([sys.executable,"-c","print('a'*9000);print('end');exit(7)"])
        self.assertEqual(rc,7)
        self.assertIn("end",buf.getvalue())
        self.assertLess(len(buf.getvalue()),1300)

    def test_success(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(compact([sys.executable,"-c","pass"]),0)

    def test_handoff_preserves_current_subtask(self):
        self.s["next_work"] = "Retained source evidence"
        self.assertEqual(context(self.s)["work"], self.s["next_work"])

    def test_commercial_coverage(self):
        from agent import CONFIG, read
        cfg = read(CONFIG)
        for path in ("rebuild/wholesale/orders.py", "rebuild/purchasing/example.py",
                     "rebuild/inventory/example.py", "unknown/module.py"):
            self.assertIn("wholesale_tests", affected([path], cfg["map"], cfg["full"]))
