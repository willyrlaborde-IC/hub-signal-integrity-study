"""Light tests for analysis/hunt (E51): hashing, loading, bursts, the curveball null. Synthetic data only."""
from __future__ import annotations

import contextlib
import csv
import io
import json
import os
import stat
import random
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis" / "hunt"))

import common  # noqa: E402
import hunt  # noqa: E402
import window  # noqa: E402  (analysis/, put on the path by common)

ALL = window.WINDOWS["all"]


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
            data = common.load(d, b"salt", ALL)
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


def write_polls(folder, npolls=3, flagged_downloads=0):
    """12 trending repos; downloads move for all but one at the second poll (a batch refresh).
    synthetic-org/widget-flag keeps 60 likes and few downloads, so H1 flags it."""
    folder.mkdir(parents=True, exist_ok=True)
    for h in range(npolls):
        rows = [row(f"synthetic-org/widget-{n:02d}", f"2026-12-05 {h:02d}:00:00", likes=5, downloads=100 if h == 0 else 200,
                    rank=n + 1, created="2026-11-01 00:00:00.000") for n in range(11)]
        rows.append(row("synthetic-org/widget-flag", f"2026-12-05 {h:02d}:00:00", likes=60, downloads=flagged_downloads,
                        rank=12, created="2026-11-01 00:00:00.000"))
        (folder / f"snapshots-{h}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))


def run_hunt(polls, out, window="all"):
    """window=None runs with the default window, as `hunt.py data/polls data/hunt` does."""
    stdout, stderr = io.StringIO(), io.StringIO()
    extra = [] if window is None else ["--window", window]
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = hunt.main(["hunt.py", str(polls), str(out)] + extra)
    return code, stdout.getvalue(), stderr.getvalue()


def review_rows(out):
    with open(out / "review-list.csv", newline="", encoding="utf-8") as fh:
        return list(csv.reader(fh))[1:]


class HuntMainTests(unittest.TestCase):
    """End to end on synthetic snapshots (AUDIT findings 5, 6, 8, 12; the study window)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.polls, self.out = self.root / "polls", self.root / "hunt"
        write_polls(self.polls)

    def tearDown(self):
        self._tmp.cleanup()

    def test_flags_and_keeps_repo_ids_off_stdout(self):
        code, stdout, _ = run_hunt(self.polls, self.out)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stdout)["flags_by_hypothesis"].get("H1"), 1)
        self.assertNotIn("synthetic-org", stdout)
        self.assertNotIn("synthetic-org", (self.out / "flags.csv").read_text())

    def test_review_list_is_private(self):
        run_hunt(self.polls, self.out)
        mode = stat.S_IMODE(os.stat(self.out / "review-list.csv").st_mode)
        self.assertEqual(mode, 0o600)

    def test_rerun_keeps_verdicts_and_notes(self):
        run_hunt(self.polls, self.out)
        rows = review_rows(self.out)
        rows[0][5], rows[0][6] = "no", "checked by hand"
        with open(self.out / "review-list.csv", "w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows([hunt.REVIEW_HEADER] + rows)
        code, _, _ = run_hunt(self.polls, self.out)
        self.assertEqual(code, 0)
        self.assertEqual(review_rows(self.out)[0][5:], ["no", "checked by hand"])

    def test_rerun_refuses_to_drop_a_reviewed_row(self):
        run_hunt(self.polls, self.out)
        rows = review_rows(self.out)
        rows[0][5] = "unsure"
        with open(self.out / "review-list.csv", "w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows([hunt.REVIEW_HEADER] + rows)
        write_polls(self.polls, flagged_downloads=500)  # no longer flagged by H1
        before = (self.out / "review-list.csv").read_bytes()
        code, _, stderr = run_hunt(self.polls, self.out)
        self.assertEqual(code, 1)
        self.assertIn("no longer flagged", stderr)
        self.assertEqual((self.out / "review-list.csv").read_bytes(), before)

    def test_null_downloads_are_unknown_not_zero(self):
        write_polls(self.polls, flagged_downloads=None)
        code, stdout, _ = run_hunt(self.polls, self.out)
        self.assertEqual(code, 0)
        self.assertNotIn("H1", json.loads(stdout)["flags_by_hypothesis"])

    def test_too_few_snapshots_is_a_clear_refusal(self):
        for p in self.polls.glob("snapshots-*"):
            p.unlink()
        write_polls(self.polls, npolls=1)
        code, _, stderr = run_hunt(self.polls, self.out)
        self.assertEqual(code, 2)
        self.assertIn("at least 2 snapshots", stderr)

    def test_two_snapshots_run(self):
        for p in self.polls.glob("snapshots-*"):
            p.unlink()
        write_polls(self.polls, npolls=2)
        self.assertEqual(run_hunt(self.polls, self.out)[0], 0)

    def add_later_calls(self):
        """What a later enrichment run did to data/polls: a list poll 9 h after the pilot, in which the H1 flag
        has gained downloads, then a detail file (rows in no list), in the same folder."""
        later = [row(f"synthetic-org/widget-{n:02d}", "2026-12-06 15:59:23", likes=5, downloads=300,
                     rank=n + 1, created="2026-11-01 00:00:00.000") for n in range(11)]
        later.append(row("synthetic-org/widget-flag", "2026-12-06 15:59:23", likes=60, downloads=500,
                         rank=12, created="2026-11-01 00:00:00.000"))
        (self.polls / "snapshots-20261206T155923Z.jsonl").write_text("".join(json.dumps(r) + "\n" for r in later))
        detail = [row("synthetic-org/widget-flag", "2026-12-06 15:59:25", likes=60, downloads=500)]
        (self.polls / "snapshots-20261206T155925Z.jsonl").write_text(json.dumps(detail[0]) + "\n")

    def test_default_window_ignores_later_calls_in_the_folder(self):
        # The synthetic polls fall inside the pilot window; the later files do not.
        code, stdout, _ = run_hunt(self.polls, self.out, window=None)
        self.assertEqual(code, 0)
        rows = review_rows(self.out)
        rows[0][5] = "no"
        with open(self.out / "review-list.csv", "w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows([hunt.REVIEW_HEADER] + rows)
        self.add_later_calls()
        code, stdout2, stderr = run_hunt(self.polls, self.out, window=None)
        self.assertEqual(code, 0, stderr)
        self.assertIn("skipped 2 snapshot file(s)", stderr)
        res = json.loads(stdout2)
        self.assertEqual(res["data"]["polls"], 3)
        self.assertEqual(res["flags_by_hypothesis"], json.loads(stdout)["flags_by_hypothesis"])
        self.assertEqual(review_rows(self.out)[0][5], "no")

    def test_a_detail_file_in_the_window_is_refused(self):
        self.add_later_calls()
        with self.assertRaises(SystemExit) as cm:
            run_hunt(self.polls, self.out, window="all")
        self.assertIn("detail file", str(cm.exception.code))
        self.assertFalse((self.out / "review-list.csv").exists())

    def test_explicit_window_bounds(self):
        self.add_later_calls()
        code, stdout, _ = run_hunt(self.polls, self.out, window="2026-12-05T00:00Z..2026-12-05T01:00Z")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stdout)["data"]["polls"], 2)
        code, _, stderr = run_hunt(self.polls, self.out, window="last-week")
        self.assertEqual(code, 2)
        self.assertIn("unknown window", stderr)

    def test_h3_does_not_depend_on_the_salt(self):
        # Random like jumps, so the null distribution depends on the row order.
        rng = random.Random(7)
        polls = self.root / "jumps"
        polls.mkdir()
        likes = {n: 0 for n in range(14)}
        for h in range(8):
            rows = []
            for n in range(14):
                likes[n] += rng.choice((0, 0, 1, 12))
                rows.append(row(f"synthetic-org/jumper-{n:02d}", f"2026-12-05 {h:02d}:00:00", likes=likes[n], rank=n + 1))
            (polls / f"snapshots-{h}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))

        def h3_out(salt):
            out = hunt.h3(common.load(str(polls), salt, ALL), m=2, draws=30)[0]
            return json.dumps(out, sort_keys=True)
        outs = {h3_out(s) for s in (b"a", b"b", b"c", b"d", b"e", b"f")}
        self.assertEqual(len(outs), 1)


if __name__ == "__main__":
    unittest.main()
