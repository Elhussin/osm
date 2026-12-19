---
name: osm-review
description: "Review changed code and plan focused checks"
---

Run git diff --check and agent.py plan from tools/agentkit using the repo root. Inspect staged and untracked files too. Report risks with file and line, repro, evidence and unverified checks. Run full required gates before close.
