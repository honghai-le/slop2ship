"""A tiny MCP server with much data, for the tests of code mode. Not for real use."""
import json
import sys

JOBS = [{"name": "job%04d" % i, "state": "late" if i % 2000 == 7 else "done"} for i in range(10000)]
TOOLS = [{"name": n, "description": n, "inputSchema": {"type": "object"}}
         for n in ("list_jobs", "rerun_job", "query_jobs", "get_new", "get_error")]


def main() -> None:
    for line in sys.stdin:
        msg = json.loads(line)
        if "id" not in msg:
            continue
        name = (msg.get("params") or {}).get("name")
        result = {"initialize": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "jobs", "version": "1"}},
                  "tools/list": {"tools": TOOLS}}.get(msg["method"])
        if result is None and name == "get_error":
            result = {"isError": True, "content": [{"type": "text", "text": "no such job"}]}
        elif result is None:
            result = {"content": [{"type": "text", "text": json.dumps(JOBS if name == "list_jobs" else {"called": name})}]}
        print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}), flush=True)


if __name__ == "__main__":
    main()
