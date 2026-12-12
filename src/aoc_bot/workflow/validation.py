import json

from aoc_bot.artifacts import active_year_day, day_dir, load_meta, prepared_dir
from aoc_bot.solver.local import LocalSolver


def check_examples(part: int, *, year: int | None = None, day: int | None = None) -> int:
    if year is None or day is None:
        active_year, active_day = active_year_day()
        year = active_year if year is None else year
        day = active_day if day is None else day
    metadata = load_meta(prepared_dir(year, day))
    if part == 2 and metadata["finale"]:
        return 0

    path = day_dir(year, day) / f"examples-part{part}.json"
    if not path.is_file():
        raise ValueError(f"Missing {path}. Save the puzzle examples before checking this part.")
    examples = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(examples, list) or not examples:
        raise ValueError(f"{path} must contain at least one example.")
    solver = LocalSolver()
    for index, example in enumerate(examples, start=1):
        if (
            not isinstance(example, dict)
            or not isinstance(example.get("input"), str)
            or not isinstance(example.get("expected"), str)
            or not isinstance(example.get("options", {}), dict)
        ):
            raise ValueError(f"Invalid example {index} in {path}.")
        try:
            answer = solver.solve(
                year=year,
                day=day,
                part=part,
                puzzle_html="",
                puzzle_input=example["input"],
                options=example.get("options"),
            ).answer
        except Exception as exc:
            raise ValueError(f"Part {part} example {index} failed: {exc}") from exc
        if answer != example["expected"]:
            raise ValueError(
                f"Part {part} example {index}: expected {example['expected']!r}, got {answer!r}."
            )
    print(f"Part {part}: {len(examples)} example(s) passed")
    return 0


def part_test_result(
    *,
    year: int,
    day: int,
    part: int,
    puzzle_input: str,
    solver: LocalSolver,
) -> tuple[bool, str]:
    path = solver.part_path(year, day, part)
    if not path.exists():
        return False, f"missing {path}"
    try:
        result = solver.solve(
            year=year,
            day=day,
            part=part,
            puzzle_html="",
            puzzle_input=puzzle_input,
        )
    except (NotImplementedError, AttributeError) as exc:
        return False, f"part{part} not implemented: {exc}"
    if not result.answer:
        return False, f"part{part} returned empty answer"
    return True, result.answer
