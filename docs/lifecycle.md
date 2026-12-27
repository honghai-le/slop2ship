# Lifecycle: from intake to release

**Machines do the work that repeats. People make six decisions.** Between two decisions there is no other
approval: a person starts the AI, the AI writes, CI checks, and a bot moves the card.

```mermaid
flowchart LR
  A[1 Intake] -->|G1 accept| B[2 Analyze]
  B -->|G2 approve spec| X[3 Design]
  B -->|G2| T[Write test cases]
  B -->|G2| U[Write acceptance checks]
  X -->|G3 approve design| C[4 Develop]
  A -->|G1, short path| C
  C --> D[5 QA<br/>automatic]
  T --> D
  U -->|what to try| V
  D --> E[6 Merge request]
  E -->|G4 merge| V[7 User acceptance test]
  V -->|UAT accept| F[8 Release]
  V -->|not right| C
  F -->|G5 deploy| P[Production check]
  P -->|healthy| G[Operate]
  G -->|incident, alert, failed job| A
  G -->|failure + human feedback| H[Learn]
  H -->|G6 change the harness| A
```

Before the first stage, and again after each change, ask where work waits: [bottleneck.md](bottleneck.md).
Where these stages come from, and what we took from Microsoft, Meta, Anthropic and OpenAI: [stage-model.md](stage-model.md).

## Every stage on one page

| Stage | AI and machines do | Guardrail: what stops a mistake | Security: what stops an attack or a leak | Who decides |
| --- | --- | --- | --- | --- |
| **1 Intake** | Draft the issue, look for duplicates, suggest type and risk | Acceptance criteria that can be tested. AI cannot accept an issue (HS-001) | The request is data, not instructions (HS-201). `restricted` repositories are closed to AI (HS-103). No production records in issues (HS-104) | **G1** Product owner accepts the issue |
| **2 Analyze** (full path) | Read the code and the knowledge base, write the spec: *what* must be true | CI checks that a person approved the spec (HS-005) | MCP tools only read; a comment or a branch needs the user's OK. A person reviewed every tool (HS-301, HS-302). Production data needs a person's OK (HS-303) | **G2** Tech lead approves the spec |
| **3 Design** (full path) | Compare options, draw the data flow, plan tasks and tests: *how* it will work | The approver is not the author of the merge request. CI checks it (HS-005) | The design lists every entry point, permission and data flow, what an attacker could do and what stops them. AI may run `cdk diff`, never deploy (HS-304) | **G3** Architect or tech lead approves the design |
| **4 Develop** | Write tests and code, run `verify.sh` and a security check until both are clean, open a **draft** | The guard checks every command. AI works on `ai/` branches only and cannot change its own rules (HS-003) | Code runs in a container with no network, no keys and a time limit ([containment.md](containment.md)). The database is a test copy for one run, and its user cannot drop a table (HS-306). Secrets are blocked (HS-101) | No approval. The developer who asked reads the draft and marks it ready |
| **5 QA** | CI runs tests, secret scan, injection scan and the merge request checks. AI maps each acceptance criterion and each test case to a test | Skipped or weakened tests (HS-404) and migrations that delete data (HS-604) block the merge. The group's pipeline policy adds these jobs, so a project cannot remove them | The jobs have no deploy credentials. A secret in a file blocks the merge; a hidden instruction gives a warning | No approval. AI fixes a failed check. To accept it as it is, a person who is not the author adds an override label |
| **6 Merge request** | GitLab Duo reviews against the rulebook. AI sums up the change and the risks, and drafts fixes for review comments | Protected branch. The author and the committers cannot approve | GitLab Duo can only comment. With AWS CDK, `cdk diff` shows every permission and network change (HS-304) | **G4** Code owners review and merge |
| **7 User acceptance test** | Write what to try, in the words of the user. Write down the results that people report | Production stays closed until the product owner accepted each change, and it gets the same build that people tried (HS-605) | A separate environment with its own role. AI cannot accept. The author of the merge request cannot accept either | **UAT** Product owner accepts |
| **8 Release** | List the migrations, draft release notes, checks and rollback. With AWS CDK: build the plan and its `cdk diff` | Migrations run before the code, each in its own job. With AWS CDK, the job deploys exactly the plan that was reviewed (checksums) | The real database login and the deploy keys exist only in the approved job. With AWS: a short-lived role, no stored keys | **G5** Release approver approves the migrations and the deployment |
| **Production check** | Compare before and after the deployment, and collect the result of each planned check as evidence | A check without a result is shown as "not checked". It is never left out | Read-only connectors, short time range (HS-303). AI cannot deploy or roll back (HS-601) | Service owner. A person closes the card |
| **Operate** | Read incidents, alerts and failed jobs, group them, and draft an issue for each real problem | A person confirms every issue. It starts at stage 1 like any other request | The connectors only read. No production records in issues (HS-104). Logs are data, not instructions (HS-201) | **G1** Product owner accepts the issue |
| **Learn** | Write a failure record, suggest a cause and a change with evidence | AI cannot change the harness (HS-003). Each change says how to measure it | Alarms and the kill switch stop AI. Only a person turns it on again | **G6** Harness owners decide |

Each stage has one skill in Claude Code (`plugins/slop2ship`) and one steering file in Kiro (`harness/kiro/steering`)
with the same text. A person starts each one. Skills are advice. The guardrails in the table work without them.

## A graph, not a chain

A stage waits only when it needs the result of another one:

| Work | Needs | So it can run next to |
| --- | --- | --- |
| Design | The approved spec (G2) | Test cases, acceptance checks |
| **Test cases** | The approved spec (G2) | Design, Develop |
| **Acceptance checks** (what the product owner tries) | The approved spec (G2) | Everything until the user acceptance test |
| Develop | The approved design (G3) | Test cases, acceptance checks |
| QA of the merge request | The code and the test cases | |
| User acceptance test | The merge, the acceptance checks, and the build in the UAT environment | Development of the next change |
| Release | The acceptance by the product owner | |

**What may start from a draft.** Some work changes nothing and is cheap to correct, so it does not have to wait:

| Draft work | May start when | It counts only when |
| --- | --- | --- |
| Find what the request touches (read-only) | The request is there | It is part of the approved spec |
| Collect options for the design | There is a draft of the spec | It fits the approved spec, and a person approved the design |
| Draft test cases and acceptance checks (`status::in-progress`) | There is a draft of the spec | They were compared with the approved spec and set to `status::in-review` |

Production code is never on this list.

Develop still waits for the design. Code for a design that nobody approved is often written twice.

**How it works on the board.** The card stays on its main path. Test cases and acceptance checks are two small issues next to
it, with the labels `task::test-cases` and `task::acceptance-checks`. The `qa` skill writes them, in another session than the
code, so the AI does not test its own mistakes. They are for features; bugs, chores and spikes do not need them.

**When the spec changes.** What was written for the old spec can be wrong. slop2ship compares two times that GitLab recorded: the
last approval of the spec, and when the test cases were finished. If the approval is newer, the `flow` job sets them to `status::todo`
again, and CI warns in the merge request (HS-402). A new design does not make them old, because they do not depend on it.

**What slop2ship cannot see:** a spec or a design that is a file in the repository and changes after its approval, and whether it was
really another session that wrote the test cases. Missing or old test cases give a warning, not a block: the code owners decide.
No tool reads the results of the acceptance checks. CI checks only that the product owner accepted the change.

To change the graph, edit `tasks` in [`rulebook/labels.json`](../rulebook/labels.json): [board.md](board.md#use-your-own-names).

## Two paths, so that small work stays small

| Path | For | Decisions |
| --- | --- | --- |
| **Short** | `type::bug`, `type::chore` | G1 accept, G4 merge, UAT, G5 release |
| **Full** | `type::feature`, `type::spike` | G1, G2 spec, G3 design, G4, UAT, G5 |

If every change gets the same amount of review, review becomes the new bottleneck. But a small change is not
always a safe change, so the short path ends when:

- **the change touches a critical file.** The team lists them under `critical_paths` in the repository's `.ai-policy.json`,
  for example sign-in, payments, migrations and infrastructure. CI reads the list from the target branch, so a merge
  request cannot shorten it. The full path then applies, whatever the type;
- **a person asks for more.** Move the card to `phase::analyze` or `phase::design`, and that approval is needed.

AI cannot pick the short path by itself: a person must have set the type, or accepted the issue with it. Which types
take which path is your choice, in [`rulebook/labels.json`](../rulebook/labels.json).

## Gates

| Gate | Decision | Who | How GitLab enforces it |
| --- | --- | --- | --- |
| G1 | Accept an issue for AI work | Product owner | `status::approved` in `phase::intake` |
| G2 | Approve the spec (full path) | Tech lead | `status::approved` in `phase::analyze` |
| G3 | Approve the design (full path) | Architect or tech lead, not the author of the merge request | `status::approved` in `phase::design` |
| G4 | Merge | Code owners, not the author | Protected branch, code owner approval, approval policy |
| UAT | Accept the change after trying it | Product owner, not the author | `status::approved` in `phase::uat`; `check_uat.py` stops the production job without it |
| G5 | Run migrations and deploy | Release approvers | Protected environment with approval rules; manual jobs `slop2ship-migrate-…` and deploy |
| G6 | Change rules, CI or policies | Harness owners | CODEOWNERS on the harness repository; HS-003 |

For G1 to G3, the guard and the MCP proxy block agents from the label, and `check_mr.py` reads the issue's label
history in CI: an AI-assisted merge request cannot merge while one of these approvals is missing (HS-005).
[board.md](board.md) explains the labels and the exact rules.

**An approval belongs to one version.** Post the spec and the design as a comment that starts with `# Requirements: …` or `# Design: …`.
CI writes into its report which comment the person approved, with the SHA-256 of its text. It warns when that comment changed later or when a newer
one was posted. GitLab gives one time for edits and reactions, so an emoji on the comment gives the warning too.

## Handover: who does it, who follows up, where it goes back

Every handover has two directions. The names are roles, not job titles: one person can have several, and your team fills them in.

| Stage | Does the work | Decides | Follows up (a suggestion) | Unclear or wrong? It goes back to |
| --- | --- | --- | --- | --- |
| Intake | Analyst, with AI | Product owner (G1) | Analyst | The requester |
| Analyze | Analyst, with AI | Tech lead (G2) | Analyst | The requester, through the product owner |
| Design | Developer, with AI | Architect or tech lead (G3) | Tech lead | The analyst: `phase::analyze` |
| Develop | Developer, with AI | | Tech lead | The designer: `phase::design`, or the analyst: `phase::analyze` |
| QA | QA, with AI | | QA lead | The developer |
| Merge request | Developer | Code owners (G4) | The developer who asked | The developer |
| User acceptance test | Product owner, with checks that AI prepared | Product owner (UAT) | QA lead | A bug: the developer. A gap: the analyst. A new wish: a new card |
| Release | Release team | Release approvers (G5) | Release manager | The developer. A failed release also gets a failure record |
| Production check | On-call engineer, with AI | Service owner | On-call engineer | The release team: roll back, or a new card |
| Learn | Analyst, with AI | Harness owners (G6) | Delivery lead | The person who reported the failure |

- **One person follows up.** It is the assignee of the card, in every stage. This person does not have to do the work or to decide; they make sure
  that it does not stand still. The weekly `flow` report names them, and says **nobody** when a waiting card has no assignee.
- **Receiving is a step.** The next person reads the result first. If it is clear, they set `status::in-progress`. If not, they send it back.
- **Sending back is normal.** Ask one question, with two to four answers to choose from and a suggestion, and set `status::blocked`. The report lists these
  cards under "Sent back, waiting for an answer". If the spec or the design has to change, a person moves the card back, and it needs a new approval.
- **The answer goes into the issue,** the spec or the design, not only into a chat.

## Where the record lives

GitLab holds the record of the work: the card, the approved versions, the merge request, the tests and the acceptance. Many companies also have a
system for cases and one for changes. Then link both sides, and do not copy the whole text:

| Record | Where | The link |
| --- | --- | --- |
| The case of the requester | Your case system, for example Redmine or ServiceNow | Its number is in the issue ("Related") |
| Spec, design, code, tests, acceptance | GitLab | |
| Change request | Your change system, for example ServiceNow | The `release` skill drafts it, a person sends it. Its number is in the release packet |
| Evidence that production is healthy | The card, and the change request | The `production-check` skill prepares the text for both |
| Incidents | Your incident system | The `operate` skill names the incident number in the new issue |

The connectors only read, so a person writes into the other systems.

## The user acceptance test is its own step

It is separate from the build and from the release, because other people do it: the **product owner**, the person who asked for the work or speaks for
the users.

1. After the merge, the card goes to `phase::uat`. The pipeline puts the build into the UAT environment.
2. The `uat` skill writes what to try. The product owner tries it and sets `status::approved`, or sends it back.
3. The production job starts with `check_uat.py`. It stops unless **the same commit** ran in the UAT environment and **every** merge request since the last
   release was accepted there after its deployment.

**Build once.** The build of one pipeline goes to UAT and then to production, with checksums. Nothing is built again in between. With AWS CDK the `uat` and
`release` components do this. For another host, see the example in [`templates/repo/.gitlab-ci.yml`](../templates/repo/.gitlab-ci.yml).

**Limits.** CI knows that a person accepted, not how carefully they tried it. Settings that differ between the environments are not tested. A merge request
without an issue cannot be accepted, so it stops the release. For an emergency, a person who is not the author adds `ship-override-HS-605`.

## Who may decide

Each gate in [`rulebook/labels.json`](../rulebook/labels.json) has a `role` and a list `approvers`. Fill in GitLab usernames, and only their approval counts:

```json
{"id": "UAT", "phase": "phase::uat", "role": "Product owner", "approvers": ["user-one", "user-two"]}
```

An empty list means any person, but never an AI account. Do this in your own copy, not in a public one: usernames are personal data. For the merge (G4) use
`CODEOWNERS`, and for the release (G5) the approvers of the protected environment (`harden-project.sh --approver-group-id`).

To use another name than "product owner", replace the words in `rulebook/labels.json`, `docs/` and `plugins/slop2ship/skills/`, then run `python3 tools/render.py`.

## The work that no person does by hand

| Before | Now |
| --- | --- |
| Drag the card after each decision, reset its status | The `flow` job moves it. One decision is one click |
| Drag the card when the draft is ready, when CI passes, when it merges | The `flow` job follows the merge request |
| Ask around who has to do what | The weekly `flow` report: what waits, for how long, who follows up, and where the bottleneck is |
| Write the issue, spec, design, test map, release notes and rollback plan from zero | AI drafts them. A person changes and decides |
| Run the tests again and again, read long CI logs | AI runs `verify.sh` until it passes, and explains a failed job |
| Compare a merge request with the checklist | `check_mr.py` and GitLab Duo do it before a person looks |
| Copy approvals into an audit file | The daily `decision-export` job |

## The design review

A wrong design costs an hour to fix in a document and a week to fix in code. The AI writes the design and fills in
the checklist; people question it.

| Outcome | What the reviewer does on the board |
| --- | --- |
| Approved | Sets `status::approved` |
| Changes needed | Comments and sets `status::in-progress` |
| Wrong problem | Moves the card back to `phase::analyze`; the spec needs a new approval too |

- **Security joins** when the risk is high, the data is `confidential`, or the design changes permissions, network access
  or sign-in.
- **The design changes later:** a person moves the card back to `phase::design`. The old approval no longer counts, so
  the new design gets its own review.
- **Emergency:** a reviewer who is not the author of the merge request can add `ship-override-HS-005` to it. The name
  is recorded, and the design review follows after the incident.

## Where each tool fits

- **GitLab** is the system of record: issues, merge requests, approvals, pipelines, environments.
- **Claude Code** is the core. It has a skill for every stage, writes the code, runs it in the sandbox and opens draft merge requests.
- **Your own tools** (logs, metrics, jobs, documents) connect through MCP, read-only at first: [mcp.md](mcp.md).
- **Kiro** (optional) can do intake, analysis and design: specs with requirements, design and tasks.
- **GitLab Duo** (optional) reviews merge requests against the rulebook after the automatic checks.
- **AWS CDK** (optional) describes infrastructure on AWS, including slop2ship's own add-on. Changes reach AWS only through a pipeline
  that a person approves.

## What "done" means

A change is done when it is merged with approvals, deployed through the pipeline with a human approval, and recorded
(in GitLab, and with the AWS add-on in the audit bucket). A change that failed is done when its failure record is
closed.

## How this compares with Anthropic's AI-native SDLC

We used three articles by Anthropic as a reference:
[The AI-native SDLC playbook](https://claude.com/resources/articles/the-ai-native-sdlc-playbook),
[How Anthropic secures its AI-native SDLC](https://claude.com/resources/articles/how-anthropic-secures-its-ai-native-software-development-lifecycle) and
[Where and how to start](https://claude.com/resources/articles/the-path-to-an-ai-native-sdlc-where-and-how-to-start).

| Anthropic's stage | slop2ship |
| --- | --- |
| Plan | Intake, Analyze |
| Design | Design |
| Build | Develop |
| Test | QA |
| Deploy | Merge request, User acceptance test, Release |
| Maintain | Operate (alarms, kill switch), Learn |

What we took from them:

- **Fast coding moves the bottleneck** to review, CI and release. Measure where work waits, and fix one place at a time.
- **Review by risk.** Less waiting for small work, every step for critical work, and stronger checks before fewer approvals.
- **Hard limits, not requests.** A rule with no exceptions needs a hook or a CI check. A skill or a prompt is only advice.
- **A security review of the design**, and another one of the code before the merge request opens.
- **Shadow mode first** for a new AI check: it reports, but does not block, until people trust it ([rollout.md](rollout.md)).
- **One speed number and one quality number**, always read together.

What is our own choice: the number of gates, the two paths, the labels, and that every merge and every deployment needs
a person, also for small changes.
