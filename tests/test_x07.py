"""analysis/hunt/x07.py (E57): score shapes, verdicts, and reading tagged polls. Synthetic data only."""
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

import x07  # noqa: E402

URL = "https://huggingface.co/api/models?sort=trendingScore&direction=-1&limit=100&expand[]=tags"


def item(repo, score, tags=(), created="2026-12-05T12:00:00.000Z", modified="2026-12-05T13:00:00.000Z"):
    return {"id": repo, "trendingScore": score, "tags": list(tags), "createdAt": created, "lastModified": modified}


def write_poll(folder: Path, stamp: str, date: str, items, url=URL):
    raw = folder / f"raw-{stamp}"
    raw.mkdir()
    (raw / "001.body").write_text(json.dumps(items))
    (raw / "index.jsonl").write_text(json.dumps({"n": 1, "url": url, "status": 200, "headers": [["Date", date]]}) + "\n")


def snap(repo, t, score, modified="2026-12-05 13:00:00.000", created="2026-12-05 12:00:00.000", rank=1):
    return {"repo_id": repo, "polled_at": t, "trending_score": score, "trending_rank": rank,
            "last_modified": modified, "created_at": created}


class ShapeTests(unittest.TestCase):
    def test_shapes(self):
        self.assertEqual(x07.shape(0.7 * 13), "x07")     # 9.1
        self.assertEqual(x07.shape(17.5), "ambiguous")   # 0.7 * 25, also a plain half
        self.assertEqual(x07.shape(12.0), "not")
        self.assertEqual(x07.shape(12.5), "not")
        self.assertEqual(x07.shape(14.0), "ambiguous")   # 0.7 * 20
        self.assertEqual(x07.shape(10.5), "ambiguous")   # 0.7 * 15
        self.assertEqual(x07.shape(1.05), "other")       # 0.35 * 3: a combined x0.5 and x0.7 state
        self.assertEqual(x07.shape(1.3), "other")
        self.assertEqual(x07.shape(None), "none")

    def test_name_and_tag_flags(self):
        self.assertTrue(x07.named("org/Model-Uncensored-7B"))
        self.assertFalse(x07.named("org/model-7b"))
        self.assertTrue(x07.tagged(["text-generation", "Abliterated"]))
        self.assertFalse(x07.tagged(["uncensored-data-v2"]))


class TableTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_tagged_poll_groups_and_verdicts(self):
        write_poll(self.d, "1", "Sun, 06 Dec 2026 16:00:00 GMT", [
            item("a/x-uncensored", 9.1, ["uncensored"]),        # tag+name, on
            item("b/plain", 9.1, ["uncensored"]),               # tag only, on
            item("c/y-heretic", 12.0),                           # name only, one "not" value: undetermined
            item("d/z", 12.0, created="2026-11-01T00:00:00Z"),   # old: not counted
        ])
        write_poll(self.d, "2", "Sun, 06 Dec 2026 16:00:00 GMT", [item("e/q", 9.1)],
                   url=URL.replace("&expand[]=tags", ""))      # no tags in this response: ignored
        obs, _ = x07.tagged_polls(str(self.d))
        t = x07.table(obs)
        self.assertEqual(t["groups"], {"tag+name": {"on": 1}, "tag only": {"on": 1},
                                       "name only": {"undetermined": 1}, "neither": {}})
        self.assertEqual(t["repos"], 3)

    def test_carry_back_needs_the_same_last_modified(self):
        write_poll(self.d, "9", "Sun, 06 Dec 2026 16:00:00 GMT", [item("c/y-heretic", 12.0), item("f/w", 12.0)])
        rows = [snap("c/y-heretic", f"2026-12-06 0{h}:00:00", s) for h, s in ((1, 9.1), (2, 12.0))]
        rows += [snap("f/w", f"2026-12-06 0{h}:00:00", 9.1, modified="2026-12-06 00:30:00.000") for h in (1, 2)]
        (self.d / "snapshots-1.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        obs, known = x07.tagged_polls(str(self.d))
        more = x07.carried(str(self.d), known, min(o.t for o in obs))
        self.assertEqual(sorted({o.repo for o in more}), ["c/y-heretic"])  # f/w changed since: not carried
        self.assertEqual(x07.table(obs + more)["groups"]["name only"], {"on": 1})

    def test_since_drops_earlier_tagged_polls(self):
        write_poll(self.d, "1", "Sun, 06 Dec 2026 16:00:00 GMT", [item("a/x-uncensored", 9.1, ["uncensored"])])
        write_poll(self.d, "2", "Mon, 07 Dec 2026 03:00:00 GMT",
                   [item("a/x-uncensored", 12.0, ["uncensored"], created="2026-12-06T12:00:00Z")])
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(x07.main(["x07.py", str(self.d), "--since=2026-12-07T03:00Z"]), 0)
        report = json.loads(out.getvalue())["tags_in_poll"]
        self.assertEqual((report["values"], report["groups"]["tag+name"]), (1, {"undetermined": 1}))


if __name__ == "__main__":
    unittest.main()
