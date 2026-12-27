#!/usr/bin/env python3
"""A small MCP server for a system that has commands but no MCP server, such as a job scheduler.

    python3 command_mcp.py /etc/slop2ship/jobs-mcp.json

An administrator lists the commands in a JSON file (jobs-mcp.example.json). Each one becomes one tool.
The model chooses a tool and fills in its parameters. It can never choose the command:

* no shell: the command is a list of words, and a parameter fills one place in it;
* each parameter must match its whole pattern, and may not start with "-", so it cannot become an option;
* the command gets a small environment, a time limit and a limit for its output.

List only commands that show something. This program cannot know what a command does.
Run it behind the slop2ship proxy like every MCP server. Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from typing import Any, Dict, List, Sequence

PROTOCOL_VERSION = "2025-06-18"
PLACE = re.compile(r"\{([a-z][a-z0-9_]*)\}")


class ConfigError(Exception):
    pass


def check_config(config: Dict[str, Any]) -> Dict[str, Any]:
    problems: List[str] = []
    names = [t.get("name") for t in config.get("tools") or []]
    if not names or len(set(names)) != len(names):
        problems.append("tools: list at least one, each name once")
    for tool in config.get("tools") or []:
        name, command, params = tool.get("name"), tool.get("command") or [], tool.get("parameters") or {}
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", str(name)):
            problems.append("%r: use a name with a-z, 0-9 and _" % name)
        if not tool.get("description"):
            problems.append("%s: needs a description" % name)
        if not command or not all(isinstance(w, str) for w in command) or not os.path.isabs(command[0]) or PLACE.search(command[0]):
            problems.append("%s: command must be a list that starts with the full path of a program" % name)
        used = {p for word in command if isinstance(word, str) for p in PLACE.findall(word)}
        if used != set(params):
            problems.append("%s: the command uses %s, but parameters has %s" % (name, sorted(used), sorted(params)))
        for key, param in params.items():
            try:
                if re.compile(param["pattern"]).fullmatch(""):
                    problems.append("%s: the pattern of %s accepts an empty text" % (name, key))
            except (KeyError, TypeError, re.error):
                problems.append("%s: %s needs a valid pattern" % (name, key))
    if problems:
        raise ConfigError("\n  ".join(["problems in the settings:"] + problems))
    return config


def tool_list(config: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [{
        "name": tool["name"], "description": tool["description"], "annotations": {"readOnlyHint": True},
        "inputSchema": {"type": "object", "additionalProperties": False, "required": sorted(tool.get("parameters") or {}),
                        "properties": {key: {"type": "string", "description": p.get("description", ""), "pattern": "^(?:%s)$" % p["pattern"]}
                                       for key, p in (tool.get("parameters") or {}).items()}},
    } for tool in config["tools"]]


def run_tool(config: Dict[str, Any], name: str, arguments: Any) -> Dict[str, Any]:
    def answer(text: str, error: bool = False) -> Dict[str, Any]:
        return {"content": [{"type": "text", "text": text}], "isError": error}

    tool = next((t for t in config["tools"] if t["name"] == name), None)
    if not tool:
        return answer("there is no tool %s" % name, True)
    params = tool.get("parameters") or {}
    if not isinstance(arguments, dict) or set(arguments) != set(params):
        return answer("%s needs exactly these parameters: %s" % (name, ", ".join(sorted(params)) or "none"), True)
    for key, param in params.items():
        value = arguments[key]
        if not isinstance(value, str) or value.startswith("-") or not re.fullmatch(param["pattern"], value):
            return answer("%s: the value does not match the pattern %s" % (key, param["pattern"]), True)
    command = [PLACE.sub(lambda m: arguments[m.group(1)], word) for word in tool["command"]]
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "SystemRoot")}
    env.update(config.get("environment") or {})
    limit = int(config.get("max_output_chars", 60000))
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                              timeout=float(config.get("timeout_seconds", 30)))
    except subprocess.TimeoutExpired:
        return answer("%s took too long and was stopped" % name, True)
    except OSError as exc:
        return answer("%s could not start: %s" % (name, exc.strerror), True)
    text = done.stdout.decode(config.get("encoding", "utf-8"), "replace")
    if len(text) > limit:
        text = text[:limit] + "\n[cut: the output had %d characters]" % len(text)
    return answer(text if done.returncode == 0 else "exit code %d\n%s" % (done.returncode, text), done.returncode != 0)


def handle(config: Dict[str, Any], message: Dict[str, Any]) -> Dict[str, Any]:
    method, params = message.get("method"), message.get("params") or {}
    if method == "initialize":
        return {"result": {"protocolVersion": PROTOCOL_VERSION, "capabilities": {"tools": {}},
                           "serverInfo": {"name": config.get("name", "commands"), "version": "0.1.0"}}}
    if method == "ping":
        return {"result": {}}
    if method == "tools/list":
        return {"result": {"tools": tool_list(config)}}
    if method == "tools/call":
        return {"result": run_tool(config, str(params.get("name")), params.get("arguments") or {})}
    return {"error": {"code": -32601, "message": "not supported: %s" % method}}


def main(argv: Sequence[str]) -> int:
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        with open(argv[0], "r", encoding="utf-8") as f:
            config = check_config(json.load(f))
    except (OSError, ValueError, ConfigError) as exc:
        print("command_mcp: %s" % exc, file=sys.stderr)
        return 1
    for line in sys.stdin:
        try:
            message = json.loads(line)
        except ValueError:
            continue
        if isinstance(message, dict) and "id" in message and "method" in message:
            print(json.dumps(dict({"jsonrpc": "2.0", "id": message["id"]}, **handle(config, message))), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
