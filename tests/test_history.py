import contextlib
import io
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from aoc_bot import replay, toolkit
from aoc_bot.artifacts import day_dir, write_artifacts
from aoc_bot.client import SubmitOutcome, SubmitResult, submit_with_retry
from aoc_bot.storage import history
from aoc_bot.workflow.policy import Budget, guidance


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(contextlib.chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "AOC_SESSION": "fixture",
                    "AOC_YEAR": "2024",
                    "AOC_DAY": "5",
                },
                clear=True,
            )
        )
        self.stdout = self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.stderr = self.enterContext(contextlib.redirect_stderr(io.StringIO()))
        write_artifacts(2024, 5, "input", "part 1", None, "test")
        self.enterContext(patch.object(replay, "configured_model", return_value="primary"))
        self.enterContext(patch.object(replay, "render_prompt", return_value=0))
        self.enterContext(
            patch.object(replay, "session_usage", return_value={"input": 10, "cost": 0.05})
        )
        self.agent = self.enterContext(patch.object(replay, "run_agent"))
        self.enterContext(patch.object(toolkit, "prepare", return_value=0))

    def solve(self):
        return replay.run_solve_attempts(year=2024, day=5, output=day_dir(2024, 5) / "agent.md")

    def test_resume_after_interrupt_restores_session_and_checks_input(self):
        def interrupt(**kwargs):
            kwargs["session_id_callback"]("checkpoint")
            raise KeyboardInterrupt

        os.environ["AOC_DRY_RUN"] = "true"
        self.agent.side_effect = interrupt
        with self.assertRaises(KeyboardInterrupt):
            self.solve()
        self.assertEqual(history.runs()[0]["status"], "interrupted")
        path = day_dir(2024, 5) / "input.txt"
        path.write_text("other account")
        with self.assertRaisesRegex(ValueError, "input changed"):
            replay.resume()
        path.write_text("input")
        self.agent.side_effect = None
        self.agent.return_value = 0
        with patch.object(toolkit, "check_examples", return_value=0):
            self.assertEqual(replay.resume(), 0)
        self.assertEqual(self.agent.call_args.kwargs["session_id"], "checkpoint")
        self.assertEqual([row["status"] for row in history.runs()], ["complete"])
        self.assertIsNone(history.unfinished(True))

    def test_budget_blocks_next_turn_and_survives_resume(self):
        def timeout(**kwargs):
            kwargs["session_id_callback"]("checkpoint")
            return 124

        self.agent.side_effect = timeout
        os.environ.update(AOC_MAX_SECONDS="40", AOC_MAX_TOKENS="10")
        self.assertEqual(self.solve(), 1)
        self.assertEqual(self.agent.call_args.kwargs["timeout_seconds"], 40)
        self.assertIn("token limit", self.stderr.getvalue())
        self.assertEqual(replay.resume(), 1)
        self.assertEqual(self.agent.call_count, 1)
        self.assertEqual(history.runs()[0]["usage"]["cost"], 0.05)

    def test_duplicate_rejection_persists_per_input(self):
        with (
            patch.object(toolkit, "_submission_answer", return_value="42"),
            patch.object(toolkit, "AoCClient") as client,
        ):
            api = client.return_value.__enter__.return_value
            api.submit_detail.return_value = SubmitOutcome(SubmitResult.WRONG, "Too high")
            self.assertEqual(toolkit.submit_part(part=1), (1, "Too high"))
            self.assertIn("already rejected", toolkit.submit_part(part=1)[1])
            api.submit_detail.assert_called_once()
            (day_dir(2024, 5) / "input.txt").write_text("changed")
            self.assertEqual(toolkit.submit_part(part=1), (1, "Too high"))
            self.assertEqual(api.submit_detail.call_count, 2)

    def test_batch_continues_and_restores_environment(self):
        os.environ["AOC_DRY_RUN"] = "true"
        with patch.object(replay, "_solve_selected", side_effect=[OSError("offline"), 0]) as solve:
            self.assertEqual(
                replay.replay_year(year=2023, start_day=1, end_day=2, continue_on_error=True), 1
            )
        self.assertEqual(solve.call_count, 2)
        self.assertIn("Failed days: 1", self.stderr.getvalue())
        self.assertEqual(os.environ["AOC_DAY"], "5")

    def test_feedback_and_fallback(self):
        os.environ.update(AOC_OPENCODE_FALLBACK_MODEL="strong", AOC_MAX_COST="0.02")
        budget = Budget.from_env()
        self.assertIn("double-counting", guidance("Too high"))
        self.assertIn("omitted", guidance("Too low"))
        self.assertEqual(budget.select_model("base", [{"part": 1, "exit_code": 124}], 1), "strong")
        self.assertEqual(budget.exhausted([{}], 2, {"cost": 0.03}), "cost limit")
        self.assertIn("unavailable", budget.exhausted([{}], 2, None))

    def test_cooldown_does_not_sleep_after_last_post(self):
        client = MagicMock()
        outcome = SubmitOutcome(SubmitResult.TOO_SOON, "wait")
        client.submit_detail.return_value = outcome
        with patch("aoc_bot.client.time.sleep") as sleep:
            self.assertEqual(
                submit_with_retry(client, 5, 1, "42", cooldown=60, max_attempts=2), outcome
            )
        sleep.assert_called_once_with(60)
