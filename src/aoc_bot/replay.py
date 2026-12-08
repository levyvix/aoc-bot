from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from aoc_bot.agent import configured_model, run_agent, session_usage
from aoc_bot.artifacts import day_dir, load_meta, prepared_dir, skip_commit_enabled, write_text
from aoc_bot.client import AoCClient
from aoc_bot.config import EST, Settings, current_aoc_day, max_event_day
from aoc_bot.git_push import push_solutions
from aoc_bot.prompt import render_prompt
from aoc_bot import toolkit

DEFAULT_SOLVE_ATTEMPTS = 6
DEFAULT_FALLBACK_AFTER = 2


def run_solve_attempts(*, year: int, day: int, output: Path) -> int:
    max_attempts = int(os.environ.get("AOC_SOLVE_ATTEMPTS", str(DEFAULT_SOLVE_ATTEMPTS)))
    fallback_after = int(os.environ.get("AOC_OPENCODE_FALLBACK_AFTER", str(DEFAULT_FALLBACK_AFTER)))
    if max_attempts < 1 or fallback_after < 1:
        raise ValueError("Model attempt limits must be positive.")
    fallback = os.environ.get("AOC_OPENCODE_FALLBACK_MODEL")
    dry_run = os.environ.get("AOC_DRY_RUN", "").lower() in {"1", "true", "yes"}
    meta = load_meta(prepared_dir(year, day))
    part = 1 if dry_run else meta.get("stars", int(meta.get("has_part2", False))) + 1

    directory = day_dir(year, day)
    session_id: str | None = None
    model: str | None = None
    turns = []
    rejected_answers: set[str] = set()
    feedback = ""
    failures = 0
    started = time.monotonic()

    def remember_session(found: str) -> None:
        nonlocal session_id
        if session_id is None:
            session_id = found

    try:
        while part <= 2:
            if part == 2 and meta["finale"]:
                return toolkit.submit(2)
            if len(turns) >= max_attempts:
                print(
                    f"ERROR: OpenCode reached the {max_attempts}-turn limit on Part {part}.",
                    file=sys.stderr,
                )
                return 1

            if model is None:
                try:
                    model = configured_model()
                except (OSError, subprocess.SubprocessError, ValueError) as exc:
                    print(f"ERROR: {exc}", file=sys.stderr)
                    return 1
            selected_model = fallback if fallback and failures >= fallback_after else model
            print(
                f"==> Part {part}, OpenCode turn {len(turns) + 1}/{max_attempts} ({selected_model})",
                flush=True,
            )
            render_prompt(part=part, continuation=session_id is not None, feedback=feedback)
            turn_started = time.monotonic()
            agent_rc = run_agent(
                prompt_file=directory / "prompt.md",
                output_file=output,
                model=selected_model,
                agent_name="aoc",
                session_id=session_id,
                session_id_callback=remember_session,
            )
            turns.append({
                "part": part,
                "model": selected_model,
                "elapsed_seconds": round(time.monotonic() - turn_started, 3),
                "exit_code": agent_rc,
            })

            if agent_rc:
                rc, feedback = 1, f"OpenCode exited with code {agent_rc}."
            elif dry_run:
                try:
                    return toolkit.check_examples(1)
                except (ValueError, OSError) as exc:
                    rc, feedback = 1, str(exc)
            else:
                rc, feedback = toolkit.submit_part(part=part, rejected_answers=rejected_answers)

            if rc == 2:
                return rc
            if rc:
                print(f"Part {part}: {feedback}", file=sys.stderr)
                failures += 1
                continue

            part += 1
            if part == 2 and not meta["finale"] and toolkit.refresh() != 0:
                return 1
            feedback = ""
            failures = 0
            rejected_answers.clear()
        return 0
    finally:
        elapsed = round(time.monotonic() - started, 3)
        usage = session_usage(session_id) if session_id else None
        report = {
            "elapsed_seconds": elapsed,
            "session_id": session_id,
            "turns": turns,
            "usage": usage,
        }
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "opencode-usage.json"
        write_text(path, json.dumps(report, indent=2) + "\n")
        print(f"OpenCode: {len(turns)} turn(s) in {elapsed:g}s. Usage: {path}")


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
