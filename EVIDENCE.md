# Evidence log

Study: Hub signal integrity (feasibility). Started in session 1 of 2, 26 Nov 2026 (Europe/Paris). Later passes append their own sections below, each with its own date. Times below are UTC as returned by `date -u` and by the servers. 22:07 UTC is 23:07 in Paris, so every entry falls on 26 Nov 2026 local time.

Conventions:

- "API call" means a request to `https://huggingface.co/api/...`. The study budget is 10 calls; this session's cap was 8. Every API call went through `tools/hubcall.sh`, which enforces the cap, an allowlist of list and detail metadata URLs, the User-Agent `hub-signal-integrity-study/0.1 (research; contact pending)`, and a hard stop after any HTTP 429.
- Documentation reads (huggingface.co/docs, the OpenAPI spec, the content policy, forum threads, GitHub, arXiv, vendor blogs) are logged too, but they are not API calls and do not count toward the budget.
- Raw responses live in `data/` (git-ignored). This log quotes field shapes, not repo lists. Repo IDs returned by list calls are not recorded here.

---

## E01. Brief and repo state

- Checked: `HANDOFF.md`, `.gitignore`, `git log`, `git config user.name/user.email`.
- Came back: one commit (`b135cbe`), a local git identity was set, no remote. The login is omitted from this public log. `.gitignore` covered `data/`, `.env`, `*.dump.json`, `*.raw.json`.
- Concluded: work locally. Added `*.json` to `.gitignore` so no stray JSON dump can be committed.

## E02. Hub API docs page

- Checked: https://huggingface.co/docs/hub/api (via a fetch agent).
- Came back: the page lists no endpoints. Quote: "We've moved the Hub API Endpoints documentation to our OpenAPI Playground." It also says "All API calls are subject to the HF-wide Rate limits".
- Concluded: the endpoint reference is the OpenAPI spec (E03). The docs page defines no fields.

## E03. Hub OpenAPI spec

- Checked: `curl -A '<study UA>' https://huggingface.co/.well-known/openapi.json` at 2026-11-26T22:07:04Z. HTTP 200, 1,247,119 bytes, saved to `data/docs/openapi.json`. Parsed locally with `jq`. This is a documentation file, not a repo file.
- Came back:
  - `info.title` "Hub API Endpoints", `info.version` "0.0.1". Global `security` is `bearerAuth`.
  - Dead end: the spec has **no** `GET /api/models`, `GET /api/datasets`, `GET /api/spaces`, and no `/api/{type}/{namespace}/{repo}` detail paths. The only documented repo list is `GET /api/kernels`, whose `sort` says "Sort field (e.g. downloads, likes, lastModified, trendingScore)" and whose `cursor` says "Pagination cursor from Link header".
  - `GET /api/trending`: `type` enum `all|model|space|dataset` (default `all`), `limit` 1 to 20 (default 10). Response has `recentlyTrending[]` with `repoType` and `repoData` (`id`, `author`, `likes`, `downloads`, `lastModified`, ...).
  - `GET /api/models/{namespace}/{repo}/likers`, and the same for `datasets`, `spaces`, `kernels`. Summary "List likers". One query parameter, `expand`, an array with enum `["likedAt"]`. No response schema.
  - `GET /api/users/{username}/overview`: response properties include `_id`, `user`, `fullname`, `avatarUrl`, `isPro`, `type`, `createdAt` (format `date-time`), `numModels`, `numDatasets`, `numSpaces`, `numLikes`, `numFollowers`, `numFollowing`, `orgs[]`, `details`. Required: `_id, avatarUrl, fullname, isPro, user, type, createdAt`.
  - Also present: `GET /api/users/{username}/likes` ("List user likes", `limit`, `cursor`), `/api/users/{username}/followers`, `/api/users/{username}/following`.
  - No `security` override on `/api/trending` or `/api/users/{username}/overview`, so the spec alone does not say whether anonymous access is accepted there.
- Concluded: per-like timestamps (`likedAt`) and account creation dates (`createdAt`) are both part of the documented API. The list endpoints this study needs are undocumented in the spec and had to be verified live (E10 to E16). None of the liker, user, or follower endpoints was called (privacy rule; also outside the allowlist).

## E04. Python client reference and source

- Checked: https://huggingface.co/docs/huggingface_hub/package_reference/hf_api (fetch agent, partial read of a 433k-character page), then the source at `https://raw.githubusercontent.com/huggingface/huggingface_hub/main/src/huggingface_hub/hf_api.py` (HTTP 200; repo HEAD `f1d4917da571203bf14c10bd066f8b76d0948b74` per `git ls-remote`). Grepped locally.
- Came back (ModelInfo docstring, verbatim):
  - `downloads`: "Number of downloads of the model over the last 30 days."
  - `downloads_all_time`: "Cumulated number of downloads of the model since its creation."
  - `likes`: "Number of likes of the model."
  - `trending_score` (`int`, optional): "Trending score of the model."
  - `created_at`: "Date of creation of the repo on the Hub. Note that the lowest value is `2022-03-02T23:29:04.000Z`, corresponding to the date when we began to store creation dates."
  - DatasetInfo uses the same wording with "dataset". SpaceInfo has `likes`, `trending_score`, `created_at`, and no `downloads`.
  - `list_models` `sort`: "created_at", "downloads", "last_modified", "likes", "trending_score". `expand` values for models: author, cardData, config, createdAt, disabled, downloads, downloadsAllTime, evalResults, gated, gguf, inference, inferenceProviderMapping, lastModified, library_name, likes, mask_token, model-index, pipeline_tag, private, safetensors, sha, siblings, spaces, tags, transformersInfo, trendingScore, widgetData, resourceGroup. Datasets: author, cardData, citation, createdAt, disabled, description, downloads, downloadsAllTime, gated, lastModified, likes, mainSize, paperswithcode_id, private, siblings, sha, tags, trendingScore, usedStorage, resourceGroup.
  - `list_repo_likers`: "List all users who liked a given repo on the hugging Face Hub." Calls `/api/{repo_type}s/{repo_id}/likers`. Keeps `user`, `fullname`, `avatarUrl`, `isPro` from each item. `token` is optional ("To disable authentication, pass `False`").
  - `list_liked_repos`: "This list is public so token is optional."
  - The `User` dataclass has no creation-date field, although the overview endpoint returns `createdAt` (E03).
- Concluded: field meanings for `downloads`, `downloadsAllTime`, `likes`, `createdAt` come from the client docstrings, not from Hub docs. `trendingScore` has no definition beyond its name.

## E05. Rate limits

- Checked: https://huggingface.co/docs/hub/rate-limits (fetch agent).
- Came back: three buckets (Hub APIs, Resolvers, Pages). "All values are defined over 5-minute windows." Anonymous per IP: 500 API, 3,000 Resolvers, 100 Pages, with the note that anonymous and free limits "are subject to change over time depending on platform health". The page dates the table "September '25". Headers follow the IETF draft: `RateLimit: "api|pages|resolvers";r=[remaining];t=[seconds remaining until reset]` and `RateLimit-Policy: "fixed window";"api|pages|resolvers";q=[total];w=[window seconds]`. Over the limit returns 429. The page recommends passing `HF_TOKEN` and using `huggingface_hub`. No crawler or polling guidance.
- Concluded: anonymous limit is 500 API calls per 5 minutes per IP. E10 to E16 confirmed the header format live.

## E06. Download counting

- Checked: https://huggingface.co/docs/hub/models-download-stats and https://huggingface.co/docs/hub/datasets-download-stats (fetch agent).
- Came back: models count server-side requests to "query files" (`config.json`, `config.yaml`, `hyperparams.yaml`, `params.json`, `meta.yaml` by default; libraries can override with `countDownloads`). "Every HTTP request to these files, including `GET` and `HEAD`, will be counted as a download." GGUF files are all counted, which "will double count downloads in the case a user performs cloning of a whole repository." No de-duplication is stated for models. Datasets: "we treat all files downloaded by a user (based on their IP address) within a 5-minute window in a given repository as a single dataset download." Neither page states the window shown on repo pages or mentions an all-time count.
- Concluded: model downloads are request counts with no stated de-duplication; dataset downloads are de-duplicated per IP per 5 minutes. The 30-day window comes only from the client docstring (E04).

## E07. Terms, content policy, code of conduct

- Checked: https://huggingface.co/terms-of-service, https://huggingface.co/content-policy, https://huggingface.co/code-of-conduct (fetch agent; quotes kept short).
- Came back: the ToS (effective 15 Sep 2022) has no clause on automated access, scraping, crawling, or rate limits, and no separate API terms page. It links a Supplemental Terms PDF that was **not read**. The content policy (effective 10 Apr 2025), section 5, lists "Incentivizing manipulation of Hugging Face Hub metrics (e.g., exchanging rewards for likes)", "Using unauthorized bot APIs or remote management tools", and "Spam (e.g., ... excessive bulk activity ...)". It also says "Trending content is influenced by the number of likes in the past few days." The code of conduct says nothing about metrics or automation.
- Concluded: nothing read forbids polite anonymous metadata reads. The phrase "unauthorized bot APIs" is undefined; its scope is unknown. The Supplemental Terms are unknown and are a session-2 item for question 13.

## E08. Trending definition

- Checked: docs pages `/docs/hub/index`, `/docs/hub/api`, `/docs/hub/repositories-settings` (fetch agent); forum threads https://discuss.huggingface.co/t/what-factors-determine-the-trending-sort-on-hugging-face-models/126813 and https://discuss.huggingface.co/t/search-trending-models-in-hfapi/65398; web search for an official formula.
- Came back: no docs page defines `trendingScore`. Thread 126813 (22 Nov 2024) has no staff answer; the only reply says "it's probably not publicized." Thread 65398 (Dec 2023) points to `/api/trending` and gives no formula. The only official statement found is the content-policy sentence in E07.
- Dead end: https://levelup.gitconnected.com/hugging-faces-top-trending-model-had-17-924-downloads-fifth-place-had-393-062-20a6a7299866 returned HTTP 403 and was not read.
- Concluded: the formula is undocumented. Unknown beyond "influenced by likes in the past few days".

## E09. Lever: budgeted call script

- Checked: wrote `tools/hubcall.sh`. Ran it on four forbidden URLs before any real call: a `/resolve/` config file, a `/likers` path, a `/tree/` path, and `/api/users/x/overview`.
- Came back: all four printed `REFUSED: not a list/detail metadata URL` and exited 2. No request was sent.
- Concluded: the allowlist blocks file, liker, tree, and user URLs.

## E10. API call 1: trending models, default fields

- URL: `https://huggingface.co/api/models?sort=trendingScore&direction=-1&limit=3`
- Time 2026-11-26T22:07:54Z. HTTP 200. `RateLimit: "api";r=499;t=114`. `RateLimit-Policy: "fixed window";"api";q=500;w=300`. `Link: <...&cursor=...>; rel="next"`.
- Shape: array of 3 objects with keys `_id, id, likes, trendingScore, private, downloads, tags, pipeline_tag, library_name, createdAt, modelId`. No `lastModified`, no `downloadsAllTime` by default. `trendingScore` values were 1397.5, 1231, 504, so the field is not always an integer. `createdAt` is ISO 8601 with milliseconds and `Z`.
- The `cursor` is base64 JSON: `{"$or":[{"trendingScore":504,"_id":{"$gt":"..."}},{"trendingScore":{"$lt":504}},{"trendingScore":null}]}`. Pagination is keyset on `(trendingScore, _id)`.
- Concluded: the list endpoint works anonymously. The client docstring types `trending_score` as `int`, but the live value is fractional.

## E11. API call 2: trending models, expanded

- URL: `https://huggingface.co/api/models?sort=trendingScore&direction=-1&limit=3&expand[]=downloads&expand[]=downloadsAllTime&expand[]=likes&expand[]=trendingScore&expand[]=createdAt&expand[]=lastModified&expand[]=author`
- Time 22:08:00Z. HTTP 200. `RateLimit: "api";r=499;t=46`. Same policy. `Link` rel=next present.
- Shape: keys `_id, id, author, lastModified, likes, trendingScore, downloads, downloadsAllTime, createdAt`. With `expand`, the default keys (`tags`, `pipeline_tag`, ...) are dropped and only the requested ones return. All three repos were created 6 to 12 days earlier, and in all three `downloads == downloadsAllTime`.
- Concluded: `expand` works on the list endpoint and controls the key set exactly. Equality of the two download fields for repos younger than 30 days fits a trailing 30-day `downloads`.

## E12. API call 3: model detail, expanded

- URL: one model detail call, `GET /api/models/{namespace}/{repo}`, with the same expand list as E11 plus `author`. The repo id is omitted from this public log. It was chosen as a long-lived, widely known repo, and it is not a subject of the study.
- Time 22:08:06Z. HTTP 200. `RateLimit: "api";r=498;t=101`. No `Link`.
- Shape: keys `_id, author, createdAt, downloads, downloadsAllTime, id, lastModified, likes, trendingScore`. `downloads` 32,586,689; `downloadsAllTime` 987,599,182; `likes` 4,379; `trendingScore` 16; `createdAt` `2022-03-02T23:29:04.000Z`; `lastModified` `2024-02-19T10:57:45.000Z`.
- Concluded: for an old repo the two download fields diverge, as the docstrings say. `createdAt` equals the documented floor (E04), so for repos older than March 2022 it is not the real creation date.

## E13. API call 4: newest models

- URL: `https://huggingface.co/api/models?sort=createdAt&direction=-1&limit=3&` plus the six expand values from E11 minus `author`.
- Time 22:08:14Z. HTTP 200. `RateLimit: "api";r=499;t=114`. `Link` rel=next with cursor `{"_id":{"$lt":"..."}}`.
- Shape: as E11 without `author`. The three newest repos were created 5, 6, and 25 seconds before the call. All counters were 0, and `trendingScore` was 0, not null.
- Concluded: new repos appear in the `createdAt` sort within seconds. The `createdAt` cursor pages by `_id`.

## E14. API call 5: trending datasets

- URL: `https://huggingface.co/api/datasets?sort=trendingScore&direction=-1&limit=3&` plus the E13 expand values.
- Time 22:08:14Z. HTTP 200. `RateLimit: "api";r=499;t=28`. `Link` rel=next.
- Shape: keys `_id, createdAt, downloads, downloadsAllTime, id, lastModified, likes, trendingScore`. A dataset created 20 days earlier had equal download fields. Datasets created 39 days and about 180 days earlier had `downloadsAllTime > downloads`. `trendingScore` 30.5 again shows fractions.
- Concluded: datasets expose the same counters as models, with the same 30-day versus all-time pattern.

## E15. API call 6: trending Spaces with `downloads` (deliberate probe, HTTP 400)

- URL: `https://huggingface.co/api/spaces?sort=trendingScore&direction=-1&limit=3&expand[]=likes&expand[]=trendingScore&expand[]=createdAt&expand[]=lastModified&expand[]=downloads`
- Time 22:08:20Z. HTTP 400. `RateLimit: "api";r=499;t=7`. Same policy.
- Body: `Invalid option: expected one of "author"|"cardData"|"datasets"|"disabled"|"lastModified"|"createdAt"|"likes"|"private"|"region"|"runtime"|"sdk"|"siblings"|"sha"|"subdomain"|"tags"|"trendingScore"|"models"|"resourceGroup"|"visibility"|"xetEnabled" → at expand[4]`.
- Concluded: Spaces have no `downloads` field. The 400 body is the live list of valid Space expand values. The call cost one unit of budget; it answered the question it tested.

## E16. API call 7: trending Spaces, valid expand

- URL: `https://huggingface.co/api/spaces?sort=trendingScore&direction=-1&limit=3&expand[]=likes&expand[]=trendingScore&expand[]=createdAt&expand[]=lastModified`
- Time 22:08:27Z. HTTP 200. `RateLimit: "api";r=499;t=87`. `Link` rel=next.
- Shape: keys `_id, createdAt, id, lastModified, likes, trendingScore`. In one of three Spaces, `createdAt` (2026-09-28) is later than `lastModified` (2026-08-28).
- Concluded: for Spaces the only popularity counter is `likes`. `createdAt` can be later than `lastModified`; the reason is unknown (a rename, transfer, or duplication are guesses, not checked).

## E17. Rate-limit header behaviour across calls 1 to 7

- Checked: the `RateLimit` header and the `via` / `x-amz-cf-pop` headers saved in `data/calls/*.headers`.
- Came back: across 33 seconds, `r` was 499, 499, 498, 499, 499, 499, 499 and `t` was 114, 46, 101, 114, 28, 7, 87. A single 300-second fixed window would give `r` falling by one per call and `t` falling with the clock. Responses came through several CloudFront edges (six `IAD55-P8`, one `ZAG51-P2`).
- Concluded: the remaining-quota header does not behave like one per-IP counter as seen from this machine. Cause unknown. It may be per edge or per backend, or this sandbox's egress IP may vary. A poller must still treat each `r` as authoritative and back off at the lowest value seen.

## E18. API call budget

- Session 1 used 7 API calls (6 HTTP 200, 1 HTTP 400, 0 HTTP 429). The study budget of 10 has 3 calls left for session 2. No file, LFS, resolver, liker, or user endpoint was requested.

## E19. May 2026 typosquat case (HiddenLayer)

- Checked: https://www.hiddenlayer.com/insight/malware-found-in-trending-hugging-face-repository-open-oss-privacy-filter (fetch agent).
- Came back: published 7 May 2026, updated 8 May 2026. `Open-OSS/privacy-filter` "reached the #1 trending position on Hugging Face with approximately 244K downloads and 667 likes in under 18 hours." Like breakdown by username pattern: "firstname-lastname###: 504", "adjectivenoun####: 153", "Other: 10", "Total: 667". The accounts are called "suspected inauthentic engagement accounts" and follow "predictable, auto-generated naming patterns". Downloads were "almost certainly artificially inflated". HiddenLayer reported to HF's security team, "who confirmed the repository violated their terms of service and have since removed it."
- Dead end: https://thehackernews.com/2026/05/fake-openai-privacy-filter-repo-hits-1.html returned HTTP 403.
- Concluded: the handoff's "657 of 667" is 504 + 153, a sum HiddenLayer's table implies but never states. HiddenLayer's attribution rests on username patterns, not on account creation dates or like timestamps. Its download-inflation claim gives no stated measurement.

## E20. October 2026 campaign (Pluto Security)

- Checked: https://pluto.security/blog/hugging-face-malware-campaign-load-mine/ and https://bleepingcomputer.com/news/security/hugging-face-malware-campaign-returns-to-hijack-gpus-for-crypto-mining (fetch agent). Both dated 29 Oct 2026.
- Came back: Pluto: "We tracked 31 malicious repositories across seven Hugging Face accounts." First wave 12 repos, second wave 19 repos. The body says the second wave is "19 repositories across five accounts"; the intro says "four new accounts". Pluto linked the waves through shared mining-pool login and payout wallet, and through backup files left in a test repo. It did not link them by repo names or model cards. Downloads: 29,818 across the 31 repos and 32,376 including 13 linked repos; "That figure measures downloads, not confirmed infections or unique victims." Neither article mentions likes or trending.
- Concluded: the reappearance in that case was found through payload and infrastructure, which is not public Hub metadata. Account names are in Pluto's report and are deliberately not repeated here.

## E21. Historical series

- Checked (fetch agent; dataset landing pages only, no `/resolve/`, `/blob/`, `/raw/`, `/tree/`, or parquet URLs opened). Four community archives were opened. Their URLs are omitted from this public log because each URL contains an account name. Also checked:
  - https://discuss.huggingface.co/t/downloadsalltime-decreasing-day-over-day-for-multiple-public-models-expected-behavior/176918
  - https://github.com/huggingface/huggingface_hub/issues/4365
  - https://huggingface.co/docs/hub/main/publisher-analytics
- Came back:
  - Daily top-20 archive: daily top 20 per type from `/api/trending?limit=20`. Columns `date, author, id, rank, recent_likes` ("last week"), `likes, month_downloads`. First row 2023-07-29. The viewer's last date is 2025-07-02, while the card says "updated daily". Whether it still updates is unknown.
  - Bulk metadata dataset: subsets for models, datasets, spaces, and more, with `downloads, downloadsAllTime, likes, trendingScore, createdAt, lastModified`. The viewer shows no snapshot-date column. Whether past snapshots survive in git history is unknown. A search result reports about 1,227 commits.
  - Weekly 50-model snapshot: weekly, 50 models, columns `snapshot_date, model_id, author, pipeline_tag, downloads, likes, trending_score`. Only 2026-10-11 was visible.
  - Monthly relational dumps: monthly relational dumps from the Hub API and Git. The README does not say whether likes or downloads are stored per snapshot. Unknown.
  - Forum 176918 (18 Jun 2026): `downloadsAllTime` fell day over day for several public models. Issue 4365 (16 Jun 2026, closed the same day): maintainer reply "We got indeed a regression in our analytics, leading to incorrect numbers for some repos from June 1st to 7th" and "Recovery process is still ongoing".
  - Publisher Analytics: "This feature is part of the Team & Enterprise plans." Daily per-repo download CSV (`repoType,repoName,total,timestamp,downloads`), "not deduplicated by user", owner org only. No likes. Request-level logs are an Enterprise Plus add-on.
- Concluded: there is no official public per-repo history of downloads or likes. Community archives cover at most the top 20 or top 50 repos, and their freshness is unknown. Whether any archive captured `Open-OSS/privacy-filter` in May 2026 is unknown. Checking would mean downloading dataset files, which this session's rules forbid.
- **Flag (request-level, for 3E).** The Enterprise Plus request logs carry `hashedIp` and `userAgent` per download. Analysis of that kind is request-level traffic analysis and is out of scope for this study. Do not design anything on it.

## E22. Trackers and dashboards (prior art)

- Checked (web search, then fetch agent). Four tracker pages were opened. Their URLs are omitted from this public log because each URL contains an account name. Also checked:
  - https://www.interconnects.ai/p/how-well-can-we-measure-open-model
- Came back: one dashboard polls "every few hours", stores snapshots in PostgreSQL, and computes "Download velocity (downloads/day trend, not just total)" and "Star acceleration". One guide is a one-off how-to with no stored history. One scheduled actor runs daily or weekly and flags entries "NEW to the trending list since the previous run". One actor is a stateless snapshot. The Interconnects dashboard aggregates open-model adoption data and says "all the measurements we have on open model adoption are incredibly imprecise". It is paywalled past the opening, so whether it uses HF downloads is unknown.
- Dead end: no tracker found that flags anomalous growth or inauthentic likes.
- Concluded: velocity from periodic snapshots already exists. Integrity-oriented measurement was not found.

## E23. Research on fake popularity signals

- Checked (web search, then fetch agent): https://arxiv.org/abs/2412.13459, https://arxiv.org/abs/2505.05897, https://arxiv.org/abs/2603.07919, https://www.tenable.com/blog/how-cyberattackers-inflate-malicious-package-npm-download-counts, https://arxiv.org/abs/2405.13058, https://arxiv.org/abs/2503.15222, https://discuss.huggingface.co/t/spaces-and-models-that-mislead-and-fabricate-performance-numbers-should-be-banned/179766.
- Came back:
  - He et al., ICSE 2026 (StarScout): GHArchive July 2019 to Dec 2024; "6.0 million fake stars and 18,617 repositories with fake star campaigns". Two signatures: low-activity accounts and lockstep co-starring found with CopyCatch (n=50 accounts, m=10 repos, 30-day window). "fake stars only have a promotion effect in the short term (i.e., less than two months) and become a liability in the long term."
  - Swierzy et al., ARES 2025: "many metric categories ... are manipulable with low to moderate effort"; found "a sybil attack comprising more than 70,000 spam packages on npm".
  - Shen and Sood, arXiv Mar 2026: field experiments buying GitHub stars and inflating PyPI downloads; "no discernible impact on downloads" and "no detectable effect on subsequent downloads".
  - Tenable, 28 May 2026: npm "download pumping"; each published version "typically receives between 100 and 150 downloads from automated systems"; one campaign reached about 50,000 downloads.
  - Kadasi et al., ICWSM 2025: users rely on "download counts, likes, or recency"; "model popularity does not necessarily correlate with performance".
  - Osborne et al., 2024: "over 70% of models have 0 downloads, while 1% account for 99% of downloads". Abstract only.
  - Forum 179766 (2 Sep 2026): a user alleges a creator "bought or created 100+ accounts" to reach trending. No staff reply. Unverified.
- Dead end: no paper found that measures fake likes or download inflation on the Hugging Face Hub (one web search; the fetch agent could not search).
- Dead end: a web search surfaced a Hub discussion with a staff reply about "inauthentic likes". It is not cited, because citing it would name a repo on the strength of a user report, not a third-party write-up. Not read.
- Concluded: the GitHub fake-star work is the closest methodological prior art, and it relied on event-level data (who starred what, when) that Hub metadata does not give in bulk. HF has published one policy line on metric manipulation and nothing found on its trending algorithm.
- **Flag (request-level, for 3E).** Detecting download pumping from request patterns, user agents, or IPs is request-level traffic analysis and stays out of scope. Only aggregate counter shapes are in scope.

---

# Session 2, 27 Nov 2026 (Europe/Paris)

Times are UTC. 05:44 UTC is 06:44 in Paris, so every entry below falls on 27 Nov 2026 local time. Same conventions as session 1. This session made one API call (E25), so the study total is 8 of 10.

## E24. Repo state at session 2 start (dead end for the push)

- Checked: `git log`, `git status`, `git remote -v`, `git log origin/main`, `git merge-base main origin/main`, `git diff main origin/main`, `git cat-file -p` on both tips, at 2026-11-27T05:44Z.
- Came back:
  - Local `main` is at `bcc26b7` (parent `0cc8be1`). `origin/main` is at `7610184` (parent `89ac60c`). The brief for this session expected the local HEAD to be `7610184`.
  - `git merge-base` finds no common ancestor. The two histories have the same messages, author and author dates (23:04:26 and 23:15:28 +0100 on 26 Nov 2026), so one is a rewrite of the other.
  - The trees differ in one file. `HANDOFF.md` section 2 on `origin/main` has one more bullet about the owner's personal motivation for the study. `REPORT.md` and `EVIDENCE.md` are identical.
  - E01 records the first commit as `b135cbe`. Neither history contains that SHA now.
  - `git reflog` is empty, so how and when the local rewrite happened is unknown.
- Concluded at 05:44Z: a commit on local `main` could not fast-forward the `origin/main` seen then. The brief forbids force-pushing and rewriting history, and resetting local `main` onto `origin/main` would discard the local rewrite, whose purpose is unknown. So the session 2 commit goes on local `main`. E31 records what the remote held when I checked again.

## E25. API call 8: detail of the removed May 2026 repo

- Why: question 9 asks whether "repos that later disappear" can serve as ground truth. That depends on what the API returns for a repo Hugging Face removed. The only removal confirmed in a cited report is `Open-OSS/privacy-filter` ([HiddenLayer](https://www.hiddenlayer.com/insight/malware-found-in-trending-hugging-face-repository-open-oss-privacy-filter), E19). REPORT A5 said this was not checked in session 1.
- URL: `https://huggingface.co/api/models/Open-OSS/privacy-filter`, through `SESSION_BUDGET=8 tools/hubcall.sh`.
- Time 2026-11-27T05:46:23Z. HTTP 401. Body `{"error":"Invalid username or password."}`. Header `x-error-message: Invalid username or password.` `RateLimit: "api";r=499;t=259`. Same policy as E10. Edge `IAD55-P8`.
- Not tested, to save budget: what the same endpoint returns anonymously for a private repo, for a name that never existed, or for a renamed repo.
- Concluded: the API no longer serves the repo anonymously. It answers with an authentication error, not 404 or 410, so the response does not say the repo was removed. That the same 401 comes back for private or never-existing repos is a guess, not checked. If it holds, "disappeared" cannot be told apart from "made private" or "deleted by its owner" with anonymous calls. Budget left: 2 calls.

## E26. Supplemental Terms

- Checked:
  - https://huggingface.co/terms-of-service, through a fetch agent, to find the link. It points to `https://cdn-media.huggingface.co/landing/assets/Supplemental+Terms.pdf`. The agent got the PDF (HTTP 200) but could not read its compressed text. I extracted it locally with `pdftotext`. SHA-256 `4b3b636f...0834df`.
  - The PDF's link annotations, read with a short Python regex over the file, name four sibling PDFs: Hub Premium Features, Enterprise Hub, Enterprise Plus and Inference Services.
  - `curl -A '<study UA>'` on the Hub Premium Features PDF (HTTP 200, 81,544 bytes) and the Enterprise Hub PDF (HTTP 200, 154,887 bytes). Both are public CDN documents, not repo files and not API calls. Extracted with `pdftotext`. Grepped case-insensitively for `bot|scrap|crawl|automat|rate.?limit|api|data min|metric|like|download|trending|manipul`.
  - https://huggingface.co/privacy, through the fetch agent.
- Came back:
  - The Supplemental Terms PDF is a one-page preamble, "Effective Date: April 28, 2025". It says these terms "shall prevail" over the terms of service in a conflict. It holds no substantive clause. It only links the four service-specific documents.
  - Hub Premium Features is effective November 14, 2026 (398 words). Enterprise Hub is effective April 28, 2025 (1,765 words). The grep found no clause on bots, scraping, crawling, automated access, APIs, rate limits, data mining, metrics, likes, downloads or trending. The only hits were "automatic" renewal and "automatically renewed", which are about billing.
  - Enterprise Plus and Inference Services were not read. They govern paid services this study does not use.
  - Privacy policy, effective March 28, 2023, per the agent: "If you decide to share your information or content publicly, and if you decide to include Personal Information, you understand that anyone may view this information." The agent found no clause saying usernames or likes are public.
  - The phrase "unauthorized bot APIs" appears in none of the documents read.
- Concluded: none of the terms read limits anonymous, read-only metadata calls. The scope of the content policy's "unauthorized bot APIs" (E07) is still undefined, so whether it could cover a poller is unknown. The two unread supplemental documents are unknown.

## E27. Volume estimate (an estimate from sample payload size and planned cadence, not a pilot measurement)

- Ran: `python3 -I tools/estimate_volume.py data/calls` at 2026-11-27T05:45Z. The script was already in the working tree, uncommitted. I read it in full first. It reads the session 1 sample bodies and headers (calls 01 to 07) and prints arithmetic only, with no repo IDs.
- Inputs it measured from the samples:
  - model object with 7 expand keys including `author`: 262, 251 and 240 bytes, mean 251 (n=3, E11);
  - `pipeline_tag` and `library_name` from the default call: a mean of 58 bytes more per object (n=3, E10);
  - planned model object: 251 + 58 = 309 bytes;
  - dataset object with 6 keys: mean 229 bytes (n=3, E14). Space object with 4 keys: mean 176 bytes (n=3, E16);
  - saved response headers: 9,282 bytes over 7 files, so 1,326 bytes per call;
  - repo id length: mean 26.8 characters (n=12). Every `_id` sampled is 24 characters, which fits `FixedString(24)`.
- Uncompressed row width for the schema in REPORT question 10: 92 bytes of fixed-width columns + 28 bytes of `repo_id` (26.8 + a 1-byte length prefix) = 120 bytes. The fixed part is 1 + 4 + 24 + 4 + 9 + 9 + 8 + 8 + 9 + 3 + 1 + 12, with each `Nullable` adding 1 byte and each of the three `LowCardinality` columns counted as a 4-byte index.
- Assumptions, none verified: 100 objects per page, as in the example URL in HANDOFF section 3. Section 5 names the two lists and has no URL. Session 1 only used `limit=3`, and the maximum page size is untested. Trending pagination reaches rank 1,000 through the `Link` cursor (the cursor exists, E10, but paging depth was not tested); a month is 30 days; every model object carries `author`, `pipeline_tag` and `library_name`; repos in both lists are counted twice, so row counts are upper bounds.
- Pilot cadence, HANDOFF section 5 (every 6 hours, top 100 trending models + newest 100 models):
  - calls: 2 per poll × 4 polls = 8 per day; × 30 = 240 per month;
  - rows: 200 × 4 = 800 per day; × 30 = 24,000 per month;
  - raw JSON and headers: (200 × 309 + 2 × 1,326) = 64,452 bytes per poll, × 4 = 0.26 MB per day, × 30 = 7.7 MB per month;
  - uncompressed rows: 800 × 120 = 96,000 bytes, about 0.10 MB per day; × 30 = 2.9 MB per month;
  - quota: 2 calls out of 500 per 5-minute window = 0.4%.
- Denser cadence (hourly; top 1,000 trending models + newest 100 models + top 100 trending datasets + top 100 trending Spaces):
  - calls: (10 + 1 + 1 + 1) = 13 per poll × 24 = 312 per day; × 30 = 9,360 per month;
  - rows: 1,300 × 24 = 31,200 per day; × 30 = 936,000 per month;
  - raw JSON and headers: (1,100 × 309 + 100 × 229 + 100 × 176 + 13 × 1,326) = 397,638 bytes per poll, × 24 = 9.55 MB per day, × 30 = 286.6 MB per month;
  - uncompressed rows: 31,200 × 120 = 3.74 MB per day; × 30 = 112.1 MB per month;
  - Correction, E35: the products of these inputs are 9.54 MB per day and 286.3 MB per month of raw JSON, and, at the rounded width of 120 bytes, 112.3 MB per month of rows. 112.1 MB matches the unrounded width of 119.8 bytes. The 286.6 MB figure does not match 397,638 × 24 × 30.
  - quota: 13 out of 500 = 2.6% if one poll's calls land in one window.
- Fix: the script averaged every `*.headers` file in `data/calls/`. After call 8 (E25) that glob would also pick up the 401 response, so a rerun would print a different header mean. I limited it to calls 01 to 07. The figures above came from the run before call 8 and do not change.
- Checked by hand: I recomputed the per-poll bytes, calls, rows and row width above from the printed inputs. They match the script's output. I found no arithmetic error in those per-poll products, so the script is committed unchanged. E35 later found that the denser monthly products printed in this entry do not match those inputs.
- Cadence arithmetic used for signal S4 and question 11: the May 2026 repo reached #1 trending in under 18 hours (E19). 18 h / 6 h = 3 polls at the pilot cadence; 18 h / 1 h = 18 polls at the denser cadence. These are upper bounds on the snapshots that fall inside such a rise.
- Limits of the estimate. Each per-type size rests on 3 objects. The spread for the main model sample is 240 to 262 bytes. ClickHouse's compressed size on disk is unknown, because no ClickHouse ran (E28). Whether 100 newest models per poll covers all new models is unknown. In E13 the three newest repos were created within 25 seconds of each other, which suggests it does not, but that is one sample.
- Concluded: under both cadences the data is small. These are estimates. The pilot would replace them with measured figures.

## E28. ClickHouse availability (dead end for validating SQL)

- Checked: `which clickhouse clickhouse-local` at 2026-11-27T05:45Z. Neither is installed. The brief forbids starting a ClickHouse container this session.
- Concluded: the schema and queries in REPORT questions 10 and 12 were written against the ClickHouse documentation as I know it. They were not executed, so they are unvalidated. The first pilot step is to run them.

## E29. Ground truth inventory (no new sources)

- Checked: E19, E20, E23 and E25 again, for labels that could evaluate a signal.
- Came back:
  - One repo has a public, third-party label for metric manipulation: `Open-OSS/privacy-filter`, from [HiddenLayer](https://www.hiddenlayer.com/insight/malware-found-in-trending-hugging-face-repository-open-oss-privacy-filter). The label for its likes rests on username patterns, and the label for its downloads gives no measurement (E19).
  - Pluto's 31 repos are labelled as malware, not as metric manipulation. Pluto does not mention likes or trending (E20).
  - The forum allegation in E23 is unverified and names nobody in a third-party report.
  - Hugging Face publishes no list of removals or enforcement actions that was found (E23).
  - The removed repo answers with HTTP 401 (E25).
- Concluded: one positive label exists for metric manipulation, and it predates any snapshot this study could take (A5). No verified negatives exist. Precision and recall cannot be measured from public data.

## E30. Skill selection (process note)

- Checked: the pstack skills directory for this environment (`architect`, `arena`, `figure-it-out`, `how`, `interrogate`, `swarm`, `technical-writing`, `unslop`, the `principle-*` leaves and others).
- Chose: the Investigation playbook in `poteto-mode`, since the deliverable is a cited answer and not code. `principle-explain-the-number` for question 11. `unslop` for the prose. No skill fits schema drafting without a running database, so I did that directly. I skipped prototype and swarm skills, because the brief forbids a pilot and a ClickHouse container.

## E31. Remote state before the session 2 push

- Checked at 2026-11-27T05:51Z: `git fetch origin`, `git rev-parse origin/main`, `git ls-remote origin`, `git push --dry-run origin main`, `git reflog show --date=iso refs/remotes/origin/main`.
- Came back:
  - `git ls-remote` shows the remote `main` at `bcc26b7`, the same as local `main`. `git push --dry-run` printed "Everything up-to-date".
  - The remote-tracking reflog has two entries. At 06:44:05 +0100 it says "fetch origin: forced-update" to `7610184`. At 06:44:29 +0100 it says "update by push" to `bcc26b7`.
  - This session ran no push and no fetch before 05:51Z. Its git commands at 06:44 were read-only (`status`, `log`, `diff`, `merge-base`, `cat-file`, `config`).
- Concluded: another process, not this session, fetched from this clone and then pushed `bcc26b7` over `7610184` at 06:44:29 Paris time. That push replaced the remote history, so it was a force-push. Who ran it is unknown. `7610184` survives locally as an object. The divergence in E24 is gone. The session 2 commit, whose parent is `bcc26b7`, is a fast-forward of the remote as it stands now, so it is pushed with a plain `git push origin main`. The maintainer should confirm the 06:44 force-push was intended, since it dropped the extra HANDOFF bullet from the remote.

## E32. ClickHouse SQL validation in CI prep (2026-11-27)

- Checked: extracted question 10 schema and question 12 queries into `sql/schema.sql` and `sql/queries/*.sql`. Loaded a synthetic fixture in `tests/fixture.sql` (fake `synthetic-org/model-####` ids only). Ran them against ClickHouse 26.12.1 via the official standalone binary on this agent, then wired `.github/workflows/sql.yml` with a `clickhouse/clickhouse-server` service container.
- Came back: `sql/schema.sql`, `tests/fixture.sql`, query 12b, and query 12c executed with no error. Query 12a failed on first run.
- Failure: query 12a (`sql/queries/12a_growth_anomalies.sql`). ClickHouse error code 47 (`UNKNOWN_IDENTIFIER`). Message: `JOIN ... USING (day, repo_type, pipeline_tag, age_bucket) using identifier 'day' cannot be resolved from right table expression` in the `mad` CTE and the final joins.
- Fix: replaced `INNER JOIN ... USING (...)` with explicit `ON` equality on `day`, `repo_type`, `pipeline_tag`, and `age_bucket` in the `mad` CTE and in the final `peers` and `mad` joins. Updated the matching block in `REPORT.md` question 12a. Re-ran 12a successfully.
- Concluded: E28 is no longer a dead end for syntax checks. CI can run schema, fixture, and all three queries on each change. Pilot measurements still need a live poller.
- Correction, 27 Nov 2026 (E40): this entry has a date and no time. The binary was a master build from `builds.clickhouse.com/master`, not an official release, and its full version was not recorded. E36 records the same `JOIN ... USING` failure and fix.

## E33. ClickHouse CI service credentials (2026-11-27)

- Checked: first GitHub Actions run on PR #1. The `clickhouse/clickhouse-server:latest` service became healthy, but `curl http://localhost:8123` never succeeded within 60 seconds.
- Came back: container log line from the entrypoint: `neither CLICKHOUSE_USER nor CLICKHOUSE_PASSWORD is set, disabling network access for user 'default'`. The in-container health check still passed; HTTP from the runner did not.
- Fix: set `CLICKHOUSE_USER` and `CLICKHOUSE_PASSWORD` on the service container. Use the same password on `clickhouse client`, on the health command, and on the readiness `curl` with basic auth.
- Concluded: not a SQL change. Workflow-only.
---

# Public-release pass, 27 Nov 2026

Times below are UTC. No request was sent to `https://huggingface.co/api/`. E25 left 2 API calls. They are still unused.

## E34. Forum thread on download-counter refresh (documentation read, not an API call)

- Checked: https://discuss.huggingface.co/t/how-often-are-model-download-statistics-updated/179988 at 2026-11-27T13:57Z. This is a forum page, not a `/api/` call, so it does not spend the study budget.
- Came back: the thread asks how often the "Downloads last month" counter is updated. There is one reply, dated 7 Sep. The fetched text does not label the author as staff. The author's name is omitted from this public log. The reply says, in substance, that Hugging Face does not publish a fixed update schedule or timezone for that counter, that it is a rolling 30-day count, and that new downloads can appear after a delay.
- Concluded: no source read for this study states the refresh interval. The reply is not an official schedule. Section A2's earlier "got no staff answer" was stronger than this fetch supports. The report now says the fetched text does not label the author as staff.

## E35. Monthly volume products recomputed from E27's inputs

- Checked: the denser-cadence inputs printed in E27, with Python integer arithmetic, on 27 Nov 2026. No sample payload was re-read. `data/` was not on disk.
- Came back:
  - 1,100 × 309 + 100 × 229 + 100 × 176 + 13 × 1,326 = 397,638 bytes per poll.
  - 397,638 × 24 = 9,543,312 bytes per day = 9.543312 MB, which is 9.54 MB to two decimals. × 30 = 286.29936 MB, which is 286.3 MB to one decimal.
  - Unrounded row width: 92 + 26.8 + 1 = 119.8 bytes. 31,200 × 119.8 × 30 / 1,000,000 = 112.1328 MB, which prints as 112.1 MB.
  - Rounded width of 120 bytes: 31,200 × 120 × 30 / 1,000,000 = 112.32 MB, which is 112.3 MB to one decimal. The same product per day is 3.744 MB, which prints as 3.74 MB.
- Concluded: REPORT question 11 now prints 9.54 MB per day, 286.3 MB per month, and 112.3 MB per month, and it says 120 is the rounded width. E27's 9.55, 286.6 and 112.1 stay in that entry as what was printed at the time.

## E36. Local execution of the study SQL (not an API call)

- Checked: ClickHouse local binary, `SELECT version()` returned `26.12.1.729`. Then two runs, schema plus `tests/fixture.sql` plus a query, with a fresh data directory each time.
- Came back:
  - The question 12a text that used `JOIN ... USING (day, repo_type, pipeline_tag, age_bucket)` exited 47. Code 47 is `UNKNOWN_IDENTIFIER`. The message says the identifier `day` cannot be resolved from the right table expression.
  - `sql/queries/12a_growth_anomalies.sql` uses explicit `ON` instead. With the twelve synthetic models sharing one `created_at`, so they fall in one age bucket, the schema, the fixture and the three query files exited 0. stderr was empty. Query 12a returned 12 rows, query 12b returned 1 row, and query 12c returned 1 row. Repo ids from that output are not copied here.
- Not checked: whether `toNullable` yields NULL on the first poll, whether `argMaxMerge(likes_last) - argMinMerge(likes_first)` equals the day's like change, and whether a deduplication token or `ReplacingMergeTree` makes a retried insert idempotent.
- Concluded: the statements in `sql/` execute on this ClickHouse version. The three behaviours above remain unchecked. This is not a pilot measurement.

## E37. What this pass did not call

- Checked: the study ledger convention in the preamble, and E25's remaining budget.
- Came back: this pass made 0 calls to `https://huggingface.co/api/`. Budget left: 2. No employer is named in REPORT.md, EVIDENCE.md or HANDOFF.md.
- Concluded: third-party archive and tracker account names were removed from REPORT.md and EVIDENCE.md in this pass. The cited public case `Open-OSS/privacy-filter` stays. Official Hub documentation links and the official client issue stay, because they are the cited sources for field definitions and the June 2026 regression. The local git login was removed from E01 and from HANDOFF.md.
- Correction, 27 Nov 2026 (E40): the names were removed from the current files only. Earlier commits reachable from `main`, and from a pushed feature branch, still contain them. Removing them needs a history rewrite and a force-push, which is the owner's decision.

---

# Hostile review pass, 27 Nov 2026

Times below are UTC. No request was sent to `https://huggingface.co/` or `https://huggingface.co/api/`. E25 left 2 API calls. They are still unused.

## E38. Study SQL on adversarial synthetic rows (not an API call)

- Checked: the `clickhouse` binary from `https://builds.clickhouse.com/master/amd64/clickhouse`, the same URL `sql.yml` uses. `SELECT version()` returned `26.12.1.736`. That is a later master build than E36's `26.12.1.729`. Every run used `clickhouse local` with a fresh `--path`. First a probe on the `origin/main` schema, then `tests/test_sql.py` on the branch schema at 2026-11-27T15:12Z. All rows are synthetic.
- Came back on the `origin/main` schema and queries:
  - `d_likes` and `d_downloads_all_time` are `Nullable(Int64)`. The first poll gave NULL for both. Likes 10 then 7 gave -3. `downloads_all_time` 500 then 480 gave -20.
  - Same `repo_id`, new `hub_oid`, likes 7 then 0: the view gave `d_likes` -7 and `d_downloads_all_time` -480 across the two `_id` values.
  - The same `VALUES` block inserted twice: `hub.snapshots` held both copies, and `countMerge(polls)` doubled.
  - With `non_replicated_deduplication_window` on `hub.snapshots` only, the table kept one copy and `hub.daily` still counted both. With the setting on both tables, both kept one copy.
  - Query 12b on `tests/fixture.sql` returned `repos` 24 for 12 synthetic repos polled twice.
  - Query 12a split a repo whose deltas crossed the 48-hour age edge within one day into two rows. The new test for this fails on the `origin/main` query.
- Came back on the branch (14 tests in `tests/test_sql.py`, all passed):
  - A recreated repo starts a new series with NULL deltas.
  - A retried insert lands once in both tables. A new poll with the same counters at a new `polled_at` is kept.
  - A missing poll gives one delta of 43,200 seconds. A NULL `downloads_all_time` makes that delta NULL for its own poll and the next one, and leaves `d_likes` alone.
  - `argMaxMerge(likes_last) - argMinMerge(likes_first)` is the change from the day's first poll to its last. It left out 6 likes between the previous day's last poll and the day's first poll. A day with one poll read 0.
  - 12a gives one row per repo per day, a rate of 36 likes over 18 hours as 2.0 across a missing poll, the same output with a duplicate poll, and a like drop as a negative rate.
  - 12b counts 3 repos polled 4 times as 3, so the group is suppressed. With NULL `downloads` on the last poll, the likes-per-download quantiles print as null in JSON, not as a stale value from an earlier poll.
  - Schema, `tests/fixture.sql` and each query file exited with empty stderr. 12a returned 12 rows, 12b 1 row with `repos` 12, and 12c 1 row.
- Concluded: the three behaviours E36 left unchecked are now checked on synthetic rows. Two were wrong (retries, the rollup's reading as a daily change). Three bugs were fixed: the delta series key, the 12a age bucket, and the 12b row count. This is not a pilot measurement.

## E39. Collector edge cases with a fake transport (not an API call)

- Checked: `python3 -m unittest discover -s tests` at 2026-11-27T15:12Z, Python 3. `tests/test_poll.py` replaces `socket.socket` and `socket.create_connection` with a function that fails the test. The new tests pass a fake opener to the real `http_get`.
- Came back: 57 tests ran, 43 passed and 14 skipped. The 14 skipped are `tests/test_sql.py`, which needs `CLICKHOUSE_BIN`. On the `origin/main` collector, three of the new tests failed. `user_agent_for` built a User-Agent from an empty or non-email contact, because only `main` checked it. A body over 2 MiB and a truncated read escaped `run` as exceptions instead of exit code 1.
- Concluded: both are fixed. The 429 path makes no second request, and it sleeps Retry-After, else the `RateLimit` reset, else 300 seconds, capped at 300. Dry run makes no request and creates no folder. A null `trendingScore` fails the whole poll and writes nothing. E10's cursor has a `trendingScore: null` branch, so a null may occur in a list. That is an inference, not observed.

---

# Fix pass after the second hostile review, 27 Nov 2026

Times below are UTC from `date -u`. No request was sent to `https://huggingface.co/` or `https://huggingface.co/api/`. E25 left 2 API calls. They are still unused. Network calls went to GitHub (`gh`, the release API) and to the Docker Hub tag API only.

## E40. Fixes for the review findings, local runs (not an API call)

- Checked: Python 3.13.5. ClickHouse `clickhouse local` 26.11.4.11 from `clickhouse-common-static-26.11.4.11-amd64.tgz`, the release tarball. Its SHA-256 is `ea67a823680dcb8d23e39dd05a4357a92c1485de1c5b0210ee97066afb0ed3fc`, the digest GitHub lists for that release asset. The Docker Hub tag `clickhouse/clickhouse-server:26.11.4.11` has index digest `sha256:630693b4a8bce41954fe497ed371918aefe99434139d2da5786276459722fbb6`. Each code fix landed after a test that failed on the code before it.
- Came back, test counts:
  - Before, at 18:15Z on `d57a059`: `python3 -B -m unittest discover -s tests` ran 57 tests, OK, 14 skipped. With `CLICKHOUSE_BIN` set to 26.11.4.11 and `HUB_SQL_REQUIRED=1`: 57 ran, OK, none skipped.
  - After, at 18:29Z: 68 ran, OK, 19 skipped. With the binary: 68 ran, OK, none skipped.
- Came back, failing before the fix:
  - 12a with 11 peers at one rate and one repo at 50 likes/h: MAD 0, and the first row was a flat peer, not the burst. After the fix the burst is first with a finite score, and the flat peers score 0. When every peer is equal the score stays NULL.
  - The CI fixture also has MAD 0 in 12a. After the fix its first row has `robust_z` 8.94.
  - A rename with the same `hub_oid` gave NULL `d_likes` on the new name. After the fix it gives the 5-like delta.
  - A NULL trending score inserted into `hub.snapshots` read back as 0, in the table and in `hub.daily`. After the schema change it reads back as NULL.
  - 12c on rows polled in 2020 returned 0 rows, because it read `now()`. After the fix it returns the one pair.
  - Seven collector tests failed on the old poller. No `raw-<stamp>/index.jsonl` existed in three of them. A null `trendingScore` exited 1. A page of 1 item for `limit=100` printed no warning. A second run after a 429 fetched again. Fifty item targets dry-ran with no refusal.
  - The loader test saw `--password` and the value on the fake client's argv.
  - The body limit message said 2 MiB for a 2,000,000-byte limit.
- Came back, password probe: a local ClickHouse 26.11.4.11 server with no password on user `default`. The client with no `CLICKHOUSE_PASSWORD` printed `26.11.4.11`. With `CLICKHOUSE_PASSWORD=wrong-probe` in the environment it failed with code 516, `AUTHENTICATION_FAILED`. So the client reads the variable, and the loader no longer passes `--password`.
- Came back, CI step: the new install step run locally, with `curl` swapped for a copy of the same tarball, printed `OK` from `sha256sum -c` and version `26.11.4.11`. Both workflow files parse as YAML.
- Not checked: whether the Hub accepts the 9-key model expand set or returns 100 items for `limit=100`. Whether a renamed repo keeps its `_id`. Whether the code runs on Python 3.11 or 3.12 locally. The "gone covers most of the newest list" part of 12c, which needs live turnover.
- Concluded: R2, R3, R5, R7, R12, R13, R15 and R17 are fixed in code with regression tests. R6 is partly fixed. The claims in R8, R10, R11, R14, R16, R18, R19 and R20 are corrected in the text. R1 and R21 need a history rewrite and stay open.

## E41. CI runs for this pass

- Checked: `gh run list` and `gh run view` for the branch, and one control run.
- Came back:
  - The last CI runs that executed are on `d57a059`, from 15:14Z. "ClickHouse SQL" run 46023099698 succeeded. Its server printed `26.11.4.11` and its `clickhouse local` printed `26.12.1.736`, and `tests.test_sql` ran 14 tests, OK. "Collector tests" run 46023099852 ran 57 tests, OK, 14 skipped.
  - On `f1a7014`, the first head of this pass, both workflows failed in about 2 seconds: runs 46049464644, 46049464686, 46049470990 and 46049471034. Each job had no runner name and no steps, and no log was available. A rerun of 46049470990 failed the same way.
  - Control: `collector.yml` dispatched on `main`, whose files this pass did not change, as run 46049719524. It failed the same way, with no runner and no steps.
  - The token in this session cannot read check-run output or Actions billing (HTTP 403).
- Concluded: the jobs did not start, on this branch or on `main`. So the cause is outside the workflow files, at the account or repository level. A spending limit or minutes quota for a private repo is a guess, not checked. No CI run has executed the pinned workflows yet. The local runs in E40 are the evidence for this pass.

## E42. Local run of both workflows while GitHub Actions jobs do not start (not an API call)

- Checked, at 22:53Z on 27 Nov 2026, on `a388af3`, from a clean worktree with `tools/ci-local.sh` copied in: `tools/ci-local.sh`. The script repeats each workflow's steps on the project box with Docker.
- Came back:
  - `test` (collector.yml) in `python:3.12-slim`, Python 3.12.16: `python3 -B -m unittest discover -s tests -v` ran 68 tests, OK, 19 skipped. `bash -n collector/load_clickhouse.sh` exited 0.
  - `sql` (sql.yml): service container from `clickhouse/clickhouse-server:26.11.4.11@sha256:630693b4...`. The release tarball passed `sha256sum -c` against `CLICKHOUSE_TGZ_SHA256`. Server and `clickhouse local` both printed `26.11.4.11`. Schema, fixture and the three queries exited 0. `tests.test_sql` with `HUB_SQL_REQUIRED=1` in `python:3.12-slim` ran 19 tests, OK.
- Differences from a runner: Docker on the project box, not an Ubuntu runner VM. The test steps run in `python:3.12-slim` rather than on the runner's Python. The service ports are not published; the client reaches the server on its bridge address. The path filters are not applied.
- Not done: the GitHub token of this session gets HTTP 403 on creating a commit status, so no `local-ci/*` status was set.
- Concluded: both jobs pass locally on `a388af3`. This is not a GitHub Actions run; E41 still holds for Actions.

## E43. Clean clone and the Python 3.11 floor (not an API call)

- Checked, on 29 Nov 2026, on `218335b`, in a fresh `git clone` of `origin` with `cursor/hostile-review-tests` checked out: the README steps run as written, then the collector suite in two official Python images, each run as `docker run --rm --user <uid>:<gid> -e PYTHONDONTWRITEBYTECODE=1 -v "$PWD:/w" -w /w python:<v>-slim python3 -B -m unittest discover -s tests`.
- Came back:
  - Host Python 3.13.5, no `clickhouse` on `PATH`: `python3 -m unittest discover -s tests` ran 68 tests, OK, 19 skipped. `HUB_SQL_REQUIRED=1 python3 -m unittest tests.test_sql` ran 19 tests, 19 failures, as expected with no ClickHouse binary.
  - The README dry run with `--user-agent-contact you@example.com` printed the two planned GET URLs and exited 0. With the literal text `<approved address>` the shell reads `<` as a redirect, so the step does not run as pasted.
  - `python:3.11-slim` (`sha256:70328419...`), Python 3.11.18, at 08:02:52Z: 68 tests, OK, 19 skipped.
  - `python:3.10-slim` (`sha256:6ff50646...`), Python 3.10.22, at 08:02:55Z: `tests.test_poll` and `tests.test_load_clickhouse` failed to import, "cannot import name 'assert_never' from 'typing'". 21 tests ran, 2 errors, 19 skipped.
  - With `--out polls`, a fresh `raw-<stamp>/NNN.body` and `STOP-429` showed as untracked and committable. Only `data/` and `*.jsonl` were ignored.
- Concluded: the collector runs on Python 3.11 and not on 3.10, so the README floor holds for the test suite. This is the test suite, not a live poll. `.gitignore` now covers `*.body`, `raw-*/` and `STOP-429` wherever `--out` points.

## E44. Local run of both workflows on the readiness fixes (not an API call)

- Checked, from 08:05:52Z to 08:06:07Z on 29 Nov 2026, on `b704f77`, in this repository with a clean tree: `CI_LOCAL_CACHE=<cache dir> tools/ci-local.sh`.
- Came back:
  - `test` (collector.yml) in `python:3.12-slim`, Python 3.12.16: 69 tests, OK, 19 skipped. `bash -n collector/load_clickhouse.sh` exited 0.
  - `sql` (sql.yml): service image `clickhouse/clickhouse-server:26.11.4.11@sha256:630693b4...`. The tarball passed `sha256sum -c`. Server and `clickhouse local` both printed `26.11.4.11`. Schema, fixture and the three queries ran. `tests.test_sql` with `HUB_SQL_REQUIRED=1` ran 19 tests, OK.
  - The script exited 0.
- Concluded: both jobs pass locally on `b704f77`. The commit that adds this entry changes only `EVIDENCE.md`, which no test or workflow reads. This is not a GitHub Actions run; E41 still holds for Actions.

## E45. Pilot cadence changed to 2 h over 20 h (maintainer decision, before the first live poll)

- Decided, on 4 Dec 2026, before any live poll: the pilot runs one manual poll, then 10 polls 2 h apart (about 20 h), instead of the 6 h cadence in HANDOFF section 5. Targets unchanged (`models:trending`, `models:newest`, top 100 each).
- Budget: 11 polls x 2 calls = 22 calls, under the unchanged `CALL_BUDGET` of 24. The loop stops on exit code 5 (429, `STOP-429`) or 4 (budget reached).
- Why: one day was lost before the pilot started; a 2 h interval keeps a useful pilot in 20 h and refines M1 (counter refresh cadence).

## E46. Pilot run: loop interrupted after 4 polls, relaunched for 3 (live API calls)

- Ran, from 19:35:22Z on 4 Dec 2026 to 14:39:42Z on 5 Dec 2026, on the machine of the maintainer, with the cadence of E45: `python3 -m collector.poll --targets collector/targets.example --user-agent-contact <approved address> --out data/polls`, under Python 3.12 (`uv run --no-project --python '>=3.11'`), as the host Python is 3.9.
- Came back:
  - First run: the manual poll at 19:35:22Z, then loop polls at 21:35:24Z, 23:35:25Z and 01:35:26Z. The poll due at 03:35Z never ran: the loop process was gone when checked at 10:35Z. The machine was on battery with the lid closed and the terminal session had been restarted; the exact cause was not established.
  - Relaunch, 3 polls 2 h apart: 10:39:39Z, 12:39:40Z, 14:39:42Z. An earlier attempt at 10:36:57Z with a placeholder contact was refused by the collector before any request (exit 2) and made no call.
  - 7 polls, 14 calls, all HTTP 200, 200 rows per poll (100 per list). No `STOP-429`, no short page. `RateLimit` and `RateLimit-Policy` headers present (api bucket, q=500, w=300).
  - 10 of the 24 calls in `CALL_BUDGET` remain unused.
- Concluded: the pilot has 7 snapshots instead of the 11 planned in E45, with a gap of about 9 h between 01:35Z and 10:39Z. Consecutive deltas (M1) use 2 h intervals except across that gap, where `hub.deltas` computes over the longer interval. Single-poll measures (M2, M3, M4, part of M5) are unaffected. `data/` stays local and is not committed.

## E47. Last 5 polls at a 30 min cadence (maintainer decision, before these polls)

- Decided, on 5 Dec 2026, before the polls it covers: spend the 10 calls left in `CALL_BUDGET` on 5 more polls, the first at once, then 30 min apart. `CALL_BUDGET` stays 24; the collector refuses a sixth poll with exit 4.
- Why: the pilot ended with 7 snapshots instead of 11 (E46). Polls 30 min apart show whether each counter moves at all under 2 h, which refines M1, and finish the same day.
- Ran, from 15:12:38Z to 17:12:43Z on 5 Dec 2026, same command and interpreter as E46: polls at 15:12:38Z, 15:42:39Z, 16:12:41Z, 16:42:42Z, 17:12:43Z.
- Came back: 5 polls, 10 calls, all HTTP 200, 200 rows each. No `STOP-429`, no short page.
- Concluded: the pilot holds 12 snapshots and 24 calls, all HTTP 200, so `CALL_BUDGET` is spent and any further poll into `data/polls` is refused. Cadences in the data: 2 h (19:35Z to 01:35Z, and 10:39Z to 14:39Z), one gap of about 9 h, one of 33 min (14:39Z to 15:12Z), and 30 min (15:12Z to 17:12Z).

## E48. M1–M5 on the 12 pilot snapshots, in ClickHouse and in pure Python, and a benchmark (not an API call)

- Ran, on 5 Dec 2026, on the 12 snapshots of E46–E47 (2,400 rows, 1,300 repos, no duplicate key, no NULL counter), with two implementations in `analysis/`: `measures.sql` in `clickhouse local` 26.11.4.11 (the CI pin; `tests.test_sql` with `HUB_SQL_REQUIRED=1` ran 19 tests, OK, with this binary), and `measures.py`, standard library only, Python 3.13. Both use exact medians and quantiles with linear interpolation (`quantileExactInclusive`, not the `median` of 12a), and M3b keeps the 12a logic and `age_h` of `hub.deltas`. A "pair" is the same repo in two consecutive polls. Groups under 10 repos are dropped. Output is aggregates only: no repo id or author.
- Came back, identical to 4 decimals in both implementations (50 of 50 values):
  - M1, share of pairs where the counter changed (pairs): 30 min (520): likes 0.394, trendingScore 0.412, downloads 0, downloadsAllTime 0. 2 h (481): 0.740, 0.690, 0.347, 0.347. 9 h (92): 0.924, 0.891, 0.163, 0.163.
  - M2: share of the trending top 100 created under 7 days ago: mean 0.417, min 0.34, max 0.45 over 12 polls. 30 new entrants over 21.6 h, about 33 a day.
  - M3a, likes per hour since creation at the last poll, p50 / p90 / p99 (n): 0–2 d (1,196): 0 / 0 / 2.32. 2–7 d (27): 1.83 / 5.69 / 65.9. 7–30 d (37): 1.20 / 4.99 / 8.60. 30 d+ (40): 0.57 / 2.90 / 6.12.
  - M3b: 4 Dec, 35 repos scored, 1 above a robust z of 5; 5 Dec, 63 scored, 5 above.
  - M4: 100 newest models span a median of 32 min; 187 per hour (min 122, max 263) over 12 polls.
  - M5: 1 negative downloadsAllTime delta in 1,093 pairs. 84% of rows for repos under 48 h old have trendingScore 0. No repo at the 2022-03-02 createdAt floor.
- Benchmark, end to end (read the JSON lines, compute, print), 5 runs each, median wall time and peak RSS, on a MacBook Air (arm64). Synthetic sets clone every real repo k times under a new id, values and times unchanged; ClickHouse gets a fresh empty `--path` per run. Outputs stayed identical at every size.
  - Start-up only: ClickHouse 0.04 s, 115 MB; Python 0.01 s, 14 MB.
  - Real, 2,400 rows: ClickHouse 0.14 s, 200 MB; Python 0.02 s, 21 MB.
  - x10, 24,000 rows: 0.16 s, 244 MB; 0.12 s, 77 MB.
  - x100, 240,000 rows: 0.45 s, 508 MB; 1.37 s, 624 MB.
  - x300, 720,000 rows: 1.34 s, 1,033 MB; 5.73 s, 1,849 MB. One ClickHouse run took 3.72 s, left in the median.
- Found on the way: `clickhouse local` 26.11 keeps its databases in `~/Library/Application Support/clickhouse-local` between runs on macOS, so a second run of a script with `CREATE TABLE` fails with TABLE_ALREADY_EXISTS. `measures.sql` now starts with `DROP DATABASE IF EXISTS hub SYNC`, and the leftover database was dropped.
- Concluded: both implementations agree, so the measures do not depend on the engine. At pilot size Python is faster, because ClickHouse start-up dominates; ClickHouse overtakes between 24,000 and 240,000 rows and is about 4 times faster at 720,000, with half the memory. Downloads counters did not move once in 30 min windows and moved in a third of 2 h pairs, while likes moved in 39% of 30 min pairs: downloads look batch-refreshed, likes close to live. These are 12 polls over two lists on 21.6 h, not the whole Hub.

## E49. Call budget raised from 24 to 48 for an overnight extension (maintainer decision, before these polls)

- Decided, at 19:45Z on 5 Dec 2026, after the 24 calls of E46–E47 were spent and before any further call: `CALL_BUDGET` in `collector/poll.py` goes from 24 to 48, once. HANDOFF section 5 set about 24 list calls and "nothing more without asking"; this is the maintainer's answer to that ask. The output folder stays `data/polls`, so the ledger keeps counting from 24 and the new cap is enforced the same way (exit 4). Targets unchanged.
- Plan: 12 polls, the first at once, then 1 h apart, until about 08:00Z on 6 Dec 2026. 24 calls, about 2 per hour, against an `api` rate-limit bucket of 500 per 5 min (E46).
- Why: M1 in E48 does not settle how often the downloads counters refresh (0 of 520 changes in 30 min, 35% of pairs in 2 h, 16% over the 9 h gap). Hourly polls through the night should show the refresh period, give M2 and M4 a full 24 h cycle, and add a day to M3b.
- Tests after the change: `python3 -m unittest discover -s tests` ran 69 tests, OK, 19 skipped. The tests pass their own budget, so none depends on the constant.
- Run: 12 polls from 19:46:32Z on 5 Dec to 06:46:48Z on 6 Dec 2026, 1 h apart, each writing 200 rows. One earlier start at 19:46:19Z was refused by the collector (exit 2, the contact was a placeholder) before any call. Totals for `data/polls`: 24 polls, 48 of 48 calls, all HTTP 200, 4,800 rows, 2,503 distinct repos, no `STOP-429`. The budget is now spent; no further call without a new decision.
- Measures rerun on the 24 snapshots with `analysis/measures.sql` (clickhouse local 26.11.4.11, fresh `--path`, 0.85 s wall) and `analysis/measures.py` (0.06 s). `analysis/compare.py`: 52 values in common, 52 identical, 0 differences. No new Hub call during the analysis.
- Downloads refresh (the question behind this extension). Of the 23 intervals between consecutive polls, `downloads` and `downloadsAllTime` changed in most pairs in exactly two, the intervals ending 01:35Z (80% of 97 pairs) and 12:39Z on 5 Dec (78% of 98). Three earlier intervals show smaller shares (3%, 11%, 16%). In the 18 intervals after 12:39Z on 5 Dec, about 18 h and 1,804 pairs, neither counter changed once, while `likes` changed in 34% to 93% of pairs per interval and `trendingScore` in 34% to 77%. So the counters are refreshed in batches at irregular times, two batches about 11 h apart and then none for at least 18 h; no fixed period. M1 by gap bucket, now with the hourly pairs in the "~2 h" bucket: downloads changed in 0% of 520 pairs at ~30 min, 11% of 1,569 at ~2 h, 8% of 191 at ~9 h; likes 39%, 72%, 90%.
- M2: the share of the top 100 trending created under 7 days ago stays at 42% on average (34% to 45% over 24 polls); 48 entrants, 32.7 per day.
- M3a: likes per hour since creation, p99 by age: 1.0 under 2 days (2,382 rows), 53.2 for 2–7 days, 9.3 for 7–30 days, 6.1 over 30 days. Medians 0, 2.4, 1.3, 0.5.
- M3b: robust z above 5 for 1 of 35 scored repos on 4 Dec, 4 of 64 on 5 Dec, 3 of 36 on 6 Dec. On 5 Dec E48 had 5 of 63: the z is computed against the same day's peers, so the evening polls added a peer and moved one repo under the threshold.
- M4: median 151 new models per hour (97 to 263), down from 187 in E48 because the night hours are now in the sample; the 100 newest span a median of 40 min.
- M5: 1 negative `downloadsAllTime` delta in 2,280 pairs (same as E48); 84% of rows for repos under 48 h old have `trendingScore` 0 or null; no `createdAt` on the floor value.
- Consequence for detection: a download count read from the public list API can be up to a day old, so it cannot time a burst to the hour; likes and `trendingScore` move within the hour and are the usable short-latency signals.
- Tests after the run: from the repo root, 69 tests, 1 error, 19 skipped. The error is `test_example_dry_run_prints_two_model_lists`: it runs the CLI with the default `--out data/polls`, which now holds 48 spent calls, so the budget check (which comes before the dry-run branch) exits 4. With the budget at 24 it fails the same way. Run from a folder with no `data/polls` (`PYTHONPATH=<repo> python -m unittest discover -s <repo>/tests`), 69 tests, OK, 19 skipped. The test depends on the local data folder; not changed here.

## E50. Dry-run test isolated from the local data folder; status lines updated (not an API call)

- `test_example_dry_run_prints_two_model_lists` now passes `--out` pointing into its own temporary folder, so it no longer reads the ledger in `./data/polls` (E49 found it failing from the repo root once 48 calls were spent). No change to `collector/poll.py`.
- README "Running a poll" no longer says no live poll has run: it points to E45 to E49 and to the `analysis/` scripts. REPORT.md keeps its dated status line and adds a dated update that the pilot has since run; the report text itself was not revised.
- The comments and printed labels of the `analysis/` scripts (E48) were in French; they are now in English, like the rest of the repo. No query or computation changed: rerun on the 24 snapshots, `measures.sql` and `measures.py` still agree on all 52 values, and both match the E49 output. Tests from the repo root: 69 tests, OK, 19 skipped.

## E51. Bounded threat hunt on the 24 pilot snapshots: four hypotheses tested (not an API call)

- Ran, on 6 Dec 2026, `analysis/hunt/hunt.py` (standard library, Python 3.13 through `uv`, about 6 s) on the 24 snapshots of E46–E49. No Hub call: the budget stays at 48 of 48, `CALL_BUDGET` unchanged, and no enrichment call was made. `tests/test_hunt.py` (7 tests, synthetic data) covers the hashing, the loader, the burst window and the null model; from the repo root, 76 tests, OK, 19 skipped.
- Privacy. `repo_id` and `author` are replaced at load time by a SHA-256 hash with a random salt kept in `data/hunt/salt` (git-ignored). The script prints aggregates only; flagged repos go, hashed, to `data/hunt/flags.csv`, and with their real id to `data/hunt/review-list.csv` (mode 600, git-ignored, never printed) for the maintainer to open by hand. Results below are counts and shares over groups of at least 10 repos; no repo or author is named here.
- Data facts found on the way: 2,452 distinct repo ids (133 seen in the trending list, 2,321 in the newest list, 2 in both). The 2,503 "distinct repos" of E49 counts distinct `hub_oid` (the Hub `_id`), 51 more values than repo ids. Checked after this entry was first written: no `hub_oid` maps to two repo ids; the 28 repo ids with more than one `hub_oid` each have a different `created_at` per `hub_oid`, and 20 repos whose `last_modified` changed (new commits) kept their `hub_oid`. So `hub_oid` is a repo identity, and the extra values are repos deleted and re-created under the same name during the window, as the synthetic deltas-view test in E38 anticipated. Pairing on `hub_oid` in `analysis/measures.*` is therefore correct: a re-created repo starts new counters and must not be paired with its predecessor. E49 is right to count 2,503 repos; 2,452 is the count of names. All rows are models: the repo type cannot be used as a control.
- The download lag control. Download counters change in a majority of pairs only in the intervals ending 01:35Z and 12:39Z on 5 Dec (E49); 12:39Z is taken as the last refresh. A repo created after it has no download count to read; none of the 133 trending repos was.

### H1. Likes without use (axis 1)

- Rule: in the trending list, last observed likes >= 50 and downloads < 50, for repos created at least 24 h before the last download refresh.
- Result: 7 of 127 eligible trending repos (5.5%). All 7 show downloads = 0 at every poll, so the downloads threshold does not matter (10, 50 or 100 give the same 7). Sensitivity over likes >= 20/50/100/200 and a margin of 0/24/72 h before the refresh: 5 to 10 repos, 3.9% to 7.5%. With a 72 h margin, 6 of 103.
- The 7 kept gaining likes in the window at a pace close to the other trending repos (median +39 likes over the window against +48).
- Plausible legitimate explanations: download counts on the Hub depend on which files are fetched and on the library, so a repo whose files are not counted (weights hosted elsewhere, an announcement or placeholder repo, a format that the counter does not cover) can show 0 downloads with real interest; 3 of the 7 have no library tag, against 29 of the 127 eligible. Gated repos are not distinguishable in the list data.
- Status: a robust, two-sided shape (likes accumulating, zero counted use), worth a human look. Precision unknown until the review list is checked.

### H2. Creation bursts (axis 3)

- Population: 2,321 new models by 1,219 authors; the top 10 authors made 14.9%; 24 authors made >= 10, 66 made >= 5; 903 made exactly one.
- Rule: >= 5 new repos by one author within 10 minutes (densest window per author). Each burst is classed from metadata and names, computed in memory: "variants" when >= 80% of the burst shares one (pipeline_tag, library_name) pair and the mean common-prefix ratio of the names is >= 0.4 (for example quantizations of one base); "heterogeneous" when the modal pair covers < 60%; otherwise "same tags, distinct names".
- Result: 25 authors, 250 repos (10.8% of the new models seen). Variants: 11 bursts, 108 repos. Same tags, distinct names: 8 bursts, 83 repos. Heterogeneous: 6 bursts, 59 repos. 8 of the 25 bursts carry no pipeline or library tag at all.
- Visibility: 9 of the 250 burst repos had a like at their last poll (3.6%), against 58 of the 2,071 other new repos (2.8%); none of the burst repos reached the trending list, against 2 of the others.
- Plausible legitimate explanations: automated publishing of quantizations and conversions, training sweeps and checkpoints pushed by script, course or benchmark submissions. The newest list caught only part of the creations (100 per poll, gaps up to 9 h), so bursts are a lower bound.
- Status: bursts are real and frequent, but in this window they bring no visibility. As a ranking-abuse signal it does not hold; as a volume or spam signal it needs the content, which the list data does not give.

### H3. Synchronized like jumps (axis 1, a proxy for co-likes)

- Population: the 72 repos present in the trending list at both ends of all 22 intervals of at most 3 h (the 9 h overnight gap is dropped). A jump is an interval where likes per hour reach max(5, 5 x the repo's own median likes per hour). Two repos co-jump when they jump together in >= 3 intervals.
- Null model: curveball randomisation of the repo x interval jump matrix, which keeps each repo's number of jumps and each interval's number of jumps (so the daily activity cycle is kept), 200 draws, seed 51.
- Result: 103 jumps; 34 co-jumping pairs against 23.2 expected (95th percentile 31, p = 0.025), involving 15 repos; 0 of the 34 pairs share an author. Sensitivity: with a 3 x multiplier, 220 pairs against 182.8 (p = 0.005) for >= 3 shared intervals and 77 against 56.0 (p = 0.005) for >= 4; with 5 x and >= 4, 10 against 3.8 (p = 0.005). A circular-shift null, which does not keep the daily cycle, gives an excess of 5 to 15 times and is not used, because the daily cycle alone explains most co-jumping.
- Plausible legitimate explanations: one event sending the same audience to several models (a release covered by a newsletter or social post, a leaderboard update); jumps that cluster in time for each repo (the curveball null does not keep that order); hour-level resolution, far coarser than a real like campaign.
- Status: a small, consistent excess (about 1.2 to 2.6 times the null) that is not explained by shared authorship. Weak on its own: only the likers endpoint, which this study does not call, could tell shared audiences from shared accounts.

### H4. trendingScore against new likes (axis 1)

- Pairs of consecutive polls in the trending list, intervals of at most 3 h (2,160 pairs). The correlation between the change in likes and the change in trendingScore depends on the repo's age: 0.62 under 3 days (474 pairs), 0.07 for 3 to 7 days, -0.34 for 7 to 30 days, -0.48 over 30 days. The median trendingScore gained per new like, when at least 5 likes arrived, is 0.42, 0.04, 0, 0 in the same buckets.
- Model on the repos under 3 days old (34 repos): change in score = a + b x change in likes, refit 3 times on the inliers (|residual| <= 5 robust standard deviations). b = 0.71, a = -0.69, robust sd 1.14, inlier correlation 0.94. Extreme pairs (|residual| > 5 robust sd and >= 10 points): 20 pairs over 11 repos, 9 with more score than the likes predict, 11 with less; the most common interval holds 4 of them, so they are not one global recompute.
- Across all 2,290 pairs of both lists, likes went down in 8.
- Plausible legitimate explanations: the trendingScore formula is not public and weighs recency (likes on older repos barely move it, and the negative correlation for older repos fits likes leaving a time window); counters and score can be refreshed at different moments within an interval; a score below the model could also mean the platform already discounts some likes, which only Hub data can confirm.
- Status: the age dependence is the robust finding: in this sample, public likes move trendingScore only during a repo's first days, which is where an inflation attempt would have to concentrate. The residual flags are few and mixed in sign; they are review candidates, not a signal yet.

### Limits

- Two public lists (top 100 trending, 100 newest), 24 polls over about 35 h, one weekend; public counters are themselves delayed (downloads by up to a day, E49). No like timestamps, no likers, no account data. Thresholds were set after a first look at the same data, so the counts are descriptive, not confirmatory.
- Next step: the maintainer opens `data/hunt/review-list.csv` (59 lines: 7 H1, 25 H2, 15 H3, 11 H4) and reports, per hypothesis, how many flags have a visible legitimate explanation; that gives a first precision for each signal. An optional enrichment (the detail endpoint `/api/models/{id}` for the flagged repos, about 50 calls) would need a new budget decision recorded here first.

## E52. Review of the 58 E51 flags (56 distinct repos), with public page views (not an API call)

- Reviewed on 6 Dec 2026 from the 24 local snapshots, plus 20 public page views on 10 flagged repos: 12 model pages, then, with the maintainer's explicit approval, the file listing of the 7 H1 repos and one model page reloaded. Built-in browser, anonymous, no `/api/` call, no file opened or downloaded, no interaction. The poller ledger stays at 48 of 48. The review list has 59 lines: 58 flags on 56 repos, since two repos are flagged twice. Verdicts and notes are in the git-ignored `data/hunt/review-list.csv`. No repo is named here, and no detail is given that would single out a flagged repo.
- Result: 52 flags have a visible legitimate explanation, 3 have none, 3 are unsure.
- H1: 7 of 7 explained. Each Hub page states that downloads are not tracked for the repo. None of the 7 has a `config.json` at the root, and 5 of 7 keep their weights in subfolders. The others are adapters without a config, an index repo that holds no weights, and one gated repo. None is an empty placeholder. One library is tracked for other repos, so the library alone does not explain a zero. The list API returns 0 both for "not tracked" and for "zero", so H1 as defined has a precision of 0 of 7.
- H2: 22 of 25 explained (quantization matrices, training sweeps and checkpoints, format conversions, eval or test repos, repackaging that cites the original). 3 are unsure and none is without explanation. 60 of the 2,321 new repos (2.6%) reuse the exact name of a trending repo by another author, and 65 (2.8%) when case is ignored. Most are duplicates and mirrors, so name reuse alone does not discriminate.
- H3: 12 of the 15 flags are low-baseline repos, with a median of 0 to 1 like per hour, that cross the 5 likes/h floor in US peak hours. They make 31 of the 34 pairs. The other 3 flags have no visible legitimate explanation. Their like gains moved together with repos by unrelated authors in a way a low baseline does not explain. This is the sharpest anomaly in the data. The interval-level figures would identify the repos, so they stay in the git-ignored review list. Public counters cannot tell a shared set of accounts from a platform-side batch. Only the likers endpoint could, and it stays out of scope (HANDOFF section 6). Nothing points at the repo owners.
- H3 p value: E51 reported p = 0.025, but the row order behind its null depended on the private salt. With rows ordered by repo id, the same data give p = 0.045 for every salt, with the same 34 pairs and the same flags.
- H4: 11 of 11 explained by score mechanics, not by likes. Across the 2,252 consecutive trending pairs with a score of at least 20, the score ratio is continuous (2,129 pairs between 0.95 and 1.05) except for 14 halvings (ratios 0.49 to 0.53, 8 of them with fewer than 10 new likes) and 5 doublings (2.03 to 2.17, 4 of them with fewer than 10 new likes). No ratio falls between 0.30 and 0.45 or above 2.2. Some repos toggle back and forth. A x0.7 factor appears in 164 score values (exact multiples of 0.7, neither integers nor halves), all on the 13 trending repos whose name carries an "uncensored", "abliterated", "heretic" or "obliterated" keyword. That is 13 of the 22 such repos in trending, and the factor appears on no other repo. The rest of the residuals come from the linear model under-predicting at very high like volume. trendingScore therefore carries undocumented multipliers that change over time, as E51 suggested.
- Method changes: exclude repos whose downloads are not tracked from H1, since the list API does not expose that state. Normalise H3 by hour of day and add a lockstep detector for near-equal increments in one interval on at least 3 repos by different authors. Estimate the multiplier state before the H4 residuals.
- Limits: the first 12 page views were made before the maintainer's explicit approval. The H2 to H4 verdicts rest on metadata and names, and the reviewer is the same tool chain that set the thresholds. The calls that would close the open points are listed in the git-ignored `data/hunt/NEEDS-API.md`. None is made until a budget decision is recorded here.
- Recomputed from the 24 snapshots with the counting scripts of the 6 Dec 2026 audit, which print counts only.

## E53. Call budget raised from 48 to 62 for a bounded enrichment of the E51 flags (maintainer decision, before these calls)

- Decision by the maintainer on 6 Dec 2026: 14 more anonymous metadata calls into `data/polls`, `CALL_BUDGET` 48 -> 62. Two list calls with `tags` and `gated` added to the expand set (score multipliers against tags), and 12 detail calls with `siblings`, `gated`, `library_name`, `downloads` and `tags` on 7 flagged repos and 5 control repos (a download-tracking rule for H1). No file request, no tree, resolve or likers path, no user endpoint. Repo ids stay in the git-ignored review files.
- The detail calls carry the full pilot expand set plus `tags`, `gated` and `siblings`, a superset of the five values above, because the collector's parser needs `likes` and `createdAt`; still one call per repo. Both blocks run through the collector's new `--enrich` flag; without it, URLs are unchanged.
- Recorded in this file by the session at the maintainer's explicit request in chat, with the wording of the draft in the git-ignored `data/hunt/NEEDS-API.md`.
- Not approved: the high-cadence window (36 calls) and any likers call. Each needs its own entry.

## E54. Block A of the E53 enrichment: trendingScore shape against tags and gated, on two list calls (live API calls)

- Run on 6 Dec 2026 at 15:59:23Z, by the maintainer from their own terminal: the session's privacy guard refused to put the approved contact address in a command it ran. Command: `python -m collector.poll --targets <git-ignored file> --enrich`, out `data/polls`. Two calls, the top 100 trending and the 100 newest models, with the pilot expand set plus `tags` and `gated`; both HTTP 200, 200 rows; `RateLimit` remaining 499 then 498 of 500. The dry run before it printed the same two URLs.
- Shape of each score, read from one snapshot: an integer, a half (x.5), or an exact multiple of 0.7 that is neither (as in E52). A single snapshot is ambiguous: a halved even score is an integer, and a x0.7 score is an integer when the raw score is a multiple of 10. So "integer" mixes states, and the counts below are lower bounds for x0.5 and x0.7.
- Trending, 100 repos: 63 integers, 31 halves, 6 x0.7. Newest, 100 repos: 100 integers, 95 of them 0: no control value for the multipliers. `gated`: 86 false, 9 `auto`, 5 `manual` in trending; 97 false and 3 `manual` in newest.
- x0.7 against content tags. 17 trending repos carry a content tag (`uncensored`, `abliterated`, `heretic`, `obliterated`; no `not-for-all-audiences` or `nsfw` in this list). All 6 x0.7 scores are on them: 6 of 17 against 0 of 83, one-sided Fisher p = 1e-5. The 6 carry `uncensored`, 4 of them also `abliterated`. All 6 were created less than 3 days before the poll; 6 of the 11 tagged or keyword-named repos under 3 days are exact x0.7, and 2 more have a score compatible with x0.7; none of the 7 older ones is. The 6 were already x0.7 in the pilot. Of the 13 x0.7 repos of E52, 11 are still trending: 6 still x0.7, 3 integers, 2 halves, and 10 of the 11 carry a content tag.
- What this does not settle: the content tag and the name keyword of E52 coincide on 17 of the 18 repos that have either, so this sample cannot tell a tag-based rule from a name-based one. The factor also seems to apply only in a repo's first days, then give way to x1 or x0.5, as the x0.7 -> x0.5 switch seen in E52 suggested; that is read from 11 repos at one moment, not followed over time.
- x0.5 against tags and gated: no family concentrates the halves. Half share 18 of 64 for declared derivatives (quantized, finetune, adapter) against 13 of 36 for the others (p = 0.85), 5 of 14 for gated (`auto` or `manual`) against 26 of 86 (p = 0.45), 22 of 59 for repos 7 days or older against 9 of 41 (p = 0.08); about 30% in every tag family, `gguf` and `mlx` included. The NEEDS-API hypothesis that x0.5 marks declared derivatives or gated repos is rejected on this snapshot. If raw scores are as often even as odd, the 31 halves imply that about 60 of the 100 trending repos are in a x0.5 state at this moment: an inference, not a measure.
- Consequence for H4: the x0.7 state is predictable from the content tag and age; the x0.5 state is not predictable from tags, gated or derivation, and has to be estimated per repo from the score series (ratio jumps between polls, E52).

## E55. Block B of the E53 enrichment: a download-tracking rule from `siblings`, on 12 detail calls (live API calls)

- Run on 6 Dec 2026 at 15:59:25Z, right after E54, same conditions. 12 detail calls on 7 H1 flags and 5 controls (3 with tracked downloads, 2 with 0 downloads that were not flagged), with the pilot expand set plus `tags`, `gated` and `siblings`; all HTTP 200, 12 rows; `RateLimit` remaining 497 down to 486. `siblings` returns file names only (4 to 110 per repo); no file was requested. Totals for `data/polls`: 26 polls, 62 of 62 calls, all HTTP 200, no `STOP-429`. The budget is spent again.
- Rule: downloads are tracked when `siblings` holds a `config.json` at the repo root. On the 10 repos whose state is known from their Hub page (E52) or their non-zero count, it is right 10 times out of 10: none of the 7 untracked flags has a root `config.json`, and all 3 tracked controls do. One tracked control has no library tag and no weight file at the root, only the root `config.json`, which fits the default rule in HF's download docs (E06).
- What the rule does not use: the library (`mlx` is on 3 of the 7 untracked and 2 of the 3 tracked repos), weights at the root (2 untracked repos have a root `.safetensors` adapter but no config), and `gated` (1 of the 7 untracked).
- Out of sample: the 2 zero-download controls have no root `config.json`, so the rule predicts "not tracked", which fits their 0. Their Hub pages were not opened, so that prediction is not verified. One of the two holds no weight file at all.
- H1 corrected (likes >= 50, downloads < 50, and a root `config.json`): 0 of the 7 E51 flags remain. The list API cannot apply the filter: `siblings` is only fetched from the detail endpoint (the collector refuses it on a list URL), so the corrected H1 costs one detail call per candidate. HF's docs let some libraries set their own query files (E06); no repo here relies on one, so the rule is tested only for the default `config.json` case.
- On the way: the 3 tracked controls all gained downloads since the pilot (by about 4%, 11% and 53%), so the download counters were refreshed at least once between 06:46Z and 15:59Z on 6 Dec, after the 18 h with no change found in E49.
- Data note: `analysis/measures.*` and `analysis/hunt/` read every snapshot file in `data/polls`. The two new files (a 200-row list poll 9 h after the pilot, and a 12-row detail file) would enter any rerun of the pilot measures; they need to be excluded or the scripts filtered first. Not changed here.
- Code: the collector's `--enrich` flag adds these expand values; valid model values checked against `ExpandModelProperty_T` in the local `huggingface_hub` 2.5.0 source and E04. `siblings` is refused on list URLs, `--enrich` refuses dataset targets, and `FORBIDDEN_SEGMENTS` is unchanged. A budget test that hard-coded 50 targets now uses `CALL_BUDGET + 1`. Tests (Python 3.13): 84 tests, OK, 19 skipped.

## E56. Analysis scripts limited to the 24 pilot polls; measures rerun (not an API call)

- Why: E55 left two enrichment snapshot files in `data/polls` (a 200-row list poll at 15:59:23Z and a 12-row detail poll at 15:59:25Z on 6 Dec). `analysis/measures.*` and `analysis/hunt/` read every snapshot file there. Run on all 26 files, the unchanged `measures.py` moved 30 of the 52 E49 values (for example the ~30 min pair count goes from 520 to 530, and the share of ~9 h pairs whose downloads changed goes from 0.079 to 0.361), because the enrichment polls form new consecutive pairs with the last pilot poll.
- Change: one bound, `polled_at` up to 2026-12-06 06:46:48 UTC, which is the last pilot poll (E49). It is `PILOT_LAST_POLL` in `analysis/measures.py` and `analysis/hunt/common.py`, and a `WHERE` on the `INSERT` in `analysis/measures.sql`. `measures.py --all` and `load(..., until=None)` drop it. Files are not renamed or moved; the ledger in `data/polls` is unchanged.
- Tests: `tests/test_pilot_window.py` (3 tests, synthetic data) checks that both loaders keep the last pilot poll and skip the two later ones, that `until=None` keeps all three, and that the SQL bound equals the Python constant. From the repo root, with Python 3.13 as `python3` and `CLICKHOUSE_BIN` set, 87 tests, OK, none skipped. With the system `python3` (3.9) first on `PATH`, the 4 `test_load_clickhouse` tests that start `collector/poll.py` fail on the 3.11 floor (E43), with or without this change.
- Reference: the unchanged scripts run on a folder holding links to the 24 pilot files only. Rerun on the full `data/polls` (26 files): `measures.py` gives 52 values in common, 52 identical, 0 differences; `measures.sql` (clickhouse local 26.11.4.11, fresh `--path`) gives the same 52 of 52. The reference matches the values quoted in E49 (48 entrants, 32.7 per day; M3a p99 1.0 and 53.2; M3b 1, 4 and 3 repos above z 5; M4 median 151 per hour; 2,503 repos; downloads changed in 11% of ~2 h pairs).
- Hunt: `hunt.py` on the full folder, with the salt of `data/hunt/salt`, prints the same output as on the 24-file folder, and its `flags.csv` is byte-identical to both that run and the E51 file. With a fresh salt the curveball p-values move slightly (for example 0.025 to 0.03), because the hashed keys set the order in which the null model draws; the salt, not the window, causes that.
- No Hub call. The ledger stays at 62 of 62.

## E57. Protocol to tell a tag rule from a name rule for the x0.7 score factor (not an API call)

- Why: E54 could not tell whether the x0.7 factor follows the content tag or the name keyword, because the two agree on 17 of the 18 repos that have either. `analysis/hunt/x07-protocol.md` fixes the test: four candidate rules (tag, name, either, both required), score shapes, a verdict per young repo (`on`, `off`, `undetermined`), and decision rules that need young repos where tag and name disagree. `analysis/hunt/x07.py` runs it and prints counts only.
- Score shapes: in the 2,500 trending values of the 24 pilot polls and the E54 list poll, every value is an integer, a half, or an exact multiple of 0.7, so raw scores are taken to be integers. Under that reading a x0.7 state stays hidden only when the score is an integer divisible by 7, or a half whose double is divisible by 7. The protocol calls those values `ambiguous`.
- Run on the local data, 6 Dec 2026 (`python analysis/hunt/x07.py data/polls --carry-back`, no Hub call). Tags from the E54 poll alone, 24 young repos: tag and name 6 `on` and 4 `undetermined`, name only 1 `undetermined`, tag only none, neither 13 `undetermined`. This reproduces E54 (6 of the 11 young tagged or named repos are exact x0.7).
- With carry-back to the pilot polls where `lastModified` is unchanged (inferred tags), 29 young repos: tag and name 10 of 10 `on`; name only 1 of 1 `on`; neither 12 `off`, 6 `undetermined`, 0 `on`. The one name-only repo shows an exact x0.7 score in 6 of its 8 trending polls. It had no content tag at 15:59Z, and its `lastModified` is older than the pilot, so it most likely had none during the pilot either. If that holds, a name keyword without the tag is enough, which rules out the tag rule and the both-required rule. This rests on one repo and on the carry-back assumption, so the protocol does not count it: rules 1 to 3 use tags read in the same poll.
- The protocol was written after this look at the local data. Its decision rules apply to later polls. The cheapest source of such polls is block C: run with `--enrich`, each trending-list call carries tags at no extra call.
- Tests: `tests/test_x07.py` (4 tests, synthetic data) covers the shapes, the flags, the groups from a raw folder, the skip of a response without tags, and the carry-back's `lastModified` condition.

## E58. Lockstep detector for synchronized like jumps, and block C prepared without a call (not an API call)

- Why: E52 asked for a lockstep detector, meaning near-equal like increments in one interval on at least 3 repos by different authors. NEEDS-API block C (36 trending-list calls, one every 10 min for about 6 h) would test whether the 6 Dec 04:46Z event of E52 happens again. Block C needs its own decision. This entry prepares it and makes no call.
- `analysis/hunt/lockstep.py`: for each interval of at most 3 h between consecutive polls, it takes the like increments of repos in the trending list at both ends. It keeps increments of at least 50 likes and chains near-equal ones, within 3% of the larger or 3 likes, whichever is wider. A chain is a group when it holds at least 3 repos by at least 3 hashed authors. Each chain stays within tolerance of its smallest member, so it cannot drift. The null model shuffles each repo's own increments across the intervals it spans, 200 draws, seed 58. `--all` lifts the pilot window and `--since=<UTC time>` keeps only later polls. The output holds counts and interval end times, never a repo id.
- On the 24 pilot polls (22 intervals, salt of `data/hunt/salt`): 1 group, the E52 event (interval ending 6 Dec 04:46Z, 4 repos, 4 authors, +151 to +153 likes); null mean 0.01, 95th percentile 0, p = 0.015. Floor sensitivity: at 20 likes, 4 groups against a null mean of 0.82 (p = 0.01), and the 3 extra groups have increments of 21 to 42; at 10 likes, 20 groups against 25.7, which is chance. At 50 and 100 likes, only the E52 event. The default floor is 50 for that reason. It was chosen on this data.
- For 10-minute intervals the floor of 50 asks for a step: 50 likes on each of 3 repos within 10 min. Organic likes at the pilot's trending rates spread over several intervals.
- Tests: `tests/test_lockstep.py` (5 tests, synthetic data) covers a group of 3 authors, a repeated author, the floor, the tolerance, chain drift, the skip of a non-trending pair and of a gap over 3 h, and `since`.
- Block C, prepared in git-ignored files under `data/hunt/`. `block-C.targets` lists `models:trending`. `run-block-C.sh` runs 36 polls 10 min apart with `--enrich` and stops at the first non-zero exit of the collector. It was checked with a fake collector, for its pace and for its stop on exit 4. `block-C-budget.patch` raises `CALL_BUDGET` from 62 to 98, on this branch's `collector/poll.py`. A draft decision entry is in `block-C-draft.md`. It is E61, since E59 and E60 landed first.
- Dry run, no call: with the real ledger, `python -m collector.poll --targets data/hunt/block-C.targets --enrich --dry-run --out data/polls` refuses with exit 4 (62 of 62 spent). Through `run()` with `call_budget=98` and a fetch function that raises if it is called, it prints one URL, the trending list with the pilot expand set plus `tags` and `gated`, and exits 0. No new poll folder appeared in `data/polls`.

## E59. The two out-of-sample controls of E55 checked on their public pages (not an API call)

- With the maintainer's explicit approval in chat, on 6 Dec 2026: 2 public model pages, the 2 zero-download controls of E55 that had no root `config.json`. Built-in browser, anonymous, no `/api/` path, no file opened or downloaded, no interaction. The ledger stays at 62 of 62.
- Both pages say "Downloads are not tracked for this model." The E55 rule (downloads are tracked when `siblings` holds a root `config.json`) predicted "not tracked" for both. It is now right on 12 of 12 repos: 10 in sample, 2 out of sample. One of the two has the `mlx` library tag, which other repos with tracked downloads also carry. The other has no library tag.
- Limits: 12 repos, all using the default query file. Libraries with their own query files (E06) are still untested.

## E60. A third downloads batch, found in the E54 list poll; batch gaps bounded (not an API call)

- Why: E49 found two downloads batches and then 18 h without one, and left the batch frequency open: estimating it seemed to need a third batch, so new calls. The E54 list poll at 15:59Z on 6 Dec already holds one. E55 saw it on 3 controls; E56 kept that poll out of the pilot measures, so M1 never counted it.
- `analysis/hunt/refreshes.py` prints, per interval between consecutive polls, the repo pairs whose `downloads` changed, then the bounds of each batch (an interval where at least half of at least 10 pairs changed, as in `common.download_refreshes`). `--all` lifts the pilot window. The output holds counts and UTC times only.
- Run on 6 Dec 2026 (`python analysis/hunt/refreshes.py data/polls data/hunt --all`, no Hub call), 26 polls, 25 intervals. Batch 1 between 4 Dec 23:35Z and 5 Dec 01:35Z (78 of 97 pairs). Batch 2 between 5 Dec 10:39Z and 12:39Z (76 of 98). Then 0 changed pairs in each of the 18 intervals up to 6 Dec 06:46Z. Batch 3 between 6 Dec 06:46Z and 15:59Z (89 of 98). Without `--all`, the same first two batches and the same counts as E49.
- Gaps from the bounds: 9.1 h to 13.1 h between batches 1 and 2, 18.1 h to 29.3 h between batches 2 and 3. The two ranges do not overlap, so the batches do not run on one fixed period. Three batches cannot tell a daily job with jitter from an irregular one.
- Limits: the top 100 trending models only, so mostly young repos with recent activity. The 9 h gap before the third batch hides when in that window it happened. The block C window planned in E58 (6 h) is shorter than either gap, so it would likely not see a fourth batch.
- Tests: `tests/test_refreshes.py` (3 tests, synthetic data) covers the pilot window, `--all`, the gap bounds and the absence of repo ids in the output.
- No Hub call. The ledger stays at 62 of 62. The block C draft decision moves from E60 to E61.

## E61. Call budget raised from 62 to 98 for block C, a high-cadence trending window (maintainer decision, before these calls)

- Decision by the maintainer on 6 Dec 2026: 36 more anonymous metadata calls into `data/polls`, `CALL_BUDGET` 62 -> 98. One call per poll, the top 100 trending models, every 10 min for about 6 h, planned from about 03:00Z on 7 Dec, the hours of the E52 event.
- Recorded in this file by the session at the maintainer's explicit request in chat, with the wording of the git-ignored draft `data/hunt/block-C-draft.md`. The maintainer's words: "accept the doc suggestion. Prepare the block-C run with /pstack:poteto-mode and spawn another session to do it". The session prepared the run and made no call. The calls are made only when the maintainer starts `data/hunt/run-block-C.sh`. The calls use `--enrich`, so each response also carries `tags` and `gated` at no extra call, for the x0.7 protocol (E57). No detail call, no file request, no tree, resolve or likers path, no user endpoint.
- Question: does a lockstep group (E58: at least 3 repos by different authors, near-equal increments of at least 50 likes in one interval) appear again, and does it land in a single 10-minute interval?
- Fixed before the calls, with `D` the main checkout's `data` folder (absolute path) and `<first poll>` the UTC time of the first block C poll, which E62 fills in: run `python analysis/hunt/lockstep.py $D/polls $D/hunt --since=<first poll>`. One group or more, with p below 0.05 against the shuffle null, counts as a repeat. No group is a non-repeat for this window only. Run `python analysis/hunt/x07.py $D/polls --since=<first poll>` for the x0.7 protocol. Report counts only, no repo id.
- `x07.py` gains `--since=` for this: without it, the E54 poll, read before the protocol was written, would enter the block C verdicts. `tests/test_x07.py` checks that an earlier tagged poll is dropped.
- Scope (E60): the 6 h window is shorter than either measured gap between downloads batches, so it will likely not see a fourth batch. Block C answers the lockstep and x0.7 questions, not the batch frequency.
- Not approved: detail calls for repos that leave the list, and any likers call (NEEDS-API block D). Each needs its own entry.

## E62. Block C results: no lockstep repeat, the tag rule for x0.7 rejected, and one top-40 like sweep (live API calls, then analysis)

- Run on 7 Dec 2026 by the maintainer from their own terminal, with `run-block-C.sh` and the approved contact address, as decided in E61. 36 polls of the top 100 trending models with `--enrich`, from 03:00:02Z to 08:50:02Z, one every 10 min. All 36 calls HTTP 200, 3,600 rows, `RateLimit` remaining 499 of 500 at every call, no `STOP-429`. The ledger shows 98 of 98: the budget is spent.
- Lockstep, the test fixed in E61 (`python analysis/hunt/lockstep.py $D/polls $D/hunt --since=2026-12-07T03:00:02Z`): 35 intervals, 0 groups, null mean 0, p = 1.0. By the rule fixed before the calls, this is a non-repeat of the E52 event for this window only.
- x0.7, the E57 protocol (`python analysis/hunt/x07.py $D/polls --since=2026-12-07T03:00:02Z`), tags read in the same poll, 23 young repos: tag and name 9 `on`, 2 `off`; name only 1 `on`; tag only none; neither 11 `off`, 0 `on`. Rule 1: the name-only `on` rejects the tag rule and the both-required rule. That repo carries no content tag in any of its 36 polls and shows an exact x0.7 score in 19 of them. Rule 4: the control holds. The name rule and the either rule remain; telling them apart needs a young repo with the tag and no keyword in its name, and this window has none. The 2 `off` among tag and name reject nothing (rule 3) and fit E54's reading that the factor gives way after a few days. With carry-back, inferred and not counted: tag and name 11 `on`, name only 1 `on`, neither 18 `off` and 2 `undetermined`.
- Downloads: 1 changed pair in 3,493 over the 35 intervals, so no batch in the window, as E60 expected (`python analysis/hunt/refreshes.py $D/polls $D/hunt --all`).
- Found after the calls, outside the fixed tests: in the interval ending 04:50Z, the 40 repos at trending ranks 1 to 40 each gained 22 to 38 likes, 1,198 likes in all, and no repo ranked 41 to 100 gained more than 1. In the other 34 intervals the whole list gains 18 to 51 likes and no repo more than 9. The 40 repos belong to 30 authors (at most 3 repos each). The increment does not follow a repo's like count (correlation -0.10), its like rate over the rest of the window (-0.07) or its age (0.17); it follows list position. No like was removed up to 08:50Z. trendingScore had not moved by the end of the interval; at 08:50Z the 40 repos stood at a median 1.015 times their 04:50Z score, against 1.000 for the others. `python analysis/hunt/intervals.py $D/polls $D/hunt --since=2026-12-07T03:00:02Z` prints this per interval; the sweep is its only interval with a jump.
- Reading: a set of accounts that liked the first 40 entries of the trending list in one pass (about 22 to 38 accounts, each liking most of them) fits the shape; so would a platform-side operation on that list. Public counters cannot tell the two apart, and nothing points at the repo owners. The likers endpoint could, and it stays out of scope (E61). The lockstep detector missed it by design: its floor of 50 likes was set on the E52 event. At a floor of 20 it splits the sweep into 4 chains in that one interval (null mean 0.89, p = 0.01); the chains are cuts in a continuous 22 to 38 band, so the sweep counts as one event.
- Context, not a test: the E52 event (4 repos, +151 to +153) fell in the hour ending 6 Dec 04:46Z; the sweep falls 24 h later, at 04:40Z to 04:50Z. Two events at a similar hour on two days do not show a daily job. The 22 pilot intervals (`intervals.py` without `--since`) show no top-ranks sweep: the largest set of jumping repos that are exactly ranks 1 to n is a single repo.
- Limits: one 6 h window; the sweep finding was chosen after looking at the data, and the floor of 20 and the rank cut come from it. `tests/test_intervals.py` (2 tests, synthetic data) covers the top-ranks flag, a gap in the ranks, `--big` and the absence of repo ids. Tests (Python 3.13): 102, OK, 19 skipped (no ClickHouse binary on this machine).

## E63. The overnight like plateau of the pilot: drip or diurnal (not an API call)

- Why: in the hourly intervals ending 5 Dec 20:46Z to 6 Dec 01:46Z, `share_3_or_more` of `intervals.py` (pilot window) is 0.75 to 0.83, then 0.18 from the interval ending 02:46Z. E52 read the H3 flags of those hours as US peak hours. A one-hour step does not fit a smooth daily curve well. This entry asks whether the plateau is a daily rhythm or a drip added to each repo.
- Already seen before this rule was written: the `intervals.py` lines of the pilot, so the per-interval like sums and shares, including the same clock hours on 4 Dec (2 h intervals ending 21:35Z, 23:35Z and 5 Dec 01:35Z). Nothing per repo.
- Fixed before computing, with W the 6 hourly intervals from 5 Dec 19:46Z to 6 Dec 01:46Z. Panel: repos in the trending list at the polls of 5 Dec 10:39Z, 15:12Z, 17:12Z, 19:46Z and 6 Dec 01:46Z, 03:46Z. r_W is a repo's likes per hour over W. B1 is its rate from 5 Dec 10:39Z to 15:12Z, used only to sort the panel into thirds. B2 is its rate over 5 Dec 15:12Z to 17:12Z and 6 Dec 01:46Z to 03:46Z (4 h, one piece on each side of W, before the E52 event). Sorting on B1 and measuring on B2 keeps regression to the mean out of the comparison.
- Rule for question 1: per third, the excess is `E = mean(r_W) - mean(r_B2)`, and `b = mean(r_B2, top third) / mean(r_B2, bottom third)`. A daily rhythm scales each repo's own rate, so E(top) / E(bottom) should be near b. A drip adds the same likes to each repo, so it should be near 1. Additive if `log(E_top / E_bottom) < 0.5 * log(b)`, proportional otherwise; undecided if b < 2.
- Rule for question 5: median per-repo likes per hour, for repos in the trending list at both ends, over 5 Dec 21:46Z to 6 Dec 01:46Z against 4 Dec 21:35Z to 5 Dec 01:35Z, the same clock hours one day earlier. A ratio of 2 or more says the plateau is not a daily rhythm; under 1.5 says it fits one.
- Verdict rule: drip if question 1 says additive and question 5 gives 2 or more; diurnal if proportional and under 1.5; unresolved otherwise. Questions 2 to 4 are descriptive.
- Run on 7 Dec 2026, no Hub call: `python analysis/hunt/drip.py $D/polls $D/hunt` (pilot window, salt of `data/hunt/salt`). The script was written after the rule above. It prints one JSON line per question.
- Question 1, by the rule: 84 repos in the panel. The thirds sorted on B1 (mean 0.21, 1.48 and 7.42 likes/h) have B2 means of 0.32, 0.94 and 4.95, W means of 4.15, 5.49 and 8.76, so excesses of 3.83, 4.55 and 3.81 likes/h. b = 15.5 and E top / E bottom = 0.99: additive. The W / B2 ratio falls from 12.9 to 1.8 across the thirds, where a daily rhythm would keep it flat. Per repo, the excess has quartiles of 3.4, 4.5 and 5.4 likes/h, and its Spearman correlation is -0.06 with B1, -0.14 with the rank at 19:46Z, -0.06 with the like count and -0.04 with the age. Hourly gains in W have a median variance-to-mean ratio of 0.81 over 81 repos, close to Poisson.
- Question 2: the like sum per hour over W is 523 to 589 (`intervals.py`), flat within 6%. Start: on the 96 repos in the list at 15:12Z, 17:12Z, 19:46Z and 20:46Z, the 623 likes of the 17:12Z to 19:46Z gap, with 212 likes/h before and 576 after, put the start at 19:33Z if both rates are constant. With the after-stop level of about 150 likes/h as the rate before (computed by hand from the printed numbers), it moves to about 19:13Z. Stop: of the 60 repos with at least 3 likes in each of the last 3 hours of W, 47 gain 2 or fewer in the hour ending 02:46Z (median 0.5). The same test placed inside W gives 5 of 58 (hour ending 00:46Z) and 3 of 59 (01:46Z), median 6. The hour ending 02:46Z already sits at the later level (143 likes against 154 the hour after), so the stop is close to 01:46Z. The plateau ran about 6.2 h, about 25 likes per touched repo.
- Question 3: of the 88 repos in the list at all 7 polls of W, the number of hours (out of 6) with at least 3 likes is 0 for 10 repos, 3 for 2, 4 for 5, 5 for 26 and 6 for 45. A binomial with the same mean share expects no repo at 0 hours. So the 0.78 of `share_3_or_more` is a set of touched repos, not noise around one rate: 78 touched, 10 not. The 13 repos that entered the list during W gain a median of 0 (19 pairs, 5% with 3 or more).
- Found after looking, outside the rule: the 10 untouched repos stood at ranks 89 to 100 at 19:46Z and gained 0 to 0.5 likes/h. The share of pairs with 3 or more likes is 0.95 at ranks 1 to 40, 0.86 at 41 to 80, 0.55 at 81 to 85, 0.47 at 86 to 90 and 0.07 at 91 to 100. The touched repos with 5 or 6 hours belong to 50 authors. Five pairs in which a touched repo had slid to ranks 89 to 96 still gained 4 to 6 likes. The entrants all came in at ranks 90 to 100 and none climbed above 90. A set fixed near the start, about the top 85 of the list at that time, fits. A drip that follows the current rank is not excluded, since no entrant reached the touched ranks.
- Question 4 cannot be answered. The newest list turns over within an hour, so a repo is rarely in it at both ends of an interval: 4 such pairs in W, 0 to 16 per interval elsewhere, all with 0 likes.
- Question 5, by the rule: median per-repo likes per hour of 0.5 on 4 Dec 21:35Z to 5 Dec 01:35Z (91 repos) against 5.75 on 5 Dec 21:46Z to 6 Dec 01:46Z (89 repos), a ratio of 11.5. US morning, 5 Dec 15:12Z to 17:12Z: 1.0 (97 repos).
- Verdict, by the rule: drip. About 4 likes per hour were added to each of about 78 repos near the top of the trending list, whatever their own rate, rank within that band, size, age or author, from about 19:15Z to 19:35Z on 5 Dec until about 01:46Z on 6 Dec, with a flat hourly total and a one-hour stop.
- Found after looking, outside the rule: the first pilot interval, 4 Dec 19:35Z to 21:35Z, shows the same height (median 5.5 likes/h, 78% of 96 repos at 1.5 likes/h or more), then 0.5 from 21:35Z. A plateau was already running at the pilot's first poll on 4 Dec and stopped close to 21:35Z. Two plateaus on two evenings, at the same height, with different ends.
- Reading: as for the E62 sweep, a set of accounts liking the top of the list at a steady pace fits; so would a platform-side process. Public counters cannot tell them apart, and nothing points at the repo owners. About 25 likes per repo over the plateau is in the range of the sweep's 22 to 38 per repo; that is context, not a test. For E51 and E52: the H3 flags of these hours are low-baseline repos lifted by the drip (the bottom third goes from 0.32 to 4.15 likes/h), not US peak hours, and the curveball null that "keeps the daily cycle" kept the drip.
- Limits: one plateau seen in full, at hourly resolution; the start rests on a constant-rate assumption. B1, B2 and W fall at different clock hours. The rule was written after the `intervals.py` sums were seen, and its windows come from them; the rank band and the 4 Dec plateau were found after the numbers. `tests/test_drip.py` (2 tests, synthetic data) covers an additive drip read as additive, a scaled rate read as proportional, the start estimate, the stop, entrants, the newest list, the same-hours ratio and the absence of repo ids.
