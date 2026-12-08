from __future__ import annotations

import os

from aoc_bot.artifacts import (
    PROMPT_TEMPLATE, active_year_day, day_dir, load_meta, prepared_dir, write_text,
)
from aoc_bot.config import is_finale_day


def _part1_workflow(*, year: str, day: str, submit_p1: str) -> str:
    return (
        "## Part 1 workflow\n\n"
        f'1. `meta` → confirm `"day": {day}` and `"year": {year}` → `puzzle 1`.\n'
        "2. Note the Part 1 example input and expected answer.\n"
        f"3. Implement `part1.py` in `solutions/{year}/{day}/`.\n"
        f"4. Validate every Part 1 example as described above. {submit_p1}\n"
    )


def render_prompt(*, retry_note: str = "") -> int:
    dry_run = os.environ.get("AOC_DRY_RUN", "").lower() in {"1", "true", "yes"}

    year_int, day_int = active_year_day()
    year, day = str(year_int), str(day_int)
    metadata = load_meta(prepared_dir(year_int, day_int))
    title = metadata.get("title", "Advent of Code")
    finale_section = ""
    part2_workflow = ""

    if dry_run:
        dry_section = (
            "## Dry run mode\n\n"
            "Do **not** call `submit`. Solve and verify Part 1 only. Do not create or modify `part2.py`."
        )
        submit_p1 = "Stop after the Part 1 example passes (dry run — do not submit)."
        part1_workflow = _part1_workflow(year=year, day=day, submit_p1=submit_p1)
    else:
        dry_section = ""
        submit_p1 = (
            "Call `submit 1` once. If accepted, continue. If WRONG, follow the submission stopping rules. "
            "Do not proceed to Part 2 until Part 1 is accepted."
        )
        part1_workflow = _part1_workflow(year=year, day=day, submit_p1=submit_p1)
        if metadata.get("has_part2"):
            part1_workflow = (
                "## Part 1 already accepted\n\n"
                "Keep the existing Part 1 solution. If the file is missing, implement and "
                "validate it locally. Continue with Part 2 without submitting Part 1 again.\n"
            )

        submit_p2 = (
            "Call `submit 2` once. If accepted, stop. If WRONG, follow the submission stopping rules."
        )
        submit_p2_finale = (
            "Call `submit 2` once to claim the final star. If WRONG, follow the submission stopping rules."
        )

        if is_finale_day(year_int, day_int):
            finale_section = (
                "## Finale day\n\n"
                f"Day {day} is the **event finale** — there is no real Part 2 puzzle. "
                "After Part 1 is accepted, skip `refresh` and `puzzle 2`. "
                'Implement `part2.py` with a placeholder answer (e.g. `return "0"`), '
                "then `submit 2` to claim the final star.\n\n"
                "Do **not** modify toolkit source under `src/` — finale handling is built in."
            )
            part2_workflow = (
                "## Part 2 workflow (finale)\n\n"
                "5. Skip `refresh` and `puzzle 2` (finale — no Part 2 description).\n"
                "6. Implement `part2.py` with a placeholder answer (e.g. `return \"0\"`).\n"
                "7. Skip the example gate (no Part 2 puzzle text).\n"
                f"8. {submit_p2_finale}\n"
            )
        else:
            open_part2 = (
                "5. Run `puzzle 2`.\n"
                if metadata.get("has_part2")
                else '5. `refresh` → confirm `meta` shows `"has_part2": true` → `puzzle 2`.\n'
            )
            part2_workflow = (
                f"## Part 2 workflow\n\n{open_part2}"
                "6. Note the Part 2 example input and expected answer.\n"
                "7. Implement `part2.py` (keep part1 working).\n"
                f"8. Validate every Part 2 example, then follow the submission rule. {submit_p2}\n"
            )

    template = PROMPT_TEMPLATE.read_text(encoding="utf-8")
    prompt = (
        template.replace("{{YEAR}}", year)
        .replace("{{DAY}}", day)
        .replace("{{DAY_PADDED}}", f"{int(day):02d}")
        .replace("{{TITLE}}", title)
        .replace("{{DRY_RUN_SECTION}}", dry_section)
        .replace("{{FINALE_SECTION}}", finale_section)
        .replace("{{PART1_WORKFLOW}}", part1_workflow)
        .replace("{{PART2_WORKFLOW}}", part2_workflow)
    )

    output = day_dir(year_int, day_int) / "prompt.md"
    output.parent.mkdir(parents=True, exist_ok=True)
    if retry_note:
        prompt = f"{retry_note.strip()}\n\n---\n\n{prompt}"
    write_text(output, prompt)
    print(f"Wrote {output} ({len(prompt)} bytes)")
    return 0
