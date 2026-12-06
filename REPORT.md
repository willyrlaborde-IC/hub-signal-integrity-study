# Hub signal integrity: feasibility report

Dates: 26 Nov 2026 (session 1, sections A and B) and 27 Nov 2026 (session 2, sections C to E and this summary), Europe/Paris. Status: the 15 feasibility questions are answered or marked unknown. The pilot had not run at that date.

Update, 6 Dec 2026: the pilot has since run, 24 polls and 48 calls from 4 to 6 Dec 2026. This report was not revised; EVIDENCE E45 to E49 hold the run and the measures.

References written `E` plus a number, such as `E01`, point to entries in [EVIDENCE.md](EVIDENCE.md). Every other claim links its source inline. "Unknown" means the evidence ran out.

## Summary

**Recommendation: GO with a narrower scope** (question 15). Build a forward-only study that measures what the public Hub popularity counters can and cannot show. Do not build a detector, and claim no detection results.

What the evidence shows:

- **The counters can be polled politely.** Anonymous list and detail calls work. The documented anonymous limit is 500 API calls per 5 minutes per IP (E05). The seven live calls returned `RateLimit-Policy` with `q=500;w=300` (E10 to E16). Those headers did not behave as one per-IP window (E17). The terms read contain no clause against read-only metadata calls. They are the terms of service, the content policy, the Supplemental Terms preamble and two of its four service documents (E07, E26). The content policy's ban on "unauthorized bot APIs" is undefined, so a residual risk remains, and its size is unknown (question 13).
- **The fields are weakly defined.** `downloads` is a trailing 30-day request count, with no stated de-duplication for models (E04, E06). `trendingScore` has no published formula and is fractional live (E08, E10). `createdAt` has a 2022 floor (E04). Spaces have no downloads (E15). `downloadsAllTime` fell for some repos in June 2026 (E21).
- **No history exists.** No public per-repo series of downloads or likes covers arbitrary repos. So the May 2026 case cannot be rebuilt repo by repo, and only [HiddenLayer's](https://www.hiddenlayer.com/insight/malware-found-in-trending-hugging-face-repository-open-oss-privacy-filter) point figures are public (A5, E19, E21). Any study starts from its first poll.
- **Ground truth is close to absent.** One repo has a public metric-manipulation label, and it predates any possible snapshot. No verified negatives exist. The removed repo `Open-OSS/privacy-filter` answers an anonymous detail call with HTTP 401, not 404 (E25). E25 did not check a private repo or a name that never existed, so disappearance is ambiguous (E25, E29). Precision and recall cannot be measured (question 9).
- **The signals are cheap to defeat.** Five candidate signals are measurable from counters at poll granularity. These are like velocity against age, the likes-to-downloads ratio, growth mismatch, bursts after creation, and reappearance. Each has a legitimate lookalike and costs an attacker little to evade. Reappearance is the weakest. In the one public case, it was found through payload and infrastructure, not metadata (question 8, E20).
- **The data is small.** These are estimates from sample payload size and planned cadence, not a pilot. The pilot cadence gives up to 800 rows and about 0.26 MB of raw JSON per day. An hourly, denser cadence gives up to 31,200 rows and about 9.54 MB per day (E27, E35). ClickHouse is a learning choice here, not a scale need (question 11).
- **It is not request-level detection.** The design reads only per-repo aggregate counters. The two request-level items found in session 1 are out of scope: Enterprise Plus request logs (E21) and download-pumping detection from request patterns (E23) (question 14).

**MVP for 1 to 2 weeks of evenings** (question 15):

1. a 72-hour pilot at the HANDOFF cadence, with a local ClickHouse container and a Python poller. Each poll reads two lists, the top 100 trending models and the newest 100 models. That is two HTTP calls only if `limit=100` is one page, which was not tested (E27);
2. validation of the schema and queries against live polls. The SQL executes on synthetic rows (E36) and its results hold on adversarial synthetic rows (E38). Both are local runs. CI repeats them on each change to `sql/`, `tests/` or `collector/`. E41 logs the last CI run that executed, with its id, commit and versions, and the later runs that did not start. None of these is a live measurement;
3. peer baselines and signals S1 and S4, with S2 as context and S3 behind a data-quality guard;
4. two or three aggregate charts;
5. a method write-up.

The MVP collects no liker or user data and does no backfill. It needs two things from the maintainer first: an approved User-Agent contact address and a machine with Docker.

**What could be published, with the maintainer's approval:** code, the method write-up, and aggregates over groups of at least a minimum size. Never published: raw JSON, repo IDs, usernames, per-repo series and anomaly lists (question 15).

### What the 72-hour pilot would add

No pilot ran in either session. It still needs a User-Agent contact address that the maintainer approves. The calls so far used the placeholder in the evidence preamble and in `tools/hubcall.sh`. Whether this machine has Docker was not recorded. The pilot would measure these things the report could not:

- how often `downloads`, `likes` and `trendingScore` change between polls. No source read for this study states the interval. The forum thread in section A2 has one reply, logged in E34, which says no fixed schedule is published;
- whether values move in the directions the docs imply, given the June 2026 `downloadsAllTime` regression (E21);
- the rate-limit header behaviour over hours, since the session 1 calls gave inconsistent `r` and `t` values (E17). The poller keeps every response's headers for this (E40);
- the real row volume and compressed size per poll, which would replace the estimates in question 11 (E27). The poller keeps each raw body and its byte count (E40);
- whether the schema and queries in questions 10 and 12 behave on live polls as they do on synthetic rows (E36, E38).

This report contains no pilot measurements.

---

## A. What the public API exposes

### 1. Per-repo metadata endpoints

The [Hub API docs page](https://huggingface.co/docs/hub/api) lists no endpoints and points to the OpenAPI spec (E02). That spec, `https://huggingface.co/.well-known/openapi.json` version 0.0.1, does not document the model, dataset or Space list or detail endpoints (E03). Their behaviour below comes from the [`huggingface_hub` client reference](https://huggingface.co/docs/huggingface_hub/package_reference/hf_api) (E04) and from seven live anonymous calls (E10 to E16).

| Endpoint | Verified | Default keys | Popularity fields via `expand` |
| --- | --- | --- | --- |
| `GET /api/models` | live, HTTP 200 (E10, E11, E13) | `_id, id, likes, trendingScore, private, downloads, tags, pipeline_tag, library_name, createdAt, modelId` | `downloads, downloadsAllTime, likes, trendingScore, createdAt, lastModified` and more (E04) |
| `GET /api/models/{namespace}/{repo}` | live, HTTP 200 (E12) | not tested without `expand` | same values as the list |
| `GET /api/datasets` | live, HTTP 200 (E14) | not tested without `expand` | `downloads, downloadsAllTime, likes, trendingScore, createdAt, lastModified` (E04) |
| `GET /api/spaces` | live, HTTP 200 and 400 (E15, E16) | not tested without `expand` | `likes, trendingScore, createdAt, lastModified`. There is no `downloads` (E15). |
| `GET /api/trending` | spec only (E03) | `recentlyTrending[]` of `{repoType, repoData}` | not applicable. `type` takes `all, model, space, dataset`; `limit` is 1 to 20. |

Behaviour observed on the list endpoints:

- `sort` accepts `trendingScore` and `createdAt` (E10, E13). The client documents `created_at`, `downloads`, `last_modified`, `likes` and `trending_score` (E04).
- With `expand`, the response holds only the requested keys and drops the default ones (E11).
- Pagination is a `Link: <...&cursor=...>; rel="next"` header. The cursor is base64 JSON describing a keyset on `(trendingScore, _id)` or on `_id` (E10, E13).
- New repos show up in `sort=createdAt` within seconds of creation (E13).
- For Spaces, an invalid `expand` value returns HTTP 400 with the full list of valid values (E15).

### 2. Field meanings

| Field | Meaning | Source | Live check |
| --- | --- | --- | --- |
| `downloads` | "Number of downloads of the model over the last 30 days." | client docstring (E04) | Equal to `downloadsAllTime` for three models at 6 to 12 days (E11) and one dataset at 20 days (E14). Smaller for datasets at 39 days and about 180 days (E14), and for one old model whose `createdAt` is the floor (E12). |
| `downloadsAllTime` | "Cumulated number of downloads of the model since its creation." | client docstring (E04) | Returned only when requested with `expand` (E10, E11). It fell day over day for some repos in June 2026 because of an analytics regression ([issue 4365](https://github.com/huggingface/huggingface_hub/issues/4365), E21). |
| `likes` | "Number of likes of the model." A current total, with no history. | client docstring (E04) | Integer in the logged model examples: 0 on the three newest models (E13) and 4,379 on one old model (E12). Dataset and Space payloads list the key and do not record its type (E14, E16). E15 returned HTTP 400. |
| `trendingScore` | "Trending score of the model." No formula is documented. The [content policy](https://huggingface.co/content-policy) says only "Trending content is influenced by the number of likes in the past few days." | E04, E07, E08 | Typed `int` in the client but fractional live (1397.5, 30.5). Zero, not null, on brand-new repos (E10, E13, E14). |
| `createdAt` | "Date of creation of the repo on the Hub." The floor is `2022-03-02T23:29:04.000Z`, "the date when we began to store creation dates". | client docstring (E04) | An old repo returns exactly the floor (E12). One Space had `createdAt` later than `lastModified`; the cause is unknown (E16). |
| `lastModified` | "Date of last commit to the repo." | client docstring (E04) | Present when requested (E11). |

How downloads are counted, from the [model download-stats doc](https://huggingface.co/docs/hub/models-download-stats) and the [dataset download-stats doc](https://huggingface.co/docs/hub/datasets-download-stats) (E06):

- **Models.** The Hub counts every GET or HEAD on a "query file" (`config.json` and a few others by default, overridable per library). Neither doc states any de-duplication. For GGUF repos every file counts, so a full clone counts more than once.
- **Datasets.** The Hub counts all files fetched from one IP within 5 minutes in one repo as a single download.
- **Spaces.** No download counter exists (E15).

Unknown: how often the counters refresh. A [forum question](https://discuss.huggingface.co/t/how-often-are-model-download-statistics-updated/179988) has one reply. The text fetched for E34 does not label the author as staff. The reply says Hugging Face does not publish a fixed update schedule. Also unknown: whether the 30-day window is calendar days or a rolling 720 hours.

### 3. Who liked a repo, and account metadata

**Liker lists exist.** The OpenAPI spec documents `GET /api/models/{namespace}/{repo}/likers`, with the same path under `datasets`, `spaces` and `kernels`. The spec names `expand=likedAt` and gives no response schema (E03). The Python client's `list_repo_likers` calls that path and keeps `user`, `fullname`, `avatarUrl` and `isPro` for each liker. Its token is optional (E04).

**Account creation dates are public in the schema.** `GET /api/users/{username}/overview` returns a required `createdAt` (date-time), plus `numLikes`, `numFollowers`, `numFollowing`, `numModels` and the user's orgs (E03). `GET /api/users/{username}/likes` lists a user's liked repos, and the client says "This list is public so token is optional" (E04). Followers and following lists are also documented (E03).

**Not verified live, by design.** No liker, user or follower endpoint was called. The study rules forbid collecting liker lists, and the call script blocks those paths (E09). Whether these endpoints answer anonymous requests is unknown. The spec declares a global bearer scheme. E03 checked `/api/trending` and `/api/users/{username}/overview` and found no `security` override on those two paths (E03).

**Privacy implications (method level only).** Joining likers with `likedAt` and account `createdAt` would give, for each repo, a timeline of likes tagged with account age. That is the kind of data [HiddenLayer](https://www.hiddenlayer.com/insight/malware-found-in-trending-hugging-face-repository-open-oss-privacy-filter) would have needed to go beyond username patterns (E19). It is also the data [StarScout](https://arxiv.org/abs/2412.13459) used on GitHub through GHArchive (E23). Three risks follow:

- Collecting it builds a per-person record of who liked what and when.
- Any "likely inauthentic" label lands on real usernames, and a false positive harms a real person.
- A co-liking graph reveals social ties that no single public page shows.

HANDOFF section 6 already bars collection without the maintainer's approval. Question 15 leaves liker data out of the MVP.

### 4. Rate limits and terms

The [rate-limits doc](https://huggingface.co/docs/hub/rate-limits) gives these figures (E05):

- **Limit.** Anonymous clients get 500 Hub API calls per 5-minute fixed window per IP. The doc says anonymous limits "are subject to change over time depending on platform health".
- **Headers.** Every response carries `RateLimit: "api";r=<remaining>;t=<seconds to reset>` and `RateLimit-Policy: "fixed window";"api";q=500;w=300`. All seven calls returned both, with `q=500;w=300` (E10 to E16).
- **Over the limit.** The Hub returns HTTP 429. None of the seven calls got one (E18).
- **Anomaly.** Across 33 seconds, `r` stayed at 498 or 499 and `t` jumped around (114, 46, 101, 114, 28, 7, 87). The responses came through more than one CDN edge. The counter does not behave like one per-IP window as seen from this machine. The cause is unknown (E17).

Terms (E07, E26):

- **Terms of service.** The [terms of service](https://huggingface.co/terms-of-service) contain no clause on automated access, scraping or rate limits. The terms link no separate API terms page (E07).
- **Supplemental Terms.** The linked PDF is a one-page preamble, effective 28 April 2025, that links four service documents (E26). Two were read: Hub Premium Features (effective 14 November 2026) and Enterprise Hub (effective 28 April 2025). Neither mentions bots, scraping, crawling, automated access, rate limits or metrics (E26). Enterprise Plus and Inference Services were not read. Their content is unknown.
- **Content policy.** The [content policy](https://huggingface.co/content-policy) prohibits "Incentivizing manipulation of Hugging Face Hub metrics", "Using unauthorized bot APIs or remote management tools" and spam including "excessive bulk activity". It does not define "unauthorized bot APIs".

**Can it be done politely and within the documents that were read?** Nothing read forbids a read-only anonymous poll at the pilot cadence (E07, E26). HANDOFF section 5 caps the pilot at about 24 list calls over 72 hours. Even a fresh call every 5 minutes uses 1 of 500 per window. Two items remain open: Enterprise Plus and Inference Services were not read, and the scope of "unauthorized bot APIs" is undefined (E26). That a documented, rate-limited, read-only client falls outside the ban is the author's reading, not a stated rule.

**One method constraint.** Polling must never touch repo files. A GET or HEAD on a query file is itself a download (E06), so a careless poller would inflate the counters it measures.

### 5. Historical series

**Plainly: no historical per-repo series of downloads or likes is publicly available for arbitrary repos.** Studying the May 2026 case at repo level in hindsight is not possible from public data. The only figures available are the point values in [HiddenLayer's report](https://www.hiddenlayer.com/insight/malware-found-in-trending-hugging-face-repository-open-oss-privacy-filter): about 244K downloads and 667 likes in under 18 hours (E19). Hugging Face removed the repo (E19). An anonymous detail call at 2026-11-27T05:46:23Z returned HTTP 401, not 404 or 410 (E25).

The sources checked (E21):

| Source | What it holds | Limits |
| --- | --- | --- |
| [Publisher Analytics](https://huggingface.co/docs/hub/main/publisher-analytics) (official) | Daily downloads per repo as CSV | Team and Enterprise plans only, the publishing org's own repos only, no likes. Request-level logs are an Enterprise Plus add-on. |
| Daily top-20 archive (E21) | Daily top 20 per type: rank, `recent_likes` (last week), `likes`, `month_downloads` | Starts 2023-07-29. The viewer ends 2025-07-02 although the card says it updates daily, so current status is unknown. Top 20 only. |
| Weekly 50-model snapshot (E21) | Weekly snapshot of 50 models | Only 2026-10-11 was visible. Whether it holds history is unknown. |
| Bulk metadata dataset (E21) | Bulk metadata for models, datasets and Spaces, including downloads, likes and `trendingScore` | No snapshot-date column. Whether older snapshots survive in git history is unknown. |
| Monthly relational dumps (E21) | Monthly relational dumps built from the Hub API and Git | Whether dumps store likes or downloads per snapshot is unknown. |

Two questions stay open, and both would need the maintainer's approval:

- Did any archive capture `Open-OSS/privacy-filter` in May 2026? Of the archives found, the daily top-20 archive (if it still updated then), the weekly 50-model snapshot (if it existed then) and the bulk metadata dataset could have. Checking means downloading their data files, and a file download increments those datasets' own counters, which the study rules forbid.
- Does the git history of the bulk metadata dataset hold dated snapshots? Reading it needs file downloads too.

---

## B. Prior art

### 6. Existing trackers and dashboards

| Tool | What it does | Source |
| --- | --- | --- |
| Snapshot dashboard | Polls the Hub API "every few hours", stores snapshots in PostgreSQL, and computes "Download velocity (downloads/day trend, not just total)" and "Star acceleration" | E22 |
| Scheduled list diff | Daily or weekly runs that flag entries "NEW to the trending list since the previous run" | E22 |
| Stateless snapshot | Stateless snapshot of trending, top and newest models with `downloads`, `likes` and `trendingScore` | E22 |
| One-off ranking guide | One-off ranking of trending repos from the keyless API, with no stored history | E22 |
| Daily top-20 archive | Daily archive of the top 20 trending repos per type | E21 |
| Interconnects dashboard | Aggregates open-model adoption data. Its author says "all the measurements we have on open model adoption are incredibly imprecise". Whether it uses HF downloads is unknown (paywalled). | [Interconnects post](https://www.interconnects.ai/p/how-well-can-we-measure-open-model) (E22) |

No tracker found flags anomalous growth or inauthentic likes (E22).

**What this study would add.** Velocity from snapshots is not new. One dashboard already computes download velocity from periodic snapshots (E22). The study would add three things no tool found here provides:

- an integrity framing, which compares growth against peers and against the counters' documented semantics instead of ranking popularity;
- a written account of what each field means and where it misleads, for example the `createdAt` floor, fractional `trendingScore`, the June 2026 regression, and no Space downloads (A2);
- an honest statement of the weak ground truth (question 9, session 2).

Question 15 answers whether that is enough: go, with the narrower measurement scope.

### 7. Research on fake popularity signals

**GitHub stars.** He et al., [*Six Million (Suspected) Fake Stars on GitHub*](https://arxiv.org/abs/2412.13459) (ICSE 2026), ran StarScout over GHArchive event data from July 2019 to December 2024 (E23):

- It found "6.0 million fake stars and 18,617 repositories with fake star campaigns".
- It used two signatures. One looks for low-activity accounts. The other looks for lockstep co-starring, detected with CopyCatch.
- It reports that fake stars "only have a promotion effect in the short term (i.e., less than two months)".
- Its method needs per-event data: who starred what, and when. On the Hub, that data is the liker list with `likedAt` (A3), which this study does not collect.

**Metric spoofing in package ecosystems** (E23):

- Swierzy et al., [*How Reliable Are FOSS Popularity Metrics?*](https://arxiv.org/abs/2505.05897) (ARES 2025), found that "many metric categories ... are manipulable with low to moderate effort". They also identified "a sybil attack comprising more than 70,000 spam packages on npm".
- Tenable's [download pumping write-up](https://www.tenable.com/blog/how-cyberattackers-inflate-malicious-package-npm-download-counts) (28 May 2026) shows that each new npm version "typically receives between 100 and 150 downloads from automated systems". Attackers publish many versions to inflate counts. One campaign reached about 50,000 downloads.
- Shen and Sood, [*Social Proof is in the Pudding*](https://arxiv.org/abs/2603.07919) (arXiv, March 2026), ran field experiments that bought GitHub stars and inflated PyPI downloads. They found "no discernible impact on downloads" and "no detectable effect on subsequent downloads".

**Hugging Face specifically** (E23):

- Kadasi et al., [*Model Hubs and Beyond*](https://arxiv.org/abs/2503.15222) (ICWSM 2025), report that users rely on "download counts, likes, or recency" and that "model popularity does not necessarily correlate with performance".
- Osborne et al. ([arXiv 2405.13058](https://arxiv.org/abs/2405.13058)) report that "over 70% of models have 0 downloads, while 1% account for 99% of downloads".
- No paper was found that measures fake likes or download inflation on the Hub. This rests on one search.

**Security reports on the Hub:**

- [HiddenLayer, 7 May 2026](https://www.hiddenlayer.com/insight/malware-found-in-trending-hugging-face-repository-open-oss-privacy-filter), on `Open-OSS/privacy-filter` (E19). HiddenLayer split the 667 likes by username pattern: 504 matched `firstname-lastname###`, 153 matched `adjectivenoun####` and 10 were other. The handoff's figure of 657 is the sum of the first two; HiddenLayer does not state it. The attribution rests on username patterns alone, not on account age or like timing. HiddenLayer calls the downloads "almost certainly artificially inflated" without a stated measurement.
- [Pluto Security, 29 Oct 2026](https://pluto.security/blog/hugging-face-malware-campaign-load-mine/) (E20) tracked 31 malicious repos across seven accounts. A second wave of 19 repos followed the takedown. The body says five accounts and the intro says four new ones. Pluto linked the waves through a shared mining-pool login, a shared wallet and leftover backup files, not through names or model cards. It does not mention likes or trending. Question 8 ranks the reappearance signal last because of this.

**What Hugging Face has said publicly** (E07, E08, E23):

- The [content policy](https://huggingface.co/content-policy) prohibits "Incentivizing manipulation of Hugging Face Hub metrics (e.g., exchanging rewards for likes)". It says trending "is influenced by the number of likes in the past few days".
- HiddenLayer reports that HF's security team "confirmed the repository violated their terms of service" and removed it (E19).
- No official blog post, changelog or staff statement on the trending formula was found (E08). On enforcement, E23 surfaced a Hub discussion with a staff reply about "inauthentic likes". That thread was not read and is not cited, because citing it would name a repo.
- A [forum thread](https://discuss.huggingface.co/t/spaces-and-models-that-mislead-and-fabricate-performance-numbers-should-be-banned/179766) (2 Sep 2026) alleges a creator "bought or created 100+ accounts" to reach trending. It has no staff reply, and the claim is unverified (E23).

---

## C. Signals measurable from public data

### 8. Candidate signals

Four limits apply to every signal below.

- **The counters.** The only per-repo counters are `likes`, `downloads` (trailing 30 days), `downloadsAllTime`, `trendingScore`, `createdAt` and `lastModified` (A2). Spaces have no downloads (E15). Model downloads count every GET or HEAD on a query file, with no stated de-duplication. Dataset downloads are de-duplicated per IP per 5 minutes (E06). So download counts do not compare across repo types.
- **Granularity is the poll interval.** No history exists (A5), and the refresh rate of the counters is unknown (A2). A signal can only see changes between two polls by this study, starting from the first poll.
- **Coverage is the polled lists.** A repo is visible only while it sits in a polled list: the top N trending, or the newest N. A repo that grows outside those lists is invisible until it enters one. Whether 100 newest models per poll covers every new model is unknown. The one sample suggests it does not (E27).
- **No liker data.** The MVP does not collect who liked a repo, when each like happened, or how old the liking accounts are (A3). HiddenLayer's attribution of the May 2026 likes rested on liker usernames (E19), and StarScout's GitHub method rests on per-event data (E23). Without that data, every signal here is a statement about counter shapes. None is a statement about the accounts behind them.

**S1. Like velocity relative to age.**

- **Data needed.** `likes` at two polls, the poll times, and `createdAt`.
- **Public API.** All three come from the list endpoints (E10, E11, E13). The velocity is Δlikes over Δt between polls. For a repo first seen late, the only figure is the average since creation, likes divided by age. Age is wrong for repos created before the `createdAt` floor of 2022-03-02 (E04, E12), so those are excluded. Whether `createdAt` resets when a private repo goes public is unknown.
- **Legitimate lookalike.** A large lab's release can collect likes in its first hours because the lab's followers see it at once. Telling them apart needs a peer baseline, meaning the velocity distribution for the same repo type, `pipeline_tag` and age bucket (query 12b). It also helps to know the author's earlier releases, which this study sees only from its own first poll onward. Context outside the Hub, such as a paper or a blog post, is not in the metadata. Without liker data, the account-age test HiddenLayer's case points to is unavailable.
- **Cost to defeat.** Low. An attacker can spread the same likes over more hours. The content policy says trending "is influenced by the number of likes in the past few days" (E07). If that holds, spreading likes out also weakens their effect on trending. That is inferred from one sentence, since the formula is unpublished (E08).

**S2. Likes-to-downloads ratio compared with peers.**

- **Data needed.** `likes` and `downloads` per repo, plus `repo_type`, `pipeline_tag`, `library_name` and age for the peer group.
- **Public API.** `likes`, `downloads` and `createdAt` are on the logged model and dataset payloads (E11, E14). `pipeline_tag` and `library_name` were seen on models (E10, E04). They are absent from E04's dataset expand list and from the dataset payload in E14. E11's expand call on models requested other keys and dropped these two. Spaces have no downloads (E15). It is a single-poll signal, so it works from the first snapshot. For models, the peer group must include `library_name`, because counting rules differ by library. GGUF repos count every file, and libraries can override the query file (E06). Query 12b groups models only until a call returns `pipeline_tag` and `library_name` for datasets. The MVP poll is the two model lists (HANDOFF section 5).
- **Legitimate lookalike.** A model pulled by a popular library in CI shows many downloads and few likes. A showcase model shows many likes and few downloads. Both look like outliers. The ratio alone cannot separate them from inflation. It is context for S1 and S3, not a signal on its own.
- **Cost to defeat.** Very low. Inflating downloads in proportion to likes restores a normal ratio. Model downloads are request counts with no stated de-duplication (E06), so they cost the attacker far less than likes, which need accounts. In the May 2026 case both counters were reported as inflated (E19).

**S3. Download growth without matching like growth, or the reverse.**

- **Data needed.** Δlikes and Δdownloads between polls for the same repo.
- **Public API.** Supplied for models and datasets. Spaces have no downloads (E15). The 30-day `downloads` field is a moving window. Its change between polls is new downloads minus downloads that aged out, so it is not growth for repos older than 30 days. Use the change in `downloadsAllTime` instead. That field fell for some repos in June 2026 because of an analytics regression (E21), so a negative delta must be flagged as a data fault and never read as a signal. The refresh rate is unknown, so a 6-hour poll may see a daily step and not a smooth rate (A2).
- **Legitimate lookalike.** A dependency of a popular library gets downloads without likes. A viral paper gets likes before anyone downloads the model. Both are mismatches. Telling them apart needs the peer baseline and the repo's own history, which starts at the first poll.
- **Cost to defeat.** Low. An attacker who inflates both counters in a steady proportion defeats it. The study must not try to attribute downloads to their sources. That would be request-level analysis, which is out of scope (question 14).

**S4. Bursts right after creation.**

- **Data needed.** `createdAt` and the counters at the first few polls after creation.
- **Public API.** The `sort=createdAt` list shows new repos within seconds, with counters at 0 (E13). That gives a clean starting point for repos the newest list catches. Coverage of all new repos is unknown (E27). The burst is visible only at poll granularity. The May 2026 repo reached #1 trending "in under 18 hours" (E19). A 6-hour cadence gives at most 3 polls in that window and an hourly cadence up to 18 (E27).
- **Legitimate lookalike.** A lab can prepare a release in a private repo and make it public on launch day. Whether `createdAt` then shows the creation date or the publication date is unknown. If it shows creation, a real launch looks like a burst long after creation. If it shows publication, it looks like a burst right after creation, which is the same shape as the May 2026 case. One Space in the sample had `createdAt` later than `lastModified`, for unknown reasons (E16). Telling them apart needs the author's past releases and context outside the Hub.
- **Cost to defeat.** Low. Creating the repo early and inflating later costs only time.

**S5. Reappearance under new accounts after a takedown.**

- **Data needed.** A set of repos that disappeared. New repos with similar names, a shared author or similar card metadata.
- **Public API.** `id`, `author` and `createdAt` come from the lists. The client documents `cardData` as an expand key on the list and detail endpoints (E04). Whether that value is the card's YAML header was not checked. The card body is a repo file, so this study never fetches it (HANDOFF rule 1). Disappearance is weakly observable. The removed May 2026 repo now answers an anonymous detail call with HTTP 401 "Invalid username or password." and not with 404 or 410 (E25). That a private or never-existing repo gives the same answer is a guess, not checked. If it holds, a takedown looks the same as an owner deleting a repo or making it private.
- **Legitimate lookalike.** Name similarity was not measured. A name match is not treated as evidence.
- **Cost to defeat.** Very low. New names and new card text are free. In the one public reappearance case, Pluto did not link the waves by names or model cards. Pluto linked them by mining-pool login, wallet and leftover backup files, which are not Hub metadata (E20). So the one documented case gives no evidence that this signal would have found it.

**Not measurable here.** Who liked a repo, when each like happened, the age of liking accounts, co-liking graphs and the sources of downloads. The first four need liker and user endpoints, which stay out unless the maintainer approves (A3). The last is request-level and out of scope (question 14).

**Ranking.** S1 and S4 need history only from the first poll and have the clearest legitimate lookalike, so they come first. S3 depends on `downloadsAllTime` behaving, which needs a data-quality guard. S2 is context. S5 is the weakest, for the reasons above. Every signal is cheap to defeat for an attacker who knows it. That is a reason to publish the method as measurement, not as a detector.

### 9. Ground truth

| Candidate | What it labels | Strength |
| --- | --- | --- |
| [HiddenLayer, May 2026](https://www.hiddenlayer.com/insight/malware-found-in-trending-hugging-face-repository-open-oss-privacy-filter) | One repo, `Open-OSS/privacy-filter`, with likes attributed to auto-generated accounts and downloads called "almost certainly artificially inflated" (E19) | One positive. The like label rests on username patterns, and the download label has no stated measurement (E19). It predates any snapshot this study could take, so it cannot appear in the data (A5). |
| [Pluto Security, Oct 2026](https://pluto.security/blog/hugging-face-malware-campaign-load-mine/) | 31 malicious repos on 7 accounts, and a reappearance wave (E20) | A malware label, not a metric-manipulation label. Pluto does not mention likes or trending (E20). It also predates any snapshot. |
| Repos that later disappear | Repos the anonymous API stops serving | The removed case answers HTTP 401, not 404 (E25). Removal for malware, removal for terms violations, owner deletion and a switch to private probably all look alike, though that is not checked (E25). Disappearance labels "gone", not "manipulated". |
| HF enforcement statements | None found beyond the content-policy line and HiddenLayer's account of the removal (E23, E19) | No public list of actions exists that was found. |
| Forum allegations | One unverified thread (E23) | Unusable. Using it would name accounts on the strength of a user report. |

**How weak it is.** There is one public positive label for metric manipulation, and it sits outside any data this study can collect. There are no verified negatives. The base rate of manipulation is unknown. So precision and recall cannot be measured from public data (E29). The study can report the following:

- the distributions of each signal by peer group;
- how stable those distributions are across polls;
- how many repos exceed a stated threshold, as a tail count of that score, with no names.

Planting synthetic anomalies in the study's own snapshot data could test whether a query catches the shape it targets. That tests the query, not real-world accuracy.

A forward-looking label would appear if a future third-party report names a repo the study happened to snapshot. The report could then cite that write-up and show the repo's counter shape. That depends on luck and on the report's publication, so the MVP cannot plan on it.

## D. ClickHouse fit

### 10. Snapshot schema

This is a sketch. E28 recorded that `clickhouse` and `clickhouse-local` were not installed then, and that the SQL had not been executed. E36 later ran the copies in `sql/` on synthetic rows with ClickHouse 26.12.1.729. That run checks that the statements execute. E38 then asserted the results of the delta view, the rollup and queries 12a and 12b on adversarial synthetic rows, and that run changed the schema below. A pilot against live polls is still required.

One row per repo per poll. A repo found in both the trending list and the newest list in one poll is one row with both flags set. Raw JSON stays in the git-ignored `data/` folder.

```sql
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
ENGINE = MergeTree
PARTITION BY toYYYYMM(polled_at)
ORDER BY (repo_type, repo_id, polled_at)
SETTINGS non_replicated_deduplication_window = 1000;
```

The column choices follow the observed fields:

- `trending_score` is `Float64` because live values are fractional (E10, E14), although the client types it `int` (E04). It is nullable because the trending cursor has a `{"trendingScore":null}` branch (E10). The poller stores a null or missing score as NULL instead of failing the poll, and ClickHouse would otherwise turn a NULL into 0 (E40).
- `downloads` and `downloads_all_time` are nullable because Spaces have neither (E15).
- `hub_oid` is the 24-character `_id` (E27). It may stay stable when `repo_id` changes on a rename. That is not checked against the live Hub. The delta view partitions on `repo_type` and `hub_oid` only. So a repo deleted and recreated under the same name starts a new series instead of showing a counter reset (E38), and a rename that keeps its `_id` continues its series (E40). The daily rollup still groups on `repo_id` too, so a rename splits that day's rollup row.
- `non_replicated_deduplication_window` makes a retried insert of the same poll file land once. Without it, a second load of one file doubled the rows and the rollup's poll count (E38).
- `created_at` keeps milliseconds (E10). Values equal to `2022-03-02 23:29:04.000` mean "created before the floor" (E04, E12).
- `author` holds a username. It stays local and never leaves the machine (question 13).

**Deltas through window functions.** At these volumes (question 11), computing deltas at query time is enough:

```sql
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
```

On ClickHouse 26.12.1.736 and on the 26.11.4.11 release (E40) the first poll of a series yields NULL deltas, not a delta from 0. Both deltas are `Nullable(Int64)`, so a counter that goes backwards gives a negative number and not an unsigned wrap. A NULL `downloads_all_time` makes that delta NULL for its own poll and the next one. A missing poll gives one delta over the longer `dt_s` (E38). A negative `d_downloads_all_time` is a data fault (E21). A query that reads it must filter it out with `< 0`. No study query reads it yet, so that guard does not exist. S3 needs it before it runs. A negative `d_likes` is data, since likes can be withdrawn.

**`AggregatingMergeTree` rollup, only if the denser cadence runs.**

```sql
CREATE TABLE hub.daily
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

CREATE MATERIALIZED VIEW hub.daily_mv TO hub.daily AS
SELECT toDate(polled_at) AS day, repo_type, repo_id, hub_oid,
       countState() AS polls,
       argMinState(likes, polled_at) AS likes_first,
       argMaxState(likes, polled_at) AS likes_last,
       max(trending_score) AS trending_max
FROM hub.snapshots
GROUP BY day, repo_type, repo_id, hub_oid;
```

The sketch reads the rollup with `argMaxMerge(likes_last) - argMinMerge(likes_first)` grouped by day. E38 ran that read. It gives the change from the first to the last poll inside one day. It leaves out the change between the previous day's last poll and this day's first poll, so daily values do not sum to the total change. A day with one poll reads 0. Use `hub.deltas` for growth. The MVP does not need the rollup. A plain `MergeTree` kept both copies when the same block was inserted twice. With `non_replicated_deduplication_window` on both tables, the second copy was dropped from `hub.snapshots` and from `hub.daily` (E38). That covers a retried load of one poll file. It does not cover two different files from one poll, which the poller prevents by refusing to overwrite a file.

### 11. Data volume

Every figure here is an estimate from sample payload size and planned cadence. None is a pilot measurement. The arithmetic and its assumptions are in E27. `tools/estimate_volume.py` reproduces it.

| Estimate | Pilot cadence | Denser cadence |
| --- | --- | --- |
| What is polled | Every 6 hours: top 100 trending models + newest 100 models (HANDOFF section 5) | Hourly: top 1,000 trending models + newest 100 models + top 100 trending datasets + top 100 trending Spaces |
| API calls | 8 per day, 240 per month | 312 per day, 9,360 per month |
| Share of the 500-call window, one poll | 2 calls, 0.4% | 13 calls, 2.6% |
| Rows, upper bound | 800 per day, 24,000 per month | 31,200 per day, 936,000 per month |
| Raw JSON and headers | about 0.26 MB per day, 7.7 MB per month | about 9.54 MB per day, 286.3 MB per month |
| Uncompressed rows at 120 bytes | about 0.10 MB per day, 2.9 MB per month | about 3.74 MB per day, 112.3 MB per month |
| Compressed size in ClickHouse | unknown (E28) | unknown (E28) |

120 bytes is the rounded row width. At that width, 31,200 rows times 120 bytes times 30 days is 112.3 MB. Raw JSON for the denser cadence is 397,638 bytes per poll times 24 times 30, which is 286.3 MB, or 9.54 MB per day. E27 printed 9.55 MB per day, 286.6 MB per month and 112.1 MB per month. 112.1 MB matches the unrounded width of 119.8 bytes. 286.6 MB does not match the 397,638-byte input (E35).

**Why the denser cadence.** The May 2026 repo reached #1 trending in under 18 hours (E19). Polling every 6 hours gives at most 3 snapshots across such a rise, and hourly polling gives up to 18 (E27). Polling to rank 1,000 shows repos before they reach the top 100. Datasets and Spaces add peer groups for S1. It still uses 2.6% of the anonymous quota in a window (E27). It needs the maintainer's approval, since it exceeds the pilot limits (HANDOFF section 0).

**What this means.** Both cadences produce small data. Volume does not require ClickHouse. A file-based store would hold it too. That is an inference from the estimates. ClickHouse earns its place here as the learning goal in HANDOFF section 2, with window functions and `AggregatingMergeTree` as the features to practise. It is not needed for scale.

The estimates rest on 3 sample objects per repo type. The page size of 100 and the paging depth to rank 1,000 are assumptions that session 1 did not test (E27).

### 12. Example queries

E28 recorded that all three were unvalidated. E36 ran the copies in `sql/queries/` on synthetic rows. They execute on ClickHouse 26.12.1.729. E38 asserted the results of 12a and 12b on adversarial synthetic rows and fixed two bugs in them. They are not pilot measurements. Their results stay local. Only aggregates with no repo IDs may leave the machine (question 15).

**12a. Top growth anomalies per day (S1).** This query computes like velocity per repo and day and scores it against the peer group's median and median absolute deviation.

```sql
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
```

This is the text in `sql/queries/12a_growth_anomalies.sql`. CI executes that file on synthetic rows. Each repo gets one row per day. Its `pipeline_tag` is the last one seen that day, and its age bucket comes from its age at its first delta that day. An earlier text grouped by the bucket of each poll, so a repo that crossed a bucket edge during a day got two rows with partial rates (E38). Duplicate rows add nothing, because their `dt_s` is 0 (E38). A local run on ClickHouse 26.12.1.729 also executed it (E36). The earlier `JOIN ... USING` form failed on that version with error 47, `UNKNOWN_IDENTIFIER`, because `day` could not be resolved from the right side of the join (E36).

The age buckets, the 1.4826 scale factor and `n >= 10` are chosen defaults. They are not measured. When more than half of a peer group shares one rate, MAD is 0. The query then scales by the mean absolute deviation times 1.2533, a common fallback for a modified z-score (1.2533 is the square root of pi over 2), so a burst among flat peers still ranks first. If every peer has the same rate, `robust_z` is NULL and the group has no outlier. The output lists repo IDs, so it never leaves the machine. The publishable form is a tail count of repos per day above a stated `robust_z` score, with no IDs. A tail count is a count of a score. It is not a detection result.

**12b. Peer-group baselines (S1, S2).**

```sql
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
```

Each repo counts once per day, from its last poll that day. An earlier text counted rows, so 3 repos polled 4 times passed the minimum of 10 (E38). This output has no repo IDs. With the minimum group size it is the form that could be published. The grouping is models only. `pipeline_tag` and `library_name` were not in the logged dataset payload (E14, E04), so datasets stay out until a call returns those fields. The MVP poll is models only (HANDOFF section 5).

**12c. Reappearance join (S5).**

```sql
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
```

"Gone" here means the repo left the polled lists. Leaving a list is not disappearing. Confirming that a repo has gone takes one detail call per candidate. For a removed repo that call returns HTTP 401, which may look the same as a private repo (E25). Both windows count back from the newest poll in the table, not from the wall clock, so a rerun after the pilot gives the same answer (E40). The 2-day, 14-day and 0.3 thresholds are chosen defaults, not measured. The newest-100 list turns over fast (E13), so most repos from it will count as gone within 2 days. That is an inference, not measured. The join pairs on name similarity or on a shared author. Both are weak signals (S5). This query is in the report to show the method. It is not in the MVP.

## E. Risks and go / no-go

### 13. Legal, terms and ethics

**API terms.**

- The terms of service have no clause on automated access, scraping or rate limits (E07).
- The Supplemental Terms are a one-page preamble, effective 28 April 2025, that links four service-specific documents (E26). Two were read: Hub Premium Features (effective 14 November 2026) and Enterprise Hub (effective 28 April 2025). Neither mentions bots, scraping, crawling, automated access, rate limits or metrics (E26). Enterprise Plus and Inference Services cover paid services the study does not use, and they were not read. Their content is unknown.
- The [rate-limits doc](https://huggingface.co/docs/hub/rate-limits) gives anonymous clients a quota of 500 API calls per 5 minutes (E05). The planned cadences use 0.4% and 2.6% of a window (E27).
- The [content policy](https://huggingface.co/content-policy) bans "Using unauthorized bot APIs or remote management tools" and "excessive bulk activity" (E07). No document read defines "unauthorized bot APIs" (E26). That a documented, rate-limited, read-only anonymous client falls outside the ban is my reading, not a stated rule. The residual risk is unknown. Mitigations:
  - Run the pilot only after the maintainer approves a contact address for the User-Agent (HANDOFF rule 2).
  - Stay at the pilot cadence unless the maintainer approves more.
  - Never call file, resolver, liker or user endpoints, which `tools/hubcall.sh` enforces (E09).
- No legal advice was sought. Whether any jurisdiction's law adds constraints is unknown.

**Personal data.**

- `author` and `repo_id` contain usernames, and many belong to individuals. The [privacy policy](https://huggingface.co/privacy) says that information shared publicly may be viewed by anyone (E26). It does not say that compiling it is allowed. I treat usernames as personal data on the precautionary side. Whether storing them counts as personal-data processing under EU law was not researched and is unknown.
- In practice, usernames stay in the local, git-ignored store (HANDOFF rule 5). Nothing published carries a username or repo ID (question 15).
- Liker lists and account metadata stay out. A3 sets out why: a per-person record of likes, labels landing on real people, and social ties exposed by a co-liking graph. HANDOFF section 6 requires the maintainer's approval before any collection. The MVP does not need them (question 15).

**Defamation and naming.**

- Ground truth is absent (question 9), so a high signal score is not evidence that anyone manipulated anything. Publishing a ranked list of "anomalous" repos would imply an accusation the data cannot support.
- The study does not name an account or a repo as suspicious. The only named case is `Open-OSS/privacy-filter`, and only by citing [HiddenLayer](https://www.hiddenlayer.com/insight/malware-found-in-trending-hugging-face-repository-open-oss-privacy-filter) (HANDOFF rule 6). Third-party archive and tracker names are omitted from this public text. Pluto's account names are not repeated (E20).
- Defamation law was not researched. The approach is to remove the risk by never naming anyone, not to assess it.

**Effect on the counters.** The poller never touches repo files. A GET or HEAD on a query file is itself a download (E06), so a careless poller would inflate the counters it measures.

**Framing.** The work is constructive measurement. It documents what the public counters mean, where they mislead, and what can and cannot be inferred from them. The A2 findings are the kind of thing to present as facts about documentation, with sources: the fractional `trendingScore` typed `int` in the client, the `createdAt` floor, and the June 2026 regression. They should not be presented as criticism of Hugging Face. Any report of them to Hugging Face, such as a client issue, counts as publishing and needs the maintainer's approval first (HANDOFF section 0).

### 14. Request-level bot detection

Confirmed. Nothing in the design or the MVP is request-level bot detection.

- **Inputs.** The only inputs are per-repo aggregate counters from public list and detail metadata endpoints (A1, A2). The study never sees an individual request to the Hub, an IP, a user agent or a request log. It filters no traffic.
- **No fingerprinting.** There is no TLS or header fingerprinting. The study's own User-Agent string identifies the study to Hugging Face as a courtesy (HANDOFF rule 2). It is not used to classify anyone.
- **Out of scope, flagged in session 1.** E21, the Enterprise Plus request logs with `hashedIp` and `userAgent` per download. E23, detecting download pumping from request patterns, user agents or IPs. Neither appears in the design. Neither will be used.
- **Drift risk.** S3 could drift toward "find who is pumping downloads". The design stops at the counter's shape over time and never attributes downloads to their sources (question 8).
- **Sources of the signals.** The signals come from the published counter semantics (A2) and from public research on GitHub stars and package metrics (B7, E23). They use no third-party anti-bot method, data or vocabulary.

### 15. Recommendation

**GO with a narrower scope.** Build a forward-only measurement study of what public Hub popularity counters can and cannot show. Do not build a detector. Do not publish detection results. A published count of repos above a stated score is a tail count of that score, not a list of detections.

Why not a full GO:

- The data to evaluate detection does not exist publicly. There is one public positive label, and it predates any snapshot. There are no verified negatives (question 9).
- No historical series exists for a backfill (A5).
- The liker data that past detection methods depended on is excluded (A3, E19, E23).
- Every signal is cheap to defeat (question 8).

Why not NO-GO:

- Nothing read forbids a read-only poll at the pilot cadence (question 13, E26). The content policy's ban on "unauthorized bot APIs" is undefined. Enterprise Plus and Inference Services were not read. The residual terms risk stays open.
- The pilot estimate is small (question 11, E27).
- No tracker found does integrity-oriented measurement (B6, E22).
- The field-semantics work in A2 is already a useful, publishable result.

**MVP for 1 to 2 weeks of evenings.** This is a planning estimate, not a measurement.

1. **Prerequisites, from the maintainer.** A contact address for the User-Agent, and a machine with Docker. Without them no pilot runs (HANDOFF rule 2, section 5).
2. **Pilot.** A local ClickHouse container from the official image. A Python poller for two lists every 6 hours: top 100 trending models and newest 100 models. The HTTP call count is 2 per poll only if `limit=100` returns one page, which was not tested (E27). Session 1 used `limit=3`. On HTTP 429 the poller writes `STOP-429` and refuses every later run until a person removes it, as `tools/hubcall.sh` refuses after a 429 in its ledger. It does not retry. It keeps each raw response with its headers under `data/polls/raw-<stamp>/`, and those logs cap the folder at 24 calls (E40). Parsed rows go to `hub.snapshots` (question 10). Run it for 72 hours, as HANDOFF section 5 allows.
3. **Validation.** Execute the SQL in questions 10 and 12 on live polls. E36 and E38 ran it on synthetic rows only. Measure how often each counter changes between polls. Measure the real row volume, which replaces the E27 estimate. Count the negative `downloadsAllTime` deltas.
4. **Analysis.** Deltas through the `hub.deltas` view. Peer baselines as in query 12b. Signals S1 and S4, with S2 as context and S3 behind its data-quality guard. Two or three aggregate distribution charts with no repo names.
5. **Write-up.** Method, field semantics, the four signals as measurements, and the limits in questions 8 and 9.

**Out of the MVP:**

- liker lists, user metadata and follower graphs (unless the maintainer approves after reading A3);
- any historical backfill;
- per-repo detail polling;
- S5 and query 12c (kept in the report as method only);
- any classifier, label, score per named repo or "suspicious" list;
- the denser cadence (it needs the maintainer's approval after the pilot);
- anything request-level (question 14).

**What could be published safely.** Every item needs the maintainer's approval first (HANDOFF section 0).

- **Code.** The poller and loader in `collector/`, `sql/schema.sql`, `sql/queries/`, `tools/hubcall.sh` and `tools/estimate_volume.py`. No `docker-compose.yml` exists yet. Remove the contact address if the maintainer prefers. Ship no data.
- **Method write-up.** The equivalent of this report's sections A to D. No account or repo is named as suspicious. The cited incident `Open-OSS/privacy-filter`, cited to HiddenLayer, is the exception.
- **Aggregates.** Distributions by repo type, `pipeline_tag`, `library_name` and age bucket, like query 12b. Groups smaller than a chosen minimum are suppressed (10 is the default in the queries, not a measured figure). Also tail counts of repos per day above a stated score, with no IDs. A tail count can be read as a detection result, so the write-up calls it a count of a stated score. Field-stability statistics from the pilot belong here too.
- **Never published.** Raw JSON, repo IDs, usernames, per-repo time series, top-N anomaly lists, the output of queries 12a and 12c, and liker data of any kind.
