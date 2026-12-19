"""Local summary and compact test output. Never calls remote services."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action",choices=["brief","plan","short"])
    p.add_argument("args",nargs=argparse.REMAINDER)
    a = p.parse_args()
    if a.action == "short":
        if not a.args:
            p.error("Supply a trusted command")
        with tempfile.TemporaryFile() as log:
            r = subprocess.run(a.args,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
            size = log.tell()
            log.seek(max(0,size-8192))
            print(log.read().decode("utf8","replace")[-1200:])
            print("exit",r.returncode,"bytes",size)
            return r.returncode
    cfg = json.loads(Path(__file__).with_name("project.json").read_text(encoding="utf8"))
    if a.action == "plan":
        print("Review these checks before running:",cfg["checks"])
        return 0
    print("Profiles:",cfg["profiles"])
    print(subprocess.check_output(["git","status","-sb"],cwd=ROOT,encoding="utf8")[:900])
    if "osm" in cfg["profiles"]:
        path = ROOT/"docs/rebuild/STATUS.json"
        if path.is_file() and path.resolve().is_relative_to(ROOT):
            data = json.loads(path.read_text(encoding="utf8"))
            print("Next:",data.get("next_step") or data.get("next_task"))
            print("Check blockers and AGENTS.md before editing.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
