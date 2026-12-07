"""analysis/hunt/lockstep.py (E58): near-equal like increments across repos. Synthetic data only."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis" / "hunt"))

import common  # noqa: E402
import lockstep  # noqa: E402


def row(repo, t, likes, rank=1):
    return {"repo_id": repo, "author": repo.split("/")[0], "repo_type": "model", "hub_oid": "x",
            "polled_at": t, "created_at": "2026-12-01 00:00:00.000", "last_modified": None,
            "pipeline_tag": "", "library_name": "", "likes": likes, "downloads": 0, "downloads_all_time": 0,
            "trending_score": 1.0, "trending_rank": rank, "in_newest": False}


class GroupTests(unittest.TestCase):
    def test_three_authors_near_equal(self):
        g = lockstep.groups_in([(151, "r1", "a"), (153, "r2", "b"), (152, "r3", "c"), (60, "r4", "d")], 7)
        self.assertEqual(len(g), 1)
        self.assertEqual((g[0].interval, len(g[0].repos), g[0].authors, g[0].lo, g[0].hi), (7, 3, 3, 151, 153))

    def test_same_author_does_not_count(self):
        self.assertEqual(lockstep.groups_in([(151, "r1", "a"), (152, "r2", "a"), (153, "r3", "b")], 0), [])

    def test_floor_and_tolerance(self):
        self.assertEqual(lockstep.groups_in([(40, "r1", "a"), (40, "r2", "b"), (40, "r3", "c")], 0), [])
        self.assertEqual(lockstep.groups_in([(100, "r1", "a"), (130, "r2", "b"), (160, "r3", "c")], 0), [])

    def test_chain_cannot_drift(self):
        # each neighbour is within 3%, but the ends are 6% apart: not one group
        self.assertEqual(lockstep.groups_in([(100, "r1", "a"), (103, "r2", "b"), (106, "r3", "c")], 0), [])


class DetectTests(unittest.TestCase):
    def test_detect_reads_trending_pairs_and_skips_long_gaps(self):
        polls = ["2026-12-06 03:46:00", "2026-12-06 04:46:00", "2026-12-06 14:46:00", "2026-12-06 15:46:00"]
        likes = {"a/m": [0, 150, 150, 300], "b/m": [0, 151, 151, 302], "c/m": [10, 162, 162, 313]}
        rows = [row(r, t, ls[i]) for r, ls in likes.items() for i, t in enumerate(polls)]
        rows.append(row("d/m", polls[0], 0, rank=None))
        rows.append(row("d/m", polls[1], 151, rank=None))   # newest list only: not a trending pair
        with tempfile.TemporaryDirectory() as d:
            Path(d, "snapshots-1.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
            data = common.load(d, b"salt", until=None)
            found = lockstep.detect(data)
            later = lockstep.detect(lockstep.since(data, common.ts("2026-12-06 14:46:00")))
        # interval 0 (1 h) and interval 2 (1 h) are found; interval 1 (10 h, no change) is skipped
        self.assertEqual([(g.interval, len(g.repos)) for g in found], [(0, 3), (2, 3)])
        self.assertEqual([(g.interval, len(g.repos)) for g in later], [(0, 3)])  # only the last hour


if __name__ == "__main__":
    unittest.main()
