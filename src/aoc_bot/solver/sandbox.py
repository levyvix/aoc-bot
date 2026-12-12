"""Execute generated solutions away from the authenticated bot process."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import warnings
from pathlib import Path


def _command(work: Path, part: int, memory: int, timeout: int) -> list[str]:
    mode = os.getenv("AOC_SOLVER_SANDBOX", "auto")
    if mode not in {"auto", "required", "process"}:
        raise ValueError("AOC_SOLVER_SANDBOX must be auto, required or process")
    bwrap = shutil.which("bwrap") if sys.platform == "linux" and mode != "process" else None
    packages = sysconfig.get_path("purelib")
    python = str(Path(sys.executable).resolve())
    prefix = []
    if bwrap:
        prefix = [
            bwrap,
            "--die-with-parent",
            "--unshare-all",
            "--new-session",
            "--ro-bind",
            str(work),
            "/work",
            "--chdir",
            "/work",
            "--ro-bind",
            packages,
            "/packages",
        ]
        # Python can be a standalone uv installation outside /usr.
        for directory in dict.fromkeys(("/lib", "/lib64", "/usr/lib", sys.base_prefix)):
            if Path(directory).is_dir():
                prefix.extend(["--ro-bind", directory, directory])
        prefix.extend(["--remount-ro", "/"])
        packages = "/packages"
    elif mode == "required":
        raise ValueError("AOC_SOLVER_SANDBOX=required needs bubblewrap on Linux")
    elif mode == "auto":
        warnings.warn(
            "Bubblewrap unavailable. Solver subprocess has host file and network access.",
            RuntimeWarning,
            stacklevel=2,
        )
    return [
        *prefix,
        python,
        "-I",
        "-S",
        "-B",
        "worker.py",
        str(part),
        str(memory),
        str(timeout),
        packages,
    ]


def solve_in_subprocess(path: Path, part: int, data: str, options: dict[str, object]) -> str:
    timeout = int(os.getenv("AOC_SOLVER_TIMEOUT_SECONDS", "60"))
    memory = int(os.getenv("AOC_SOLVER_MEMORY_MB", "1024"))
    if timeout < 1 or memory < 1:
        raise ValueError("Solver timeout and memory limits must be positive")
    payload = json.dumps({"input": data, "options": options}).encode()
    with (
        tempfile.TemporaryDirectory() as directory,
        tempfile.TemporaryFile() as output,
        tempfile.TemporaryFile() as error,
    ):
        work = Path(directory)
        shutil.copyfile(Path(__file__).with_name("worker.py"), work / "worker.py")
        for source in (path, path.with_name("part1.py")) if part == 2 else (path,):
            if source.is_symlink() or source.parent.resolve() != source.parent.absolute():
                raise ValueError(f"Refusing symlinked solution: {source}")
            if source.is_file():
                shutil.copyfile(source, work / source.name)
        try:
            result = subprocess.run(
                _command(work, part, memory, timeout),
                cwd=work,
                env={"LANG": "C.UTF-8"},
                input=payload,
                stdout=output,
                stderr=error,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError(f"{path} timed out after {timeout}s") from exc
        if result.returncode:
            error.seek(max(0, error.tell() - 4096))
            detail = error.read(4096).decode(errors="replace").strip()
            raise ValueError(f"{path} exited with code {result.returncode}: {detail}")
        output.seek(0)
        try:
            answer = json.loads(output.read(1024**2))
        except ValueError as exc:
            raise ValueError(f"{path} produced an invalid solver response") from exc
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError(f"{path} must return a nonempty answer")
        return answer
