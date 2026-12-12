from __future__ import annotations

import re
import time
from dataclasses import dataclass
from enum import Enum

import httpx
from bs4 import BeautifulSoup

from aoc_bot.config import (
    AOC_BASE_URL,
    MAX_UNLOCK_WAIT_SECONDS,
    POLL_INTERVAL_SECONDS,
    USER_AGENT,
    is_finale_day,
)


class SubmitResult(Enum):
    CORRECT = "correct"
    WRONG = "wrong"
    TOO_SOON = "too_soon"
    WRONG_LEVEL = "wrong_level"
    ALREADY_COMPLETE = "already_complete"
    UNKNOWN = "unknown"


@dataclass
class PuzzlePage:
    title: str
    part1_html: str
    part2_html: str | None
    stars: int = 0


@dataclass
class SubmitOutcome:
    result: SubmitResult
    feedback: str = ""


class AoCClient:
    def __init__(self, session: str, year: int) -> None:
        self.year = year
        self._client = httpx.Client(
            base_url=AOC_BASE_URL,
            headers={"User-Agent": USER_AGENT},
            cookies={"session": session},
            timeout=30.0,
            follow_redirects=True,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> AoCClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def wait_for_day_unlock(self, day: int) -> str:
        """Poll until the day's puzzle input is available and return it."""
        deadline = time.monotonic() + MAX_UNLOCK_WAIT_SECONDS
        while time.monotonic() < deadline:
            try:
                return self.get_input(day)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 404:
                    time.sleep(POLL_INTERVAL_SECONDS)
                    continue
                raise
        raise TimeoutError(f"Day {day} puzzle did not unlock within {MAX_UNLOCK_WAIT_SECONDS}s")

    def get_input(self, day: int) -> str:
        response = self._client.get(f"/{self.year}/day/{day}/input")
        response.raise_for_status()
        return response.text

    def _account_page(self, path: str) -> BeautifulSoup:
        response = self._client.get(path)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        if not soup.find("a", href=re.compile(r"/auth/logout(?:\?|$)")):
            raise ValueError(
                "Advent of Code did not accept the saved session. Update AOC_SESSION "
                "in .env with the session cookie from your logged-in browser."
            )
        return soup

    @staticmethod
    def _earned_stars(page: BeautifulSoup) -> int:
        if "Both parts of this puzzle are complete!" in page.get_text():
            return 2
        if page.select_one("article.day-desc#part2") or any(
            paragraph.get_text(strip=True).startswith("Your puzzle answer was")
            for paragraph in page.select("main p")
        ):
            return 1
        return 0

    def both_parts_complete(self, day: int) -> bool:
        """True when the logged-in account has both stars for this day."""
        return self._earned_stars(self._account_page(f"/{self.year}/day/{day}")) == 2

    def calendar_stars(self) -> dict[int, int]:
        page = self._account_page(f"/{self.year}")
        if page.select_one(".calendar") is None:
            raise ValueError(f"Could not read the Advent of Code {self.year} calendar.")
        stars = {}
        for link in page.select(".calendar a[href]"):
            match = re.fullmatch(rf"/{self.year}/day/(\d+)", str(link["href"]))
            if match:
                classes = link.get("class") or ()
                stars[int(match.group(1))] = (
                    2 if "calendar-verycomplete" in classes else int("calendar-complete" in classes)
                )
        return stars

    def completed_days(self) -> set[int]:
        return {day for day, count in self.calendar_stars().items() if count == 2}

    def next_incomplete_day(self, last_day: int) -> int | None:
        """Return the first day not marked complete by the signed-in account."""
        complete = self.completed_days()
        return next((day for day in range(1, last_day + 1) if day not in complete), None)

    def get_puzzle_page(self, day: int) -> PuzzlePage:
        soup = self._account_page(f"/{self.year}/day/{day}")

        title = f"Day {day}"
        title_tag = soup.find("title")
        if title_tag:
            title_match = re.search(r"Day \d+ - (.+?)\s*\|", title_tag.get_text())
            if title_match:
                title = title_match.group(1).strip()

        articles = list(soup.select("article.day-desc"))
        if not articles:
            articles = soup.find_all("article")
        if not articles:
            main = soup.find("main")
            if main is not None:
                articles = [main]

        if not articles:
            raise ValueError(f"Could not parse puzzle description for day {day}")

        part1_html = articles[0].decode_contents()
        part2_html = articles[1].decode_contents() if len(articles) > 1 else None
        return PuzzlePage(title, part1_html, part2_html, self._earned_stars(soup))

    def submit(self, day: int, part: int, answer: str) -> SubmitResult:
        return self.submit_detail(day, part, answer).result

    def submit_detail(self, day: int, part: int, answer: str) -> SubmitOutcome:
        response = self._client.post(
            f"/{self.year}/day/{day}/answer",
            data={"level": str(part), "answer": str(answer)},
        )
        response.raise_for_status()
        body = response.text
        body_lower = body.lower()

        feedback = self._extract_submit_feedback(body)

        if "that's the right answer" in body_lower:
            return SubmitOutcome(SubmitResult.CORRECT, feedback)
        if "you gave an answer too recently" in body_lower:
            return SubmitOutcome(SubmitResult.TOO_SOON, feedback)
        if "that's not the right answer" in body_lower:
            hint = feedback or f"Answer {answer!r} was rejected by Advent of Code."
            return SubmitOutcome(SubmitResult.WRONG, hint)
        if (
            "you don't seem to be solving the right level" in body_lower
            or "did you already complete it" in body_lower
        ):
            if self._earned_stars(self._account_page(f"/{self.year}/day/{day}")) >= part:
                return SubmitOutcome(SubmitResult.ALREADY_COMPLETE, feedback)
            return SubmitOutcome(SubmitResult.WRONG_LEVEL, feedback)
        if "both parts of this puzzle are complete" in body_lower:
            return SubmitOutcome(SubmitResult.ALREADY_COMPLETE, feedback)
        if is_finale_day(self.year, day) and part == 2:
            if "you've finished every puzzle" in body_lower:
                return SubmitOutcome(SubmitResult.CORRECT, feedback)
        return SubmitOutcome(SubmitResult.UNKNOWN, feedback or body[:500])

    @staticmethod
    def _extract_submit_feedback(html: str) -> str:
        soup = BeautifulSoup(html, "html.parser")
        for node in soup.find_all(["p", "article"]):
            text = node.get_text(" ", strip=True)
            if not text:
                continue
            lower = text.lower()
            if any(
                phrase in lower
                for phrase in (
                    "not the right answer",
                    "too high",
                    "too low",
                    "already complete",
                    "solving the right level",
                    "right answer",
                )
            ):
                return text
        return ""

    def submit_with_retry(
        self,
        day: int,
        part: int,
        answer: str,
        *,
        cooldown: int,
        max_attempts: int = 5,
    ) -> SubmitResult:
        return submit_with_retry(
            self, day, part, answer, cooldown=cooldown, max_attempts=max_attempts
        ).result


def submit_with_retry(
    client: AoCClient, day: int, part: int, answer: str, *, cooldown: int, max_attempts: int = 5
) -> SubmitOutcome:
    """Retry only explicit cooldown responses. A transport failure may mask a successful POST."""
    if max_attempts < 1:
        raise ValueError("max_attempts must be positive")
    for attempt in range(1, max_attempts + 1):
        outcome = client.submit_detail(day, part, answer)
        if outcome.result != SubmitResult.TOO_SOON or attempt == max_attempts:
            return outcome
        wait = cooldown * attempt
        print(f"Rate limited — sleeping {wait}s")
        time.sleep(wait)
    raise AssertionError("unreachable")
