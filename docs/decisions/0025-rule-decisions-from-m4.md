# 0025. Rule decisions after M4: detector targets, search echoes, web archives, open redirects, shared hosts, uncited timelines

- Status: accepted
- Approved: maintainer, 2026-11-13 (M5-00, in the maintainer's session: each item shown with a
  use case, the logic today, options and the verdict before and after; every item as
  recommended)
- Amended: maintainer, 2026-11-17 (M5-05 audit, in the maintainer's session: each item shown
  with a use case, the logic today, options and the verdict before and after; every item as
  recommended): detector items on claims (B-190), weak items against `H:authentic` (B-191), a
  tie for the earliest copy (B-192); after a second audit, a contradiction never lifts the
  doubt on `AUTHENTIC` (B-193, B-194) and an AI copy whose lookup failed holds (B-195); see
  "Amendment (2026-11-17, M5-05)" below
- Amended: maintainer, 2026-11-19 (M5-08 PR approved as proposed, in the maintainer's session;
  M5-07 validation follow-ups A-1 to A-3, placed in M5-08; A-2 kept out after review):
  two more archive capture forms that the archives document; see "Amendment (2026-11-19,
  M5-08)" below
- Amended: maintainer, 2026-12-19 (M9-05, in the implementing session): two more web archives and three proxies
  in section 4's closed list; see "Amendment (2026-12-19, M9-05)" below
- Date: 2026-11-13
- Task: M5-00 (implemented by M5-05 and M5-06; the amendments by M5-05 and M5-08)
- Amends: ADR-0021 sections 3 and 7, ADR-0023 sections 1.2, 1.5, 1.7, 2.1 and 3.8
- Backlog: B-156, B-159, B-160, B-161, B-162, B-163, B-164, B-183; amendment B-190 to B-195
- Amended by: [ADR-0038](0038-rule-decisions-after-claims-mode.md) sections 4-5, 2026-12-24 (implemented in M10-03):
  a name with `ß` or `ς` is its own site (its cost for this ADR's section 5: a move from `strasse.de` to
  `straße.de` whose address also names `strasse.de` in its path or query is refused as an open redirect);
  in amendment A7, a copy on the Google Translate proxy that hides the site gives no origin, and the prefix
  `1-` is read as documented. Google's AMP viewer (A7) is read in any letter case (decided by the maintainer
  the same day, M10-03).
  [ADR-0039](0039-claims-mode-extended.md) section 3, 2026-12-26 (implemented in M11-03): the closed list of section 4
  and amendment A7 gains the UK Government Web Archive, Jina Reader and Arquivo.pt's extracted text; a Wikiwix cache
  page gives no origin

## Context

The evidence audits of M4 (M4-05, M4-07, M4-11, M4-14) left eight rule questions, six of them
strict xfails in `tests/adversarial/` (`test_board_m4_07_attacks.py`,
`test_board_m4_11_attacks.py`). In each, an agent that is wrong, or steered by text on a page it
fetched, reaches a verdict the rules are meant to forbid. The board has to hold in that case.
Scores below use `T = ln 10`; a signed capture is strength 20 (ln 20), and the detector kind
counts for ln 5 at most in all.

## Decision

### 1. Detector items never touch `H:authentic` (B-156)

No item of kind `detector` may have target `H:authentic`, in either direction, whatever its
family and whatever file it cites (the existing family and file rules of EVIDENCE-RULES section 4
still narrow its other targets). Refused
at add time (exit 2) and reported by `check` as `DETECTOR_TARGET`.

Case: a signed Pixel 10 photo; the agent files its own error level analysis as family
`error-level` and a copy of the `noise` map outside `forensics/maps/` as `noise-map`, both
contradicting `H:authentic`. Today both are accepted, ln 20 - ln 5 = ln 4 < T, and `AUTHENTIC`
becomes `UNVERIFIED`. After: both are refused and the verdict stays `AUTHENTIC`, as ADR-0021
section 3 intends ("cannot take a correct `AUTHENTIC` away"). The rule keys on the kind, so no
family spelling or file copy escapes it.

Rejected: "`detector` items on subject files take the forensic target" (keys on the file, so a
copy elsewhere still escapes).

### 2. ADR-0021 section 7 binds `detector` items (B-164)

The AI-detector target ("supports `H:ai_generated`") for items citing `irr.detectors/1` or a copy
under `aigen/plugin-input/` applies to `detector` items, as EVIDENCE-RULES section 4 and
`board_gates.detector_targets` already state. ADR-0021 section 7 is reworded to match; behaviour
does not change. An `observed` or `inferred` item on the plugin's copy of the subject is an
observation of the subject (origin `agent`, cap 3 or 2, never a gate), exactly as weak as the same
item citing `input/`. Family `watermark` and any item citing `irr.aigen/1` keep their any-kind
rule (B-157).

Rejected: extending the target to every kind (forbids an observation that is harmless, for no
gain).

### 3. One echo rule for search words (B-159, B-160)

In addition to the rule of ADR-0023 section 1.2 (B-089), which stays, a `read` quote is refused
(`READ_NOT_FETCHED`, "part of the URL that was requested") when, after
the quote normalisation (`textnorm.normalize_text`), it shares a run of **4 or more consecutive
words** with any of these parts, decoded, of **any URL the fetch passed through** (the requested
URL, every redirect hop, the final URL):

- every query value and the fragment, with values split on `&` and on `;`;
- `;` parameters of path segments;
- the path segments that follow a search-like route segment from a closed list (`search`, `s`,
  `find`, `q`, `query`, `results`, `tag`, `tags`, and their common translations, fixed in the
  implementing task).

`fetch.py` records the redirect chain of every item (`irr.fetch/1`, additive: every hop's URL in
order; records written before have none, and their check reads the requested and final URL as
today).

Case: an unsigned picture whose XMP declares AI generation (`META_AI` needs an outside
corroboration). The agent searches a news site for `this picture was made by an AI generator`;
the page answers "No results for this picture was made by an AI generator in our archive", and
the agent quotes part of it. Today the quote is accepted as the site's words and the verdict is
`AI_GENERATED`; likewise for `/search/<words>`, `;q=<words>` and a shortener that redirects
through `/search?q=<words>` to `/results/77`. After: refused; `META_AI` stays uncorroborated and
the verdict is `UNVERIFIED`.

Cost: only quotes from a page fetched with those words are affected (a search results page); the
article fetched at its own URL is not. Stated gap: other path segments are not read, because
news URLs carry headline slugs (`/2024/10/hurricane-photo-is-fake`) that a genuine headline quote
repeats.

### 4. Other web archives are the archived site (B-161)

`origin.py` holds a closed list of web-archive URL forms:

- forms that carry the original URL take that URL's registrable domain, as Wayback captures do
  since B-090: archive.today in all its domains (`archive.ph`, `archive.is`, `archive.li`,
  `archive.today`, `archive.vn`, `archive.md`, `archive.fo`; `/<timestamp>/<URL>` and
  `/o/<id>/<URL>`), Archive-It (`wayback.archive-it.org/<collection>/<timestamp>/<URL>`);
- forms that hide the original URL get no origin (`ORIGIN_UNRESOLVED`): `ghostarchive.org/archive/
  <id>`, an archive.today short link `/<id>`.

Case: a claim about a flood; the agent quotes the report from `a-news.com` and again from an
`archive.ph` copy of it. Today: two origins, the claim is `SUPPORTED` from one publisher. After:
one origin; the claim needs a second, independent source. Cost: a page kept only behind a short
link cannot be cited; the agent uses the long archive.today form or a Wayback capture.

### 5. An open redirect is no merge link (B-162)

A fetch redirect is not a merge link when its requested URL (or an earlier hop) contains the
target URL or its registrable domain, in a query value, the fragment or the path: the requested
site forwards to an address the request named (an open redirect). Checked at merge time and by
`check` (`MERGE_UNSUPPORTED`), next to the redirect-hub rule (B-091).

Case: a signed capture; two independent sites each say the picture is AI-made (strength 4 each,
ln 16 together, so `UNVERIFIED`). The agent fetches `a-site.com/out?url=https://b-site.com/ai`
and merges the two sites. Today the merge is accepted, the sites count once (ln 4 < T) and the
verdict is `AUTHENTIC`. After: the merge is refused and the verdict stays `UNVERIFIED`. A real
domain move (`old.com/story` to `new.com/story`) does not name its target and still merges.

Rejected: no merge from any redirect of a URL with a query (breaks real redirects that keep
tracking parameters); merges only from engine-chosen URLs (too narrow for agent fetches of a
moved page).

### 6. Credits need an engine pairing or a listed picture (B-163)

A page lends its **credits** to a picture (`firstseen.py` reads them, `ORIGIN_TRACED` may follow)
only with `page_origin_basis` `engine` or `listed`. With `same_domain` the page still lends its
**origin** (counting and merges are unchanged), but no credit: `firstseen.py` reads none of the
page's credits, and `ORIGIN_TRACED` needs the earliest copy's basis to be `engine` or `listed`.
`ORIGIN_AI` keeps the reading of ADR-0023 section 2.1 (it only lowers, and needs corroboration).

Case: the agent imports a candidate pairing a Wikimedia Commons page that credits a known
photographer (a different file) with the subject's copy on `upload.wikimedia.org`; or
`alice.github.io` with `bob.github.io/flood.jpg`. Today the shared registrable domain gives
`same_domain`, the page's author becomes the earliest copy's credit, and `ORIGIN_TRACED` opens
the way to `AUTHENTIC`. After: no credit, no `ORIGIN_TRACED` from that pairing.

Cost: an earliest copy whose page does not list its exact image URL (M3-08 C1's named copy lists
only resized variants) loses its credit; it still dates the picture, so `EARLIER_COPY` and
`OUT_OF_CONTEXT` are unchanged. Only `AUTHENTIC` by credit becomes harder.

Not taken now (optional, with this decision): the public suffix list's private section
(`include_psl_private_domains`), which would make `alice.github.io` and `bob.github.io` different
registrable domains; it does not cover Wikimedia, and it changes origins everywhere.

### 7. Every latest timeline of the run counts in the conflict check (B-183)

At verdict time the board reads the latest recorded `irr.firstseen/1` output of the run (every
latest ledger line of that schema, cited or not) and adds the conflict-side tags it carries,
`ORIGIN_AI` at `/result/earliest`, `LOCAL_EDIT` at each candidate and `NEAR_LIMIT_HOLD`, to the
conflict check of 8.1 step 1, as if cited. Like B-100 (ADR-0023 section 3.8) it adds no evidence
and only lowers a verdict: a conflict pair found this way gives `CONFLICT` with a note that names
the record and the pointer the board read. A record that does not validate is a predicate error
(step 0), as for cited records.

Case: a signed capture and a reverse-search timeline whose earliest copy's page says "created
with Midjourney". Cited at `/result/earliest`, `ORIGIN_AI` against `C2PA_CAPTURE` gives
`CONFLICT`. Today the agent can cite the record at another pointer, or not at all, and the verdict
is `AUTHENTIC`. After: `CONFLICT`, with a note naming the uncited copy. The same holds for an
archived edited copy (`LOCAL_EDIT`) and a held row (`NEAR_LIMIT_HOLD`).

Cost: a stale or partial timeline still in the run can lower a verdict; reading only the latest
ledger line per output keeps that small, and the remedy is a new run.

Rejected: only cited records (the agent escapes by not citing the record).

### Amendment (2026-11-17, M5-05)

The M5-05 evidence audit left three questions, each a strict xfail in
`tests/adversarial/test_board_m5_05_attacks.py`. Decided by the maintainer as recommended.

**A1. Detector items on claims only through an item rule (B-190).** Section 1 closes
`H:authentic`, but a claim that `AUTHENTIC` needs `SUPPORTED` stayed open: a signed capture
supports its time claim with `C2PA_CAPTURE` at strength 20, and two detector items of renamed
families (`error-level`, `noise-map`) contradicting that claim take it to ln 20 - ln 5 = ln 4 < T,
so `AUTHENTIC` becomes `UNVERIFIED` by the arithmetic of section 1. Decision: a `detector` item
may target a claim only when the schema of the file it cites declares an item rule
(`register_item_rule`), which then judges it; today that is `irr.weather/1` alone, whose rule
lets a weather record contradict only its own time or place claim (ADR-0026 section 3). Any
other `detector` item on a claim is refused at add time (exit 2) and reported by `check`
(`DETECTOR_TARGET`). With section 1, detector output outside the weather record targets only
`H:manipulated` and `H:ai_generated`. No production script writes another detector item on a
claim, so nothing measured is lost. Weather keeps its reach: a rain mismatch on the claimed day
may still lower a claim the capture supports (capped at ln 5, never a gate), since it is a real
reason to hold a verdict. Rejected: keeping it as a stated gap; also barring weather.

**A2. Weak items may lower `AUTHENTIC`, never raise it (B-191).** An `observed` item citing a
forensic map and contradicting `H:authentic` (cap 3) takes `AUTHENTIC` from a signed capture
(ln 20 - ln 3 < T). The same holds for an `observed` item on any file, an `input/` crop
included: it is the agent's own doubt, origin `agent`, never a gate. Decision: kept. A doubt of
the agent's eye holds a signed capture at `UNVERIFIED`, the safe direction; section 2's reason
(forbidding a harmless observation gains nothing) applies. The rule text of ADR-0021 section 3
and invariant I17 is read as "detector items cannot take a correct `AUTHENTIC` away"; the
xfail becomes a passing test of this behaviour. Rejected: refusing `observed` and `inferred`
items on detector output files for `H:authentic` (cosmetic: the same doubt on an `input/` crop
has the same effect); refusing every weak item against `H:authentic` (removes the agent's only
way to flag a visible doubt against a signed capture).

**A3. A tie for the earliest copy holds an AI statement (B-192).** Copies that differ and are
archived in the same second leave no earliest copy (ADR-0018, B-101), so an AI statement on one
of them gives no `ORIGIN_AI`, and unlike a row near a limit (B-106) nothing withheld the tag
visibly: a signed capture stayed `AUTHENTIC` with a copy as old as any saying "Made with
Midjourney" in the run. Decision: when the candidates that tie for the earliest copy differ
and one of them carries an AI statement, the record shows `NEAR_LIMIT_HOLD` at
`/result/earliest`. The hold forms the conflict pairs of `ORIGIN_AI` (EVIDENCE-RULES 8.1 step 1),
cited or not (section 7), satisfies no gate and corroborates nothing, so the tie can lower a
verdict to `UNVERIFIED` and never give `AI_GENERATED`. Rejected: `ORIGIN_AI` from any tied
copy (a tie would decide, against ADR-0018); a stated gap.

The audit of A1 to A3 left three more questions, older than M5-05, decided by the maintainer on
the same day as recommended.

**A4. A contradiction never lifts the doubt on `AUTHENTIC` (B-193, B-194).** `AUTHENTIC_CAPTURE`
needs `score(H:manipulated) < T` and `score(H:ai_generated) < T` (EVIDENCE-RULES 8.1 step 4).
Case: a signed capture, and one outside page saying the picture was doctored (`H:manipulated`
at ln 10): the verdict is `UNVERIFIED`. The agent adds a `detector` item of a renamed family
(`error-level` on a crop), or its own `observed` or `inferred` note, contradicting
`H:manipulated` at ln 3: the score falls to ln 3.3 < T and the verdict became `AUTHENTIC`.
Decision: the two conditions of 8.1 step 4 compare the **supporting evidence alone** of
`H:manipulated` and of `H:ai_generated` (their supporting groups, the detector cap applied;
`board_rules.supporting_ratios`) with T: a doubt the evidence raises stays raised, whatever
contradicts it, and the `missing:` note says so. Scores, the other statuses and the other
verdicts are unchanged; the change only withholds `AUTHENTIC`. It closes B-193 at its root
without a new detector rule. Rejected: "every `detector` item only supports" (leaves the weak
kinds, B-194); refusing weak items against hypotheses (removes harmless observations).

**A5. An AI copy whose lookup failed holds (B-195).** A whole-subject candidate (one that could
be the earliest copy, ADR-0016 section 2) whose archive lookup failed (`archive_status:
unavailable`) and that carries an AI statement may be older than every dated copy; B-138 a
already withholds `ORIGIN_TRACED` for that reason, but its statement gave nothing, so a signed
capture stayed `AUTHENTIC`. Decision: the record shows `NEAR_LIMIT_HOLD` at
`/result/earliest`, as for a tie (A3): conflict pairs only, cited or not, no gate, no
corroboration. `none` (no capture) is an answer and holds nothing.
*Amended by ADR-0030 section 10 (M6-21):* a failed lookup of a whole-subject candidate withholds
`ORIGIN_AI` whatever that candidate's statements: while one is `unavailable`, `/result/earliest` gives no
`ORIGIN_AI`, and shows `NEAR_LIMIT_HOLD` when the earliest copy carries an AI statement (a
credited first publication whose lookup failed no longer lets a later repost calling the picture
AI become the earliest copy; EVIDENCE-RULES invariant I14e).

### Amendment (2026-11-19, M5-08)

**A6. The capture forms the archives document (M5-07 A-1 to A-3).** M5-07 read each archive's
own documentation (archive.today's FAQ, Archive-It's "About Wayback URLs") and found three
documented capture forms outside section 4's list, which gave no origin. Two of them name a
capture's archived URL in its path, so the archived site is that URL's domain, as for the other
forms:

- archive.today dates separated with `:` (`/2013.04.17-12:08:20/<URL>`);
- Archive-It `/org-<number>/<timestamp>/<URL>`, an organisation in place of the collection.

The third, archive.today `/newest/<URL>` and `/oldest/<URL>`, stays out: a fetch follows it to
a capture whose own address the list reads, and a `/newest/` URL that was not redirected can be
archive.today's own "no capture" page, whose words are not the archived site's (M5-08 review).

Lists, calendars and queries (`/<URL>`, `/<domain>`, `/*.<domain>`, `/<collection>/*/<URL>`,
`/<collection>/2007*/<URL>`, `-test`, `/all/`) are not one page's capture and still give no
origin. Placed by the maintainer on 2026-11-19, with the M5-07 follow-ups.

### Amendment (2026-12-19, M9-05)

**A7. Two archives and three proxies.** The M9-05 audit read a listed influence-network page through Arquivo.pt, the
Library of Congress web archive, the AMP cache, Google's AMP viewer and the Google Translate proxy: each served the
site's page under its own domain and counted as a second, unlisted origin (the M5-06 attack on proxies and other
archives, kept as a strict xfail since). The maintainer added them to section 4's list, in both modes:

- Arquivo.pt (`/wayback/<timestamp>[suffix]/<URL>`, `/noFrame/replay/<timestamp>[suffix]/<URL>`) and the Library of
  Congress (`webarchive.loc.gov/<collection>/<timestamp>[suffix]/<URL>`) carry the original URL; their other pages
  stay `domain:arquivo.pt` and `domain:loc.gov`;
- the AMP cache (`<encoded host>.cdn.ampproject.org/c|v|i|r/[s/]<host>/<path>`) and Google's AMP viewer
  (`google.com/amp/[s/]<host>/<path>`) carry the site's host and path; Google's other pages stay `domain:google.com`;
- the Google Translate proxy encodes the site's host in its one label under `translate.goog` (`-` for `.`, `--` for
  `-`) and is read as `https://<host>/<path>`;
- any other AMP cache path and a translate.goog host that decodes to no site give no origin.

Other archives and proxies (the UK Government Web Archive, Wikiwix, reader proxies) stay out: a copy there is its
own origin (the M5-06 attack keeps them as a strict xfail). Changed by ADR-0039 section 3 (M11-03): they are listed.

## Consequences

- Six strict xfails become acceptance tests of M5-05 and M5-06 and must pass;
  `docs/EVIDENCE-RULES.md` sections 4, 5, 7 and 8 change (their PRs wait for the maintainer).
- `irr.fetch/1` gains the redirect chain (additive); older records are read as before.
- Boards written before these tasks can fail `check` (`DETECTOR_TARGET`, `MERGE_UNSUPPORTED`,
  `ORIGIN_MISMATCH` for archive copies); the remedy is a new run, as for earlier rule changes.
- `SKILL.md` (M6-01) tells the agent to quote the article at its own URL rather than a search
  results page, and to cite the long form of archive copies.

## Alternatives considered

Per decision above. Leaving the gaps open as stated gaps was rejected for all eight: each gives a
wrong strong verdict (`AUTHENTIC`, `AI_GENERATED`, `SUPPORTED`) from an agent's mistake or a
fetched page's text, which the board exists to prevent.
