-- M1–M5, aggregates only (no repo_id or author in the output).
-- Run from the snapshots folder: `clickhouse local --multiquery < measures.sql`.
-- Reads the pilot polls only (polled_at up to 2026-12-06 06:46:48 UTC, E56).
-- Output: one JSON line per value {"m","k","v"}; v rounded to 4 decimals.
-- Choices shared with measures.py, so that the two outputs compare value for value:
--   * exact medians and quantiles, linear interpolation (quantileExactInclusive);
--   * a "pair" is the same repo (repo_type, hub_oid) in two consecutive global polls;
--   * ages in elapsed seconds, except M3b, which keeps age_h from the hub.deltas view (hour boundaries crossed);
--   * any group of fewer than 10 repos is dropped.

DROP DATABASE IF EXISTS hub SYNC;
CREATE DATABASE hub;
CREATE TABLE hub.snapshots
(
    repo_type          Enum8('model' = 1, 'dataset' = 2, 'space' = 3),
    repo_id            String,
    hub_oid            FixedString(24),
    polled_at          DateTime('UTC'),
    author             LowCardinality(String),
    pipeline_tag       LowCardinality(String),
    library_name       LowCardinality(String),
    likes              UInt32,
    downloads          Nullable(UInt64),
    downloads_all_time Nullable(UInt64),
    trending_score     Nullable(Float64),
    created_at         DateTime64(3, 'UTC'),
    last_modified      Nullable(DateTime64(3, 'UTC')),
    trending_rank      Nullable(UInt16),
    in_newest          Bool
)
ENGINE = MergeTree ORDER BY (repo_type, repo_id, polled_at);

CREATE VIEW hub.deltas AS
SELECT
    repo_type, repo_id, hub_oid, polled_at, pipeline_tag, library_name, created_at,
    likes - lagInFrame(toNullable(likes)) OVER w                          AS d_likes,
    downloads_all_time - lagInFrame(downloads_all_time) OVER w            AS d_downloads_all_time,
    dateDiff('second', lagInFrame(toNullable(polled_at)) OVER w, polled_at) AS dt_s,
    dateDiff('hour', created_at, polled_at)                               AS age_h
FROM hub.snapshots
WINDOW w AS (PARTITION BY repo_type, hub_oid ORDER BY polled_at
             ROWS BETWEEN 1 PRECEDING AND CURRENT ROW);

INSERT INTO hub.snapshots
SELECT repo_type, repo_id, hub_oid, polled_at, author, pipeline_tag, library_name, likes, downloads,
       downloads_all_time, trending_score, created_at, last_modified, trending_rank, in_newest
FROM file('*.jsonl', JSONEachRow,
  'repo_type String, repo_id String, hub_oid String, polled_at DateTime(\'UTC\'), author String,
   pipeline_tag String, library_name String, likes UInt32, downloads Nullable(UInt64),
   downloads_all_time Nullable(UInt64), trending_score Nullable(Float64), created_at DateTime64(3, \'UTC\'),
   last_modified Nullable(DateTime64(3, \'UTC\')), trending_rank Nullable(UInt16), in_newest Bool')
-- Only the 24 pilot polls (E56): the enrichment polls of E54-E55 share the folder.
-- Same bound as PILOT_LAST_POLL in measures.py and analysis/hunt/common.py.
WHERE polled_at <= toDateTime('2026-12-06 06:46:48', 'UTC');

CREATE TEMPORARY TABLE polls AS
SELECT polled_at, row_number() OVER (ORDER BY polled_at) AS idx
FROM (SELECT DISTINCT polled_at FROM hub.snapshots);

CREATE TEMPORARY TABLE pairs AS
SELECT
    a.repo_type AS repo_type,
    round(dateDiff('second', a.polled_at, b.polled_at) / 60) AS gap_min,
    multiIf(gap_min < 45, '~30 min', gap_min <= 150, '~2 h', '~9 h') AS gap,
    a.likes != b.likes AS ch_likes,
    coalesce(toString(a.downloads), '-') != coalesce(toString(b.downloads), '-') AS ch_downloads,
    coalesce(toString(a.downloads_all_time), '-') != coalesce(toString(b.downloads_all_time), '-') AS ch_dlat,
    coalesce(toString(a.trending_score), '-') != coalesce(toString(b.trending_score), '-') AS ch_trending,
    a.downloads_all_time IS NOT NULL AND b.downloads_all_time IS NOT NULL AS dlat_both,
    b.downloads_all_time < a.downloads_all_time AS dlat_down
FROM (SELECT s.*, p.idx FROM hub.snapshots AS s INNER JOIN polls AS p USING (polled_at)) AS a
INNER JOIN (SELECT s.*, p.idx FROM hub.snapshots AS s INNER JOIN polls AS p USING (polled_at)) AS b
    ON a.repo_type = b.repo_type AND a.hub_oid = b.hub_oid AND b.idx = a.idx + 1;

-- M1: share of pairs in which each counter changed, by gap between polls.
SELECT 'M1' AS m, concat(gap, '|', k) AS k, round(v, 4) AS v FROM (
    SELECT gap, count() AS n,
           [('pairs', toFloat64(n)), ('likes', avg(ch_likes)), ('downloads', avg(ch_downloads)),
            ('downloadsAllTime', avg(ch_dlat)), ('trendingScore', avg(ch_trending))] AS kv
    FROM pairs GROUP BY gap HAVING n >= 10
) ARRAY JOIN kv.1 AS k, kv.2 AS v
ORDER BY k FORMAT JSONEachRow;

-- M2: share of the trending top 100 created less than 7 days ago; new entrants between polls.
WITH per_poll AS (
    SELECT polled_at, count() AS n_top,
           countIf(dateDiff('second', created_at, polled_at) < 168 * 3600) / n_top AS recent_share
    FROM hub.snapshots WHERE trending_rank IS NOT NULL GROUP BY polled_at
),
top AS (
    SELECT s.repo_type, s.hub_oid, p.idx, s.polled_at
    FROM hub.snapshots AS s INNER JOIN polls AS p USING (polled_at) WHERE s.trending_rank IS NOT NULL
),
entrants AS (
    SELECT cur.idx AS idx, cur.polled_at AS polled_at, countIf(prev.hub_oid = '') AS new_in
    FROM top AS cur
    LEFT JOIN top AS prev ON prev.repo_type = cur.repo_type AND prev.hub_oid = cur.hub_oid AND prev.idx = cur.idx - 1
    WHERE cur.idx > 1 GROUP BY cur.idx, cur.polled_at
),
span AS (SELECT dateDiff('second', min(polled_at), max(polled_at)) / 3600 AS hours FROM polls)
SELECT 'M2' AS m, k, round(v, 4) AS v FROM (
    SELECT [('recent_share_mean', (SELECT avg(recent_share) FROM per_poll)),
            ('recent_share_min', (SELECT min(recent_share) FROM per_poll)),
            ('recent_share_max', (SELECT max(recent_share) FROM per_poll)),
            ('entrants_total', toFloat64((SELECT sum(new_in) FROM entrants))),
            ('entrants_per_day', (SELECT sum(new_in) FROM entrants) / (SELECT hours FROM span) * 24)] AS kv
) ARRAY JOIN kv.1 AS k, kv.2 AS v
ORDER BY k FORMAT JSONEachRow;

-- M3a: likes per hour since creation (each repo's last poll), p50/p90/p99 by age bucket.
WITH last AS (
    SELECT repo_type, hub_oid,
           argMax(likes, polled_at) AS likes_last,
           argMax(dateDiff('second', created_at, polled_at), polled_at) AS age_s,
           any(created_at) AS created
    FROM hub.snapshots GROUP BY repo_type, hub_oid
)
SELECT 'M3a' AS m, concat(bucket, '|', k) AS k, round(v, 4) AS v FROM (
    SELECT multiIf(age_s < 48 * 3600, '0-2d', age_s < 168 * 3600, '2-7d', age_s < 720 * 3600, '7-30d', '30d+') AS bucket,
           count() AS n,
           quantilesExactInclusive(0.5, 0.9, 0.99)(likes_last / greatest(age_s / 3600, 1)) AS q,
           [('n', toFloat64(n)), ('p50', q[1]), ('p90', q[2]), ('p99', q[3])] AS kv
    FROM last
    WHERE created > toDateTime64('2022-03-02 23:29:04', 3, 'UTC')
    GROUP BY bucket HAVING n >= 10
) ARRAY JOIN kv.1 AS k, kv.2 AS v
ORDER BY k FORMAT JSONEachRow;

-- M3b: the logic of query 12a (peers by day, pipeline_tag and age bucket), as counts: repos scored, robust z > 5.
WITH
    per_repo AS (
        SELECT toDate(polled_at) AS day, repo_type, repo_id,
               argMax(pipeline_tag, polled_at) AS pipeline_tag,
               min(age_h) AS first_age_h,
               multiIf(first_age_h < 48, '0-2d', first_age_h < 168, '2-7d', first_age_h < 720, '7-30d', '30d+') AS age_bucket,
               sum(d_likes) / (sum(dt_s) / 3600) AS likes_per_h
        FROM hub.deltas
        WHERE d_likes IS NOT NULL AND dt_s > 0
          AND created_at > toDateTime64('2022-03-02 23:29:04', 3, 'UTC')
        GROUP BY day, repo_type, repo_id
    ),
    peers AS (
        SELECT day, repo_type, pipeline_tag, age_bucket,
               quantileExactInclusive(0.5)(likes_per_h) AS med, count() AS n
        FROM per_repo GROUP BY day, repo_type, pipeline_tag, age_bucket
    ),
    mad AS (
        SELECT r.day AS day, r.repo_type AS repo_type, r.pipeline_tag AS pipeline_tag, r.age_bucket AS age_bucket,
               quantileExactInclusive(0.5)(abs(r.likes_per_h - p.med)) AS mad,
               avg(abs(r.likes_per_h - p.med)) AS meanad
        FROM per_repo AS r
        INNER JOIN peers AS p
            ON r.day = p.day AND r.repo_type = p.repo_type
           AND r.pipeline_tag = p.pipeline_tag AND r.age_bucket = p.age_bucket
        GROUP BY r.day, r.repo_type, r.pipeline_tag, r.age_bucket
    ),
    scored AS (
        SELECT r.day AS day,
               (r.likes_per_h - p.med) / nullIf(if(m.mad > 0, 1.4826 * m.mad, 1.2533 * m.meanad), 0) AS robust_z
        FROM per_repo AS r
        INNER JOIN peers AS p
            ON r.day = p.day AND r.repo_type = p.repo_type
           AND r.pipeline_tag = p.pipeline_tag AND r.age_bucket = p.age_bucket
        INNER JOIN mad AS m
            ON r.day = m.day AND r.repo_type = m.repo_type
           AND r.pipeline_tag = m.pipeline_tag AND r.age_bucket = m.age_bucket
        WHERE p.n >= 10
    )
SELECT 'M3b' AS m, concat(toString(day), '|', k) AS k, round(v, 4) AS v FROM (
    SELECT day, [('scored', toFloat64(count())), ('z_gt_5', toFloat64(countIf(robust_z > 5)))] AS kv
    FROM scored GROUP BY day
) ARRAY JOIN kv.1 AS k, kv.2 AS v
ORDER BY k FORMAT JSONEachRow;

-- M4: creation rate, on each poll of the "newest" list: n / span between min and max createdAt.
WITH per_poll AS (
    SELECT polled_at, count() AS n,
           dateDiff('millisecond', min(created_at), max(created_at)) / 1000 AS span_s,
           n / (span_s / 3600) AS per_hour
    FROM hub.snapshots WHERE in_newest GROUP BY polled_at
)
SELECT 'M4' AS m, k, round(v, 4) AS v FROM (
    SELECT [('per_hour_median', quantileExactInclusive(0.5)(per_hour)), ('per_hour_min', min(per_hour)),
            ('per_hour_max', max(per_hour)), ('span_min_median', quantileExactInclusive(0.5)(span_s) / 60)] AS kv
    FROM per_poll
) ARRAY JOIN kv.1 AS k, kv.2 AS v
ORDER BY k FORMAT JSONEachRow;

-- M5: quality of the public data.
SELECT 'M5' AS m, k, round(v, 4) AS v FROM (
    SELECT [('dlat_pairs', toFloat64((SELECT countIf(dlat_both) FROM pairs))),
            ('dlat_negative', toFloat64((SELECT countIf(dlat_both AND dlat_down) FROM pairs))),
            ('young_rows', toFloat64((SELECT countIf(dateDiff('second', created_at, polled_at) < 48 * 3600) FROM hub.snapshots))),
            ('young_trending_zero_or_null_share',
                (SELECT countIf(dateDiff('second', created_at, polled_at) < 48 * 3600 AND coalesce(trending_score, 0) = 0)
                      / countIf(dateDiff('second', created_at, polled_at) < 48 * 3600) FROM hub.snapshots)),
            ('repos', toFloat64((SELECT uniqExact(repo_type, hub_oid) FROM hub.snapshots))),
            ('repos_created_at_floor',
                toFloat64((SELECT uniqExactIf((repo_type, hub_oid), created_at <= toDateTime64('2022-03-02 23:29:04', 3, 'UTC')) FROM hub.snapshots)))] AS kv
) ARRAY JOIN kv.1 AS k, kv.2 AS v
ORDER BY k FORMAT JSONEachRow;
