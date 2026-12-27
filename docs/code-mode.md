# Code mode

> **Status:** built and tried with test data, off until you turn it on for a server. We have not measured yet what it saves on real work.
> Start with one server and one question.

## The idea

Today every tool result goes into the model's context. To find 5 late orders in 10,000, the model reads 10,000.

In code mode the model does not call the tools itself. It gets the same MCP servers as a small code library, writes one
script, and a sandbox runs it. The script reads the 10,000 orders, keeps the 5, and only those 5 come back.

```mermaid
flowchart LR
  M[Model] -->|1 script| R[ship-sandbox<br/>no network, no keys, time limit]
  R -->|2 each call| P[MCP proxy, code mode<br/>policy, pins, limits, log]
  P -->|3 read-only calls| S[Your MCP servers<br/>unchanged]
  S -->|4 full result| P
  P -->|5| R
  R -->|6 short answer: cleaned and limited in size| M
```

- **Companies keep their MCP servers.** Nothing changes on the server. slop2ship makes the library from the tool list that a
  person already reviewed and pinned.
- **Large company data stays out of the context.** It stays in the sandbox and is deleted with it.
- **Fewer tokens.** Anthropic gives one example that went from 150,000 to 2,000 tokens. That is their example, not a
  promise. Measure your own.

## The catch: a script can chain calls that nobody reviewed

With single calls, a person can look at each one. A script can make 500 calls in a loop, and use the answer of one call as
the input of the next. So **"read-only" must be true because the sandbox makes it true**, not because the prompt asks for
it. The script is written by a model that may have read a hidden instruction. We treat it as hostile code.

| What a script could try | What stops it, outside the model | Built? |
| --- | --- | --- |
| Call a tool that writes | The proxy checks **every** call against the policy, not once for each script | Yes |
| Call a tool that asks a person first | Denied in code mode. Nobody can review a loop. The script returns a proposal, and the model makes one normal call that a person confirms | Yes |
| Call a tool that nobody reviewed, or one that changed | The proxy checks the pin on every call | Yes |
| Use a tool that sounds read-only but writes, such as `get_or_create_user` | A name is not proof. Code mode starts only for a server with `"read_only_key": true`: a person checked that its key cannot write, so the server refuses too | Yes. The check of the key is a person's work |
| Use the internet, or read files and keys on the machine | `ship-sandbox`: no network, no home folder, no keys ([containment.md](containment.md)) | Yes |
| Break the connection with strange requests | The bridge takes one small request at a time, only for the named servers. It answers with an error and goes on | Yes |
| Run forever, or make thousands of calls | Time limit for the sandbox, limit for time and number of calls in the proxy | Yes |
| Return everything to the model | The size of the output is limited. The guard removes secrets and looks for hidden instructions, as for every tool result | Yes |
| Hide what it did | The audit log has every sandbox run and every MCP call. The kill switch stops both | Yes, with the text of the script. Secrets in it are removed |
| Send data from one server out through another, for example inside a search text | A script names its servers before it starts. Servers with company data and servers outside the company never run in the same script | Yes. Each server has `"data": "company"` or `"data": "outside"`, and `ship-sandbox` refuses a mix |

**The Bash sandbox of Claude Code is not enough for this.** Its documentation says it "isn't a security boundary", and that
local MCP servers run outside it. That is why scripts get their own container, thrown away afterwards.

In CI, `guard/tests/prove_sandbox.py` runs a hostile script in a real container and checks these walls.

## Use it

1. **Prepare one server** in the guard policy (gate G6). `tools/add_mcp.py` writes `command` and `data` for you. A person checks that the key of
   the server cannot write, and sets `"read_only_key": true`. The tools must be pinned, as always.

   ```json
   "jobs": {"read_only_key": true, "data": "company", "command": ["/full/path/of/the/server"], "allow": ["list*", "get*"], "...": "..."}
   ```

2. **Allow it in the repository:** the server is in `mcp_servers`, and `sandbox.image` in `.ai-policy.json` is an image that has Python.
3. **The model writes a script.** The library is there without an installation:

   ```python
   from slop2ship_mcp import jobs

   late = [j for j in jobs.list_jobs(group="night") if j["state"] == "late"]
   print(len(late), late[:5])
   ```

4. **It runs in the sandbox,** after a person confirms it. You see the script first:

   ```bash
   ship-sandbox --mcp jobs -- python3 late_jobs.py
   ```

`jobs.tools()` lists what the script may call. A refused call raises `ToolError` with the rule. `code_mode` in the guard policy sets the
limits: `max_calls` and `max_seconds`.

## Before you use it more

| Step | What | Go on when |
| --- | --- | --- |
| 1 | One real question with large data, next to the normal way | Fewer tokens **and** the same answer. If not, keep single calls |
| 2 | More servers, one at a time | Every server has a read-only key and an owner |

## When not to use it

A few calls with small answers do not need a script. Single calls are easier to read, and a person can confirm each one.
Everything that writes stays a single call with a person who confirms it.

## Open questions

- Should names and e-mail addresses be replaced by placeholders before the answer goes to the model?

## Sources

- Anthropic, [Code execution with MCP](https://www.anthropic.com/engineering/code-execution-with-mcp) (2025): the idea, the
  token example, and the need for a sandbox, limits and monitoring.
- Cloudflare, [Code Mode: the better way to use MCP](https://blog.cloudflare.com/code-mode/) (2025): no internet in the
  sandbox, and the keys stay with the part that forwards the calls.
- Claude Code, [Sandboxing](https://code.claude.com/docs/en/sandboxing): what its Bash sandbox covers.

Neither article says how to keep scripts read-only. The table above is our own design.
