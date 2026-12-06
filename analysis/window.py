"""Which snapshot rows make up a study window, shared by measures.py and hunt/.

The collector's output folder is its call ledger: the budget, the lock and the
STOP-429 latch are all per folder, so every run of the study writes into the same
folder, pilot polls and later enrichment calls alike. A folder is therefore not a
study window, and an analysis that read "every snapshot file in the folder" changed
its results each time a later call was made (two later enrichment files moved 15 reviewed E51
flags). The window is a parameter of the study instead, versioned here, and the
analyses read only the list polls inside it.
"""
from __future__ import annotations

import glob
import json
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass(frozen=True)
class Window:
    name: str
    start: float | None  # polled_at bounds, inclusive; None = open
    end: float | None

    def contains(self, t: float) -> bool:
        return (self.start is None or t >= self.start) and (self.end is None or t <= self.end)


def _t(s: str) -> float:
    return datetime.fromisoformat(s.replace("Z", "")).replace(tzinfo=timezone.utc).timestamp()


# The 24 pilot polls, 4 to 6 Dec 2026 (EVIDENCE E45 to E49), the data of E48 to E51.
WINDOWS = {
    "pilot": Window("pilot", _t("2026-12-04 19:35:22"), _t("2026-12-06 06:46:48")),
    "all": Window("all", None, None),
}
DEFAULT = "pilot"


def parse(spec: str) -> Window:
    """A window name from WINDOWS, or START..END as ISO times in UTC (either side may be empty)."""
    if spec in WINDOWS:
        return WINDOWS[spec]
    if ".." in spec:
        a, b = spec.split("..", 1)
        try:
            return Window(spec, _t(a) if a else None, _t(b) if b else None)
        except ValueError:
            pass
    raise ValueError(f"unknown window {spec!r}: use one of {', '.join(WINDOWS)} or START..END in UTC")


def split_window_arg(argv: list[str]) -> tuple[list[str], Window]:
    """Remove `--window SPEC` from argv; the default is the pilot window."""
    args, spec = [], DEFAULT
    it = iter(argv)
    for a in it:
        if a == "--window":
            spec = next(it, "")
        elif a.startswith("--window="):
            spec = a.split("=", 1)[1]
        else:
            args.append(a)
    return args, parse(spec)


def is_list_row(r: dict) -> bool:
    return r.get("trending_rank") is not None or bool(r.get("in_newest"))


def read(folder: str, window: Window, pattern: str = "snapshots-*.jsonl", ts=_t) -> list[dict]:
    """The rows of the list polls inside the window, in file order.

    Files outside the window are skipped, with a count on stderr. A file inside it with
    no row from a list is a detail file (per-repo enrichment calls): it is not a poll of
    the study, and the run is refused rather than mixing it in. A file that straddles a
    window bound is refused too."""
    rows, skipped = [], 0
    for path in sorted(glob.glob(os.path.join(folder, pattern))):
        with open(path, encoding="utf-8") as fh:
            got = [json.loads(line) for line in fh if line.strip()]
        inside = [window.contains(ts(r["polled_at"])) for r in got]
        if not any(inside):
            skipped += 1
            continue
        name = os.path.basename(path)
        if not all(inside):
            raise SystemExit(f"{name} straddles a bound of window {window.name!r}")
        if not any(is_list_row(r) for r in got):
            raise SystemExit(f"{name} is in window {window.name!r} but holds no list row (a detail file): "
                             "refusing to mix it with the list polls")
        rows += got
    if skipped:
        print(f"window {window.name!r}: skipped {skipped} snapshot file(s) outside it in {folder}", file=sys.stderr)
    return rows
