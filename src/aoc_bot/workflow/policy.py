"""Per-puzzle budgets and recovery decisions."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Budget:
    attempts: int
    fallback_after: int
    seconds: int | None
    tokens: int | None
    cost: float | None

    @classmethod
    def from_env(cls) -> Budget:
        def positive(name: str, default: int | None = None) -> int | None:
            value = int(os.environ[name]) if name in os.environ else default
            if value is not None and value < 1:
                raise ValueError(f"{name} must be positive.")
            return value

        cost = float(os.environ["AOC_MAX_COST"]) if "AOC_MAX_COST" in os.environ else None
        if cost is not None and (not math.isfinite(cost) or cost <= 0):
            raise ValueError("AOC_MAX_COST must be positive and finite.")
        return cls(
            positive("AOC_SOLVE_ATTEMPTS", 6) or 6,
            positive("AOC_OPENCODE_FALLBACK_AFTER", 2) or 2,
            positive("AOC_MAX_SECONDS"),
            positive("AOC_MAX_TOKENS"),
            cost,
        )

    @property
    def needs_usage(self) -> bool:
        return self.tokens is not None or self.cost is not None

    def exhausted(self, turns: list[dict], elapsed: float, usage: dict | None) -> str:
        if len(turns) >= self.attempts:
            return f"{self.attempts}-turn limit"
        if self.seconds is not None and elapsed >= self.seconds:
            return "time limit"
        if turns and self.needs_usage and not usage:
            return "usage unavailable; cannot verify token or cost budget"
        if usage:
            tokens = sum(usage.get(key, 0) for key in ("input", "output", "reasoning"))
            if self.tokens is not None and tokens >= self.tokens:
                return "token limit"
            if self.cost is not None and usage.get("cost") is None:
                return "cost unavailable, cannot verify budget"
            if self.cost is not None and usage["cost"] >= self.cost:
                return "cost limit"
        return ""

    def select_model(self, primary: str, turns: list[dict], part: int) -> str:
        fallback = os.environ.get("AOC_OPENCODE_FALLBACK_MODEL")
        failed = [turn for turn in turns if turn["part"] == part]
        if fallback and (
            len(failed) >= self.fallback_after
            or any(
                turn["exit_code"] == 124 or "already rejected" in turn.get("feedback", "")
                for turn in failed
            )
        ):
            return fallback
        return primary


def guidance(feedback: str) -> str:
    for direction, hint in [
        ("too low", "Check for omitted cases and overly restrictive bounds."),
        ("too high", "Check for double-counting and overly inclusive bounds."),
    ]:
        if direction in feedback.lower():
            return f"{feedback}\n{hint} Validate the cause with a small counterexample."
    return feedback
