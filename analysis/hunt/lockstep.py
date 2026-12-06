"""Lockstep detector (E52 method change, E58): near-equal like increments in one interval on at
least 3 trending repos by different authors.

Usage: python analysis/hunt/lockstep.py [data/polls] [data/hunt] [--all] [--since=2026-12-07T03:00]
--all lifts the pilot window (needed for polls made after the pilot, such as block C).
--since=<ISO time, UTC> keeps only the polls from that time on, and implies --all.
Prints aggregates only: interval end, group size, author count, increment range. No repo id.
"""
from __future__ import annotations

import json
import os
import random
import sys
from collections import defaultdict
from dataclasses import dataclass

from common import PILOT_LAST_POLL, Data, iso, load, load_salt, pairs, ts

MIN_INCREMENT = 50     # likes gained in the interval, per repo; at 20 the pilot is near the null (E58)
REL_TOL = 0.03         # two increments are "near-equal" within 3% of the larger one...
ABS_TOL = 3            # ...or within 3 likes, whichever is wider
MIN_REPOS = 3
MAX_GAP_S = 3 * 3600   # intervals longer than this are skipped (the overnight gap of the pilot)


@dataclass(frozen=True)
class Group:
    interval: int        # index of the interval (poll i to poll i+1)
    repos: tuple[str, ...]
    authors: int
    lo: int
    hi: int


def near(a: int, b: int) -> bool:
    return abs(a - b) <= max(ABS_TOL, REL_TOL * max(a, b))


def groups_in(incs: list[tuple[int, str, str]], interval: int) -> list[Group]:
    """incs: (increment, repo key, author key) for one interval. Chains of near-equal increments,
    sorted by size, kept when they hold at least MIN_REPOS repos by MIN_REPOS distinct authors."""
    big = sorted(x for x in incs if x[0] >= MIN_INCREMENT)
    out, chain = [], []
    for x in big + [None]:
        if x is not None and chain and near(chain[-1][0], x[0]) and near(chain[0][0], x[0]):
            chain.append(x)
            continue
        if len(chain) >= MIN_REPOS and len({a for _d, _r, a in chain}) >= MIN_REPOS:
            out.append(Group(interval, tuple(r for _d, r, _a in chain), len({a for _d, _r, a in chain}),
                             chain[0][0], chain[-1][0]))
        chain = [x] if x is not None else []
    return out


def increments(data: Data) -> dict[int, list[tuple[int, str, str]]]:
    """Like increments per interval, for repos in the trending list at both ends."""
    by: dict[int, list[tuple[int, str, str]]] = defaultdict(list)
    for rp, i, a, b in pairs(data):
        if a.rank is None or b.rank is None or b.t - a.t > MAX_GAP_S:
            continue
        by[i].append((b.likes - a.likes, rp.key, rp.author))
    return by


def detect(data: Data) -> list[Group]:
    by = increments(data)
    return [g for i in sorted(by) for g in groups_in(by[i], i)]


def null_counts(data: Data, draws: int = 200, seed: int = 58) -> list[int]:
    """Groups found after shuffling, for each repo, its own increments across the intervals it
    spans. Keeps each repo's sizes, breaks their timing."""
    by = increments(data)
    series: dict[str, list[tuple[int, int, str]]] = defaultdict(list)  # repo -> (interval, inc, author)
    for i, xs in by.items():
        for d, r, a in xs:
            series[r].append((i, d, a))
    rng = random.Random(seed)
    out = []
    for _ in range(draws):
        shuffled: dict[int, list[tuple[int, str, str]]] = defaultdict(list)
        for r, xs in series.items():
            incs = [d for _i, d, _a in xs]
            rng.shuffle(incs)
            for (i, _d, a), d in zip(xs, incs):
                shuffled[i].append((d, r, a))
        out.append(sum(len(groups_in(v, i)) for i, v in shuffled.items()))
    return out


def report(data: Data) -> dict:
    found = detect(data)
    null = sorted(null_counts(data))
    n = len(null)
    return {
        "intervals": len(increments(data)),
        "groups": len(found),
        "null_mean": round(sum(null) / n, 2),
        "null_p95": null[int(0.95 * (n - 1))],
        "p_value": round((1 + sum(x >= len(found) for x in null)) / (n + 1), 3),
        "found": [{"interval_end": iso(data.polls[g.interval + 1]), "repos": len(g.repos),
                   "authors": g.authors, "increment_min": g.lo, "increment_max": g.hi} for g in found],
    }


def since(data: Data, t: float) -> Data:
    """The same data, without the polls before t."""
    for rp in data.repos.values():
        rp.obs = [o for o in rp.obs if o.t >= t]
    return Data([p for p in data.polls if p >= t], data.repos, data.names)


def main(argv: list[str]) -> int:
    args = [a for a in argv[1:] if not a.startswith("--")]
    polls = args[0] if args else "data/polls"
    outdir = args[1] if len(args) > 1 else "data/hunt"
    start = next((a.split("=", 1)[1] for a in argv if a.startswith("--since=")), None)
    whole = "--all" in argv or start is not None
    data = load(polls, load_salt(os.path.join(outdir, "salt")), until=None if whole else PILOT_LAST_POLL)
    if start is not None:
        data = since(data, ts(start.replace("T", " ").rstrip("Z")))
    print(json.dumps(report(data), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
