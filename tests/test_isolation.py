import contextlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aoc_bot import agent
from aoc_bot.git_push import push_solutions
from aoc_bot.solution_paths import ensure_solution_dir
from aoc_bot.solver.local import LocalSolver


class IsolationTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(contextlib.chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.enterContext(patch.dict(os.environ, {"AOC_SESSION": "secret", "OTHER_API_KEY": "key"}))
        self.directory = ensure_solution_dir(2024, 3)

    def run_solution(self, source, part=1):
        (self.directory / f"part{part}.py").write_text(source)
        return (
            LocalSolver()
            .solve(year=2024, day=3, part=part, puzzle_input="hello", puzzle_html="")
            .answer
        )

    def test_solver_environment_and_sibling_import(self):
        (self.directory / "part1.py").write_text('PREFIX = "from part one: "')
        result = self.run_solution(
            """import os
from part1 import PREFIX
import bs4

def solve(data):
    print("debug")
    assert "AOC_SESSION" not in os.environ and "OTHER_API_KEY" not in os.environ
    return PREFIX + data
""",
            part=2,
        )
        self.assertEqual(result, "from part one: hello")

    def test_timeout(self):
        with patch.dict(os.environ, AOC_SOLVER_TIMEOUT_SECONDS="1"):
            with self.assertRaisesRegex(ValueError, "timed out"):
                self.run_solution("import time\ndef solve(data): time.sleep(10)")

    @unittest.skipUnless(sys.platform == "linux", "Requires Linux resource limits")
    def test_memory(self):
        with patch.dict(os.environ, AOC_SOLVER_MEMORY_MB="64"):
            with self.assertRaisesRegex(ValueError, "MemoryError"):
                self.run_solution("def solve(data): return len(bytearray(128 * 1024**2))")

    def test_required_fails_closed(self):
        with (
            patch.dict(os.environ, AOC_SOLVER_SANDBOX="required"),
            patch("shutil.which", return_value=None),
        ):
            with self.assertRaisesRegex(ValueError, "bubblewrap"):
                self.run_solution("def solve(data): return 1")

    @unittest.skipUnless(
        sys.platform == "linux"
        and shutil.which("bwrap")
        and os.getenv("AOC_SOLVER_SANDBOX") != "process",
        "Requires Linux with bubblewrap",
    )
    def test_solver_cannot_read_host_files(self):
        path = Path(".env").absolute()
        path.write_text("secret")
        with patch.dict(os.environ, AOC_SOLVER_SANDBOX="required"):
            self.assertEqual(
                self.run_solution(
                    f"import os\ndef solve(data): return int(os.path.exists({str(path)!r}))"
                ),
                "0",
            )

    @unittest.skipUnless(os.name == "posix", "Uses a shell script as the OpenCode executable")
    def test_opencode_environment_and_budget(self):
        executable = Path("opencode").absolute()
        executable.write_text(
            "#!/bin/sh\n"
            'test -z "$AOC_SESSION$OTHER_API_KEY" || exit 1\n'
            'test "$AOC_DAY" = 3 || exit 2\n'
            'if [ "$3" = "--model" ] && [ "$4" = "slow" ]; then sleep 10; fi\n'
        )
        executable.chmod(0o700)
        prompt = Path("prompt.md")
        prompt.write_text("solve")
        with (
            patch("shutil.which", return_value=str(executable)),
            patch.dict(os.environ, AOC_YEAR="2024", AOC_DAY="3", AGENT_TIMEOUT_SECONDS="30"),
        ):
            self.assertEqual(agent.run_agent(prompt_file=prompt, model="fast"), 0)
            self.assertEqual(
                agent.run_agent(prompt_file=prompt, model="slow", timeout_seconds=1), 124
            )

    def test_model_selector_rejects_nonpositive_numbers(self):
        with (
            patch.object(agent, "_available_models", return_value=["one", "two"]),
            patch.object(sys.stdin, "isatty", return_value=True),
            patch("builtins.input", side_effect=["0", "-1", "1"]) as prompt,
        ):
            self.assertEqual(agent._choose_model(), "one")
        self.assertEqual(prompt.call_count, 3)


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(contextlib.chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.enterContext(
            patch.dict(os.environ, {"AOC_DRY_RUN": "0", "HOME": str(Path.cwd())}, clear=True)
        )
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.com")
        Path(".gitignore").write_text("solutions/\n")
        self.git("add", ".gitignore")
        self.git("commit", "-qm", "initial")
        self.git("init", "-q", "--bare", "remote")
        self.git("remote", "add", "origin", str(Path("remote").absolute()))
        self.git("push", "-q", "origin", "main")
        self.directory = ensure_solution_dir(2024, 3)
        (self.directory / "part1.py").write_text("def solve(data): return 1")
        (self.directory / "private.txt").write_text("ignored")

    @staticmethod
    def git(*args):
        return subprocess.check_output(["git", *args], text=True).strip()

    def test_publishes_only_part_files(self):
        self.assertEqual(push_solutions(2024, 3), 0)
        files = self.git("--git-dir=remote", "ls-tree", "-r", "--name-only", "main")
        self.assertEqual(files.splitlines(), [".gitignore", "solutions/2024/3/part1.py"])
        self.assertEqual(push_solutions(2024, 3), 0)

    def test_staged_changes_and_unpublished_commits_block_push(self):
        Path("other").write_text("do not publish")
        self.git("add", "other")
        with self.assertRaisesRegex(ValueError, "unstage"):
            push_solutions(2024, 3)
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "other")
        self.git("commit", "-qm", "unpublished")
        with self.assertRaisesRegex(ValueError, "Synchronize"):
            push_solutions(2024, 3)


class UsageTests(unittest.TestCase):
    def test_missing_cost_is_not_zero(self):
        with patch.object(agent.subprocess, "run") as run:
            run.return_value.stdout = '{"messages":[{"type":"assistant","tokens":{"input":1}}]}'
            self.assertNotIn("cost", agent.session_usage("session"))
