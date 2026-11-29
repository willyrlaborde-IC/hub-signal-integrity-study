"""Study SQL on adversarial synthetic rows, run with clickhouse local.

Each test starts from an empty data directory, applies sql/schema.sql, inserts
its own rows and reads a view or a query file. Set CLICKHOUSE_BIN to the
clickhouse binary. Without it the tests skip, unless HUB_SQL_REQUIRED=1.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = (ROOT / "sql" / "schema.sql").read_text(encoding="utf-8")
QUERIES = ROOT / "sql" / "queries"
CLICKHOUSE = os.environ.get("CLICKHOUSE_BIN") or shutil.which("clickhouse")
REQUIRED = os.environ.get("HUB_SQL_REQUIRED") == "1"

OID_A = "a" * 24
OID_B = "b" * 24
CREATED = "2026-11-01 00:00:00.000"


def snap(
    repo: str,
    polled_at: str,
    likes: int,
    *,
    oid: str | None = None,
    downloads: int | None = 100,
    downloads_all_time: int | None = 500,
    created_at: str = CREATED,
    pipeline_tag: str = "text-generation",
    library_name: str = "example-lib",
    trending: float | None = 1.0,
) -> str:
    def opt(value: float | None) -> str:
        return "NULL" if value is None else str(value)

    if oid is None:
        oid = hashlib.sha256(repo.encode()).hexdigest()[:24]

    return (
        f"('model', 'synthetic-org/{repo}', '{oid}', '{polled_at}', 'author-x', "
        f"'{pipeline_tag}', '{library_name}', {likes}, {opt(downloads)}, {opt(downloads_all_time)}, "
        f"{opt(trending)}, '{created_at}', NULL, NULL, false)"
    )


def insert(*rows: str) -> str:
    return "INSERT INTO hub.snapshots VALUES\n" + ",\n".join(rows) + ";\n"


def peers(count: int, polls: list[tuple[str, int]], prefix: str = "peer", **kwargs: object) -> list[str]:
    """Synthetic repos <prefix>-0001.. whose likes are each poll's base plus the repo index."""
    rows = []
    for index in range(1, count + 1):
        for polled_at, base in polls:
            rows.append(snap(f"{prefix}-{index:04d}", polled_at, base + index, **kwargs))
    return rows


@unittest.skipUnless(CLICKHOUSE or REQUIRED, "set CLICKHOUSE_BIN to run the SQL tests")
class SqlTests(unittest.TestCase):
    def run_sql(self, body: str) -> list[dict[str, object]]:
        if CLICKHOUSE is None:
            self.fail("HUB_SQL_REQUIRED=1 but no clickhouse binary was found")
        with tempfile.TemporaryDirectory() as data:
            proc = subprocess.run(
                [
                    CLICKHOUSE,
                    "local",
                    "--path",
                    data,
                    "--multiquery",
                    "--output-format",
                    "JSONEachRow",
                    "--output_format_json_quote_64bit_integers=0",
                ],
                input=SCHEMA + "\n" + body,
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]

    def query(self, name: str) -> str:
        return (QUERIES / name).read_text(encoding="utf-8")

    def deltas(self, *rows: str) -> list[dict[str, object]]:
        return self.run_sql(
            insert(*rows)
            + "SELECT repo_id, hub_oid, toString(polled_at) AS t, d_likes, d_downloads_all_time, dt_s "
            "FROM hub.deltas ORDER BY repo_id, polled_at, hub_oid;\n"
        )

    def test_first_poll_has_null_deltas(self) -> None:
        out = self.deltas(snap("one", "2026-11-20 06:00:00", 5))
        self.assertEqual(len(out), 1)
        self.assertIsNone(out[0]["d_likes"], "first poll gives NULL, not a delta from 0")
        self.assertIsNone(out[0]["d_downloads_all_time"])
        self.assertIsNone(out[0]["dt_s"])

    def test_counters_going_backwards_stay_signed(self) -> None:
        out = self.deltas(
            snap("drop", "2026-11-20 00:00:00", 10, downloads_all_time=500),
            snap("drop", "2026-11-20 06:00:00", 7, downloads_all_time=480),
        )
        self.assertEqual(out[1]["d_likes"], -3, "a like drop is negative, not a UInt32 wrap")
        self.assertEqual(out[1]["d_downloads_all_time"], -20, "a downloadsAllTime drop is negative, not a UInt64 wrap")
        filtered = self.run_sql(
            insert(
                snap("drop", "2026-11-20 00:00:00", 10, downloads_all_time=500),
                snap("drop", "2026-11-20 06:00:00", 7, downloads_all_time=480),
            )
            + "SELECT count() AS faults FROM hub.deltas WHERE d_downloads_all_time < 0;\n"
        )
        self.assertEqual(filtered, [{"faults": 1}], "a negative delta can be filtered with < 0")

    def test_missing_poll_spans_the_gap(self) -> None:
        out = self.deltas(
            snap("gap", "2026-11-20 00:00:00", 10),
            snap("gap", "2026-11-20 06:00:00", 16),
            snap("gap", "2026-11-20 18:00:00", 28),
        )
        self.assertEqual([row["dt_s"] for row in out], [None, 21600, 43200])
        self.assertEqual([row["d_likes"] for row in out], [None, 6, 12])

    def test_null_counter_breaks_only_its_neighbours(self) -> None:
        out = self.deltas(
            snap("nulls", "2026-11-20 00:00:00", 1, downloads_all_time=500),
            snap("nulls", "2026-11-20 06:00:00", 2, downloads_all_time=None),
            snap("nulls", "2026-11-20 12:00:00", 3, downloads_all_time=530),
            snap("nulls", "2026-11-20 18:00:00", 4, downloads_all_time=540),
        )
        self.assertEqual([row["d_downloads_all_time"] for row in out], [None, None, None, 10])
        self.assertEqual([row["d_likes"] for row in out], [None, 1, 1, 1], "a NULL download count does not touch likes")

    def test_recreated_repo_starts_a_new_series(self) -> None:
        out = self.deltas(
            snap("reborn", "2026-11-20 00:00:00", 50, oid=OID_A, downloads_all_time=900),
            snap("reborn", "2026-11-20 06:00:00", 0, oid=OID_B, downloads_all_time=0),
            snap("reborn", "2026-11-20 12:00:00", 2, oid=OID_B, downloads_all_time=4),
        )
        by_oid = {(row["hub_oid"], row["t"]): row for row in out}
        reborn = by_oid[(OID_B, "2026-11-20 06:00:00")]
        self.assertIsNone(reborn["d_likes"], "a new _id under the same name is not a drop of 50 likes")
        self.assertIsNone(reborn["d_downloads_all_time"])
        self.assertEqual(by_oid[(OID_B, "2026-11-20 12:00:00")]["d_likes"], 2)

    def test_rename_with_the_same_oid_continues_the_series(self) -> None:
        out = self.deltas(
            snap("old-name", "2026-11-20 00:00:00", 10, oid=OID_A, downloads_all_time=500),
            snap("new-name", "2026-11-20 06:00:00", 15, oid=OID_A, downloads_all_time=520),
        )
        renamed = {row["repo_id"]: row for row in out}["synthetic-org/new-name"]
        self.assertEqual(renamed["d_likes"], 5, "a stable _id carries the series across a rename")
        self.assertEqual(renamed["d_downloads_all_time"], 20)
        self.assertEqual(renamed["dt_s"], 21600)

    def test_missing_trending_score_stays_null(self) -> None:
        out = self.run_sql(
            insert(
                snap("scored", "2026-11-20 00:00:00", 1, trending=None),
                snap("scored", "2026-11-20 06:00:00", 2, trending=4.5),
                snap("unscored", "2026-11-20 06:00:00", 2, trending=None),
            )
            + "SELECT repo_id, countIf(trending_score IS NULL) AS nulls, max(trending_score) AS top "
            "FROM hub.snapshots GROUP BY repo_id ORDER BY repo_id;\n"
            "SELECT repo_id, max(trending_max) AS daily_top FROM hub.daily GROUP BY repo_id ORDER BY repo_id;\n"
        )
        self.assertEqual(
            out,
            [
                {"repo_id": "synthetic-org/scored", "nulls": 1, "top": 4.5},
                {"repo_id": "synthetic-org/unscored", "nulls": 1, "top": None},
                {"repo_id": "synthetic-org/scored", "daily_top": 4.5},
                {"repo_id": "synthetic-org/unscored", "daily_top": None},
            ],
            "a missing score is NULL, not a trending score of 0",
        )

    def test_retried_insert_is_deduplicated(self) -> None:
        block = insert(
            snap("retry", "2026-11-20 00:00:00", 10),
            snap("retry", "2026-11-20 06:00:00", 12),
        )
        out = self.run_sql(
            block
            + block
            + "SELECT (SELECT count() FROM hub.snapshots) AS rows, "
            "(SELECT countMerge(polls) FROM hub.daily) AS polls;\n"
        )
        self.assertEqual(out, [{"rows": 2, "polls": 2}], "the same block inserted twice lands once, in both tables")

    def test_new_poll_with_same_rows_but_new_time_is_kept(self) -> None:
        out = self.run_sql(
            insert(snap("steady", "2026-11-20 00:00:00", 10))
            + insert(snap("steady", "2026-11-20 06:00:00", 10))
            + "SELECT count() AS rows FROM hub.snapshots;\n"
        )
        self.assertEqual(out, [{"rows": 2}], "dedup keys on the whole block, so a new poll is not dropped")

    def test_daily_rollup_is_first_to_last_poll_of_the_day(self) -> None:
        out = self.run_sql(
            insert(
                snap("roll", "2026-11-19 18:00:00", 4),
                snap("roll", "2026-11-20 00:00:00", 10),
                snap("roll", "2026-11-20 12:00:00", 15),
                snap("roll", "2026-11-20 18:00:00", 13),
            )
            + "SELECT toString(day) AS day, countMerge(polls) AS polls, "
            "argMaxMerge(likes_last) - argMinMerge(likes_first) AS d "
            "FROM hub.daily GROUP BY day ORDER BY day;\n"
        )
        self.assertEqual(
            out,
            [
                {"day": "2026-11-19", "polls": 1, "d": 0},
                {"day": "2026-11-20", "polls": 3, "d": 3},
            ],
            "the rollup omits the 6 likes between the 19th's last poll and the 20th's first",
        )

    def test_12a_counts_a_repo_once_when_it_crosses_an_age_bucket(self) -> None:
        rows = peers(
            12,
            [("2026-11-19 18:00:00", 0), ("2026-11-20 00:00:00", 6), ("2026-11-20 12:00:00", 12)],
            created_at="2026-11-18 06:00:00.000",
        )
        out = self.run_sql(insert(*rows) + self.query("12a_growth_anomalies.sql"))
        repos = [row["repo_id"] for row in out]
        self.assertEqual(len(repos), len(set(repos)), "one row per repo and day")
        self.assertEqual(len(repos), 12)
        self.assertTrue(all(row["n"] == 12 for row in out), "every peer lands in one age bucket")
        for row in out:
            self.assertAlmostEqual(row["likes_per_h"], 12 / 18, msg="12 likes over the day's 18 hours of deltas")

    def test_12a_rate_is_likes_over_hours_across_a_missing_poll(self) -> None:
        rows = peers(11, [("2026-11-20 00:00:00", 0), ("2026-11-20 06:00:00", 6)])
        rows += [
            snap("gappy", "2026-11-20 00:00:00", 0),
            snap("gappy", "2026-11-20 18:00:00", 36),
        ]
        out = self.run_sql(insert(*rows) + self.query("12a_growth_anomalies.sql"))
        rate = {row["repo_id"]: row["likes_per_h"] for row in out}
        self.assertEqual(rate["synthetic-org/gappy"], 2.0, "36 likes over 18 hours")
        self.assertEqual(rate["synthetic-org/peer-0001"], 1.0)

    def test_12a_ignores_duplicate_rows(self) -> None:
        base = peers(12, [("2026-11-20 00:00:00", 0), ("2026-11-20 06:00:00", 6)])
        once = self.run_sql(insert(*base) + self.query("12a_growth_anomalies.sql"))
        twice = self.run_sql(
            insert(*base)
            + "INSERT INTO hub.snapshots SETTINGS insert_deduplicate = 0 "
            "SELECT * FROM hub.snapshots WHERE polled_at = '2026-11-20 06:00:00';\n"
            + self.query("12a_growth_anomalies.sql")
        )
        def key(row: dict[str, object]) -> str:
            return str(row["repo_id"])

        self.assertEqual(sorted(once, key=key), sorted(twice, key=key), "a duplicate poll has dt_s = 0 and adds nothing")

    def test_12a_keeps_like_drops_as_negative_rates(self) -> None:
        rows = peers(11, [("2026-11-20 00:00:00", 0), ("2026-11-20 06:00:00", 6)])
        rows += [
            snap("purged", "2026-11-20 00:00:00", 60),
            snap("purged", "2026-11-20 06:00:00", 0),
        ]
        out = self.run_sql(insert(*rows) + self.query("12a_growth_anomalies.sql"))
        rate = {row["repo_id"]: row["likes_per_h"] for row in out}
        self.assertEqual(rate["synthetic-org/purged"], -10.0)

    def test_12a_ranks_a_burst_first_among_flat_peers(self) -> None:
        rows = [
            snap(f"flat-{index:04d}", polled_at, 10)
            for index in range(1, 12)
            for polled_at in ("2026-11-20 00:00:00", "2026-11-20 06:00:00")
        ]
        rows += [
            snap("burst", "2026-11-20 00:00:00", 10),
            snap("burst", "2026-11-20 06:00:00", 310),
        ]
        out = self.run_sql(insert(*rows) + self.query("12a_growth_anomalies.sql"))
        self.assertEqual(len(out), 12)
        self.assertEqual(out[0]["mad"], 0, "eleven of twelve peers share one rate, so MAD is 0")
        self.assertEqual(out[0]["repo_id"], "synthetic-org/burst", "50 likes/h among flat peers ranks first")
        self.assertIsNotNone(out[0]["robust_z"], "MAD 0 falls back to the mean absolute deviation")
        self.assertGreater(out[0]["robust_z"], 3)
        self.assertTrue(all(row["robust_z"] == 0 for row in out[1:]), "a peer at the median scores 0")

    def test_12a_scores_nothing_when_every_peer_is_equal(self) -> None:
        rows = peers(12, [("2026-11-20 00:00:00", 10), ("2026-11-20 06:00:00", 10)])
        out = self.run_sql(insert(*rows) + self.query("12a_growth_anomalies.sql"))
        self.assertEqual(len(out), 12)
        self.assertTrue(all(row["robust_z"] is None for row in out), "no spread, no outlier")

    def test_12c_is_measured_from_the_newest_poll_not_the_wall_clock(self) -> None:
        rows = [
            snap("retired-widget-v1", "2020-03-01 00:00:00", 3, created_at="2020-01-01 00:00:00.000"),
            snap("retired-widget-v2", "2020-03-05 00:00:00", 0, created_at="2020-03-03 00:00:00.000"),
            snap("unrelated-thing", "2020-03-05 00:00:00", 0, created_at="2020-02-01 00:00:00.000"),
        ]
        out = self.run_sql(insert(*rows) + self.query("12c_reappearance.sql"))
        self.assertEqual(
            [(row["gone_repo"], row["new_repo"]) for row in out],
            [("synthetic-org/retired-widget-v1", "synthetic-org/retired-widget-v2")],
            "gone and fresh are relative to the last poll in the table",
        )

    def test_12b_counts_repos_not_polls(self) -> None:
        polls = [
            ("2026-11-20 00:00:00", 0),
            ("2026-11-20 06:00:00", 1),
            ("2026-11-20 12:00:00", 2),
            ("2026-11-20 18:00:00", 3),
        ]
        small = peers(3, polls, prefix="small", pipeline_tag="small-group")
        big = peers(10, polls, prefix="big", pipeline_tag="big-group")
        out = self.run_sql(insert(*small, *big) + self.query("12b_peer_baselines.sql"))
        self.assertEqual(
            [(row["pipeline_tag"], row["repos"]) for row in out],
            [("big-group", 10)],
            "three repos polled four times are 3 repos, below the minimum of 10",
        )

    def test_12b_uses_the_last_poll_and_skips_null_downloads(self) -> None:
        rows = [
            snap(f"peer-{index:04d}", "2026-11-20 00:00:00", 1, downloads=10, created_at="2026-11-19 00:00:00.000")
            for index in range(1, 11)
        ]
        rows += [
            snap(f"peer-{index:04d}", "2026-11-20 12:00:00", 36, downloads=None, created_at="2026-11-19 00:00:00.000")
            for index in range(1, 11)
        ]
        out = self.run_sql(insert(*rows) + self.query("12b_peer_baselines.sql"))
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["likes_per_h_since_creation"], [1.0, 1.0, 1.0], "36 likes at age 36 hours")
        self.assertEqual(
            out[0]["likes_per_download_30d"],
            [None, None, None],
            "the last poll has NULL downloads, so the ratio is empty rather than stale",
        )


if __name__ == "__main__":
    unittest.main()
