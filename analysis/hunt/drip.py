"""The overnight like plateau of the pilot (E63): a drip added to each repo, or a daily rhythm?

Usage: python analysis/hunt/drip.py [data/polls] [data/hunt]
Reads the 24 pilot polls only. Prints one JSON object per question, counts, ranks and UTC times only,
never a repo id. The poll times below are the ones E63 fixed before any per-repo number was computed.
"""
from __future__ import annotations

import json
import math
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import Data, Obs, Repo, iso, load, load_salt, ts  # noqa: E402

# W: the plateau, 6 hourly intervals. B1 sorts the panel into thirds; B2 measures its rate outside W.
W = ("2026-12-05 19:46", "2026-12-06 01:46")
B1 = ("2026-12-05 10:39", "2026-12-05 15:12")
B2 = (("2026-12-05 15:12", "2026-12-05 17:12"), ("2026-12-06 01:46", "2026-12-06 03:46"))
SAME_HOURS = {"day_before": ("2026-12-04 21:35", "2026-12-05 01:35"),
              "plateau": ("2026-12-05 21:46", "2026-12-06 01:46"),
              "us_morning": ("2026-12-05 15:12", "2026-12-05 17:12")}
ONSET = ("2026-12-05 17:12", "2026-12-05 19:46", "2026-12-05 20:46")  # before, gap end, first W hour end
SNAP_S = 600  # a named time matches the poll within 10 min of it


class Polls:
    def __init__(self, data: Data):
        self.data = data

    def at(self, when: str) -> float:
        t = ts(when + ":00")
        p = min(self.data.polls, key=lambda p: abs(p - t))
        if abs(p - t) > SNAP_S:
            raise ValueError(f"no poll near {when}")
        return p

    def between(self, a: str, b: str) -> list[float]:
        lo, hi = self.at(a), self.at(b)
        return [p for p in self.data.polls if lo <= p <= hi]


def obs_at(rp: Repo, t: float) -> Obs | None:
    return next((o for o in rp.obs if o.t == t), None)


def trending_at(rp: Repo, *times: float) -> bool:
    return all((o := obs_at(rp, t)) is not None and o.rank is not None for t in times)


def rate(rp: Repo, t0: float, t1: float) -> float:
    return (obs_at(rp, t1).likes - obs_at(rp, t0).likes) / ((t1 - t0) / 3600)


def ranks(xs: list[float]) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    out = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            out[order[k]] = (i + j) / 2
        i = j + 1
    return out


def spearman(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3:
        return None
    rx, ry = ranks(xs), ranks(ys)
    if len(set(rx)) < 2 or len(set(ry)) < 2:
        return None
    return round(statistics.correlation(rx, ry), 2)


def thirds(data: Data, p: Polls) -> dict:
    """Question 1: is the excess in W the same for each repo (drip) or a multiple of its own rate?"""
    b1 = (p.at(B1[0]), p.at(B1[1]))
    b2 = [(p.at(a), p.at(b)) for a, b in B2]
    w = (p.at(W[0]), p.at(W[1]))
    hours = p.between(*W)
    panel = [rp for rp in data.repos.values()
             if trending_at(rp, *b1, *(t for piece in b2 for t in piece), *w)]
    rows = []
    for rp in panel:
        r_b2 = sum(obs_at(rp, t1).likes - obs_at(rp, t0).likes for t0, t1 in b2) / sum((t1 - t0) / 3600 for t0, t1 in b2)
        start = obs_at(rp, w[0])
        rows.append({"b1": rate(rp, *b1), "b2": r_b2, "w": rate(rp, *w), "rank": start.rank,
                     "likes": start.likes, "age_h": (w[0] - rp.created) / 3600,
                     "hourly": [obs_at(rp, b).likes - obs_at(rp, a).likes for a, b in zip(hours, hours[1:])
                                if obs_at(rp, a) and obs_at(rp, b)]})
    rows.sort(key=lambda r: r["b1"])
    n = len(rows)
    cut = [rows[: n // 3], rows[n // 3: n - n // 3], rows[n - n // 3:]]
    groups = []
    for name, g in zip(("bottom", "middle", "top"), cut):
        mb2, mw = statistics.fmean(r["b2"] for r in g), statistics.fmean(r["w"] for r in g)
        groups.append({"third": name, "repos": len(g), "b1_mean": round(statistics.fmean(r["b1"] for r in g), 2),
                       "b2_mean": round(mb2, 2), "w_mean": round(mw, 2), "excess": round(mw - mb2, 2),
                       "ratio": round(mw / mb2, 2) if mb2 else None})
    lo, hi = groups[0], groups[-1]
    b = hi["b2_mean"] / lo["b2_mean"] if lo["b2_mean"] > 0 else math.inf
    s = hi["excess"] / lo["excess"] if lo["excess"] > 0 else math.inf
    if b < 2:
        verdict = "undecided"
    else:
        verdict = "additive" if math.log(s) < 0.5 * math.log(b) else "proportional"
    excess = [r["w"] - r["b2"] for r in rows]
    full = [r["hourly"] for r in rows if len(r["hourly"]) == len(hours) - 1]
    disp = [statistics.pvariance(h) / statistics.fmean(h) for h in full if statistics.fmean(h) > 0]
    q = statistics.quantiles(excess, n=4) if n >= 4 else []
    return {"question": 1, "panel": n, "thirds": groups, "b": round(b, 2), "excess_top_over_bottom": round(s, 2),
            "verdict": verdict,
            "excess_quartiles": [round(x, 2) for x in q],
            # B1 is independent of both terms of the excess, so this correlation carries no shared noise
            "spearman_excess_vs": {"b1": spearman(excess, [r["b1"] for r in rows]),
                                   "rank": spearman(excess, [r["rank"] for r in rows]),
                                   "likes": spearman(excess, [r["likes"] for r in rows]),
                                   "age": spearman(excess, [r["age_h"] for r in rows])},
            "w_hourly_dispersion_median": round(statistics.median(disp), 2) if disp else None,
            "w_hourly_repos": len(disp)}


def edges(data: Data, p: Polls) -> dict:
    """Question 2: when the plateau starts (inside the 2.6 h gap) and when it stops."""
    t0, t1, t2 = (p.at(x) for x in ONSET)
    before = (p.at(B2[0][0]), t0)
    keep = [rp for rp in data.repos.values() if trending_at(rp, before[0], t0, t1, t2)]
    r0 = sum(rate(rp, *before) for rp in keep)
    r1 = sum(rate(rp, t1, t2) for rp in keep)
    gap = sum(obs_at(rp, t1).likes - obs_at(rp, t0).likes for rp in keep)
    gap_h = (t1 - t0) / 3600
    # gap = r0 * x + r1 * (gap_h - x), with x the hours before the start
    x = (r1 * gap_h - gap) / (r1 - r0) if r1 != r0 else None
    hours = p.between(W[0], "2026-12-06 03:46")
    drops = {}
    for stop in ("2026-12-05 23:46", "2026-12-06 00:46", W[1]):  # the first two are inside W, as controls
        i = hours.index(p.at(stop))
        elevated = [rp for rp in data.repos.values() if trending_at(rp, *hours[i - 3: i + 2])
                    and all(obs_at(rp, b).likes - obs_at(rp, a).likes >= 3
                            for a, b in zip(hours[i - 3: i], hours[i - 2: i + 1]))]
        nxt = [obs_at(rp, hours[i + 1]).likes - obs_at(rp, hours[i]).likes for rp in elevated]
        drops[iso(hours[i + 1])] = {"elevated_3_hours_before": len(elevated),
                                    "next_hour_2_or_less": sum(d <= 2 for d in nxt),
                                    "next_hour_median": statistics.median(nxt) if nxt else None}
    return {"question": 2, "repos": len(keep), "rate_before_per_h": round(r0), "rate_first_w_hour": round(r1),
            "gap_likes": gap, "start_estimate": iso(t0 + x * 3600) if x is not None else None,
            "drop_in_hour_ending": drops}


def entrants(data: Data, p: Polls) -> dict:
    """Question 3: does a repo that enters the list during W gain like the incumbents?"""
    hours = p.between(*W)
    start = hours[0]
    inc, ent = [], []
    for a, b in zip(hours, hours[1:]):
        for rp in data.repos.values():
            if trending_at(rp, a, b):
                d = obs_at(rp, b).likes - obs_at(rp, a).likes
                (inc if trending_at(rp, start) else ent).append(d)
    stay = [rp for rp in data.repos.values() if trending_at(rp, *hours)]
    counts = [sum(obs_at(rp, b).likes - obs_at(rp, a).likes >= 3 for a, b in zip(hours, hours[1:])) for rp in stay]
    k = len(hours) - 1
    share = sum(counts) / (k * len(stay)) if stay else 0
    hist = [counts.count(i) for i in range(k + 1)]
    binom = [round(len(stay) * math.comb(k, i) * share ** i * (1 - share) ** (k - i), 1) for i in range(k + 1)]

    def summary(xs: list[int]) -> dict:
        return {"pairs": len(xs), "share_3_or_more": round(sum(d >= 3 for d in xs) / len(xs), 2) if xs else None,
                "median": statistics.median(xs) if xs else None}
    return {"question": 3, "incumbents": summary(inc), "entrants": summary(ent),
            "repos_in_all_w_polls": len(stay), "hours_with_3_or_more": hist, "binomial_expected": binom}


def newest(data: Data, p: Polls) -> dict:
    """Question 4: the newest-models list, repos not in the trending list, per interval."""
    out = []
    for a, b in zip(data.polls, data.polls[1:]):
        if b - a > 3 * 3600:
            continue
        xs = []
        for rp in data.repos.values():
            oa, ob = obs_at(rp, a), obs_at(rp, b)
            if oa and ob and oa.in_newest and ob.in_newest and oa.rank is None and ob.rank is None:
                xs.append(ob.likes - oa.likes)
        if xs:
            h = (b - a) / 3600
            out.append({"interval_end": iso(b), "pairs": len(xs), "likes_per_h": round(sum(xs) / h, 1),
                        "share_1_or_more": round(sum(d >= 1 for d in xs) / len(xs), 2)})
    return {"question": 4, "intervals": out}


def same_hours(data: Data, p: Polls) -> dict:
    """Question 5: median per-repo likes per hour over the same clock hours on two days, and US morning."""
    out = {}
    for name, (a, b) in SAME_HOURS.items():
        t0, t1 = p.at(a), p.at(b)
        xs = [rate(rp, t0, t1) for rp in data.repos.values() if trending_at(rp, t0, t1)]
        out[name] = {"from": iso(t0), "to": iso(t1), "repos": len(xs), "median_per_h": round(statistics.median(xs), 2),
                     "mean_per_h": round(statistics.fmean(xs), 2)}
    out["ratio_plateau_over_day_before"] = round(out["plateau"]["median_per_h"] / out["day_before"]["median_per_h"], 2)
    return {"question": 5, **out}


def main(argv: list[str]) -> int:
    args = [a for a in argv[1:] if not a.startswith("--")]
    polls = args[0] if args else "data/polls"
    outdir = args[1] if len(args) > 1 else "data/hunt"
    data = load(polls, load_salt(os.path.join(outdir, "salt")))
    p = Polls(data)
    for f in (thirds, edges, entrants, newest, same_hours):
        print(json.dumps(f(data, p)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
