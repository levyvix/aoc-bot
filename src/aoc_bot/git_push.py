from __future__ import annotations

import os
import subprocess
import sys

from aoc_bot.solution_paths import part_file


def _git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True).strip()


def push_solutions(year: int, day: int) -> int:
    """Publish only explicitly requested solution files from a synchronized branch."""
    if os.environ.get("AOC_DRY_RUN", "").lower() in {"1", "yes", "true"}:
        print("DRY RUN — push skipped")
        return 0

    files = []
    for part in (1, 2):
        path = part_file(year, day, part)
        if path.resolve() != path.absolute():
            raise ValueError(f"Refusing to publish a symlinked solution: {path}")
        if path.is_file():
            files.append(str(path))
    if not files:
        raise ValueError(f"No solution files to publish for {year} day {day}")

    try:
        if _git("diff", "--cached", "--name-only"):
            raise ValueError("Commit or unstage existing changes before publishing solutions.")
        branch = _git("symbolic-ref", "--short", "HEAD")
        ref = f"refs/heads/{branch}"
        remote = _git("ls-remote", "--exit-code", "origin", ref)
        if remote.split()[0] != _git("rev-parse", "HEAD"):
            raise ValueError("Synchronize the current branch with origin before publishing.")
        _git("add", "--force", "--", *files)
        if not _git("diff", "--cached", "--name-only", "--", *files):
            print(f"No solution changes to commit for {year} day {day}")
            return 0
        _git("commit", "--only", "-m", f"aoc: {year} day {day} solutions", "--", *files)
        _git("push", "origin", f"HEAD:{ref}")
    except subprocess.CalledProcessError as exc:
        print(f"Could not publish solutions: {exc}", file=sys.stderr)
        return 1
    return 0
