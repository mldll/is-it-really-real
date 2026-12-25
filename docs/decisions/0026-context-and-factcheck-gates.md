# 0026. Context and fact-check gates: the sun decides day or night, weather informs, a fact-check counts when its page shows the picture

- Status: accepted
- Approved: maintainer, 2026-11-13 (M5-00, in the maintainer's session: questions Q1-Q7, each
  with a use case, the logic, options and the verdict before and after; every item as
  recommended)
- Date: 2026-11-13
- Task: M5-00 (implemented by M5-01 to M5-04; validated by M5-07)
- Stand: ADR-0004 (gated verdicts), ADR-0007 (gate items and tag inputs), ADR-0016 (matching and
  the earliest copy), ADR-0023 (rows near a limit), ADR-0025; EVIDENCE-RULES sections 4, 5, 7, 8.2
- Backlog: B-007, B-166
- Amended by: [ADR-0030](0030-rule-decisions-from-m6-05.md) sections 1-3, 2026-11-25 (implemented
  in M6-18): section 6, when the review names no picture, any picture the page shows qualifies
  besides its lead picture when the page carries one review or all its reviews fall in one
  rating class; `FACTCHECK_AI` (rating class `ai_generated`, supports `H:ai_generated`) and
  `FACTCHECK_EDIT` (class `altered`, supports `H:manipulated`) under the same conditions, with
  mirrored excluding classes; a border overlay row counts as a `NEAR_DUP` class
- Amended by: [ADR-0030](0030-rule-decisions-from-m6-05.md) section 11, 2026-11-26: the page-picture
  alternative of section 6 holds only when the review's own `url` is the page's final URL (a
  fragment and repeated or trailing slashes aside); an AI or edit rating that holds a denial word
  of the ratings table ("wrongly", "mislabelled", "unfounded") is `ambiguous`
- Amended by: [ADR-0038](0038-rule-decisions-after-claims-mode.md) section 3, 2026-12-24 (implemented in M10-02):
  section 6, a review rated in the class `false_context` whose reviewed claim says that the picture is fake,
  AI-made, edited or staged is `ambiguous`, so it gives no `FACTCHECK_MATCH`

## Context

The plan names two gate tags for M5, `CONTEXT_CONTRA` (`irr.context/1`, "a computed weather or
sun-position check contradicts the claimed time/place") and `FACTCHECK_MATCH`
(`irr.factcheck/1`, "an existing fact-check about a `NEAR_DUP` of the subject"); both let
`CONTRADICTED` and so `OUT_OF_CONTEXT` happen (8.2, I7). Neither was designed.

Services, re-verified on 2026-11-13 (`docs/DATA-SOURCES.md`):

- Open-Meteo Historical Weather API: model reanalysis, not station observations (ERA5 0.25 degrees
  from 1940, ERA5-Land 0.1 degrees from 1950, ECMWF IFS 9 km from 2017; ERA5 daily with 5 days
  delay, IFS without delay); no key; free for non-commercial use only (fewer than 10,000 calls a
  day, 5,000 an hour, 600 a minute; a site with ads or subscriptions is commercial); data under
  CC BY 4.0 with a link next to any place the data are shown. A live call for Valencia on
  2024-10-29 gave 105 mm and 100 % cloud cover.
- Google Fact Check Tools API `v1alpha1` (discovery revision 20261108): `claims:search` (text,
  `languageCode`, `reviewPublisherSiteFilter`, `maxAgeDays`, paging) and `claims:imageSearch`
  (`imageUri`, "a publicly-accessible HTTP/HTTPS URL"); results give the claim, claimant, and per
  review the publisher, URL, title, review date and a free-text `textualRating`; an API key is
  required (403 without one). Any site owner can publish ClaimReview markup (`pages.create`).
- Real pages: Full Fact's review of M3-08 C1 carries ClaimReview markup whose rating is a sentence
  ("This is an old photo. It shows Palestinians celebrating a ceasefire in May 2021."); Snopes'
  review of C3 rates "Mixture" (it covers several pictures).
- IFCN signatories (the list the page loads, read 2026-11-13): 226 organisations, 131 verified
  signatories, 52 in renewal, 43 expired; the records also hold people's names (owners,
  assessors).

Scripts cannot see a picture's content and the project makes no model calls (ADR-0001), so any
contradiction by weather or the sun combines a computed fact with what the agent says it saw.

## Decision

### 1. What the picture shows enters as a closed observation with a crop (Q1)

`context.py sun` takes the agent's observations from a closed vocabulary (`--shows <word>`,
repeatable) and the crop that shows them (`--crop <run file>`, an image the agent made from the
subject, recorded with its sha256 among the record's inputs). The record (`irr.context/1`) states
the observations, the computed sun positions and, per decisive rule, whether it found a mismatch.
`CONTEXT_CONTRA` is given only for a decisive mismatch (section 2). The report shows the crop next
to the computed values, so a person sees at once what the decision rests on.

Accepted risks, stated plainly: the agent's visual observation, which would otherwise be an
`observed` item (cap 3, never a gate, I1), becomes the input of a computed gate; and the crop is
not verified to come from the subject (the record lists the subject files and the crop, but a
crop of another picture would pass). The observation is agent-chosen input that a predicate
reads, as a claim's value already is (ADR-0007 keeps its rule for evidence fields: the tag never
depends on `why`, `family`, `origin`, `strength`, `direction` or `kind`, I9). An agent that calls
a night photo "direct sunlight" (by mistake or steered by injected text) is bounded by section 2's
two observations and margins and made visible by the crop in the report.

Rejected: no gate from context checks (`CONTEXT_CONTRA` unused; recycled photos with an impossible
time of day, a common fact-check pattern, would stay `UNVERIFIED` without an earlier copy).

### 2. Only the sun decides, only for day against night, with margins (Q2)

For the claimed time interval `[start, end]` and place circle (`lat`, `lon`, `radius_m`), the
script computes the extremes of the sun's geometric elevation over every instant of the interval
and every point of the circle (section 7 says how). A rule is decisive only when it holds for all
of them:

| Observation (`--shows`) | Mismatch when | Margin |
|---|---|---|
| `direct-sunlight` (hard shadows cast by the sun, a sunlit scene) | the highest elevation is at or below -2 degrees | refraction (about 0.6 degrees at the horizon), the sun's radius (0.27), terrain |
| `night-sky` (an outdoor sky that is dark, lit by artificial light) | the lowest elevation is at or above +10 degrees | the sky cannot be dark that long after sunrise |

Every other observation of the vocabulary (`clear-sky`, `overcast`, `rain-falling`, `wet-ground`,
`snow-falling`, `snow-lying`, `flooding`, and `--shadow-azimuth <degrees>`) is recorded for the
agent and the report and never decides: a shadow's direction needs the camera's compass bearing,
snow can be hail or local, rain and floods are local or come from upstream, and the weather grid
is 9-25 km. A vague claim (a whole day, a country) never decides, because the extremes then span
day and night. Polar day and night need no special case. Stated risk: a long exposure under a
full moon can look sunlit; the -2 degree margin and the crop reduce it.

Rejected: shadow direction with a 30-degree tolerance; lying snow with 14 warm days at the grid
point; rain, cloud or flood rules (each would give a false `OUT_OF_CONTEXT` on real cases).

### 3. Context checks only contradict (Q3)

Items citing `irr.context/1` or `irr.weather/1` may only contradict a claim. A record consistent
with the claim is not support: any flood photo of any year is consistent with a rainy day, as a
missing watermark says nothing.

### 4. A sun mismatch contradicts the time or the place claim of the check (Q4)

A check names one time claim with a value and one place claim with coordinates. `CONTEXT_CONTRA`
is given for an item whose target is either of them (the record lists both); the report says
"the time or the place is wrong" and does not guess which. Either way the stated context is wrong,
so `OUT_OF_CONTEXT` is right.

### 5. Weather: Open-Meteo, information for the agent, rounded coordinates (Q5)

`context.py weather` reads the Open-Meteo Historical Weather API (the free service only; see the
amendment below on the subscription), sends only the place rounded to 0.1 degrees
(about 11 km; the finest grid is 9 km) and the dates, never media, so it needs no opt-in flag. The
report credits "Weather data by Open-Meteo.com (CC BY 4.0)" with a link; `SKILL.md` and
`DATA-SOURCES.md` say commercial users need a subscription. Weather never gives a tag (section 2).

Its record (`irr.weather/1`) can be cited only by `detector` items of family `weather` that
contradict a time or place claim of the check (cap 3, ln 5 in all; confirmed by the maintainer on
2026-11-13 with two other narrowings: a `computed` sun item is refused where no decisive rule
holds, and IFCN publishers `In Renewal` count as listed): reanalysis misses local events as often as detectors misfire, so it may weaken a
claim a little and never decide.

### 6. `FACTCHECK_MATCH`: the review page shows the picture, its own markup rates the context false, the publisher is a listed fact-checker (Q6)

`fetch.py` reads ClaimReview markup (JSON-LD) from fetched pages; `match.py` copies a page's
reviews into the rows of pictures fetched from that page (as it copies `page_origin_basis`,
because a predicate sees only the cited file). The tag is given on an `irr.match/1` row at
`/result/candidates/<i>` when all of these hold:

1. the row's class is a `NEAR_DUP` class and the row is not near a limit (`near_threshold`, M4-14),
   and its picture is the review's own picture: an image URL the page's ClaimReview names
   (`image`, `itemReviewed.appearance`), else the page's lead picture (`og:image`,
   `twitter:image`), compared after the URL normalisation of `tie_url`; a picture that is only
   listed on the page (a side-by-side original, a sidebar thumbnail) gives no tag (maintainer,
   2026-11-13, after the M5-00 review: a false `OUT_OF_CONTEXT` on a correctly captioned photo is
   the worst error of this gate; Full Fact and Snopes both name their lead picture in `og:image`);
2. the page carries a ClaimReview whose rating (`alternateName`, else `name`) falls in the class
   `false_context` of `data/factcheck-ratings.json` (closed, multilingual patterns: false,
   misleading, out of context, missing context, miscaptioned, old photo or video, ...), and in no
   class that excludes it (`altered`, `ai_generated`, `satire`, `mixed`, `true`; a rating such as
   "False: AI-generated image" is about the picture, not its context, and gives no tag); ambiguous
   words ("fake", "фейк") exclude;
3. the page's registrable domain (or exact host, for a publisher on a shared host) is a
   publisher domain of `data/factcheckers.json` (IFCN signatories with status
   `Verified Signatory` or `In Renewal`, renewal keeping a signatory listed; the IFCN website
   domain plus a curated map of review domains, such as `reuters.com` for Reuters, whose IFCN
   website is `reutersagency.com`), and the ClaimReview's own URL is on that domain;
4. the tag counts only for a time, place or event claim, never a hypothesis: the predicate does
   not see a claim's kind (I9), so 8.2 says it, as it limits `C2PA_CAPTURE` to time and place
   claims; and the row's picture must come from the page itself, so its basis is `listed` or
   `engine` (never `same_domain`, ADR-0025 section 6).

The verdict note shows the review's `claim_reviewed` (untrusted, at most 200 characters) next to
the board's claim, so a reader sees what the publisher rated. Both data files are hashed into the
match record's tools (as `source_types_sha256`), so a record
made with other tables gives no tag. The search API is only a way to find reviews: the rating that
counts is the one the publisher's page states.

Case: M3-08 C1. Full Fact's review page shows the subject (`crop`), its markup says "This is an
old photo..." and Full Fact is a verified signatory: `FACTCHECK_MATCH`, so `OUT_OF_CONTEXT` from
the review alone. C3: Snopes rates "Mixture": no tag (correctly; the review covers several
pictures).

Cost: a real fact-checker outside the list counts as ordinary `read` evidence; a review page that
does not show the picture gives no tag (amended by ADR-0028 Q13: a picture the review's own
markup names counts, amendment of 2026-11-20 below); the publisher list needs a dated refresh each milestone
(`scripts/dev/refresh_factcheckers.py`).

### 7. Fact-check search: links without a key, the API with one; no subject upload (Q7)

`factcheck.py links` builds search links (Google Fact Check Explorer and `site:` searches of the
listed fact-checkers for the claim's terms) for the agent to open, as reverse search's manual
mode. With `IRR_FACTCHECK_API_KEY`, `factcheck.py api` also calls `claims:search` with the given
text and `claims:imageSearch` with public image URLs of `NEAR_DUP`-class rows of the run's match
records whose picture an engine found or a fetched page lists (never the subject file, an imported
or hand-typed URL, which may be a private link to the subject: exit 4). Text and those public URLs
need no opt-in. The key goes in the `X-goog-api-key` header (the API accepts it, checked on
2026-11-13), so it never appears in a URL; `SECRET_PARAMS` still redacts a `key` parameter (B-007).
`irr.factcheck/1` is discovery only: it is not quotable (as `irr.revsearch/1`), and the agent
quotes the fetched review page instead. The gate (section 6) does not depend on the API.

### 8. Every path works without an API key

The skill's default path needs no key: weather (Open-Meteo's free service), the sun (local
computation), fact-check search links, fetching review pages and matching their pictures, and both
gates. The Fact Check Tools API is an optional discovery aid. Only `[MAINTAINER]` tasks create,
use or validate a key (M5-07); M5-03 builds the API path against fixtures written from the
documented format and makes no keyed call, even when a key is present (`CLAUDE.md` rule 5,
`docs/dev/WORKFLOW.md`, "API keys"; maintainer, 2026-11-13).

### Implementation choices (not asked; conventional)

- Sun position: the project's own implementation of NOAA's solar position equations (as
  `perceptual.py` implements pHash), checked in tests against the `astral` library (dev
  dependency only). Extremes over a circle are exact: the geometric elevation is 90 degrees minus
  the angular distance to the subsolar point, so over a cap of angular radius `r` around a centre
  at distance `d` it ranges from `90 - min(180, d + r)` to `90 - max(0, d - r)`; the interval is
  sampled every minute (the sun moves at most 0.25 degrees a minute), at most 7 days.
- Weather window: the claimed interval plus the 72 hours before it (antecedent rain or snow), at
  most 31 days; hourly variables `temperature_2m`, `precipitation`, `rain`, `snowfall`,
  `snow_depth`, `cloud_cover`, `weather_code`, `is_day`; the model actually used is recorded.
- Schemas: `irr.context/1` (sun, origin `subject`: the observation is of the subject's pixels) and
  `irr.weather/1` (origin `domain:open-meteo.com`); `irr.factcheck/1` (API and link results,
  and since M8-07 imported review URLs; discovery only, never a gate source, origin per review
  URL as a read source: the site of the review URL, which for an import record no index named).

### Amendment (2026-12-16, M8-07): review pages found by text

Decided by the maintainer on 2026-12-16, from the pilot of the open mode (M8-06), and
implemented in M8-07. A review page the agent finds by text (its own web search) or a person
links is recorded by `factcheck.py import --results <file>` as an `irr.factcheck/1` record of
mode `import`: the review URLs, one per line, in order, as reviews `K<n>` with every index field
null and `listed_publisher` from the URL's domain; the results file is copied into the run
(`factcheck/imported/`); nothing is sent. `fetch.py --candidates` fetches its review pages as
page-only candidates, as for an `api` record, so their pictures get the basis `listed` and the
gates of section 6 can hold through the fetched page's own ClaimReview markup. It is discovery,
as the other modes: no gate tag, not quotable. It is not an index's answer: only an `api` record
makes a candidate "reported by an index" for `api --image-url` (section 7). It is not a reverse
search: the report's "Searches run" lists it as a fact-check record, and the skip notice stays.
The earlier paths were wrong for a review: `revsearch.py import --engine manual` counts as a
reverse search that ran, and `fetch.py --url` gives a page no candidate, so its pictures get no
basis and no review gate holds. The origin resolver is unchanged; for an import record "the
site the index says published it" reads "the site of the review URL" (no item can carry that
origin today). `docs/EVIDENCE-RULES.md` is unchanged: no rule changes.

### Amendment (2026-11-20, ADR-0028 Q13): a picture the review's markup names counts

Decided by the maintainer on 2026-11-20 (ADR-0028 Q13 (a), with every guard), implemented in
M6-06. The cost stated in section 6, "a review page that does not show the picture gives no
tag", is lifted for a picture the page's own ClaimReview markup names (B-198, Aos Fatos in
M5-07): `fetch.py` adds those pictures to the page-picture queue after the page's own pictures,
within the page's `K` pictures and `2K` requests of ADR-0020 (at most `K - 1` of them, their
request slots kept at the queue's end; the page's own pictures stop at `K` minus their number,
so `K = 4` keeps at most 3 own and 1 named picture, and `K = 1` keeps the own one). A named
picture the page also lists among its own pictures is queued as an own picture only, so one
listed past the `2K` requests is never requested (stated cost). `fetch.py` records each with `page_origin_basis` `listed` (the
page's own markup names it), `named_by: claim_review` and `claim_review_index`, the naming
review. `FACTCHECK_MATCH` on such a row holds only when every condition of section 6 holds: (1)
the review's publisher is a listed IFCN signatory; (2) the page's own ClaimReview rating classes
`false_context` and no review of the page has an excluding class (`altered`, `ai_generated`,
`satire`, `mixed`, `true`, `ambiguous`); (3) the row is of a `NEAR_DUP` class and not near a
limit; (4) the item's target is a `time`, `place` or `event` claim (8.2); and (5) the rating
read is the naming review's own: a picture one review names never takes another review's
rating on the same page. The risk accepted: a review that names several pictures in markup rates
them together, and one of them may be the subject's genuine twin; the rating class guards most
such pages (`mixed` is excluding).

### Amendment (2026-11-13, M5-00 review): no Open-Meteo subscription path

Open-Meteo offers no trial, and historical data under a subscription needs its paid Professional
plan ("Historical, climate, ensemble, and satellite radiation APIs require the Professional API
Plan"; "Use the free tier for evaluation and prototyping", pricing page read 2026-11-13). A
subscription path could not be tested, so it is not built: `context.py weather` uses the free
service, and `SKILL.md` and `DATA-SOURCES.md` tell commercial users that Open-Meteo requires a
Professional subscription (parked as ideas). The maintainer asked to skip paid-only
services without a free way to test them.

## Consequences

- `OUT_OF_CONTEXT` gains two gates; both rest on a fixed rule over a recorded file, and both are
  shown with what they rest on (the crop; the review page and its rating).
- Weather adds context for the agent and the report, never a verdict.
- New data files with dated sources (`data/factcheckers.json`, `data/factcheck-ratings.json`)
  and their refresh script; the publisher list holds no personal names.
- EVIDENCE-RULES sections 4, 5, 7 and 8.2 change in M5-04 (its PR waits for the maintainer).
- M5-07 [MAINTAINER] validates on real cases (C1 and C3 of M3-08, day-night recycled photos, the
  API with a key) and runs the milestone's release checks.

## Alternatives considered

Per section above. Leaving both tags unused was rejected (recycled photos with an impossible
time of day or an existing fact-check are the most common out-of-context cases).
