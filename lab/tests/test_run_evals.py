import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import run_evals  # noqa: E402

GOOD = "import sys, subprocess; open('app.py', 'w').write('def limit(): return 3\\n'); " \
       "open('seen.txt', 'w').write(sys.argv[1] + subprocess.run(['git', 'log', '--all', '--format=%s'], capture_output=True, text=True).stdout)"


class RunEvalsTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo, self.cases = os.path.join(tmp.name, "repo"), os.path.join(tmp.name, "cases")
        os.makedirs(self.repo)
        os.makedirs(self.cases)
        patch = mock.patch.object(run_evals, "RESULTS", os.path.join(tmp.name, "results"))
        patch.start()
        self.addCleanup(patch.stop)
        run_evals.git(self.repo, "init", "-q")
        start = self.commit("start", {"app.py": "def limit(): return 5\n"})
        solution = self.commit("the solution", {"app.py": "def limit(): return 3\n",
                                                "test_app.py": "from app import limit\nassert limit() == 3, 'wrong limit'\n"})
        self.case = {"id": "limit", "task": "Set the limit to 3; $HOME", "start": start, "solution": solution,
                     "test_files": ["test_app.py"], "check": [sys.executable, "test_app.py"]}
        self.write_case(self.case)

    def commit(self, message, files):  # type: ignore[no-untyped-def]
        for name, text in files.items():
            with open(os.path.join(self.repo, name), "w", encoding="utf-8") as f:
                f.write(text)
        run_evals.git(self.repo, "add", "-A")
        run_evals.git(self.repo, "commit", "-q", "-m", message)
        return run_evals.git(self.repo, "rev-parse", "HEAD").decode().strip()

    def write_case(self, case):  # type: ignore[no-untyped-def]
        with open(os.path.join(self.cases, "limit.json"), "w", encoding="utf-8") as f:
            json.dump(case, f)

    def run_tool(self, *argv):  # type: ignore[no-untyped-def]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = run_evals.main(argv)
        return code, out.getvalue() + err.getvalue()

    def run_setup(self, name, code, *more):  # type: ignore[no-untyped-def]
        return self.run_tool("run", "--repo", self.repo, "--cases", self.cases, "--setup", name, *more, "--", sys.executable, "-c", code, "{task}")

    def test_good_and_bad_work(self) -> None:
        self.assertIn("pass  limit", self.run_setup("good", GOOD, "--runs", "2")[1])
        self.assertIn("wrong limit", self.run_setup("bad", "open('app.py', 'a').write('# x')")[1])
        self.assertIn("FAIL", self.run_setup("lazy", "pass")[1])
        code, text = self.run_tool("compare", "good", "bad")
        self.assertEqual(code, 1)
        self.assertIn("| limit | 2 of 2 | 0 of 1 | **worse** |", text)
        code, text = self.run_tool("compare", "bad", "good")
        self.assertEqual(code, 0)
        self.assertIn("Trust a difference only", text)

    def test_the_ai_cannot_see_the_solution(self) -> None:
        seen = []
        real = run_evals.finish

        def spy(command, folder, minutes):  # type: ignore[no-untyped-def]
            result = real(command, folder, minutes)
            path = os.path.join(folder, "seen.txt")
            if not seen and os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    seen.append((f.read(), sorted(os.listdir(folder))))
            return result

        with mock.patch.object(run_evals, "finish", spy):
            row = run_evals.run_case(self.repo, self.case, [sys.executable, "-c", GOOD, "{task}"], 1)
        self.assertEqual(seen, [("Set the limit to 3; $HOMEstart\n", [".git", "app.py", "seen.txt"])])
        self.assertEqual((row["passed"], row["changed_files"], row["changed_lines"]), (True, 2, 3))

    def test_a_time_limit_and_bad_input(self) -> None:
        row = run_evals.run_case(self.repo, self.case, [sys.executable, "-c", "import time; time.sleep(9)"], 0.005)
        self.assertIn("stopped after", row["agent"])
        self.assertEqual(self.run_tool("run", "--repo", self.repo, "--cases", self.cases, "--setup", "x", "--", "claude")[0], 2)
        self.assertEqual(self.run_tool("compare", "../x", "y")[0], 2)
        for change in ({"id": "other"}, {"start": "--help"}, {"check": "x"}, {"solution": ""}):
            self.write_case(dict(self.case, **change))
            with self.subTest(change), self.assertRaises(run_evals.EvalError):
                run_evals.load_cases(self.cases)

    def test_the_example_is_valid(self) -> None:
        self.assertTrue(run_evals.load_cases(os.path.join(os.path.dirname(HERE), "evals")))


if __name__ == "__main__":
    unittest.main()
