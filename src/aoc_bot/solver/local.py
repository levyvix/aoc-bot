from __future__ import annotations

from pathlib import Path

from aoc_bot.solver.base import SolveResult
from aoc_bot.solver.sandbox import solve_in_subprocess


class LocalSolver:
    """Load solutions from solutions/{year}/{day}/part{N}.py."""

    def __init__(self, solutions_dir: Path | None = None) -> None:
        self.solutions_dir = solutions_dir or Path("solutions")

    def part_path(self, year: int, day: int, part: int) -> Path:
        return self.solutions_dir / str(year) / str(day) / f"part{part}.py"

    def has_solution(self, year: int, day: int, part: int | None = None) -> bool:
        if part is not None:
            return self.part_path(year, day, part).exists()
        return self.part_path(year, day, 1).exists() or self.part_path(year, day, 2).exists()

    def solve(
        self,
        *,
        year: int,
        day: int,
        part: int,
        puzzle_html: str,
        puzzle_input: str,
        options: dict[str, object] | None = None,
    ) -> SolveResult:
        path = self.part_path(year, day, part)
        if not path.exists():
            raise FileNotFoundError(f"No solution file: {path}")

        return SolveResult(answer=solve_in_subprocess(path, part, puzzle_input, options or {}))
