"""analysis/measures.py reads the study window, not the whole folder. Synthetic data only."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis"))

import measures  # noqa: E402
import window  # noqa: E402


def row(t, oid, likes, rank=None, newest=False):
    return {"repo_id": f"synthetic-org/m-{oid}", "author": "synthetic-org", "repo_type": "model", "hub_oid": oid,
            "polled_at": t, "created_at": "2026-12-01 00:00:00.000", "last_modified": None, "pipeline_tag": "",
            "library_name": "", "likes": likes, "downloads": 1, "downloads_all_time": 1, "trending_score": 1.0,
            "trending_rank": rank, "in_newest": newest}


class MeasuresWindowTests(unittest.TestCase):
    def write(self, d, name, rows):
        Path(d, name).write_text("".join(json.dumps(r) + "\n" for r in rows))

    def test_pilot_window_skips_a_later_poll(self):
        with tempfile.TemporaryDirectory() as d:
            for i, t in enumerate(("2026-12-05 10:00:00", "2026-12-05 12:00:00", "2026-12-06 15:59:23")):
                self.write(d, f"snapshots-{i}.jsonl", [row(t, f"{n:024d}", n, rank=n + 1) for n in range(12)])
            got = measures.load(d, window.WINDOWS["pilot"])
            self.assertEqual(sorted({r["polled_at"] for r in got}), ["2026-12-05 10:00:00", "2026-12-05 12:00:00"])
            self.assertEqual(len(measures.load(d, window.WINDOWS["all"])), 36)

    def test_detail_file_in_window_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            self.write(d, "snapshots-0.jsonl", [row("2026-12-05 10:00:00", "a" * 24, 1, rank=1)])
            self.write(d, "snapshots-1.jsonl", [row("2026-12-05 10:00:02", "a" * 24, 1)])
            with self.assertRaises(SystemExit):
                measures.load(d, window.WINDOWS["pilot"])

    def test_parse(self):
        self.assertIs(window.parse("pilot"), window.WINDOWS["pilot"])
        w = window.parse("2026-12-05T00:00Z..")
        self.assertTrue(w.contains(window._t("2026-12-09 00:00:00")))
        self.assertFalse(w.contains(window._t("2026-12-04 23:59:59")))
        with self.assertRaises(ValueError):
            window.parse("yesterday")


if __name__ == "__main__":
    unittest.main()
