"""Like increments per poll interval, by trending rank (E62): finds intervals where many trending
repos jump at once, and whether the jump follows list position rather than the repos.

Usage: python analysis/hunt/intervals.py [data/polls] [data/hunt] [--all] [--since=2026-12-07T03:00] [--big=20]
--all lifts the pilot window. --since=<ISO time, UTC> keeps only the polls from that time on, and implies --all.
--big=<likes> is the increment that counts a repo as jumping in an interval (default 20).
Prints one JSON object per interval, then a summary. Counts, ranks and UTC times only, never a repo id.
"""
from __future__ import annotations

import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import PILOT_LAST_POLL, Data, iso, load, load_salt, pairs, ts  # noqa: E402
from lockstep import MAX_GAP_S, since  # noqa: E402

BIG = 20


def intervals(data: Data, big: int = BIG) -> list[dict]:
    """Per interval between consecutive polls (at most MAX_GAP_S apart), over repos in the trending
    list at both ends: (increment, rank at the start, author key)."""
    by: dict[int, list[tuple[int, int, str]]] = defaultdict(list)
    for rp, i, a, b in pairs(data):
        if a.rank is None or b.rank is None or b.t - a.t > MAX_GAP_S:
            continue
        by[i].append((b.likes - a.likes, a.rank, rp.author))
    out = []
    for i in sorted(by):
        xs = by[i]
        jumped = sorted(r for d, r, _a in xs if d >= big)
        out.append({
            "interval_end": iso(data.polls[i + 1]),
            "hours": round((data.polls[i + 1] - data.polls[i]) / 3600, 2),
            "pairs": len(xs),
            "likes_sum": sum(d for d, _r, _a in xs),
            "increment_max": max(d for d, _r, _a in xs),
            "share_3_or_more": round(sum(d >= 3 for d, _r, _a in xs) / len(xs), 2),
            "jumped": len(jumped),
            "jumped_authors": len({a for d, _r, a in xs if d >= big}),
            "jumped_increments": [min((d for d, _r, _a in xs if d >= big), default=None),
                                  max((d for d, _r, _a in xs if d >= big), default=None)],
            # True when the jumping repos are exactly the top of the list, ranks 1..n with no gap
            "jumped_are_top_ranks": bool(jumped) and jumped == list(range(1, len(jumped) + 1)),
        })
    return out


def main(argv: list[str]) -> int:
    args = [a for a in argv[1:] if not a.startswith("--")]
    polls = args[0] if args else "data/polls"
    outdir = args[1] if len(args) > 1 else "data/hunt"
    start = next((a.split("=", 1)[1] for a in argv if a.startswith("--since=")), None)
    big = int(next((a.split("=", 1)[1] for a in argv if a.startswith("--big=")), BIG))
    whole = "--all" in argv or start is not None
    data = load(polls, load_salt(os.path.join(outdir, "salt")), until=None if whole else PILOT_LAST_POLL)
    if start is not None:
        data = since(data, ts(start.replace("T", " ").rstrip("Z")))
    rows = intervals(data, big)
    for r in rows:
        print(json.dumps(r))
    sums = sorted(r["likes_sum"] for r in rows)
    print(json.dumps({"intervals": len(rows), "with_jumps": sum(r["jumped"] > 0 for r in rows),
                      "likes_sum_median": sums[len(sums) // 2] if sums else None}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
