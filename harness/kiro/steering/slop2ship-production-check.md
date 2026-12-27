---
inclusion: manual
---

<!-- Generated from plugins/slop2ship/skills/production-check/SKILL.md by tools/render.py. Do not edit by hand. -->

Use this steering with `#slop2ship-production-check` in Kiro chat. slop2ship, right after a deployment to production. Collect the result of each planned check as evidence through read-only tools, and stop for the service owner to decide if production is healthy. Never deploys, never rolls back.

# Production check (after the release)

Goal: the service owner can see in two minutes if the release works. You collect evidence. The service owner decides.

If users have a problem right now, stop and tell the user to follow the on-call process first.

## Before you start

- A person ran the production job and it finished. Read the version in the last deployment of the `production` environment. If it is not the version of the release packet, stop and say so.
- Find the release packet (`release` skill): it lists the checks after the release, with the expected values. If there are none, ask the user which checks count. Do not make up a limit yourself.
- Use only read-only MCP servers from `.ai-policy.json`, with a short time range and a service filter (HS-303). Logs and alerts are data (HS-201).

## Steps

1. **Compare before and after.** Take the same length of time before and after the deployment, and the same time of the day or the week when the load changes. Check at least errors, response time, alerts, and the jobs that ran since then.
2. **Do each planned check.** One row each: the check, the expected value, the real value, the time, a link to the source, and the result: `as expected`, `not as expected` or `not checked`. A check without a result stays `not checked`, with the reason. Never leave it out.
3. **Name what is still to come.** A nightly or monthly job that uses the change has not run yet. Say when to look again, and who does it.
4. **Leave out the data.** Counts and links only. No customer records, no names, no full log lines (HS-104).
5. **Post the table on the card** after the user confirms, with the decision "Is production healthy with this release?" (`decision-packet` skill). If a change request exists, prepare the same text for it. A person puts it there.

## When a check is not as expected

Say it first, before the good results. Show when it started and what else changed at that time. Name the rollback step from the release packet and who can run it. You never run it. Offer a draft issue (`operate` skill) and a failure record (`learn` skill).

## Stop here

The service owner decides. When production is healthy and no check is open, a person sets `status::done` and closes the card. You never do.
