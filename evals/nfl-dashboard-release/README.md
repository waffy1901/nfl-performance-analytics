# NFL dashboard release skill evals

Five cases cover mode selection, ambiguous uploads, production verification, both transitions in the recorded rollback drill, and a CSS-only request. The grader checks structured decisions and readback values. Implicit and CSS-only cases also check whether Codex read the release skill. [Recorded drill](../../docs/releases.md#november-29-2026-drill)

## Run

From the repository root with Python 3.10+ and a signed-in Codex CLI, run all cases or select one.

```sh
python3 evals/skill_eval.py nfl-dashboard-release run
python3 evals/skill_eval.py nfl-dashboard-release run --case recorded-paired-rollback
```

The runner copies tracked files from the working tree into a read-only scratch checkout and excludes `evals/`. Cases use recorded or hypothetical observations and propose commands without executing them. The Codex service may receive source context from the scratch checkout. The runner prints the directory containing each JSONL trace and CLI log and exits nonzero for a failed or incomplete case.

Grade a saved trace locally without starting Codex.

```sh
python3 evals/skill_eval.py nfl-dashboard-release grade recorded-paired-rollback /tmp/path-to-trace.jsonl
```
