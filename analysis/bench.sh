#!/usr/bin/env bash
# Benchmark ClickHouse local vs Python pur sur M1–M5, de bout en bout (lecture des JSONL + calcul + sortie).
# Usage : CLICKHOUSE_BIN=/chemin/clickhouse analysis/bench.sh <dossier>... ; chaque dossier contient des snapshots *.jsonl.
# Sortie : une ligne TSV par exécution (jeu, outil, run, temps réel en s, RSS max en Mo), puis la comparaison des sorties.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
CH="${CLICKHOUSE_BIN:-clickhouse}"   # même variable que tests/test_sql.py
PY=$(uv python find '>=3.11')
RUNS=${RUNS:-5}
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

measure() {  # $1 = étiquette, la commande suit ; imprime "temps rss_mo"
  local label=$1; shift
  /usr/bin/time -l "$@" > "$TMP/$label.out" 2> "$TMP/$label.time"
  awk '/ real /{t=$1} /maximum resident set size/{r=$1/1048576} END{printf "%.3f\t%.0f\n", t, r}' "$TMP/$label.time"
}

printf "jeu\toutil\trun\ttemps_s\trss_mo\n"
for dir in "$@"; do
  name=$(basename "$dir"); rows=$(cat "$dir"/*.jsonl | wc -l | tr -d ' ')
  for run in $(seq 1 "$RUNS"); do
    printf "%s (%s lignes)\tclickhouse\t%s\t%s\n" "$name" "$rows" "$run" "$(rm -rf "$TMP/chpath"; mkdir "$TMP/chpath"; cd "$dir" && measure "ch-$name" "$CH" local --path "$TMP/chpath" --multiquery --queries-file "$HERE/measures.sql")"
    printf "%s (%s lignes)\tpython\t%s\t%s\n" "$name" "$rows" "$run" "$(measure "py-$name" "$PY" -I "$HERE/measures.py" "$dir")"
  done
  printf "# %s : " "$name" >&2
  "$PY" -I "$HERE/compare.py" "$TMP/ch-$name.out" "$TMP/py-$name.out" >&2 || true
done
# Coût fixe de démarrage, sans données.
for run in $(seq 1 "$RUNS"); do
  printf "démarrage\tclickhouse\t%s\t%s\n" "$run" "$(rm -rf "$TMP/chpath"; mkdir "$TMP/chpath"; measure ch-start "$CH" local --path "$TMP/chpath" --query 'SELECT 1')"
  printf "démarrage\tpython\t%s\t%s\n" "$run" "$(measure py-start "$PY" -I -c 'import json, glob, datetime')"
done
