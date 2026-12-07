#!/usr/bin/env python3
"""Poll Hub list and per-item metadata and write snapshot JSON lines.

Reads target ids from a file. Builds only models and datasets list URLs and
per-item metadata URLs. Never requests a repo file (no GET or HEAD on a file,
resolver, tree, or liker path).

Usage:
  python3 -m collector.poll --targets collector/targets.example \\
      --user-agent-contact you@example.com --dry-run
  python3 -m collector.poll --targets collector/targets.example \\
      --user-agent-contact you@example.com --out data/polls

Target ids, one per line:
  models:trending, models:newest, datasets:trending, datasets:newest
  models/<namespace>/<name>
  datasets/<namespace>/<name>

--user-agent-contact is required. An empty value refuses to run.
--dry-run prints the planned GET requests and does not call the network.
--enrich adds tags and gated to model lists, and tags, gated and siblings
(file names, a metadata field) to model details (EVIDENCE E53). Models only.
Live runs wait at least one second between requests, wait out a low RateLimit
remainder, and on HTTP 429 back off and stop without writing a partial file.
Every response is saved as it arrives, with its status and headers, under
<out>/raw-<stamp>/. That log is also the call ledger: a run that would take
the folder past CALL_BUDGET calls is refused, and after a 429 the file
<out>/STOP-429 refuses every later run until a person removes it. The latch
is checked before the budget. A live run holds an exclusive lock on <out>, so
a second run into the same folder exits 6 instead of sharing the budget.
"""

from __future__ import annotations

import argparse
import fcntl
import http.client
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, NoReturn, Protocol, TextIO, assert_never
from urllib.parse import parse_qsl, quote, urlsplit

API_ORIGIN = "https://huggingface.co"
MIN_INTERVAL_S = 1.0
LOW_REMAINING = 50
WINDOW_S = 300
MAX_BODY = 2_000_000
DEFAULT_LIMIT = 100
CALL_BUDGET = 98  # 24 in HANDOFF section 5; 48 by the maintainer (E49); 62 for the E51 enrichment (E53); 98 for block C (E61)
STOP_FILE = "STOP-429"
LOCK_FILE = ".poll.lock"
USER_AGENT_PRODUCT = "hub-signal-integrity-study/0.1"

SNAPSHOT_COLUMNS: tuple[str, ...] = (
    "repo_type",
    "repo_id",
    "hub_oid",
    "polled_at",
    "author",
    "pipeline_tag",
    "library_name",
    "likes",
    "downloads",
    "downloads_all_time",
    "trending_score",
    "created_at",
    "last_modified",
    "trending_rank",
    "in_newest",
)

MODEL_EXPAND: tuple[str, ...] = (
    "author",
    "downloads",
    "downloadsAllTime",
    "likes",
    "trendingScore",
    "createdAt",
    "lastModified",
    "pipeline_tag",
    "library_name",
)
# pipeline_tag and library_name are not in the documented dataset expand list (E04).
DATASET_EXPAND: tuple[str, ...] = (
    "author",
    "downloads",
    "downloadsAllTime",
    "likes",
    "trendingScore",
    "createdAt",
    "lastModified",
)
# --enrich only (EVIDENCE E53). Valid model expand values per huggingface_hub
# ExpandModelProperty_T (E04). siblings lists file names from the detail
# endpoint: metadata, not a file request. It is refused on a list URL.
MODEL_ENRICH_LIST_EXPAND: tuple[str, ...] = MODEL_EXPAND + ("tags", "gated")
MODEL_ENRICH_ITEM_EXPAND: tuple[str, ...] = MODEL_EXPAND + ("tags", "gated", "siblings")
ITEM_ONLY_EXPAND = frozenset({"siblings"})
ALLOWED_EXPAND = (
    frozenset(MODEL_EXPAND)
    | frozenset(DATASET_EXPAND)
    | frozenset(MODEL_ENRICH_LIST_EXPAND)
    | frozenset(MODEL_ENRICH_ITEM_EXPAND)
)
ALLOWED_QUERY_KEYS = frozenset({"sort", "direction", "limit", "expand[]"})
FORBIDDEN_SEGMENTS = frozenset({"resolve", "blob", "raw", "tree", "likers", "users"})
_SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}")
_OID = re.compile(r"[0-9a-f]{24}")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_RATE = re.compile(r"r=(\d+);t=(\d+)")
_POLLED_AT = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")
_DATETIME64 = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3}")
_REPO_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}/[A-Za-z0-9][A-Za-z0-9._-]{0,95}")

RepoKind = Literal["models", "datasets"]
ListSort = Literal["trending", "newest"]
RepoType = Literal["model", "dataset"]


class UrlRefused(ValueError):
    """The URL is not a models or datasets metadata request."""


class UrlOpener(Protocol):
    def open(self, request: urllib.request.Request, timeout: float) -> object: ...


@dataclass(frozen=True)
class ListTarget:
    kind: RepoKind
    sort: ListSort


@dataclass(frozen=True)
class ItemTarget:
    kind: RepoKind
    repo_id: str


Target = ListTarget | ItemTarget


@dataclass(frozen=True)
class HttpResponse:
    status: int
    header_items: tuple[tuple[str, str], ...]
    body: bytes
    # Set when the status and headers arrived but the body could not be read.
    # The status still decides what happens next (a 429 must still latch).
    body_error: str | None = None

    def header(self, name: str) -> str | None:
        want = name.lower()
        for key, value in self.header_items:
            if key.lower() == want:
                return value
        return None


@dataclass(frozen=True)
class HubItem:
    repo_id: str
    hub_oid: str
    author: str
    pipeline_tag: str
    library_name: str
    likes: int
    downloads: int | None
    downloads_all_time: int | None
    trending_score: float | None
    created_at: str
    last_modified: str | None


@dataclass(frozen=True)
class SnapshotRow:
    repo_type: RepoType
    repo_id: str
    hub_oid: str
    polled_at: str
    author: str
    pipeline_tag: str
    library_name: str
    likes: int
    downloads: int | None
    downloads_all_time: int | None
    trending_score: float | None
    created_at: str
    last_modified: str | None
    trending_rank: int | None
    in_newest: bool


class Fetch(Protocol):
    def __call__(self, url: str, user_agent: str) -> HttpResponse: ...


class Sleeper(Protocol):
    def __call__(self, seconds: float) -> None: ...


def die(code: int, message: str) -> NoReturn:
    print(message, file=sys.stderr)
    raise SystemExit(code)


def user_agent_for(contact: str) -> str:
    text = contact.strip()
    if text == "":
        raise ValueError("refusing to run: --user-agent-contact is empty")
    if _EMAIL.fullmatch(text) is None:
        raise ValueError("refusing to run: --user-agent-contact must be an email address")
    return f"{USER_AGENT_PRODUCT} (research; contact: {text})"


def _parse_kind(kind: str, lineno: int) -> RepoKind:
    if kind == "models" or kind == "datasets":
        return kind
    raise ValueError(f"line {lineno}: repo type must be models or datasets")


def _parse_sort(sort: str, lineno: int) -> ListSort:
    if sort == "trending" or sort == "newest":
        return sort
    raise ValueError(f"line {lineno}: list sort must be trending or newest")


def _segment(segment: str, lineno: int) -> str:
    if _SEGMENT.fullmatch(segment) is None or ".." in segment:
        raise ValueError(f"line {lineno}: invalid target id")
    if segment.lower() in FORBIDDEN_SEGMENTS:
        raise ValueError(f"line {lineno}: refusing a file or account path")
    return segment


def parse_target(line: str, lineno: int) -> Target:
    if any(ch.isspace() for ch in line) or "%" in line or "\\" in line or "?" in line:
        raise ValueError(f"line {lineno}: invalid target id")
    if "/" in line and ":" in line:
        raise ValueError(f"line {lineno}: invalid target id")
    if ":" in line:
        kind_text, sep, sort_text = line.partition(":")
        if sep != ":" or ":" in sort_text:
            raise ValueError(f"line {lineno}: invalid target id")
        return ListTarget(kind=_parse_kind(kind_text, lineno), sort=_parse_sort(sort_text, lineno))
    parts = line.split("/")
    if len(parts) != 3:
        lowered = {part.lower() for part in parts}
        if lowered & FORBIDDEN_SEGMENTS:
            raise ValueError(f"line {lineno}: refusing a file or account path")
        raise ValueError(
            f"line {lineno}: item id must be models/<namespace>/<name> or datasets/<namespace>/<name>"
        )
    kind = _parse_kind(parts[0], lineno)
    namespace = _segment(parts[1], lineno)
    name = _segment(parts[2], lineno)
    return ItemTarget(kind=kind, repo_id=f"{namespace}/{name}")


def load_targets(path: Path) -> list[Target]:
    text = path.read_text(encoding="utf-8").lstrip("\ufeff")
    targets: list[Target] = []
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        targets.append(parse_target(line, lineno))
    return targets


def repo_type_name(kind: RepoKind) -> RepoType:
    if kind == "models":
        return "model"
    if kind == "datasets":
        return "dataset"
    assert_never(kind)


def expand_for(kind: RepoKind, *, item: bool = False, enrich: bool = False) -> tuple[str, ...]:
    if kind == "models":
        if not enrich:
            return MODEL_EXPAND
        return MODEL_ENRICH_ITEM_EXPAND if item else MODEL_ENRICH_LIST_EXPAND
    if kind == "datasets":
        if enrich:
            raise ValueError("--enrich is defined for models only")
        return DATASET_EXPAND
    assert_never(kind)


def sort_param(sort: ListSort) -> str:
    if sort == "trending":
        return "trendingScore"
    if sort == "newest":
        return "createdAt"
    assert_never(sort)


def _query(pairs: Sequence[tuple[str, str]]) -> str:
    return "&".join(f"{quote(key, safe='[]')}={quote(value, safe='')}" for key, value in pairs)


def assert_metadata_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc != "huggingface.co":
        raise UrlRefused(url)
    if parts.fragment or parts.username or parts.password:
        raise UrlRefused(url)
    segments = [segment for segment in parts.path.split("/") if segment]
    lowered = {segment.lower() for segment in segments}
    if lowered & FORBIDDEN_SEGMENTS or ".." in parts.path:
        raise UrlRefused(url)
    list_path = len(segments) == 2 and segments[0] == "api" and segments[1] in {"models", "datasets"}
    item_path = (
        len(segments) == 4
        and segments[0] == "api"
        and segments[1] in {"models", "datasets"}
        and _SEGMENT.fullmatch(segments[2]) is not None
        and _SEGMENT.fullmatch(segments[3]) is not None
    )
    if not list_path and not item_path:
        raise UrlRefused(url)
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        if key not in ALLOWED_QUERY_KEYS:
            raise UrlRefused(url)
        if key == "sort" and value not in {"trendingScore", "createdAt"}:
            raise UrlRefused(url)
        if key == "direction" and value != "-1":
            raise UrlRefused(url)
        if key == "limit" and (not value.isdigit() or not 1 <= int(value) <= DEFAULT_LIMIT):
            raise UrlRefused(url)
        if key == "expand[]" and value not in ALLOWED_EXPAND:
            raise UrlRefused(url)
        if key == "expand[]" and value in ITEM_ONLY_EXPAND and not item_path:
            raise UrlRefused(url)


def build_url(target: Target, limit: int, *, enrich: bool = False) -> str:
    if isinstance(target, ListTarget):
        pairs: list[tuple[str, str]] = [
            ("sort", sort_param(target.sort)),
            ("direction", "-1"),
            ("limit", str(limit)),
        ]
        pairs.extend(("expand[]", key) for key in expand_for(target.kind, enrich=enrich))
        url = f"{API_ORIGIN}/api/{target.kind}?{_query(pairs)}"
    elif isinstance(target, ItemTarget):
        namespace, name = target.repo_id.split("/", 1)
        pairs = [("expand[]", key) for key in expand_for(target.kind, item=True, enrich=enrich)]
        url = (
            f"{API_ORIGIN}/api/{target.kind}/{quote(namespace, safe='')}/"
            f"{quote(name, safe='')}?{_query(pairs)}"
        )
    else:
        assert_never(target)
    assert_metadata_url(url)
    return url


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # A redirect can leave the metadata allowlist. Refuse every redirect.
        raise UrlRefused(f"refusing redirect {code} to {newurl}")


def default_opener() -> UrlOpener:
    """The opener of live runs: refuses every redirect (tests/test_poll.py pins it)."""
    return urllib.request.build_opener(_NoRedirect)


def _read_limited(stream: object) -> bytes:
    read = getattr(stream, "read", None)
    if not callable(read):
        raise ValueError("response has no body")
    body = read(MAX_BODY + 1)
    if not isinstance(body, bytes):
        raise ValueError("response body is not bytes")
    if len(body) > MAX_BODY:
        raise ValueError(f"response exceeds {MAX_BODY} bytes")
    return body


def _header_items(headers: object) -> tuple[tuple[str, str], ...]:
    if headers is None:
        return ()
    items = getattr(headers, "items", None)
    if not callable(items):
        raise ValueError("response has no headers")
    pairs: list[tuple[str, str]] = []
    for key, value in items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise ValueError("response header is not a string")
        pairs.append((key, value))
    return tuple(pairs)


def _status_of(response: object) -> int:
    status = getattr(response, "status", None)
    if isinstance(status, bool) or not isinstance(status, int):
        raise ValueError("response status is not an integer")
    return status


def _close(response: object) -> None:
    close = getattr(response, "close", None)
    if callable(close):
        close()


def http_get(
    url: str,
    user_agent: str,
    *,
    timeout: float = 30.0,
    opener: UrlOpener | None = None,
) -> HttpResponse:
    assert_metadata_url(url)
    request = urllib.request.Request(
        url,
        method="GET",
        headers={"Accept": "application/json", "User-Agent": user_agent},
    )
    if request.get_method() != "GET":
        raise UrlRefused(url)
    if opener is None:
        opener = default_opener()
    try:
        response = opener.open(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        try:
            header_items = _header_items(exc.headers)
            try:
                body = _read_limited(exc)
            except (TimeoutError, OSError, ValueError, http.client.HTTPException) as body_exc:
                # The status is already known. A body that times out or is too
                # large must not turn a 429 into a generic failure.
                return HttpResponse(status=exc.code, header_items=header_items, body=b"", body_error=str(body_exc))
            return HttpResponse(status=exc.code, header_items=header_items, body=body)
        finally:
            exc.close()
    try:
        return HttpResponse(
            status=_status_of(response),
            header_items=_header_items(getattr(response, "headers", None)),
            body=_read_limited(response),
        )
    finally:
        _close(response)


def parse_rate_limit(value: str | None) -> tuple[int, int] | None:
    if value is None:
        return None
    match = _RATE.search(value)
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2))


def parse_retry_after(value: str | None) -> int | None:
    if value is None:
        return None
    text = value.strip()
    if not text.isdigit():
        return None
    return int(text)


def valid_min_interval(value: float) -> bool:
    # Written as a positive test: every comparison with NaN is false, so
    # `value < MIN_INTERVAL_S` would let NaN through and remove the pause.
    return math.isfinite(value) and value >= MIN_INTERVAL_S


class Pacer:
    def __init__(self, min_interval_s: float, sleep: Sleeper, monotonic: Callable[[], float]) -> None:
        if not valid_min_interval(min_interval_s):
            raise ValueError(f"min interval must be a finite number of at least {MIN_INTERVAL_S} seconds")
        self.min_interval_s = min_interval_s
        self._sleep = sleep
        self._monotonic = monotonic
        self._last: float | None = None
        self._hold_s = 0.0

    def wait(self) -> None:
        delay = self._hold_s
        if self._last is not None:
            elapsed = self._monotonic() - self._last
            gap = self.min_interval_s - elapsed
            if gap > delay:
                delay = gap
        if delay > 0:
            self._sleep(delay)
        self._last = self._monotonic()
        self._hold_s = 0.0

    def observe(self, response: HttpResponse) -> float | None:
        """Return seconds to sleep before stopping when the status is 429."""
        remaining = parse_rate_limit(response.header("ratelimit"))
        if response.status == 429:
            retry = parse_retry_after(response.header("retry-after"))
            if retry is None and remaining is not None:
                retry = remaining[1]
            if retry is None:
                retry = WINDOW_S
            return float(min(retry, WINDOW_S))
        if remaining is not None and remaining[0] <= LOW_REMAINING:
            self._hold_s = float(min(remaining[1], WINDOW_S))
        return None


def format_polled_at(moment: datetime) -> str:
    if moment.tzinfo is None:
        raise ValueError("polled_at is missing a timezone")
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def format_api_time(value: str) -> str:
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError("timestamp is not UTC")
    text = value[:-1]
    if "." in text:
        head, frac = text.split(".", 1)
        if not frac.isdigit():
            raise ValueError("timestamp fraction is not digits")
        frac = (frac + "000")[:3]
    else:
        head, frac = text, "000"
    parsed = datetime.strptime(head, "%Y-%m-%dT%H:%M:%S")
    return parsed.strftime("%Y-%m-%d %H:%M:%S.") + frac


def _as_object(value: object, what: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"{what} is not an object")
    out: dict[str, object] = {}
    for key, item in value.items():
        if not isinstance(key, str):
            raise ValueError(f"{what} has a non-string key")
        out[key] = item
    return out


def _expect_int(value: object, key: str, upper: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{key} is not an integer")
    if value < 0 or value > upper:
        raise ValueError(f"{key} is out of range")
    return value


def _optional_int(obj: dict[str, object], key: str, upper: int) -> int | None:
    if key not in obj or obj[key] is None:
        return None
    return _expect_int(obj[key], key, upper)


def _optional_score(value: object, key: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{key} is not a number")
    score = float(value)
    if score != score or score in {float("inf"), float("-inf")}:
        raise ValueError(f"{key} is not finite")
    return score


def _label(obj: dict[str, object], key: str, default: str) -> str:
    if key not in obj or obj[key] is None:
        return default
    value = obj[key]
    if not isinstance(value, str):
        raise ValueError(f"{key} is not a string")
    if len(value) > 200 or any(ord(ch) < 32 for ch in value):
        raise ValueError(f"{key} is not a usable label")
    return value


def parse_hub_item(value: object) -> HubItem:
    obj = _as_object(value, "item")
    repo_id = obj.get("id")
    hub_oid = obj.get("_id")
    if not isinstance(repo_id, str) or _REPO_ID.fullmatch(repo_id) is None or ".." in repo_id:
        raise ValueError("item id is not a namespace/name id")
    if not isinstance(hub_oid, str) or _OID.fullmatch(hub_oid) is None:
        raise ValueError("item _id is not 24 hex characters")
    created = obj.get("createdAt")
    if not isinstance(created, str):
        raise ValueError("item createdAt is missing")
    likes = _expect_int(obj.get("likes"), "likes", 2**32 - 1)
    trending = _optional_score(obj.get("trendingScore"), "trendingScore")
    last_modified = obj.get("lastModified")
    if last_modified is not None and not isinstance(last_modified, str):
        raise ValueError("lastModified is not a string")
    author = _label(obj, "author", repo_id.split("/", 1)[0])
    return HubItem(
        repo_id=repo_id,
        hub_oid=hub_oid,
        author=author,
        pipeline_tag=_label(obj, "pipeline_tag", ""),
        library_name=_label(obj, "library_name", ""),
        likes=likes,
        downloads=_optional_int(obj, "downloads", 2**64 - 1),
        downloads_all_time=_optional_int(obj, "downloadsAllTime", 2**64 - 1),
        trending_score=trending,
        created_at=format_api_time(created),
        last_modified=None if last_modified is None else format_api_time(last_modified),
    )


def parse_api_payload(body: bytes) -> list[HubItem]:
    try:
        decoded = body.decode("utf-8")
        value = json.loads(decoded)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("response is not JSON") from exc
    if isinstance(value, dict):
        raw_items: list[object] = [value]
    elif isinstance(value, list):
        raw_items = list(value)
    else:
        raise ValueError("response is not a list or object")
    return [parse_hub_item(item) for item in raw_items]


def _check_clock(text: str, pattern: re.Pattern[str], layout: str, key: str) -> str:
    if pattern.fullmatch(text) is None:
        raise ValueError(f"{key} has the wrong format")
    datetime.strptime(text, layout)
    return text


def snapshot_json(row: SnapshotRow) -> str:
    payload: dict[str, object] = {
        "repo_type": row.repo_type,
        "repo_id": row.repo_id,
        "hub_oid": row.hub_oid,
        "polled_at": row.polled_at,
        "author": row.author,
        "pipeline_tag": row.pipeline_tag,
        "library_name": row.library_name,
        "likes": row.likes,
        "downloads": row.downloads,
        "downloads_all_time": row.downloads_all_time,
        "trending_score": row.trending_score,
        "created_at": row.created_at,
        "last_modified": row.last_modified,
        "trending_rank": row.trending_rank,
        "in_newest": row.in_newest,
    }
    ordered = {key: payload[key] for key in SNAPSHOT_COLUMNS}
    return json.dumps(ordered, ensure_ascii=True, allow_nan=False, separators=(",", ":"))


def parse_snapshot_line(line: str) -> SnapshotRow:
    try:
        value = json.loads(line)
    except json.JSONDecodeError as exc:
        raise ValueError("line is not JSON") from exc
    obj = _as_object(value, "line")
    if set(obj) != set(SNAPSHOT_COLUMNS):
        raise ValueError("line keys do not match hub.snapshots columns")
    repo_type = obj["repo_type"]
    if repo_type != "model" and repo_type != "dataset":
        raise ValueError("repo_type must be model or dataset")
    repo_id = obj["repo_id"]
    hub_oid = obj["hub_oid"]
    if not isinstance(repo_id, str) or _REPO_ID.fullmatch(repo_id) is None:
        raise ValueError("repo_id is not a namespace/name id")
    if not isinstance(hub_oid, str) or _OID.fullmatch(hub_oid) is None:
        raise ValueError("hub_oid is not 24 hex characters")
    polled_at = obj["polled_at"]
    created_at = obj["created_at"]
    if not isinstance(polled_at, str) or not isinstance(created_at, str):
        raise ValueError("timestamps must be strings")
    author = obj["author"]
    pipeline_tag = obj["pipeline_tag"]
    library_name = obj["library_name"]
    for key, label in (
        ("author", author),
        ("pipeline_tag", pipeline_tag),
        ("library_name", library_name),
    ):
        if not isinstance(label, str) or len(label) > 200 or any(ord(ch) < 32 for ch in label):
            raise ValueError(f"{key} is not a usable label")
    likes = _expect_int(obj["likes"], "likes", 2**32 - 1)
    downloads = obj["downloads"] if obj["downloads"] is not None else None
    if downloads is not None:
        downloads = _expect_int(downloads, "downloads", 2**64 - 1)
    downloads_all_time = obj["downloads_all_time"] if obj["downloads_all_time"] is not None else None
    if downloads_all_time is not None:
        downloads_all_time = _expect_int(downloads_all_time, "downloads_all_time", 2**64 - 1)
    trending_score = _optional_score(obj["trending_score"], "trending_score")
    last_modified = obj["last_modified"]
    if last_modified is not None:
        if not isinstance(last_modified, str):
            raise ValueError("last_modified has the wrong format")
        last_modified = _check_clock(last_modified, _DATETIME64, "%Y-%m-%d %H:%M:%S.%f", "last_modified")
    rank = obj["trending_rank"]
    if rank is not None:
        rank = _expect_int(rank, "trending_rank", 2**16 - 1)
        if rank < 1:
            raise ValueError("trending_rank is out of range")
    in_newest = obj["in_newest"]
    if not isinstance(in_newest, bool):
        raise ValueError("in_newest must be a boolean")
    return SnapshotRow(
        repo_type=repo_type,
        repo_id=repo_id,
        hub_oid=hub_oid,
        polled_at=_check_clock(polled_at, _POLLED_AT, "%Y-%m-%d %H:%M:%S", "polled_at"),
        author=author,
        pipeline_tag=pipeline_tag,
        library_name=library_name,
        likes=likes,
        downloads=downloads,
        downloads_all_time=downloads_all_time,
        trending_score=trending_score,
        created_at=_check_clock(created_at, _DATETIME64, "%Y-%m-%d %H:%M:%S.%f", "created_at"),
        last_modified=last_modified,
        trending_rank=rank,
        in_newest=in_newest,
    )


def validate_jsonl_file(path: Path) -> int:
    text = path.read_text(encoding="utf-8")
    count = 0
    for lineno, raw in enumerate(text.splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            parse_snapshot_line(raw)
        except ValueError as exc:
            raise ValueError(f"{path}:{lineno}: {exc}") from exc
        count += 1
    return count


def merge_rows(old: SnapshotRow, new: SnapshotRow) -> SnapshotRow:
    if old.hub_oid != new.hub_oid:
        raise ValueError("hub_oid changed for a repo seen twice in one poll")
    rank = old.trending_rank
    if new.trending_rank is not None and (rank is None or new.trending_rank < rank):
        rank = new.trending_rank
    return SnapshotRow(
        repo_type=new.repo_type,
        repo_id=new.repo_id,
        hub_oid=new.hub_oid,
        polled_at=new.polled_at,
        author=new.author,
        pipeline_tag=new.pipeline_tag or old.pipeline_tag,
        library_name=new.library_name or old.library_name,
        likes=new.likes,
        downloads=new.downloads if new.downloads is not None else old.downloads,
        downloads_all_time=new.downloads_all_time if new.downloads_all_time is not None else old.downloads_all_time,
        trending_score=new.trending_score if new.trending_score is not None else old.trending_score,
        created_at=new.created_at,
        last_modified=new.last_modified if new.last_modified is not None else old.last_modified,
        trending_rank=rank,
        in_newest=old.in_newest or new.in_newest,
    )


def row_from_item(
    kind: RepoKind,
    item: HubItem,
    polled_at: str,
    *,
    trending_rank: int | None,
    in_newest: bool,
) -> SnapshotRow:
    return SnapshotRow(
        repo_type=repo_type_name(kind),
        repo_id=item.repo_id,
        hub_oid=item.hub_oid,
        polled_at=polled_at,
        author=item.author,
        pipeline_tag=item.pipeline_tag,
        library_name=item.library_name,
        likes=item.likes,
        downloads=item.downloads,
        downloads_all_time=item.downloads_all_time,
        trending_score=item.trending_score,
        created_at=item.created_at,
        last_modified=item.last_modified,
        trending_rank=trending_rank,
        in_newest=in_newest,
    )


class PollTable:
    def __init__(self) -> None:
        self._order: list[tuple[str, str]] = []
        self._rows: dict[tuple[str, str], SnapshotRow] = {}

    def add(self, row: SnapshotRow) -> None:
        key = (row.repo_type, row.repo_id)
        current = self._rows.get(key)
        if current is None:
            self._order.append(key)
            self._rows[key] = row
            return
        self._rows[key] = merge_rows(current, row)

    def rows(self) -> list[SnapshotRow]:
        return [self._rows[key] for key in self._order]


def absorb(table: PollTable, target: Target, body: bytes, polled_at: str, limit: int) -> int:
    """Add the response's rows to the table and return how many items it held."""
    items = parse_api_payload(body)
    if len(items) > limit:
        raise ValueError("response has more items than limit")
    if isinstance(target, ItemTarget):
        if len(items) != 1 or items[0].repo_id != target.repo_id:
            raise ValueError("detail id does not match the target id")
        table.add(row_from_item(target.kind, items[0], polled_at, trending_rank=None, in_newest=False))
        return 1
    if isinstance(target, ListTarget):
        newest = target.sort == "newest"
        for index, item in enumerate(items, start=1):
            rank = index if target.sort == "trending" else None
            table.add(row_from_item(target.kind, item, polled_at, trending_rank=rank, in_newest=newest))
        return len(items)
    assert_never(target)


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


class RawLog:
    """Each request of one poll, saved before parsing: index.jsonl plus one body file per response."""

    def __init__(self, out_dir: Path, moment: datetime) -> None:
        self.folder = out_dir / f"raw-{_stamp(moment)}"
        self.folder.mkdir(parents=True)
        self._count = 0

    def _append(self, entry: dict[str, object]) -> None:
        with (self.folder / "index.jsonl").open("a", encoding="utf-8") as index:
            index.write(json.dumps(entry, ensure_ascii=True, separators=(",", ":")) + "\n")

    def response(self, url: str, response: HttpResponse) -> None:
        self._count += 1
        name = f"{self._count:03d}.body"
        (self.folder / name).write_bytes(response.body)
        self._append(
            {
                "n": self._count,
                "url": url,
                "status": response.status,
                "headers": [list(pair) for pair in response.header_items],
                "bytes": len(response.body),
                "body": name,
                **({"body_error": response.body_error} if response.body_error is not None else {}),
            }
        )

    def failure(self, url: str, error: str) -> None:
        self._count += 1
        self._append({"n": self._count, "url": url, "status": None, "error": error})


def calls_used(out_dir: Path) -> int:
    return sum(
        len(index.read_text(encoding="utf-8").splitlines()) for index in out_dir.glob("raw-*/index.jsonl")
    )


def _target_label(target: Target) -> str:
    if isinstance(target, ListTarget):
        return f"{target.kind}:{target.sort}"
    if isinstance(target, ItemTarget):
        return f"{target.kind}/{target.repo_id}"
    assert_never(target)


def write_jsonl(out_dir: Path, moment: datetime, rows: Sequence[SnapshotRow]) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"snapshots-{_stamp(moment)}.jsonl"
    payload = "".join(snapshot_json(row) + "\n" for row in rows).encode("ascii")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        view = payload
        while view:
            written = os.write(fd, view)
            if written <= 0:
                raise OSError("short write while saving snapshot rows")
            view = view[written:]
    except OSError:
        os.close(fd)
        os.unlink(path)
        raise
    os.close(fd)
    return path


def run(
    targets: Sequence[Target],
    *,
    user_agent: str,
    out_dir: Path,
    dry_run: bool,
    limit: int,
    min_interval_s: float,
    fetch: Fetch,
    sleep: Sleeper,
    monotonic: Callable[[], float],
    clock: Callable[[], datetime],
    stdout: TextIO,
    call_budget: int = CALL_BUDGET,
    enrich: bool = False,
) -> int:
    urls = [build_url(target, limit, enrich=enrich) for target in targets]
    if dry_run:
        used = calls_used(out_dir)
        if used + len(urls) > call_budget:
            print(f"refusing to run: call budget {call_budget}, {used} used, this poll needs {len(urls)}", file=sys.stderr)
            return 4
        for url in urls:
            print(f"GET {url}", file=stdout)
        return 0
    out_dir.mkdir(parents=True, exist_ok=True)
    # One live run per folder. The ledger is read once below, so a second run
    # that read it at the same time could pass the budget check too (E46).
    with (out_dir / LOCK_FILE).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(f"refusing to run: another poll is running into {out_dir}", file=sys.stderr)
            return 6
        return _run_locked(
            targets,
            urls,
            user_agent=user_agent,
            out_dir=out_dir,
            limit=limit,
            min_interval_s=min_interval_s,
            fetch=fetch,
            sleep=sleep,
            monotonic=monotonic,
            clock=clock,
            call_budget=call_budget,
        )


def _run_locked(
    targets: Sequence[Target],
    urls: Sequence[str],
    *,
    user_agent: str,
    out_dir: Path,
    limit: int,
    min_interval_s: float,
    fetch: Fetch,
    sleep: Sleeper,
    monotonic: Callable[[], float],
    clock: Callable[[], datetime],
    call_budget: int,
) -> int:
    # The 429 latch comes first: when a 429 used the last call of the budget,
    # the person must still see the request to review it (README step 4).
    stop = out_dir / STOP_FILE
    if stop.exists():
        print(f"refusing to run: an earlier poll got HTTP 429; review and remove {stop}", file=sys.stderr)
        return 3
    used = calls_used(out_dir)
    if used + len(urls) > call_budget:
        print(f"refusing to run: call budget {call_budget}, {used} used, this poll needs {len(urls)}", file=sys.stderr)
        return 4
    moment = clock()
    polled_at = format_polled_at(moment)
    try:
        raw = RawLog(out_dir, moment)
    except FileExistsError:
        print("refusing to overwrite an existing poll folder", file=sys.stderr)
        return 1
    table = PollTable()
    pacer = Pacer(min_interval_s, sleep, monotonic)
    for target, url in zip(targets, urls, strict=True):
        pacer.wait()
        try:
            response = fetch(url, user_agent)
        except UrlRefused as exc:
            raw.failure(url, f"refused: {exc}")
            print(f"refusing URL: {exc}", file=sys.stderr)
            return 2
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, http.client.HTTPException) as exc:
            raw.failure(url, str(exc))
            print(f"request failed: {exc}", file=sys.stderr)
            return 1
        raw.response(url, response)
        backoff = pacer.observe(response)
        if backoff is not None:
            stop.write_text(f"{polled_at}\tHTTP 429\t{url}\n", encoding="utf-8")
            if backoff > 0:
                sleep(backoff)
            print("HTTP 429; backed off and stopped", file=sys.stderr)
            return 5
        if response.status != 200:
            print(f"HTTP {response.status}", file=sys.stderr)
            return 1
        try:
            count = absorb(table, target, response.body, polled_at, limit)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        if isinstance(target, ListTarget) and count < limit:
            link = response.header("link") or ""
            more = "; Link names a next page, next page not fetched" if 'rel="next"' in link else ""
            print(f"short page: {count} of {limit} items for {_target_label(target)}{more}", file=sys.stderr)
    try:
        path = write_jsonl(out_dir, moment, table.rows())
    except FileExistsError:
        print("refusing to overwrite an existing snapshot file", file=sys.stderr)
        return 1
    print(f"wrote {len(table.rows())} rows to {path}", file=sys.stderr)
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Poll Hub metadata and write snapshot JSON lines.")
    parser.add_argument("--targets", type=Path, help="File of target ids, one per line.")
    parser.add_argument("--out", type=Path, default=Path("data/polls"), help="Folder for JSON lines.")
    parser.add_argument("--user-agent-contact", default="", help="Contact email for the User-Agent.")
    parser.add_argument("--dry-run", action="store_true", help="Print planned GET requests and exit.")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="Page size, from 1 to 100.")
    parser.add_argument("--min-interval", type=float, default=MIN_INTERVAL_S, help="Seconds between requests.")
    parser.add_argument(
        "--enrich",
        action="store_true",
        help="Models only: add tags and gated to lists, tags, gated and siblings to details (E53).",
    )
    parser.add_argument("--check-jsonl", type=Path, help="Validate a JSON lines file and exit.")
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    parser = _build_parser()
    args = parser.parse_args(None if argv is None else list(argv))
    if args.check_jsonl is not None:
        if args.targets is not None or args.dry_run or args.enrich:
            die(2, "--check-jsonl does not take poll flags")
        try:
            count = validate_jsonl_file(args.check_jsonl)
        except (OSError, ValueError) as exc:
            die(2, str(exc))
        print(count)
        return
    if args.targets is None:
        die(2, "refusing to run: --targets is required")
    try:
        user_agent = user_agent_for(args.user_agent_contact)
    except ValueError as exc:
        die(2, str(exc))
    if args.limit < 1 or args.limit > DEFAULT_LIMIT:
        die(2, "--limit must be from 1 to 100")
    if not valid_min_interval(args.min_interval):
        die(2, f"--min-interval must be a finite number of at least {MIN_INTERVAL_S} seconds")
    try:
        targets = load_targets(args.targets)
    except (OSError, ValueError) as exc:
        die(2, str(exc))
    if not targets:
        die(2, "target file has no ids")
    if args.enrich and any(target.kind != "models" for target in targets):
        die(2, "refusing to run: --enrich is defined for models only")
    code = run(
        targets,
        user_agent=user_agent,
        out_dir=args.out,
        dry_run=args.dry_run,
        limit=args.limit,
        min_interval_s=args.min_interval,
        fetch=http_get,
        sleep=time.sleep,
        monotonic=time.monotonic,
        clock=lambda: datetime.now(timezone.utc),
        stdout=sys.stdout,
        enrich=args.enrich,
    )
    if code != 0:
        raise SystemExit(code)


if __name__ == "__main__":
    main()
