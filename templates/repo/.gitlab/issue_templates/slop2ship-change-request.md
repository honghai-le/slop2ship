# Change request: <short name>

A draft for the change system of your company. A person checks it, sends it and gets it approved there.

- **What changes:** <two or three sentences without code words>
- **Why:** <the goal, with links to the issues and the case numbers>
- **Services and users affected:** <...>
- **Risk:** <low | medium | high> because <reason>
- **When, and how long:** <window, expected downtime>
- **Who runs it, and who can be reached:** <names, filled in by a person>

## Versions

| Repository or service | In production now | Accepted in UAT | New | Changes |
|---|---|---|---|---|
| <name> | <version> | <version> | <version> | <issues or merge requests> |

## Evidence

- **User acceptance test:** <accepted by, date, link>
- **Checks in CI:** <link to the pipeline>

## Steps

1. <migrations, then the deployment>

## Checks after the change

| Check | Expected |
|---|---|
| <dashboard, query or smoke test> | <value> |

## Rollback

- **When:** <the result that starts the rollback, and who decides>
- **Steps:** <exact steps>
- **Tried in UAT:** <by, date, or "not tried">
- **Cannot be undone:** <nothing, or what>
