from __future__ import annotations

import argparse
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import httpx

from aoc_bot import toolkit
from aoc_bot.agent import choose_model, run_agent
from aoc_bot.artifacts import active_year_day, skip_commit_enabled
from aoc_bot.config import Settings
from aoc_bot.git_push import push_solutions
from aoc_bot.prompt import render_prompt
from aoc_bot.replay import replay_year, solve_day


def _add_part_commands(sub: argparse._SubParsersAction) -> None:
    for name in ("puzzle", "submit", "check-examples"):
        parser = sub.add_parser(name, help=f"{name} for a puzzle part (1 or 2)")
        parser.add_argument("part", type=int, choices=(1, 2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="aoc",
        description="Solve the next incomplete Advent of Code puzzle locally with OpenCode",
    )
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("prepare", help="Fetch input and puzzle text from adventofcode.com")
    sub.add_parser("refresh", help="Re-fetch puzzle page (after Part 1 accepted)")
    sub.add_parser("meta", help="Print metadata for the selected puzzle")
    sub.add_parser("input-path", help="Print path to puzzle input file")
    sub.add_parser("assert-day", help="Exit 1 if prepared artifacts do not match AOC_YEAR/AOC_DAY")
    sub.add_parser(
        "render-prompt", help="Write the autonomous agent prompt for the selected puzzle"
    )
    sub.add_parser("verify", help="Post-agent sanity check (assert-day + solution files)")
    sub.add_parser("model", help="Choose and save an OpenCode model for this project")

    check = sub.add_parser("check-day", help="Exit 0 if day is already solved")
    check.add_argument(
        "--files-only",
        action="store_true",
        help="Only check solution files exist (no AoC fetch, no session)",
    )

    agent = sub.add_parser("run-agent", help="Run OpenCode against the selected puzzle prompt")
    agent.add_argument("--prompt", type=Path, default=None)
    agent.add_argument("--output", type=Path, default=None)
    agent.add_argument("--model", default=None)

    push = sub.add_parser("push", help="Commit and push solutions for the current day")
    push.add_argument("--year", type=int, default=None)
    push.add_argument("--day", type=int, default=None)

    solve = sub.add_parser(
        "solve-day",
        help="Solve the next incomplete challenge (push is opt-in)",
    )
    solve.add_argument(
        "--skip-commit",
        action="store_true",
        help="Do not push solutions (also respects AOC_SKIP_COMMIT)",
    )
    solve.add_argument(
        "--push",
        action="store_true",
        help="Commit and push the solution after it is accepted",
    )

    batch = sub.add_parser(
        "batch",
        aliases=["replay-year"],
        help="Solve every incomplete released day in a year",
    )
    batch.add_argument("--year", type=int, default=None)
    batch.add_argument("--start", type=int, default=None)
    batch.add_argument("--end", type=int, default=None)
    batch.add_argument(
        "--skip-commit",
        action="store_true",
        help="Do not push solutions (also respects AOC_SKIP_COMMIT)",
    )
    batch.add_argument(
        "--push",
        action="store_true",
        help="Commit and push each solution after it is accepted",
    )

    batch.add_argument(
        "--continue-on-error", action="store_true", help="Finish the range and report failed days"
    )
    sub.add_parser("resume", help="Resume the last unfinished solve in the current dry-run mode")
    sub.add_parser("doctor", help="Check local installation and configuration")
    status = sub.add_parser("status", help="Show the Advent of Code calendar")
    status.add_argument("--year", type=int)
    status.add_argument("--offline", action="store_true")
    stats = sub.add_parser("stats", help="Summarize saved runs")
    stats.add_argument("--year", type=int)
    history = sub.add_parser("history", help="List recent runs")
    history.add_argument("--year", type=int)
    history.add_argument("--limit", type=int, default=20)
    watch = sub.add_parser(
        "watch", help="Wait for the next Eastern midnight release and prepare it"
    )
    watch.add_argument(
        "--solve", action="store_true", help="Solve and submit on release unless in dry-run mode"
    )
    test = sub.add_parser("test", help="Run saved examples offline")
    selection = test.add_mutually_exclusive_group(required=True)
    selection.add_argument("--all", action="store_true")
    selection.add_argument("--day", type=int)
    test.add_argument("--year", type=int)
    test.add_argument("--part", type=int, choices=(1, 2))
    benchmark = sub.add_parser(
        "benchmark", help="Compare models on saved puzzles without submitting"
    )
    benchmark.add_argument(
        "--verify-input",
        action="store_true",
        help="Also compare real input answers against local solutions",
    )
    benchmark.add_argument(
        "--select-best",
        action="store_true",
        help="Save the most successful model, breaking ties by time",
    )
    benchmark.add_argument("--year", required=True, type=int)
    benchmark.add_argument("--days", required=True, nargs="+", type=int)
    benchmark.add_argument("--part", type=int, choices=(1, 2), default=1)
    benchmark.add_argument("--models", required=True, nargs="+", metavar="PROVIDER/MODEL")

    _add_part_commands(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(line_buffering=True)

    args = build_parser().parse_args(argv)

    try:
        match args.command:
            case None:
                return solve_day()
            case "resume":
                from aoc_bot.replay import resume

                return resume()
            case "watch":
                from aoc_bot.commands import watch

                return watch(solve=args.solve)
            case "benchmark":
                from aoc_bot.benchmark import benchmark

                return benchmark(
                    args.year,
                    args.days,
                    args.part,
                    args.models,
                    verify_input=args.verify_input,
                    select_best=args.select_best,
                )
            case "test":
                from aoc_bot.commands import validate_solutions

                return validate_solutions(args.year, args.day, args.part)
            case "history" | "status" | "doctor" | "stats":
                from aoc_bot import ui

                if args.command == "doctor":
                    return ui.doctor()
                if args.command == "history":
                    if args.limit < 1:
                        raise ValueError("--limit must be positive")
                    return ui.history(args.year, limit=args.limit)
                if args.command == "status":
                    return ui.status(args.year, offline=args.offline)
                return ui.stats(args.year)
            case "prepare":
                return toolkit.prepare()
            case "refresh":
                return toolkit.refresh()
            case "meta":
                return toolkit.meta()
            case "input-path":
                return toolkit.input_path()
            case "assert-day":
                return toolkit.assert_day()
            case "check-day":
                return toolkit.check_day(files_only=args.files_only)
            case "puzzle":
                return toolkit.puzzle(args.part)
            case "submit":
                return toolkit.submit(args.part)
            case "check-examples":
                return toolkit.check_examples(args.part)
            case "render-prompt":
                return render_prompt()
            case "verify":
                return toolkit.verify()
            case "model":
                choose_model()
                return 0
            case "run-agent":
                return run_agent(
                    prompt_file=args.prompt,
                    output_file=args.output,
                    model=args.model,
                    agent_name="aoc",
                )
            case "push":
                if os.environ.get("AOC_DRY_RUN", "").lower() in {"1", "true", "yes"}:
                    print("DRY RUN — push skipped")
                    return 0
                year = args.year
                day = args.day
                if year is None or day is None:
                    active_year, active_day = active_year_day()
                    year = year if year is not None else active_year
                    day = day if day is not None else active_day
                return push_solutions(year, day)
            case "solve-day":
                skip = args.skip_commit or not args.push or skip_commit_enabled()
                return solve_day(skip_commit=skip)
            case "batch" | "replay-year":
                settings = Settings.from_env()
                year = args.year or settings.year
                start = (
                    args.start
                    if args.start is not None
                    else int(os.environ.get("AOC_START_DAY", "1"))
                )
                end = args.end
                if end is None and os.environ.get("AOC_END_DAY"):
                    end = int(os.environ["AOC_END_DAY"])
                skip = args.skip_commit or not args.push or skip_commit_enabled()
                return replay_year(
                    year=year,
                    start_day=start,
                    end_day=end,
                    continue_on_error=args.continue_on_error,
                    skip_commit=skip,
                )
    except KeyboardInterrupt:
        print("Cancelled.", file=sys.stderr)
        return 130
    except (ValueError, OSError, httpx.HTTPError, sqlite3.Error, subprocess.SubprocessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except KeyError as exc:
        print(f"ERROR: missing required env var {exc}", file=sys.stderr)
        return 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
