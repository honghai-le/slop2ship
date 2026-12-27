#!/usr/bin/env python3
"""Connect any MCP server to slop2ship, read-only, or take one out.

    python3 tools/add_mcp.py logs https://mcp.example.com/logs
    python3 tools/add_mcp.py docs /opt/slop2ship/mcp/bin/docs-mcp --read-only
    python3 tools/add_mcp.py --template datadog
    python3 tools/add_mcp.py --template servicenow https://my-instance.service-now.com/sncapps/mcp-server/mcp/my-server
    python3 tools/add_mcp.py --remove code

--template uses the settings in harness/mcp/connectors.json: servicenow, datadog, redmine, jobs.

It changes the four files that must agree: the guard policy, the Claude Code and Kiro
settings, and the template of .ai-policy.json. A new server starts with these rules:

- the agent may call tools whose names say they read (get, list, search, find, read, describe);
- a person confirms "query" tools, because a query language can often write too, and every
  call that names production;
- every other tool is denied, and so is every tool until a person has reviewed and pinned it;
- scripts may not use the server (code mode) until a person checked that its key can only read,
  and set "read_only_key" to true.

Change the rules of one server in harness/policy/guard-policy.json, under mcp.servers.
Run this in your copy of the repository, before the rollout, and merge the result like any
other harness change. Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import sys
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POLICY = "harness/policy/guard-policy.json"
CLAUDE = "harness/claude/managed-mcp.json"
CONNECTORS = "harness/mcp/connectors.json"
KIRO = "harness/kiro/settings/mcp.json"
REPO = "templates/repo/.ai-policy.json"
GUARD = "/opt/slop2ship/venv/bin/ship-guard"
REMOTE = "/opt/slop2ship/mcp/node_modules/.bin/mcp-remote"
PRODUCTION = r"(?i)\b(?:env|environment|stage)\s*[:=]\s*[\"']?(?:prod|production|prd)\b|^\s*(?:prod|production|prd)\s*$"


def server_command(words: List[str]) -> List[str]:
    if len(words) == 1 and "://" in words[0]:
        url = urlsplit(words[0])
        if url.scheme != "https" or not url.hostname:
            raise ValueError("the server URL must start with https://")
        if url.username or url.password or url.query:
            raise ValueError("no logins or parameters in the URL: they can hold secrets, and this file is in Git")
        return [REMOTE, words[0]]
    if not words[0].startswith("/"):
        raise ValueError("%r: install the server first and give its full path. A command such as npx or uvx "
                         "downloads new code on every start, and nobody reviewed that code" % words[0])
    return words


def read_only_policy(name: str, command: List[str], template: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "description": template.get("description") or "%s. Read only." % name,
        "untrusted_output": True,
        "read_only_key": False,
        # Scripts in the sandbox use these two (docs/code-mode.md). "company" or "outside".
        "data": "company",
        "command": command,
        # Names that match "allow" but also change something, such as get_or_create_user.
        "deny": ["*create*", "*update*", "*delete*", "*write*"],
        "ask": ["query*"],
        "allow": ["get*", "list*", "search*", "find*", "read*", "describe*"] + template.get("allow", []),
        "arg_rules": [{
            "tools": ["*"],
            "any_string_matches": PRODUCTION,
            "decision": "ask",
            "rule_id": "HS-303",
            "severity": "low",
            "reason": "This call reads production data. The user must confirm the scope.",
        }],
    }


def client_entry(name: str, command: List[str], kiro: bool) -> Dict[str, Any]:
    args = ["mcp-proxy", "--policy", "/etc/slop2ship/guard-policy.json", "--server", name,
            "--pins", "/etc/slop2ship/mcp-pins.json"]
    if kiro:
        return {"command": GUARD, "args": args + ["--"] + command, "disabled": False, "autoApprove": []}
    # In Claude Code the guard hook has already asked the user, so the proxy does not refuse "ask" calls.
    return {"command": GUARD, "args": args + ["--ask-as", "allow", "--"] + command}


def from_template(name: str, address: List[str]) -> Dict[str, Any]:
    with open(os.path.join(ROOT, CONNECTORS), "r", encoding="utf-8") as f:
        known = json.load(f)["connectors"]
    if name not in known:
        raise ValueError("there is no template %r. Templates: %s" % (name, ", ".join(known)))
    template = known[name]
    if address and "url" not in template:
        raise ValueError("%s has no address to set" % name)
    url = address[0] if address else template.get("url", "")
    if url and "://your-" in url:
        raise ValueError("%s: give the address of your own server, like %s" % (name, url))
    template["words"] = server_command([url]) + template["arguments"] if url else template["command"]
    return template


def change(files: Dict[str, Dict[str, Any]], name: str, command: List[str], remove: bool,
           template: Optional[Dict[str, Any]] = None) -> None:
    servers = files[POLICY]["mcp"]["servers"]
    if remove:
        if name == "gitlab":
            raise ValueError("slop2ship needs the gitlab server: GitLab is where people decide")
        if name not in servers:
            raise ValueError("there is no server %r. Servers: %s" % (name, ", ".join(servers)))
        for table in (servers, files[CLAUDE]["mcpServers"], files[KIRO]["mcpServers"]):
            table.pop(name, None)
        files[REPO]["mcp_servers"] = [s for s in files[REPO]["mcp_servers"] if s != name]
        return
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,30}", name):
        raise ValueError("%r: use a short name with a-z, 0-9 and -" % name)
    if name in servers:
        raise ValueError("%r exists already. Remove it first, or edit %s" % (name, POLICY))
    command = template["words"] if template else server_command(command)
    servers[name] = read_only_policy(name, command, template or {})
    files[CLAUDE]["mcpServers"][name] = client_entry(name, command, kiro=False)
    files[KIRO]["mcpServers"][name] = client_entry(name, command, kiro=True)
    files[REPO]["mcp_servers"].append(name)


def main(argv: List[str]) -> int:
    remove = argv[:1] == ["--remove"]
    ready = argv[:1] == ["--template"]
    words = argv[1:] if remove or ready else argv
    if not words or words[0].startswith("-") or not (len(words) == 1 if remove else len(words) < 3 if ready else len(words) > 1):
        print(__doc__)
        return 2
    name, command = words[0], words[1:]
    files: Dict[str, Dict[str, Any]] = {}
    try:
        for path in (POLICY, CLAUDE, KIRO, REPO):
            with open(os.path.join(ROOT, path), "r", encoding="utf-8") as f:
                files[path] = json.load(f)
        template = from_template(name, command) if ready else None
        change(files, name, command, remove, template)
    except (ValueError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1
    for path, data in files.items():
        with open(os.path.join(ROOT, path), "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        print("changed", path)
    if not remove:
        if template:
            print("\nBefore it works: %s\nRead more: %s" % (template["before"], template["source"]))
        print("\nNext, a person reviews the tools and pins them (docs/mcp.md):\n  ship-guard mcp-pin --server %s -- %s"
              % (name, " ".join(template["words"] if template else server_command(command))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
