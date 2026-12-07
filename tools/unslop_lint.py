#!/usr/bin/env python3
"""Check Markdown prose against the mechanical rules of the pstack unslop skill.

Usage:
  python3 tools/unslop_lint.py FILE...           check every line of each file
  python3 tools/unslop_lint.py --diff BASE       check the Markdown lines added since BASE

Exit 0 when nothing matches, 1 when a line breaks a rule, 2 on a usage error.
Rule numbers are the unslop skill's stable ids. Only rules a regular
expression can decide are here; the rest need a human reader.
Text in backticks and in fenced code blocks is not checked.
"""
from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Rule:
    rule_id: int
    pattern: re.Pattern[str]
    message: str


def _words(*words: str) -> re.Pattern[str]:
    return re.compile(r"\b(?:" + "|".join(words) + r")\b", re.IGNORECASE)


RULES: tuple[Rule, ...] = (
    Rule(7, _words("additionally", "crucial", "delve", "delves", "enhance", "enhances", "foster", "fosters",
                   "landscape", "pivotal", "showcase", "showcases", "testament", "underscore", "underscores",
                   "vibrant"), "AI vocabulary"),
    Rule(8, _words("serves as", "stands as", "boasts"), 'say "is" or "has"'),
    Rule(9, re.compile(r"\bnot (?:just|only) .{1,60}?, but\b", re.IGNORECASE), 'no "not just X, but Y"'),
    Rule(13, re.compile("[—–]|\\w -- \\w|\\w - \\w"), "no dashes as punctuation"),
    Rule(18, re.compile("[\U0001F300-\U0001FAFF☀-➿]"), "no decorative emoji"),
    Rule(19, re.compile("[‘’“”]"), "use straight quotes"),
    Rule(20, re.compile(r"\b(?:I hope this helps|Let me know if|Feel free to)\b", re.IGNORECASE), "chatbot phrase"),
    Rule(23, re.compile(r"\b(?:in order to|it is important to note that|it's worth noting)\b", re.IGNORECASE), "filler"),
    Rule(26, _words("substrate", "wedge", "nexus", "paradigm", "ratchet", "north star", "flywheel"),
         "abstract metaphor noun"),
    Rule(31, _words("utilize", "utilizes", "utilizing", "leverage", "leverages", "leveraging"), 'use "use"'),
)

_CODE_SPAN = re.compile(r"`[^`]*`")
_FENCE = re.compile(r"^\s*(```|~~~)")


@dataclass(frozen=True)
class Line:
    path: str
    number: int
    text: str


@dataclass(frozen=True)
class Finding:
    line: Line
    rule: Rule
    match: str

    def __str__(self) -> str:
        return f"{self.line.path}:{self.line.number}: unslop {self.rule.rule_id} ({self.rule.message}): {self.match!r}"


def prose_lines(path: str, lines: list[tuple[int, str]], fenced: set[int]) -> list[Line]:
    """Lines outside fenced code, with code spans blanked so their contents never match."""
    return [Line(path, n, _CODE_SPAN.sub("``", text)) for n, text in lines if n not in fenced]


def fenced_line_numbers(text: str) -> set[int]:
    inside, out = False, set()
    for n, line in enumerate(text.splitlines(), start=1):
        if _FENCE.match(line):
            out.add(n)
            inside = not inside
        elif inside:
            out.add(n)
    return out


def check(lines: list[Line]) -> list[Finding]:
    return [Finding(line, rule, m.group(0)) for line in lines for rule in RULES for m in rule.pattern.finditer(line.text)]


def lines_of_files(paths: list[str]) -> list[Line]:
    out: list[Line] = []
    for path in paths:
        text = Path(path).read_text(encoding="utf-8")
        out += prose_lines(path, list(enumerate(text.splitlines(), start=1)), fenced_line_numbers(text))
    return out


_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def added_lines(base: str) -> list[Line]:
    """Markdown lines added between BASE and the working tree, with their line numbers in the new file."""
    diff = subprocess.run(
        ["git", "diff", "--unified=0", "--no-color", "--diff-filter=AM", base, "--", "*.md"],
        check=True, capture_output=True, text=True,
    ).stdout
    added: dict[str, list[tuple[int, str]]] = {}
    path, number = None, 0
    for raw in diff.splitlines():
        if raw.startswith("+++ "):
            path = raw[6:] if raw.startswith("+++ b/") else None
        elif (hunk := _HUNK.match(raw)) is not None:
            number = int(hunk.group(1))
        elif path is not None and raw.startswith("+"):
            added.setdefault(path, []).append((number, raw[1:]))
            number += 1
    out: list[Line] = []
    for path, lines in added.items():
        out += prose_lines(path, lines, fenced_line_numbers(Path(path).read_text(encoding="utf-8")))
    return out


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "--diff":
        lines = added_lines(argv[1])
    elif argv and not argv[0].startswith("-"):
        lines = lines_of_files(argv)
    else:
        print(__doc__, file=sys.stderr)
        return 2
    findings = check(lines)
    for finding in findings:
        print(finding)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
