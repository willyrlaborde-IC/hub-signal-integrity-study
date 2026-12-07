"""Download batch bounds (refreshes.py). Synthetic data only."""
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

import refreshes  # noqa: E402

TIMES = ["2026-12-05 00:00:00", "2026-12-05 02:00:00", "2026-12-05 13:00:00", "2026-12-06 06:46:48",
         "2026-12-06 15:59:23"]
# Downloads per poll for each of 10 repos: a batch in intervals 1 and 3 (the last is after the pilot).
DOWNLOADS = [0, 5, 5, 5, 9]


def row(t, i, downloads):
    return {"repo_id": f"org/m{i}", "author": f"a{i}", "repo_type": "model", "hub_oid": "a" * 24,
            "polled_at": t, "created_at": "2026-12-01 10:00:00.000", "last_modified": None,
            "pipeline_tag": "", "library_name": "", "likes": 1, "downloads": downloads,
            "downloads_all_time": downloads, "trending_score": 1.0, "trending_rank": i + 1, "in_newest": False}


class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.polls = Path(self.tmp.name, "polls")
        self.polls.mkdir()
        for k, t in enumerate(TIMES):
            lines = [json.dumps(row(t, i, DOWNLOADS[k] + (i + 1 if k == 2 and i < 3 else 0))) for i in range(10)]
            Path(self.polls, f"snapshots-{k}.jsonl").write_text("\n".join(lines) + "\n")

    def tearDown(self):
        self.tmp.cleanup()

    def run_main(self, *flags):
        out = io.StringIO()
        with redirect_stdout(out):
            refreshes.main(["refreshes.py", str(self.polls), str(Path(self.tmp.name, "hunt")), *flags])
        return out.getvalue()

    def test_pilot_window_sees_one_batch(self):
        out = self.run_main()
        self.assertIn("4 polls, 3 intervals", out)
        self.assertIn("changed 3/10 (30%)", out)  # below half: not a batch
        self.assertIn("batch 1: between 2026-12-05T00:00Z and 2026-12-05T02:00Z", out)
        self.assertNotIn("batch 2", out)

    def test_all_adds_the_later_batch_and_the_gap(self):
        out = self.run_main("--all")
        self.assertIn("batch 2: between 2026-12-06T06:46Z and 2026-12-06T15:59Z", out)
        self.assertIn("gap: 28.8 h to 40.0 h", out)

    def test_output_has_no_repo_id(self):
        self.assertNotIn("org/", self.run_main("--all"))


if __name__ == "__main__":
    unittest.main()
