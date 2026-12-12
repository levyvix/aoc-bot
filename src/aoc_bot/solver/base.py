from __future__ import annotations

import re
from dataclasses import dataclass
from html import unescape


@dataclass
class SolveResult:
    answer: str
    source: str = "local"


def strip_html(html: str) -> str:
    blocks: list[str] = []

    def save_block(match: re.Match[str]) -> str:
        code = unescape(re.sub(r"<[^>]+>", "", match[1]))
        newline = "" if code.endswith("\n") else "\n"
        blocks.append(f"\n```\n{code}{newline}```\n")
        return "\0"

    text = re.sub(r"<pre><code>(.*?)</code></pre>", save_block, html, flags=re.DOTALL)
    text = re.sub(r"<code>(.*?)</code>", r"`\1`", text, flags=re.DOTALL)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    sections = iter(unescape(text).split("\0"))
    result = next(sections)
    for block, section in zip(blocks, sections, strict=False):
        result += block + section
    return result.strip()
