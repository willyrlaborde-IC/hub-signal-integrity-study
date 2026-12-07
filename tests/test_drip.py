"""analysis/hunt/drip.py (E63): a like drip added to each repo, told from a rate that scales. Synthetic data only."""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis" / "hunt"))

import drip  # noqa: E402

POLLS = ["2026-12-04 21:35", "2026-12-05 01:35", "2026-12-05 10:39", "2026-12-05 15:12", "2026-12-05 17:12",
         "2026-12-05 19:46", "2026-12-05 20:46", "2026-12-05 21:46", "2026-12-05 22:46", "2026-12-05 23:46",
         "2026-12-06 00:46", "2026-12-06 01:46", "2026-12-06 02:46", "2026-12-06 03:46"]
BASES = [1, 1, 1, 2, 2, 2, 6, 6, 6]  # likes per hour outside the plateau, three thirds
START = "2026-12-05 19:16"


def h(s: str) -> float:
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp() / 3600


def row(repo: str, t: str, likes: int, rank: int | None, newest: bool = False) -> dict:
    return {"repo_id": repo, "author": repo.split("/")[0], "repo_type": "model", "hub_oid": "x",
            "polled_at": t + ":00", "created_at": "2026-12-01 00:00:00.000", "last_modified": None,
            "pipeline_tag": "", "library_name": "", "likes": likes, "downloads": 0, "downloads_all_time": 0,
            "trending_score": 1.0, "trending_rank": rank, "in_newest": newest}


def write(d: str, extra) -> None:
    """extra(base, hours of plateau so far) -> likes added on top of the base rate. The plateau starts
    at 19:16, inside the gap before W, and stops at the end of W."""
    w0, w1 = h(START), h(drip.W[1])
    rows = []
    for i, base in enumerate(BASES):
        for t in POLLS:
            inside = min(max(h(t) - w0, 0), w1 - w0)
            rows.append(row(f"org{i}/m", t, round(100 + base * (h(t) - h(POLLS[0])) + extra(base, inside)), i + 1))
    for t in POLLS[7:]:  # enters the list during the plateau, at the bottom, and gains nothing
        rows.append(row("late/m", t, 5, 100))
    for t in POLLS[3:5]:  # newest list only
        rows.append(row("new/m", t, 0, None, newest=True))
    Path(d, "snapshots-1.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    Path(d, "salt").write_bytes(b"s" * 32)


def run(extra) -> list[dict]:
    with tempfile.TemporaryDirectory() as d:
        write(d, extra)
        out = io.StringIO()
        with redirect_stdout(out):
            assert drip.main(["drip.py", d, d]) == 0
    return [json.loads(line) for line in out.getvalue().splitlines()]


class DripTests(unittest.TestCase):
    def test_same_likes_added_to_each_repo_reads_additive(self):
        q1, q2, q3, q4, q5 = run(lambda base, inside: 4 * inside)
        self.assertEqual(q1["panel"], 9)
        self.assertEqual(q1["verdict"], "additive")
        self.assertEqual([g["excess"] for g in q1["thirds"]], [4.0, 4.0, 4.0])
        self.assertEqual(q1["b"], 6.0)
        drop = q2["drop_in_hour_ending"]
        self.assertEqual(drop["2026-12-06T02:46Z"]["next_hour_2_or_less"], 6)  # base 1 and 2 fall to 2 or less
        self.assertEqual(drop["2026-12-06T01:46Z"]["next_hour_2_or_less"], 0)
        self.assertLessEqual(abs(h(q2["start_estimate"][:-1].replace("T", " ")) - h(START)), 10 / 60)
        self.assertEqual((q3["entrants"]["pairs"], q3["entrants"]["share_3_or_more"]), (4, 0.0))
        self.assertEqual(q3["incumbents"]["share_3_or_more"], 1.0)
        self.assertEqual(q4["intervals"][0]["pairs"], 1)
        self.assertEqual(q5["ratio_plateau_over_day_before"], 3.0)
        self.assertNotIn("org0/m", json.dumps([q1, q2, q3, q4, q5]))

    def test_rate_that_scales_with_each_repo_reads_proportional(self):
        q1 = run(lambda base, inside: 3 * base * inside)[0]
        self.assertEqual(q1["verdict"], "proportional")
        self.assertEqual(q1["excess_top_over_bottom"], 6.0)


if __name__ == "__main__":
    unittest.main()
