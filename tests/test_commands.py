import json
import os
import tempfile
import unittest
from contextlib import chdir, redirect_stdout
from datetime import datetime
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from aoc_bot import cli, commands
from aoc_bot.artifacts import day_dir, write_artifacts
from aoc_bot.config import EST
from aoc_bot.solution_paths import part_file


class CommandTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1]
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.enterContext(redirect_stdout(StringIO()))
        self.enterContext(patch.dict(os.environ, {"AOC_YEAR": "2023", "AOC_DAY": "1"}))
        Path("prompts").mkdir()
        for f in ("opencode.json", "prompts/autonomous.md.template"):
            Path(f).write_bytes((root / f).read_bytes())
        write_artifacts(2024, 3, "secret", "<p>Puzzle</p>", None, "test")
        self.solution = part_file(2024, 3, 1)
        self.solution.write_text("def solve(data): return data")
        self.fixture = day_dir(2024, 3) / "examples-part1.json"
        self.fixture.write_text('[{"input":"abc","expected":"abc"}]')

    def test_validate_all_does_not_need_login(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(cli.main(["test", "--all"]), 0)
            self.assertEqual(cli.main(["test", "--day", "4"]), 1)
            self.solution.write_text("def solve(data): return 1")
            self.assertEqual(cli.main(["test", "--year", "2024", "--day", "3"]), 1)

    def test_benchmark_uses_shared_examples_and_optional_reference(self):
        def generate(model, **kwargs):
            self.assertIn("consult the advisor", (self.fixture.parent / "prompt.md").read_text())
            self.assertIsNotNone(kwargs["benchmark_profile"])
            self.assertFalse(self.fixture.exists())
            self.assertFalse(self.solution.exists())
            self.assertFalse((self.fixture.parent / "input.txt").exists())
            self.fixture.write_text('[{"input":"abc","expected":"wrong"}]')
            outputs = {"a": "data", "b": "'wrong'", "c": "'abc'"}
            self.solution.write_text(f"def solve(data): return {outputs[model]}")
            return 0

        with patch("aoc_bot.agent.run_agent", side_effect=generate):
            self.assertEqual(
                cli.main(
                    [
                        "benchmark",
                        "--year",
                        "2024",
                        "--days",
                        "3",
                        "--models",
                        "a",
                        "b",
                        "c",
                        "--verify-input",
                        "--select-best",
                    ]
                ),
                0,
            )
        report = next(Path(".aoc/benchmarks").glob("*.json")).read_text()
        self.assertEqual([t["passed"] for t in json.loads(report)], [True, False, False])
        self.assertNotIn("secret", report)
        self.assertEqual(json.loads(Path(".aoc/config.json").read_text())["opencode_model"], "a")
        self.assertEqual(self.solution.read_text(), "def solve(data): return data")
        self.assertEqual(os.environ["AOC_DAY"], "1")

    def test_next_release(self):
        for date, expected in [
            ((2024, 12, 12), (2024, 12, 13)),
            ((2024, 12, 25), (2025, 12, 1)),
            ((2025, 12, 12), (2026, 12, 1)),
            ((2026, 4, 1), (2026, 12, 1)),
        ]:
            self.assertEqual(
                commands.next_release(datetime(*date, tzinfo=EST)), datetime(*expected, tzinfo=EST)
            )

    def test_watch_prepares_once_without_submitting(self):
        target = datetime(2026, 12, 4, tzinfo=EST)
        with (
            patch.object(commands, "next_release", return_value=target),
            patch("time.time", side_effect=[target.timestamp() - 5, target.timestamp()]),
            patch("time.sleep") as sleep,
            patch("aoc_bot.toolkit.prepare", return_value=0) as prepare,
        ):
            self.assertEqual(cli.main(["watch"]), 0)
            sleep.assert_called_once_with(5)
            prepare.assert_called_once()
        self.assertEqual(os.environ["AOC_YEAR"], "2023")
