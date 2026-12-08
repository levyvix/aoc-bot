from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile

from aoc_bot.config import Settings, is_finale_day, resolve_day
from aoc_bot.solution_paths import ensure_solution_dir, part_file, solution_dir
from aoc_bot.solver.base import strip_html

ARTIFACT_DIR = Path(".aoc")
PROMPT_TEMPLATE = Path("prompts/autonomous.md.template")


def day_dir(year: int, day: int) -> Path:
    return ARTIFACT_DIR / str(year) / str(day)


def load_meta(directory: Path = ARTIFACT_DIR) -> dict:
    path = directory / "meta.json"
    if not path.exists():
        raise ValueError(f"Missing {path}. Run prepare first.")
    return json.loads(path.read_text(encoding="utf-8"))


def active_year_day(settings: Settings | None = None) -> tuple[int, int]:
    """AOC_YEAR/AOC_DAY env wins over stale meta.json."""
    env_year = os.environ.get("AOC_YEAR")
    env_day = os.environ.get("AOC_DAY")
    if env_year and env_day:
        return int(env_year), int(env_day)
    if (ARTIFACT_DIR / "meta.json").exists():
        meta = load_meta()
        return int(env_year or meta["year"]), int(env_day or meta["day"])
    settings = settings or Settings.from_env()
    return settings.year, resolve_day(settings)


def resolve_year_day() -> tuple[int, int]:
    year = int(os.environ.get("AOC_YEAR", str(date.today().year)))
    day_raw = os.environ.get("AOC_DAY")
    if not day_raw:
        raise ValueError("AOC_DAY is required")
    return year, int(day_raw)


def prepared_dir(year: int, day: int) -> Path:
    directory = day_dir(year, day)
    if (directory / "meta.json").exists():
        meta = load_meta(directory)
    else:
        # Reuse artifacts prepared by versions that kept one day at the root.
        if not (ARTIFACT_DIR / "meta.json").exists():
            raise ValueError(f"No artifacts for {year} day {day}. Run prepare first.")
        meta = load_meta()
        if meta.get("scoped"):
            raise ValueError(f"No artifacts for {year} day {day}. Run prepare first.")
        directory = ARTIFACT_DIR
    meta_year, meta_day = int(meta["year"]), int(meta["day"])
    if meta_year != year or meta_day != day:
        raise ValueError(
            f"Prepared artifacts are for {meta_year} day {meta_day}, "
            f"but expected {year} day {day}. Run prepare first."
        )
    return directory


def write_text(path: Path, content: str) -> None:
    file = NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    temp = Path(file.name)
    try:
        with file:
            file.write(content)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def write_artifacts(
    year: int,
    day: int,
    puzzle_input: str,
    part1_html: str,
    part2_html: str | None,
    title: str,
    *,
    stars: int = 0,
) -> dict:
    directory = day_dir(year, day)
    directory.mkdir(parents=True, exist_ok=True)
    write_text(directory / "input.txt", puzzle_input)
    write_text(directory / "puzzle-part1.md", strip_html(part1_html))

    part2_path = directory / "puzzle-part2.md"
    if part2_html:
        write_text(part2_path, strip_html(part2_html))
    else:
        part2_path.unlink(missing_ok=True)

    ensure_solution_dir(year, day)

    meta = {
        "day": day,
        "year": year,
        "scoped": True,
        "title": title,
        "has_part2": part2_html is not None,
        "stars": max(stars, int(part2_html is not None)),
        "finale": is_finale_day(year, day),
        "input_bytes": len(puzzle_input.encode("utf-8")),
        "solution_dir": str(solution_dir(year, day)),
        "part1_file": str(part_file(year, day, 1)),
        "part2_file": str(part_file(year, day, 2)),
    }
    contents = json.dumps(meta, indent=2)
    write_text(directory / "meta.json", contents)
    write_text(ARTIFACT_DIR / "meta.json", contents)
    return meta


def required_parts(year: int, day: int) -> list[int]:
    dry_run = os.environ.get("AOC_DRY_RUN", "").lower() in {"1", "true", "yes"}
    return [1] if dry_run or is_finale_day(year, day) else [1, 2]


def skip_commit_enabled() -> bool:
    return os.environ.get("AOC_SKIP_COMMIT", "").lower() in {"1", "true", "yes"}
