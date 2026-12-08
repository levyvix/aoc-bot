from __future__ import annotations

import os

from aoc_bot.artifacts import (
    PROMPT_TEMPLATE,
    active_year_day,
    day_dir,
    load_meta,
    prepared_dir,
    write_text,
)
from aoc_bot.solution_paths import part_file


def render_prompt(
    *, part: int | None = None, continuation: bool = False, feedback: str = ""
) -> int:
    year, day = active_year_day()
    prepared = prepared_dir(year, day)
    metadata = load_meta(prepared)
    directory = day_dir(year, day)

    if part is None:
        dry_run = os.environ.get("AOC_DRY_RUN", "").lower() in {"1", "true", "yes"}
        part = 1 if dry_run else min(2, metadata.get("stars", int(metadata.get("has_part2", False))) + 1)

    task = (
        f"Part {part}: read `{prepared / f'puzzle-part{part}.md'}`, "
        f"write `{part_file(year, day, part)}` and `{directory / f'examples-part{part}.json'}`."
    )
    if feedback:
        task += f"\n\nPrevious attempt: {feedback.strip()[:1000]}"
    if continuation:
        prompt = task + "\n"
    else:
        prompt = (
            PROMPT_TEMPLATE.read_text(encoding="utf-8")
            .replace("{{YEAR}}", str(year))
            .replace("{{DAY}}", str(day))
            .replace("{{TITLE}}", metadata.get("title", "Advent of Code"))
            .replace("{{TASK}}", task)
        )

    directory.mkdir(parents=True, exist_ok=True)
    output = directory / "prompt.md"
    write_text(output, prompt)
    print(f"Wrote {output} ({len(prompt.encode('utf-8'))} bytes)")
    return 0
