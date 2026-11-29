# Handoff: investigate a ClickHouse-based "Hub metrics integrity" study (feasibility, not build)

> This is the brief the study answered. REPORT.md, EVIDENCE.md and the code cite its section and rule numbers, so it stays in the repo. Its instructions to work in a private repository and to ask before publishing applied while the study ran. Three personal remarks about the maintainer were removed before publication; nothing else in the brief was changed.

Prepared 26 Nov 2026 for an autonomous Claude Code session. Owner: the maintainer (willyrlaborde-IC).

## 0. How to run this session

- This is an **investigation**. The deliverable is a decision-ready report plus, at most, a small throwaway pilot. You are not building a product.
- Use the pstack skills installed in this Claude Code environment where they fit: research, planning, prototyping, review. List what is available first and pick per stage. Don't invent skill names. If nothing fits, work directly.
- Keep an `EVIDENCE.md` log as you go (section 8). Every claim in the report either links to a source or points to an `EVIDENCE.md` entry.
- Stop and ask the maintainer before you do any of the following:
  - publish anything (public repo, gist, post, issue, comment);
  - use any authenticated token;
  - poll more than the pilot limits in section 5;
  - contact anyone.

## 1. The idea in one paragraph

Hugging Face's trending list and its like and download counters decide what the community trusts, and they are being gamed. In May 2026 a typosquat repo, `Open-OSS/privacy-filter`, reached #1 trending in under 18 hours with about 244k downloads and 667 likes. HiddenLayer reported that 657 of those likes came from auto-generated accounts and that the repo's loader shipped an infostealer. In October 2026 Pluto Security reported 31 malicious repos on 7 accounts, with 19 reappearing under new accounts after the takedown.

The idea:
- take regular snapshots of public Hub metadata (likes, downloads, trending score, creation dates) for trending and new repos;
- store them in ClickHouse;
- study whether abnormal growth patterns can be measured from public data alone.

The point is to show **how one would measure metric integrity**. It is not to accuse anyone.

## 2. Why this exists (context for judgement calls)

- This study is a candidate second open-source project, after a simpler DVF-on-ClickHouse loader. The motivating questions are bots gaming downloads, likes and trending signals, clustering coordinated activity, graph approaches, and Spark/ClickHouse/BigQuery.
- This study is limited to public Hub metadata. Hard design constraints:
  - no request-level traffic filtering;
  - no TLS or header fingerprinting;
  - no reuse of any third-party anti-bot methods, data or vocabulary.
  If any part of the design drifts toward "filtering requests", flag it in the report.

## 3. Questions the report must answer

Answer each with evidence. Write "unknown" where the evidence runs out.

**A. What the public API really exposes**
1. Which endpoints give per-repo metadata, for models, datasets and Spaces. Starting points to verify against the official docs at https://huggingface.co/docs/hub/api and against live responses:
   - `GET https://huggingface.co/api/models?sort=trendingScore&direction=-1&limit=100`;
   - the `expand` parameter on list and detail endpoints.
2. The exact meaning of each field:
   - Is `downloads` a rolling 30-day count? Is there an all-time variant, and how is each computed? The official download-stats doc says a GET or HEAD on a repo's "query file" counts as a download.
   - What is `trendingScore`, and is its formula documented?
   - What do `likes` and `createdAt` contain?
3. Whether any endpoint lists **who** liked a repo, and whether account metadata such as creation date is public. If it exists, assess the privacy implications before using it (section 6).
4. The rate limits for anonymous calls, from https://huggingface.co/docs/hub/rate-limits, and the API terms of use. Can this be done politely and within them?
5. Whether any **historical** series exists anywhere (official datasets, community archives, papers). Without one, studying the May 2026 case in hindsight may be impossible. Say so plainly if that is the case.

**B. Prior art**

6. Existing trackers and dashboards. Several third-party tools already poll the trending API and compute velocity. Name them and what they do, and say what this study would add, if anything.
7. Research on fake popularity signals: the studies on fake GitHub stars, platform metric-inflation research, and what HF has said publicly about trending manipulation. Cite sources; don't rely on memory.

**C. Signals that could be measured from public data (method level only)**

8. Candidate signals, for example:
   - like velocity relative to the repo's age;
   - likes-to-downloads ratio compared with peers of the same type;
   - download growth without matching like growth, or the reverse;
   - bursts right after creation;
   - repos that reappear under new accounts after a takedown, matched by name or card similarity.
   For each, give:
   - what data it needs;
   - whether the public API supplies it, and at what granularity;
   - how a legitimate surge (a big lab release, a viral paper) would look the same and how to tell them apart;
   - how cheaply an attacker could defeat it.
9. What **ground truth** could be used to evaluate anything: public takedown reports, security vendor write-ups, repos that later disappear. And how weak that ground truth is.

**D. ClickHouse fit**

10. A snapshot schema: one row per repo per poll, `MergeTree` ordered by `(repo_type, repo_id, polled_at)`, with deltas computed through window functions or an `AggregatingMergeTree`.
11. Expected data volume per day and per month at the pilot cadence and at a realistic cadence.
12. Example queries: top growth anomalies per day, peer-group baselines, and the reappearance join.

**E. Risks and go / no-go**

13. Legal, terms and ethics: API terms, personal data (usernames, likers), defamation risk of naming repos or accounts, and how the work would be framed (constructive measurement, not criticism of HF).
14. Confirm that nothing in the design is request-level bot detection.
15. Recommendation:
    - **GO, NO-GO, or GO with a narrower scope**;
    - an MVP scope that fits 1 to 2 weeks of evenings;
    - exactly what could be published safely: code, method write-up, aggregates.

## 4. Hard rules

1. **Metadata endpoints only. Never download or HEAD any repo file.** Per HF's own documentation, a GET or HEAD on a repo's query file counts as a download, so fetching files would itself inflate the counters you are studying.
2. Anonymous, read-only calls. Set a descriptive User-Agent that includes a contact address the maintainer approves. Ask for it before the pilot, or use a placeholder and don't run the pilot. Back off on any HTTP 429 and respect `RateLimit` headers.
3. Never like, follow, comment, open a discussion, or create an account or repo on the Hub.
4. No authenticated token unless the maintainer explicitly provides one for this purpose. Never commit one.
5. Collected data stays local and git-ignored. The report shows aggregates and methods.
6. **Never name an account or a repo as suspicious, in the report or anywhere else.** The only exception is cases already public in cited third-party reports (for example the May 2026 case), and then only by citing them.

## 5. Optional pilot (only if A1 to A4 show it is feasible within the terms)

- Use the official images: a local ClickHouse container plus a small Python poller.
- Every 6 hours for up to 72 hours, poll:
  - the top 100 trending models;
  - the newest 100 models.
  That is at most about 24 list calls in total. Add a few detail calls per poll only if needed. Nothing more without asking.
- Store the raw JSON responses in a git-ignored `data/` folder, and the parsed rows in ClickHouse.
- Output:
  - observed volume and field stability (do values move between polls the way the docs imply?);
  - two or three distribution charts of growth rates, aggregated, with no repo names;
  - any field that behaves unexpectedly.
- If the 72-hour window can't fit the session, run a shorter pilot and say so. Never extrapolate numbers you did not measure.

## 6. Privacy note

Usernames are public on the Hub, but compiling lists of accounts and labelling them as likely bots is profiling and could harm real people. If question A3 shows that liker lists are available, describe what **could** be done with them at method level (graph of co-liking accounts, account-age distribution). Don't collect them in the pilot unless the maintainer approves after reading that section.

## 7. Deliverables

Put them in a new **private** repository, or a local folder if the maintainer prefers. Avoid "huggingface" in the repo name.

- `REPORT.md`: answers to sections 3A to 3E, a one-page summary at the top, sources linked inline, dated.
- `EVIDENCE.md`: dated log (section 8).
- `pilot/` (only if run): `docker-compose.yml`, poller, `schema.sql`, `queries.sql`, README with how to rerun. No data.
- `.gitignore` covering `data/`, `*.json` dumps, `.env`.

## 8. `EVIDENCE.md` format

One dated entry per step:
- what you checked or ran: the URL or command;
- what came back, quoted briefly or summarised;
- what you concluded.

Include the dead ends. The log must be honest and complete.

## 9. Done when

- Every question in section 3 has an answer or an explicit "unknown", with sources.
- The go / no-go recommendation is stated, with an MVP scope.
- Nothing has been published; nothing in git contains collected data or names.
- Tell the maintainer the report is ready for review.
