from __future__ import annotations

import json
import os
import sys
from datetime import datetime

from aoc_bot.artifacts import (
    active_year_day,
    load_meta,
    prepared_dir,
    required_parts,
    resolve_year_day,
    write_artifacts,
    write_text,
)
from aoc_bot.client import AoCClient, SubmitResult, submit_with_retry
from aoc_bot.config import (
    EST,
    SUBMIT_COOLDOWN_SECONDS,
    Settings,
    current_aoc_day,
    is_historical_replay,
    max_event_day,
    resolve_day,
)
from aoc_bot.solver.local import LocalSolver
from aoc_bot.storage import history
from aoc_bot.workflow.validation import check_examples, part_test_result


def prepare() -> int:
    settings = Settings.from_env()
    day = resolve_day(settings)

    with AoCClient(settings.session, settings.year) as client:
        if is_historical_replay(settings.year, day):
            print(f"Historical replay — skipping unlock wait (year={settings.year}, day={day})")
            puzzle_input = client.get_input(day)
        else:
            print(f"Waiting for day {day} to unlock...")
            puzzle_input = client.wait_for_day_unlock(day)
        page = client.get_puzzle_page(day)

    meta = write_artifacts(
        settings.year,
        day,
        puzzle_input,
        page.part1_html,
        page.part2_html,
        page.title,
        stars=page.stars,
    )
    print(json.dumps(meta, indent=2))
    return 0


def next_unsolved_day(year: int | None = None) -> int | None:
    """Find the first released day that is not complete on the logged-in account."""
    settings = Settings.from_env()
    year = year or settings.year
    last_day = max_event_day(year)
    current_year = datetime.now(EST).year

    if year > current_year:
        raise ValueError(f"AoC {year} has not happened yet.")
    if year == current_year:
        unlocked_day = current_aoc_day(year)
        if unlocked_day is None:
            raise ValueError(
                f"AoC {year} is not currently releasing puzzles. Set AOC_YEAR to "
                "a past year to solve its archive."
            )
        last_day = min(last_day, unlocked_day)

    with AoCClient(settings.session, year) as client:
        return client.next_incomplete_day(last_day)


def refresh() -> int:
    settings = Settings.from_env()
    year, day = active_year_day(settings)
    puzzle_input = (prepared_dir(year, day) / "input.txt").read_text(encoding="utf-8")

    with AoCClient(settings.session, year) as client:
        page = client.get_puzzle_page(day)

    meta = write_artifacts(
        year,
        day,
        puzzle_input,
        page.part1_html,
        page.part2_html,
        page.title,
        stars=page.stars,
    )
    if meta.get("finale"):
        print(
            "Finale day — no Part 2 puzzle text; submit Part 2 after Part 1 to claim the last star."
        )
        print(json.dumps(meta, indent=2))
        return 0
    if not meta["has_part2"]:
        print("WARNING: Part 2 text not available yet — submit Part 1 first, then refresh again.")
        return 1
    print("Part 2 unlocked.")
    print(json.dumps(meta, indent=2))
    return 0


def puzzle(part: int) -> int:
    year, day = active_year_day()
    directory = prepared_dir(year, day)
    path = directory / f"puzzle-part{part}.md"
    if not path.exists():
        if part == 2 and load_meta(directory).get("finale"):
            print("Finale day — there is no Part 2 puzzle. Run submit 2 to claim the final star.")
            return 0
        print(f"ERROR: {path} not found.", file=sys.stderr)
        if part == 2:
            print(
                "Part 2 unlocks after Part 1 is accepted. Run: submit 1 → refresh", file=sys.stderr
            )
        return 1
    print(path.read_text(encoding="utf-8"))
    return 0


def assert_day() -> int:
    year, day = active_year_day()
    try:
        metadata = load_meta(prepared_dir(year, day))
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"OK: artifacts match {year} day {day} ({metadata.get('title', '')})")
    return 0


def _both_parts_complete_on_site() -> bool:
    settings = Settings.from_env()
    year, day = active_year_day(settings)
    dry_run = os.environ.get("AOC_DRY_RUN", "").lower() in {"1", "true", "yes"}
    if dry_run:
        return False

    with AoCClient(settings.session, year) as client:
        return client.both_parts_complete(day)


def both_parts_complete_on_site() -> bool:
    """True when adventofcode.com shows both parts complete for the active day."""
    return _both_parts_complete_on_site()


def day_complete_on_site() -> int:
    """Exit 0 when adventofcode.com shows both parts complete for the active day."""
    if _both_parts_complete_on_site():
        year, day = active_year_day()
        print(f"SKIP: {year} day {day} already complete on adventofcode.com")
        return 0
    return 1


def submit_all_parts() -> tuple[int, str]:
    """Submit every required part. Returns (0, '') on success or (1, feedback) on failure."""
    if os.environ.get("AOC_DRY_RUN", "").lower() in {"1", "true", "yes"}:
        print("DRY RUN — submit skipped")
        return 0, ""

    rc, feedback = submit_part(part=1)
    if rc != 0:
        return rc, feedback

    year, day = active_year_day()
    meta = load_meta(prepared_dir(year, day))
    if not meta.get("finale") and not meta.get("has_part2"):
        if refresh() != 0:
            print("WARNING: Part 2 text not refreshed — submitting anyway", file=sys.stderr)

    return submit_part(part=2)


def check_day(*, files_only: bool = False, quiet: bool = False) -> int:
    year, day = resolve_year_day()
    parts = required_parts(year, day)
    solver = LocalSolver()

    for part in parts:
        if not solver.part_path(year, day, part).exists():
            return 1

    if files_only:
        return 0

    puzzle_input = (prepared_dir(year, day) / "input.txt").read_text(encoding="utf-8")
    for part in parts:
        ok, _detail = part_test_result(
            year=year,
            day=day,
            part=part,
            puzzle_input=puzzle_input,
            solver=solver,
        )
        if not ok:
            return 1

    scope = "part 1" if parts == [1] else "parts 1–2"
    if not quiet:
        print(f"SKIP: {year} day {day} already solved ({scope} pass local tests)")
    return 0


def day_fully_solved() -> bool:
    """True when local tests pass and adventofcode.com shows both parts complete."""
    if check_day(files_only=True, quiet=True) != 0:
        return False
    if prepare() != 0:
        return False
    if assert_day() != 0:
        return False
    if check_day(quiet=True) != 0:
        return False
    return both_parts_complete_on_site()


def _submission_answer(year: int, day: int, part: int) -> str:
    directory = prepared_dir(year, day)
    if part == 2 and load_meta(directory).get("finale"):
        return "0"
    check_examples(part)
    puzzle_input = (directory / "input.txt").read_text(encoding="utf-8")
    try:
        return (
            LocalSolver()
            .solve(
                year=year,
                day=day,
                part=part,
                puzzle_html="",
                puzzle_input=puzzle_input,
            )
            .answer
        )
    except Exception as exc:
        raise ValueError(f"Part {part} failed on the puzzle input: {exc}") from exc


def submit_part(*, part: int, rejected_answers: set[str] | None = None) -> tuple[int, str]:
    """Return code 0 for acceptance, 1 for an answer to revise, or 2 for a site failure."""
    if os.environ.get("AOC_DRY_RUN", "").lower() in {"1", "true", "yes"}:
        print("DRY RUN — submit skipped")
        return 0, ""

    settings = Settings.from_env()
    year, day = active_year_day(settings)
    try:
        answer = _submission_answer(year, day, part)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1, str(exc)
    key = history.submission_key(year, day, part, answer)
    previous = history.rejection(key)
    if previous is not None or (rejected_answers is not None and answer in rejected_answers):
        message = "AoC already rejected this answer. Change the solution before submitting again."
        if previous:
            message += f" {previous}"
        print(message, file=sys.stderr)
        return 1, message

    with AoCClient(settings.session, year) as client:
        outcome = submit_with_retry(client, day, part, answer, cooldown=SUBMIT_COOLDOWN_SECONDS)
    history.record_submission(key, outcome.result.value, outcome.feedback)
    print(f"Submitted part {part} answer: {answer}")
    print(f"Result: {outcome.result.value}")
    if outcome.feedback:
        print(outcome.feedback)

    if outcome.result in (SubmitResult.CORRECT, SubmitResult.ALREADY_COMPLETE):
        directory = prepared_dir(year, day)
        metadata = load_meta(directory)
        metadata["stars"] = max(part, metadata.get("stars", 0))
        write_text(directory / "meta.json", json.dumps(metadata, indent=2))
        print(f"OK part {part} accepted")
        return 0, ""

    feedback = outcome.feedback or f"Unexpected result for part {part}: {outcome.result.value}"
    if outcome.result == SubmitResult.WRONG:
        if rejected_answers is not None:
            rejected_answers.add(answer)
        print(f"WRONG answer for part {part} — fix the solution and retry", file=sys.stderr)
        return 1, feedback

    print(f"Unexpected result: {outcome.result.value}", file=sys.stderr)
    return 2, feedback


def submit(part: int) -> int:
    rc, _feedback = submit_part(part=part)
    return rc


def meta() -> int:
    year, day = active_year_day()
    print((prepared_dir(year, day) / "meta.json").read_text(encoding="utf-8"))
    return 0


def input_path() -> int:
    year, day = active_year_day()
    path = prepared_dir(year, day) / "input.txt"
    if not path.exists():
        print("ERROR: run prepare first", file=sys.stderr)
        return 1
    print(path.resolve())
    return 0


def verify() -> int:
    if assert_day() != 0:
        return 1

    year, day = active_year_day()
    parts = required_parts(year, day)
    solver = LocalSolver()
    for part in parts:
        path = solver.part_path(year, day, part)
        if not path.exists():
            print(f"ERROR: missing solution file {path}", file=sys.stderr)
            return 1

    print("Post-agent check passed")
    return 0
