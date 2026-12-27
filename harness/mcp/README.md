# Connectors

Ready-made, read-only settings for systems that many teams have. Nothing is active until you add it:

```bash
python3 tools/add_mcp.py --template servicenow https://your-instance.service-now.com/sncapps/mcp-server/mcp/your-server
python3 tools/add_mcp.py --template datadog                       # give the address when your Datadog site is another one
python3 tools/add_mcp.py --template redmine
python3 tools/add_mcp.py --template jobs
```

Then read the entry, pin the tools and open an MR, as for every server: [docs/mcp.md](../../docs/mcp.md).

| Template | MCP server | What you prepare |
| --- | --- | --- |
| `servicenow` | [Official](https://www.servicenow.com/docs/r/intelligent-experiences/create-mcp-server.html), made in the MCP Server Console | An administrator adds only tools that read, and registers an OAuth client. Every person signs in. It can need an extra licence: ask ServiceNow |
| `datadog` | [Official](https://docs.datadoghq.com/mcp_server/setup/), remote | The address of your site, and a role with `mcp_read` but without `mcp_write` |
| `redmine` | From the community: [Python](https://github.com/jztan/redmine-mcp-server) or [Node.js](https://github.com/onozaty/redmine-mcp-server). Redmine has none of its own | Review one, pin its version, install it. Use the key of an account that can only read |
| `jobs` | `command_mcp.py` in this folder, for a scheduler that has commands but no MCP server | A list of the commands that show the state |

> **Not tried on real systems.** The settings follow the public documentation of December 2026. Try each one with one person first.

## Files

| File | What |
| --- | --- |
| `connectors.json` | The templates |
| `redmine-mcp` | Starts the Redmine server read-only. The key comes from `~/.config/slop2ship/redmine-key`, which only that person can read. Set your address in it |
| `command_mcp.py` | A small MCP server: each listed command becomes one tool |
| `jobs-mcp.example.json` | An example list. Copy it to `/etc/slop2ship/jobs-mcp.json` |

## A system that has only commands

In `jobs-mcp.json`, one tool is one command. The model fills in the parameters and never chooses the command: there is no shell, every
parameter must match its pattern, and none can start with `-`.

1. List only commands that **show** something. The program cannot know what a command does.
2. Run them as a user who may look and not change. If the commands need the operator account, which can also start and stop jobs, do not
   use it here: let a job write the state into a file every few minutes, and list a command that shows the file.
3. Try the list: `python3 harness/mcp/command_mcp.py /etc/slop2ship/jobs-mcp.json` must start without an error.
