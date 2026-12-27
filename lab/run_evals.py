#!/usr/bin/env python3
"""Test the AI setup on work that is already finished: does a change to it help?

    python3 lab/run_evals.py run --repo ../my-app --cases lab/evals --setup today -- claude -p {task}
    python3 lab/run_evals.py run --repo ../my-app --cases lab/evals --setup new-skill -- claude -p {task}
    python3 lab/run_evals.py compare today new-skill

One case is one finished issue: the commit before the work ("start"), the text of the task, and the
commit with the accepted result ("solution"). The AI gets the code of "start" as a new repository with
one commit, so the solution is not in its history. After it stops, the tests of the solution are copied in
and the check runs.

``run`` writes one line for each run to lab/evals/results/<setup>.jsonl. ``compare`` shows both setups
next to each other. Exit code 1 means that a case got worse. It measures; the harness owners decide (G6).

The check runs code that an AI wrote. Use "ship-sandbox" in it, as in the example. The AI command runs with
your own settings, so the guard works as usual. It costs tokens: start with one case. Standard library only.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import time
from typing import Any, Dict, List, Optional, Sequence

LAB = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(LAB, "evals", "results")
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,60}")


class EvalError(Exception):
    pass


def load_cases(folder: str) -> List[Dict[str, Any]]:
    problems: List[str] = []
    cases = []
    for name in sorted(n for n in os.listdir(folder) if n.endswith(".json")):
        with open(os.path.join(folder, name), "r", encoding="utf-8") as f:
            case = json.load(f)
        if case.get("id") != name[:-5] or not NAME.fullmatch(name[:-5]):
            problems.append("%s: id must be the file name, with a-z, 0-9 and -" % name)
        for key in ("task", "start", "solution"):
            if not isinstance(case.get(key), str) or not case[key].strip() or case[key].startswith("-"):
                problems.append("%s: needs %s" % (name, key))
        for key in ("test_files", "check"):
            if not case.get(key) or not isinstance(case[key], list) or not all(isinstance(v, str) and v for v in case[key]):
                problems.append("%s: %s must be a list of texts" % (name, key))
        cases.append(case)
    if not cases:
        problems.append("no cases in %s" % folder)
    if problems:
        raise EvalError("\n".join(problems))
    return cases


def git(folder: str, *args: str) -> bytes:
    done = subprocess.run(["git", "-c", "user.name=evals", "-c", "user.email=evals@example.invalid", "-c", "commit.gpgsign=false", *args],
                          cwd=folder, capture_output=True)
    if done.returncode:
        raise EvalError("git %s: %s" % (args[0], done.stderr.decode("utf-8", "replace").strip()))
    return done.stdout


def export(repo: str, commit: str, target: str, paths: Sequence[str] = ()) -> None:
    with tarfile.open(fileobj=io.BytesIO(git(repo, "archive", "--format=tar", commit, "--", *paths))) as tar:
        if hasattr(tarfile, "data_filter"):
            tar.extractall(target, filter="data")
        else:
            tar.extractall(target)


def finish(command: List[str], folder: str, minutes: float) -> str:
    """"" when the command worked, or why it did not."""
    try:
        done = subprocess.run(command, cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, timeout=minutes * 60)
    except subprocess.TimeoutExpired:
        return "stopped after %g minutes" % minutes
    except OSError as exc:
        raise EvalError("%s: %s" % (command[0], exc.strerror))
    if done.returncode == 0:
        return ""
    return "exit code %d: %s" % (done.returncode, (done.stdout + done.stderr).decode("utf-8", "replace").strip()[-400:])


def run_case(repo: str, case: Dict[str, Any], agent: Sequence[str], minutes: float) -> Dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="slop2ship-eval-") as base:
        folder = os.path.join(base, "project")
        os.mkdir(folder)
        export(repo, case["start"], folder)
        git(folder, "init", "-q")
        git(folder, "add", "-A", "-f")
        git(folder, "commit", "-q", "-m", "start")
        first = git(folder, "rev-parse", "HEAD").decode().strip()
        started = time.monotonic()
        stopped = finish([word.replace("{task}", case["task"]) for word in agent], folder, minutes)
        seconds = round(time.monotonic() - started, 1)
        git(folder, "add", "-A")
        rows = [line.split("\t") for line in git(folder, "diff", "--cached", "--numstat", first).decode("utf-8", "replace").splitlines()]
        lines = sum(int(n) for row in rows for n in row[:2] if n.isdigit())
        export(repo, case["solution"], folder, case["test_files"])
        failed = finish(case["check"], folder, minutes)
    return {"case": case["id"], "passed": not failed and bool(rows), "why": failed or ("" if rows else "the AI changed nothing"),
            "agent": stopped or "ok", "seconds": seconds, "changed_files": len(rows), "changed_lines": lines}


def read_results(setup: str) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {}
    with open(os.path.join(RESULTS, setup + ".jsonl"), "r", encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            out.setdefault(row["case"], []).append(row)
    return out


def compare(before: str, after: str) -> int:
    old, new = read_results(before), read_results(after)
    both = sorted(set(old) & set(new))
    if not both:
        raise EvalError("the two setups have no case in common")

    def rate(rows: List[Dict[str, Any]]) -> float:
        return sum(r["passed"] for r in rows) / len(rows)

    def average(results: Dict[str, List[Dict[str, Any]]], key: str) -> float:
        rows = [r for case in both for r in results[case]]
        return sum(r[key] for r in rows) / len(rows)

    print("| Case | %s | %s | |\n| --- | --- | --- | --- |" % (before, after))
    worse = 0
    for case in both:
        a, b = rate(old[case]), rate(new[case])
        worse += b < a
        print("| %s | %d of %d | %d of %d | %s |" % (case, sum(r["passed"] for r in old[case]), len(old[case]), sum(r["passed"] for r in new[case]),
                                                 len(new[case]), "**worse**" if b < a else "better" if b > a else ""))
    for text, key in (("Passed", "passed"), ("Seconds", "seconds"), ("Changed lines", "changed_lines")):
        factor = 100 if key == "passed" else 1
        unit = "%" if key == "passed" else ""
        print("\n%s: %.0f%s -> %.0f%s" % (text, average(old, key) * factor, unit, average(new, key) * factor, unit), end="")
    print("\n\n%d cases. %s" % (len(both), "%d got worse. Look at them before you keep the change." % worse if worse else "None got worse."))
    if len(both) < 20 or min(len(rows) for case in both for rows in (old[case], new[case])) < 2:
        print("The same setup can pass once and fail once. Trust a difference only with about 20 cases and more than one run each.")
    skipped = sorted(set(old) ^ set(new))
    if skipped:
        print("Only in one of the two, so not compared: " + ", ".join(skipped))
    return 1 if worse else 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    words = list(sys.argv[1:] if argv is None else argv)
    cut = words.index("--") if "--" in words else len(words)
    agent = words[cut + 1:]
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    sub = p.add_subparsers(dest="mode", required=True)
    r = sub.add_parser("run", help="run every case with one setup")
    r.add_argument("--repo", required=True, help="a clone that has the start and solution commits")
    r.add_argument("--cases", required=True, help="folder with the case files")
    r.add_argument("--setup", required=True, help="a name for the setup you test")
    r.add_argument("--only", action="append", help="id of a case (repeatable)")
    r.add_argument("--runs", type=int, default=1)
    r.add_argument("--minutes", type=float, default=30)
    c = sub.add_parser("compare", help="compare two setups")
    c.add_argument("before")
    c.add_argument("after")
    args = p.parse_args(words[:cut])
    try:
        if not all(NAME.fullmatch(n) for n in ([args.setup] if args.mode == "run" else [args.before, args.after])):
            raise EvalError("the name of a setup has a-z, 0-9 and -")
        if args.mode == "compare":
            return compare(args.before, args.after)
        if not any("{task}" in word for word in agent):
            raise EvalError("give the AI command after --, with {task} where the text goes")
        os.makedirs(RESULTS, exist_ok=True)
        for case in load_cases(args.cases):
            if args.only and case["id"] not in args.only:
                continue
            for _ in range(args.runs):
                row = run_case(os.path.abspath(args.repo), case, agent, args.minutes)
                with open(os.path.join(RESULTS, args.setup + ".jsonl"), "a", encoding="utf-8", newline="\n") as f:
                    f.write(json.dumps(row, sort_keys=True) + "\n")
                print("%s  %s  %s" % ("pass" if row["passed"] else "FAIL", case["id"], row["why"].splitlines()[-1] if row["why"] else ""))
    except (EvalError, OSError, ValueError) as exc:
        print("run_evals: %s" % exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
