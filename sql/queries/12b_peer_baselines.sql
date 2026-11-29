WITH
    last_poll AS (
        SELECT toDate(polled_at) AS day, repo_type, repo_id,
               max(polled_at) AS last_polled_at,
               argMax((pipeline_tag, library_name, likes, downloads, created_at), polled_at) AS last
        FROM hub.snapshots
        WHERE repo_type = 'model'
          AND created_at > toDateTime64('2022-03-02 23:29:04', 3, 'UTC')
        GROUP BY day, repo_type, repo_id
    )
SELECT day, repo_type, last.1 AS pipeline_tag, last.2 AS library_name,
       count() AS repos,
       quantiles(0.5, 0.9, 0.99)(last.3 / greatest(dateDiff('hour', last.5, last_polled_at), 1)) AS likes_per_h_since_creation,
       quantiles(0.5, 0.9, 0.99)(last.3 / nullIf(last.4, 0)) AS likes_per_download_30d
FROM last_poll
GROUP BY day, repo_type, pipeline_tag, library_name
HAVING repos >= 10
ORDER BY day, repo_type, repos DESC;
