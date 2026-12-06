#!/usr/bin/env bash
# Insert collector JSON lines into hub.snapshots.
#
# Columns are the question 10 table in REPORT.md:
# repo_type, repo_id, hub_oid, polled_at, author, pipeline_tag, library_name,
# likes, downloads, downloads_all_time, trending_score, created_at, last_modified,
# trending_rank, in_newest.
# The table must already exist. This script only inserts.
#
# Usage: collector/load_clickhouse.sh <file.jsonl-or-directory>
#
# Environment:
#   CLICKHOUSE_HOST       default localhost
#   CLICKHOUSE_PORT       default 9000 (native protocol)
#   CLICKHOUSE_USER       default default
#   CLICKHOUSE_PASSWORD   read by the client from the environment, never put on argv
#   CLICKHOUSE_CLIENT     executable, or "clickhouse" to run "clickhouse client"
#   PYTHON                interpreter for the JSON lines check, default python3 (needs 3.11+)

set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
COLUMNS="repo_type, repo_id, hub_oid, polled_at, author, pipeline_tag, library_name, likes, downloads, downloads_all_time, trending_score, created_at, last_modified, trending_rank, in_newest"

PYTHON=${PYTHON:-python3}
if ! "$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
  echo "$PYTHON is older than Python 3.11; set PYTHON to a 3.11+ interpreter" >&2
  exit 2
fi

if [[ $# -ne 1 ]]; then
  echo "Usage: collector/load_clickhouse.sh <file.jsonl-or-directory>" >&2
  exit 2
fi

target=$1
files=()
if [[ -d "$target" ]]; then
  while IFS= read -r -d '' path; do
    files+=("$path")
  done < <(find "$target" -maxdepth 1 -type f -name '*.jsonl' -print0 | sort -z)
elif [[ -f "$target" ]]; then
  if [[ "$target" != *.jsonl ]]; then
    echo "refusing non-jsonl file: $target" >&2
    exit 2
  fi
  files=("$target")
else
  echo "not a file or directory: $target" >&2
  exit 2
fi

if [[ ${#files[@]} -eq 0 ]]; then
  echo "no JSON lines to load" >&2
  exit 2
fi

ready=()
for file in "${files[@]}"; do
  count=$(PYTHONPATH="$ROOT" "$PYTHON" -m collector.poll --check-jsonl "$file")
  if [[ "$count" == "0" ]]; then
    echo "skipping empty file: $file" >&2
    continue
  fi
  ready+=("$file")
done

if [[ ${#ready[@]} -eq 0 ]]; then
  echo "no rows to insert" >&2
  exit 0
fi

host=${CLICKHOUSE_HOST:-localhost}
port=${CLICKHOUSE_PORT:-9000}
user=${CLICKHOUSE_USER:-default}
if [[ ! "$host" =~ ^[A-Za-z0-9._-]+$ || ! "$port" =~ ^[0-9]+$ || ! "$user" =~ ^[A-Za-z0-9._-]+$ ]]; then
  echo "refusing connection settings" >&2
  exit 2
fi

client=()
if [[ -n "${CLICKHOUSE_CLIENT:-}" ]]; then
  if [[ "$CLICKHOUSE_CLIENT" == "clickhouse" ]]; then
    client=(clickhouse client)
  else
    client=("$CLICKHOUSE_CLIENT")
  fi
elif command -v clickhouse-client >/dev/null 2>&1; then
  client=(clickhouse-client)
elif command -v clickhouse >/dev/null 2>&1; then
  client=(clickhouse client)
else
  echo "clickhouse client not found" >&2
  exit 1
fi

args=(--host "$host" --port "$port" --user "$user")

query="INSERT INTO hub.snapshots (${COLUMNS}) FORMAT JSONEachRow"
for file in "${ready[@]}"; do
  "${client[@]}" "${args[@]}" --query "$query" < "$file"
  echo "inserted ${file}" >&2
done
