# Hub signal integrity study

This repository is a feasibility study of public Hugging Face Hub popularity counters: likes, downloads and trending score. It measures what those counters can show from metadata snapshots taken from now on.

This study used AI coding agents. HANDOFF.md is the brief they worked from, EVIDENCE.md logs each step, and REVIEW.md logs the checks.

## Scope

The study is forward-only. It reads public list and detail metadata for trending models and new models, and it stores rows in ClickHouse.

Out of scope:

- a detector, and any named anomaly list
- liker collection, user metadata and follower graphs
- historical backfill

The one named public case in the report is `Open-OSS/privacy-filter`, cited from a third-party write-up. No other account or repo is named as suspicious.

## Status

The pilot ran from 4 to 6 Dec 2026: 24 polls, 48 calls, all HTTP 200 (EVIDENCE E45 to E49). The feasibility decision in [REPORT.md](REPORT.md) is go, with the narrower scope above. Every live run needs an approved contact address in the User-Agent. That approval is a manual gate. The code checks only that the contact looks like an email address, so a placeholder such as `you@example.com` passes.

[EVIDENCE.md](EVIDENCE.md) is the log behind the report. [REVIEW.md](REVIEW.md) records an independent check and how each finding was closed.

## Requirements

- Python 3.11 or later. The collector and the tests use the standard library only, so there is nothing to install.
- For the SQL tests, a `clickhouse` binary, and a ClickHouse server for the shell loop below. CI pins 26.11.4.11.
- For `tools/ci-local.sh`, git and Docker. `gh` only with `POST_STATUS=1`.

## SQL tests

`sql/schema.sql` is the snapshot schema from the report. `sql/queries/` holds the three example queries. `tests/fixture.sql` loads synthetic rows only.

GitHub Actions workflow [`.github/workflows/sql.yml`](.github/workflows/sql.yml) applies the schema, loads the fixture, and runs every query. It runs when those paths change.

Locally, against a ClickHouse server that accepts user `default` and password `ci` on port 9000:

```bash
clickhouse client --host localhost --user default --password ci --multiquery < sql/schema.sql
clickhouse client --host localhost --user default --password ci --multiquery < tests/fixture.sql
for query in sql/queries/*.sql; do
  clickhouse client --host localhost --user default --password ci --multiquery < "$query"
done
```

The workflow uses the same commands. A non-zero ClickHouse exit fails the job. E36 records a local run of these files on ClickHouse 26.12.1.729, a master build. The workflow now pins the 26.11.4.11 release for both the server image and the `clickhouse` binary. It checks the tarball's SHA-256 and fails if either version differs (E40).

Those steps only prove the SQL executes. `tests/test_sql.py` asserts results. Each test starts an empty `clickhouse local`, applies the schema, inserts its own synthetic rows and reads the delta view, the rollup or a query file. The rows cover counters going backwards, missing polls, retried inserts, NULL counters and a repo recreated under the same name. The workflow runs it with the binary it downloads:

```bash
CLICKHOUSE_BIN=/path/to/clickhouse HUB_SQL_REQUIRED=1 python3 -m unittest tests.test_sql -v
```

Without `CLICKHOUSE_BIN` or a `clickhouse` on `PATH`, those tests skip. E38 records a local run on ClickHouse 26.12.1.736. E40 records runs on the 26.11.4.11 release.

## Collector tests

`python3 -m unittest discover -s tests` runs the collector and loader tests. `tests/test_poll.py` replaces the socket constructors with a function that fails the test, and it uses a fake HTTP transport. The loader tests run `collector/load_clickhouse.sh` against a fake client and open no socket. No test calls the Hub. E39 and E40 record local runs.

The code uses `typing.assert_never`, so it needs Python 3.11 or later. E43 ran the suite on Python 3.11.18, where it passed, and on 3.10.22, where it failed to import. CI uses Python 3.12. E40 ran on Python 3.13.5.

## Prose lint

[`.github/workflows/prose.yml`](.github/workflows/prose.yml) runs `tools/unslop_lint.py` on every pull request that changes a Markdown file. The script checks the lines the pull request adds against the rules of the pstack `unslop` skill that a regular expression can decide: AI vocabulary, dashes used as punctuation, curly quotes, emoji, filler and a few stock phrases. It prints each match with its file, line and rule number, and fails the job if there is one. Text in backticks and in code blocks is not checked. Lines that were already there are not checked either, so `EVIDENCE.md` stays append-only. Run it locally with `python3 tools/unslop_lint.py --diff main` or on whole files with `python3 tools/unslop_lint.py README.md`.

## Local CI

When GitHub Actions cannot run, `tools/ci-local.sh` runs the jobs of both workflows on a machine with Docker and the same pins: `python:3.12-slim` for the collector job, and for the SQL job the digest-pinned `clickhouse-server` image plus the release tarball checked against `CLICKHOUSE_TGZ_SHA256`. It prints pass or fail and a log path per job, and exits non-zero if a job failed. `POST_STATUS=1` also sets a `local-ci/<job>` commit status through `gh`, when the token allows it. It runs both jobs regardless of the path filters. E42 records a run.

## Running a poll

The pilot ran from 4 to 6 Dec 2026: 24 polls, 48 calls, all HTTP 200 (EVIDENCE E45 to E49). `analysis/measures.sql` (clickhouse local) and `analysis/measures.py` (standard library only) compute the five aggregate measures from the snapshot files, `analysis/compare.py` checks that the two agree, and `analysis/bench.sh` times them (E48, E49). These are the steps the code supports.

1. `python3 -m collector.poll --targets collector/targets.example --user-agent-contact you@example.com --dry-run` prints the planned GET requests and calls nothing, so a placeholder address is enough here.
2. The same command with `--out data/polls` instead of `--dry-run`, and the approved address instead of the placeholder, runs one poll. It writes `data/polls/snapshots-<stamp>.jsonl` and keeps every response, with its status and headers, under `data/polls/raw-<stamp>/`. `data/` is git-ignored.
3. The raw logs are the call ledger. A run that would take the folder past `CALL_BUDGET` calls is refused with exit 4. The [HANDOFF](HANDOFF.md) section 5 cap was 24; the maintainer raised it once to 48 for an overnight extension of the pilot (E49). The count is per output folder. A live run locks the folder, so a second run started while the first is still running exits 6 instead of sharing the budget. A new `--out` folder, or a deleted `raw-*` folder, starts the count again, so keep one folder for the whole pilot.
4. After an HTTP 429 the poller writes `data/polls/STOP-429` and exits 5. Every later run into the same folder exits 3 until a person reviews and removes that file, even when that 429 used the last call of the budget. A 429 whose body cannot be read still writes the latch. A run into another folder does not see it.
5. A list page shorter than `--limit` prints a warning, and says so when the `Link` header names a next page. The poller does not follow it.
6. `collector/load_clickhouse.sh data/polls` loads the snapshot files into `hub.snapshots`. It reads `CLICKHOUSE_PASSWORD` from the environment and never puts it on the command line.

## Study window

The output folder is the collector's call ledger: the budget, the lock and the `STOP-429` latch all count per folder, so every run goes into the same `data/polls`, later calls included. On 6 Dec 2026 a later enrichment run added a 200-row list poll 9 h after the pilot and a 12-row detail file there. The analyses used to read every snapshot file in the folder, so those two files changed the hunt's results: 15 of the 58 reviewed rows of the E51 review list were no longer flagged, and the hunt refused to rewrite the list.

The fault was in the analyses, not the folder: they took "the files in the folder" as the study window. A folder is a budget unit, and moving later calls to another folder would have split the ledger. The window is now a parameter of the study, versioned in [`analysis/window.py`](analysis/window.py):

- `analysis/measures.py` and `analysis/hunt/hunt.py` read only the polls inside a window. The default is `pilot`, the 24 polls from 2026-12-04 19:35:22Z to 2026-12-06 06:46:48Z. `--window all` reads the whole folder, and `--window START..END` (UTC, either side may be left empty) sets other bounds. Files outside the window are skipped, and the count goes to stderr.
- A file inside the window whose rows are all outside both lists (trending and newest) is a detail file, made of per-repo calls. The run refuses it rather than mixing it with the list polls. A file that crosses a window bound is refused too.
- `analysis/measures.sql` has no window and reads every `*.jsonl` in the folder it runs from. Run it, and `analysis/bench.sh`, on a folder that holds only one window's polls.

A later study period gets its own entry in `WINDOWS`.

The first live poll should be one manual run, checked by hand, because no logged call has sent the 9-key model expand set or `limit=100`. A schedule every 6 hours for 72 hours and a ClickHouse container are not scripted here.

## Licence

MIT. See [LICENSE](LICENSE).
