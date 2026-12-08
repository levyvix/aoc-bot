import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx

from aoc_bot import cli, prompt, replay, toolkit
from aoc_bot.artifacts import day_dir, write_artifacts
from aoc_bot.client import AoCClient, PuzzlePage, SubmitOutcome, SubmitResult
from aoc_bot.solution_paths import part_file
from aoc_bot.solver.base import strip_html


PROMPT_TEMPLATE = Path(__file__).resolve().parents[1] / "prompts/autonomous.md.template"


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(contextlib.chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.enterContext(patch.dict(os.environ, {
            "AOC_YEAR": "2024", "AOC_DAY": "3", "AOC_SESSION": "test-cookie",
        }, clear=True))
        self.stdout = self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.stderr = self.enterContext(contextlib.redirect_stderr(io.StringIO()))

    def prepare_day(self, day, data):
        write_artifacts(2024, day, data, "<p>Part 1</p>", None, f"Day {day}")

    def write_solution(self, day=3, part=1):
        solution = part_file(2024, day, part)
        solution.parent.mkdir(parents=True, exist_ok=True)
        solution.write_text(
            "def solve(data, prefix=''):\n    return prefix + data.strip()\n",
            encoding="utf-8",
        )

    def write_example(self, day=3, part=1, expected="sample: test"):
        (day_dir(2024, day) / f"examples-part{part}.json").write_text(
            json.dumps([{"input": "test\n", "expected": expected, "options": {"prefix": "sample: "}}]),
            encoding="utf-8",
        )

    def test_submit_rejects_a_legacy_input_for_another_day(self):
        Path(".aoc").mkdir()
        Path(".aoc/meta.json").write_text('{"year": 2024, "day": 2}', encoding="utf-8")
        Path(".aoc/input.txt").write_text("day 2", encoding="utf-8")
        self.write_solution()
        with patch.object(toolkit, "AoCClient") as client:
            self.assertEqual(cli.main(["submit", "1"]), 1)
        client.assert_not_called()
        self.assertIn("expected 2024 day 3", self.stderr.getvalue())

    def test_refresh_reuses_the_matching_legacy_input(self):
        Path(".aoc").mkdir()
        Path(".aoc/meta.json").write_text('{"year": 2024, "day": 3}', encoding="utf-8")
        Path(".aoc/input.txt").write_text("legacy data\n", encoding="utf-8")
        with patch.object(toolkit, "AoCClient") as client:
            api = client.return_value.__enter__.return_value
            api.get_puzzle_page.return_value = PuzzlePage("Third day", "<p>Part 1</p>", "<p>Part 2</p>")
            self.assertEqual(cli.main(["refresh"]), 0)
        api.get_puzzle_page.assert_called_once_with(3)
        api.get_input.assert_not_called()
        self.assertEqual((day_dir(2024, 3) / "input.txt").read_text(), "legacy data\n")

    def test_submit_validates_example_then_uses_the_selected_days_input(self):
        self.prepare_day(3, "day 3\n")
        self.write_solution()
        self.write_example()
        self.prepare_day(4, "day 4\n")
        with patch.object(toolkit, "AoCClient") as client:
            api = client.return_value.__enter__.return_value
            api.submit_detail.return_value = SubmitOutcome(SubmitResult.CORRECT)
            self.assertEqual(cli.main(["submit", "1"]), 0)
        api.submit_detail.assert_called_once_with(3, 1, "day 3")

    def test_bad_example_blocks_submission(self):
        self.prepare_day(3, "puzzle data")
        self.write_solution()
        self.write_example(expected="different")
        with patch.object(toolkit, "AoCClient") as client:
            self.assertEqual(cli.main(["submit", "1"]), 1)
        client.assert_not_called()
        self.assertIn("expected 'different', got 'sample: test'", self.stderr.getvalue())

    def test_missing_examples_block_submission(self):
        self.prepare_day(3, "puzzle data")
        self.write_solution()
        with patch.object(toolkit, "AoCClient") as client:
            self.assertEqual(cli.main(["submit", "1"]), 1)
        client.assert_not_called()
        self.assertIn("examples-part1.json", self.stderr.getvalue())

    def test_prompt_resumes_an_unlocked_part_and_stays_scoped(self):
        write_artifacts(2024, 3, "puzzle data", "<p>Part 1</p>", "<p>Part 2</p>", "Third day")
        self.prepare_day(4, "other data")
        with patch.object(prompt, "PROMPT_TEMPLATE", PROMPT_TEMPLATE):
            self.assertEqual(cli.main(["render-prompt"]), 0)
        rendered = (day_dir(2024, 3) / "prompt.md").read_text()
        self.assertIn("## Part 1 already accepted", rendered)
        self.assertIn("5. Run `puzzle 2`.", rendered)
        self.assertIn("AOC_YEAR=2024 AOC_DAY=3 uv run aoc check-examples 2", rendered)
        self.assertFalse((day_dir(2024, 4) / "prompt.md").exists())

    def test_finale_part_two_skips_example_requirement(self):
        os.environ["AOC_DAY"] = "25"
        self.prepare_day(25, "claim")
        self.write_solution(day=25, part=2)
        with patch.object(toolkit, "AoCClient") as client:
            api = client.return_value.__enter__.return_value
            api.submit_detail.return_value = SubmitOutcome(SubmitResult.CORRECT)
            self.assertEqual(cli.main(["submit", "2"]), 0)
        api.submit_detail.assert_called_once_with(25, 2, "claim")

    def test_prepare_retains_the_input_returned_by_unlock_polling(self):
        with (
            patch.object(toolkit, "is_historical_replay", return_value=False),
            patch.object(toolkit, "AoCClient") as client,
        ):
            api = client.return_value.__enter__.return_value
            api.wait_for_day_unlock.return_value = "new data\n"
            api.get_puzzle_page.return_value = PuzzlePage("Third day", "<p>Part 1</p>", None)
            self.assertEqual(cli.main(["prepare"]), 0)
        api.wait_for_day_unlock.assert_called_once_with(3)
        api.get_input.assert_not_called()
        self.assertEqual((day_dir(2024, 3) / "input.txt").read_text(), "new data\n")

    def test_dry_run_requires_both_successful_agent_and_passing_example(self):
        os.environ.update(AOC_DRY_RUN="true", AOC_SOLVE_ATTEMPTS="1")
        self.prepare_day(3, "puzzle data")
        self.write_solution()
        with (
            patch.object(replay, "configured_model", return_value="fixture"),
            patch.object(replay, "render_prompt", return_value=0),
            patch.object(replay, "run_agent") as agent,
        ):
            args = {"year": 2024, "day": 3, "output": day_dir(2024, 3) / "agent-output.md"}
            agent.return_value = 0
            self.assertEqual(replay.run_solve_attempts(**args), 1)
            self.write_example()
            agent.return_value = 124
            self.assertEqual(replay.run_solve_attempts(**args), 1)
            agent.return_value = 0
            self.assertEqual(replay.run_solve_attempts(**args), 0)

    def test_dry_run_blocks_push_for_single_batch_and_manual_commands(self):
        os.environ["AOC_DRY_RUN"] = "true"
        self.prepare_day(3, "puzzle data")
        with (
            patch.object(replay.toolkit, "prepare", return_value=0),
            patch.object(replay, "run_solve_attempts", return_value=0),
            patch.object(replay, "push_solutions") as replay_push,
            patch.object(cli, "push_solutions") as cli_push,
        ):
            self.assertEqual(cli.main(["solve-day", "--push"]), 0)
            self.assertEqual(cli.main(["batch", "--year", "2024", "--start", "3", "--end", "3", "--push"]), 0)
            self.assertEqual(cli.main(["push"]), 0)
        replay_push.assert_not_called()
        cli_push.assert_not_called()

    def test_batch_fetches_the_calendar_once_and_skips_complete_days(self):
        with (
            patch.object(replay, "AoCClient") as client,
            patch.object(replay.toolkit, "prepare", side_effect=lambda: self.prepare_day(2, "input") or 0) as prepare,
            patch.object(replay, "run_solve_attempts", return_value=0) as attempts,
        ):
            api = client.return_value.__enter__.return_value
            api.completed_days.return_value = {1, 3}
            self.assertEqual(replay.replay_year(year=2024, start_day=1, end_day=3), 0)
        api.completed_days.assert_called_once_with()
        prepare.assert_called_once_with()
        attempts.assert_called_once_with(year=2024, day=2, output=day_dir(2024, 2) / "agent-output.md")

    def test_examples_preserve_entities_and_blank_lines(self):
        self.assertEqual(
            strip_html("<p>Use <code>&lt;x&gt;</code></p><pre><code>&lt;<em>&amp;</em>&gt;\n\n\n  x\n</code></pre>"),
            "Use `<x>`\n```\n<&>\n\n\n  x\n```",
        )


class ClientTests(unittest.TestCase):
    logout = '<a href="/auth/logout">Log Out</a>'

    def client_with(self, handler):
        client = AoCClient("fixture", 2024)
        client.close()
        client._client = httpx.Client(
            base_url="https://adventofcode.com", transport=httpx.MockTransport(handler)
        )
        return self.enterContext(client)

    def test_next_incomplete_uses_calendar_classes_in_one_request(self):
        handler = MagicMock(return_value=httpx.Response(200, text=self.logout + """
            <pre class="calendar">
              <a class="calendar-day1 calendar-verycomplete" href="/2024/day/1">1</a>
              <a class="calendar-day2 calendar-complete" href="/2024/day/2">
                <span class="calendar-mark-verycomplete">*</span>
              </a>
              <a class="calendar-day3" href="/2024/day/3">3</a>
            </pre>
        """))
        self.assertEqual(self.client_with(handler).next_incomplete_day(3), 2)
        handler.assert_called_once()
        self.assertEqual(handler.call_args.args[0].url.path, "/2024")

    def test_calendar_rejects_signed_out_response(self):
        client = self.client_with(lambda req: httpx.Response(200, text='<pre class="calendar"></pre>'))
        with self.assertRaisesRegex(ValueError, "did not accept the saved session"):
            client.completed_days()

    def test_ambiguous_submission_confirms_the_requested_star(self):
        for part, result in [(1, SubmitResult.ALREADY_COMPLETE), (2, SubmitResult.WRONG_LEVEL)]:
            with self.subTest(part=part):
                def handle(request):
                    if request.method == "POST":
                        return httpx.Response(200, text="<article>You don't seem to be solving the right level. Did you already complete it?</article>")
                    return httpx.Response(200, text=self.logout + '<main><article id="part2" class="day-desc"></article></main>')

                handler = MagicMock(side_effect=handle)
                outcome = self.client_with(handler).submit_detail(3, part, "42")
                self.assertEqual(outcome.result, result)
                self.assertEqual(
                    [(call.args[0].method, call.args[0].url.path) for call in handler.call_args_list],
                    [("POST", "/2024/day/3/answer"), ("GET", "/2024/day/3")],
                )

    def test_unlock_returns_first_available_input(self):
        handler = MagicMock(side_effect=[httpx.Response(404), httpx.Response(200, text="input\n")])
        with patch("aoc_bot.client.time.sleep") as sleep:
            self.assertEqual(self.client_with(handler).wait_for_day_unlock(3), "input\n")
        sleep.assert_called_once()
        self.assertEqual(handler.call_count, 2)
