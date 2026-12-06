"""Light tests for analysis/hunt (E51): hashing, loading, bursts, the curveball null. Synthetic data only."""
from __future__ import annotations

import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis" / "hunt"))

import common  # noqa: E402
import hunt  # noqa: E402


def row(repo, t, likes=0, downloads=0, rank=None, newest=False, created="2026-12-04 10:00:00.000"):
    return {"repo_id": repo, "author": repo.split("/")[0], "repo_type": "model", "hub_oid": "x",
            "polled_at": t, "created_at": created, "last_modified": created, "pipeline_tag": "",
            "library_name": "", "likes": likes, "downloads": downloads, "downloads_all_time": downloads,
            "trending_score": 0.0, "trending_rank": rank, "in_newest": newest}


class HuntTests(unittest.TestCase):
    def test_hash_is_salted_and_stable(self):
        h1, h2 = common.hasher(b"a"), common.hasher(b"b")
        self.assertEqual(h1("org/m"), h1("org/m"))
        self.assertNotEqual(h1("org/m"), h2("org/m"))
        self.assertNotIn("org", h1("org/m"))

    def test_load_hashes_names_and_merges_lists(self):
        with tempfile.TemporaryDirectory() as d:
            rows = [row("org/m", "2026-12-05 10:00:00", likes=3, rank=1),
                    row("org/m", "2026-12-05 10:00:00", likes=3, newest=True),
                    row("org/m", "2026-12-05 11:00:00", likes=9, rank=2)]
            Path(d, "snapshots-1.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
            data = common.load(d, b"salt")
            self.assertEqual(len(data.repos), 1)
            rp = next(iter(data.repos.values()))
            self.assertNotIn("org", rp.key + rp.author)
            self.assertEqual(len(rp.obs), 2)
            self.assertTrue(rp.obs[0].in_newest and rp.obs[0].rank == 1)
            self.assertEqual(data.names[rp.key], "org/m")
            self.assertEqual([(rp2.key, i) for rp2, i, _a, _b in common.pairs(data)], [(rp.key, 0)])

    def test_salt_file_created_once(self):
        with tempfile.TemporaryDirectory() as d:
            p = str(Path(d, "hunt", "salt"))
            self.assertEqual(common.load_salt(p), common.load_salt(p))

    def test_densest_window(self):
        times = [0, 100, 200, 300, 400, 5000, 5001]
        self.assertEqual(hunt.densest_window(times, 600), (0, 4))
        self.assertEqual(hunt.densest_window([7.0], 600), (0, 0))

    def test_name_similarity(self):
        self.assertGreater(hunt.name_similarity(["llm-7b-q4", "llm-7b-q8"]), 0.7)
        self.assertEqual(hunt.name_similarity(["abc", "xyz"]), 0.0)

    def test_curveball_keeps_row_and_column_sums(self):
        rng = random.Random(1)
        rows = [frozenset(rng.sample(range(12), rng.randint(0, 6))) for _ in range(20)]
        out = hunt.curveball(rows, rng, 2000)
        self.assertEqual([len(r) for r in rows], [len(r) for r in out])
        col = lambda m: [sum(c in r for r in m) for c in range(12)]  # noqa: E731
        self.assertEqual(col(rows), col(out))

    def test_co_jump_pairs(self):
        rows = [frozenset({1, 2, 3}), frozenset({1, 2, 3, 4}), frozenset({5})]
        self.assertEqual(hunt.co_jump_pairs(rows, 3), [(0, 1)])


if __name__ == "__main__":
    unittest.main()
