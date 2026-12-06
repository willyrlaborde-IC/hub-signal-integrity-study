"""The pilot window (E56): analysis scripts skip polls after the pilot's last poll. Synthetic data only."""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis"))
sys.path.insert(0, str(ROOT / "analysis" / "hunt"))

import common  # noqa: E402
import measures  # noqa: E402


def row(t, repo="org/m", likes=1):
    return {"repo_id": repo, "author": "org", "repo_type": "model", "hub_oid": "a" * 24,
            "polled_at": t, "created_at": "2026-12-01 10:00:00.000", "last_modified": None,
            "pipeline_tag": "", "library_name": "", "likes": likes, "downloads": 0,
            "downloads_all_time": 0, "trending_score": 1.0, "trending_rank": 1, "in_newest": False}


class PilotWindowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        # Last pilot poll, then the enrichment list poll and detail poll that share the folder.
        Path(d, "snapshots-20261206T064648Z.jsonl").write_text(json.dumps(row("2026-12-06 06:46:48")) + "\n")
        Path(d, "snapshots-20261206T155923Z.jsonl").write_text(json.dumps(row("2026-12-06 15:59:23", likes=5)) + "\n")
        Path(d, "snapshots-20261206T155925Z.jsonl").write_text(json.dumps(row("2026-12-06 15:59:25", likes=6)) + "\n")
        self.d = str(d)

    def tearDown(self):
        self.tmp.cleanup()

    def test_measures_load_stops_at_the_pilot(self):
        self.assertEqual([r["polled_at"] for r in measures.load(self.d)], ["2026-12-06 06:46:48"])
        self.assertEqual(len(measures.load(self.d, until=None)), 3)

    def test_hunt_load_stops_at_the_pilot(self):
        data = common.load(self.d, b"salt")
        self.assertEqual(data.polls, [common.ts("2026-12-06 06:46:48")])
        self.assertEqual(len(common.load(self.d, b"salt", until=None).polls), 3)

    def test_same_bound_in_python_and_sql(self):
        self.assertEqual(measures.PILOT_LAST_POLL, common.PILOT_LAST_POLL)
        sql = (ROOT / "analysis" / "measures.sql").read_text(encoding="utf-8")
        bound = re.search(r"WHERE polled_at <= toDateTime\('([^']+)', 'UTC'\);", sql)
        self.assertIsNotNone(bound)
        self.assertEqual(bound.group(1), measures.PILOT_LAST_POLL)


if __name__ == "__main__":
    unittest.main()
