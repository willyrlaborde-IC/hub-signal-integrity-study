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
               median(likes_per_h) AS med, count() AS n
        FROM per_repo GROUP BY day, repo_type, pipeline_tag, age_bucket
    ),
    mad AS (
        SELECT r.day, r.repo_type, r.pipeline_tag, r.age_bucket,
               median(abs(r.likes_per_h - p.med)) AS mad,
               avg(abs(r.likes_per_h - p.med)) AS meanad
        FROM per_repo AS r
        INNER JOIN peers AS p
            ON r.day = p.day AND r.repo_type = p.repo_type
           AND r.pipeline_tag = p.pipeline_tag AND r.age_bucket = p.age_bucket
        GROUP BY r.day, r.repo_type, r.pipeline_tag, r.age_bucket
    )
SELECT r.day, r.repo_type, r.repo_id, r.likes_per_h, p.med, m.mad, p.n,
       (r.likes_per_h - p.med) / nullIf(if(m.mad > 0, 1.4826 * m.mad, 1.2533 * m.meanad), 0) AS robust_z
FROM per_repo AS r
INNER JOIN peers AS p
    ON r.day = p.day AND r.repo_type = p.repo_type
   AND r.pipeline_tag = p.pipeline_tag AND r.age_bucket = p.age_bucket
INNER JOIN mad AS m
    ON r.day = m.day AND r.repo_type = m.repo_type
   AND r.pipeline_tag = m.pipeline_tag AND r.age_bucket = m.age_bucket
WHERE p.n >= 10
ORDER BY r.day, robust_z DESC
LIMIT 20 BY r.day;