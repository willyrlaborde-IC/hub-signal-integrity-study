# Protocol: does a content tag or a name keyword trigger the x0.7 score factor

Written on 6 Dec 2026 (EVIDENCE E57). The local data was looked at first, and E57 reports what it showed. The decision rules below apply to polls made after that date. Network use: none. The protocol runs on list polls already in `data/polls` and on future list polls made with `--enrich`.

## Question

E52 and E54 found trendingScore values that are exact multiples of 0.7 only on repos that carry a content keyword (`uncensored`, `abliterated`, `heretic`, `obliterated`). The keyword can sit in the repo tags, in the repo id, or in both. In the E54 poll, tag and name agree on 17 of the 18 repos that have either. That sample cannot tell the four rules below apart.

| Rule | A young repo with the tag only | A young repo with the name only |
| --- | --- | --- |
| Tag rule | x0.7 | x1 |
| Name rule | x1 | x0.7 |
| Either | x0.7 | x0.7 |
| Both required | x1 | x1 |

The test therefore needs young repos where the tag and the name disagree.

## Data

- `tagged`: one of the four keywords is an exact tag of the repo, case ignored. Read from a trending-list response that includes `expand[]=tags`.
- `named`: one of the four keywords is a substring of the repo id, case ignored. The author part counts.
- Young: created less than 3 days before the poll. E54 saw x0.7 only in that range.
- Carry-back, optional and reported apart: a pilot poll of the same repo inherits the `tagged` value of the tagged poll when `lastModified` is the same in both. Tags come from the repo files, so an unchanged `lastModified` means unchanged tags. A tag that the Hub adds on its own side would escape this assumption.

## Score shapes

Raw scores are taken to be integers. In the 2,500 trending values of the pilot and of the E54 poll, every value is an integer, a half, or an exact multiple of 0.7. No other shape appears.

| Shape | Values | Meaning |
| --- | --- | --- |
| `x07` | A multiple of 0.7 that is neither an integer nor a half | A x0.7 state, certain |
| `not` | An integer not divisible by 7, or a half whose double is not divisible by 7 | No x0.7 state |
| `ambiguous` | An integer divisible by 7, or a half whose double is divisible by 7 | Either state. 0.7 times a multiple of 10 is an integer, and 0.7 times an odd multiple of 5 is a half |
| `other` | Anything else | A state outside the model, such as x0.35. Report the count |

## Verdict per repo

Use only the repo's polls while it is young.

- `on`: at least one `x07` value.
- `off`: no `x07` value and at least 3 `not` values.
- `undetermined`: everything else.

Group the repos as tag and name, tag only, name only, or neither. Count the verdicts in each group.

## Decision rules, fixed before the data

1. An `on` in the name-only group rejects the tag rule and the both-required rule.
2. An `on` in the tag-only group rejects the name rule and the both-required rule.
3. An `off` in the name-only group counts against the name rule and the either rule. An `off` in the tag-only group counts against the tag rule and the either rule. A single `off` rejects nothing, because E54 saw the factor give way to x1 or x0.5 within the first days. Two `off` verdicts in one group, with no `on` in that group, reject the rules that predict x0.7 for it.
4. Control. The neither group must hold no `on`. If it holds one, the factor depends on something else, and the four rules above are all incomplete.
5. With no repo in a discordant group, the result is "undetermined". That outcome is expected. Discordant young repos are rare, with 1 in the E54 poll.

Results from the poll data alone and results with carry-back are reported separately. Only the poll data counts for rules 1 to 3. Carry-back results are labelled as inferred.

## How to run

```
python analysis/hunt/x07.py data/polls --carry-back
```

The script prints counts per group and verdict. It prints no repo id. Run it again after block C: its list polls carry tags when run with `--enrich`, at no extra call.

## Limits

- The keyword list comes from E52 and E54. A fifth keyword, or a tag outside the list, would put some repos in the wrong group.
- The age bound of 3 days comes from 11 repos at one moment (E54).
- A repo in a x0.5 state for part of the window can still show `x07` in another poll. The verdict uses any `x07` value, so it counts that repo as `on`.
