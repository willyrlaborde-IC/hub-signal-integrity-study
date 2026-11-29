#!/usr/bin/env bash
# Usage: tools/ci-local.sh [test] [sql]
# Runs the jobs of .github/workflows on this machine, for when GitHub Actions
# cannot run. Each job repeats its workflow's steps with the same pins:
#   test  (collector.yml) python:3.12-slim, the version setup-python pins, runs
#         the unittest suite and `bash -n` on the loader.
#   sql   (sql.yml) a service container from the digest-pinned
#         clickhouse-server image, the release tarball checked against
#         CLICKHOUSE_TGZ_SHA256, then the version check, schema, fixture,
#         study queries and tests.test_sql with HUB_SQL_REQUIRED=1, in
#         python:3.12-slim as well.
# Both workflows also run on a path filter; this script runs both jobs always.
# Logs go to $CI_LOCAL_LOGS (default /tmp/ci-local-hub-<commit>). The tarball is
# cached in $CI_LOCAL_CACHE (default ~/.cache/hub-ci-local). Exit 0 only if every
# job passed. With POST_STATUS=1 it also sets a commit status per job, context
# local-ci/<job>, through `gh api`; the commit must be pushed. No call goes to
# Hugging Face: the tests use fakes.
set -uo pipefail
cd "$(dirname "$0")/.." || exit

sha=$(git rev-parse HEAD)
logs=${CI_LOCAL_LOGS:-/tmp/ci-local-hub-${sha:0:7}}
cache=${CI_LOCAL_CACHE:-$HOME/.cache/hub-ci-local}
mkdir -p "$logs" "$cache"
jobs=("$@")
[[ ${#jobs[@]} -gt 0 ]] || jobs=(test sql)
[[ -z $(git status --porcelain --untracked-files=no) ]] || echo "warning: tracked files differ from $sha; the results describe the working tree" >&2

wf_env() { sed -n "s/^  $1: *//p" .github/workflows/sql.yml; }
py=(docker run --rm --user "$(id -u):$(id -g)" -e PYTHONDONTWRITEBYTECODE=1 -v "$PWD:/w" -w /w python:3.12-slim)

job_test() {
  "${py[@]}" python3 --version || return 1
  "${py[@]}" python3 -B -m unittest discover -s tests -v || return 1
  bash -n collector/load_clickhouse.sh
}

job_sql() {
  local version tgz_sha image name tgz rc=0 i ok=
  version=$(wf_env CLICKHOUSE_VERSION)
  tgz_sha=$(wf_env CLICKHOUSE_TGZ_SHA256)
  image=$(sed -n 's/^ *image: *//p' .github/workflows/sql.yml)
  name=hub-ci-local-$$
  echo "service image: $image"
  docker run -d --rm --name "$name" -e CLICKHOUSE_USER=default -e CLICKHOUSE_PASSWORD=ci "$image" >/dev/null || return 1
  for i in $(seq 1 30); do
    if docker exec "$name" clickhouse-client --password ci --query 'SELECT 1' >/dev/null 2>&1; then ok=1; break; fi
    sleep 2
  done
  [[ -n $ok ]] || { echo 'ClickHouse did not become ready'; docker rm -f "$name" >/dev/null; return 1; }
  echo "service ready after $i tries"

  tgz="clickhouse-common-static-${version}-amd64.tgz"
  [[ -s $cache/$tgz ]] || curl -fsSL "https://github.com/ClickHouse/ClickHouse/releases/download/v${version}-stable/${tgz}" -o "$cache/$tgz"
  if ! (cd "$cache" && echo "${tgz_sha}  ${tgz}" | sha256sum -c -); then docker rm -f "$name" >/dev/null; return 1; fi
  local bin_dir
  bin_dir=$(mktemp -d)
  tar -xzf "$cache/$tgz" -C "$bin_dir" "clickhouse-common-static-${version}/usr/bin/clickhouse"
  local ch="$bin_dir/clickhouse-common-static-${version}/usr/bin/clickhouse"
  # The service's ports are not published; the client reaches it on its bridge address.
  local host
  host=$(docker inspect --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$name")
  client() { "$ch" client --host "$host" --user default --password ci "$@"; }

  (
    server=; local_version=
    server=$(client --query 'SELECT version()')
    local_version=$("$ch" local --query 'SELECT version()')
    echo "server ${server}, local ${local_version}"
    test "$server" = "$version" && test "$local_version" = "$version" &&
    echo 'Apply schema' && client --multiquery < sql/schema.sql &&
    echo 'Load synthetic fixture' && client --multiquery < tests/fixture.sql &&
    for query in sql/queries/*.sql; do
      echo "Running ${query}"
      client --multiquery < "$query" || exit 1
    done &&
    echo 'Assert query results on adversarial rows' &&
    docker run --rm --user "$(id -u):$(id -g)" -e PYTHONDONTWRITEBYTECODE=1 -v "$PWD:/w" -v "$ch:/usr/local/bin/clickhouse:ro" -w /w \
      -e CLICKHOUSE_BIN=/usr/local/bin/clickhouse -e HUB_SQL_REQUIRED=1 \
      python:3.12-slim python3 -B -m unittest tests.test_sql -v
  ) || rc=1
  docker rm -f "$name" >/dev/null
  rm -rf "$bin_dir"
  return "$rc"
}

post_status() { # job state
  [[ ${POST_STATUS:-0} == 1 ]] || return 0
  local repo
  repo=$(gh repo view --json nameWithOwner -q .nameWithOwner) || return 1
  gh api "repos/$repo/statuses/$sha" -f state="$2" -f context="local-ci/$1" \
    -f description="tools/ci-local.sh on a local machine, log $logs/$1.log" >/dev/null \
    && echo "status local-ci/$1=$2 posted on ${sha:0:7}"
}

overall=0
for job in "${jobs[@]}"; do
  case $job in test|sql) ;; *) echo "unknown job $job (test, sql)" >&2; exit 2 ;; esac
  start=$(date +%s)
  if { if [[ $job == test ]]; then job_test; else job_sql; fi; } >"$logs/$job.log" 2>&1; then
    state=success
  else
    state=failure; overall=1
  fi
  echo "$job: $state in $(( $(date +%s) - start )) s, log $logs/$job.log"
  post_status "$job" "$state"
done
echo "commit $sha"
exit "$overall"
