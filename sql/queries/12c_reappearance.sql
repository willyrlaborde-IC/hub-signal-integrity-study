WITH
    seen AS (
        SELECT repo_type, repo_id, any(author) AS author,
               min(created_at) AS created, max(polled_at) AS last_seen
        FROM hub.snapshots GROUP BY repo_type, repo_id
    ),
    newest AS (SELECT max(polled_at) AS t FROM hub.snapshots),
    gone AS (SELECT * FROM seen WHERE last_seen < (SELECT t FROM newest) - INTERVAL 2 DAY),
    fresh AS (SELECT * FROM seen WHERE created > (SELECT t FROM newest) - INTERVAL 14 DAY)
SELECT g.repo_id AS gone_repo, f.repo_id AS new_repo,
       ngramDistance(lower(splitByChar('/', g.repo_id)[2]),
                     lower(splitByChar('/', f.repo_id)[2])) AS name_distance,
       g.author = f.author AS same_author
FROM gone AS g
INNER JOIN fresh AS f ON g.repo_type = f.repo_type
WHERE f.created > g.last_seen AND f.repo_id != g.repo_id
  AND (name_distance < 0.3 OR same_author)
ORDER BY name_distance;