import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from bs4 import BeautifulSoup
from rich.console import Console

from aoc_bot import cli, ui
from aoc_bot.artifacts import day_dir
from aoc_bot.client import AoCClient
from aoc_bot.storage.history import checkpoint, start


class TerminalTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(contextlib.chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.enterContext(patch.dict(os.environ, {"COLUMNS": "120"}, clear=True))
        self.stdout = self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def test_account_calendar_uses_a_single_page(self):
        page = BeautifulSoup(
            """
            <div class="calendar">
            <a href="/2024/day/1" class="calendar-verycomplete"></a>
            <a href="/2024/day/2" class="calendar-complete"></a>
            <a href="/2024/day/3"></a>
            <a href="/2023/day/4" class="calendar-verycomplete"></a>
            </div>
        """,
            "html.parser",
        )
        os.environ["AOC_SESSION"] = "private"
        with patch.object(AoCClient, "_account_page", return_value=page) as fetch:
            self.assertEqual(ui.status(2024), 0)
        fetch.assert_called_once_with("/2024")
        self.assertIn("3/50 stars", self.stdout.getvalue())
        self.assertIn("02 ★·", self.stdout.getvalue())
        self.assertEqual(ui.status(2024, offline=True), 0)
        self.assertEqual(self.stdout.getvalue().count("3/50 stars"), 2)

    def test_local_calendar_works_without_credentials(self):
        directory = day_dir(2025, 2)
        directory.mkdir(parents=True)
        (directory / "meta.json").write_text('{"year":2025, "day":2, "stars":2}')
        with patch.object(ui, "AoCClient") as client:
            self.assertEqual(cli.main(["status", "--offline", "--year", "2025"]), 0)
        client.assert_not_called()
        self.assertIn("2/24 stars", self.stdout.getvalue())
        self.assertIn("01 ??", self.stdout.getvalue())

    def test_reports_combine_legacy_and_database_once(self):
        report = {
            "turns": [{"model": "demo"}],
            "elapsed_seconds": 62,
            "usage": {"input": 123, "output": 2, "reasoning": 5, "cache_read": 99, "cost": 0.5},
        }
        for day in (1, 2):
            directory = day_dir(2024, day)
            directory.mkdir(parents=True)
            (directory / "opencode-usage.json").write_text(json.dumps(report))
        checkpoint(start(2024, 2, False, "digest", report), report, "complete")
        start(2023, 1, True, "digest", report)
        self.assertEqual(cli.main(["stats", "--year", "2024"]), 0)
        self.assertIn("2/2 runs", self.stdout.getvalue())
        self.assertIn("260", self.stdout.getvalue())
        self.assertIn("1.0000", self.stdout.getvalue())
        self.assertEqual(cli.main(["history", "--year", "2024", "--limit", "1"]), 0)
        self.assertEqual(self.stdout.getvalue().count("2024/"), 1)
        with self.assertRaises(ValueError):
            ui.history(limit=0)

    def test_doctor_keeps_credentials_private(self):
        os.environ["AOC_SESSION"] = "secret-string"
        with patch.object(ui.shutil, "which", return_value=None):
            self.assertEqual(cli.main(["doctor"]), 1)
        output = self.stdout.getvalue()
        self.assertNotIn("secret-string", output)
        self.assertIn("OpenCode", output)
        self.assertIn("FAIL", output)

    def test_progress_transparent_when_piped(self):
        with ui.progress(2024, 1, 1, "demo", 1, 2):
            print("example")
        self.assertEqual("example\n", self.stdout.getvalue())

    def test_tty_keeps_agent_text_and_reports_elapsed(self):
        console = Console(force_terminal=True, file=self.stdout)
        with (
            patch.object(ui, "Console", return_value=console),
            ui.progress(2024, 3, 1, "demo", 1, 2),
        ):
            print("agent text")
        self.assertIn("agent text", self.stdout.getvalue())
        self.assertIn("Turn 1 took", self.stdout.getvalue())
