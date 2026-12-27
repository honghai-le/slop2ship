---
inclusion: manual
---

<!-- Generated from plugins/slop2ship/skills/release/SKILL.md by tools/render.py. Do not edit by hand. -->

Use this steering with `#slop2ship-release` in Kiro chat. slop2ship stage 8. Prepare release notes, a risk summary, the cdk diff summary, post-deploy checks and a rollback plan, so a human can approve the deployment in a GitLab protected environment (gate G5).

# Release (stage 8, gate G5)

Goal: a release packet that lets an approver say yes or no to a deployment with confidence. The deployment itself is a manual GitLab job in a protected environment. Only a human approver can run it. You never deploy (HS-304, HS-601).

## Steps

1. **List what is in the release.** Merged MRs since the last release tag, with their issues. Mark which ones are AI-assisted, and who accepted each one in the user acceptance test. If one is not accepted, stop and say so: the production job refuses it (HS-605).
2. **Compare the versions.** One row for each repository or service in the release: the version in production now, the version that people accepted in UAT, the new version, and the changes in between. Stop when the new version is not the accepted one, or when a change has no issue.
3. **Read the release pipeline.** Open the `slop2ship-release-plan` job and its `cdk diff` artifact. The deploy job uses exactly the cloud assembly that this job made, so the diff is what will be deployed.
4. **Summarize the infrastructure change** from the diff in plain words: resources added, changed, replaced or deleted. Call out replacements and deletions of data stores, IAM changes, security group changes and anything that causes downtime.
5. **List the database migrations** in the release: what each one changes, how long it may lock a table, what it deletes (HS-604), its owner and its backout step (HS-603). The manual job `slop2ship-migrate-<environment>` runs them after a person approves. You never run one on staging or production (HS-306).
6. **Write the release notes** (HS-602): user-facing changes, risk, how to check that the release works, and the rollback step.
7. **Post-deploy checks:** the dashboards, log queries and smoke tests that show the release works, with the expected values. The `production-check` skill goes through this list.
8. **Rollback plan:** the exact steps, for example "run the deploy job of pipeline <id> again" for code, and the backout for each migration (HS-603). Say if a step cannot be undone. Say who tried the rollback in the UAT environment and when, or write `not tried`.
9. **Acceptance checks:** find the issue `Acceptance checks for #<issue>` of each feature. List who tried them in the UAT environment and the result. If they are missing, not tried, or older than the approval of the spec, say so clearly. Only a person can say that they passed.
10. **Draft the change request** when your company needs one, with the template `.gitlab/issue_templates/slop2ship-change-request.md`. A person puts it into the change system and gets it approved there. Write its number into the release packet.
11. **Post the release packet** on the release issue or MR after the user confirms, with the decision "Approve deployment to <environment>?".

## Stop here

The approvers of the protected environment approve the deployment in GitLab, then a human runs the manual jobs: first the migrations, then the deployment. GitLab records who approved and who ran it, and the job writes a release record to the audit bucket. After the deployment, the `production-check` skill collects the evidence that it works.
