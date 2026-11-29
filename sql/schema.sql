CREATE DATABASE IF NOT EXISTS hub;

CREATE TABLE IF NOT EXISTS hub.snapshots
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
ENGINE = MergeTree
PARTITION BY toYYYYMM(polled_at)
ORDER BY (repo_type, repo_id, polled_at)
SETTINGS non_replicated_deduplication_window = 1000;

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

CREATE TABLE IF NOT EXISTS hub.daily
(
    day          Date,
    repo_type    Enum8('model' = 1, 'dataset' = 2, 'space' = 3),
    repo_id      String,
    hub_oid      FixedString(24),
    polls        AggregateFunction(count),
    likes_first  AggregateFunction(argMin, UInt32, DateTime('UTC')),
    likes_last   AggregateFunction(argMax, UInt32, DateTime('UTC')),
    trending_max SimpleAggregateFunction(max, Nullable(Float64))
)
ENGINE = AggregatingMergeTree
ORDER BY (repo_type, repo_id, hub_oid, day)
SETTINGS non_replicated_deduplication_window = 1000;

CREATE MATERIALIZED VIEW IF NOT EXISTS hub.daily_mv TO hub.daily AS
SELECT toDate(polled_at) AS day, repo_type, repo_id, hub_oid,
       countState() AS polls,
       argMinState(likes, polled_at) AS likes_first,
       argMaxState(likes, polled_at) AS likes_last,
       max(trending_score) AS trending_max
FROM hub.snapshots
GROUP BY day, repo_type, repo_id, hub_oid;
