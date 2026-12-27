"""Code mode without a container. tests/prove_sandbox.py runs a hostile script in a real one, in CI."""
import importlib.util
import json
import os
import socket
import subprocess
import sys
import unittest
from unittest import mock

from ship_guard import sandbox
from ship_guard.bridge import Bridge, BridgeError
from ship_guard.mcp_proxy import Proxy, tool_hash

from .fake_jobs_server import TOOLS
from .helpers import Sandbox
from .test_mcp_proxy import list_tools, pins_for

SERVER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_jobs_server.py")
PINS = {"jobs": {t["name"]: tool_hash(t) for t in TOOLS if t["name"] != "get_new"}}


def jobs_entry(**changes):  # type: ignore[no-untyped-def]
    entry = {"description": "Jobs", "untrusted_output": True, "read_only_key": True, "data": "company", "command": [sys.executable, SERVER],
             "deny": [], "ask": ["query*"], "allow": ["list*", "get*"]}
    entry.update(changes)
    return entry


@unittest.skipUnless(hasattr(socket, "AF_UNIX") and hasattr(os, "getuid"), "needs socket files")
class BridgeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.box = Sandbox({"sandbox": {"image": "build:1"}, "engines_allowed": ["claude"], "mcp_servers": ["jobs", "web"]})
        self.addCleanup(self.box.close)
        self.ctx = self.box.ctx("sandbox")
        self.servers = self.ctx.policy["mcp"]["servers"]
        self.servers["jobs"] = jobs_entry()
        patch = mock.patch("ship_guard.bridge.load_pins", return_value=PINS)
        patch.start()
        self.addCleanup(patch.stop)

    def library(self, bridge):  # type: ignore[no-untyped-def]
        spec = importlib.util.spec_from_file_location("slop2ship_mcp", os.path.join(bridge.folder, "slop2ship_mcp.py"))
        module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
        spec.loader.exec_module(module)  # type: ignore[union-attr]
        return module

    def test_a_script_reads_much_and_keeps_little(self) -> None:
        with Bridge(self.ctx, ["jobs"]) as bridge:
            jobs = self.library(bridge).jobs
            everything = jobs.list_jobs(group="night")
            self.assertEqual((len(everything), sum(j["state"] == "late" for j in everything)), (10000, 5))
            self.assertEqual([t["name"] for t in jobs.tools()], ["list_jobs", "query_jobs", "get_error"])
            folder = bridge.folder
        self.assertFalse(os.path.exists(folder))

    def test_every_call_is_checked(self) -> None:
        with Bridge(self.ctx, ["jobs"]) as bridge:
            library = self.library(bridge)
            for tool, words in (("rerun_job", "HS-302"), ("query_jobs", "HS-302"), ("get_new", "HS-301"), ("get_error", "no such job")):
                with self.subTest(tool), self.assertRaises(library.ToolError) as err:
                    getattr(library.jobs, tool)()
                self.assertIn(words, str(err.exception))
            with self.assertRaises(library.ToolError):
                library.server("gitlab")

    def test_the_number_of_calls_is_limited(self) -> None:
        self.ctx.policy["code_mode"] = {"max_calls": 2, "max_seconds": 60}
        with Bridge(self.ctx, ["jobs"]) as bridge:
            library = self.library(bridge)
            for _ in range(2):
                library.jobs.list_jobs()
            with self.assertRaises(library.ToolError) as err:
                library.jobs.list_jobs()
            self.assertIn("used all its calls", str(err.exception))

    def test_broken_requests_do_not_stop_it(self) -> None:
        with Bridge(self.ctx, ["jobs"]) as bridge:
            for request in (b"no json\n", b"[1]\n", b'{"server": "gitlab"}\n', b'{"server": "jobs", "tool": "list_jobs", "arguments": 5}\n',
                            b"x" * (1024 * 1024 + 1)):
                with socket.socket(socket.AF_UNIX) as s:
                    s.connect(os.path.join(bridge.folder, "mcp.sock"))
                    s.sendall(request)
                    self.assertIn("error", json.loads(s.makefile("rb").readline()))
            self.assertEqual(len(self.library(bridge).jobs.list_jobs()), 10000)

    def test_refused_servers(self) -> None:
        self.servers["web"] = jobs_entry(data="outside")
        for names, change, words in (
                (["nope"], {}, "HS-301"), (["gitlab"], {}, "HS-103"), (["jobs"], {"read_only_key": False}, "can only read"),
                (["jobs"], {"command": None}, "how to start"), (["jobs"], {"command": ["npx", "x"]}, "how to start"),
                (["jobs"], {"data": None}, 'set "data"'), (["jobs", "web"], {}, "outside the company together")):
            self.servers["jobs"] = jobs_entry(**change)
            with self.subTest(words), self.assertRaises(BridgeError) as err:
                Bridge(self.ctx, names)
            self.assertIn(words, str(err.exception))
        self.servers["jobs"] = jobs_entry()
        with mock.patch("ship_guard.bridge.load_pins", return_value={"jobs": {}}), self.assertRaises(BridgeError):
            Bridge(self.ctx, ["jobs"]).__enter__()

    def test_the_sandbox_gets_the_bridge_and_the_log_gets_the_script(self) -> None:
        secret = "glp" + "at-" + "slop2shipTEST" + "x" * 12
        with open(os.path.join(self.box.project, "late.py"), "w", encoding="utf-8") as f:
            f.write("from slop2ship_mcp import jobs\nkey = '%s'\n" % secret)
        seen = []

        def execute(run, empty, env, command):  # type: ignore[no-untyped-def]
            seen.append((run.container(empty, env, command), sorted(os.listdir(run.bridge))))
            return 0

        with mock.patch.object(sandbox.Run, "execute", execute), mock.patch.object(sandbox.Run, "engine", return_value=""), \
                mock.patch.object(sandbox.Run, "remove"):
            self.assertEqual(sandbox.run_command(self.ctx, ["python3", "late.py"], ["jobs"])[0], 0)
            with self.assertRaises(sandbox.SandboxError):
                sandbox.run_command(self.ctx, ["true"], ["gitlab"])
        args, files = seen[0]
        self.assertEqual(files, ["mcp.sock", "slop2ship_mcp.py"])
        self.assertIn("--network none", " ".join(args))
        self.assertIn(",dst=/slop2ship,readonly", " ".join(args))
        self.assertEqual(len(seen), 1)
        log = ""
        for name in os.listdir(os.path.join(self.box.home, "audit")):
            with open(os.path.join(self.box.home, "audit", name), encoding="utf-8") as f:
                log += f.read()
        self.assertIn("from slop2ship_mcp import jobs", log)
        self.assertNotIn(secret, log)

    def test_the_proxy_works_with_a_list_of_engines(self) -> None:
        ctx = Sandbox({"engines_allowed": ["claude", "kiro"]})
        self.addCleanup(ctx.close)
        proxy = Proxy(ctx.ctx("mcp-proxy", "mcp-proxy-gitlab"), "gitlab", pins_for(["get_issue"]))
        list_tools(proxy)
        self.assertIsNone(proxy.from_client({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                             "params": {"name": "get_issue", "arguments": {}}}))


if __name__ == "__main__":
    unittest.main()
