#!/usr/bin/env bash
# Benchmark of clickhouse local vs pure Python on M1–M5, end to end (reading the JSONL, computing, printing).
# Usage: CLICKHOUSE_BIN=/path/to/clickhouse analysis/bench.sh <folder>...; each folder holds snapshot *.jsonl files.
# measures.sql reads every *.jsonl in the folder, so measures.py runs with --window all to compare like for like:
# give folders that hold only the polls of one window.
# Output: one TSV line per run (data set, tool, run, wall time in s, max RSS in MiB), then the comparison of the outputs.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
CH="${CLICKHOUSE_BIN:-clickhouse}"   # same variable as tests/test_sql.py
PY=$(uv python find '>=3.11')
RUNS=${RUNS:-5}
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

measure() {  # $1 = label, the command follows; prints "seconds rss_mib"
  local label=$1; shift
  /usr/bin/time -l "$@" > "$TMP/$label.out" 2> "$TMP/$label.time"
  awk '/ real /{t=$1} /maximum resident set size/{r=$1/1048576} END{printf "%.3f\t%.0f\n", t, r}' "$TMP/$label.time"
}

printf "dataset\ttool\trun\twall_s\trss_mib\n"
for dir in "$@"; do
  name=$(basename "$dir"); rows=$(cat "$dir"/*.jsonl | wc -l | tr -d ' ')
  for run in $(seq 1 "$RUNS"); do
    printf "%s (%s rows)\tclickhouse\t%s\t%s\n" "$name" "$rows" "$run" "$(rm -rf "$TMP/chpath"; mkdir "$TMP/chpath"; cd "$dir" && measure "ch-$name" "$CH" local --path "$TMP/chpath" --multiquery --queries-file "$HERE/measures.sql")"
    printf "%s (%s rows)\tpython\t%s\t%s\n" "$name" "$rows" "$run" "$(measure "py-$name" "$PY" -I "$HERE/measures.py" "$dir" --window all)"
  done
  printf "# %s: " "$name" >&2
  "$PY" -I "$HERE/compare.py" "$TMP/ch-$name.out" "$TMP/py-$name.out" >&2 || true
done
# Fixed start-up cost, with no data.
for run in $(seq 1 "$RUNS"); do
  printf "startup\tclickhouse\t%s\t%s\n" "$run" "$(rm -rf "$TMP/chpath"; mkdir "$TMP/chpath"; measure ch-start "$CH" local --path "$TMP/chpath" --query 'SELECT 1')"
  printf "startup\tpython\t%s\t%s\n" "$run" "$(measure py-start "$PY" -I -c 'import json, glob, datetime')"
done
