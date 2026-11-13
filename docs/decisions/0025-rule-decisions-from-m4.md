# 0025. Rule decisions after M4: detector targets, search echoes, web archives, open redirects, shared hosts, uncited timelines

- Status: accepted
- Approved: maintainer, 2026-11-13 (M5-00, in the maintainer's session: each item shown with a
  use case, the logic today, options and the verdict before and after; every item as
  recommended)
- Date: 2026-11-13
- Task: M5-00 (implemented by M5-05 and M5-06)
- Amends: ADR-0021 sections 3 and 7, ADR-0023 sections 1.2, 1.5, 1.7, 2.1 and 3.8
- Backlog: B-156, B-159, B-160, B-161, B-162, B-163, B-164, B-183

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
