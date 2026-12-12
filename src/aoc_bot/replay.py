from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx

from aoc_bot import toolkit
from aoc_bot.agent import configured_model, run_agent, session_usage
from aoc_bot.artifacts import day_dir, load_meta, prepared_dir, skip_commit_enabled, write_text
from aoc_bot.client import AoCClient
from aoc_bot.config import EST, Settings, current_aoc_day, max_event_day, selected_day
from aoc_bot.git_push import push_solutions
from aoc_bot.prompt import render_prompt
from aoc_bot.storage import history
from aoc_bot.ui import progress
from aoc_bot.workflow.policy import Budget, guidance


def run_solve_attempts(*, year: int, day: int, output: Path, resume_failed: bool = False) -> int:
    budget = Budget.from_env()
    dry_run = os.environ.get("AOC_DRY_RUN", "").lower() in {"1", "true", "yes"}
    meta = load_meta(prepared_dir(year, day))
    part = 1 if dry_run else meta.get("stars", int(meta.get("has_part2", False))) + 1
    directory = day_dir(year, day)
    digest = history.fingerprint(year, day)
    previous = history.unfinished(dry_run, year, day, include_failed=resume_failed)
    if previous and previous["input_hash"] != digest:
        if resume_failed:
            raise ValueError("Puzzle input changed since the previous run. Start a new solve.")
        previous = None

    report: dict = {"elapsed_seconds": 0, "session_id": None, "turns": [], "usage": None}
    if previous:
        run_id = previous["id"]
        report.update({key: previous[key] for key in report})
        history.checkpoint(run_id, report)
        print(f"Resuming run {run_id} for {year} day {day}.")
    else:
        run_id = history.start(year, day, dry_run, digest, report)

    turns = report["turns"]
    started = time.monotonic()
    offset = report["elapsed_seconds"]

    def elapsed() -> float:
        return round(offset + time.monotonic() - started, 3)

    def save(status: str = "running") -> None:
        report["elapsed_seconds"] = elapsed()
        history.checkpoint(run_id, report, status)

    def remember_session(found: str) -> None:
        if report["session_id"] is None:
            report["session_id"] = found
            save()

    def solve(part: int) -> int:
        model = None
        rejected_answers: set[str] = set()
        if budget.needs_usage and previous and report["session_id"]:
            report["usage"] = session_usage(report["session_id"])
        while part <= 2:
            if part == 2 and meta["finale"]:
                return toolkit.submit(2)
            reason = budget.exhausted(turns, elapsed(), report["usage"])
            if reason:
                print(f"ERROR: OpenCode stopped on Part {part}: {reason}.", file=sys.stderr)
                return 1

            if model is None:
                try:
                    model = configured_model()
                except (OSError, subprocess.SubprocessError, ValueError) as exc:
                    print(f"ERROR: {exc}", file=sys.stderr)
                    return 1
            selected = budget.select_model(model, turns, part)
            print(
                f"==> Part {part}, OpenCode turn {len(turns) + 1}/{budget.attempts} ({selected})",
                flush=True,
            )
            feedback = ""
            if turns and turns[-1]["part"] == part:
                feedback = guidance(turns[-1].get("feedback", ""))
            render_prompt(part=part, continuation=bool(report["session_id"]), feedback=feedback)
            timeout = math.ceil(budget.seconds - elapsed()) if budget.seconds else None
            if timeout is not None and timeout < 1:
                print("ERROR: time limit reached.", file=sys.stderr)
                return 1
            turn_started = time.monotonic()
            with progress(year, day, part, selected, len(turns) + 1, budget.attempts):
                agent_rc = run_agent(
                    prompt_file=directory / "prompt.md",
                    output_file=output,
                    model=selected,
                    agent_name="aoc",
                    session_id=report["session_id"],
                    session_id_callback=remember_session,
                    timeout_seconds=timeout,
                )
            turns.append(
                {
                    "part": part,
                    "model": selected,
                    "elapsed_seconds": round(time.monotonic() - turn_started, 3),
                    "exit_code": agent_rc,
                }
            )
            if budget.needs_usage and report["session_id"]:
                report["usage"] = session_usage(report["session_id"])
            save()
            if agent_rc:
                rc, feedback = 1, f"OpenCode exited with code {agent_rc}."
            elif dry_run:
                try:
                    return toolkit.check_examples(1)
                except (ValueError, OSError) as exc:
                    rc, feedback = 1, str(exc)
            else:
                rc, feedback = toolkit.submit_part(part=part, rejected_answers=rejected_answers)

            if rc:
                turns[-1]["feedback"] = feedback
                save()
                print(f"Part {part}: {feedback}", file=sys.stderr)
                if rc == 2:
                    return rc
                continue

            part += 1
            if part == 2 and not meta["finale"] and toolkit.refresh() != 0:
                return 1
            rejected_answers.clear()
        return 0

    status = "interrupted"
    try:
        result = solve(part)
        status = "complete" if result == 0 else "failed"
        return result
    finally:
        if report["session_id"] and (not budget.needs_usage or status == "interrupted"):
            report["usage"] = session_usage(report["session_id"])
        save(status)
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "opencode-usage.json"
        write_text(path, json.dumps(report, indent=2) + "\n")
        print(f"OpenCode: {len(turns)} turn(s) in {report['elapsed_seconds']:g}s. Usage: {path}")


def _solve_selected(year: int, day: int, *, push: bool, resume_failed: bool = False) -> int:
    if not 1 <= day <= max_event_day(year):
        raise ValueError(f"Invalid puzzle day {day} for {year}.")
    with selected_day(year, day):
        if toolkit.prepare() or toolkit.assert_day():
            return 1
        output = day_dir(year, day) / "agent-output.md"
        if resume_failed:
            return run_solve_attempts(year=year, day=day, output=output, resume_failed=True)
        rc = run_solve_attempts(year=year, day=day, output=output)
        return push_solutions(year, day) if push and not rc else rc


def resume() -> int:
    settings = Settings.from_env()
    year = settings.year if os.environ.get("AOC_YEAR") else None
    previous = history.unfinished(settings.dry_run, year, settings.day, include_failed=True)
    if not previous:
        raise ValueError("No unfinished run matches the selected year, day and dry-run mode.")
    return _solve_selected(previous["year"], previous["day"], push=False, resume_failed=True)


def solve_day(*, skip_commit: bool | None = None) -> int:
    settings = Settings.from_env()
    day = settings.day
    if day is None:
        day = toolkit.next_unsolved_day(settings.year)
        if day is None:
            print(f"All released AoC {settings.year} puzzles are complete on your account.")
            return 0
        print(f"==> Next unsolved challenge: AoC {settings.year} day {day}", flush=True)

    push = skip_commit is False and not skip_commit_enabled() and not settings.dry_run
    return _solve_selected(settings.year, day, push=push)


def replay_year(
    *,
    year: int,
    start_day: int,
    end_day: int | None = None,
    skip_commit: bool | None = None,
    continue_on_error: bool = False,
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
            raise ValueError(f"AoC {year} is not currently releasing puzzles; choose a past year.")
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
    completed = set()
    if not dry_run:
        settings = Settings.from_env()
        with AoCClient(settings.session, year) as client:
            completed = client.completed_days()

    failed = []
    solved = skipped = 0
    for day in range(start_day, last_day + 1):
        print(f"\n# {year} Day {day}")
        if day in completed:
            print(f"SKIP: {year} day {day} already complete on adventofcode.com")
            skipped += 1
            continue
        try:
            rc = _solve_selected(year, day, push=not dry_run and not should_skip)
        except (OSError, ValueError, httpx.HTTPError, subprocess.SubprocessError) as exc:
            print(f"ERROR: {year} day {day}: {exc}", file=sys.stderr)
            rc = 1
        if rc:
            failed.append(day)
            if not continue_on_error:
                break
        else:
            solved += 1

    print(f"==> {year}: {solved} succeeded, {skipped} skipped, {len(failed)} failed.")
    if failed:
        print("Failed days:", ", ".join(map(str, failed)), file=sys.stderr)
    return int(bool(failed))
