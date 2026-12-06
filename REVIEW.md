# Independent review

Review date: 27 Nov 2026. Resolution date: 27 Nov 2026, on this branch.

The review checked every number and factual claim in REPORT.md against EVIDENCE.md. It made no Hugging Face call. The resolution pass also made no call to `https://huggingface.co/api/`. E25 left 2 calls. They are still unused (E37).

Every finding below is closed in the current text. The narrower GO still rests on the ground-truth gap (E29), the lack of a public per-repo history (E21), and the small pilot estimate (E27).

## Eight claims that had no evidence

| Claim | Resolution |
| --- | --- |
| This machine has no Docker. | Dropped. The pilot sentence no longer says what this machine has. The calls so far used the placeholder User-Agent in the evidence preamble and in `tools/hubcall.sh`. No Docker check was added. |
| How often `downloads`, `likes` and `trendingScore` change between polls is undocumented. | Softened. No source read for this study states the interval. E34 logs the forum page in section A2. The fetched text has one reply and does not label the author as staff. The reply is not treated as an official schedule. |
| No paper was found with a downloads or likes time series (E23). | Deleted. E23's negative result is different, and it stays in section B7: no paper found that measures fake likes or download inflation on the Hub, from one search. |
| The card's YAML header is the `cardData` expand value. | Softened. `cardData` is a documented expand key (E04). Whether it is the YAML header was not checked. |
| The card body is the repo's `README.md`. | Dropped. The body stays a repo file, and the study does not fetch it (HANDOFF rule 1). |
| Near-identical names are normal, and quantized and fine-tuned re-uploads often reuse the base model's name. | Both factual clauses deleted. The sentence now says name similarity was not measured. |
| `toNullable` yields NULL on the first poll, the rollup is read with `argMaxMerge` minus `argMinMerge`, and a dedup token or `ReplacingMergeTree` makes retries idempotent. | Marked unchecked. E36 ran the statement text on synthetic rows and did not assert these three behaviours. |
| 1.4826 is the usual factor that makes the median absolute deviation comparable to a standard deviation for normal data. | Sentence dropped. The factor stays a chosen default, with the age buckets and `n >= 10`. |

## Other findings

| Claim | Resolution |
| --- | --- |
| The summary cited the seven live calls as support for the whole anonymous quota sentence. | The summary cites E05 for the documented 500-call quota, E10 to E16 for the `q=500;w=300` header, and E17 for the headers not behaving as one per-IP window. |
| A removed repo answers the anonymous API with HTTP 401, not 404. | Tied to `Open-OSS/privacy-filter`. The text still says E25 did not check a private repo or a name that never existed. |
| "Enterprise request logs" were out of scope. | Now "Enterprise Plus request logs", as question 14 and E21 say. |
| `downloads` equals `downloadsAllTime` for repos 6 to 20 days old, and is smaller for repos 39 days and older. | Limited to the logged ages. Three models at 6 to 12 days (E11) and one dataset at 20 days (E14) were equal. Smaller values were at 39 days and about 180 days (E14), and on the old model whose `createdAt` is the floor (E12). |
| `likes` is an integer on all three repo types. | Limited to the logged model examples: 0 in E13 and 4,379 in E12. E14 and E16 list the key and do not record its type. E15 is HTTP 400. |
| With `likedAt`, the likers endpoint would give a timestamp for each like. | Replaced. The spec names `expand=likedAt` and gives no response schema (E03). |
| The spec declares a global bearer scheme with no per-endpoint override. | Limited to `/api/trending` and `/api/users/{username}/overview`, the paths E03 checked. |
| A linked Supplemental Terms PDF was not read, so section A4 was stale. | A4 now matches E26 and question 13. The PDF is a one-page preamble. Hub Premium Features and Enterprise Hub were read. Enterprise Plus and Inference Services were not. |
| The open items were the unread Supplemental Terms and the scope of "unauthorized bot APIs". | The open items are the two unread service documents and the undefined ban. The preamble is not an unread item. |
| That the API no longer serves the May 2026 repo was inferred and was not checked. | The paragraph points at E25. That call returned HTTP 401 at 2026-11-27T05:46:23Z. |
| No official blog post, changelog or staff statement on the trending formula or on fake-like enforcement was found. | The formula sentence stays on E08. On enforcement, the text says E23 surfaced an unread staff reply about "inauthentic likes", and that it is not cited because citing it would name a repo. |
| A forum thread alleges bought accounts used to reach trending. | Restored to the logged wording: "bought or created 100+ accounts" (E23). |
| Signal S2's inputs, including `pipeline_tag` and `library_name`, are supplied for models and datasets. | `likes`, `downloads` and `createdAt` are on the logged model and dataset payloads. `pipeline_tag` and `library_name` were seen on models. Query 12b groups models only. The MVP poll is the two model lists. |
| At 120 bytes per row the denser month is 112.1 MB, and raw JSON is 286.6 MB. | Reprinted as 112.3 MB and 286.3 MB. The text says 120 is the rounded width. E35 recomputed both from E27's inputs. 112.1 MB matches the unrounded width of 119.8 bytes. |
| The study names no repo or account except `Open-OSS/privacy-filter`. | Archive and tracker names were removed from REPORT.md and EVIDENCE.md. The probe repo id was removed from E12. The control is HANDOFF rule 6: name no account or repo as suspicious, with the cited incident as the exception. Official documentation links and the official client issue stay, because they are the sources for the field definitions and the June 2026 regression. |
| Polling is "within the terms read", cited to A4, and that is a reason to reject NO-GO. | Question 15 cites question 13 and E26. Nothing read forbids the pilot. The content-policy ban is undefined. Enterprise Plus and Inference Services were not read. The narrower GO stays on E29, E21 and E27. |
| The pilot makes two list calls every 6 hours. | The text says two lists. The call count is 2 only if `limit=100` is one page, which E27 says was not tested. Session 1 used `limit=3`. |
| The poller uses a 429 backoff like `tools/hubcall.sh`. | The pilot should hard-stop on HTTP 429, as the script does. The script does not sleep and retry. |
| Publish counts of repos above a stated threshold, and also claim no detection results. | Those figures are called tail counts of a stated score. The recommendation says a tail count is not a list of detections. |
| E27 put the `limit=100` example URL in HANDOFF section 5. | E27 now says that URL is in HANDOFF section 3. Section 5 names the two lists and has no URL. |
| "Session 2 should" still addressed liker data, whether the project is justified, and the Pluto reappearance case. | Those three sentences now point at question 15 and question 8, which are the session 2 answers. |

## SQL check that was not in the original table

E36 ran the question 12a text that used `JOIN ... USING` on ClickHouse 26.12.1.729. It exited 47, `UNKNOWN_IDENTIFIER`, because `day` could not be resolved from the right side of the join. The report and `sql/queries/12a_growth_anomalies.sql` now use explicit `ON`. A second run executed the schema, the synthetic fixture and the three query files with exit 0.

No employer is named in REPORT.md, EVIDENCE.md or HANDOFF.md.

## Hostile review, 27 Nov 2026

A second review read the repo as a skeptical outside reader would, and tested the SQL and the collector on adversarial synthetic data. It made no call to `https://huggingface.co/`. E38 and E39 log the runs.

**Bugs fixed.**

| Finding | Fix |
| --- | --- |
| `hub.deltas` keyed a series on `repo_id` only. A repo deleted and recreated under the same name read as a counter reset (E38). | The window partitions on `hub_oid` too. The rollup groups on it as well. |
| A retried load of one poll file doubled `hub.snapshots` rows and the rollup's poll count (E38). | `non_replicated_deduplication_window = 1000` on both tables. The setting on `hub.snapshots` alone did not stop the rollup doubling (E38). |
| Query 12a grouped by each poll's age bucket and `pipeline_tag`. A repo that crossed an age edge during a day got two rows with partial rates (E38). | One row per repo and day. The bucket comes from the age at the first delta of the day, and the tag from the last poll. |
| Query 12b's `repos` counted rows, so 3 repos polled 4 times passed the minimum group of 10. On the CI fixture it printed 24 for 12 repos (E38). | It reads each repo's last poll of the day, so `repos` counts repos. |
| `user_agent_for` accepted an empty or non-email contact. Only the CLI checked it (E39). | The check moved into `user_agent_for`, which the CLI calls. |
| A body over 2,000,000 bytes or a truncated read escaped `run` as an exception (E39). | `run` returns exit code 1 and writes nothing. |

**Claims corrected.**

| Claim | Correction |
| --- | --- |
| Question 10 said three SQL behaviours were not checked. | E38 checked them on synthetic rows. The first-poll NULL holds. Retries did duplicate rows until the fix. The rollup read is the first-to-last change within a day, which leaves out the overnight change, so the report says to use `hub.deltas` for growth. |
| Question 12c said the join compares names only. | It also pairs on a shared author. The text says so. |
| Question 15 listed `docker-compose.yml` and `queries.sql` as code to publish. | Neither file exists. The list names `collector/`, `sql/schema.sql` and `sql/queries/`. |
| The pilot section said it would test whether the SQL runs as written. | E36 and E38 ran it on synthetic rows. The pilot tests it on live polls. |

**Tests only.** 429 backoff order and caps, the 429 stop with no second request, the low-remaining hold cap, dry run with no request and no folder, the URL guard and the target parser on refused inputs, a second poll in the same second keeping the first file, NULL download counters, and a null `trendingScore` failing the poll. The CI SQL job now prints the server and `clickhouse local` versions, because the image and the binary are not pinned.

**Not fixed.** `sql.yml` uses `clickhouse-server:latest` and a master build, so CI can change under the study without a commit. A null `trendingScore` aborts a whole poll. Whether lists ever return one is not observed (E39). Both were fixed in the next pass, below.

## Second hostile review and refute pass, 27 Nov 2026

A read-only review raised 21 findings (R1 to R21). A separate refute pass confirmed 20 and refuted R9. A fix pass then closed what it could on the branch. E40 logs its local runs and E41 its CI run.

| Finding | Status |
| --- | --- |
| R1. Removed Hub account names remain in reachable git history. | Closed. The public repository starts from a single commit of the final tree, so it has no earlier history. In the private working repository, history was rewritten on 28 Nov 2026 to replace the names, and the old branches were deleted. |
| R2. The poller kept no raw JSON and no headers. | Fixed. Each response is saved with its status and headers under `raw-<stamp>/`, before parsing. |
| R3. Query 12a gave every repo a NULL score when MAD was 0. | Fixed. It falls back to 1.2533 times the mean absolute deviation. |
| R4. CI used `:latest` and a master build, unchecked. | Fixed. Both pinned to 26.11.4.11, the tarball's SHA-256 checked, actions pinned by SHA, `permissions: contents: read`. |
| R5. One null `trendingScore` failed the poll. | Fixed. It is stored as NULL. The schema column and the rollup are nullable. Other malformed items still fail the poll, and their raw body is kept. |
| R6. Short pages were silent. The live request shape was never sent. | Partly fixed. A short page prints a warning and names a `Link` next page. The 9-key expand set and `limit=100` are still unsent. |
| R7. No call budget and no lasting stop after 429. | Fixed. 24 calls per output folder, counted from the raw logs, and a `STOP-429` file. |
| R8. Local runs cited as CI evidence. | Fixed. REPORT says they are local runs. E41 logs the CI runs, including that the runs for this pass did not start. |
| R9. Loader columns never checked against the schema. | Refuted. CI's fixture step catches a rename. `sql.yml` now also runs on `collector/**`. |
| R10. Summary said 9.55 MB per day. | Fixed. 9.54, as question 11 and E35 say. |
| R11. The `< 0` guard was written as a current rule. | Fixed. REPORT says no study query applies it yet. |
| R12. 12c had no test and read `now()`. | Fixed. 12c counts back from the newest poll. The fixture uses fixed dates and hex oids. The turnover inference is labelled. |
| R13. A rename that keeps its `_id` split the series. | Fixed. The delta window partitions on `repo_type` and `hub_oid`. |
| R14. "Datasets reject" had no evidence. | Fixed. The comment cites E04's list instead. |
| R15. "2 MiB" for a 2,000,000-byte limit. | Fixed. The message states the byte count. |
| R16. README overstated the socket guard. | Fixed. |
| R17. The loader put the password on argv. | Fixed. The client reads it from the environment. |
| R18. No runbook and no Python version. | Partly fixed. README has poll steps and states the 3.11 floor as untested. No schedule or container script. |
| R19. Stale evidence preamble and E32 wording. | Fixed by correction notes. The old text stays. |
| R20. The contact check is shape only. | Documented. README says approval is a manual gate. |
| R21. One commit has another author identity. | Not applicable to the public repository. Its history was rewritten and pushed to a new public repository, created on 6 Dec 2026 under the same name. On `main`, `git log --format='%an %ae'` shows one identity on every commit: the author is willyrlaborde-IC, with a single public address. That held for all 11 commits on 6 Dec 2026, merges included. In the private working repository, the commit with the other identity was only on a branch that was deleted on 28 Nov 2026. |
