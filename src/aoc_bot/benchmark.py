"""Compare fresh model attempts against the same previously saved examples."""

import json
import shutil
import time
from contextlib import chdir
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from rich.console import Console
from rich.table import Table

from aoc_bot import agent, toolkit
from aoc_bot.artifacts import PROMPT_TEMPLATE, day_dir, prepared_dir, write_text
from aoc_bot.config import selected_day
from aoc_bot.prompt import render_prompt
from aoc_bot.solution_paths import ensure_solution_dir
from aoc_bot.solver.local import LocalSolver


def _answer(year: int, day: int, part: int, data: str) -> str:
    return (
        LocalSolver().solve(year=year, day=day, part=part, puzzle_input=data, puzzle_html="").answer
    )


def _trial(year: int, day: int, part: int, model: str, reference: tuple[str, str] | None) -> dict:
    source = prepared_dir(year, day).resolve()
    fixtures = (day_dir(year, day) / f"examples-part{part}.json").read_text()
    sessions: list[str] = []
    result: dict = {"year": year, "day": day, "part": part, "model": model, "passed": False}
    with TemporaryDirectory(prefix="aoc-benchmark-") as tmp:
        root = Path(tmp) / "work"
        profile = Path(tmp) / "profile"
        profile.mkdir(mode=0o700)
        work = root / day_dir(year, day)
        work.mkdir(parents=True)
        (root / PROMPT_TEMPLATE).parent.mkdir()
        shutil.copyfile(PROMPT_TEMPLATE, root / PROMPT_TEMPLATE)
        shutil.copyfile("opencode.json", root / "opencode.json")
        for name in ["meta.json", *(f"puzzle-part{i}.md" for i in range(1, part + 1))]:
            shutil.copyfile(source / name, work / name)
        with chdir(root), selected_day(year, day):
            ensure_solution_dir(year, day)
            render_prompt(part=part)
            prompt = work / "prompt.md"
            write_text(
                prompt,
                "Benchmark rules: You may consult the advisor. Solve independently from the supplied puzzle. Never look up existing solutions, previous runs or external answers. Work only in /work.\n"
                + prompt.read_text(),
            )
            started = time.monotonic()
            rc = agent.run_agent(
                model=model,
                agent_name="aoc",
                session_id_callback=sessions.append,
                benchmark_profile=profile,
            )
            result["seconds"] = round(time.monotonic() - started, 3)
            result["usage"] = (
                agent.session_usage(sessions[0], benchmark_profile=profile, model=model)
                if sessions
                else None
            )
            result["exit_code"] = rc
            if not rc:
                try:
                    write_text(work / f"examples-part{part}.json", fixtures)
                    toolkit.check_examples(part, year=year, day=day)
                    if reference:
                        data, expected = reference
                        if _answer(year, day, part, data) != expected:
                            raise ValueError("Local reference answer differs")
                except (OSError, ValueError, KeyError) as exc:
                    print(f"Validation failed for {model}: {exc}")
                else:
                    result["passed"] = True
    result["verified_input"] = reference is not None and result["passed"]
    return result


def benchmark(
    year: int,
    days: list[int],
    part: int,
    models: list[str],
    *,
    verify_input: bool = False,
    select_best: bool = False,
) -> int:
    days = list(dict.fromkeys(days))
    models = list(dict.fromkeys(models))
    references: dict[int, tuple[str, str]] = {}
    # Validate the whole selection before spending any model calls.
    for day in days:
        directory = prepared_dir(year, day)
        fixtures = day_dir(year, day) / f"examples-part{part}.json"
        for file in [fixtures, *(directory / f"puzzle-part{i}.md" for i in range(1, part + 1))]:
            if not file.is_file():
                raise ValueError(f"Benchmark needs {file}")
        examples = json.loads(fixtures.read_text())
        if (
            not isinstance(examples, list)
            or not examples
            or any(
                not isinstance(e, dict)
                or not isinstance(e.get("input"), str)
                or not isinstance(e.get("expected"), str)
                or not isinstance(e.get("options", {}), dict)
                for e in examples
            )
        ):
            raise ValueError(f"Invalid saved examples in {fixtures}")
        if verify_input:
            data = (directory / "input.txt").read_text()
            references[day] = data, _answer(year, day, part, data)
    path = Path(".aoc/benchmarks") / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    table = Table("Model", "Days passed", "Total time", "Tokens", "Cost (USD)")
    ranking: list[tuple[int, float, str]] = []
    for model in models:
        trials = []
        for day in days:
            trial = _trial(year, day, part, model, references.get(day))
            rows.append(trial)
            trials.append(trial)
            write_text(path, json.dumps(rows, indent=2) + "\n")
        usage = [r["usage"] for r in trials if r["usage"]]
        tokens = sum(u[k] for u in usage for k in ("input", "output", "reasoning"))
        total = sum(r["seconds"] for r in trials)
        complete = len(usage) == len(trials)
        passed = sum(t["passed"] for t in trials)
        if passed:
            ranking.append((-passed, total, model))
        table.add_row(
            model,
            f"{passed}/{len(days)}",
            f"{total:.1f}s",
            str(tokens) if complete else "—",
            f"{sum(u['cost'] for u in usage):.4f}"
            if complete and all("cost" in u for u in usage)
            else "—",
        )
    Console(markup=False).print(table)
    print(f"Results saved to {path}")
    if not ranking:
        return 1
    best = min(ranking)[2]
    print(f"Highest pass count, then shortest total time: {best}")
    if select_best:
        agent.save_model(best)
    return 0
