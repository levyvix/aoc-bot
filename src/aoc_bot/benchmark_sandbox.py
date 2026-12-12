"""Run a private OpenCode server for one trial, without the repository or prior sessions."""

import os
import shutil
import sqlite3
import sys
from contextlib import closing
from pathlib import Path


def _initialize_profile(profile: Path, model: str) -> None:
    data = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
    source = data / "opencode/opencode.db"
    if not source.is_file():
        return
    target = profile / ".local/share/opencode/opencode.db"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.touch(mode=0o600)
    # Copy only the schema, migration ledger and selected provider login. A DB backup
    # would also include earlier agent transcripts, file contents and deleted pages.
    provider = model.partition("/")[0]
    if provider == "opencode-go":
        provider = "opencode"
    with closing(sqlite3.connect(target, uri=True)) as db:
        db.execute("ATTACH DATABASE ? AS original", (source.resolve().as_uri() + "?mode=ro",))
        schema = db.execute(
            "SELECT sql FROM original.sqlite_master WHERE type IN ('table','index') "
            "AND name NOT LIKE 'sqlite_%' AND sql IS NOT NULL ORDER BY type DESC"
        ).fetchall()
        for (statement,) in schema:
            db.execute(statement)
        db.execute("INSERT INTO main.migration SELECT * FROM original.migration")
        db.execute(
            "INSERT INTO main.credential SELECT * FROM original.credential WHERE integration_id=?",
            (provider,),
        )
        db.commit()


def isolated_command(profile: Path, model: str, executable: str) -> list[str]:
    bwrap = shutil.which("bwrap")
    if sys.platform != "linux" or not bwrap:
        raise ValueError("Benchmark requires Linux with Bubblewrap to hide existing solutions.")
    if not (profile / ".local").exists():
        _initialize_profile(profile, model)
    cmd = [
        bwrap,
        "--die-with-parent",
        "--unshare-pid",
        "--unshare-ipc",
        "--new-session",
        "--dev",
        "/dev",
        "--proc",
        "/proc",
        "--tmpfs",
        "/tmp",
        "--clearenv",
        "--setenv",
        "PATH",
        "/usr/bin:/bin",
        "--setenv",
        "HOME",
        "/home/exam",
        "--setenv",
        "LANG",
        "C.UTF-8",
    ]
    for path in ("/usr", "/lib", "/lib64", "/bin", "/etc"):
        if Path(path).is_dir():
            cmd.extend(["--ro-bind", path, path])
    return [
        *cmd,
        "--bind",
        str(profile),
        "/home/exam",
        "--bind",
        str(Path.cwd()),
        "/work",
        "--chdir",
        "/work",
        "--ro-bind",
        str(Path(executable).resolve()),
        "/opencode",
        "/opencode",
        "--standalone",
    ]
