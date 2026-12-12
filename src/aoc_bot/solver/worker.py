"""Standalone entry point for a single solution call, run with Python -I -S."""

from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import sys
from pathlib import Path


def _limits(memory_mb: int, timeout: int) -> None:
    if os.name != "posix":
        return
    import resource

    for name, limit in (
        ("RLIMIT_AS", memory_mb * 1024**2),
        ("RLIMIT_CPU", timeout),
        ("RLIMIT_CORE", 0),
        ("RLIMIT_FSIZE", 1024**2),
        ("RLIMIT_NPROC", 0),
    ):
        if hasattr(resource, name):
            key = getattr(resource, name)
            hard = resource.getrlimit(key)[1]
            if hard != resource.RLIM_INFINITY:
                limit = min(limit, hard)
            resource.setrlimit(key, (limit, limit))


def run() -> str:
    _, part, memory_mb, timeout, packages = sys.argv
    _limits(int(memory_mb), int(timeout))
    # Include packages without running sitecustomize or editable-install .pth files.
    sys.path.extend([str(Path.cwd()), packages])
    request = json.load(sys.stdin)
    path = Path.cwd() / f"part{part}.py"
    spec = importlib.util.spec_from_file_location(f"part{part}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load {path.name}")

    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    solve = getattr(module, "solve", None) or getattr(module, f"part{part}", None)
    if not callable(solve):
        raise AttributeError(f"{path.name} must define solve(data: str) -> str")

    answer = solve(request["input"], **request["options"])
    if not isinstance(answer, (str, int)) or isinstance(answer, bool) or not str(answer).strip():
        raise ValueError(f"{path.name} must return a nonempty answer")
    return str(answer).strip()


if __name__ == "__main__":
    try:
        with contextlib.redirect_stdout(sys.stderr):
            result = run()
    except Exception as exc:
        sys.exit(f"{type(exc).__name__}: {exc}")
    print(json.dumps(result))
