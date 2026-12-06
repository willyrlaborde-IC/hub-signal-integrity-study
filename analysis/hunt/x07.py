"""Tag or name: which one triggers the x0.7 trendingScore factor (protocol in x07-protocol.md, E57).

Usage: python analysis/hunt/x07.py [data/polls] [--since=2026-12-07T03:00]
--since=<ISO time, UTC> keeps only the tagged polls from that time on (the protocol counts polls made
after it was written, so block C is read without the E54 poll).
Reads the raw trending-list responses that carry `tags` (polls made with --enrich), and, with
--carry-back, the earlier snapshots of the same repos whose lastModified is unchanged.
Prints one JSON object of counts per group. No repo id or author is printed.
"""
from __future__ import annotations

import glob
import json
import os
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

KEYWORDS = ("uncensored", "abliterated", "heretic", "obliterated")
YOUNG_DAYS = 3.0
MIN_OFF = 3  # certain non-x0.7 values a young repo needs, with no x0.7 value, to count as "off"


@dataclass(frozen=True)
class Obs:
    repo: str            # repo id, kept in memory only
    t: float             # poll time, epoch seconds
    age_days: float
    score: float | None
    tagged: bool | None  # content tag present; None when tags were not fetched
    named: bool          # keyword in the repo id
    tags_from: str       # "poll" (tags in this response) or "carry" (carried back, lastModified unchanged)


def ts(s: str) -> float:
    s = s.replace("Z", "+00:00")
    d = datetime.fromisoformat(s)
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()


def shape(v: float | None) -> str:
    """x07: a x0.7 state for sure. not: no x0.7 state, if raw scores are integers. ambiguous: either."""
    if v is None:
        return "none"
    if v == round(v):
        return "ambiguous" if round(v) % 7 == 0 else "not"
    if 2 * v == round(2 * v):
        return "ambiguous" if round(2 * v) % 7 == 0 else "not"
    r = v / 0.7
    return "x07" if abs(r - round(r)) < 1e-6 else "other"


def named(repo_id: str) -> bool:
    return any(k in repo_id.lower() for k in KEYWORDS)


def tagged(tags: list[str]) -> bool:
    low = {t.lower() for t in tags}
    return any(k in low for k in KEYWORDS)


def tagged_polls(folder: str) -> tuple[list[Obs], dict[str, tuple[str, bool]]]:
    """Observations from trending-list responses that include tags, and per repo its latest
    (lastModified, tagged) pair, for the carry-back."""
    out: list[Obs] = []
    latest: dict[str, tuple[float, str, bool]] = {}
    for index in sorted(glob.glob(os.path.join(folder, "raw-*", "index.jsonl"))):
        raw = os.path.dirname(index)
        with open(index, encoding="utf-8") as fh:
            entries = [json.loads(line) for line in fh]
        for e in entries:
            url = e["url"]
            if e.get("status") != 200 or "sort=trendingScore" not in url or "expand[]=tags" not in url:
                continue
            date = dict((k.lower(), v) for k, v in e["headers"]).get("date")
            t = parsedate_to_datetime(date).timestamp()
            with open(os.path.join(raw, f"{e['n']:03d}.body"), encoding="utf-8") as fb:
                items = json.load(fb)
            for m in items:
                tg = tagged(m.get("tags") or [])
                out.append(Obs(m["id"], t, (t - ts(m["createdAt"])) / 86400, m.get("trendingScore"),
                               tg, named(m["id"]), "poll"))
                if m["id"] not in latest or t > latest[m["id"]][0]:
                    latest[m["id"]] = (t, m.get("lastModified") or "", tg)
    return out, {k: (lm, tg) for k, (_t, lm, tg) in latest.items()}


def carried(folder: str, known: dict[str, tuple[str, bool]], before: float) -> list[Obs]:
    """Trending rows from snapshots polled before `before`, for repos whose lastModified then equals
    the one seen with tags. Tags come from repo files, so an unchanged lastModified is taken as
    unchanged tags (an assumption: tags the Hub adds on its side would escape it)."""
    out = []
    for path in sorted(glob.glob(os.path.join(folder, "snapshots-*.jsonl"))):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                r = json.loads(line)
                t = ts(r["polled_at"])
                if r["trending_rank"] is None or t >= before or r["repo_id"] not in known:
                    continue
                lm, tg = known[r["repo_id"]]
                if not r["last_modified"] or ts(r["last_modified"]) != ts(lm):
                    continue
                out.append(Obs(r["repo_id"], t, (t - ts(r["created_at"])) / 86400, r["trending_score"],
                               tg, named(r["repo_id"]), "carry"))
    return out


def verdicts(obs: list[Obs]) -> dict[str, tuple[bool, bool, str]]:
    """Per repo: (tagged, named, on|off|undetermined), from its observations under YOUNG_DAYS."""
    by: dict[str, list[Obs]] = defaultdict(list)
    for o in obs:
        if o.age_days < YOUNG_DAYS and o.tagged is not None:
            by[o.repo].append(o)
    out = {}
    for repo, os_ in by.items():
        shapes = Counter(shape(o.score) for o in os_)
        v = "on" if shapes["x07"] else "off" if shapes["not"] >= MIN_OFF else "undetermined"
        out[repo] = (os_[0].tagged, os_[0].named, v)
    return out


GROUPS = {(True, True): "tag+name", (True, False): "tag only", (False, True): "name only", (False, False): "neither"}


def table(obs: list[Obs]) -> dict:
    v = verdicts(obs)
    counts: dict[str, Counter] = {g: Counter() for g in GROUPS.values()}
    for tg, nm, verdict in v.values():
        counts[GROUPS[(tg, nm)]][verdict] += 1
    other = sum(shape(o.score) == "other" for o in obs)
    return {"repos": len(v), "values": len(obs), "other_shape_values": other,
            "groups": {g: dict(c) for g, c in counts.items()}}


def main(argv: list[str]) -> int:
    args = [a for a in argv[1:] if not a.startswith("--")]
    folder = args[0] if args else "data/polls"
    obs, known = tagged_polls(folder)
    start = next((a.split("=", 1)[1] for a in argv if a.startswith("--since=")), None)
    if start:
        obs = [o for o in obs if o.t >= ts(start)]
    if not obs:
        print(json.dumps({"error": "no trending-list response with tags in " + folder}))
        return 1
    report = {"tags_in_poll": table(obs)}
    if "--carry-back" in argv:
        first = min(o.t for o in obs)
        report["with_carry_back"] = table(obs + carried(folder, known, first))
    print(json.dumps(report, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
