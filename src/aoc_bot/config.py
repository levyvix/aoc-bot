from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

AOC_BASE_URL = "https://adventofcode.com"
USER_AGENT = "aoc-bot/0.1 (local Advent of Code helper; +https://github.com/levyvix/aoc-bot)"
EST = ZoneInfo("America/New_York")

# AoC asks automations to stay under ~1 request / 15 min; submissions are 1/min.
SUBMIT_COOLDOWN_SECONDS = 60
POLL_INTERVAL_SECONDS = 2
MAX_UNLOCK_WAIT_SECONDS = 120


@dataclass(frozen=True)
class Settings:
    session: str
    year: int
    day: int | None
    dry_run: bool

    @classmethod
    def from_env(cls) -> Settings:
        today = datetime.now(EST).date()
        year = int(os.environ.get("AOC_YEAR", today.year))
        day_raw = os.environ.get("AOC_DAY")
        day = int(day_raw) if day_raw else None

        session = os.environ.get("AOC_SESSION", "") or _session_from_dotenv()
        if not session:
            raise ValueError(
                "AoC session is missing. Set AOC_SESSION or add it to the local .env file."
            )

        return cls(
            session=session,
            year=year,
            day=day,
            dry_run=os.environ.get("AOC_DRY_RUN", "").lower() in {"1", "true", "yes"},
        )


def _session_from_dotenv() -> str:
    """Read only AOC_SESSION from the ignored local .env file."""
    env_file = Path(".env")
    if not env_file.is_file():
        return ""
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("export "):
            line = line[7:].strip()
        if line.startswith("AOC_SESSION="):
            value = line.partition("=")[2].strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            return value
    return ""


def current_aoc_day(year: int | None = None) -> int | None:
    """Return today's AoC day number (1-25) in US Eastern, or None outside December."""
    now = datetime.now(EST)
    if now.month != 12:
        return None
    event_year = year or now.year
    if now.year != event_year:
        return None
    return now.day


def max_event_day(year: int) -> int:
    """Last puzzle day for an event year (12 from 2025 onward, 25 before)."""
    if year >= 2025:
        return 12
    return 25


def is_finale_day(year: int, day: int) -> bool:
    """True on the last puzzle day of an event (finale star, no real Part 2 puzzle)."""
    return day == max_event_day(year)


def is_historical_replay(year: int, day: int) -> bool:
    """True when the puzzle day is already in the past (skip midnight unlock polling)."""
    now = datetime.now(EST)
    if year < now.year:
        return True
    if year > now.year:
        return False
    if now.month < 12:
        return False
    if now.month > 12:
        return True
    return day < now.day


def resolve_day(settings: Settings) -> int:
    if settings.day is not None:
        return settings.day
    day = current_aoc_day(settings.year)
    if day is None:
        raise ValueError(
            "No AOC_DAY set and today is not an active Advent of Code day "
            f"(year={settings.year}, eastern date={datetime.now(EST).date()})"
        )
    return day


@contextmanager
def selected_day(year: int, day: int) -> Iterator[None]:
    values = {"AOC_YEAR": str(year), "AOC_DAY": str(day)}
    previous = {key: os.environ.get(key) for key in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
