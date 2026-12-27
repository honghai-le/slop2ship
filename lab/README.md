# slop2ship lab

Three tools that show what to improve. People decide.

- **What is slow?** `find_bottleneck.py` finds the step where work waits, and shows causes to check and what helps. See `docs/bottleneck.md`.
- **What fails?** Failure records with human feedback, a report, and decisions by the harness owners. See `docs/improvement-loop.md`.
- **Does a change help?** `run_evals.py` runs the AI again on finished issues, before and after the change.

| Path | What |
| --- | --- |
| `find_bottleneck.py` | Reads a table with dates and names the bottleneck |
| `bottlenecks.json` | Causes, checks and fixes for each stage. Add your own by MR |
| `examples/work-items.csv` | An example table with made-up data |
| `schema/failure-record.schema.json` | The record format |
| `records/<yyyy>/<yyyy-mm-dd>-<short-name>.json` | One file per failure, added by MR |
| `examples/2026/` | A complete, valid failure record |
| `templates/lesson.md` | A knowledge page for a decided lesson |
| `run_evals.py`, `evals/` | Test the AI setup on finished issues |
| `classify_failures.py` | `--check` (CI gate) and `--report` |

```bash
python3 lab/find_bottleneck.py lab/examples/work-items.csv --map "code review=review"
python3 lab/classify_failures.py --check
python3 lab/classify_failures.py --report --days 90 --min-count 3
python3 -m unittest discover -s lab/tests
```

## Does a change to the setup help?

A new skill, rule or model can make some work better and other work worse. So test it on work that is already finished:

1. Choose about 20 finished issues of different kinds. For each one, write a file like `evals/example-login-limit.json`: the task, the commit
   before the work, the commit with the accepted result, its test files, and the check. Do this in your own copy, not in a public one.
2. Run them with the setup of today, then with the new one, two times or more each:

   ```bash
   python3 lab/run_evals.py run --repo ../my-app --cases lab/evals --setup today --runs 2 -- claude -p {task}
   python3 lab/run_evals.py run --repo ../my-app --cases lab/evals --setup new-skill --runs 2 -- claude -p {task}
   python3 lab/run_evals.py compare today new-skill
   ```

3. Read the cases that got worse. The harness owners decide (G6).

The AI starts from the old code in a new repository without the later history, so the solution is not next to it. The tests of the accepted result
decide. They can be too strict: another good solution can fail them, so read a failure before you count it. Every run costs tokens.
Start with one case. The first run needs a command that works without questions, for example with the edit permission already given.

## Rules `--check` enforces beyond the schema

- The file name matches the id, the id starts with the date, and the file is in its year folder.
- Rule ids exist in `rulebook/rules.json`.
- A `confirmed` or `closed` record names the person who confirmed the cause (`category_confirmed_by`).
- A proposal other than `none` has `evidence`.
- `accepted`, `rejected` and `done` decisions name who decided and when; `done` links the MR.
- A `closed` record has a final decision; a `draft` record cannot be accepted.
- No secrets and no e-mail addresses anywhere in the record.

## Record lifecycle

1. `draft`: the AI (the `learn` skill) or a person wrote it.
2. `confirmed`: a person checked the facts and the cause.
3. `closed`: the harness owners decided (`rejected`, or `done` with the MR).
