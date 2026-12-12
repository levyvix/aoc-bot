"""Offline validation and a one-shot release watcher."""

import time
from datetime import datetime
from pathlib import Path

from aoc_bot import replay, toolkit
from aoc_bot.artifacts import day_dir
from aoc_bot.config import EST, max_event_day, selected_day


def next_release(now: datetime) -> datetime:
    local = now.astimezone(EST)
    year = local.year
    if local.month < 12:
        return datetime(year, 12, 1, tzinfo=EST)
    if local.day >= max_event_day(year):
        return datetime(year + 1, 12, 1, tzinfo=EST)
    return datetime(year, 12, local.day + 1, tzinfo=EST)


def watch(*, solve: bool) -> int:
    target = next_release(datetime.now(EST))
    print(f"Waiting for {target.isoformat()} (New York). Press Ctrl+C to cancel.")
    while (remaining := target.timestamp() - time.time()) > 0:
        time.sleep(min(remaining, 60))
    with selected_day(target.year, target.day):
        return replay.solve_day() if solve else toolkit.prepare()


def validate_solutions(year: int | None, day: int | None, part: int | None) -> int:
    passed = failed = missing = 0
    for path in sorted(Path("solutions").glob("*/*/part[12].py")):
        _, y, d, filename = path.parts
        if not y.isdecimal() or not d.isdecimal():
            continue
        key = (int(y), int(d), int(filename[4]))
        if any(
            want is not None and want != got
            for want, got in zip((year, day, part), key, strict=True)
        ):
            continue
        print(path)
        fixtures = day_dir(key[0], key[1]) / f"examples-part{key[2]}.json"
        if not fixtures.is_file():
            print(f"UNVERIFIED Missing {fixtures}")
            missing += 1
            continue
        try:
            toolkit.check_examples(key[2], year=key[0], day=key[1])
        except (OSError, ValueError, KeyError) as exc:
            print(f"FAIL {exc}")
            failed += 1
        else:
            passed += 1
    print(f"{passed} passed, {failed} failed, {missing} unverified")
    if not passed and not failed and not missing:
        raise ValueError("No matching local solutions.")
    return int(bool(failed or missing))
