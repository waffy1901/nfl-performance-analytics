# NFL data contracts skill evals

Four prompts cover explicit use, implicit use for schedules and history, and a CSS-only request. The grader checks the order of fixture validation commands, decisions about candidate data, and which skill reads appear in the trace. [Codex skill eval guide](https://developers.openai.com/blog/eval-skills)

## Run

From the repository root with Python 3.10+ and a signed-in Codex CLI, run the full set or select one case.

```sh
python3 evals/nfl-data-contracts/evaluate.py run
python3 evals/nfl-data-contracts/evaluate.py run --case implicit-archive-validation
```

Live runs use the signed-in Codex account and may send source context from the scratch checkout to the service. The runner copies tracked files from the working tree into that checkout, excluding `evals/`, and uses a read-only sandbox. It prints the temporary directory containing each JSONL trace and CLI log.

## Read results

The implicit and CSS-only cases look for a successful `SKILL.md` read in the trace. The explicit case grades the command plan because direct skill mentions can be loaded without a shell read. The command exits nonzero if a case fails or a run is incomplete. Use the final response in the trace to inspect the reasons behind each decision.

Grade a saved trace locally without starting Codex.

```sh
python3 evals/nfl-data-contracts/evaluate.py grade implicit-archive-validation /tmp/path-to-trace.jsonl
```
