"""Code mode: let a script in the sandbox call MCP servers, and nothing else.

    ship-sandbox --mcp jobs -- python3 scripts/late_jobs.py

The sandbox has no network. It gets one folder, read-only, with a socket file and a small Python
library. The library sends each call to this process, and each call goes through the slop2ship MCP
proxy in code mode: policy, pins, kill switch, limits and log. The keys of the servers stay here.

A server can be used only when a person set two things in the guard policy, under mcp.servers:
"read_only_key": true (its key cannot write) and "command" (how to start it; tools/add_mcp.py
writes it). Servers with company data and servers outside the company never run in one script.

In the script:

    from slop2ship_mcp import jobs
    late = [j for j in jobs.list_jobs(group="night") if j["state"] == "late"]
    print(late[:5])            # only this goes back to the model
"""
from __future__ import annotations

import dataclasses
import itertools
import json
import os
import shutil
import socket
import tempfile
import threading
from typing import Any, Dict, List, Optional, Sequence

from .config import Context
from .mcp_proxy import PROTOCOL_VERSION, Proxy, load_pins

FOLDER = "/slop2ship"  # inside the sandbox
SOCKET = "mcp.sock"
MAX_REQUEST = 1024 * 1024
MAX_CONNECTIONS = 8

LIBRARY = '''"""Call the MCP servers of this run. Made by ship-sandbox.

    from slop2ship_mcp import jobs          # a server name; use server("my-jobs") when it has a "-"
    jobs.tools()                            # the tools that a person reviewed
    jobs.list_jobs(group="night")           # one call; the answer is data, already read from JSON

A refused or failed call raises ToolError.
"""
import json as _json
import os as _os
import socket as _socket

SERVERS = %(servers)r


class ToolError(Exception):
    pass


def _send(request):
    with _socket.socket(_socket.AF_UNIX, _socket.SOCK_STREAM) as s:
        s.connect(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), %(socket)r))
        s.sendall(_json.dumps(request).encode() + b"\\n")
        with s.makefile("rb") as f:
            line = f.readline()
    if not line:
        raise ToolError("no answer")
    answer = _json.loads(line)
    if "error" in answer:
        raise ToolError(answer["error"])
    return answer["result"]


class _Server:
    def __init__(self, name):
        self._name = name

    def tools(self):
        return _send({"server": self._name})

    def call(self, tool, **arguments):
        return _send({"server": self._name, "tool": tool, "arguments": arguments})

    def __getattr__(self, tool):
        if tool.startswith("_"):
            raise AttributeError(tool)
        return lambda **arguments: self.call(tool, **arguments)


def server(name):
    if name not in SERVERS:
        raise ToolError("this run has no server %%r. Servers: %%s" %% (name, ", ".join(SERVERS)))
    return _Server(name)


def __getattr__(name):
    if name in SERVERS:
        return _Server(name)
    raise AttributeError(name)
'''


class BridgeError(Exception):
    """The script may not use these servers. The message says why. Nothing started."""


def check_servers(ctx: Context, names: Sequence[str]) -> None:
    known = ctx.policy["mcp"]["servers"]
    allowed = ctx.repo_policy.get("mcp_servers")
    kinds = set()
    for name in names:
        entry = known.get(name)
        if not isinstance(entry, dict):
            raise BridgeError("[HS-301] the guard policy has no MCP server %s" % name)
        if isinstance(allowed, list) and name not in allowed:
            raise BridgeError("[HS-103] the repository policy does not allow the MCP server %s" % name)
        if entry.get("read_only_key") is not True:
            raise BridgeError("[HS-302] a script may not use %s: nobody confirmed that its key can only read" % name)
        command = entry.get("command")
        if not isinstance(command, list) or not command or not all(isinstance(w, str) for w in command) or not os.path.isabs(command[0]):
            raise BridgeError("[HS-301] the guard policy does not say how to start %s (command)" % name)
        kinds.add(entry.get("data"))
    if not kinds <= {"company", "outside"}:
        raise BridgeError('[HS-102] set "data" to "company" or "outside" for each server in the guard policy')
    if len(kinds) > 1:
        raise BridgeError("[HS-102] one script may not use servers with company data and servers outside the company together")


class Client:
    """One MCP server behind the proxy, for one run."""

    def __init__(self, ctx: Context, name: str, pins: Optional[Dict[str, Dict[str, str]]]) -> None:
        self.proxy = Proxy(dataclasses.replace(ctx, engine="mcp-proxy", session_id="mcp-proxy-" + name), name, pins, code_mode=True)
        self.lock = threading.Lock()
        self.ids = itertools.count(1)
        to_proxy, self._out = os.pipe()
        self._in, from_proxy = os.pipe()
        self.writer, self.reader = os.fdopen(self._out, "wb"), os.fdopen(self._in, "rb")
        self.tools: List[Dict[str, Any]] = []

        def work() -> None:
            with os.fdopen(to_proxy, "rb") as stdin, os.fdopen(from_proxy, "wb") as stdout:
                try:
                    self.proxy.run(ctx.policy["mcp"]["servers"][name]["command"], stdin, stdout)
                except OSError:
                    pass  # the reader sees the end of the file

        self.thread = threading.Thread(target=work, daemon=True)
        self.thread.start()

    def send(self, message: Dict[str, Any]) -> None:
        self.writer.write((json.dumps(dict({"jsonrpc": "2.0"}, **message)) + "\n").encode("utf-8"))
        self.writer.flush()

    def ask(self, method: str, params: Dict[str, Any]) -> Dict[str, Any]:
        number = next(self.ids)
        self.send({"id": number, "method": method, "params": params})
        for raw in iter(self.reader.readline, b""):
            message = json.loads(raw)
            if message.get("id") == number and "method" not in message:
                if "error" in message:
                    raise BridgeError(str(message["error"].get("message")))
                return message.get("result") or {}
        raise BridgeError("the server closed the connection")

    def start(self) -> None:
        self.ask("initialize", {"protocolVersion": PROTOCOL_VERSION, "capabilities": {},
                                "clientInfo": {"name": "ship-sandbox", "version": "0.1.0"}})
        self.send({"method": "notifications/initialized"})
        cursor: Dict[str, Any] = {}
        while True:
            page = self.ask("tools/list", cursor)
            self.tools += page.get("tools") or []
            if not page.get("nextCursor"):
                return
            cursor = {"cursor": page["nextCursor"]}

    def call(self, tool: str, arguments: Dict[str, Any]) -> Any:
        with self.lock:
            result = self.ask("tools/call", {"name": tool, "arguments": arguments})
        texts = [c.get("text") or "" for c in result.get("content") or [] if isinstance(c, dict) and c.get("type") == "text"]
        if result.get("isError"):
            raise BridgeError("\n".join(texts) or "the call failed")
        if "structuredContent" in result:
            return result["structuredContent"]
        text = "\n".join(texts)
        try:
            return json.loads(text)
        except ValueError:
            return text

    def close(self) -> None:
        try:
            self.writer.close()
        except OSError:
            pass
        self.thread.join(timeout=5)
        if not self.thread.is_alive():
            self.reader.close()


class Bridge:
    def __init__(self, ctx: Context, names: Sequence[str]) -> None:
        check_servers(ctx, names)
        self.ctx, self.names = ctx, list(dict.fromkeys(names))
        self.clients: Dict[str, Client] = {}
        self.folder = ""
        self.listener: Optional[socket.socket] = None
        self.slots = threading.BoundedSemaphore(MAX_CONNECTIONS)

    def __enter__(self) -> "Bridge":
        try:
            pins = load_pins(os.path.join(os.path.dirname(self.ctx.policy_path), "mcp-pins.json"))
            for name in self.names:
                client = self.clients[name] = Client(self.ctx, name, pins)
                client.start()
                if not client.tools:
                    raise BridgeError("[HS-301] %s has no tool that a person reviewed and pinned" % name)
            self.folder = tempfile.mkdtemp(prefix="slop2ship-mcp-")
            with open(os.path.join(self.folder, "slop2ship_mcp.py"), "w", encoding="utf-8") as f:
                f.write(LIBRARY % {"servers": tuple(self.names), "socket": SOCKET})
            path = os.path.join(self.folder, SOCKET)
            self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.listener.bind(path)
            os.chmod(path, 0o600)
            if os.getuid() == 0:  # then the sandbox runs as another user
                for entry in (self.folder, path, os.path.join(self.folder, "slop2ship_mcp.py")):
                    os.chown(entry, 65534, 65534)
            self.listener.listen(MAX_CONNECTIONS)
            threading.Thread(target=self.accept, daemon=True).start()
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_: Any) -> None:
        if self.listener:
            self.listener.close()
        for client in self.clients.values():
            client.close()
        if self.folder:
            shutil.rmtree(self.folder, ignore_errors=True)

    def accept(self) -> None:
        assert self.listener is not None
        while True:
            try:
                connection, _ = self.listener.accept()
            except OSError:
                return
            self.slots.acquire()
            threading.Thread(target=self.serve, args=(connection,), daemon=True).start()

    def serve(self, connection: socket.socket) -> None:
        """One request and one answer. What comes in was written by a script that nobody trusts."""
        try:
            with connection, connection.makefile("rb") as stream:
                connection.settimeout(30)
                line = stream.readline(MAX_REQUEST + 1)
                connection.settimeout(None)
                connection.sendall(json.dumps(self.answer(line)).encode("utf-8") + b"\n")
        except OSError:
            pass
        finally:
            self.slots.release()

    def answer(self, line: bytes) -> Dict[str, Any]:
        try:
            if len(line) > MAX_REQUEST:
                raise BridgeError("the request is too long")
            request = json.loads(line)
            client = self.clients.get(str(request.get("server"))) if isinstance(request, dict) else None
            if client is None:
                raise BridgeError("this run has no such server")
            if "tool" not in request:
                return {"result": client.tools}
            arguments = request.get("arguments") or {}
            if not isinstance(arguments, dict):
                raise BridgeError("arguments must be an object")
            return {"result": client.call(str(request["tool"]), arguments)}
        except (BridgeError, ValueError, OSError) as exc:
            return {"error": str(exc)}
