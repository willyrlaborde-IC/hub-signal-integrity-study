"""analysis/hunt/intervals.py (E62): like increments per interval, by trending rank. Synthetic data only."""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis" / "hunt"))

import intervals  # noqa: E402


def row(repo, t, likes, rank):
    return {"repo_id": repo, "author": repo.split("/")[0], "repo_type": "model", "hub_oid": "x",
            "polled_at": t, "created_at": "2026-12-01 00:00:00.000", "last_modified": None,
            "pipeline_tag": "", "library_name": "", "likes": likes, "downloads": 0, "downloads_all_time": 0,
            "trending_score": 1.0, "trending_rank": rank, "in_newest": False}


POLLS = ["2026-12-07 04:40:00", "2026-12-07 04:50:00", "2026-12-07 05:00:00"]


def write(d: str, likes: dict[str, list[int]], ranks: dict[str, int]) -> None:
    rows = [row(r, t, ls[i], rank=ranks[r]) for r, ls in likes.items() for i, t in enumerate(POLLS)]
    Path(d, "snapshots-1.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    Path(d, "salt").write_bytes(b"s" * 32)


class IntervalTests(unittest.TestCase):
    def run_main(self, d: str, *flags: str) -> list[dict]:
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(intervals.main(["intervals.py", d, d, "--all", *flags]), 0)
        return [json.loads(line) for line in out.getvalue().splitlines()]

    def test_top_ranks_jump_together(self):
        likes = {"a/m": [100, 130, 131], "b/m": [5, 30, 30], "c/m": [900, 922, 923], "d/m": [50, 51, 51]}
        ranks = {"a/m": 1, "b/m": 2, "c/m": 3, "d/m": 4}
        with tempfile.TemporaryDirectory() as d:
            write(d, likes, ranks)
            rows = self.run_main(d)
        first, second, summary = rows
        self.assertEqual((first["jumped"], first["jumped_authors"], first["jumped_increments"]), (3, 3, [22, 30]))
        self.assertTrue(first["jumped_are_top_ranks"])
        self.assertEqual((first["likes_sum"], first["pairs"]), (78, 4))
        self.assertEqual(second["jumped"], 0)
        self.assertFalse(second["jumped_are_top_ranks"])
        self.assertEqual(summary["with_jumps"], 1)
        self.assertNotIn("a/m", json.dumps(rows))

    def test_gap_in_ranks_and_big_flag(self):
        likes = {"a/m": [0, 25, 25], "b/m": [0, 1, 1], "c/m": [0, 25, 25]}
        ranks = {"a/m": 1, "b/m": 2, "c/m": 3}
        with tempfile.TemporaryDirectory() as d:
            write(d, likes, ranks)
            self.assertFalse(self.run_main(d)[0]["jumped_are_top_ranks"])
            self.assertEqual(self.run_main(d, "--big=30")[0]["jumped"], 0)


if __name__ == "__main__":
    unittest.main()
