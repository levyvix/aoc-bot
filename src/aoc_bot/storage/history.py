"""Local run checkpoints and submission history. Never store session cookies or input text."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from aoc_bot.artifacts import prepared_dir

DATABASE = Path(".aoc/history.sqlite3")


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    if not DATABASE.exists():
        DATABASE.touch(mode=0o600, exist_ok=True)
    try:
        db = sqlite3.connect(DATABASE)
        try:
            db.row_factory = sqlite3.Row
            with db:
                db.executescript("""
                    CREATE TABLE IF NOT EXISTS runs (
                        id INTEGER PRIMARY KEY, year INTEGER, day INTEGER, dry_run INTEGER,
                        input_hash TEXT, started_at TEXT, status TEXT, pid INTEGER, report TEXT
                    );
                    CREATE TABLE IF NOT EXISTS submissions (
                        year INTEGER, day INTEGER, part INTEGER, input_hash TEXT,
                        answer_hash TEXT, outcome TEXT, feedback TEXT, submitted_at TEXT,
                        PRIMARY KEY (year, day, part, input_hash, answer_hash)
                    );
                """)
                yield db
        finally:
            db.close()
    except sqlite3.Error as exc:
        raise OSError(f"Could not access {DATABASE}: {exc}") from exc


def fingerprint(year: int, day: int) -> str:
    return sha256((prepared_dir(year, day) / "input.txt").read_bytes()).hexdigest()


def _unpack(row: sqlite3.Row) -> dict:
    data = dict(row)
    data["dry_run"] = bool(data["dry_run"])
    data.update(json.loads(data.pop("report")))
    return data


def runs(limit: int | None = None) -> list[dict]:
    if not DATABASE.exists():
        return []
    with _connect() as db:
        rows = db.execute(
            "SELECT * FROM runs ORDER BY id DESC LIMIT ?", (-1 if limit is None else limit,)
        )
        return [_unpack(row) for row in rows]


def unfinished(
    dry_run: bool, year: int | None = None, day: int | None = None, *, include_failed: bool = False
) -> dict | None:
    if not DATABASE.exists():
        return None
    with _connect() as db:
        row = db.execute(
            """SELECT * FROM runs WHERE id IN (
                SELECT MAX(id) FROM runs WHERE dry_run = ?
                AND (? IS NULL OR year = ?) AND (? IS NULL OR day = ?)
                GROUP BY year, day
            ) AND (status IN ('running', 'interrupted') OR (? AND status = 'failed'))
            ORDER BY id DESC LIMIT 1""",
            (dry_run, year, year, day, day, include_failed),
        ).fetchone()
    if row is None:
        return None
    if row["status"] == "running" and os.name == "posix":
        try:
            os.kill(row["pid"], 0)
        except ProcessLookupError:
            pass
        else:
            raise ValueError(f"A solve for {row['year']} day {row['day']} is already running.")
    return _unpack(row)


def start(year: int, day: int, dry_run: bool, digest: str, report: dict) -> int:
    with _connect() as db:
        cursor = db.execute(
            "INSERT INTO runs VALUES (NULL, ?, ?, ?, ?, ?, 'running', ?, ?)",
            (
                year,
                day,
                dry_run,
                digest,
                datetime.now(UTC).isoformat(),
                os.getpid(),
                json.dumps(report),
            ),
        )
        assert cursor.lastrowid is not None
        return cursor.lastrowid


def checkpoint(run_id: int, report: dict, status: str = "running") -> None:
    with _connect() as db:
        db.execute(
            "UPDATE runs SET report=?, status=?, pid=? WHERE id=?",
            (json.dumps(report), status, os.getpid(), run_id),
        )


def submission_key(year: int, day: int, part: int, answer: str) -> tuple[int, int, int, str, str]:
    return year, day, part, fingerprint(year, day), sha256(answer.encode()).hexdigest()


def rejection(key: tuple) -> str | None:
    with _connect() as db:
        row = db.execute(
            "SELECT feedback FROM submissions WHERE year=? AND day=? AND part=? "
            "AND input_hash=? AND answer_hash=? AND outcome='wrong'",
            key,
        ).fetchone()
        return row[0] if row else None


def record_submission(key: tuple, outcome: str, feedback: str) -> None:
    with _connect() as db:
        db.execute(
            "INSERT OR REPLACE INTO submissions VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (*key, outcome, feedback, datetime.now(UTC).isoformat()),
        )
