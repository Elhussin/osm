"""Local, dependency-free developer tools. Does not execute commands from configuration."""
import argparse
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
CONFIG = ROOT / "tools/agentkit/project.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def context(state):
    tasks = {t["id"]: t for t in state["tasks"]}
    task = tasks[state["next_task"]]
    steps = {s["id"]: s for s in task.get("steps", [])}
    item = steps[state["next_step"]] if state.get("next_step") else task
    missing = [k for k in task.get("depends_on", []) if tasks[k]["status"] != "done"]
    missing += [k for k in item.get("depends_on_steps", []) if steps[k]["status"] != "done"]
    return dict(updated=state.get("updated"), current=state.get("current_task"),
                next=item["id"], title=item.get("title"), status=item["status"],
                work=state.get("next_work"), unmet=missing, blockers=state.get("blockers", []))


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode("utf8").strip()


def affected(paths, mapping, full):
    suites = set()
    for path in paths:
        matches = [v for k, v in mapping.items() if path.startswith(k)]
        if not matches:
            return full
        for group in matches:
            suites.update(group)
    return sorted(suites)


def compact(argv):
    start = time.monotonic()
    with tempfile.TemporaryFile() as log:
        result = subprocess.run(argv, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        size = log.tell()
        log.seek(max(0, size - 8192))
        lines = log.read().decode("utf8", "replace").splitlines()
    print("exit=%d bytes=%d seconds=%.2f" % (result.returncode, size, time.monotonic()-start))
    print("\n".join(lines[-(12 if result.returncode else 4):])[-1200:])
    return result.returncode


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["brief", "doctor", "plan", "measure", "short"])
    parser.add_argument("args", nargs=argparse.REMAINDER)
    opt = parser.parse_args()
    if opt.action == "short":
        if not opt.args:
            parser.error("supply a trusted local command directly after short")
        return compact(opt.args)
    cfg = read(CONFIG)
    if opt.action == "doctor":
        missing = []
        for name in cfg["required"] + cfg.get("optional", []):
            print(name, "available" if shutil.which(name) else "missing")
            if not shutil.which(name) and name in cfg["required"]:
                missing.append(name)
        return int(bool(missing))
    if opt.action == "plan":
        paths = opt.args or [p for cmd in (["diff","--no-renames","--name-only","-z","HEAD"],
                                         ["ls-files","--others","--exclude-standard","-z"])
                             for p in git(*cmd).split("\0") if p]
        print(json.dumps(dict(files=len(paths), checks=affected(paths,cfg["map"],cfg["full"]),
                              advisory=True)))
        return 0
    info = context(read(ROOT / cfg["state"]))
    info["branch"] = git("branch","--show-current")
    info["read"] = cfg.get("read", [])
    summary = json.dumps(info, ensure_ascii=False, indent=2)
    if opt.action == "measure":
        print("reference_chars", sum(len((ROOT / p).read_text(encoding="utf8")) for p in cfg["baseline"]))
        print("brief_chars",len(summary), "characters only, not token usage")
    else:
        print(summary)
    return int(bool(info["unmet"]) or info["status"] == "blocked")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        print(error, file=sys.stderr)
        sys.exit(2)
