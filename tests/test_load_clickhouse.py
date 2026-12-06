"""Loader tests. A fake client stands in for ClickHouse. No network."""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from collector.poll import SNAPSHOT_COLUMNS, HttpResponse, load_targets, run, user_agent_for  # noqa: E402

CONTACT = "ci-contact@example.com"
FIXED = datetime(2026, 11, 27, 6, 34, 0, tzinfo=timezone.utc)


def _item() -> dict[str, object]:
    return {
        "_id": "0123456789abcdef01234567",
        "id": "synthetic-org/widget-0001",
        "author": "author-0001",
        "pipeline_tag": "text-generation",
        "library_name": "example-lib",
        "likes": 3,
        "downloads": 10,
        "downloadsAllTime": 40,
        "trendingScore": 1.5,
        "createdAt": "2026-11-25T08:00:00.000Z",
        "lastModified": "2026-11-26T09:30:00.000Z",
    }


def _ok(body: object) -> HttpResponse:
    return HttpResponse(
        status=200,
        header_items=(("RateLimit", '"api";r=400;t=120'),),
        body=json.dumps(body).encode("utf-8"),
    )


def _write_client(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


class LoaderTests(unittest.TestCase):
    def test_column_list_matches_snapshot_fields(self) -> None:
        text = (ROOT / "collector" / "load_clickhouse.sh").read_text(encoding="utf-8")
        match = re.search(r'^COLUMNS="([^"]+)"', text, re.MULTILINE)
        self.assertIsNotNone(match)
        assert match is not None
        columns = tuple(part.strip() for part in match.group(1).split(","))
        self.assertEqual(columns, SNAPSHOT_COLUMNS)

    def test_script_syntax(self) -> None:
        proc = subprocess.run(
            ["bash", "-n", str(ROOT / "collector" / "load_clickhouse.sh")],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_rejects_bad_jsonl_before_client(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "bad.jsonl").write_text("{}\n", encoding="utf-8")
            marker = folder / "client-ran"
            _write_client(folder / "fake-clickhouse", '#!/bin/sh\ntouch "$MARKER"\n')
            env = os.environ.copy()
            env["PYTHON"] = sys.executable
            env["CLICKHOUSE_CLIENT"] = str(folder / "fake-clickhouse")
            env["MARKER"] = str(marker)
            proc = subprocess.run(
                ["bash", str(ROOT / "collector" / "load_clickhouse.sh"), str(folder / "bad.jsonl")],
                cwd=ROOT,
                env=env,
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 2, proc.stderr)
            self.assertIn("hub.snapshots", proc.stderr)
            self.assertFalse(marker.exists())

    def test_inserts_poller_rows_with_fake_client(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            targets = folder / "targets.txt"
            targets.write_text("models:trending\n", encoding="utf-8")
            out = folder / "polls"
            code = run(
                load_targets(targets),
                user_agent=user_agent_for(CONTACT),
                out_dir=out,
                dry_run=False,
                limit=100,
                min_interval_s=1.0,
                fetch=lambda _url, _agent: _ok([_item()]),
                sleep=lambda _seconds: None,
                monotonic=lambda: 0.0,
                clock=lambda: FIXED,
                stdout=sys.stdout,
            )
            self.assertEqual(code, 0)
            jsonl = next(out.glob("*.jsonl"))
            capture = folder / "capture"
            capture.mkdir()
            _write_client(
                folder / "fake-clickhouse",
                "#!/bin/sh\n"
                'printf "%s\\n" "$@" >> "$CAPTURE/args"\n'
                'printf "%s" "$CLICKHOUSE_PASSWORD" > "$CAPTURE/password"\n'
                'cat >> "$CAPTURE/stdin"\n',
            )
            env = os.environ.copy()
            env["PYTHON"] = sys.executable
            env["CLICKHOUSE_CLIENT"] = str(folder / "fake-clickhouse")
            env["CLICKHOUSE_PASSWORD"] = "local-test"
            env["CAPTURE"] = str(capture)
            proc = subprocess.run(
                ["bash", str(ROOT / "collector" / "load_clickhouse.sh"), str(jsonl)],
                cwd=ROOT,
                env=env,
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            args = (capture / "args").read_text(encoding="utf-8")
            self.assertIn("INSERT INTO hub.snapshots", args)
            self.assertIn(", ".join(SNAPSHOT_COLUMNS), args)
            self.assertIn("FORMAT JSONEachRow", args)
            self.assertNotIn("--password", args, "a password on argv is visible to ps")
            self.assertNotIn("local-test", args)
            self.assertEqual((capture / "password").read_text(encoding="utf-8"), "local-test", "the client reads it from env")
            self.assertIn("--host", args)
            self.assertIn("localhost", args)
            loaded = json.loads((capture / "stdin").read_text(encoding="utf-8"))
            self.assertEqual(loaded["repo_id"], "synthetic-org/widget-0001")
            self.assertEqual(loaded["polled_at"], "2026-11-27 06:34:00")
            self.assertEqual(list(loaded), list(SNAPSHOT_COLUMNS))

    def test_loads_a_directory_in_name_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            row = (
                '{"repo_type":"model","repo_id":"synthetic-org/widget-0001",'
                '"hub_oid":"0123456789abcdef01234567","polled_at":"2026-11-27 06:34:00",'
                '"author":"author-0001","pipeline_tag":"text-generation","library_name":"example-lib",'
                '"likes":3,"downloads":10,"downloads_all_time":40,"trending_score":1.5,'
                '"created_at":"2026-11-25 08:00:00.000","last_modified":null,'
                '"trending_rank":1,"in_newest":false}\n'
            )
            (folder / "b.jsonl").write_text(row, encoding="ascii")
            (folder / "a.jsonl").write_text(row, encoding="ascii")
            _write_client(folder / "fake-clickhouse", "#!/bin/sh\ncat >/dev/null\n")
            env = os.environ.copy()
            env["PYTHON"] = sys.executable
            env["CLICKHOUSE_CLIENT"] = str(folder / "fake-clickhouse")
            proc = subprocess.run(
                ["bash", str(ROOT / "collector" / "load_clickhouse.sh"), str(folder)],
                cwd=ROOT,
                env=env,
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertLess(proc.stderr.find("a.jsonl"), proc.stderr.find("b.jsonl"))

    def test_refuses_a_non_jsonl_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            plain = folder / "rows.txt"
            plain.write_text("nope\n", encoding="utf-8")
            proc = subprocess.run(
                ["bash", str(ROOT / "collector" / "load_clickhouse.sh"), str(plain)],
                cwd=ROOT,
                env={**os.environ, "PYTHON": sys.executable},
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 2, proc.stderr)
            self.assertIn("non-jsonl", proc.stderr)

    def test_skips_empty_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "empty.jsonl").write_text("", encoding="utf-8")
            marker = folder / "client-ran"
            _write_client(folder / "fake-clickhouse", '#!/bin/sh\ntouch "$MARKER"\n')
            env = os.environ.copy()
            env["PYTHON"] = sys.executable
            env["CLICKHOUSE_CLIENT"] = str(folder / "fake-clickhouse")
            env["MARKER"] = str(marker)
            proc = subprocess.run(
                ["bash", str(ROOT / "collector" / "load_clickhouse.sh"), str(folder / "empty.jsonl")],
                cwd=ROOT,
                env=env,
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("no rows to insert", proc.stderr)
            self.assertFalse(marker.exists())


if __name__ == "__main__":
    unittest.main()
