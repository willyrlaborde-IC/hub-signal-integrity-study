"""Collector tests. The HTTP layer is a fake. No test opens a socket."""

from __future__ import annotations

import http.client
import io
import json
import socket
import sys
import tempfile
import unittest
import urllib.error
import urllib.parse
import urllib.request
import urllib.response
from datetime import datetime, timezone
from email.message import Message
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from collector.poll import (  # noqa: E402
    CALL_BUDGET,
    DATASET_EXPAND,
    FORBIDDEN_SEGMENTS,
    MODEL_ENRICH_ITEM_EXPAND,
    MODEL_ENRICH_LIST_EXPAND,
    MODEL_EXPAND,
    SNAPSHOT_COLUMNS,
    LOCK_FILE,
    STOP_FILE,
    HttpResponse,
    Pacer,
    WINDOW_S,
    UrlRefused,
    _NoRedirect,
    assert_metadata_url,
    build_url,
    calls_used,
    default_opener,
    http_get,
    load_targets,
    main,
    parse_target,
    run,
    user_agent_for,
)
import collector.poll as poll_module  # noqa: E402

CONTACT = "ci-contact@example.com"
FIXED = datetime(2026, 11, 27, 6, 34, 0, tzinfo=timezone.utc)
OID = "0123456789abcdef01234567"
OID_B = "89abcdef0123456789abcdef"
OID_C = "fedcba9876543210fedcba98"
REPO = "synthetic-org/widget-0001"
REPO_B = "synthetic-org/widget-0002"
REPO_C = "synthetic-org/widget-0003"
DATA_REPO = "synthetic-org/table-0001"


def _bomb(*_args: object, **_kwargs: object) -> None:
    raise AssertionError("network socket opened")


_ORIGINAL_SOCKET = socket.socket
_ORIGINAL_CREATE = socket.create_connection


def setUpModule() -> None:
    socket.socket = _bomb
    socket.create_connection = _bomb


def tearDownModule() -> None:
    socket.socket = _ORIGINAL_SOCKET
    socket.create_connection = _ORIGINAL_CREATE


def api_item(**overrides: object) -> dict[str, object]:
    item: dict[str, object] = {
        "_id": OID,
        "id": REPO,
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
    item.update(overrides)
    return item


def ok(body: object, remaining: int = 400, reset: int = 120) -> HttpResponse:
    raw = json.dumps(body).encode("utf-8")
    header = f'"api";r={remaining};t={reset}'
    return HttpResponse(
        status=200,
        header_items=(
            ("RateLimit", header),
            ("RateLimit-Policy", '"fixed window";"api";q=500;w=300'),
        ),
        body=raw,
    )


def snapshot_files(folder: Path) -> list[Path]:
    return sorted(folder.glob("snapshots-*.jsonl"))


def raw_log(folder: Path) -> list[dict[str, object]]:
    index = folder / "raw-20261127T063400Z" / "index.jsonl"
    return [json.loads(line) for line in index.read_text(encoding="utf-8").splitlines()]


class FakeFetch:
    def __init__(self, responses: list[HttpResponse]) -> None:
        self._responses = list(responses)
        self.urls: list[str] = []
        self.agents: list[str] = []

    def __call__(self, url: str, user_agent: str) -> HttpResponse:
        self.urls.append(url)
        self.agents.append(user_agent)
        if not self._responses:
            raise AssertionError("unexpected request")
        return self._responses.pop(0)


class FakeTime:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class PollTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.out = Path(self._tmp.name)
        self.targets = self.out / "targets.txt"
        self.stdout = io.StringIO()
        self.clock_calls = 0

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def clock(self) -> datetime:
        self.clock_calls += 1
        return FIXED

    def write_targets(self, text: str) -> None:
        self.targets.write_text(text, encoding="utf-8")

    def execute(self, text: str, responses: list[HttpResponse], **kwargs: object) -> tuple[int, FakeFetch, FakeTime]:
        self.write_targets(text)
        fetch = FakeFetch(responses)
        timer = FakeTime()
        code = run(
            load_targets(self.targets),
            user_agent=user_agent_for(CONTACT),
            out_dir=self.out / "polls",
            dry_run=bool(kwargs.get("dry_run", False)),
            limit=int(kwargs.get("limit", 100)),
            min_interval_s=float(kwargs.get("min_interval_s", 1.0)),
            fetch=fetch,
            sleep=timer.sleep,
            monotonic=timer.monotonic,
            clock=self.clock,
            stdout=self.stdout,
        )
        return code, fetch, timer

    def test_example_dry_run_prints_two_model_lists(self) -> None:
        self.stdout = io.StringIO()
        with patch("sys.stdout", self.stdout):
            main(
                [
                    "--targets",
                    str(ROOT / "collector" / "targets.example"),
                    "--user-agent-contact",
                    CONTACT,
                    "--dry-run",
                    "--out",
                    str(self.out / "polls"),
                ]
            )
        lines = self.stdout.getvalue().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("GET https://huggingface.co/api/models?"))
        self.assertIn("sort=trendingScore", lines[0])
        self.assertIn("direction=-1", lines[0])
        self.assertIn("limit=100", lines[0])
        self.assertIn("expand[]=downloadsAllTime", lines[0])
        self.assertIn("expand[]=pipeline_tag", lines[0])
        self.assertIn("sort=createdAt", lines[1])
        for line in lines:
            self.assertTrue(line.startswith("GET "))
            self.assertNotIn("/resolve", line)
            self.assertNotIn("/blob", line)
            self.assertNotIn("/tree/", line)
            self.assertNotIn("likers", line)
            self.assertNotIn("HEAD", line)

    def test_dry_run_does_not_fetch_sleep_or_write(self) -> None:
        code, fetch, timer = self.execute("models:trending\n", [], dry_run=True)
        self.assertEqual(code, 0)
        self.assertEqual(fetch.urls, [])
        self.assertEqual(timer.sleeps, [])
        self.assertEqual(self.clock_calls, 0)
        self.assertFalse((self.out / "polls").exists())
        self.assertEqual(len(self.stdout.getvalue().splitlines()), 1)

    def test_dataset_list_url_omits_model_only_expand_keys(self) -> None:
        url = build_url(parse_target("datasets:newest", 1), 100)
        self.assertTrue(url.startswith("https://huggingface.co/api/datasets?"))
        self.assertIn("sort=createdAt", url)
        for key in DATASET_EXPAND:
            self.assertIn(f"expand[]={key}", url)
        self.assertNotIn("pipeline_tag", url)
        self.assertNotIn("library_name", url)

    def test_item_url_is_metadata_only(self) -> None:
        url = build_url(parse_target(f"models/{REPO}", 1), 100)
        self.assertEqual(
            url,
            "https://huggingface.co/api/models/synthetic-org/widget-0001?"
            + "&".join(f"expand[]={key}" for key in MODEL_EXPAND),
        )
        self.assertNotIn("HEAD", url)

    def test_refuses_file_liker_and_space_targets(self) -> None:
        samples = [
            "models/synthetic-org/widget-0001/resolve/config.json",
            "datasets/synthetic-org/table-0001/blob/main/README.md",
            "models/synthetic-org/likers",
            "spaces:trending",
            "https://huggingface.co/api/models",
        ]
        for sample in samples:
            with self.subTest(sample=sample):
                self.write_targets(sample + "\n")
                with self.assertRaises(SystemExit) as caught:
                    main(["--targets", str(self.targets), "--user-agent-contact", CONTACT, "--dry-run"])
                self.assertEqual(caught.exception.code, 2)

    def test_refuses_empty_contact(self) -> None:
        self.write_targets("models:trending\n")
        for contact in ("", "   "):
            with self.subTest(contact=contact):
                with self.assertRaises(SystemExit) as caught:
                    main(["--targets", str(self.targets), "--user-agent-contact", contact, "--dry-run"])
                self.assertEqual(caught.exception.code, 2)
        with self.assertRaises(SystemExit) as missing:
            main(["--targets", str(self.targets), "--dry-run"])
        self.assertEqual(missing.exception.code, 2)

    def test_refuses_fast_interval_and_huge_limit(self) -> None:
        self.write_targets("models:trending\n")
        with self.assertRaises(SystemExit) as interval:
            main(
                [
                    "--targets",
                    str(self.targets),
                    "--user-agent-contact",
                    CONTACT,
                    "--min-interval",
                    "0",
                    "--dry-run",
                ]
            )
        self.assertEqual(interval.exception.code, 2)
        with self.assertRaises(SystemExit) as limit:
            main(
                [
                    "--targets",
                    str(self.targets),
                    "--user-agent-contact",
                    CONTACT,
                    "--limit",
                    "101",
                    "--dry-run",
                ]
            )
        self.assertEqual(limit.exception.code, 2)

    def test_writes_merged_jsonl_from_fake_lists(self) -> None:
        newest_only = api_item(
            _id=OID_C,
            id=REPO_C,
            author="author-0003",
            likes=0,
            downloads=0,
            downloadsAllTime=0,
            trendingScore=0,
            lastModified=None,
        )
        code, fetch, timer = self.execute(
            "models:trending\nmodels:newest\n",
            [
                ok([api_item(), api_item(_id=OID_B, id=REPO_B, author="author-0002")], remaining=10, reset=40),
                ok([api_item(), newest_only]),
            ],
        )
        self.assertEqual(code, 0)
        self.assertEqual(timer.sleeps, [40.0])
        self.assertEqual(len(fetch.urls), 2)
        self.assertIn(CONTACT, fetch.agents[0])
        path = self.out / "polls" / "snapshots-20261127T063400Z.jsonl"
        lines = path.read_text(encoding="ascii").splitlines()
        self.assertEqual(len(lines), 3)
        rows = [json.loads(line) for line in lines]
        self.assertEqual(list(rows[0]), list(SNAPSHOT_COLUMNS))
        self.assertEqual(rows[0]["repo_id"], REPO)
        self.assertEqual(rows[0]["hub_oid"], OID)
        self.assertEqual(rows[0]["polled_at"], "2026-11-27 06:34:00")
        self.assertEqual(rows[0]["created_at"], "2026-11-25 08:00:00.000")
        self.assertEqual(rows[0]["last_modified"], "2026-11-26 09:30:00.000")
        self.assertEqual(rows[0]["trending_rank"], 1)
        self.assertIs(rows[0]["in_newest"], True)
        self.assertEqual(rows[0]["likes"], 3)
        self.assertEqual(rows[0]["downloads"], 10)
        self.assertEqual(rows[0]["downloads_all_time"], 40)
        self.assertEqual(rows[0]["trending_score"], 1.5)
        self.assertEqual(rows[1]["trending_rank"], 2)
        self.assertIs(rows[1]["in_newest"], False)
        self.assertEqual(rows[2]["repo_id"], REPO_C)
        self.assertIsNone(rows[2]["trending_rank"])
        self.assertIs(rows[2]["in_newest"], True)
        self.assertIsNone(rows[2]["last_modified"])

    def test_detail_object_and_dataset_defaults(self) -> None:
        body = api_item(
            id=DATA_REPO,
            author="author-0003",
            pipeline_tag=None,
            library_name=None,
        )
        del body["pipeline_tag"]
        del body["library_name"]
        code, fetch, timer = self.execute(
            f"datasets/{DATA_REPO}\n",
            [ok(body)],
        )
        self.assertEqual(code, 0)
        self.assertEqual(timer.sleeps, [])
        self.assertIn("/api/datasets/synthetic-org/table-0001?", fetch.urls[0])
        self.assertNotIn("pipeline_tag", fetch.urls[0])
        path = next((self.out / "polls").glob("*.jsonl"))
        row = json.loads(path.read_text(encoding="ascii"))
        self.assertEqual(row["repo_type"], "dataset")
        self.assertEqual(row["pipeline_tag"], "")
        self.assertEqual(row["library_name"], "")
        self.assertIsNone(row["trending_rank"])
        self.assertIs(row["in_newest"], False)

    def test_min_interval_when_quota_is_healthy(self) -> None:
        code, _fetch, timer = self.execute(
            "models:trending\ndatasets:trending\n",
            [ok([api_item()]), ok([])],
        )
        self.assertEqual(code, 0)
        self.assertEqual(timer.sleeps, [1.0])

    def test_429_backs_off_and_writes_nothing(self) -> None:
        denied = HttpResponse(
            status=429,
            header_items=(("Retry-After", "12"), ("RateLimit", '"api";r=0;t=20')),
            body=b'{"error":"slow down"}',
        )
        code, fetch, timer = self.execute(
            "models:trending\nmodels:newest\n",
            [ok([api_item()]), denied],
        )
        self.assertEqual(code, 5)
        self.assertEqual(len(fetch.urls), 2)
        self.assertEqual(timer.sleeps, [1.0, 12.0])
        self.assertEqual(snapshot_files(self.out / "polls"), [], "no partial snapshot file")

    def test_http_error_writes_nothing(self) -> None:
        failed = HttpResponse(status=500, header_items=(), body=b"")
        code, fetch, _timer = self.execute("models:trending\n", [failed])
        self.assertEqual(code, 1)
        self.assertEqual(len(fetch.urls), 1)
        self.assertEqual(snapshot_files(self.out / "polls"), [], "no partial snapshot file")

    def test_bad_payload_writes_nothing(self) -> None:
        code, _fetch, _timer = self.execute("models:trending\n", [ok([{"id": "not-an-id"}])])
        self.assertEqual(code, 1)
        self.assertEqual(snapshot_files(self.out / "polls"), [], "no partial snapshot file")

    def test_created_at_without_millis(self) -> None:
        item = api_item(createdAt="2026-11-25T08:00:00Z")
        code, _fetch, _timer = self.execute("models:trending\n", [ok([item])])
        self.assertEqual(code, 0)
        row = json.loads(next((self.out / "polls").glob("*.jsonl")).read_text(encoding="ascii"))
        self.assertEqual(row["created_at"], "2026-11-25 08:00:00.000")


class HttpTests(unittest.TestCase):
    def test_get_sends_get_and_user_agent(self) -> None:
        class Headers:
            def items(self) -> list[tuple[str, str]]:
                return [("Content-Type", "application/json")]

        class Response:
            def __init__(self) -> None:
                self.status = 200
                self.headers = Headers()
                self.closed = False

            def read(self, _size: int) -> bytes:
                return b"[]"

            def close(self) -> None:
                self.closed = True

        class Opener:
            def __init__(self) -> None:
                self.requests: list[urllib.request.Request] = []

            def open(self, request: urllib.request.Request, timeout: float) -> Response:
                self.requests.append(request)
                self.timeout = timeout
                return response

        response = Response()
        opener = Opener()
        url = build_url(parse_target("models:trending", 1), 2)
        result = http_get(url, "ua-test", opener=opener)
        self.assertEqual(result.status, 200)
        self.assertEqual(result.body, b"[]")
        self.assertEqual(opener.requests[0].get_method(), "GET")
        self.assertEqual(opener.requests[0].get_header("User-agent"), "ua-test")
        self.assertEqual(opener.requests[0].get_header("Accept"), "application/json")
        self.assertTrue(response.closed)
        self.assertEqual(opener.timeout, 30.0)

    def test_http_error_is_a_response(self) -> None:
        headers = Message()
        headers["Retry-After"] = "9"
        error = urllib.error.HTTPError(
            "https://huggingface.co/api/models",
            429,
            "Too Many Requests",
            headers,
            io.BytesIO(b"{}"),
        )

        class Opener:
            def open(self, request: urllib.request.Request, timeout: float) -> object:
                raise error

        url = build_url(parse_target("models:trending", 1), 1)
        result = http_get(url, "ua-test", opener=Opener())
        self.assertEqual(result.status, 429)
        self.assertEqual(result.header("retry-after"), "9")
        self.assertEqual(result.body, b"{}")

    def test_refuses_file_url_without_opening(self) -> None:
        class Opener:
            def open(self, request: urllib.request.Request, timeout: float) -> object:
                raise AssertionError("opener was called")

        with self.assertRaises(UrlRefused):
            http_get(
                "https://huggingface.co/api/models/synthetic-org/widget-0001/resolve/config.json",
                "ua-test",
                opener=Opener(),
            )

    def test_redirects_are_refused(self) -> None:
        with self.assertRaises(UrlRefused):
            _NoRedirect().redirect_request(
                None,
                None,
                302,
                "Found",
                None,
                "https://huggingface.co/resolve/config.json",
            )

    def test_source_builds_get_requests_only(self) -> None:
        source = (ROOT / "collector" / "poll.py").read_text(encoding="utf-8")
        self.assertIn('method="GET"', source)
        self.assertNotIn('method="HEAD"', source)
        self.assertNotIn("method='HEAD'", source)


class CliWiringTests(unittest.TestCase):
    def test_live_main_calls_http_get_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            targets = out / "targets.txt"
            targets.write_text(f"models/{REPO}\n", encoding="utf-8")
            calls: list[tuple[str, str]] = []

            def fake(url: str, user_agent: str, timeout: float = 30.0, opener: object = None) -> HttpResponse:
                calls.append((url, user_agent))
                return ok(api_item())

            with patch("collector.poll.http_get", fake):
                main(
                    [
                        "--targets",
                        str(targets),
                        "--user-agent-contact",
                        CONTACT,
                        "--out",
                        str(out),
                    ]
                )
        self.assertEqual(len(calls), 1)
        self.assertIn("/api/models/synthetic-org/widget-0001?", calls[0][0])
        self.assertIn(CONTACT, calls[0][1])
        self.assertTrue(calls[0][1].startswith("hub-signal-integrity-study/0.1"))


class FakeTransport:
    """Stands in for urllib's opener, so run() goes through the real http_get."""

    def __init__(self, replies: list[object]) -> None:
        self._replies = list(replies)
        self.requests: list[urllib.request.Request] = []

    def open(self, request: urllib.request.Request, timeout: float) -> object:
        self.requests.append(request)
        if not self._replies:
            raise AssertionError("unexpected request")
        reply = self._replies.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        return reply


class FakeReply:
    def __init__(self, status: int, body: bytes, headers: dict[str, str] | None = None) -> None:
        self.status = status
        self._body = body
        self.headers = Message()
        for key, value in (headers or {}).items():
            self.headers[key] = value

    def read(self, size: int) -> bytes:
        return self._body[:size]

    def close(self) -> None:
        pass


def reply(body: object, ratelimit: str = '"api";r=400;t=120') -> FakeReply:
    return FakeReply(200, json.dumps(body).encode("utf-8"), {"RateLimit": ratelimit})


def too_many(headers: dict[str, str]) -> urllib.error.HTTPError:
    message = Message()
    for key, value in headers.items():
        message[key] = value
    return urllib.error.HTTPError(
        "https://huggingface.co/api/models", 429, "Too Many Requests", message, io.BytesIO(b"{}")
    )


def main_check_jsonl(path: Path) -> str:
    stdout = io.StringIO()
    with patch("sys.stdout", stdout):
        main(["--check-jsonl", str(path)])
    return stdout.getvalue().strip()


class TransportEdgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.out = Path(self._tmp.name)
        self.stderr = io.StringIO()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def poll(
        self, text: str, replies: list[object], budget: int = 24, folder: str = "polls"
    ) -> tuple[int, FakeTransport, FakeTime]:
        targets = self.out / "targets.txt"
        targets.write_text(text, encoding="utf-8")
        transport = FakeTransport(replies)
        timer = FakeTime()
        with patch("sys.stderr", self.stderr):
            code = run(
                load_targets(targets),
                user_agent=user_agent_for(CONTACT),
                out_dir=self.out / folder,
                dry_run=False,
                limit=100,
                min_interval_s=1.0,
                fetch=lambda url, agent: http_get(url, agent, opener=transport),
                sleep=timer.sleep,
                monotonic=timer.monotonic,
                clock=lambda: FIXED,
                stdout=io.StringIO(),
                call_budget=budget,
            )
        return code, transport, timer

    def assert_nothing_written(self) -> None:
        self.assertEqual(snapshot_files(self.out / "polls"), [], "no partial snapshot file")

    def test_user_agent_refuses_blank_or_non_email_contact(self) -> None:
        for contact in ("", " ", "\t\n", "contact pending", "a@b", "ci@example.com\r\nX-Injected: 1"):
            with self.subTest(contact=contact):
                with self.assertRaises(ValueError):
                    user_agent_for(contact)
        self.assertEqual(
            user_agent_for("  ci-contact@example.com  "),
            "hub-signal-integrity-study/0.1 (research; contact: ci-contact@example.com)",
        )

    def test_live_main_refuses_empty_contact_before_any_request(self) -> None:
        targets = self.out / "targets.txt"
        targets.write_text("models:trending\n", encoding="utf-8")

        def forbidden(*_args: object, **_kwargs: object) -> HttpResponse:
            raise AssertionError("http_get called without a contact")

        with patch("collector.poll.http_get", forbidden), patch("sys.stderr", self.stderr):
            with self.assertRaises(SystemExit) as caught:
                main(["--targets", str(targets), "--user-agent-contact", "  ", "--out", str(self.out / "polls")])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("contact is empty", self.stderr.getvalue())
        self.assert_nothing_written()

    def test_every_request_carries_the_contact(self) -> None:
        code, transport, _timer = self.poll("models:trending\nmodels:newest\n", [reply([api_item()]), reply([])])
        self.assertEqual(code, 0)
        self.assertEqual(len(transport.requests), 2)
        for request in transport.requests:
            self.assertEqual(request.get_method(), "GET")
            self.assertIn(f"contact: {CONTACT}", request.get_header("User-agent"))

    def test_429_through_transport_sleeps_retry_after_and_stops(self) -> None:
        code, transport, timer = self.poll(
            "models:trending\nmodels:newest\ndatasets:trending\n",
            [reply([api_item()]), too_many({"Retry-After": "7", "RateLimit": '"api";r=0;t=99'})],
        )
        self.assertEqual(code, 5)
        self.assertEqual(len(transport.requests), 2, "no retry and no third request after a 429")
        self.assertEqual(timer.sleeps, [1.0, 7.0], "Retry-After wins over the RateLimit reset")
        self.assert_nothing_written()

    def test_429_backoff_fallbacks(self) -> None:
        cases = [
            ({"RateLimit": '"api";r=0;t=42'}, 42.0, "no Retry-After, so the RateLimit reset"),
            ({"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT", "RateLimit": '"api";r=0;t=33'}, 33.0, "an HTTP date is not parsed"),
            ({}, float(WINDOW_S), "no headers, so a full window"),
            ({"Retry-After": "3600"}, float(WINDOW_S), "capped at one window"),
        ]
        for headers, expected, why in cases:
            with self.subTest(why=why):
                self.tearDown()
                self.setUp()
                code, transport, timer = self.poll("models:trending\n", [too_many(headers)])
                self.assertEqual(code, 5)
                self.assertEqual(len(transport.requests), 1)
                self.assertEqual(timer.sleeps, [expected], why)
                self.assert_nothing_written()

    def test_429_with_zero_retry_after_still_stops(self) -> None:
        code, transport, timer = self.poll("models:trending\nmodels:newest\n", [too_many({"Retry-After": "0"})])
        self.assertEqual(code, 5)
        self.assertEqual(len(transport.requests), 1)
        self.assertEqual(timer.sleeps, [])
        self.assert_nothing_written()

    def test_low_remaining_hold_is_capped_at_one_window(self) -> None:
        code, _transport, timer = self.poll(
            "models:trending\nmodels:newest\n",
            [reply([api_item()], ratelimit='"api";r=0;t=86400'), reply([])],
        )
        self.assertEqual(code, 0)
        self.assertEqual(timer.sleeps, [float(WINDOW_S)])

    def test_oversized_body_fails_cleanly(self) -> None:
        huge = FakeReply(200, b"[" + b" " * 2_000_001 + b"]")
        code, _transport, _timer = self.poll("models:trending\n", [huge])
        self.assertEqual(code, 1, "an exit code, not a traceback")
        self.assertIn("exceeds 2000000 bytes", self.stderr.getvalue())
        self.assert_nothing_written()

    def test_truncated_body_fails_cleanly(self) -> None:
        code, _transport, _timer = self.poll("models:trending\n", [http.client.IncompleteRead(b"[")])
        self.assertEqual(code, 1)
        self.assert_nothing_written()

    def test_refused_redirect_target_is_not_followed(self) -> None:
        code, transport, _timer = self.poll(
            "models:trending\n", [UrlRefused("refusing redirect 302 to https://huggingface.co/x/resolve/main/a")]
        )
        self.assertEqual(code, 2)
        self.assertEqual(len(transport.requests), 1)
        self.assert_nothing_written()

    def test_null_or_missing_trending_score_is_stored_as_null(self) -> None:
        missing = api_item(_id=OID_B, id=REPO_B)
        del missing["trendingScore"]
        code, _transport, _timer = self.poll(
            "models:newest\n", [reply([api_item(trendingScore=None), missing, api_item(_id=OID_C, id=REPO_C)])]
        )
        self.assertEqual(code, 0, "one item without a score does not lose the poll")
        path = next((self.out / "polls").glob("snapshots-*.jsonl"))
        rows = [json.loads(line) for line in path.read_text(encoding="ascii").splitlines()]
        self.assertEqual([row["trending_score"] for row in rows], [None, None, 1.5])
        self.assertEqual(main_check_jsonl(path), "3")

    def test_raw_bodies_and_headers_are_kept(self) -> None:
        first = [api_item()]
        code, _transport, _timer = self.poll(
            "models:trending\nmodels:newest\n", [reply(first), reply([], ratelimit='"api";r=399;t=119')]
        )
        self.assertEqual(code, 0)
        log = raw_log(self.out / "polls")
        self.assertEqual([entry["status"] for entry in log], [200, 200])
        self.assertIn("sort=trendingScore", str(log[0]["url"]))
        self.assertIn(["RateLimit", '"api";r=399;t=119'], log[1]["headers"])
        body = self.out / "polls" / "raw-20261127T063400Z" / str(log[0]["body"])
        self.assertEqual(body.read_bytes(), json.dumps(first).encode("utf-8"))
        self.assertEqual(log[0]["bytes"], body.stat().st_size)

    def test_raw_body_is_kept_when_parsing_fails(self) -> None:
        code, _transport, _timer = self.poll("models:trending\n", [reply([{"id": "not-an-id"}])])
        self.assertEqual(code, 1)
        self.assert_nothing_written()
        log = raw_log(self.out / "polls")
        self.assertEqual(len(log), 1, "the body that failed to parse can be parsed again later")
        self.assertEqual(log[0]["status"], 200)

    def test_short_page_is_reported(self) -> None:
        short = FakeReply(
            200,
            json.dumps([api_item()]).encode("utf-8"),
            {"RateLimit": '"api";r=400;t=120', "Link": '<https://huggingface.co/api/models?cursor=x>; rel="next"'},
        )
        code, _transport, _timer = self.poll("models:trending\n", [short])
        self.assertEqual(code, 0)
        err = self.stderr.getvalue()
        self.assertIn("short page: 1 of 100 items for models:trending", err)
        self.assertIn("next page not fetched", err)

    def test_429_leaves_a_stop_that_the_next_run_respects(self) -> None:
        code, _transport, _timer = self.poll("models:trending\n", [too_many({"Retry-After": "0"})])
        self.assertEqual(code, 5)
        self.assertEqual(raw_log(self.out / "polls")[0]["status"], 429, "the 429 headers are kept")
        code, transport, _timer = self.poll("models:trending\n", [reply([api_item()])])
        self.assertEqual(code, 3)
        self.assertEqual(transport.requests, [], "no request after an earlier 429")
        self.assertIn("HTTP 429", self.stderr.getvalue())
        self.assert_nothing_written()

    def test_call_budget_counts_earlier_polls(self) -> None:
        code, _transport, _timer = self.poll("models:trending\nmodels:newest\n", [reply([]), reply([])], budget=3)
        self.assertEqual(code, 0)
        code, transport, _timer = self.poll("models:trending\nmodels:newest\n", [reply([]), reply([])], budget=3)
        self.assertEqual(code, 4)
        self.assertEqual(transport.requests, [], "the budget is checked before any request")
        self.assertIn("budget", self.stderr.getvalue())

    def test_call_budget_and_429_stop_are_per_output_folder(self) -> None:
        code, _transport, _timer = self.poll("models:trending\n", [too_many({"Retry-After": "0"})], budget=1)
        self.assertEqual(code, 5)
        code, transport, _timer = self.poll("models:trending\n", [reply([])], budget=1, folder="other")
        self.assertEqual(code, 0, "README: a new --out folder sees neither the used budget nor STOP-429")
        self.assertEqual(len(transport.requests), 1)

    def test_call_budget_refuses_a_large_target_file_even_in_a_dry_run(self) -> None:
        targets = self.out / "targets.txt"
        targets.write_text("".join(f"models/synthetic-org/widget-{n:04d}\n" for n in range(1, CALL_BUDGET + 2)), encoding="utf-8")
        stdout = io.StringIO()
        with patch("sys.stderr", self.stderr), patch("sys.stdout", stdout):
            with self.assertRaises(SystemExit) as caught:
                main(["--targets", str(targets), "--user-agent-contact", CONTACT, "--out", str(self.out / "polls"), "--dry-run"])
        self.assertEqual(caught.exception.code, 4)
        self.assertEqual(stdout.getvalue(), "", "no plan printed for an over-budget file")

    def test_null_and_missing_download_counters_become_null(self) -> None:
        item = api_item(downloads=None)
        del item["downloadsAllTime"]
        code, _transport, _timer = self.poll("models:trending\n", [reply([item])])
        self.assertEqual(code, 0)
        row = json.loads(next((self.out / "polls").glob("*.jsonl")).read_text(encoding="ascii"))
        self.assertIsNone(row["downloads"])
        self.assertIsNone(row["downloads_all_time"])

    def test_second_poll_in_the_same_second_keeps_the_first_file(self) -> None:
        code, _transport, _timer = self.poll("models:trending\n", [reply([api_item(likes=3)])])
        self.assertEqual(code, 0)
        path = next((self.out / "polls").glob("*.jsonl"))
        first = path.read_bytes()
        code, _transport, _timer = self.poll("models:trending\n", [reply([api_item(likes=9)])])
        self.assertEqual(code, 1)
        self.assertIn("refusing to overwrite", self.stderr.getvalue())
        self.assertEqual(path.read_bytes(), first)

    def test_dry_run_main_makes_no_request_and_no_folder(self) -> None:
        targets = self.out / "targets.txt"
        targets.write_text(f"models:trending\ndatasets:newest\nmodels/{REPO}\ndatasets/{DATA_REPO}\n", encoding="utf-8")
        stdout = io.StringIO()

        def forbidden(*_args: object, **_kwargs: object) -> HttpResponse:
            raise AssertionError("dry run called http_get")

        with patch("collector.poll.http_get", forbidden), patch("sys.stdout", stdout):
            main(
                [
                    "--targets",
                    str(targets),
                    "--user-agent-contact",
                    CONTACT,
                    "--out",
                    str(self.out / "polls"),
                    "--dry-run",
                ]
            )
        lines = stdout.getvalue().splitlines()
        self.assertEqual(len(lines), 4)
        for line in lines:
            method, url = line.split(" ", 1)
            self.assertEqual(method, "GET")
            assert_metadata_url(url)
        self.assert_nothing_written()

    def test_metadata_url_guard_refuses(self) -> None:
        good = build_url(parse_target("models:trending", 1), 100)
        assert_metadata_url(good)
        refused = [
            good.replace("https://", "http://"),
            good.replace("huggingface.co", "huggingface.co.example.com"),
            good.replace("https://", "https://user@"),
            good + "#frag",
            "https://huggingface.co/api/spaces?sort=trendingScore",
            "https://huggingface.co/api/models/synthetic-org/widget-0001/resolve",
            "https://huggingface.co/api/models/synthetic-org/LIKERS",
            "https://huggingface.co/api/users/someone/overview",
            "https://huggingface.co/api/models/synthetic-org/%2e%2e",
            "https://huggingface.co/api/models/../datasets",
            "https://huggingface.co/synthetic-org/widget-0001/resolve/main/config.json",
            "https://huggingface.co/api/models?cursor=abc",
            "https://huggingface.co/api/models?sort=downloads",
            "https://huggingface.co/api/models?direction=1",
            "https://huggingface.co/api/models?limit=0",
            "https://huggingface.co/api/models?limit=101",
            "https://huggingface.co/api/models?expand[]=siblings",
        ]
        for url in refused:
            with self.subTest(url=url):
                with self.assertRaises(UrlRefused):
                    assert_metadata_url(url)

    def test_target_parser_refuses(self) -> None:
        refused = [
            "models/synthetic-org/LIKERS",
            "models/synthetic-org/..",
            "models/Users/widget-0001",
            "models/synthetic-org/widget-0001/tree",
            "models:trending:extra",
            "models:downloads",
            "spaces/synthetic-org/widget-0001",
            "models/synthetic-org/widget-0001?expand[]=siblings",
            "models/synthetic-org/widget%2F0001",
            "models/synthetic-org",
        ]
        for line in refused:
            with self.subTest(line=line):
                with self.assertRaises(ValueError):
                    parse_target(line, 1)



class EnrichTests(unittest.TestCase):
    """--enrich (EVIDENCE E53): tags and gated on model lists, plus siblings on model details."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.out = Path(self._tmp.name)
        self.targets = self.out / "targets.txt"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_default_urls_are_unchanged(self) -> None:
        for line in ("models:trending", "models:newest", f"models/{REPO}"):
            url = build_url(parse_target(line, 1), 100)
            with self.subTest(line=line):
                for key in ("tags", "gated", "siblings"):
                    self.assertNotIn(f"expand[]={key}", url)

    def test_enriched_list_url_adds_tags_and_gated_only(self) -> None:
        url = build_url(parse_target("models:trending", 1), 100, enrich=True)
        assert_metadata_url(url)
        for key in MODEL_EXPAND + ("tags", "gated"):
            self.assertIn(f"expand[]={key}", url)
        self.assertNotIn("siblings", url)
        self.assertEqual(MODEL_ENRICH_LIST_EXPAND, MODEL_EXPAND + ("tags", "gated"))

    def test_enriched_item_url_adds_siblings_gated_tags(self) -> None:
        url = build_url(parse_target(f"models/{REPO}", 1), 100, enrich=True)
        self.assertEqual(
            url,
            "https://huggingface.co/api/models/synthetic-org/widget-0001?"
            + "&".join(f"expand[]={key}" for key in MODEL_ENRICH_ITEM_EXPAND),
        )
        for key in ("siblings", "gated", "library_name", "downloads", "tags", "likes", "createdAt"):
            self.assertIn(f"expand[]={key}", url)
        assert_metadata_url(url)

    def test_siblings_is_refused_on_a_list_url(self) -> None:
        listing = build_url(parse_target("models:trending", 1), 100, enrich=True)
        with self.assertRaises(UrlRefused):
            assert_metadata_url(listing + "&expand[]=siblings")
        assert_metadata_url("https://huggingface.co/api/models/synthetic-org/widget-0001?expand[]=siblings")

    def test_file_and_liker_paths_stay_forbidden(self) -> None:
        self.assertEqual(FORBIDDEN_SEGMENTS, frozenset({"resolve", "blob", "raw", "tree", "likers", "users"}))
        for url in (
            "https://huggingface.co/api/models/synthetic-org/widget-0001/likers?expand[]=siblings",
            "https://huggingface.co/api/models/synthetic-org/widget-0001/tree?expand[]=tags",
        ):
            with self.subTest(url=url), self.assertRaises(UrlRefused):
                assert_metadata_url(url)

    def test_enrich_refuses_datasets(self) -> None:
        with self.assertRaises(ValueError):
            build_url(parse_target("datasets:newest", 1), 100, enrich=True)
        self.targets.write_text(f"models:trending\ndatasets/{DATA_REPO}\n", encoding="utf-8")

        def forbidden(*_args: object, **_kwargs: object) -> HttpResponse:
            raise AssertionError("refused run called http_get")

        with patch("collector.poll.http_get", forbidden), patch("sys.stderr", io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                main(
                    [
                        "--targets",
                        str(self.targets),
                        "--user-agent-contact",
                        CONTACT,
                        "--out",
                        str(self.out / "polls"),
                        "--enrich",
                    ]
                )
        self.assertEqual(caught.exception.code, 2)
        self.assertFalse((self.out / "polls").exists())

    def test_enriched_dry_run_prints_planned_urls(self) -> None:
        self.targets.write_text(f"models:trending\nmodels:newest\nmodels/{REPO}\n", encoding="utf-8")
        stdout = io.StringIO()

        def forbidden(*_args: object, **_kwargs: object) -> HttpResponse:
            raise AssertionError("dry run called http_get")

        with patch("collector.poll.http_get", forbidden), patch("sys.stdout", stdout):
            main(
                [
                    "--targets",
                    str(self.targets),
                    "--user-agent-contact",
                    CONTACT,
                    "--out",
                    str(self.out / "polls"),
                    "--dry-run",
                    "--enrich",
                ]
            )
        lines = stdout.getvalue().splitlines()
        self.assertEqual(len(lines), 3)
        self.assertIn("expand[]=gated", lines[0])
        self.assertNotIn("siblings", lines[1])
        self.assertIn("expand[]=siblings", lines[2])
        self.assertFalse((self.out / "polls").exists())

    def test_enriched_detail_response_parses_and_keeps_raw_fields(self) -> None:
        self.targets.write_text(f"models/{REPO}\n", encoding="utf-8")
        body = api_item(
            tags=["example-lib", "base_model:finetune:synthetic-org/base-0001"],
            gated="manual",
            siblings=[{"rfilename": "README.md"}, {"rfilename": "sub/weights.safetensors"}],
        )
        fetch = FakeFetch([ok(body)])
        timer = FakeTime()
        code = run(
            load_targets(self.targets),
            user_agent=user_agent_for(CONTACT),
            out_dir=self.out / "polls",
            dry_run=False,
            limit=100,
            min_interval_s=1.0,
            fetch=fetch,
            sleep=timer.sleep,
            monotonic=timer.monotonic,
            clock=lambda: FIXED,
            stdout=io.StringIO(),
            enrich=True,
        )
        self.assertEqual(code, 0)
        self.assertEqual(len(fetch.urls), 1)
        self.assertIn("expand[]=siblings", fetch.urls[0])
        rows = snapshot_files(self.out / "polls")[0].read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(rows), 1)
        self.assertEqual(set(json.loads(rows[0])), set(SNAPSHOT_COLUMNS))
        entry = raw_log(self.out / "polls")[0]
        kept = json.loads((self.out / "polls" / "raw-20261127T063400Z" / str(entry["body"])).read_bytes())
        self.assertEqual(kept["gated"], "manual")
        self.assertEqual(len(kept["siblings"]), 2)


class _FakeHub(urllib.request.BaseHandler):
    """Serves https:// inside the real opener stack, ahead of urllib's network handler.

    An /api/ URL answers 302 to a repo file; anything else answers 200 with file bytes."""

    handler_order = 100

    def __init__(self) -> None:
        self.paths: list[str] = []

    def https_open(self, request: urllib.request.Request) -> object:
        path = urllib.parse.urlsplit(request.full_url).path
        self.paths.append(path)
        headers = Message()
        if path.startswith("/api/"):
            headers["Location"] = "https://huggingface.co/synthetic-org/widget-0001/resolve/main/model.safetensors"
            response = urllib.response.addinfourl(io.BytesIO(b""), headers, request.full_url, 302)
            response.msg = "Found"
        else:
            response = urllib.response.addinfourl(io.BytesIO(b"FILE BYTES"), headers, request.full_url, 200)
            response.msg = "OK"
        return response


class LiveOpenerTests(unittest.TestCase):
    """The opener used by live runs. Every other test injects its own, so these pin the real one."""

    LIST_URL = "https://huggingface.co/api/models?sort=trendingScore&direction=-1&limit=1"

    def test_default_opener_refuses_a_redirect_and_fetches_nothing_after_it(self) -> None:
        hub = _FakeHub()
        opener = default_opener()
        opener.add_handler(hub)
        with self.assertRaises(UrlRefused):
            opener.open(urllib.request.Request(self.LIST_URL), timeout=5)
        self.assertEqual(hub.paths, ["/api/models"])

    def test_http_get_without_an_opener_uses_the_redirect_refusing_one(self) -> None:
        hub = _FakeHub()

        def opener_with_hub() -> object:
            opener = default_opener()
            opener.add_handler(hub)
            return opener

        with patch.object(poll_module, "default_opener", opener_with_hub):
            with self.assertRaises(UrlRefused):
                http_get(self.LIST_URL, user_agent_for(CONTACT))
        self.assertEqual(hub.paths, ["/api/models"])

    def test_requests_are_anonymous(self) -> None:
        transport = FakeTransport([reply([])])
        http_get(self.LIST_URL, user_agent_for(CONTACT), opener=transport)
        (request,) = transport.requests
        names = {name.lower() for name, _value in request.header_items()}
        self.assertEqual(names, {"accept", "user-agent"})


class RunGuardTests(unittest.TestCase):
    """Fixes from the 6 Dec 2026 audit (AUDIT findings 3, 4, 5, 7, 10)."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.out = Path(self._tmp.name) / "polls"
        self.targets = Path(self._tmp.name) / "targets.txt"
        self.targets.write_text("models:trending\n", encoding="utf-8")
        self.stderr = io.StringIO()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def poll(self, transport: FakeTransport, budget: int = 24, second: int = 0) -> int:
        with patch("sys.stderr", self.stderr):
            return run(
                load_targets(self.targets),
                user_agent=user_agent_for(CONTACT),
                out_dir=self.out,
                dry_run=False,
                limit=100,
                min_interval_s=1.0,
                fetch=lambda url, agent: http_get(url, agent, opener=transport),
                sleep=lambda _s: None,
                monotonic=lambda: 0.0,
                clock=lambda: datetime(2026, 12, 6, 0, 0, second, tzinfo=timezone.utc),
                stdout=io.StringIO(),
                call_budget=budget,
            )

    def _unreadable_429(self, failure: BaseException | None) -> urllib.error.HTTPError:
        class Body(io.BytesIO):
            def read(self, size: int = -1) -> bytes:
                if failure is not None:
                    raise failure
                return b"x" * (poll_module.MAX_BODY + 1)

        headers = Message()
        headers["Retry-After"] = "0"
        return urllib.error.HTTPError(self.__class__.__name__, 429, "Too Many Requests", headers, Body())

    def test_a_429_whose_body_cannot_be_read_still_latches(self) -> None:
        for label, failure in (("timeout", TimeoutError("read timed out")), ("oversize", None)):
            with self.subTest(label):
                if self.out.exists():
                    for path in sorted(self.out.rglob("*"), reverse=True):
                        path.unlink() if path.is_file() else path.rmdir()
                transport = FakeTransport([self._unreadable_429(failure)])
                self.assertEqual(self.poll(transport), 5)
                self.assertTrue((self.out / STOP_FILE).exists())
                self.assertEqual(self.poll(FakeTransport([]), second=1), 3)
                (entry,) = [json.loads(line) for line in next(self.out.glob("raw-*/index.jsonl")).read_text().splitlines()]
                self.assertEqual(entry["status"], 429)
                self.assertIn("body_error", entry)

    def test_latch_wins_over_an_exhausted_budget(self) -> None:
        self.assertEqual(self.poll(FakeTransport([too_many({"Retry-After": "0"})]), budget=1), 5)
        self.assertEqual(self.poll(FakeTransport([]), budget=1, second=1), 3)

    def test_a_failed_call_counts_toward_the_budget(self) -> None:
        self.assertEqual(self.poll(FakeTransport([OSError("connection reset")])), 1)
        self.assertEqual(calls_used(self.out), 1)
        self.assertEqual(self.poll(FakeTransport([]), budget=1, second=1), 4)

    def test_a_second_run_into_a_locked_folder_is_refused(self) -> None:
        import fcntl

        self.out.mkdir(parents=True)
        with (self.out / LOCK_FILE).open("a") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(self.poll(FakeTransport([])), 6)
        self.assertEqual(calls_used(self.out), 0)

    def test_non_finite_intervals_are_refused(self) -> None:
        for value in ("nan", "inf", "-inf", "0.5"):
            with self.subTest(value):
                with self.assertRaises(ValueError):
                    Pacer(float(value), sleep=lambda _s: None, monotonic=lambda: 0.0)
                with patch("sys.stderr", self.stderr), self.assertRaises(SystemExit) as caught:
                    main(["--targets", str(self.targets), "--user-agent-contact", CONTACT,
                          "--out", str(self.out), "--min-interval", value])
                self.assertEqual(caught.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
