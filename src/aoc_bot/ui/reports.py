"""Local reporting, including usage snapshots from before SQLite history."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, datetime

from rich.console import Console
from rich.table import Table
from rich.text import Text

from aoc_bot.artifacts import ARTIFACT_DIR
from aoc_bot.storage.history import runs


def _reports(year: int | None) -> list[dict]:
    rows = [r for r in runs() if year is None or r["year"] == year]
    known = {(r["year"], r["day"]) for r in rows}
    for path in ARTIFACT_DIR.glob("*/*/opencode-usage.json"):
        try:
            event, day = int(path.parent.parent.name), int(path.parent.name)
            if (year is not None and year != event) or (event, day) in known:
                continue
            report = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(report, dict) or not isinstance(report.get("turns"), list):
                continue
            rows.append(
                {
                    **report,
                    "year": event,
                    "day": day,
                    "status": "legacy",
                    "started_at": datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(),
                }
            )
        except (ValueError, OSError):
            continue
    return sorted(rows, key=lambda r: r["started_at"], reverse=True)


def _elapsed(seconds: float) -> str:
    minutes, seconds_left = divmod(round(seconds), 60)
    return f"{minutes}:{seconds_left:02}"


def _model(row: dict) -> str:
    models = dict.fromkeys(turn["model"] for turn in row.get("turns", []) if turn.get("model"))
    return " + ".join(models) or "—"


def history(year: int | None = None, *, limit: int = 20) -> int:
    if limit < 1:
        raise ValueError("History limit must be positive.")
    rows = _reports(year)[:limit]
    console = Console()
    if not rows:
        console.print("No runs recorded.")
        return 0
    table = Table(title="Run history · newest first", title_justify="left", box=None)
    for name in ("UTC", "Puzzle", "Result", "Time", "Turns", "Model"):
        table.add_column(name, no_wrap=name != "Model")
    for row in rows:
        timestamp = datetime.fromisoformat(row["started_at"]).strftime("%y-%m-%d %H:%M")
        result = row["status"]
        style = {"complete": "green", "failed": "red", "legacy": "dim"}.get(result, "yellow")
        table.add_row(
            timestamp,
            f"{row['year']}/{row['day']:02}",
            Text(("dry " if row.get("dry_run") else "") + result, style=style),
            _elapsed(row.get("elapsed_seconds", 0)),
            str(len(row.get("turns", []))),
            Text(_model(row)),
        )
    console.print(table)
    if any(row["status"] == "legacy" for row in rows):
        console.print("Legacy rows use the report file time. Outcome unknown.", style="dim")
    return 0


def stats(year: int | None = None) -> int:
    rows = _reports(year)
    console = Console()
    if not rows:
        console.print("No runs recorded.")
        return 0
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        groups[_model(row)].append(row)
    table = Table(title=f"OpenCode · {year or 'all years'}", title_justify="left", box=None)
    table.add_column("Model")
    for name in ("Runs", "Turns", "Time", "Tokens", "Cost USD"):
        table.add_column(name, justify="right", no_wrap=True)
    for name, group in [*sorted(groups.items()), ("Total", rows)]:
        usage = [r["usage"] for r in group if r.get("usage")]
        tokens = sum(u.get(k, 0) for u in usage for k in ("input", "output", "reasoning"))
        cost = sum(u["cost"] for u in usage if u.get("cost") is not None)
        table.add_row(
            Text(name),
            str(len(group)),
            str(sum(len(r.get("turns", [])) for r in group)),
            _elapsed(sum(r.get("elapsed_seconds", 0) for r in group)),
            f"{tokens:,}" if usage else "—",
            f"{cost:,.4f}" if any(u.get("cost") is not None for u in usage) else "—",
            style="bold" if group is rows else None,
        )
    console.print(table)
    measured = sum(bool(row.get("usage")) for row in rows)
    console.print(
        f"Usage reported for {measured}/{len(rows)} runs. Tokens exclude cache. Time in minutes:seconds.",
        style="dim",
    )
    return 0
