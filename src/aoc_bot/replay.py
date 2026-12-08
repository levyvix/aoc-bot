from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from datetime import datetime

from aoc_bot.agent import configured_model, run_agent
from aoc_bot.artifacts import day_dir, skip_commit_enabled
from aoc_bot.client import AoCClient
from aoc_bot.config import EST, Settings, current_aoc_day, max_event_day
from aoc_bot.git_push import push_solutions
from aoc_bot.prompt import render_prompt
from aoc_bot import toolkit

DEFAULT_SOLVE_ATTEMPTS = 50


def _aoc_incomplete_retry_note(output: Path) -> str:
    """Give a retry the previous failure and avoid repeating accepted work."""
    log = output.read_text(encoding="utf-8") if output.exists() else ""
    accepted = sorted(set(re.findall(r"OK part (\d+) accepted", log)))
    accepted_note = (
        f"Part(s) {', '.join(accepted)} already printed `OK part N accepted`; "
        "leave those solutions alone and do not submit them again. "
        if accepted
        else "No accepted part is recorded in the previous agent log. "
    )
    tail = log.strip()[-2400:]
    failure_context = (
        f"\n\nPrevious agent output (ending):\n```text\n{tail}\n```"
        if tail
        else ""
    )
    return (
        "## Previous attempt did not earn all required stars\n\n"
        f"{accepted_note}Inspect the previous output below, identify the precise "
        "reason the remaining part failed, and fix that solution. Validate its "
        "examples by calling the actual `solve(data)` function. If an example "
        "uses calibration values or other constants different from the real "
        "input, make those values configurable for the example and preserve the "
        "real puzzle values for submission. Do not repeat a submission that "
        "failed locally before reaching Advent of Code. Continue only with the "
        "unaccepted part, and report the exact blocker if it cannot be completed."
        f"{failure_context}"
    )


def _verify_retry_note() -> str:
    return (
        "## Previous attempt failed verification\n\n"
        "Required solution files were missing after the last agent run. "
        "Re-check each puzzle example, write the solution files, submit, "
        "and search Reddit (r/adventofcode) if you are stuck."
    )


def run_solve_attempts(
    *, year: int, day: int, output: Path
) -> int:
    try:
        model = configured_model()
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    max_attempts = int(os.environ.get("AOC_SOLVE_ATTEMPTS", str(DEFAULT_SOLVE_ATTEMPTS)))
    dry_run = os.environ.get("AOC_DRY_RUN", "").lower() in {"1", "true", "yes"}
    retry_note = ""
    session_id: str | None = None

    for attempt in range(1, max_attempts + 1):
        if attempt > 1:
            print(
                f"==> Continuing OpenCode session (turn {attempt}/{max_attempts})",
                flush=True,
            )

        if render_prompt(retry_note=retry_note) != 0:
            return 1
        if toolkit.assert_day() != 0:
            return 1

        session_id_box = [session_id]

        def remember_session(found: str) -> None:
            if session_id_box[0] is None:
                session_id_box[0] = found

        agent_rc = run_agent(
            prompt_file=day_dir(year, day) / "prompt.md",
            output_file=output,
            model=model,
            session_id=session_id,
            session_id_callback=remember_session,
        )
        session_id = session_id_box[0]
        if agent_rc != 0:
            print(
                f"WARN: agent exited {agent_rc} — checking results anyway",
                flush=True,
            )

        verified = toolkit.verify() == 0
        if dry_run and verified:
            try:
                verified = agent_rc == 0 and toolkit.check_examples(1) == 0
            except (ValueError, OSError) as exc:
                print(f"ERROR: {exc}", file=sys.stderr)
                verified = False
        if not verified:
            if attempt >= max_attempts:
                return 1
            if session_id is None:
                print(
                    "ERROR: OpenCode did not report a session ID; "
                    "cannot continue in the same session",
                    file=sys.stderr,
                )
                return 1
            retry_note = (
                "The dry run failed. Run `check-examples 1`, correct any failure, "
                "and finish the OpenCode turn successfully."
                if dry_run
                else _verify_retry_note()
            )
            continue

        if dry_run:
            return 0

        if toolkit.both_parts_complete_on_site():
            return 0

        if attempt >= max_attempts:
            print(
                "ERROR: agent finished but adventofcode.com does not show both parts complete",
                file=sys.stderr,
            )
            return 1

        if session_id is None:
            print(
                "ERROR: OpenCode did not report a session ID; "
                "cannot continue in the same session",
                file=sys.stderr,
            )
            return 1
        retry_note = _aoc_incomplete_retry_note(output)
        print("==> AoC missing stars — continuing the same agent session", flush=True)

    return 1


def _skip_past_event_end(year: int, day: int) -> bool:
    last_day = max_event_day(year)
    if day <= last_day:
        return False
    print(
        f"SKIP: no puzzle for {year} day {day} "
        f"(event ends on day {last_day})",
        flush=True,
    )
    return True


def solve_day(*, skip_commit: bool | None = None) -> int:
    settings = Settings.from_env()
    os.environ["AOC_YEAR"] = str(settings.year)
    day = settings.day
    if day is None:
        day = toolkit.next_unsolved_day(settings.year)
        if day is None:
            print(f"All released AoC {settings.year} puzzles are complete on your account.")
            return 0
        os.environ["AOC_DAY"] = str(day)
        print(f"==> Next unsolved challenge: AoC {settings.year} day {day}", flush=True)

    if _skip_past_event_end(settings.year, day):
        return 0

    if toolkit.prepare() != 0:
        return 1
    if toolkit.assert_day() != 0:
        return 1

    year, day = toolkit.active_year_day()
    output = day_dir(year, day) / "agent-output.md"
    if run_solve_attempts(year=year, day=day, output=output) != 0:
        return 1

    if settings.dry_run or skip_commit is not False or skip_commit_enabled():
        return 0

    return push_solutions(year, day)


def replay_year(
    *,
    year: int,
    start_day: int,
    end_day: int | None = None,
    skip_commit: bool | None = None,
) -> int:
    if start_day < 1:
        raise ValueError("Batch start day must be at least 1.")
    if end_day is not None and end_day < 1:
        raise ValueError("Batch end day must be at least 1.")
    if end_day is not None and end_day < start_day:
        raise ValueError("Batch end day must be greater than or equal to start day.")

    should_skip = skip_commit if skip_commit is not None else True
    should_skip = should_skip or skip_commit_enabled()
    dry_run = os.environ.get("AOC_DRY_RUN", "").lower() in {"1", "true", "yes"}

    current_year = datetime.now(EST).year
    if year > current_year:
        raise ValueError(f"AoC {year} has not happened yet.")

    last_available_day = max_event_day(year)
    if year == current_year:
        released_day = current_aoc_day(year)
        if released_day is None:
            raise ValueError(
                f"AoC {year} is not currently releasing puzzles; choose a past year."
            )
        last_available_day = min(last_available_day, released_day)

    requested_end = end_day if end_day is not None else last_available_day
    last_day = min(requested_end, last_available_day)
    if requested_end > last_day:
        print(
            f"NOTE: capping batch end at day {last_day} for {year} "
            f"(requested end day {requested_end})",
            flush=True,
        )

    if start_day > last_day:
        print(f"No released AoC {year} days in the requested range.")
        return 0

    print(f"==> Solving AoC {year} days {start_day}–{last_day} (dry_run={dry_run})", flush=True)
    os.environ["AOC_YEAR"] = str(year)
    completed = set()
    if not dry_run:
        settings = Settings.from_env()
        with AoCClient(settings.session, year) as client:
            completed = client.completed_days()

    for day in range(start_day, last_day + 1):
        print()
        print("############################################")
        print(f"# {year} Day {day}")
        print("############################################")
        os.environ["AOC_DAY"] = str(day)

        if day in completed:
            print(f"SKIP: {year} day {day} already complete on adventofcode.com")
            continue

        if toolkit.prepare() != 0:
            return 1
        if toolkit.assert_day() != 0:
            return 1

        output = day_dir(year, day) / "agent-output.md"
        if run_solve_attempts(year=year, day=day, output=output) != 0:
            return 1

        if not dry_run and not should_skip and push_solutions(year, day) != 0:
            return 1

    print(f"==> Finished AoC {year} days {start_day}–{last_day}")
    return 0
