from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import httpx

from aoc_bot.agent import choose_model, run_agent
from aoc_bot.config import Settings
from aoc_bot.artifacts import active_year_day, skip_commit_enabled
from aoc_bot.git_push import push_solutions
from aoc_bot.prompt import render_prompt
from aoc_bot.replay import replay_year, solve_day
from aoc_bot import toolkit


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
    sub.add_parser("render-prompt", help="Write the autonomous agent prompt for the selected puzzle")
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
                    skip_commit=skip,
                )
    except (ValueError, OSError, httpx.HTTPError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except KeyError as exc:
        print(f"ERROR: missing required env var {exc}", file=sys.stderr)
        return 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
