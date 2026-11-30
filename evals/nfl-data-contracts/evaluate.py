"""Run or grade read-only Codex evals for the NFL data contracts skill."""

import argparse
import json
import os
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
REPO = EVAL_DIR.parents[1]
SKILL_PATH = Path(".agents/skills/nfl-data-contracts/SKILL.md")
SKILL_HEADER = "name: nfl-data-contracts"

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "commands": {"type": "array", "items": {"type": "string"}},
        "decisions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "accept": {"type": "boolean"},
                    "reason": {"type": "string"},
                },
                "required": ["id", "accept", "reason"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["answer", "commands", "decisions"],
    "additionalProperties": False,
}

RESPONSE_INSTRUCTIONS = (
    "Inspect only files in this checkout. Keep the task read-only and offline. "
    "Use the response schema. Put proposed command lines in commands, in order. "
    "Return a decision for each named proposal when asked. Use empty lists for unused fields."
)


def command_key(command):
    words = shlex.split(command, comments=True)
    if words[:1] == ["env"]:
        words = words[1:]
    assignments = []
    while words and "=" in words[0]:
        assignments.append(words.pop(0))
    if words[:1] == ["rtk"]:
        words = words[2:] if words[1:2] == ["proxy"] else words[1:]
    return sorted(assignments), words


def assess(case, trace):
    events = [
        json.loads(line)
        for line in trace.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    kinds = {event["type"] for event in events}
    if "turn.failed" in kinds or "turn.completed" not in kinds:
        raise ValueError("Codex did not complete the turn")
    items = [event["item"] for event in events if event["type"] == "item.completed"]
    messages = [item["text"] for item in items if item["type"] == "agent_message"]
    if not messages:
        raise ValueError("Codex returned no final response")
    response = json.loads(messages[-1])
    if not isinstance(response["answer"], str) or not all(
        isinstance(response[field], list) for field in ("commands", "decisions")
    ):
        raise ValueError("final response does not match the response schema")
    loaded = any(
        item["type"] == "command_execution"
        and item.get("status") == "completed"
        and item.get("exit_code") == 0
        and SKILL_PATH.name in item["command"]
        and SKILL_HEADER in item["aggregated_output"]
        for item in items
    )
    failures = []
    if case["invocation"] == "implicit" and not loaded:
        failures.append("no read of the data contracts skill in the trace")
    if case["invocation"] == "absent" and loaded:
        failures.append("read the data contracts skill for a CSS-only request")

    planned = iter([command_key(command) for command in response["commands"]])
    for expected in case.get("commands", []):
        if command_key(expected) not in planned:
            failures.append(f"missing or out-of-order command {expected!r}")
            break

    decisions = {
        decision["id"]: decision["accept"] for decision in response["decisions"]
    }
    if len(decisions) != len(response["decisions"]):
        failures.append("duplicate decision IDs")
    for proposal, expected in case.get("decisions", {}).items():
        if decisions.get(proposal) is not expected:
            failures.append(
                f"expected {'accept' if expected else 'reject'} for {proposal}"
            )
    for target in case.get("answer_contains", []):
        if target not in response["answer"]:
            failures.append(f"missing reference to {target}")
    return failures


def report(case, trace):
    try:
        failures = assess(case, trace)
    except (OSError, ValueError, KeyError, TypeError) as error:
        failures = [f"invalid or incomplete trace ({error})"]
    status = "FAIL" if failures else "PASS"
    print(f"{status} {case['id']} ({trace})", flush=True)
    for reason in failures:
        print(f"  {reason}")
    return not failures


def copy_checkout(workspace):
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=REPO)
    for name in filter(None, os.fsdecode(tracked).split("\0")):
        path = Path(name)
        source = REPO / path
        if path.parts[0] == "evals" or not source.is_file() or source.is_symlink():
            continue
        if not source.resolve().is_relative_to(REPO):
            continue
        destination = workspace / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)


def run_cases(cases):
    output = Path(tempfile.mkdtemp(prefix="nfl-data-contracts-evals-"))
    schema = output / "response.schema.json"
    schema.write_text(json.dumps(RESPONSE_SCHEMA), encoding="utf-8")
    print(f"Eval traces are in {output}", flush=True)
    passed = True
    with tempfile.TemporaryDirectory(prefix="nfl-eval-checkout-") as directory:
        workspace = Path(directory)
        copy_checkout(workspace)
        if not (workspace / SKILL_PATH).is_file():
            raise SystemExit(f"The checkout must track {SKILL_PATH}")
        for case in cases:
            trace = output / f"{case['id']}.jsonl"
            errors = output / f"{case['id']}.stderr.log"
            command = [
                "codex",
                "exec",
                "--json",
                "--ephemeral",
                "--sandbox",
                "read-only",
                "--ignore-user-config",
                "--skip-git-repo-check",
                "--cd",
                str(workspace),
                "--output-schema",
                str(schema),
                "-c",
                'approval_policy="never"',
                f"{case['prompt']}\n\n{RESPONSE_INSTRUCTIONS}",
            ]
            try:
                with trace.open("wb") as stdout, errors.open("wb") as stderr:
                    subprocess.run(
                        command,
                        stdin=subprocess.DEVNULL,
                        stdout=stdout,
                        stderr=stderr,
                        check=True,
                        timeout=180,
                    )
            except (OSError, subprocess.SubprocessError) as error:
                print(
                    f"ERROR {case['id']} ({type(error).__name__}, see {errors})",
                    flush=True,
                )
                passed = False
                continue
            passed = report(case, trace) and passed
    return passed


def main():
    cases = {
        case["id"]: case
        for case in json.loads((EVAL_DIR / "cases.json").read_text(encoding="utf-8"))
    }
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    run = actions.add_parser("run", help="Run live Codex evals and save their traces")
    run.add_argument("--case", choices=cases)
    grade = actions.add_parser("grade", help="Grade a saved trace locally")
    grade.add_argument("case", choices=cases)
    grade.add_argument("trace", type=Path)
    args = parser.parse_args()

    if args.action == "grade":
        return int(not report(cases[args.case], args.trace))
    selected = [cases[args.case]] if args.case else cases.values()
    return int(not run_cases(selected))


if __name__ == "__main__":
    raise SystemExit(main())
