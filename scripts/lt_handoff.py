"""Read-only session handoff. The rebuild status remains authoritative."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs/rebuild"


def summary(data):
    tasks = {item["id"]: item for item in data["tasks"]}
    task = tasks[data["next_task"]]
    steps = {item["id"]: item for item in task.get("steps", [])}
    step = steps[data["next_step"]] if data.get("next_step") else task
    missing = [k for k in task.get("depends_on", []) if tasks[k]["status"] != "done"]
    missing += [k for k in step.get("depends_on_steps", []) if steps[k]["status"] != "done"]
    return {
        "updated": data["updated"], "current_task": data["current_task"],
        "next": step["id"], "status": step["status"], "work": data.get("next_work"),
        "open_dependencies": missing, "blockers": data["blockers"],
        "instructions": "docs/rebuild/lensetrack-audit/START_HERE.md",
        "warning": "Review ADRs and all gates. No activation authority."
    }


if __name__ == "__main__":
    state = json.loads((DOC / "STATUS.json").read_text(encoding="utf-8"))
    result = summary(state)
    print(json.dumps(result, ensure_ascii=True, indent=2))
    raise SystemExit(int(bool(result["open_dependencies"]) or result["status"] == "blocked"))
