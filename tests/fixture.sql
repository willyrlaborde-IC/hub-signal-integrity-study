-- Synthetic fixture for CI only. Fake ids; no real Hub accounts or repos.

INSERT INTO hub.snapshots (
    repo_type, repo_id, hub_oid, polled_at, author, pipeline_tag, library_name,
    likes, downloads, downloads_all_time, trending_score, created_at, last_modified,
    trending_rank, in_newest
) VALUES
-- Day A: 2026-11-20, twelve model peers in same pipeline/age bucket for 12a and 12b
('model', 'synthetic-org/model-0001', 'aaaaaaaaaaaaaaaaaaaaaaaa', toDateTime('2026-11-20 06:00:00', 'UTC'), 'author-0001', 'text-generation', 'transformers', 10, 100, 500, 12.5, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), toDateTime64('2026-11-19 08:00:00', 3, 'UTC'), 1, false),
('model', 'synthetic-org/model-0002', 'bbbbbbbbbbbbbbbbbbbbbbbb', toDateTime('2026-11-20 06:00:00', 'UTC'), 'author-0002', 'text-generation', 'transformers', 12, 120, 600, 11.0, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), NULL, 2, false),
('model', 'synthetic-org/model-0003', 'cccccccccccccccccccccccc', toDateTime('2026-11-20 06:00:00', 'UTC'), 'author-0003', 'text-generation', 'transformers', 8, 80, 400, 10.0, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), NULL, 3, true),
('model', 'synthetic-org/model-0004', 'dddddddddddddddddddddddd', toDateTime('2026-11-20 06:00:00', 'UTC'), 'author-0004', 'text-generation', 'transformers', 15, 150, 700, 9.5, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), NULL, 4, false),
('model', 'synthetic-org/model-0005', 'eeeeeeeeeeeeeeeeeeeeeeee', toDateTime('2026-11-20 06:00:00', 'UTC'), 'author-0005', 'text-generation', 'transformers', 11, 110, 550, 9.0, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), NULL, 5, false),
('model', 'synthetic-org/model-0006', 'ffffffffffffffffffffffff', toDateTime('2026-11-20 06:00:00', 'UTC'), 'author-0006', 'text-generation', 'transformers', 9, 90, 450, 8.5, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), NULL, 6, false),
('model', 'synthetic-org/model-0007', '111111111111111111111111', toDateTime('2026-11-20 06:00:00', 'UTC'), 'author-0007', 'text-generation', 'transformers', 14, 140, 650, 8.0, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), NULL, 7, false),
('model', 'synthetic-org/model-0008', '222222222222222222222222', toDateTime('2026-11-20 06:00:00', 'UTC'), 'author-0008', 'text-generation', 'transformers', 13, 130, 620, 7.5, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), NULL, 8, false),
('model', 'synthetic-org/model-0009', '333333333333333333333333', toDateTime('2026-11-20 06:00:00', 'UTC'), 'author-0009', 'text-generation', 'transformers', 7, 70, 350, 7.0, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), NULL, 9, false),
('model', 'synthetic-org/model-0010', '444444444444444444444444', toDateTime('2026-11-20 06:00:00', 'UTC'), 'author-0010', 'text-generation', 'transformers', 16, 160, 750, 6.5, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), NULL, 10, false),
('model', 'synthetic-org/model-0011', '555555555555555555555555', toDateTime('2026-11-20 06:00:00', 'UTC'), 'author-0011', 'text-generation', 'transformers', 6, 60, 300, 6.0, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), NULL, 11, false),
('model', 'synthetic-org/model-0012', '666666666666666666666666', toDateTime('2026-11-20 06:00:00', 'UTC'), 'author-0012', 'text-generation', 'transformers', 5, 50, 250, 5.5, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), NULL, 12, false),
-- Second poll same day bucket for deltas (6h later)
('model', 'synthetic-org/model-0001', 'aaaaaaaaaaaaaaaaaaaaaaaa', toDateTime('2026-11-20 12:00:00', 'UTC'), 'author-0001', 'text-generation', 'transformers', 25, 110, 520, 13.0, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), NULL, 1, false),
('model', 'synthetic-org/model-0002', 'bbbbbbbbbbbbbbbbbbbbbbbb', toDateTime('2026-11-20 12:00:00', 'UTC'), 'author-0002', 'text-generation', 'transformers', 14, 125, 610, 11.5, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), NULL, 2, false),
('model', 'synthetic-org/model-0003', 'cccccccccccccccccccccccc', toDateTime('2026-11-20 12:00:00', 'UTC'), 'author-0003', 'text-generation', 'transformers', 9, 85, 410, 10.5, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), NULL, 3, false),
('model', 'synthetic-org/model-0004', 'dddddddddddddddddddddddd', toDateTime('2026-11-20 12:00:00', 'UTC'), 'author-0004', 'text-generation', 'transformers', 16, 155, 710, 9.8, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), NULL, 4, false),
('model', 'synthetic-org/model-0005', 'eeeeeeeeeeeeeeeeeeeeeeee', toDateTime('2026-11-20 12:00:00', 'UTC'), 'author-0005', 'text-generation', 'transformers', 12, 115, 560, 9.2, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), NULL, 5, false),
('model', 'synthetic-org/model-0006', 'ffffffffffffffffffffffff', toDateTime('2026-11-20 12:00:00', 'UTC'), 'author-0006', 'text-generation', 'transformers', 10, 95, 460, 8.8, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), NULL, 6, false),
('model', 'synthetic-org/model-0007', '111111111111111111111111', toDateTime('2026-11-20 12:00:00', 'UTC'), 'author-0007', 'text-generation', 'transformers', 15, 145, 660, 8.3, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), NULL, 7, false),
('model', 'synthetic-org/model-0008', '222222222222222222222222', toDateTime('2026-11-20 12:00:00', 'UTC'), 'author-0008', 'text-generation', 'transformers', 14, 135, 630, 7.8, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), NULL, 8, false),
('model', 'synthetic-org/model-0009', '333333333333333333333333', toDateTime('2026-11-20 12:00:00', 'UTC'), 'author-0009', 'text-generation', 'transformers', 8, 75, 360, 7.3, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), NULL, 9, false),
('model', 'synthetic-org/model-0010', '444444444444444444444444', toDateTime('2026-11-20 12:00:00', 'UTC'), 'author-0010', 'text-generation', 'transformers', 17, 165, 760, 6.8, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), NULL, 10, false),
('model', 'synthetic-org/model-0011', '555555555555555555555555', toDateTime('2026-11-20 12:00:00', 'UTC'), 'author-0011', 'text-generation', 'transformers', 7, 65, 310, 6.3, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), NULL, 11, false),
('model', 'synthetic-org/model-0012', '666666666666666666666666', toDateTime('2026-11-20 12:00:00', 'UTC'), 'author-0012', 'text-generation', 'transformers', 6, 55, 260, 5.8, toDateTime64('2026-11-18 12:00:00', 3, 'UTC'), NULL, 12, false),
-- 12c: "gone" repo last seen 3 days before the newest poll; "fresh" similar name and same author
('model', 'synthetic-org/retired-widget-v1', '777777777777777777777777', toDateTime('2026-11-22 06:00:00', 'UTC'), 'author-reuse', 'other', 'none', 3, 30, 100, 1.0, toDateTime64('2026-10-01 00:00:00', 3, 'UTC'), NULL, NULL, false),
('model', 'synthetic-org/retired-widget-v2', '888888888888888888888888', toDateTime('2026-11-25 06:00:00', 'UTC'), 'author-reuse', 'other', 'none', 0, 5, 5, 2.0, toDateTime64('2026-11-23 00:00:00', 3, 'UTC'), NULL, NULL, true);