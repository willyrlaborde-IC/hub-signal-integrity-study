"""Shared loading for the E51 hunt: snapshots in, salted hashes out.

repo_id, author and hub_oid are replaced by salted hashes as soon as a row is read.
The real repo_id is kept only in a side table (`Data.names`) that is used for one
thing: writing the local review list. Nothing in this package prints it.
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import secrets
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone

MIN_GROUP = 10  # published counts and shares only on groups of at least 10 repos
# Last poll of the pilot (E46-E49). Later polls in the same folder (the E54-E55 enrichment)
# are skipped by default (E56). Same value in analysis/measures.py and measures.sql.
PILOT_LAST_POLL = "2026-12-06 06:46:48"


def ts(s: str) -> float:
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp()


def iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def load_salt(path: str) -> bytes:
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(secrets.token_hex(32))
        os.chmod(path, 0o600)
    with open(path, encoding="utf-8") as fh:
        return fh.read().strip().encode()


def hasher(salt: bytes):
    def h(value: str) -> str:
        return hashlib.sha256(salt + b"\x00" + value.encode()).hexdigest()[:12]
    return h


@dataclass
class Obs:
    t: float
    likes: int
    downloads: int | None  # None when the API gave no count (the collector accepts that row)
    score: float
    rank: int | None
    in_newest: bool


@dataclass
class Repo:
    key: str
    author: str
    created: float
    pipeline: str
    library: str
    obs: list[Obs] = field(default_factory=list)

    @property
    def trending(self) -> bool:
        return any(o.rank is not None for o in self.obs)

    @property
    def newest(self) -> bool:
        return any(o.in_newest for o in self.obs)


@dataclass
class Data:
    polls: list[float]
    repos: dict[str, Repo]
    names: dict[str, str]  # hashed key -> real repo_id, for the local review list only


def load(folder: str, salt: bytes, until: str | None = PILOT_LAST_POLL) -> Data:
    """Snapshots polled at or before `until` (None: no bound), with names hashed."""
    bound = None if until is None else ts(until)
    h = hasher(salt)
    repos: dict[str, Repo] = {}
    names: dict[str, str] = {}
    per_poll: dict[tuple[str, float], Obs] = {}
    polls: set[float] = set()
    for path in sorted(glob.glob(os.path.join(folder, "snapshots-*.jsonl"))):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                r = json.loads(line)
                t = ts(r["polled_at"])
                if bound is not None and t > bound:
                    continue
                key = h(r["repo_type"] + "/" + r["repo_id"])
                names[key] = r["repo_id"]
                polls.add(t)
                if key not in repos:
                    repos[key] = Repo(
                        key=key,
                        author=h("author/" + (r.get("author") or "")),
                        created=ts(r["created_at"]),
                        pipeline=r.get("pipeline_tag") or "",
                        library=r.get("library_name") or "",
                    )
                o = per_poll.get((key, t))
                if o is None:
                    per_poll[(key, t)] = Obs(t, r["likes"], r["downloads"], r["trending_score"] or 0.0,
                                             r["trending_rank"], bool(r["in_newest"]))
                else:  # same repo in both lists of one poll: merge the list flags
                    o.rank = o.rank if o.rank is not None else r["trending_rank"]
                    o.in_newest = o.in_newest or bool(r["in_newest"])
    for (key, _t), o in per_poll.items():
        repos[key].obs.append(o)
    for rp in repos.values():
        rp.obs.sort(key=lambda o: o.t)
    return Data(sorted(polls), repos, names)


def poll_index(data: Data) -> dict[float, int]:
    return {t: i for i, t in enumerate(data.polls)}


def pairs(data: Data):
    """(repo, interval index i, obs at poll i, obs at poll i+1) for consecutive global polls."""
    idx = poll_index(data)
    for rp in data.repos.values():
        for a, b in zip(rp.obs, rp.obs[1:]):
            i = idx[a.t]
            if idx[b.t] == i + 1:
                yield rp, i, a, b


def download_refreshes(data: Data, share: float = 0.5) -> list[float]:
    """Interval end times where downloads changed in at least `share` of pairs (batch refreshes)."""
    moved: dict[int, list[int]] = defaultdict(lambda: [0, 0])
    for _rp, i, a, b in pairs(data):
        if a.downloads is None or b.downloads is None:
            continue  # unknown count: neither a move nor a non-move
        moved[i][1] += 1
        moved[i][0] += a.downloads != b.downloads
    return [data.polls[i + 1] for i, (m, n) in sorted(moved.items()) if n >= MIN_GROUP and m / n >= share]
