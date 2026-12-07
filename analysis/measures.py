"""M1–M5 in pure Python (standard library only), with the same semantics as measures.sql.

Usage: python3 measures.py <snapshots folder> [--all]  → one JSON line {"m","k","v"} per value, on stdout.
Aggregates only: no repo_id or author is printed.

By default only the 24 pilot polls are read (polled_at up to PILOT_LAST_POLL, E56): the later
enrichment polls of E54-E55 sit in the same folder and would change M1-M5. --all reads every row.
"""
from __future__ import annotations

import glob
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timezone

FLOOR = datetime(2022, 3, 2, 23, 29, 4, tzinfo=timezone.utc).timestamp()
# Last poll of the pilot (E46-E49). Same value in measures.sql and analysis/hunt/common.py.
PILOT_LAST_POLL = "2026-12-06 06:46:48"


def ts(s: str) -> float:
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp()


def q_inclusive(values: list[float], level: float) -> float:
    """quantileExactInclusive: linear interpolation at position level * (n - 1)."""
    xs = sorted(values)
    pos = level * (len(xs) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def age_bucket(hours: float) -> str:
    return "0-2d" if hours < 48 else "2-7d" if hours < 168 else "7-30d" if hours < 720 else "30d+"


def load(folder: str, until: str | None = PILOT_LAST_POLL) -> list[dict]:
    """Rows of every *.jsonl in folder, polled at or before `until` (None: no bound)."""
    bound = None if until is None else ts(until)
    rows = []
    for path in sorted(glob.glob(os.path.join(folder, "*.jsonl"))):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                r = json.loads(line)
                r["t"] = int(ts(r["polled_at"]))
                if bound is not None and r["t"] > bound:
                    continue
                c = ts(r["created_at"])
                r["c"] = c
                r["c_s"] = int(c // 1)  # dateDiff('second') : secondes franchies
                r["pipeline_tag"] = r.get("pipeline_tag") or ""
                rows.append(r)
    return rows


def measures(rows: list[dict]) -> list[tuple[str, str, float]]:
    out: list[tuple[str, str, float]] = []
    times = sorted({r["t"] for r in rows})
    idx = {t: i + 1 for i, t in enumerate(times)}
    by_key = {(r["repo_type"], r["hub_oid"], idx[r["t"]]): r for r in rows}

    # Pairs: the same repo in two consecutive global polls.
    pairs = []
    for (rt, oid, i), a in by_key.items():
        b = by_key.get((rt, oid, i + 1))
        if b is not None:
            pairs.append((a, b))

    # M1
    groups: dict[str, list] = defaultdict(list)
    for a, b in pairs:
        gap_min = round((b["t"] - a["t"]) / 60)
        gap = "~30 min" if gap_min < 45 else "~2 h" if gap_min <= 150 else "~9 h"
        groups[gap].append((a, b))
    for gap, ps in groups.items():
        n = len(ps)
        if n < 10:
            continue
        out.append(("M1", f"{gap}|pairs", n))
        for name, field in (("likes", "likes"), ("downloads", "downloads"),
                            ("downloadsAllTime", "downloads_all_time"), ("trendingScore", "trending_score")):
            out.append(("M1", f"{gap}|{name}", sum(a[field] != b[field] for a, b in ps) / n))

    # M2
    top_by_poll: dict[int, set] = defaultdict(set)
    shares = []
    per_poll: dict[int, list] = defaultdict(list)
    for r in rows:
        if r.get("trending_rank") is not None:
            per_poll[r["t"]].append(r)
            top_by_poll[idx[r["t"]]].add((r["repo_type"], r["hub_oid"]))
    for t, rs in per_poll.items():
        shares.append(sum(t - r["c_s"] < 168 * 3600 for r in rs) / len(rs))
    entrants = sum(len(top_by_poll[i] - top_by_poll[i - 1]) for i in range(2, len(times) + 1) if i in top_by_poll)
    hours = (times[-1] - times[0]) / 3600
    out += [("M2", "recent_share_mean", sum(shares) / len(shares)), ("M2", "recent_share_min", min(shares)),
            ("M2", "recent_share_max", max(shares)), ("M2", "entrants_total", entrants),
            ("M2", "entrants_per_day", entrants / hours * 24)]

    # M3a: each repo's last poll.
    last: dict[tuple, dict] = {}
    for r in rows:
        k = (r["repo_type"], r["hub_oid"])
        if k not in last or r["t"] > last[k]["t"]:
            last[k] = r
    buckets: dict[str, list] = defaultdict(list)
    for r in last.values():
        if r["c"] <= FLOOR:
            continue
        age_s = r["t"] - r["c_s"]
        buckets[age_bucket(age_s / 3600)].append(r["likes"] / max(age_s / 3600, 1))
    for b, vs in buckets.items():
        if len(vs) < 10:
            continue
        out.append(("M3a", f"{b}|n", len(vs)))
        for name, lvl in (("p50", 0.5), ("p90", 0.9), ("p99", 0.99)):
            out.append(("M3a", f"{b}|{name}", q_inclusive(vs, lvl)))

    # M3b: hub.deltas view (the repo's previous appearance), then the logic of query 12a, as counts.
    series: dict[tuple, list] = defaultdict(list)
    for r in rows:
        series[(r["repo_type"], r["hub_oid"])].append(r)
    agg: dict[tuple, dict] = {}
    for rs in series.values():
        rs.sort(key=lambda r: r["t"])
        for prev, cur in zip(rs, rs[1:]):
            dt = cur["t"] - prev["t"]
            if dt <= 0 or cur["c"] <= FLOOR:
                continue
            day = datetime.fromtimestamp(cur["t"], timezone.utc).date().isoformat()
            age_h = cur["t"] // 3600 - int(cur["c"] // 3600)  # dateDiff('hour') : heures franchies
            k = (day, cur["repo_type"], cur["repo_id"])
            a = agg.setdefault(k, {"dl": 0, "dt": 0, "age": age_h, "tag": cur["pipeline_tag"], "tag_t": cur["t"]})
            a["dl"] += cur["likes"] - prev["likes"]
            a["dt"] += dt
            a["age"] = min(a["age"], age_h)
            if cur["t"] >= a["tag_t"]:
                a["tag"], a["tag_t"] = cur["pipeline_tag"], cur["t"]
    peers: dict[tuple, list] = defaultdict(list)
    for (day, rt, _), a in agg.items():
        peers[(day, rt, a["tag"], age_bucket(a["age"]))].append(a["dl"] / (a["dt"] / 3600))
    scored: dict[str, list] = defaultdict(list)
    for (day, *_), vs in peers.items():
        if len(vs) < 10:
            continue
        med = q_inclusive(vs, 0.5)
        devs = [abs(v - med) for v in vs]
        mad, meanad = q_inclusive(devs, 0.5), sum(devs) / len(devs)
        scale = 1.4826 * mad if mad > 0 else 1.2533 * meanad
        for v in vs:
            scored[day].append(None if scale == 0 else (v - med) / scale)
    for day, zs in scored.items():
        out.append(("M3b", f"{day}|scored", len(zs)))
        out.append(("M3b", f"{day}|z_gt_5", sum(z is not None and z > 5 for z in zs)))

    # M4
    newest: dict[int, list] = defaultdict(list)
    for r in rows:
        if r["in_newest"]:
            newest[r["t"]].append(r["c"])
    rates, spans = [], []
    for cs in newest.values():
        span = round((max(cs) - min(cs)) * 1000) / 1000
        spans.append(span)
        rates.append(len(cs) / (span / 3600))
    out += [("M4", "per_hour_median", q_inclusive(rates, 0.5)), ("M4", "per_hour_min", min(rates)),
            ("M4", "per_hour_max", max(rates)), ("M4", "span_min_median", q_inclusive(spans, 0.5) / 60)]

    # M5
    both = [(a, b) for a, b in pairs if a["downloads_all_time"] is not None and b["downloads_all_time"] is not None]
    young = [r for r in rows if r["t"] - r["c_s"] < 48 * 3600]
    out += [("M5", "dlat_pairs", len(both)),
            ("M5", "dlat_negative", sum(b["downloads_all_time"] < a["downloads_all_time"] for a, b in both)),
            ("M5", "young_rows", len(young)),
            ("M5", "young_trending_zero_or_null_share", sum(not r["trending_score"] for r in young) / len(young)),
            ("M5", "repos", len(last)),
            ("M5", "repos_created_at_floor", sum(r["c"] <= FLOOR for r in last.values()))]
    return out


def main() -> None:
    args = [a for a in sys.argv[1:] if a != "--all"]
    until = None if "--all" in sys.argv[1:] else PILOT_LAST_POLL
    rows = load(args[0], until)
    polls = len({r["t"] for r in rows})
    if polls < 2:
        # M1, M2 and M5 compare consecutive polls; one snapshot has no interval.
        sys.exit(f"need at least 2 snapshots, found {polls} in {args[0]}")
    for m, k, v in sorted(measures(rows)):
        print(json.dumps({"m": m, "k": k, "v": round(float(v), 4)}))


if __name__ == "__main__":
    main()
