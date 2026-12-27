#!/usr/bin/env python3
"""Is this build accepted by the user? Runs in GitLab CI, before anything reaches production (HS-605).

    python3 check_uat.py --uat-environment uat --environment production [--ai-account ai-bot]

It stops the job unless

* the same commit was deployed to the UAT environment, so production gets what people tried;
* every merge request since the last production deployment links an issue, and the product
  owner accepted that issue: ``status::approved`` in ``phase::uat``, set by a person who is not
  the author, after the change was deployed to the UAT environment.

For an emergency, a person who is not the author adds the label ``ship-override-HS-605`` to the
merge request. GitLab keeps the name.

Going back to an older build brings no new change, so it passes. The first production deployment
has nothing to compare with: then only the first point is checked, and the output says so.

Needs SLOP2SHIP_READ_API_TOKEN (``read_api``). Exit codes: 0 accepted, 1 not accepted or not
readable. It only reads. Standard library only.
"""
from __future__ import annotations

import argparse
import os
import sys
import urllib.parse
from typing import Any, Dict, List, Optional, Sequence, Set

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board  # noqa: E402
from board import parse_time  # noqa: E402
from check_mr import Api, issue_refs, label_adder, project_ref  # noqa: E402

OVERRIDE = board.OVERRIDE_PREFIX + "HS-605"


def deployments(api: Api, project: str, one_page: bool = False, **query: str) -> List[Dict[str, Any]]:
    params = urllib.parse.urlencode(dict({"status": "success", "sort": "desc", "per_page": "100"}, **query))
    return api.get("projects/%s/deployments?%s" % (project_ref(project), params), one_page) or []


def finished(deployment: Dict[str, Any]) -> str:
    return (deployment.get("deployable") or {}).get("finished_at") or deployment.get("updated_at") or deployment["created_at"]


def overridden_by(api: Api, project: str, mr: Dict[str, Any], ai_accounts: Set[str]) -> Optional[str]:
    if OVERRIDE not in (mr.get("labels") or []):
        return None
    events = api.get("projects/%s/merge_requests/%s/resource_label_events?per_page=100" % (project_ref(project), mr["iid"]))
    who = label_adder(events or [], OVERRIDE)
    author = ((mr.get("author") or {}).get("username") or "").lower()
    return who if who and who.lower() != author and who.lower() not in ai_accounts else None


def check_issue(api: Api, kanban: board.Board, project: str, iid: str, mr: Dict[str, Any], tried_from: str,
                ai_accounts: Set[str]) -> List[str]:
    """What is missing on this issue."""
    path = "projects/%s/issues/%s" % (project_ref(project), iid)
    issue = api.get(path)
    events = api.get(path + "/resource_label_events?per_page=100") or []
    author = (mr.get("author") or {}).get("username") or ""
    _, missing = kanban.check(events, issue.get("labels") or [], ai_accounts, author, after_merge=True)
    if missing:
        return missing
    history = kanban.replay(events, ai_accounts)
    return ["%s: @%s accepted it before this change was in the UAT environment" % (gate["id"], history.approvals[gate["phase"]].who)
            for gate in kanban.gates if gate.get("after_merge")
            and parse_time(history.approvals[gate["phase"]].at) < parse_time(tried_from)]


def check(api: Api, kanban: board.Board, project_id: str, project_path: str, sha: str, uat: str, production: str,
          ai_accounts: Set[str]) -> List[str]:
    """Prints what it found and returns what is missing."""
    before = deployments(api, project_id, one_page=True, environment=production, order_by="id", per_page="1")
    commits: Optional[List[Dict[str, Any]]] = None
    since: Dict[str, str] = {}
    if before:
        diff = api.get("projects/%s/repository/compare?%s" % (project_ref(project_id), urllib.parse.urlencode(
            {"from": before[0]["sha"], "to": sha})))
        commits = diff.get("commits") or []
        if diff.get("compare_timeout"):
            return ["GitLab could not compare this build with the last one in %s" % production]
        if not commits:
            print("nothing new since the last deployment to %s" % production)
            return []
        since = {"updated_after": before[0]["created_at"]}
    tried = deployments(api, project_id, environment=uat, order_by="updated_at", **since)
    missing: List[str] = []
    if any(d.get("sha") == sha for d in tried):
        print("same build: commit %s was deployed to %s" % (sha[:12], uat))
    else:
        missing.append("commit %s was never deployed to %s, so nobody could try this build" % (sha[:12], uat))
    if commits is None:
        print("note: first deployment to %s. A person checks by hand that every change was accepted" % production)
        return missing
    merged: Dict[int, Dict[str, Any]] = {}
    for commit in commits:
        for mr in api.get("projects/%s/repository/commits/%s/merge_requests?per_page=100" % (project_ref(project_id), commit["id"])) or []:
            if mr.get("state") == "merged":
                merged[mr["iid"]] = mr
    if not merged:
        missing.append("no merge request belongs to the new commits")
    for iid, mr in sorted(merged.items()):
        who = overridden_by(api, project_id, mr, ai_accounts)
        if who:
            print("!%s: @%s accepted the risk with %s" % (iid, who, OVERRIDE))
            continue
        with_change = [finished(d) for d in tried if parse_time(d["created_at"]) >= parse_time(mr["merged_at"])]
        refs = issue_refs(mr.get("description") or "", project_path)
        if not refs:
            missing.append("!%s links no issue, so nobody accepted it" % iid)
        elif not with_change:
            missing.append("!%s was not deployed to %s after its merge" % (iid, uat))
        for project, issue in refs if with_change else []:
            problems = check_issue(api, kanban, project, issue, mr, min(with_change, key=parse_time), ai_accounts)
            missing += ["!%s %s#%s %s" % (iid, project, issue, p) for p in problems]
            if not problems:
                print("!%s %s#%s accepted" % (iid, project, issue))
    return missing


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("--uat-environment", required=True)
    p.add_argument("--environment", default=os.environ.get("CI_ENVIRONMENT_NAME", "production"), help="the production environment")
    p.add_argument("--labels", help="labels.json (default: the slop2ship board labels)")
    p.add_argument("--ai-account", action="append",
                   default=[a for a in os.environ.get("SLOP2SHIP_AI_ACCOUNTS", "").split(",") if a])
    args = p.parse_args(argv)
    env = os.environ
    token, base = env.get("SLOP2SHIP_READ_API_TOKEN", ""), env.get("CI_API_V4_URL", "")
    try:
        if not token or not base:
            raise RuntimeError("set the CI/CD variable SLOP2SHIP_READ_API_TOKEN (read_api)")
        missing = check(Api(base, token), board.load(args.labels), env["CI_PROJECT_ID"], env["CI_PROJECT_PATH"], env["CI_COMMIT_SHA"],
                        args.uat_environment, args.environment, {a.strip().lower() for a in args.ai_account if a.strip()})
    except Exception as exc:  # noqa: BLE001 - fail closed with a readable reason
        missing = ["the check failed (%s: %s)" % (type(exc).__name__, exc)]
    for line in missing:
        print("BLOCK HS-605  " + line)
    print("slop2ship: %s" % ("not accepted, so nothing was deployed" if missing else "the user acceptance test is done"))
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
