import json
import os
import subprocess
import sys
import tempfile
import unittest
from typing import Any, Dict, List

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FOLDER = os.path.join(ROOT, "harness", "mcp")
sys.path.insert(0, FOLDER)
import command_mcp  # noqa: E402

SHOW = "import os,sys; print(sys.argv[1:], sorted(k for k in os.environ if k in ('SECRET', 'MODE')))"


def tool(name: str, code: str, *words: str, **patterns: str) -> Dict[str, Any]:
    return {"name": name, "description": name, "command": [sys.executable, "-c", code, *words],
            "parameters": {k: {"pattern": v} for k, v in patterns.items()}}


class CommandMcpTest(unittest.TestCase):
    def setUp(self) -> None:
        self.config = {"environment": {"MODE": "x"}, "timeout_seconds": 5, "max_output_chars": 50, "tools": [
            tool("get_job", SHOW, "--job", "{job}", job="[A-Za-z0-9_ ;$-]+"), tool("get_long", "print('x' * 500)"),
            tool("get_error", "print('no such job'); raise SystemExit(3)")]}

    def call(self, name: str, **arguments: Any) -> Dict[str, Any]:
        return command_mcp.run_tool(command_mcp.check_config(self.config), name, arguments)

    def test_a_parameter_is_one_word_and_no_shell_runs(self) -> None:
        os.environ["SECRET"] = "s"
        self.addCleanup(os.environ.pop, "SECRET")
        result = self.call("get_job", job="A; rm -rf $HOME")
        self.assertEqual(result["content"][0]["text"].strip(), "['--job', 'A; rm -rf $HOME'] ['MODE']")

    def test_bad_values_never_start_the_command(self) -> None:
        for arguments in ({"job": "--force"}, {"job": "a\nb"}, {"job": 5}, {}, {"job": "a", "other": "b"}):
            with self.subTest(arguments):
                self.assertTrue(self.call("get_job", **arguments)["isError"])
        self.assertTrue(self.call("stop_job")["isError"])

    def test_limits_and_errors(self) -> None:
        self.assertIn("[cut: the output had 50", self.call("get_long")["content"][0]["text"])
        failed = self.call("get_error")
        self.assertTrue(failed["isError"])
        self.assertIn("exit code 3\nno such job", failed["content"][0]["text"])
        self.config["timeout_seconds"] = 0.2
        self.config["tools"] = [tool("get_slow", "import time; time.sleep(9)")]
        self.assertIn("too long", self.call("get_slow")["content"][0]["text"])

    def test_bad_settings_are_refused(self) -> None:
        for change, words in ((dict(command=["jobs"]), "full path"), (dict(command=["/bin/{job}"]), "full path"),
                              (dict(parameters={}), "the command uses"), (dict(name="Get Job"), "use a name"),
                              (dict(parameters={"job": {"pattern": ".*"}}), "empty text"), (dict(parameters={"job": {}}), "valid pattern")):
            config = dict(self.config, tools=[dict(self.config["tools"][0], **change)])  # type: ignore[index]
            with self.subTest(words), self.assertRaises(command_mcp.ConfigError) as err:
                command_mcp.check_config(config)
            self.assertIn(words, str(err.exception))

    def test_the_example_is_valid_and_the_server_answers(self) -> None:
        with open(os.path.join(FOLDER, "jobs-mcp.example.json"), encoding="utf-8") as f:
            command_mcp.check_config(json.load(f))
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "c.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.config, f)
            sent = [{"id": 1, "method": "initialize"}, {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list"},
                    {"id": 3, "method": "tools/call", "params": {"name": "get_job", "arguments": {"job": "A"}}}, {"id": 4, "method": "x"}]
            done = subprocess.run([sys.executable, os.path.join(FOLDER, "command_mcp.py"), path], text=True, capture_output=True,
                                  input="".join(json.dumps(m) + "\n" for m in sent), timeout=30)
        answers: List[Dict[str, Any]] = [json.loads(line) for line in done.stdout.splitlines()]
        self.assertEqual([a["id"] for a in answers], [1, 2, 3, 4])
        self.assertEqual([t["name"] for t in answers[1]["result"]["tools"]], ["get_job", "get_long", "get_error"])
        self.assertFalse(answers[2]["result"]["isError"])
        self.assertIn("error", answers[3])


if __name__ == "__main__":
    unittest.main()
