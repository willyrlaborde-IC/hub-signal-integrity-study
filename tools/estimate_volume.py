"""Estimate snapshot volume from session 1 sample payloads (calls 01 to 07) and planned cadences.

Every output is an estimate from sample payload size and planned cadence, not a pilot measurement.
Prints arithmetic only. Never prints repo ids or authors.

Usage: python3 -I tools/estimate_volume.py [data/calls]
"""
import json
import sys
from pathlib import Path

calls = Path(sys.argv[1] if len(sys.argv) > 1 else "data/calls")


def objects(name):
    body = json.loads((calls / f"{name}.body.json").read_text())
    return body if isinstance(body, list) else [body]


def mean_bytes(objs):
    sizes = [len(json.dumps(o, separators=(",", ":")).encode()) + 1 for o in objs]
    return sum(sizes) / len(sizes), len(sizes)


def extra_bytes(objs, keys):
    sizes = [sum(len(json.dumps({k: o[k]}, separators=(",", ":")).encode()) - 1 for k in keys if k in o) for o in objs]
    return sum(sizes) / len(sizes)


models_author, n_ma = mean_bytes(objects("02-models-trending-expand"))
models_newest, n_mn = mean_bytes(objects("04-models-newest"))
datasets, n_d = mean_bytes(objects("05-datasets-trending"))
spaces, n_s = mean_bytes(objects("07-spaces-trending-valid"))
tag_extra = extra_bytes(objects("01-models-trending-default"), ["pipeline_tag", "library_name"])
model_row = models_author + tag_extra

header_files = sorted(f for f in calls.glob("*.headers") if f.name[:2] in {f"{n:02d}" for n in range(1, 8)})
header_bytes = sum(f.stat().st_size for f in header_files) / len(header_files)

id_lengths = [len(o["id"]) for name in ("02-models-trending-expand", "04-models-newest", "05-datasets-trending", "07-spaces-trending-valid") for o in objects(name)]
mean_id = sum(id_lengths) / len(id_lengths)

print("Sample payloads (session 1, limit=3 each)")
print(f"  model, trending, 7 expand keys incl. author: {models_author:.0f} B/object (n={n_ma})")
print(f"  model, newest, 6 expand keys:                {models_newest:.0f} B/object (n={n_mn})")
print(f"  pipeline_tag + library_name, from default call: +{tag_extra:.0f} B/object (n=3)")
print(f"  => planned model object: {models_author:.0f} + {tag_extra:.0f} = {model_row:.0f} B")
print(f"  dataset, trending, 6 expand keys:            {datasets:.0f} B/object (n={n_d})")
print(f"  Space, trending, 4 expand keys:              {spaces:.0f} B/object (n={n_s})")
print(f"  saved response headers:                      {header_bytes:.0f} B/call (n={len(header_files)})")
print(f"  repo id length:                              {mean_id:.1f} chars (n={len(id_lengths)})")

# Uncompressed in-memory width of one row of hub.snapshots, from ClickHouse fixed type sizes.
# String columns cost their length plus a 1-byte varint length prefix. LowCardinality columns are
# counted as a 4-byte dictionary index, which overstates them for small dictionaries.
fixed = {
    "repo_type Enum8": 1,
    "polled_at DateTime": 4,
    "hub_oid FixedString(24)": 24,
    "likes UInt32": 4,
    "downloads Nullable(UInt64)": 9,
    "downloads_all_time Nullable(UInt64)": 9,
    "trending_score Float64": 8,
    "created_at DateTime64(3)": 8,
    "last_modified Nullable(DateTime64(3))": 9,
    "trending_rank Nullable(UInt16)": 3,
    "in_newest Bool": 1,
    "author, pipeline_tag, library_name LowCardinality": 12,
}
row_width = sum(fixed.values()) + mean_id + 1
print(f"\nUncompressed row width: {sum(fixed.values())} B fixed + {mean_id + 1:.0f} B repo_id = {row_width:.0f} B")

cadences = {
    "pilot (HANDOFF 5): every 6 h, top 100 trending models + newest 100 models": {
        "polls_per_day": 4,
        "lists": [("model", 100, model_row), ("model", 100, model_row)],
    },
    "denser: hourly, top 1000 trending models + newest 100 models + top 100 trending datasets + top 100 trending Spaces": {
        "polls_per_day": 24,
        "lists": [("model", 1000, model_row), ("model", 100, model_row), ("dataset", 100, datasets), ("space", 100, spaces)],
    },
}

PAGE = 100
for name, c in cadences.items():
    rows_poll = sum(n for _, n, _ in c["lists"])
    calls_poll = sum(-(-n // PAGE) for _, n, _ in c["lists"])
    json_poll = sum(n * b for _, n, b in c["lists"]) + calls_poll * header_bytes
    d = c["polls_per_day"]
    print(f"\n{name}")
    print(f"  calls: {calls_poll}/poll x {d} polls/day = {calls_poll * d}/day; x 30 = {calls_poll * d * 30}/month")
    print(f"  rows (upper bound, overlap between lists not removed): {rows_poll}/poll x {d} = {rows_poll * d:,}/day; x 30 = {rows_poll * d * 30:,}/month")
    print(f"  raw JSON + headers: {json_poll / 1e3:.1f} kB/poll x {d} = {json_poll * d / 1e6:.2f} MB/day; x 30 = {json_poll * d * 30 / 1e6:.1f} MB/month")
    print(f"  uncompressed rows: {rows_poll * d:,} x {row_width:.0f} B = {rows_poll * d * row_width / 1e6:.2f} MB/day; x 30 = {rows_poll * d * 30 * row_width / 1e6:.1f} MB/month")
    print(f"  share of anonymous limit if one poll's calls land in one 5-min window: {calls_poll}/500 = {calls_poll / 500:.1%}")
