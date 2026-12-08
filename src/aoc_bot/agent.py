from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Callable

from aoc_bot.artifacts import ARTIFACT_DIR, day_dir, prepared_dir

DEFAULT_AGENT_TIMEOUT_SECONDS = 1800
MODEL_CONFIG = ARTIFACT_DIR / "config.json"


def _agent_command(
    prompt: str,
    model: str | None,
    *,
    agent_name: str | None = None,
    session_id: str | None = None,
    track_session: bool = False,
) -> list[str]:
    command = ["opencode", "run", "--auto"]
    if agent_name:
        command.extend(["--agent", agent_name])
    if track_session:
        command.extend(["--format", "json"])
    if session_id:
        command.extend(["--session", session_id])
    if model:
        command.extend(["--model", model])
    command.append(prompt)
    return command


def _render_json_event(event: dict) -> list[str]:
    """Turn OpenCode's JSONL events into a readable, retainable transcript."""
    kind = event.get("type")
    part = event.get("part", {})
    if kind == "text":
        return [str(part.get("text", ""))]
    if kind == "tool_use":
        state = part.get("state", {})
        title = state.get("title") or part.get("tool") or "tool"
        content = [f"→ {title}"]
        output = state.get("output")
        if output:
            content.append(str(output).rstrip())
        return content
    if kind == "error":
        return [f"ERROR: {event.get('error', event)}"]
    return []


def _available_models() -> list[str]:
    result = subprocess.run(
        ["opencode", "models"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise ValueError(
            "Could not list OpenCode models. Check the OpenCode CLI configuration."
            + (f"\n{detail}" if detail else "")
        )

    model_ids = set()
    for line in result.stdout.splitlines():
        fields = line.strip().split()
        if fields and re.fullmatch(r"[\w.-]+/[\w./:#-]+", fields[0]):
            model_ids.add(fields[0].rstrip(".,:"))
    return sorted(model_ids)


def _choose_model() -> str:
    if not sys.stdin.isatty():
        raise ValueError(
            "No model is saved yet. Run `uv run aoc model` in a terminal first."
        )

    models = _available_models()
    if not models:
        raise ValueError(
            "OpenCode did not report any models. Check `opencode models`; "
            "use `/connect` in OpenCode only if your chosen provider requires sign-in."
        )

    print("Choose an OpenCode model for this project:")
    for index, model_id in enumerate(models, start=1):
        print(f"  {index}) {model_id}")
    while True:
        choice = input(f"Selection [1-{len(models)}]: ").strip()
        try:
            model_id = models[int(choice) - 1]
        except (ValueError, IndexError):
            print("Enter one of the listed numbers, or Ctrl+C to cancel.")
            continue
        ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
        settings = {}
        if MODEL_CONFIG.exists():
            settings = json.loads(MODEL_CONFIG.read_text(encoding="utf-8"))
        settings["opencode_model"] = model_id
        MODEL_CONFIG.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
        print(f"Saved {model_id} in {MODEL_CONFIG}")
        return model_id


def choose_model() -> str:
    """Interactively select and persist an OpenCode model."""
    executable = shutil.which("opencode")
    if executable is None:
        raise ValueError("OpenCode CLI was not found; install it before choosing a model")
    return _choose_model()


def configured_model() -> str:
    """Return the saved model or ask the user to choose one."""
    return _configured_model()


def session_usage(session_id: str) -> dict | None:
    """Read V2 usage from persisted messages, including the final streamed step."""
    try:
        result = subprocess.run(
            ["opencode", "session", "export", "--sanitize", session_id],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        messages = json.loads(result.stdout)["messages"]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(messages, list):
        return None

    usage = {
        "steps": 0, "input": 0, "output": 0, "reasoning": 0,
        "cache_read": 0, "cache_write": 0, "cost": 0.0,
    }
    for message in messages:
        if not isinstance(message, dict) or message.get("type") != "assistant":
            continue
        tokens = message.get("tokens")
        if not isinstance(tokens, dict) or not tokens:
            continue
        usage["steps"] += 1
        for key in ("input", "output", "reasoning"):
            usage[key] += tokens.get(key) or 0
        cache = tokens.get("cache") or {}
        usage["cache_read"] += cache.get("read") or 0
        usage["cache_write"] += cache.get("write") or 0
        usage["cost"] += message.get("cost") or 0
    return usage if usage["steps"] else None


def _configured_model() -> str:
    override = os.environ.get("OPENCODE_MODEL")
    if override:
        return override
    if MODEL_CONFIG.exists():
        try:
            configured = json.loads(MODEL_CONFIG.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid model settings in {MODEL_CONFIG}: {exc}") from exc
        model_id = configured.get("opencode_model")
        if model_id:
            return str(model_id)
    return choose_model()


def _stop_process(process: subprocess.Popen[str]) -> None:
    process.terminate()
    try:
        process.wait(timeout=30)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def run_agent(
    *,
    prompt_file: Path | None = None,
    output_file: Path | None = None,
    model: str | None = None,
    agent_name: str | None = None,
    session_id: str | None = None,
    session_id_callback: Callable[[str], None] | None = None,
) -> int:
    year = os.environ.get("AOC_YEAR")
    day = os.environ.get("AOC_DAY")
    if not year or not day:
        print("ERROR: AOC_YEAR and AOC_DAY must be set", file=sys.stderr)
        return 1

    directory = day_dir(int(year), int(day))
    prompt_path = prompt_file or (directory / "prompt.md")
    if prompt_file is None and not prompt_path.is_file():
        prompt_path = prepared_dir(int(year), int(day)) / "prompt.md"
    output_path = output_file or (directory / "agent-output.md")

    if not prompt_path.is_file():
        print(f"ERROR: prompt file not found: {prompt_path}", file=sys.stderr)
        return 1

    prompt = prompt_path.read_text(encoding="utf-8")
    executable = shutil.which("opencode")
    if executable is None:
        print(
            "ERROR: OpenCode CLI was not found. Install OpenCode, sign in to "
            "a model provider if needed, then run this command again."
        )
        return 1

    try:
        model_name = model or _configured_model()
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    track_session = session_id is not None or session_id_callback is not None
    command = _agent_command(
        prompt,
        model_name,
        agent_name=agent_name,
        session_id=session_id,
        track_session=track_session,
    )
    model_label = f", model={model_name}" if model_name else ""
    print(
        f"==> OpenCode agent ({year} day {day}{model_label})",
        flush=True,
    )

    timeout_raw = os.environ.get("AGENT_TIMEOUT_SECONDS")
    timeout = int(timeout_raw) if timeout_raw else DEFAULT_AGENT_TIMEOUT_SECONDS

    output_path.parent.mkdir(parents=True, exist_ok=True)
    mode = "a" if session_id else "w"
    with output_path.open(mode, encoding="utf-8") as output_handle:
        process = subprocess.Popen(
            [executable, *command[1:]],
            stdout=subprocess.PIPE,
            stderr=None,
            text=True,
            bufsize=1,
        )
        assert process.stdout is not None

        def copy_output() -> None:
            for line in process.stdout:
                if track_session:
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError:
                        event = None
                    found_session_id = event.get("sessionID") if isinstance(event, dict) else None
                    if found_session_id and session_id_callback:
                        session_id_callback(str(found_session_id))
                    output_lines = (
                        _render_json_event(event) if isinstance(event, dict) else [line.rstrip("\n")]
                    )
                    for output_line in output_lines:
                        if output_line:
                            sys.stdout.write(output_line + "\n")
                            sys.stdout.flush()
                            output_handle.write(output_line + "\n")
                else:
                    sys.stdout.write(line)
                    sys.stdout.flush()
                    output_handle.write(line)

        reader = threading.Thread(target=copy_output, daemon=True)
        reader.start()

        try:
            return process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            print(
                f"ERROR: agent timed out after {timeout}s — terminating",
                file=sys.stderr,
                flush=True,
            )
            _stop_process(process)
            return 124
        except KeyboardInterrupt:
            _stop_process(process)
            raise
        finally:
            reader.join(timeout=10)
