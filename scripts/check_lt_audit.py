"""Validate case references and Django selectors without executing ORM tests."""
import ast
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs/rebuild/lensetrack-audit"


def check():
    matrix = (DOC/"REGRESSION_MATRIX.md").read_text(encoding="utf8")
    findings = (DOC/"FINDINGS.md").read_text(encoding="utf8")
    evidence = (DOC/"TEST_LOG.md").read_text(encoding="utf8")
    cases = json.loads((DOC/"STATUS.json").read_text(encoding="utf8"))["cases"]
    methods = dict(re.findall(r"^- ([A-Z]) — (test_\w+)$",matrix,re.M))
    if len(methods) != 9 or set(cases) != {f"LT-{i:02}" for i in range(1,13)}:
        raise ValueError("Expected twelve cases and nine integration selectors")
    linked = set()
    for key, (status,*tests) in cases.items():
        if status not in {"PASS","FAIL","PARTIAL","NOT_IMPLEMENTED","NOT_VERIFIED"}:
            raise ValueError(key)
        if status in {"PASS","PARTIAL","FAIL"} and (not tests or key not in evidence):
            raise ValueError("Missing evidence: "+key)
        for doc in (findings,matrix):
            if doc.count("| "+key+" |") != 1:
                raise ValueError("Missing or duplicate row: "+key)
        linked.update(tests)
    if linked != methods.keys():
        raise ValueError("Unlinked test or unknown alias")
    for path in DOC.glob("*.md"):
        for link in re.findall(r"\]\(([^)]+)\)",path.read_text(encoding="utf8")):
            if not link.startswith("https://") and not (path.parent/link).is_file():
                raise ValueError(link)
    workflow=(ROOT/".github/workflows/lensetrack.yml").read_text(encoding="utf8")
    for alias, name in methods.items():
        if alias in "ABCDE":
            module, cls = "sales_tests.test_lensetrack", "LensetrackRegressionTests"
        else:
            module, cls = re.search(r"(\w+\.test_\w+)\.(\w+)\."+name+r"\b",workflow).groups()
        tree=ast.parse((ROOT/"rebuild"/(module.replace(".","/")+".py")).read_text(encoding="utf8"))
        if not any(isinstance(c,ast.ClassDef) and c.name==cls and
                   any(isinstance(m,ast.FunctionDef) and m.name==name for m in c.body)
                   for c in tree.body):
            raise ValueError(name)
    print("OK: 12 linked scenarios, 9 Django selectors, local documentation links. No business tests run.")


if __name__=="__main__":
    check()
