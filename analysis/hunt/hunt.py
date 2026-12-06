"""E51 bounded threat hunt on the pilot snapshots (no API call).

Usage (from the repo root, Python >= 3.11, standard library only):
    python analysis/hunt/hunt.py [data/polls] [data/hunt] [--window pilot|all|START..END]

Reads only the list polls inside the study window (analysis/window.py), by default the
24 pilot polls, whatever else the collector has since written to the folder.

Prints aggregate results as JSON on stdout. Writes, in the git-ignored output folder:
  - salt              random salt for the hashes (created on first run)
  - flags.csv         flagged repos, hashed keys only
  - review-list.csv   flagged repos with their real repo id, for manual review by the
                      maintainer only. Never print or commit this file.
Published numbers are counts and shares over groups of at least 10 repos.
"""
from __future__ import annotations

import csv
import json
import os
import random
import statistics as st
import sys
from collections import Counter, defaultdict
from itertools import combinations

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import MIN_GROUP, Data, download_refreshes, iso, load, load_salt, pairs  # noqa: E402
from window import split_window_arg  # noqa: E402  (common puts analysis/ on the path)

SEED = 51

# ---------------------------------------------------------------- H1: likes without use


def h1(data: Data, likes_min=50, dl_max=50, margin_h=24):
    """Trending repos with many likes and almost no downloads, controlled for the download lag."""
    refreshes = download_refreshes(data)
    trending = [r for r in data.repos.values() if r.trending]
    if not refreshes:
        # Without an observed batch refresh the download lag cannot be controlled
        # for, so H1 judges nothing rather than flag every young repo.
        return {"trending_repos": len(trending), "last_download_refresh": None,
                "skipped": "no download refresh observed in the window"}, []
    last_refresh = refreshes[-1]

    def flagged(lmin, dmax, margin):
        # A repo whose last download count is unknown cannot be judged on downloads.
        eligible = [r for r in trending
                    if r.created < last_refresh - margin * 3600 and r.obs[-1].downloads is not None]
        hits = [r for r in eligible if r.obs[-1].likes >= lmin and r.obs[-1].downloads < dmax]
        return eligible, hits

    grid = []
    for margin in (0, 24, 72):
        for lmin, dmax in ((20, 50), (50, 10), (50, 50), (50, 100), (100, 50), (200, 100)):
            el, hits = flagged(lmin, dmax, margin)
            grid.append({"margin_h": margin, "likes_min": lmin, "downloads_max": dmax,
                         "eligible": len(el), "flagged": len(hits)})
    eligible, hits = flagged(likes_min, dl_max, margin_h)
    rest = [r for r in eligible if r not in hits]
    lib_empty = lambda rs: sum(r.library == "" for r in rs)  # noqa: E731
    out = {
        "last_download_refresh": iso(last_refresh),
        "trending_repos": len(trending),
        "trending_created_after_last_refresh": sum(r.created >= last_refresh for r in trending),
        "rule": f"likes>={likes_min}, downloads<{dl_max}, created >= {margin_h} h before the last refresh",
        "eligible": len(eligible),
        "flagged": len(hits),
        "flagged_downloads_zero_at_every_poll": sum(all(o.downloads == 0 for o in r.obs) for r in hits),
        "flagged_no_library_tag": lib_empty(hits),
        "eligible_no_library_tag": lib_empty(eligible),
        "eligible_downloads_zero": sum(r.obs[-1].downloads == 0 for r in eligible),
        "median_likes_gained_in_window": {
            "flagged": st.median(r.obs[-1].likes - r.obs[0].likes for r in hits) if hits else None,
            "others": st.median(r.obs[-1].likes - r.obs[0].likes for r in rest) if rest else None,
        },
        "sensitivity": grid,
    }
    return out, [(r.key, "H1", f"likes>={likes_min} downloads<{dl_max}") for r in hits]


# ---------------------------------------------------------------- H2: creation bursts


def name_similarity(names: list[str]) -> float:
    """Mean pairwise common-prefix ratio of repo names (without the namespace). Computed in memory only."""
    def lcp(a, b):
        n = 0
        for x, y in zip(a, b):
            if x != y:
                break
            n += 1
        return n / max(len(a), len(b), 1)
    ps = [lcp(a, b) for a, b in combinations(names, 2)]
    return sum(ps) / len(ps) if ps else 0.0


def densest_window(created: list[float], window_s: float) -> tuple[int, int]:
    """(start, end) indexes, inclusive, of the largest set of sorted times within window_s."""
    best, j = (0, 0), 0
    for i in range(len(created)):
        while created[i] - created[j] > window_s:
            j += 1
        if i - j > best[1] - best[0]:
            best = (j, i)
    return best


def h2(data: Data, k=5, window_min=10, modal_variant=0.8, name_variant=0.4, modal_hetero=0.6):
    new = [r for r in data.repos.values() if r.newest]
    if not new:
        return {"new_repos": 0, "skipped": "no repo seen in the newest list"}, []
    by = defaultdict(list)
    for r in new:
        by[r.author].append(r)
    sizes = sorted((len(v) for v in by.values()), reverse=True)
    bursts, flags = [], []
    in_burst: set[str] = set()
    for author, rs in by.items():
        rs = sorted(rs, key=lambda r: r.created)
        a, b = densest_window([r.created for r in rs], window_min * 60)
        if b - a + 1 < k:
            continue
        burst = rs[a:b + 1]
        in_burst.update(r.key for r in burst)
        tags = Counter((r.pipeline, r.library) for r in burst)
        modal = tags.most_common(1)[0][1] / len(burst)
        sim = name_similarity([data.names[r.key].split("/", 1)[-1].lower() for r in burst])
        if modal >= modal_variant and sim >= name_variant:
            kind = "variants"
        elif modal < modal_hetero:
            kind = "heterogeneous"
        else:
            kind = "same-tags-distinct-names"
        bursts.append({"size": len(burst), "kind": kind, "empty_tags": tags.most_common(1)[0][0] == ("", ""),
                       "likes": sum(r.obs[-1].likes for r in burst), "trending": sum(r.trending for r in burst)})
        flags.append((burst[0].key, "H2", f"{kind}; burst of {len(burst)} in {window_min} min; first repo of the burst"))
    others = [r for r in new if r.key not in in_burst]
    kinds = Counter(x["kind"] for x in bursts)
    out = {
        "new_repos": len(new),
        "authors": len(by),
        "top10_author_share": round(sum(sizes[:10]) / len(new), 3),
        "authors_ge10": sum(s >= 10 for s in sizes),
        "authors_ge5": sum(s >= 5 for s in sizes),
        "single_repo_authors": sum(s == 1 for s in sizes),
        "rule": f">= {k} new repos by one author within {window_min} min (densest window per author)",
        "burst_authors": len(bursts),
        "repos_in_bursts": len(in_burst),
        "kinds": dict(kinds),
        "repos_by_kind": {kd: sum(x["size"] for x in bursts if x["kind"] == kd) for kd in kinds},
        "bursts_with_empty_tags": sum(x["empty_tags"] for x in bursts),
        "burst_repos_with_a_like": sum(r.obs[-1].likes > 0 for r in new if r.key in in_burst),
        "burst_repos_trending": sum(x["trending"] for x in bursts),
        "other_new_repos": len(others),
        "other_new_repos_with_a_like": sum(r.obs[-1].likes > 0 for r in others),
        "other_new_repos_trending": sum(r.trending for r in others),
    }
    return out, flags


# ---------------------------------------------------------------- H3: synchronized like jumps


def curveball(rows: list[frozenset], rng: random.Random, steps: int) -> list[frozenset]:
    """Random binary matrix with the same row and column sums (Strona et al. 2014)."""
    m = [set(x) for x in rows]
    for _ in range(steps):
        p, q = rng.sample(range(len(m)), 2)
        a, b = m[p], m[q]
        only_a, only_b = list(a - b), list(b - a)
        if not only_a and not only_b:
            continue
        pool = only_a + only_b
        rng.shuffle(pool)
        both = a & b
        m[p], m[q] = both | set(pool[:len(only_a)]), both | set(pool[len(only_a):])
    return [frozenset(x) for x in m]


def co_jump_pairs(rows: list[frozenset], m: int) -> list[tuple[int, int]]:
    return [(a, b) for a, b in combinations(range(len(rows)), 2) if len(rows[a] & rows[b]) >= m]


def h3(data: Data, mult=5, floor=5, m=3, max_gap_h=3, draws=200, rng=None):
    rng = rng or random.Random(SEED)
    gap = [(data.polls[i + 1] - data.polls[i]) / 3600 for i in range(len(data.polls) - 1)]
    ivs = [i for i, g in enumerate(gap) if g <= max_gap_h]
    rate = defaultdict(dict)
    for rp, i, a, b in pairs(data):
        if a.rank is not None and b.rank is not None and i in ivs:
            rate[rp.key][i] = (b.likes - a.likes) / gap[i]
    # Order by the real repo id, not the salted hash: the row order feeds the
    # seeded null, so a salted order made p depend on the private salt.
    # The ids stay in memory and are never printed.
    keys = sorted((k for k, v in rate.items() if len(v) == len(ivs)), key=lambda k: data.names[k])

    def matrix(mu, fl):
        rows = []
        for k in keys:
            v = rate[k]
            thr = max(fl, mu * max(st.median(v.values()), 0.5))
            rows.append(frozenset(i for i in ivs if v[i] >= thr))
        return rows

    def test(mu, fl, mm):
        rows = matrix(mu, fl)
        obs = co_jump_pairs(rows, mm)
        null = [len(co_jump_pairs(curveball(rows, rng, 5000), mm)) for _ in range(draws)]
        return rows, obs, {
            "jump_rule": f"likes/h >= max({fl}, {mu} x the repo's median likes/h)", "min_shared_intervals": mm,
            "jumps": sum(len(x) for x in rows), "observed_pairs": len(obs),
            "null_mean": round(st.mean(null), 1), "null_p95": sorted(null)[int(0.95 * draws) - 1],
            "p_value": round((1 + sum(x >= len(obs) for x in null)) / (1 + draws), 3),
            "repos_in_pairs": len({i for p in obs for i in p}),
        }

    if len(keys) < 2 or not ivs:
        return {"repos_in_trending_at_every_interval": len(keys), "intervals": len(ivs),
                "skipped": "needs two repos in trending at every interval"}, []
    authors = [data.repos[k].author for k in keys]
    sens = [test(mu, fl, mm)[2] for mu, fl, mm in ((3, 5, 3), (3, 5, 4), (5, 5, 4))]
    rows, obs, main = test(mult, floor, m)
    main["same_author_pairs"] = sum(authors[a] == authors[b] for a, b in obs)
    partners = Counter(i for p in obs for i in p)
    out = {
        "repos_in_trending_at_every_interval": len(keys),
        "intervals": len(ivs),
        "null": "curveball: same jumps per repo and per interval",
        "main": main,
        "sensitivity": sens,
    }
    flags = [(keys[i], "H3", f"co-jumps with {c} other repo(s) in >= {m} intervals") for i, c in partners.items()]
    return out, flags


# ---------------------------------------------------------------- H4: trendingScore vs new likes


def fit_slope(xs, ys):
    """Least squares y = a + b x."""
    mx, my = st.mean(xs), st.mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        raise ValueError("every x is the same: no slope to fit")
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    return my - b * mx, b


def corr(xs, ys):
    mx, my = st.mean(xs), st.mean(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = (sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys)) ** 0.5
    return num / den if den else 0.0


def h4(data: Data, young_days=3, z=5, min_abs=10, max_gap_h=3):
    gap = [(data.polls[i + 1] - data.polls[i]) / 3600 for i in range(len(data.polls) - 1)]
    pp = [(rp, i, a, b) for rp, i, a, b in pairs(data)
          if a.rank is not None and b.rank is not None and gap[i] <= max_gap_h]
    by_age = {}
    for lo, hi, label in ((0, 3, "0-3d"), (3, 7, "3-7d"), (7, 30, "7-30d"), (30, 1e9, "30d+")):
        sub = [(b.likes - a.likes, b.score - a.score) for rp, i, a, b in pp if lo <= (a.t - rp.created) / 86400 < hi]
        big = [y / x for x, y in sub if x >= 5]
        # An empty age band is a legitimate result (e.g. no young repo in trending).
        by_age[label] = {"pairs": len(sub), "corr_dlikes_dscore": round(corr(*zip(*sub)), 2) if len(sub) >= 2 else None,
                         "median_dscore_per_like_when_dlikes_ge5": round(st.median(big), 2) if len(big) >= MIN_GROUP else None}
    young = [(rp, i, a, b) for rp, i, a, b in pp if (a.t - rp.created) / 86400 < young_days]
    xs = [b.likes - a.likes for *_, a, b in young]
    ys = [b.score - a.score for *_, a, b in young]
    if len(young) < MIN_GROUP:
        return {"by_age": by_age, "gap_rule": f"intervals of at most {max_gap_h} h",
                "young_pairs": len(young), "skipped": f"fewer than {MIN_GROUP} young pairs to fit"}, []
    keep = list(range(len(xs)))
    for _ in range(3):  # refit on inliers
        try:
            a0, b0 = fit_slope([xs[k] for k in keep], [ys[k] for k in keep])
        except ValueError as exc:
            return {"by_age": by_age, "gap_rule": f"intervals of at most {max_gap_h} h",
                    "young_pairs": len(young), "skipped": str(exc)}, []
        res = [y - (a0 + b0 * x) for x, y in zip(xs, ys)]
        med = st.median(res)
        mad = 1.4826 * st.median(abs(r - med) for r in res)
        keep = [k for k, r in enumerate(res) if abs(r - med) <= z * mad]
    ext = [k for k, r in enumerate(res) if abs(r - med) > z * mad and abs(r) >= min_abs]
    reps = Counter(young[k][0].key for k in ext)
    out = {
        "by_age": by_age,
        "gap_rule": f"intervals of at most {max_gap_h} h",
        "young_model": f"dscore = a + b dlikes on pairs of repos under {young_days} days old, refit on inliers",
        "young_pairs": len(young), "young_repos": len({rp.key for rp, *_ in young}),
        "a": round(a0, 2), "b": round(b0, 3), "robust_sd": round(mad, 2),
        "inlier_corr": round(corr([xs[k] for k in keep], [ys[k] for k in keep]), 2),
        "extreme_rule": f"|residual| > {z} robust sd and >= {min_abs} points",
        "extreme_pairs": len(ext),
        "extreme_score_above_model": sum(res[k] > 0 for k in ext),
        "extreme_score_below_model": sum(res[k] < 0 for k in ext),
        "extreme_repos": len(reps),
        "extreme_intervals_top": Counter(iso(data.polls[young[k][1] + 1]) for k in ext).most_common(3),
        "negative_like_deltas_all_pairs": sum(b.likes < a.likes for *_, a, b in pairs(data)),
        "all_pairs": sum(1 for _ in pairs(data)),
    }
    flags = [(k, "H4", f"{c} extreme residual(s), score {'above' if any(res[j] > 0 for j in ext if young[j][0].key == k) else 'below'} model")
             for k, c in reps.items()]
    return out, flags


# ---------------------------------------------------------------- main

REVIEW_HEADER = ["hypothesis", "why", "repo_hash", "repo_id", "url", "legit_explanation(yes/no/unsure)", "note"]


def read_verdicts(path: str) -> dict[tuple[str, str], tuple[str, str]]:
    """Verdicts and notes already written by the maintainer, by (repo_hash, hypothesis).

    A rerun must keep them: the review list is the only place they live."""
    if not os.path.exists(path):
        return {}
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    if not rows or rows[0] != REVIEW_HEADER:
        raise SystemExit(f"refusing to rewrite {path}: unexpected header")
    out = {}
    for r in rows[1:]:
        hyp, _why, key, _rid, _url, verdict, note = r
        if verdict or note:
            out[(key, hyp)] = (verdict, note)
    return out


MIN_POLLS = 2  # every hypothesis works on intervals between polls


def main(argv: list[str]) -> int:
    try:
        argv, window = split_window_arg(argv)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    polls = argv[1] if len(argv) > 1 else "data/polls"
    outdir = argv[2] if len(argv) > 2 else "data/hunt"
    data = load(polls, load_salt(os.path.join(outdir, "salt")), window)
    if len(data.polls) < MIN_POLLS:
        print(f"need at least {MIN_POLLS} snapshots, found {len(data.polls)} in {polls} "
              f"within window {window.name!r}", file=sys.stderr)
        return 2
    results, flags = {}, []
    for name, fn in (("H1", h1), ("H2", h2), ("H3", h3), ("H4", h4)):
        res, fl = fn(data)
        results[name] = res
        flags += fl
    results["data"] = {"window": window.name, "polls": len(data.polls), "first": iso(data.polls[0]), "last": iso(data.polls[-1]),
                       "distinct_repos": len(data.repos), "api_calls": 0}
    with open(os.path.join(outdir, "flags.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["repo_hash", "hypothesis", "why"])
        w.writerows(flags)
    review = os.path.join(outdir, "review-list.csv")
    kept = read_verdicts(review)
    flagged = {(key, hyp) for key, hyp, _why in flags}
    lost = sorted(set(kept) - flagged)
    if lost:
        print(f"refusing to rewrite {review}: {len(lost)} reviewed row(s) are no longer flagged. "
              "Move the file aside to start a new review.", file=sys.stderr)
        return 1
    tmp = review + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(REVIEW_HEADER)
        for key, hyp, why in sorted(flags, key=lambda f: (f[1], f[2])):
            rid = data.names[key]
            verdict, note = kept.get((key, hyp), ("", ""))
            w.writerow([hyp, why, key, rid, f"https://huggingface.co/{rid}", verdict, note])
    os.chmod(tmp, 0o600)
    os.replace(tmp, review)
    results["flags_by_hypothesis"] = dict(Counter(f[1] for f in flags))
    json.dump(results, sys.stdout, indent=1)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
