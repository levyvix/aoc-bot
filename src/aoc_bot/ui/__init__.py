"""Terminal views for the solver. Diagnostics and reports work without a session."""

from __future__ import annotations

import json
import os
import shutil
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.table import Table
from rich.text import Text

from aoc_bot.agent import MODEL_CONFIG
from aoc_bot.artifacts import ARTIFACT_DIR, PROMPT_TEMPLATE, day_dir, load_meta, write_text
from aoc_bot.client import AoCClient
from aoc_bot.config import EST, Settings, max_event_day
from aoc_bot.ui.reports import history, stats

__all__ = ["doctor", "history", "progress", "stats", "status"]


@contextmanager
def progress(
    year: int,
    day: int,
    part: int,
    model: str,
    attempt: int,
    limit: int,
) -> Iterator[None]:
    """Keep a live timer below OpenCode's streaming transcript in interactive terminals."""
    console = Console()
    if not console.is_terminal or console.is_dumb_terminal:
        yield
        return
    label = f"{year} · Day {day} · Part {part} · Turn {attempt}/{limit} · {model}"
    with Progress(
        SpinnerColumn(),
        TextColumn("{task.description}", markup=False),
        TimeElapsedColumn(),
        console=console,
        refresh_per_second=4,
        transient=True,
    ) as display:
        task = display.add_task(label, total=None)
        try:
            yield
        finally:
            display.stop_task(task)
            elapsed = display.tasks[0].elapsed or 0
    console.print(Text(f"Turn {attempt} took {elapsed:.1f}s", style="dim"))


def status(year: int | None = None, *, offline: bool = False) -> int:
    now = datetime.now(EST)
    if year is None:
        year = int(os.environ.get("AOC_YEAR", now.year))
    if not 2015 <= year <= now.year:
        raise ValueError(f"Choose a year between 2015 and {now.year}.")
    last = max_event_day(year)
    cache = ARTIFACT_DIR / str(year) / "calendar.json"
    if offline:
        stars = {}
        updated = 0
        if cache.is_file():
            updated = cache.stat().st_mtime_ns
            stars = {int(k): int(v) for k, v in json.loads(cache.read_text()).items()}
        for day in range(1, last + 1):
            directory = day_dir(year, day)
            path = directory / "meta.json"
            if path.is_file() and path.stat().st_mtime_ns >= updated:
                meta = load_meta(directory)
                if meta.get("day") == day and meta.get("year") == year:
                    stars[day] = int(meta.get("stars", int(bool(meta.get("has_part2")))))
    else:
        with AoCClient(Settings.from_env().session, year) as client:
            stars = client.calendar_stars()
        cache.parent.mkdir(parents=True, exist_ok=True)
        write_text(cache, json.dumps(stars))

    if any(count not in (0, 1, 2) for count in stars.values()):
        raise ValueError("Invalid star count in calendar.")

    console = Console()
    source = "Local snapshots" if offline else "Account"
    console.print(
        Text(
            f"Advent of Code {year} · {source} · {sum(stars.values())}/{2 * last} stars",
            style="bold",
        )
    )
    width = min(6 if last == 12 else 5, max(1, console.width // 9))
    grid = Table.grid(padding=(0, 2))
    for _ in range(width):
        grid.add_column()
    cells = []
    for day in range(1, last + 1):
        released = year < now.year or (now.month == 12 and now.day >= day)
        count = stars.get(day)
        if count is None:
            symbol = "??" if offline and released else "··" if released else "— "
        else:
            symbol = ("··", "★·", "★★")[count]
        cells.append(Text(f"{day:02} {symbol}", style="bold yellow" if count else "dim"))
    for start in range(0, last, width):
        grid.add_row(*cells[start : start + width])
    console.print(grid)
    console.print(
        "★ earned   · pending   — locked" + ("   ? no local data" if offline else ""), style="dim"
    )
    if offline:
        console.print(
            "Snapshots can lag behind submissions. Run aoc status to refresh from the account."
        )
    return 0


def doctor() -> int:
    table = Table(title="Local diagnostics", title_justify="left", box=None, padding=(0, 1))
    table.add_column("Check")
    table.add_column("Result")
    table.add_column("Details")
    failures = 0

    def check(name: str, ok: bool, message: str, *, optional: bool = False) -> None:
        nonlocal failures
        if not ok and not optional:
            failures += 1
        label = "OK" if ok else "WARN" if optional else "FAIL"
        table.add_row(
            name,
            Text(label, style={"OK": "green", "WARN": "yellow", "FAIL": "red"}[label]),
            Text(message),
        )

    check("Python", sys.version_info >= (3, 12), sys.version.split()[0])
    opencode = shutil.which("opencode")
    check("OpenCode", bool(opencode), opencode or "Install opencode and add it to PATH.")
    check("Prompt", PROMPT_TEMPLATE.is_file(), str(PROMPT_TEMPLATE))
    data = ARTIFACT_DIR if ARTIFACT_DIR.exists() else Path.cwd()
    check("Storage", data.is_dir() and os.access(data, os.W_OK | os.X_OK), str(ARTIFACT_DIR))
    try:
        Settings.from_env()
    except (ValueError, OSError):
        check("Session", False, "Check AOC_SESSION, AOC_YEAR and AOC_DAY.")
    else:
        check("Session", True, "Configured. Login was not tested.")
    dotenv = Path(".env")
    if os.name == "posix" and dotenv.is_file() and dotenv.stat().st_mode & 0o077:
        check(".env", False, "Restrict file permissions with chmod 600 .env.", optional=True)
    model = os.environ.get("OPENCODE_MODEL")
    try:
        if not model and MODEL_CONFIG.is_file():
            model = json.loads(MODEL_CONFIG.read_text(encoding="utf-8")).get("opencode_model")
    except (ValueError, AttributeError, OSError):
        check("Model", False, f"Check {MODEL_CONFIG}.")
    else:
        check(
            "Model",
            bool(model),
            "Configured" if model else "Select one with aoc model.",
            optional=True,
        )
    mode = os.environ.get("AOC_SOLVER_SANDBOX", "auto")
    available = sys.platform == "linux" and bool(shutil.which("bwrap"))
    if mode not in ("auto", "required", "process"):
        check("Sandbox", False, "Choose auto, required or process.")
    elif mode == "process" or not available:
        check(
            "Sandbox",
            False,
            "Process limits only. Bubblewrap disabled or unavailable.",
            optional=mode != "required",
        )
    else:
        check("Sandbox", True, "Bubblewrap installed. Kernel support was not tested.")
    Console().print(table)
    return int(bool(failures))
