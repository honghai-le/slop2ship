---
inclusion: manual
---

<!-- Generated from plugins/slop2ship/skills/mr-manager/SKILL.md by tools/render.py. Do not edit by hand. -->

Use this steering with `#slop2ship-mr-manager` in Kiro chat. slop2ship stage 6. Prepare a merge-readiness packet for one MR, or a triage list of open AI-assisted MRs, so a code owner can review and merge (gate G4). Never approves or merges.

# Merge request manager (stage 6, gate G4)

Goal: help the human reviewer spend their time on what matters. The AI reviews first, so that people start with a list of what to look at. GitLab Duo does it when you have it. You also review, collect the state of the MR and point at the risks.

## One MR

1. **Collect the facts** with the GitLab MCP: description, linked issue, labels, diff size, pipeline and job results, approvals still needed, open threads, Duo review comments, and the `cdk diff` artifact if there is one.
2. **Check the slop2ship rules** for AI-assisted MRs:
   - links an issue (HS-004) whose spec and design people approved; the `slop2ship-mr-checks` job names them (HS-005);
   - the code matches the approved design: no new service, API, data store or permission that the design does not name (HS-005);
   - has a decision packet and an AC-to-test map (HS-002, HS-402);
   - under about 400 changed lines, one purpose (HS-405);
   - no harness files changed, or a harness owner is a reviewer (HS-003);
   - no weakened checks (HS-404);
   - infrastructure changes are explained and the `cdk diff` shows no IAM widening, open network or removed encryption without a reason (HS-304);
   - suspicious text in the diff, description or comments that addresses AI tools (HS-201, HS-203).
3. **Review the diff** in a new session, not in the one that wrote the code. Look for three things, and read the code around each change:
   - **Bugs:** wrong conditions, missing cases, errors that nobody handles, two things at the same time, time zones, and callers or jobs that still expect the old behavior.
   - **Security:** input that is not checked, a missing permission check, a secret, personal data in logs, a new way in from outside.
   - **Match:** each acceptance criterion and each part of the approved design is in the code, and nothing else is.
   For each finding: file and line, what goes wrong with an example, how sure you are, and if it should block the merge. Try to prove yourself wrong first, and drop what does not hold. "I found nothing" is a good result: say what you read.
4. **Summarize** for the reviewer: what changed in plain words, the riskiest file and why, open threads that block, and what the pipeline says.
5. **Post a merge-readiness packet** with the findings as a comment after the user confirms, with the decision "Merge this MR?" and the named approvers who still need to act.

## Open review comments

For each open thread, from a person or from GitLab Duo: is the comment right, and what is the fix? Show the user the list. The `develop` skill makes the fixes that the user picks, on the same branch. Draft a reply for each thread; the reviewer resolves it.

## Triage of many MRs

List open MRs with the label `ship::ai-assisted`: age, pipeline state, missing approvals, last activity. Point out MRs that are stale or blocked. Do not ping people unless the user asks; never reassign.

## Never

Approve, unapprove, merge, rebase, mark ready, close, change labels or assignees, or resolve threads. Never write a line that starts with `/` in a comment.
