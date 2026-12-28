# Evidence rules (specification for `board.py`)

This document is the specification of the evidence board. Code must implement it exactly.
Changing any rule, cap, threshold or gate is an `[ARCH]` decision that needs maintainer approval and
an ADR. Rationale for the rules is in `docs/research/verification-landscape.md` and ADR-0004.

## 1. Concepts

- **Subject:** the media being checked: one picture or video (with its keyframes), given as
  one or more files (a screenshot and the full-size original, say); every subject file is
  measured by intake, and every rule covers all of them (ADR-0028 Q3 (b)).
- **Claims** `C1..Cn`: atomic statements about the subject's context, created by the agent from
  the claimed context. Kinds: `time`, `place`, `event`, `source`, `other` (claims mode:
  section 11.2).
- **Integrity hypotheses:** `H:authentic` (genuine capture), `H:manipulated` (content altered),
  `H:ai_generated` (synthetic).
- **Target:** a claim ID or an integrity hypothesis.
- **Evidence item:** one piece of evidence for or against one target, citing one file.
- **Origin:** where an item's information comes from. Items sharing an origin are not independent.
- **Gate tag:** a label computed by the board (never set by the agent) from the cited file,
  proving that a specific kind of evidence exists. Verdicts require gate tags.
- **Mode:** a board checks a picture or video (`media`) or the claims of a text (`claims`,
  section 11). The subject, the integrity hypotheses, the integrity status (8.1), the claim kind
  `source` and the gates and verdicts of 8.2 and 8.3 are media-mode only; claims mode has an
  input text instead of a subject, the claim kinds `quote` and `number`, a span on every claim,
  a not-checked list, and its own gates and verdict (11.5, 11.6).

## 2. Claims

| Field | Required | Notes |
|---|---|---|
| `id` | auto | `C1`, `C2`, ... in creation order |
| `kind` | yes | `time`, `place`, `event`, `source`, `other` |
| `text` | yes | the claim as a neutral statement, at most 300 characters |
| `value` | no | structured value: `time` → `{"start": ISO-8601, "end": ISO-8601}`; `place` → `{"lat": float, "lon": float, "radius_m": float}`, `{"name": str}`, or both in one object (`lat`, `lon` and `radius_m` always together, `radius_m` > 0; the name is not geocoded or checked against the coordinates) |

Claims are rewritten into neutral statements: "The photo was taken on 2026-03-01 in city X",
never "Why did X happen on 2026-03-01?" (false-premise framing).

## 3. Evidence items

| Field | Required | Notes |
|---|---|---|
| `id` | auto | `E1`, `E2`, ... |
| `target` | yes | `C<n>` or `H:authentic` / `H:manipulated` / `H:ai_generated` |
| `direction` | yes | `supports` or `contradicts` |
| `kind` | yes | see section 4 |
| `strength` | yes | likelihood ratio >= 1.0 in the stated direction; capped by kind (section 4) |
| `file` | yes | path relative to the run directory; must exist, be a regular file inside the run directory (no symlinks out) |
| `file_sha256` | auto | recorded when added; re-checked by `check` |
| `cited_schema` | auto | schema of the cited file when it is an `irr` envelope (of any run, under any file name, with or without a UTF-8 BOM), else none; a cited file over 16 MiB that starts like JSON is refused (exit 4); recorded when added, re-checked by `check`; decides the item's group and declared origin (section 5) |
| `pointer` | if JSON | RFC 6901 JSON pointer into `file` when the evidence refers to one object in a JSON output; must resolve |
| `quote` | if `read` | verbatim text, at least 8 letters or digits after normalisation (section 4), that must occur in `file` |
| `origin` | yes | normalised origin key (section 5); derived by the board where the rules fix it (section 5: a declared origin, a resolved origin, a fetched file's domain, `subject` for a `detector` item on a file about the subject, `agent` for `observed` and `inferred`), and then filled in when the agent gives none; a given origin must equal it |
| `family` | if `detector` or `computed` | method family, e.g. `c2pa`, `exif`, `match`, `wayback`, `weather`, `watermark`, `ela`, `noise`, `jpeg-dq`, `copy-move`, `ai-detector:<name>`; for `computed`, one of the families the cited schema declares (section 7). The **detector families** `ela`, `noise`, `jpeg-dq`, `copy-move` and `ai-detector:<name>` are detector output: only kind `detector` may name them, whatever the cited file (section 4). A `detector` item citing an envelope of a production schema names one of the detector families that schema declares; an `irr.test/*` schema without a declaration accepts any (section 7) |
| `why` | yes | at most 500 characters, plain statement of what the evidence shows |
| `gate_tags` | auto | computed from `file` + `pointer` by registered predicates (section 7) |
| `predicate_error_at_add` | auto | whether a predicate failed on the item when it was added (8.3 step 0); false on boards written before M3-09 |

Rejected at add time (exit 2, nothing written): missing/out-of-run file, unresolvable pointer,
`read` without a matching quote, `detector`/`computed` without `family`, unknown target, strength
that is not a finite number >= 1.0, a `computed` item that does not cite a traced output
(section 4), names a family its schema does not declare or a second family for one output
(section 5), an item of any kind whose origin is not the one the rules derive (section 5), an
item citing an object of a schema with an origin resolver at a pointer the resolver does not
resolve (section 5), a `read` item that cites neither a fetched `.txt` nor an allowed recorded
output (section 4), or that quotes a recorded output of a production schema declaring neither an
origin nor a resolver (B-094, section 5), an item of any kind citing one of the board's own
outputs (section 4), a detector family on another kind than `detector` (section 4), a `detector`
item naming a detector family its cited schema does not declare (section 7), an item of another
kind citing a detector-only schema (section 5), detector output for another target or direction
than its own (section 4), an item the cited record's item rule refuses (section 4: a weather
record cited otherwise than to contradict its own time or place claim; a sun record cited
otherwise than by a `computed` item of family `sun` that contradicts its own time or place
claim at a rule with a mismatch), an item of any kind citing a file under `report/` (section 4),
an `observed` item citing anything but a picture (section 4, `OBSERVED_NOT_PICTURE`), a
`detector` item that misnames the plugin or method of what it cites or cites a result that is
not `ok` (section 4, `DETECTOR_MISMATCH`), the family `weather` on an item citing anything but
a weather record (section 4), a `read` item quoting a fetch whose requested URL, a redirect hop
or final URL was too long to record (section 4, `READ_URL_UNRECORDED`).

Strength above the kind's cap is **clamped** and the clamp is reported; the requested value is kept
as `strength_requested`. Two more clamps, to 2, reported as `STRENGTH_CLAMPED` with the reason
(ADR-0030 sections 7 and 12). Each spares an item only when its cited record shows the claim's value
in the item's own direction. (1) An item of family `match` or `firstseen` whose target is a time
claim, unless it contradicts the claim and carries `EARLIER_COPY` or `FACTCHECK_MATCH` (its row
shows an earlier existence or a review of the claim, which only contradict it). (2) An item of any
kind or family that cites a record of the intake group (`irr.intake/1`, `irr.keyframes/1`) and whose
target is a time or place claim, unless it supports the claim and carries `C2PA_CAPTURE` for it (the
record signs a value that matches the claim), or it contradicts the claim and the record signs a
value of the claim's kind, every one outside the claim (a signature time standing in for a capture
time counts only when it lies before the claim's start: it bounds the capture from above); on a
board with more than one subject file no contradicting item is spared. A record signs a value of a
claim's kind when the cited file would carry `C2PA_CAPTURE` for `H:authentic`, carries none of
`C2PA_AI`, `C2PA_AI_EDIT` and `META_AI`, and was read with exiftool without an error (no note that
its tags may be incomplete), and its active manifest signs, for a time claim, a capture time with a
valid RFC 3339 zone or, under the claim-value match of section 7, a signature time that stands in
for one, and, for a place claim with coordinates, a GPS position. A time or GPS position that the
manifest does not sign (EXIF or XMP of the file) is never a signed value, whatever family cites it.
A record signs such a value only when every latest intake output's reading of the same bytes (the
same sha256, under any path) would itself sign it: a reading the predicate reads, of a subject
file of the board, meeting every condition above and signing values all outside the claim (one
file is one subject, whichever reading is cited); while a latest intake output of the run cannot
be read as recorded, no record signs a value (ADR-0030 sections 14.2 and 14.4 (a), (c)).

**Withdrawn items** (ADR-0030 section 8). `board.py evidence withdraw`
marks an item withdrawn with a reason and a time; the item stays in `board.json` and the ledger, and the report lists
it under "Withdrawn". A withdrawn item adds no score, satisfies no gate, is no origin and no corroboration. Its tags
still count in the conflict check (8.1 step 1), and a timeline it cites still withholds `AUTHENTIC` (8.3 step 5):
withdrawing never hides a conflict or an earlier copy. A withdrawn item cannot be withdrawn again or superseded.
`check` checks a withdrawn item only for its file, since its tags are recomputed from that file (ADR-0031 section
1): a missing, changed or outside file, a changed cited schema, a cited board output, a pointer that no longer
resolves, and a `computed` item's record that no longer traces to the subject or is no output envelope (which
yields no tags) are violations as for any item. It reports no violation about how the item would count, which it no
longer does: its strength (`STRENGTH_UNCLAMPED`), its stored tags (`GATES_CHANGED`) unless the recomputed tags
lack one of them (a lost tag could hide a conflict, so then `GATES_CHANGED` stays and the remedy is a new run), its
origin, a family its schema does not declare, and the citation, detector, quote and item rules. Board-level checks (an unknown target, a family split,
merges) and warnings are unchanged. Since its stored origin is no longer compared, the `NEAR_LIMIT_HOLD` of a
withdrawn item withholds the origin the rules derive for it (section 5), its stored one only where the agent
chooses the origin; when none can be derived, no item counts among the two origins of `AI_GENERATED`'s
corroboration (8.1 step 2). So an item that a rule change or a skill update made invalid is withdrawn and
added again (section 9, "One skill version per run").

## 4. Evidence kinds and caps

| Kind | Meaning | Cap (max strength) |
|---|---|---|
| `computed` | A value measured by a project script from files in the run directory | 20 |
| `read` | A fact stated in a retrieved document, quoted verbatim | 10 |
| `observed` | The agent's visual observation of the subject (cite a picture: a crop, a keyframe, the subject picture) | 3 |
| `inferred` | Reasoning from other evidence | 2 |
| `detector` | Output of a forensic or AI-generation detector | 3 |

Additional cap: the **sum of contributions of all `detector` items to one target** is at most
ln(5) in each direction.

**An observation cites a picture** (ADR-0028 Q1, B-026, decided by the maintainer on
2026-11-20): an `observed` item cites a file of the run whose first bytes announce an image
(`irr_common/sniff.py`: JPEG, PNG, GIF, WebP, TIFF, HEIF, AVIF): a subject picture under
`input/`, a keyframe, a crop, a fetched picture, a thumbnail. A video, a JSON, text or HTML
file, or a file named like a picture whose bytes are none, is refused at add time (exit 2,
"an observed item cites a picture: <file> is <type>") and reported by `check`
(`OBSERVED_NOT_PICTURE`): an observation is about pixels, so it cites pixels, and an
observation of a video cites a keyframe or a crop of one. `inferred` items may cite any file
(an inference is about records). **No item of any kind cites a file under `report/`**
(compared case-insensitively), where the board's outputs live (`report/verdict.json`,
`report/evidence.jpg`, `report/report.json` and `report.md`): refused at add time and reported by `check` as `BOARD_OUTPUT_CITED`,
as the board's own schemas are. Stated gaps (M6-06 audit): both are file rules by path and
first bytes, so a copy of `report/evidence.jpg` placed elsewhere is a picture, and a text file
starting with an image signature passes as one; an observation is origin `agent`, cap 3, and
never a gate, so neither decides a verdict. For a picture too large to keep in memory the
first bytes are read separately from the hashed ones.

**Detector families** (ADR-0021 section 2, B-039): the forensic families `ela`, `noise`,
`jpeg-dq` and `copy-move`, like `ai-detector:<name>`, are detector output wherever they are used,
also on `irr.test/*` schemas and on files that are not envelopes: an item of another kind
naming one is refused at add time (exit 2, `family <f> is detector output: use --kind
detector`) and reported by `check` (`FAMILY_UNDECLARED`). So no forensic measurement can be
filed as `computed` (cap 20, outside the detector cap).

**A detector item names what it cites** (ADR-0028 Q4, B-174): a `detector` item citing an
`irr.detectors/1` record points at one plugin result (`/result/pictures/<i>/detectors/<j>`, or
inside it) whose `family` is the item's and whose `status` is `ok`; one citing an
`irr.forensics/1` record points at one method of a picture (`/result/pictures/<i>/methods/<m>`,
or inside it) whose family is the item's (method keys map to family names: `ela`, `noise`,
`jpeg_dq` → `jpeg-dq`, `copy_move` → `copy-move`; `forensics_model.FAMILY_OF_METHOD`) and whose
status is `ok`; one citing a map PNG under `forensics/maps/` names the method in the map's
file name (`<picture sha8>-<method>.png`, or `<method>.png`). Otherwise it is refused at add
time (exit 2, "the result at <pointer> is <family>/<status>, not <family>/ok") and reported by
`check` (`DETECTOR_MISMATCH`). A file rule like those of ADR-0009 (`irr_common/board_citations.py`),
not a predicate. **`weather` is a bound family** (ADR-0028 Q12, B-203): only an item citing an
`irr.weather/1` record may name it; any other item naming it is refused and reported as
`FAMILY_UNDECLARED`, so the report never shows another file as a weather check.

**Detector targets** (ADR-0021 sections 3 and 7): detector output supports only its own
hypothesis. An item of a forensic family, or a `detector` item citing `irr.forensics/1` or a
file under `forensics/maps/`, must have target `H:manipulated` and direction `supports`; an item
of an `ai-detector:*` family, or a `detector` item citing `irr.detectors/1` or a file under
`aigen/plugin-input/`, must have target `H:ai_generated` and direction `supports`. So must an
item of family `watermark`, and any item citing `irr.aigen/1`, of any kind (`computed`,
`observed`, `inferred`): a check shows a known
payload or nothing, and nothing is not evidence of a real photo (ADR-0021 section 6; B-157,
decided by the maintainer on 2026-11-09). The family
and the cited file are judged separately: an item they place on both hypotheses (an
`ai-detector:*` family on a forensic map, a forensic family on a plugin copy) can support
neither. Any other target or direction is refused at add time (exit 2) and reported by `check`
(`DETECTOR_TARGET`): an absent signal is never evidence for another target, so no detector can
contradict `H:authentic` or support it.

**No detector item on `H:authentic`** (ADR-0025 section 1, B-156, decided by the maintainer on
2026-11-13): no item of kind `detector` may have target `H:authentic`, in either direction,
whatever its family and whatever file it cites; the rules above still narrow its other targets.
Refused at add time (exit 2, `a detector item cannot have target H:authentic (ADR-0025 section
1)`) and reported by `check` (`DETECTOR_TARGET`). The rule keys on the kind, so neither a family
spelling outside the list (`error-level`, `noise-map`) nor a copy of a map outside
`forensics/maps/` escapes it: detector items cannot take a correct `AUTHENTIC` away (ADR-0021
section 3).

**Detector items on claims only through an item rule** (ADR-0025 amendment A1, B-190, decided
by the maintainer on 2026-11-17): a `detector` item may target a claim only when the schema of
the file it cites declares an item rule (`register_item_rule`, below), which then judges it;
today that is the weather record (`irr.weather/1`). Any other `detector` item on a claim is
refused at add time (exit 2, `a detector item cannot have target C<n>: ...`) and reported by
`check` (`DETECTOR_TARGET`), so renamed forensic families cannot take `AUTHENTIC` away through a
claim the signed capture supports either. Outside the weather record, detector output targets
only `H:manipulated` and `H:ai_generated`.

**Weak items may lower `AUTHENTIC`** (ADR-0025 amendment A2, B-191): an `observed` or
`inferred` item, origin `agent`, may contradict `H:authentic` within its cap, whatever file it
cites (a crop of `input/`, a forensic map): it is the agent's own doubt, and holding a signed
capture at `UNVERIFIED` is the safe direction. Against `H:authentic` it can only lower
`AUTHENTIC`, and it satisfies no gate (section 8.0). Contradicting `H:manipulated` or
`H:ai_generated`, a weak or detector item lowers that score but never lifts the block it puts
on `AUTHENTIC_CAPTURE` (8.1 step 4 counts supporting evidence only; amendment A4). The AI-detector target of ADR-0021 section 7 binds `detector` items (ADR-0025
section 2, B-164): an `observed` or `inferred` item on a plugin's copy of the subject
(`aigen/plugin-input/`) is an observation of the subject, origin `agent`, cap 3 or 2, never a
gate, as weak as the same item citing `input/`, and keeps any target.

**Context records only contradict** (ADR-0026 sections 3 and 5): a weather record
(`irr.weather/1`, `context.py weather`) holds reanalysis values for a 9 to 25 km grid cell, which
miss local events as often as detectors misfire. It is detector-only (section 5): only a
`detector` item of family `weather` may cite it (cap 3, ln 5 in all), and its **item rule**
accepts that item only when its direction is `contradicts` and its target is the time claim or
the place claim the record names (`result.claims`), the claim's value still being the one the
check was made for (the record's `interval`; the place rounded to 0.1 degrees equal to the
record's `request`), and the record's other claim being on the board with the value the record
was made for (ADR-0028 Q11, B-202: "the record was made for another value of C<n>"). Supporting,
any other target (another claim, a hypothesis) and a record that
does not validate are refused at add time (exit 2) and reported by `check` (`CONTEXT_RULE`):
weather consistent with a claim is not support, as any flood photo of any year is consistent
with a rainy day. The record gives no gate tag, so weather never decides a verdict.

An item rule is declared per output schema (`register_item_rule`): it sees how the item is filed
(kind, family, target, direction, pointer), what a predicate would see (section 7) and the
item's computed gate tags, and can only refuse the item. It runs on the cited bytes, recognised
as `cited_schema` is (section 3: any file name, with or without a BOM, of any run), so a copy
of a record at another path, recorded or not, is held to the same rule. A rule that fails, or
a pointer that cannot be followed, refuses the item. A rule also sees the board's claims by ID
with their values (`ItemView.claims`; never a predicate, I9), so the weather and sun rules
compare both claims a record names with the board's (ADR-0028 Q11): a record copied from
another run (same place, another day) is refused against either claim.

A sun record (`irr.context/1`, `context.py sun`; ADR-0026 sections 1 to 4) holds the extremes
of the sun's geometric elevation over every minute of a time claim's interval (at most 7 days)
and every point of a place claim's circle, the observations the agent gave from a closed
vocabulary with the crop said to show them, and one rule per decisive observation:
`direct-sunlight` has a mismatch when the highest elevation is at or below -2 degrees,
`night-sky` when the lowest is at or above +10 degrees. Every other observation (`clear-sky`,
`overcast`, `rain-falling`, `wet-ground`, `snow-falling`, `snow-lying`, `flooding`, a shadow's
azimuth) is recorded and has no rule. The record's **item rule** accepts an item only when all
of these hold: its kind is `computed` and its family `sun`; its direction is `contradicts`; its
target is the time claim or the place claim the record names (`result.claims`), the claim's
value still being the recorded one (`result.claim_values`: the interval, or the circle's `lat`,
`lon` and `radius_m`); its pointer is a rule of the record (`/result/rules/<i>`) for which
the item's computed gate tags hold `CONTEXT_CONTRA` (section 7: the sun's position recomputed
from `claim_values` rules the rule's observation out; the stored `elevation`, `extreme_deg` and
`mismatch` are never read); and the record validates (its rules are the ones its stored
observations and extremes give). Supporting, any other target, kind or family, a pointer
elsewhere, a rule without a recomputed mismatch ("the sun check shows no mismatch at <pointer>
for <claim>") and a record that does not validate are refused at add time (exit 2) and
reported by `check` (`CONTEXT_RULE`): the sun being where a claim needs it is not support, as
it is up on every day of every year. Stated limits: the observation is the agent's and the
crop is not verified to come from the subject (ADR-0026 section 1, accepted risks). The
predicate sees only the target claim's value, so an item against the time claim keeps its tag
when the place claim is changed afterwards (I9); the item rule compares the other claim's
value with the record's, so `check` reports such an item as `CONTEXT_RULE` (ADR-0028 Q11).

A `computed` item cites a **traced output** (ADR-0011): an `irr` output envelope of this run that
a skill script wrote, recorded in the run's output ledger (`.irr/outputs.jsonl`, latest line for
its path) with the file's current sha256 and schema, and that lists a subject file of the board
(same path and sha256) among its `inputs`, directly or through other traced outputs (at most 16
levels, cycles excluded). The board's own outputs (`irr.board/*`, `irr.verdict/*`,
`irr.check/*`, `irr.rank/*`, `irr.evidence/*`, `irr.report/*` (M6-02)) are never traced outputs
and are never evidence of any kind: the board's conclusion cited back would count as a new fact. An envelope written or edited by hand,
or copied from another run, is refused as `computed`. The ledger is a plain file in the run:
this stops accidental edits and files injected into the run, not a determined forger.

A `read` item cites one of (ADR-0015 section 2):

- a **fetched file** with a `.txt` suffix: a page's visible text that a recorded `irr.fetch/1`
  output of this run (latest ledger line for its path, current sha256, this run's ID) lists with
  the file's current sha256 (`result.items[*].text` or `body`); or
- a **recorded output** (`.json`) of this run, quoted inside one string value of its `result`,
  except the board's own schemas and `irr.revsearch/1`, `irr.fetch/1`, `irr.match/1` and
  `irr.firstseen/1` (their strings are URLs the agent chose, engine reports or excerpts of
  pages), and `irr.forensics/1`, `irr.aigen/1` and `irr.detectors/1` (statuses, rule names and
  plugin text, not facts stated by a source; ADR-0021 section 2), and `irr.context/1` (the
  agent's own observation words and computed numbers; ADR-0026 section 1), and
  `irr.factcheck/1` (the agent's query, search links and what an index reports about review
  pages: discovery only, as `irr.revsearch/1`; the agent fetches the review page and quotes its
  `.txt`; ADR-0026 section 7), and `irr.search/1` (the agent's query, search links and the URLs it
  imported: discovery only; M9-07); `irr.weather/1` is
  refused as detector-only (section 5). A production schema that
  declares neither an origin nor a resolver cannot be quoted either (B-094, section 5).

One exception, in claims mode only: a `read` item may cite a ClaimReview of a fetched page
(`irr.fetch/1` at `/result/items/<i>/claim_reviews/<j>`) and quote its `claimReviewed` (11.4).

Anything else is refused at add time (exit 2) and reported by `check` as `READ_NOT_FETCHED`: a
`.txt` the agent wrote, an edited or wrapped copy of an output, a page saved by hand. A text the
agent relies on without a fetch can be cited as `inferred`.

A quote of a fetched page that repeats the requester's own words is refused too
(`READ_NOT_FETCHED`, "the quote is part of the URL that was requested"; ADR-0023 section 1.2,
B-089; ADR-0025 section 3, B-159, B-160). Every URL the fetch passed through is read: the
requested URL, each redirect hop (`irr.fetch/1` `redirects`, M5-06) and the final URL; an item
written before M5-06 has no hops, and its requested and final URL are read as before. Of each
URL these **parts** are read: every query value (values split on `&` and on `;`, and each `&`
value whole, M5-08), the fragment, every `;` parameter of a path segment, and the rest of the
path after a search-like route segment (a whole segment, case-insensitive, the name before any
`;`, from the closed list `textnorm.SEARCH_ROUTE_SEGMENTS`: `search`, `s`, `find`, `q`,
`query`, `results`, `tag`,
`tags`, `buscar`, `busca`, `recherche`, `suche`, `cerca`, `ricerca`, `szukaj`, `zoeken`,
`poisk`, `poshuk`, `sok`, `haku`; the segments after it are read as one part). A part is
percent-decoded (`+` read as a space in the query and fragment), stripped of invisible
characters with line breaks and tabs read as spaces (as a page's text is), then normalised as
quotes are. The quote is an echo when it
occurs inside a part, as text or as consecutive words, or inside the whole query string or
fragment; when it contains a part of at least 8 letters or digits, as text or as words (an echo
quoted with the page's own words around it); or when it shares a run of **4 or more
consecutive words** with a part. A word is a maximal run of letters
and digits (categories `L*` and `Nd`) after normalisation, so hyphens, `+`, `%20` and `_`
separate words. Each **query parameter name** is read as a value too (ADR-0028 Q8 (a), B-200:
split as values are), so a request carrying its words in names (`?the+photo+shows+the+flood=1`,
or `?the+photo=1&shows+the+flood=2`) is an echo; stated cost: a quote that holds a parameter
name of 8 letters or more as words (`utm source`) is refused. **A URL too long to record** (ADR-0028 Q7, B-199): `fetch.py`
records a requested URL or hop longer than 2,048 characters as `(URL too long)`, which has no
part to compare, so a `read` item quoting a fetch item with such a requested URL, redirect hop
or final URL is refused at add time and reported by `check` (`READ_URL_UNRECORDED`, "the fetch
item's <requested URL|hop n|final URL> was too long to record, so its echo cannot be checked").
Other path segments are not read: news URLs repeat their headline as a slug
(`/2024/10/hurricane-photo-is-fake`), which a genuine headline quote repeats. Remaining gaps,
stated: a headline slug; a page that answers 200 for a missing path and repeats the path; and
words carried in a parameter whose value is redacted as a secret (`key`, `token`, ...:
`http.SECRET_PARAMS`), which no record keeps. Stated cost: a route segment of the list is
sometimes no search (`t.me/s/<channel>`, a share link `/s/<id>`, an election's
`/results/<slug>`), so a quote repeating what follows it there is refused; the agent quotes
the page at another address.

Quote normalisation for `read`: Unicode NFKC except for characters of category `No`
(superscripts, subscripts, vulgar fractions, circled digits, kept as they are, so "10²" does
not match "102"), case-folding, all whitespace runs collapsed to one space, straight/curly
quotes and dashes unified. Nothing else (no stemming, no fuzzy matching). The quote must hold
at least **8 letters or digits** (categories `L*` and `Nd`) after normalisation; punctuation,
symbols, spaces and invisible characters do not count (ADR-0015 section 8). Quotes are checked
in `.txt` and `.json` files only. `.html` and `.md` files are refused (exit 2): their source
holds text a reader does not see (hidden elements, comments, link targets), so a quote found
there proves nothing about the page; `fetch.py` stores a page's visible text as `.txt`, which
is cited instead (walkthrough Q9). For `.json` files the quote must occur inside one string
value.

## 5. Origins and independence

- Origin keys are lowercase strings in one of these forms:
  - `subject`: measurements on the subject media itself (metadata, forensics),
  - `domain:<registrable-domain>`: a web page (e.g. `domain:example.com`; subdomains collapse to
    the registrable domain; an internationalised name is written in its `xn--` form, and a name
    with `ß` or `ς` in its own one, `straße.de` as `domain:xn--strae-oqa.de`, another site than
    `domain:strasse.de`; ADR-0038 section 4),
  - `account:<platform>/<handle>`: a social media account,
  - `service:<name>`: an external dataset or API (e.g. `service:tineye`; the weather record
    of `context.py` declares `domain:open-meteo.com` instead, below),
  - `agent`: the agent's own observations and inferences,
  - `network:<id>`: a listed influence network, derived in claims mode only (section 11.5).
- **Derived origins** (ADR-0015 sections 3-4): where the rules fix an item's origin, the board
  derives it, `board.py evidence add` fills it in when `--origin` is left out, and a given origin
  must equal it (else refused at add time, `ORIGIN_MISMATCH` in `check`). In this order:
  0. for `observed` and `inferred` items, `agent`, whatever file they cite (ADR-0023 section
     1.1, B-088): three observations citing pages of three sites are one group of the agent's;
  1. a schema's **declared origin** (below);
  2. a schema's **origin resolver** (`register_origin_resolver`): the object at the item's
     pointer of a recorded output of this run gives the origin (`irr.fetch/1`: `domain:` of the
     fetch item's final URL at `/result/items/<i>`, and for an image item of a candidate whose
     own page item in the same output (requested as the page, `requested_as: page`, B-151) was
     fetched, of that page's final URL when the image item has a `page_origin_basis`
     (ADR-0018; ADR-0023 section 2.1, B-096); an image item whose bytes are a candidate's
     picture with a page origin in any recorded fetch output of the run takes that origin
     (B-138 d); `irr.revsearch/1`: `service:<engine>` of a candidate at
     `/result/candidates/<i>`, `agent` for an imported list; `irr.match/1` and
     `irr.firstseen/1`: a candidate, or the earliest copy, carries `domain:` of its page with a
     non-null `page_origin_basis`, else of the picture's final URL (`image_final_url`; ADR-0023
     sections 2.1 and 2.3, B-096, B-112); `irr.factcheck/1` (M5-03, ADR-0026 section 7):
     `domain:` of the review URL of a review at `/result/reviews/<i>`, the site the index says
     published it; a search link, the query and every other pointer resolve nothing. The
     schema declares no families and no predicate, so a factcheck record is never `computed`
     evidence and never a gate source: a review counts through its fetched page and the match
     row of its picture. An item at a pointer the resolver does not resolve
     (the whole result, a field inside an object), or citing an envelope of such a schema that
     is not a recorded output of this run, is refused (`ORIGIN_UNRESOLVED`): an agent-typed
     origin there would count as an independent source.

     **Which page lends its origin to a picture** (ADR-0023 section 2.1, B-096): `fetch.py`,
     which reads the candidate records, writes on each image item of a candidate why it may
     carry its page's origin (`page_origin_basis`), checked in this order: `engine` (the
     candidate comes from an `irr.revsearch/1` record of mode `api`, or of mode `browser` from a
     live search: `browser.browser` not null and `params.from_page` null; a record parsed from a
     saved page counts as an import), `listed` (the page's `image_urls` holds the picture's
     requested or final URL), `same_domain` (the picture's final URL has the page's registrable
     domain); null otherwise. `match.py` and `firstseen.py` copy it to their rows, because a
     resolver sees only the cited file. Every basis lends the page's **origin**; only `engine`
     and `listed` lend its **credits** (ADR-0025 section 6, B-163): with `same_domain` (a shared
     host such as Wikimedia, `github.io` or `wordpress.com`, where another file or another
     account shares the registrable domain) `firstseen.py` reads none of the page's credits and
     `ORIGIN_TRACED` does not follow (section 7); the page's AI statements are read with any
     basis (`ORIGIN_AI` only lowers and needs corroboration, ADR-0023
     section 2.1). Only an item requested as the candidate's page is its
     page (B-151): an image URL that answers HTML is not. A picture whose page was not fetched
     (refused by `robots.txt`, 4xx, only typed) carries its own host's origin and may give
     `NEAR_DUP` and `EARLIER_COPY` (B-112). Records written before M4-11 lack the fields: their
     rows carry the picture's host;
  3. for a **fetched file** (section 4), `domain:<registrable domain>` of the final URL of the
     fetch item that lists it (`ORIGIN_UNRESOLVED` without a registrable domain). Social
     platforms count as one origin per registrable domain (`domain:x.com`), never per account.
     A web-archive copy is the archived URL's domain: the archive recorded the publisher's page,
     it did not publish it (ADR-0023 section 1.5, B-090; ADR-0025 section 4, B-161). The forms
     are a closed list (`origin.archived_url`): a Wayback Machine capture
     (`https://web.archive.org/web/<timestamp>[suffix]/<URL>`); archive.today under any host of
     `archive.ph`, `archive.is`, `archive.li`, `archive.today`, `archive.vn`, `archive.md`,
     `archive.fo` (`/<timestamp>/<URL>`, the date's parts separated by `.`, `-` or `:`,
     and `/o/<id>/<URL>`); Archive-It
     (`wayback.archive-it.org/<collection>/<timestamp>/<URL>`, or `/org-<number>/` in place of
     the collection; ADR-0025 amendment A6, M5-08); Arquivo.pt
     (`arquivo.pt/wayback/<timestamp>[suffix]/<URL>`, `/noFrame/replay/<timestamp>[suffix]/<URL>`,
     and the text it extracted, `/textextracted?m=<URL>/<14 digits>`, plain or percent-encoded;
     ADR-0039 section 3, M11-03);
     the Library of Congress web archive
     (`webarchive.loc.gov/<collection>/<timestamp>[suffix]/<URL>`); and the UK Government Web
     Archive (`webarchive.nationalarchives.gov.uk/ukgwa/<14 digits>[suffix]/<URL>`; ADR-0039
     section 3, M11-03).
     Four proxies that serve a site's page under their own host read the same way: the AMP
     cache (`<encoded host>.cdn.ampproject.org/c/[s/]<host>/<path>`, also `/v/`, `/i/`, `/r/`),
     Google's AMP viewer (`google.com/amp/[s/]<host>/<path>`, `/amp/` and `/s/` in any letter
     case), Jina Reader (`r.jina.ai/<URL>`, with or without the scheme of `<URL>`; ADR-0039
     section 3, M11-03) and the Google Translate proxy
     (`<encoded host>.translate.goog/<path>`, its one label decoded, `-` to `.` and `--` to `-`,
     after a prefix `1-` is removed when the parameter `_x_tr_enc` holds the flag `1`,
     read as `https://<host>/<path>`) (Arquivo.pt's captures, the Library of Congress, the AMP
     cache and Google's two proxies decided by the maintainer on 2026-12-19, M9-05). Any user info, port or trailing dot on the archive's
     host, and a capture of a capture on the same or another listed archive or proxy, read the
     same; a `\` in the archived URL reads as `/`, as in a browser (`https://a.com\@b.org/x` is
     a.com's page; M9-05). A URL of a listed archive that hides the original URL, or matches none of its forms,
     gives **no origin** (`ORIGIN_UNRESOLVED`): every Ghostarchive URL
     (`ghostarchive.org/archive/<id>`), an archive.today short link (`/<id>`) or any other
     archive.today path, any other Archive-It capture path, any other AMP cache path, a
     translate.goog host that decodes to no site, and a translate.goog copy whose host is not the
     whole name (ADR-0038 section 5: the parameter `_x_tr_hp` is present; or the name is an
     internationalised one, by the flag `0` in `_x_tr_enc` or the host prefix `0-` or `1-0-`);
     every Wikiwix cache page (`archive.wikiwix.com/cache/`, whose address form is not
     documented, also without the last `/`; ADR-0039 section 3, M11-03); an address of the UK
     Government Web Archive's captures, of Arquivo.pt's extracted text or of Jina Reader whose
     inner address cannot be read or that names two (`m=` repeated, in any letter case) (M11-03).
     On these three only a plainly written address is read, since the service gets it as text: at
     every level inside, `http`, `https` or no scheme and a dotted host without user info, `\` or
     percent-encoding, and parameters that name the same site once decoded; no `.` or `..` segment
     in any path, the service's own included (the client resolves that one before it asks); and an
     innermost address that is not another page on the host of a listed archive's copies or on
     `google.com` or `www.google.com`, which could be a copy in another spelling; and
     a capture nested more than 8 levels deep, whose archived site is not reached. The agent cites
     the long form or a Wayback capture
     instead. The Wayback Machine's own pages stay `domain:archive.org`, those of Arquivo.pt and
     the Library of Congress `domain:arquivo.pt` and `domain:loc.gov`, those of the UK Government
     Web Archive (`/ukgwa/timeline/<URL>` among them) and Wikiwix
     `domain:nationalarchives.gov.uk` and `domain:wikiwix.com`, and Google's other pages
     `domain:google.com`. Other archives and proxies are not listed: a copy there is that
     site's own origin.
     Copies on
     two sites dated by one archive are two origins (B-130). A fetched picture
     (`pages/images/...`) whose bytes are a candidate's picture with a page origin in any
     recorded fetch output of the run takes that page origin, so one picture counts once
     however it was fetched or cited (ADR-0023 sections 1.3-1.4, B-133, B-138 d);
  4. for a `detector` item citing a file that is not an envelope but lies under one of these
     run directories (compared case-insensitively on the run-relative path), a file the run
     holds about the subject itself, `subject` (ADR-0021 section 2):

     | Path | Group label |
     |---|---|
     | `input/` (subject files), `intake/thumbs/`, `intake/keyframes/`, `match/frames/` (frames `match.py` sampled near a keyframe; ADR-0032 Q10), `search/upload/` | `schema:irr.intake/1` |
     | `forensics/maps/` | `schema:irr.forensics/1` |
     | `aigen/plugin-input/` | `schema:irr.aigen/1` |

     So a map counts in its record's group, not as a second measurement. This is a consistency
     rule, not a cap: a copy of such a file placed elsewhere in the run escapes it and is still
     bounded by the detector cap (ln 5).

  Otherwise (a `read` item quoting a recorded output of an `irr.test/*` schema without either, a
  `detector` item on another file without a derived origin) the agent names the origin. A `read`
  item quoting a recorded output of a production schema that declares neither an origin nor a
  resolver is refused (`READ_NOT_FETCHED`, B-094): every production schema declares one (a
  repository test checks every registered schema and every script's `SCHEMA`; the board's own
  schemas and `irr.doctor/1`, which is never written into a run, are not evidence).
- `board.py origins merge --into A --from B --file F --pointer P --why ...` declares that B
  copies A. It must cite one object of a recorded output of this run whose registered **merge
  links** include the pair `{A, B}` (`register_merge_links`, ADR-0015 section 5): an
  `irr.fetch/1` item whose requested URL is on one origin and whose final URL on the other (one
  site serves the other's page), or two `NEAR_DUP` candidates of one `irr.match/1` record (M3-03)
  of the same keyframe (or the same frame sampled near one, ADR-0030 section 4), two `crop`
  candidates only when their overlap boxes on the subject
  intersect (ADR-0023 section 1.8, B-098). A redirect is not a link when its requested
  registrable domain redirects to more than one other registrable domain across the run's
  recorded `irr.fetch/1` outputs (fetch items that stay on the requested domain do not count):
  a link shortener, an aggregator or an open redirect (ADR-0023 section 1.7, B-091). Nor is
  it a link when the fetch passed through an **open redirect** (ADR-0025 section 5, B-162):
  at some step of the chain (requested URL, redirect hops, final URL) onto another site, the
  URL before the step names the site it steps onto (that URL's origin, or its own host's
  registrable domain, as for a shortener or an archive short link in between): the domain
  occurs as a whole host label sequence (bounded by `.`, `/`, `?`, `#`, `=`, `&`, `;`, `:`,
  `@`, `\` or the part's ends, after percent-decoding repeated until stable, NFKC and
  casefolding) in its path, query or fragment (`a-site.com/out?url=https://b-site.com/ai`,
  also `a-site.com/out?u=https://bit.ly/x` on to `b-site.com`). A step onto a copy on a listed
  archive or proxy (section 5, step 3) is also read with the copy's own host, which a proxy
  that writes the site into its host names in no other way
  (`a-org.translate.goog/out?url=https://b-org.translate.goog/story`; M9-05). A translate.goog
  copy that gives no origin because its host is not the whole name (step 3) is read here, and by
  the hub rule above, as the site its host spells, and a copy without an origin on a service
  that M11-03 added as that service's own site (its origin until then), also for a step that
  starts on that service: for these two checks only. Hops
  already on the site stepped onto are not read for that step, so a consent page of the target that names the
  target is no open redirect, and a domain move (`old.com/story` to `new.com/story`) names no
  site and still links (the dots `．`, `。` and `｡` read as `.`, as IDNA reads them). Stated
  gap: a target carried in a parameter redacted as a secret. Both are
  checked at merge time and by `check`, so a merge that becomes a hub merge after a later fetch
  is `MERGE_UNSUPPORTED` (the remedy is a new run: no command removes a merge).
  `subject` and `agent` are never merged. Anything else is refused at add time (exit 2) and
  reported by `check` (`MERGE_UNSUPPORTED`). Merges are transitive (union-find) and apply to
  **supporting items only**: contradicting items keep their own origins, so a merge can reduce
  support that rests on copies but never weakens a contradiction. Claims mode differs (11.5):
  there merges apply to contradicting items too.
- **Declared origins:** an output schema that measures only the subject declares the origin its
  evidence carries (`register_origin`; ADR-0011: `subject` for `irr.intake/1` and
  `irr.keyframes/1`, registered in `irr_common/gates/`; `irr.keyframes/1` counts in the
  `irr.intake/1` group and declares no families, so only intake records can be cited as
  `computed`, with family `c2pa`, `metadata` or `jpeg`). The M4 schemas, registered by their
  tasks (ADR-0021 section 1): `irr.forensics/1` declares `subject` in its own group, detector
  families `ela`, `noise`, `jpeg-dq`, `copy-move` and no `computed` families; `irr.aigen/1`
  declares `subject`, `computed` family `watermark` and no detector families; `irr.detectors/1`
  declares `subject` in the `irr.aigen/1` group, detector families `ai-detector:*` (any name) and
  no `computed` families. The weather record of M5-01 (ADR-0026 section 5): `irr.weather/1`
  declares `domain:open-meteo.com` (the service that computed the values) in its own group,
  detector family `weather` and no `computed` families, so the items citing weather records
  count once per target and direction, whatever records and copies they cite; `weather` is a bound family since M6-06 (ADR-0028
  Q12): an item naming it on a file that is not such a record is refused (section 4). The sun record of M5-02
  (ADR-0026 section 1): `irr.context/1` declares `subject` (the observation is of the subject's
  pixels) in its own group, the `computed` family `sun` and no detector families, so the items
  citing sun records count once per target and direction. An
  item of **any kind** citing an envelope of such a schema must carry that origin, so a reading
  of the subject's own measurements cannot pose as an independent source (ADR-0011 decision 6).
- **Detector-only schemas** (ADR-0021 section 2): a schema that declares detector families and
  no `computed` families (`irr.forensics/1`, `irr.detectors/1`, `irr.weather/1`) can be cited only by `detector`
  items; `computed`, `read`, `observed` and `inferred` items citing it are refused at add time
  (exit 2) and reported by `check` (`DETECTOR_ONLY`). Otherwise a `read` item quoting a string of
  such a record would join the record's group as non-detector evidence at strength 10, which the
  detector cap does not reduce (invariant I3).
- **Grouping:** items with the same `(target, direction, counted origin, label)` form one
  group, where the counted origin is the canonical origin (after merges) of a supporting item
  and the item's own origin of a contradicting one. Only the group's **maximum** strength
  counts. The label is:
  - `schema:<group>` for an item of any kind citing an envelope whose schema declares an origin
    or registers an origin resolver (the group is that schema, or the schema it declares to
    share a group with; `irr.firstseen/1` and `irr.fetch/1` count in the `irr.match/1` group,
    ADR-0018, and so does `irr.factcheck/1`, so a review cited from the index and through its
    fetched page counts once): everything
    measured on the subject by one schema, or about one source by schemas of one group, counts
    once per target, direction and origin, however and wherever it is cited (ADR-0011
    decision 5, ADR-0015 section 3, B-065); also a `detector` item on a file about the subject
    (derived-origin step 4), with that path's group (`irr.forensics/1` and `irr.detectors/1`
    count in their own and the `irr.aigen/1` group, so the four forensic methods of one record
    are one group, and the watermark checks and detector plugins of one subject another); also
    a `detector` item citing a fetched picture (`pages/images/`), in the `irr.match/1` group,
    with its candidate's match row (ADR-0023 section 1.3, B-133). Not a `read` item citing
    `irr.fetch/1` (a page's ClaimReview, claims mode, 11.4): its label is `read`, that of an item
    quoting the page's `.txt`, so one page quoted both ways counts once
    (decided by the maintainer on 2026-12-21, M9-07);
  - otherwise the family for `computed` and `detector` items and the kind for `read`,
    `observed` and `inferred` items: one origin counts once per method.

  The label depends on the item alone, so adding an item never joins or splits groups.
- **One output, one family:** `computed` items citing the same output (the same bytes, at any
  path) of a schema without a declared origin must all name one family, whatever their
  targets, so one output cannot count once per invented family (B-024). A second family is
  refused at add time (exit 2) and reported by `check` (`FAMILY_SPLIT`). This replaces the
  per-file group key of ADR-0011 decision 5, which would have split one method's outputs of one
  origin into several groups (maintainer decision in the M2-11 review). Withdrawn items are left
  out (ADR-0032 Q12): a withdrawn item counts for nothing (ADR-0031 section 1), so an output
  first cited under a family the rules no longer accept is withdrawn and cited again under the
  right one.

## 6. Scoring

For each target: `score = Σ_groups(supports) ln(strength) − Σ_groups(contradicts) ln(strength)`,
after kind caps, grouping, and the detector aggregate cap.

Threshold `T = ln(10) ≈ 2.303`.

Thresholds are compared exactly: `score >= T` means that the likelihood ratio (the product of
the counted strengths, supporting over contradicting, with the detector cap) is at least 10,
`|score| >= 2T` that it is at least 100 or at most 1/100. A sum of rounded logarithms is used
for display only.

## 7. Gate tags

Gate tags are produced by **predicates** registered per output schema
(`register_gate(schema, predicate)`). A predicate receives the parsed cited envelope (read-only),
the object at `pointer` (the envelope's `result` without a pointer), the evidence's target and
the target claim's value (`GateContext.claim_value`: a time or place value, or none), and
returns a set of tags. It never sees `why`, `family`, `origin`, `strength`, `direction` or
`kind`, nor the target claim's text or kind, nor the board's other claims and items. Only a
traced output (section 4) yields tags, whatever the kind of the item citing it; another file
yields none (an untraced envelope of a schema with predicates gets the warning
`UNTRACED_ENVELOPE`, section 9), and unknown schemas produce none. The predicates still run on an
untraced envelope of a schema with predicates, only to detect a failure: a failure there is a
predicate error (8.3 step 0) and the tags stay empty, so re-running an upstream script cannot
turn unknown tags into none (ADR-0023, B-093). The agent cannot set tags. The three
claims-mode tags `SOURCE_QUOTED`, `FACTCHECK_RATED` and `OFFICE_RECORD` have a tracing rule of their
own (11.5); the first and the last are derived by the board, without a predicate, from the item's
kind and the cited page text, the last also from the item's quote and the target claim's kind and
span.

Only the envelope's result is a measurement: a pointer that is not absent, `/result` or under
`/result/` (for example `""`, the whole envelope, `/params` or `/inputs/0`) yields no tags and no
warning, for every schema (ADR-0013 section 5). A predicate may narrow this further for its
schema (the `irr.intake/1` predicate tags only `/result/files/<i>`, one subject file's whole
record). When a predicate fails on a cited document (it raises, or returns something other than
a set of tags), the item gets no tags from that document at all, so a partial result cannot keep
one tag and lose the tag that conflicts with it; the item has a **predicate error** (warning
`PREDICATE_ERROR`), and the verdict is `UNVERIFIED` until it is fixed (8.3 step 0, ADR-0012).

Next to its predicates, each output schema declares the method families it measures
(`register_families`); a `computed` item must name one, and a schema without declared families
cannot be cited as `computed`. It also declares the detector families it measures
(`register_detector_families`; an entry is a family in canonical spelling, also one
`ai-detector:<name>`, or `ai-detector:*`, which admits every AI detector name): a `detector` item citing an envelope of a production
schema must name one (refused at add time, `FAMILY_UNDECLARED` in `check`), and a production
schema without detector families cannot be cited as `detector`. Test schemas (`irr.test/*`)
without a declaration accept any family, detector family and origin. The forensic schema
`irr.forensics/1` produces no gate tags (ADR-0021 section 3): its methods count only as capped
`detector` evidence for `H:manipulated`.

A tag records what the cited file shows. Whether it counts for a status is decided by section 8:
only tags on **gate items** satisfy a gate (section 8.0).

| Tag | Produced from | Condition | Milestone |
|---|---|---|---|
| `C2PA_CAPTURE` | `irr.intake/1` | a `Trusted` manifest store (bundled trust lists) whose active manifest has a `c2pa.created` action with a capture source type, in which every source type is capture-compatible, the active manifest has no `parentOf` ingredient, and no manifest has failure codes or recorded failures of manifest-less ingredients (ADR-0017); for a claim target the signed values match the claim's value (below). From a record whose `metadata.extractor` is not `exiftool` (the Pillow fallback reads fewer fields and can miss the AI declaration that conflicts with the capture) the tag stays stored and counts in the conflict check, but satisfies no gate (8.0; ADR-0028 Q2, warning `NO_EXIFTOOL`) | M2, M3, M6 |
| `C2PA_AI` | `irr.intake/1` | a `Trusted` store whose `parentOf` provenance chain is complete (every manifest on it without failure codes, ending in a manifest without a `parentOf` ingredient) and whose root has a `c2pa.created` action with an AI-generated source type | M2 |
| `C2PA_AI_EDIT` | `irr.intake/1` | a `Trusted` store with a whole summary whose `parentOf` chain is complete or open and has a manifest recording a generative edit, with no failures on the manifests from the active one down to it (ADR-0017 section 4) | M3 |
| `META_AI` | `irr.intake/1` | the file's own metadata declares AI generation by a rule of `data/ai-metadata.json`, or a `c2pa.created` action with an AI-generated source type in a store that is not `Trusted`, in a manifest of a `Trusted` store that has its own failure codes, or anywhere in a `Trusted` store whose summary is cut or partly refused; generative edits never count | M2, M3 |
| `NEAR_DUP` | `irr.match/1`, `irr.firstseen/1` (pointer `/result/candidates/<i>`) | the candidate's class is `identical`, `near_duplicate`, `resized`, `recompressed` or `crop` (a firstseen candidate carries its match class); never from a row near a limit ("Rows near a limit" below, M4-14). A `near_duplicate` row with `overlay: true` (a difference confined to one region at the border, at most 5 % of the overlap: a logo, a caption bar, a watermark; ADR-0030 section 1) counts like any `NEAR_DUP` class. | M3 |
| `LOCAL_EDIT` | `irr.firstseen/1` (pointer `/result/candidates/<i>`) | the candidate is `edited`, has an `archived_at` and no `page_image_index` and no `named_by` (a picture `fetch.py` took from a page's own list, often a stamped social card, never gives it; ADR-0023 section 3.7, B-139; nor does a picture only a review page's ClaimReview markup names, often the fact-checker's stamped copy, decided by the maintainer on 2026-11-20, B-224), and the candidate is not a row with `overlay: true` (a border overlay is a publisher's mark, not an edit of the scene; ADR-0030 section 1), no candidate of a `NEAR_DUP` class has an `archived_at` at the same time or earlier (copies archived in the same second have no known order; ADR-0023 section 3.4, B-138 c), and no candidate of a `NEAR_DUP` class is `unavailable` (an edited variant archived before any unedited copy says the subject is the later one; a failed lookup is not "no capture", ADR-0018; `irr.match/1` reports the difference without a tag); it satisfies a gate only from a timeline that covers the run (8.0); never from a row near a limit ("Rows near a limit" below, M4-14) | M3, M4 |
| `EARLIER_COPY` | `irr.firstseen/1` (pointer `/result/candidates/<i>`) | the candidate is of a `NEAR_DUP` class and its `archived_at` is before the target time claim's `start` minus 24 hours; only for a target that is a time claim with a value (B-043): another claim kind, a claim without a value or a hypothesis gets no tag; a candidate matching one frame of a video counts (a keyframe, or a frame `match.py` sampled near one; ADR-0030 section 4) (that footage existed earlier, ADR-0023 section 3.9), and so does a `mirrored` one (section 3.10); it counts from any timeline, also one that does not cover the run (a subset can hide an earlier copy, never invent one); a cited timeline that shows such a copy withholds `AUTHENTIC` even when no item cites it against the claim (8.3 step 5, B-100); never from a row near a limit ("Rows near a limit" below, M4-14) | M3, M4 |
| `ORIGIN_TRACED` | `irr.firstseen/1` (pointer `/result/earliest`) | the earliest copy (the earliest archived candidate that shows the whole subject: `identical`, `recompressed`, `resized`, or `crop` with `covers_subject`; ADR-0016 section 2; none when copies that differ in page URL, image URL or statements tie for it, ADR-0018) exists and names a creator or credit, read by fixed rules from its page (meta `author`, JSON-LD `author`/`creator`/`copyrightHolder`, a credit line matched by `data/attribution-rules.json` in the page's content text, read without page chrome such as navigation, headers and footers: `PageFacts.content_text`, M6-16, ADR-0032 W1) or from the candidate image's own IPTC/XMP creator or credit fields; the earliest copy has a fetched page with `page_origin_basis` `engine` or `listed` (never from a page-less copy, one whose page may not stand for the picture, or one that only shares the page's registrable domain, `same_domain`, whatever the picture's own metadata credits; `firstseen.py` reads the page's credits only with `engine` or `listed`; ADR-0023 sections 2.1 and 2.3, B-096, B-112; ADR-0025 section 6, B-163); no `ORIGIN_AI` rule matched on it; the earliest copy is not `mirrored` (B-137); the record's subject is not a video (no candidate carries a `keyframe`, nor a `sampled_from`, a frame sampled near one, ADR-0030 section 4: a still's credit names who published the still, not the video, B-127); no `edited` candidate and no row with `overlay: true` has an `archived_at` no later than the earliest copy's, whatever other candidates show (B-138 b); and no `edited` candidate, row with `overlay: true` or whole-subject candidate is `unavailable` (its date could withhold the tag or name another earliest copy, B-138 a; ADR-0023 sections 3.2, 3.3, 3.9, 3.10; an overlay row withholds the tag as it did while classed `edited`, ADR-0030 section 11). For ties, page and image URLs are compared with the scheme lower-cased, `http` read as `https` and default ports dropped (B-107). It satisfies a gate only from a timeline that covers the run (8.0); never from a row near a limit ("Rows near a limit" below, M4-14) | M3, M4 |
| `ORIGIN_AI` | `irr.firstseen/1` (pointer `/result/earliest`) | the earliest copy's visible page text or image metadata matches a rule of `data/ai-statements.json` (explicit statements such as "AI-generated", "created with Midjourney", a platform's AI label); the record stores the matched rule and an excerpt of at most 300 characters (untrusted), so no linked `read` item is needed (B-015); decides `AI_GENERATED` only with an outside corroboration (8.1 step 2); kept for a video subject (B-127); never while a whole-subject candidate of the record (one that may be the earliest copy: `identical`, `recompressed`, `resized`, `crop` with `covers_subject`, or a flagged `different` row) is `unavailable`: its date is unknown, so it may be the earliest copy, as for `ORIGIN_TRACED` (B-138 a; ADR-0030 section 10); it satisfies a gate only from a timeline that covers the run (8.0); never from a row near a limit ("Rows near a limit" below, M4-14) | M3, M4 |
| `NEAR_LIMIT_HOLD` | `irr.firstseen/1` (pointer `/result/candidates/<i>` or `/result/earliest`) | the record has a flagged row (`near_threshold`) and the item is where a withheld conflict tag would be: an `edited` candidate without `LOCAL_EDIT`, or the earliest copy without `ORIGIN_AI` of a record whose candidates carry an AI statement (deliberately broad: "Rows near a limit" below, B-106); also, at `/result/earliest`, a record whose earliest copy is left undecided by a tie between differing copies one of which carries an AI statement (ADR-0025 amendment A3, B-192), or a record with a whole-subject candidate that carries an AI statement and whose archive lookup failed (`archive_status: unavailable`; amendment A5, B-195), or a record whose earliest copy carries an AI statement while a whole-subject candidate's archive lookup failed (the `ORIGIN_AI` withheld by ADR-0030 section 10), with or without a flagged row; also, at `/result/candidates/<i>`, an `edited` candidate (not a page picture) without `LOCAL_EDIT` whose order is unknown: its own archive lookup failed, or no copy is dated before it while a copy was archived in the same second or a copy's lookup failed (ADR-0028 Q6, B-196: an archive outage never turns `CONFLICT` into `AUTHENTIC`; an edited row archived after a dated copy, or whose lookup found no capture, holds nothing); it decides no verdict and satisfies no gate; the conflict check (8.1 step 1) reads it on the side of the AI and edit tags, and 8.1 step 2 does not let the origin of an item carrying it corroborate an AI declaration, nor (cited or not, ADR-0032 Q3) the origins of the row it stands for and of that row's page | M4, M5 |
| `TRACED_HOLD` | `irr.firstseen/1` (pointer `/result/candidates/<i>` or `/result/earliest`) | a failed archive lookup (`archive_status: unavailable`) withholds, or may withhold, `ORIGIN_TRACED` (ADR-0030 section 13, B-250): at `/result/earliest`, the earliest copy meets every condition of `ORIGIN_TRACED` above except the failed-lookup one (an `edited` candidate, a row with `overlay: true` or a whole-subject candidate is `unavailable`, B-138 a); and, at `/result/earliest` and at the candidate's own `/result/candidates/<i>`, a whole-subject candidate (`identical`, `recompressed`, `resized`, `crop` with `covers_subject`) is `unavailable` and would meet the conditions of `ORIGIN_TRACED` as the earliest copy apart from those its date decides: it names a creator or credit, has a fetched page with `page_origin_basis` `engine` or `listed`, carries no AI statement, is not `mirrored` and not a row near a limit, and the record's subject is not a video (its date is unknown, so it may be the first publication; a lone such copy leaves no earliest copy, so its row can be cited, and a refused citation of `/result/earliest` names such rows in its hint, ADR-0030 section 13, B-252); it decides no verdict, satisfies no gate and adds no origin; the conflict check (8.1 step 1) reads it on cited items, on the capture side, with the pairs `ORIGIN_TRACED` forms and against `NEAR_LIMIT_HOLD` (an outage never removes the capture side of a conflict; an uncited record's `TRACED_HOLD` is not read, as an uncited `ORIGIN_TRACED` is not) | M6 |
| `WATERMARK_AI` | `irr.aigen/1` (pointer `/result/pictures/<i>/watermarks/<j>`) | the picture's decoded open generator watermark matches a payload of `data/ai-watermarks.json` within the rule's maximum bit errors, measured with the installed table (`tools.watermark_rules_sha256`; another table gives no tags); it counts exactly like `META_AI`, an unsigned declaration in the file: it decides `AI_GENERATED` only with an outside corroboration (8.1 step 2) and forms conflict pairs with `C2PA_CAPTURE` and `ORIGIN_TRACED` (8.1 step 1); an absent watermark is not evidence of a real photo (ADR-0021 section 6), so items of family `watermark` only support `H:ai_generated` (`DETECTOR_TARGET`, section 4) | M4 |
| `CONTEXT_CONTRA` | `irr.context/1` (pointer `/result/rules/<k>`) | the sun record (`check: sun`) validates; the target is the record's time claim (`claims.time`) or place claim (`claims.place`) and the claim's current value equals the record's `claim_values` entry for that role (another target, or another value, gives none; the other claim's value is the record's); and, recomputed with `irr_common/sun.py` from `claim_values` (the stored `elevation`, `extreme_deg` and `mismatch` are never read), the rule at `<k>` rules its observation out: `direct-sunlight` when the highest geometric elevation over every minute of the interval and every point of the circle is at or below -2 degrees, `night-sky` when the lowest is at or above +10 degrees (ADR-0026 sections 2 and 4); an interval longer than 7 days gives none; a record that does not validate at such a pointer is a predicate error. Weather never gives it (section 4) | M5 |
| `FACTCHECK_MATCH` | `irr.match/1` (pointer `/result/candidates/<i>`) | the row gives `NEAR_DUP` (a `NEAR_DUP` class, not near a limit) and carries its page's reviews (`page_claim_reviews`, which `match.py` writes only for a picture from a fetched page with basis `listed` or `engine`, never `same_domain`, ADR-0025 section 6), all of them (`page_claim_reviews_complete`: false when the page holds more than 5 reviews, a malformed JSON-LD block or a review that could not be read) and no rating cut at 300 characters (an excluding word could be lost); the record's `tools.factcheckers_sha256` and `tools.factcheck_ratings_sha256` are the installed tables' hashes; no review of the page falls in an excluding rating class (`altered`, `ai_generated`, `satire`, `mixed`, `true`, `ambiguous` of `data/factcheck-ratings.json`: a page that also rates the picture otherwise is no clear verdict), where a review rated `false_context` whose `claimReviewed` says that the picture is fake, AI-made, edited or staged (a pattern of the table's classes `ai_generated` or `altered` or of its list `fakery_claims`, in any language of the table, in the 500 characters the row keeps, also with HTML character references decoded, and in the texts of a claim given as a list or an object: the first 20 entries, the keys `@value`, `name` and `text`, three levels deep) counts as `ambiguous`, since "false" then says that the picture is genuine (ADR-0038 section 3; stated costs: a claim of fakery in words outside the lists, one the page does not state in its markup, or a word cut off after the 500 characters is still read as false context, and a caption that holds a listed word, also in its ordinary sense or in another language, "the photo shows fake ballots", "a protest was staged", gives no tag though the photo is old); and one review R of the page qualifies: the row's requested or final image URL, compared after `tie_url`, is a picture R names (`image`, `itemReviewed.appearance`) or, when R names none, a lead picture of the page (`og:image`, `twitter:image`) or any other picture the page shows (a page picture with basis `listed` or `engine`), the latter only when the page carries exactly one review or all its reviews fall in one rating class (ADR-0030 section 2) and R's own `url` names the page: it is the page's final URL, both compared after `tie_url` with the fragment dropped and repeated and trailing slashes in the path merged (ADR-0030 section 11), or the two name one article by its slug (ADR-0031 section 2): both hosts fall under the same table entry of `data/factcheckers.json`, the queries are equal as written, and the last non-empty path segment of both, after `tie_url` with the fragment dropped, is the same string as written and an article slug: percent-decoded (UTF-8; a segment that does not decode, or decodes to a slash, a backslash, whitespace, or a control, format, separator, surrogate, private-use or unassigned character, is none), at least 12 characters long, and, lower-cased, also with a `;` path parameter cut off and listed page extensions such as `.html` removed one after another, neither a generic segment of `data/factcheck-generic-slugs.json` (`index.html`, `amp`, ...) nor a listed numbered prefix followed by ASCII digits only or by nothing (`comment-page-2`); a URL whose authority is not a plain lower-case host name (a port, userinfo, a trailing dot) never names one by its slug, and the slug path applies only to a record whose `tools.factcheck_slugs_sha256` is the installed slug table's hash (a record without it, or with another one, keeps the exact comparison); two articles of one fact-checker with one slug under different paths count as one page (stated cost); a review of another article of the same fact-checker lends its rating to no picture but the ones it names or the page's lead pictures; R's rating (`alternateName`, else `name`) is in the class `false_context`; the page's final URL is a listed fact-checker's (`data/factcheckers.json`, `publisher_for`) and R's own `url` is on the same table entry (a review without `url`, an archived copy of a review page, an unlisted site give none) (ADR-0026 section 6). A picture that only the page's ClaimReview markup names (a review page that does not show it, B-198: `fetch.py` fetches it as a page picture with basis `listed`, `named_by: claim_review` and `claim_review_index` the naming review; ADR-0028 Q13, ADR-0026 section 6 as amended) meets every condition above, and R is that review only: a picture one review names never takes another review's rating on the same page. It counts only against a time, place or event claim (8.2); `irr.factcheck/1` is discovery only and gives no tag | M5 |
| `FACTCHECK_AI` | `irr.match/1` (pointer `/result/candidates/<i>`) | every condition of `FACTCHECK_MATCH` (as amended by ADR-0030 section 2 and by ADR-0031 section 2, the same article slug), except that R's rating is in the class `ai_generated` and the excluding classes are `false_context`, `altered`, `satire`, `mixed`, `true` and `ambiguous`; it supports `H:ai_generated` only; a rating that would be `ai_generated` and also holds a word of the table's `denials` ("wrongly", "mislabelled", "unfounded", ...) is `ambiguous` (a denial of the AI origin; ADR-0030 section 11) | M6 |
| `FACTCHECK_EDIT` | `irr.match/1` (pointer `/result/candidates/<i>`) | every condition of `FACTCHECK_MATCH` (as amended by ADR-0030 section 2 and by ADR-0031 section 2, the same article slug), except that R's rating is in the class `altered` and the excluding classes are `false_context`, `ai_generated`, `satire`, `mixed`, `true` and `ambiguous`; it supports `H:manipulated` only; a rating that would be `altered` and also holds a word of the table's `denials` ("wrongly", "mislabelled", "unfounded", ...) is `ambiguous` (a denial of the edit; ADR-0030 section 11) | M6 |
| `SOURCE_QUOTED` | a fetched page's visible text (`.txt`) | claims mode only (section 11): a claims-mode `read` item quoting a fetched page's visible text; the board derives it, no predicate does (ADR-0036 section 5; tracing in 11.5). It says that the page holds the words, not that they are true or that they bear on the claim | M9-07 |
| `FACTCHECK_RATED` | `irr.fetch/1` (pointer `/result/items/<i>/claim_reviews/<j>`) | claims mode only (section 11): the item is a page whose final URL is a listed fact-checker's (`data/factcheckers.json`, `publisher_for`: registrable domain, or exact host on a shared host), not an archived or proxied copy; the review states what it reviewed (`claimReviewed`); and its rating (`alternateName`, else `name`), not cut at 300 characters (an excluding word could be lost), classes in `data/factcheck-ratings.json` as `false_context`, `altered` or `ai_generated` (read as **false** for a text claim) and holds no word of the table's `denials` ("Claims that this is false are baseless" gives none), or is as a whole one of the closed list of true ratings (`factcheck_rules.TRUE_RATINGS`: "true", "mostly true", "correct", ...), since the words of the table's `true` class also occur in "Not true" and "The correct figure is 85". Any other rating gives none, nor does a review whose `alternateName` and `name` do not agree, nor any review of a page with a rating `fetch.py` could not read. Stated limit: a sentence that denies a false rating without a word of `denials` ("Nothing false here") still reads as false (decided by the maintainer on 2026-12-21). The tag's note names the publisher, the claim reviewed, the rating, its class and the page. It counts against a claim for a false class and for it for `true` (11.5; ADR-0036 section 5) | M9-07 |
| `OFFICE_RECORD` | a fetched page's visible text (`.txt`) | claims mode only (section 11): a `read` item that carries `SOURCE_QUOTED`, whose page (the fetch item's recorded final URL) is a listed statistics office's own (`data/statistics-offices.json`, `offices.office_for`) and no archived or proxied copy, whose target is a `number` claim, and whose quote holds every figure of the claim's span (`offices.holds_figures`; the comparison in 11.5); the board derives it, no predicate does (ADR-0039 section 1). It says that the office's page shows these numbers, not that they are right, nor that they mean what the claim means | M11-01, M11-07 |

**Rows near a limit** (ADR-0023 section 4.3 as amended on 2026-11-12, B-106). An `irr.match/1`
or `irr.firstseen/1` candidate, or a firstseen earliest copy, with `near_threshold: true` gives
none of `NEAR_DUP`, `EARLIER_COPY`, `LOCAL_EDIT`, `ORIGIN_TRACED`, `ORIGIN_AI`,
`FACTCHECK_MATCH`, `FACTCHECK_AI` and `FACTCHECK_EDIT`: its class was
decided within 1.5 dB of a PSNR limit or 0.2 points of the region minimum, or by the
tone-mapped fallback, or it is an `edited` row that is not an overlay row (its difference does
not touch the border; ADR-0030 section 1) whose differing blocks cover at most 1.5 % of the
overlap while the PSNR outside them meets its copy class's limit (a residual of the alignment
can cross the `edited` limit on another build; ADR-0030 section 5), where another OpenCV build can decide it otherwise (M4-06). It still
withholds every tag the conditions above let other candidates withhold (an earlier
`NEAR_DUP`-class copy withholds `LOCAL_EDIT`, an `edited` candidate or an overlay row withholds
`ORIGIN_TRACED`),
and merge links are unchanged. A record written before the field existed reads as not flagged.
A flagged `different` row (another build can class it as a copy) is dated by `firstseen.py` and
counts as a copy wherever copies withhold: it can be the earliest copy, it withholds
`LOCAL_EDIT` as an earlier or unavailable copy, and a cited timeline that shows it before a
time claim withholds `AUTHENTIC` (8.3 step 5). It never gives a tag (maintainer, 2026-11-13).
A flagged `edited` row (the small-residual flag of ADR-0030 section 5, or any other limit: the
record does not say which) counts as a copy wherever a copy withholds a tag in the same way,
since another build can class it as the copy class its rest meets (ADR-0032 Q8): it withholds
another row's `LOCAL_EDIT` as an earlier or unavailable copy, and a cited timeline that dates it
before a time claim withholds `AUTHENTIC`, in addition to what it withholds as an `edited` row
(`ORIGIN_TRACED`, B-138 b). It never counts as a copy that gives a tag (`EARLIER_COPY`, an
earliest copy's `ORIGIN_AI` or `ORIGIN_TRACED`; it is not taken as a possible earliest copy),
and its own `LOCAL_EDIT` stays withheld (M6-19).

**Frames between keyframes** (ADR-0030 section 4; ADR-0032 Q9). For a video subject,
`match.py` compares a candidate with the frames sampled near the keyframe nearest to it (within
the M6-19 limits: every 0.25 s within 2 s, at most 17) when its best keyframe outcome is
`different`, `edited` or hash-only (`near_duplicate` with no pixel comparison), and the row
keeps the better class in `match.py`'s class order, with the frame that gave it
(`sampled_from`, `frame_time_s`, `sampled_frame`); a hash-only row is replaced only by a copy
class (`identical`, `recompressed`, `resized`, `crop`), never by `edited`. Motion between
keyframes is not an edit: a motion-only `edited` keyframe row takes the copy's real class and
then counts as any copy (the one easing of ADR-0032, stated in its "Consequences"); a real
local edit differs from every sampled frame and stays `edited`.
A flagged row never lifts a conflict or eases a verdict: in a record with a flagged row, an
`edited` candidate without `LOCAL_EDIT`, and the earliest copy without `ORIGIN_AI` when a
candidate carries an AI statement, show `NEAR_LIMIT_HOLD`; 8.1 step 1 reads it as the withheld
tag, and 8.1 step 2 excludes its origin from corroborating an AI declaration (maintainer,
2026-11-13).

**Intake tags** (ADR-0013 sections 1-5, ADR-0017, ADR-0022, `irr_common/gates/intake.py`). The
source-type sets are those of `data/c2pa/source-types.json`: AI-generated
`trainedAlgorithmicMedia`; AI-involved that plus `compositeWithTrainedAlgorithmicMedia` and
`compositeSynthetic`; capture `digitalCapture` and `computationalCapture`; capture-compatible
the same two (the retired `minorHumanEdits` is not, ADR-0022). The informational set
`known_other` (`composite`, `compositeCapture`, `humanEdits`, `minorHumanEdits`) names terms
that block `C2PA_CAPTURE` and give no AI tag; `intake.md` shows each with its IPTC meaning, and
no gate reads the set. Source types are compared in one spelling (`http://cv.iptc.org/newscodes/
digitalsourcetype/<term>`; intake normalises `https`, a trailing slash and a bare term); any
type outside the capture-compatible set, known or not, blocks `C2PA_CAPTURE`. The provenance
chain runs from the active manifest through `parentOf` ingredients, at most 16 manifests;
`componentOf` and `inputTo` ingredients are not on it. A generative edit is an action with an
AI-involved type that is not AI-generated (`compositeWithTrainedAlgorithmicMedia`,
`compositeSynthetic`), or an action other than `c2pa.created` with an AI-generated type; on the
chain it gives `C2PA_AI_EDIT`, and
anywhere in the store it blocks `C2PA_CAPTURE`. A signed EXIF `DateTimeOriginal` whose own zone
disagrees with `OffsetTimeOriginal` is not a signed capture time. An action template sets the
type of the actions it names (or of every action, `*`) that carry none of their own; a template
whose `action` is not a string is refused: intake counts it in `dropped` and it sets no default,
while its type still enters the store's source types (ADR-0022 section 3). Templates of one
actions assertion that give one name (or `*`) different types conflict: that name gets no
default (not the `*` one either) and the conflict counts in `dropped`, whatever their order (B-158). A structure that may
hold actions but cannot be read is refused the same way (counted in `dropped`, never read as
empty): an `assertions` value that is not an array, an assertion that is not an object or has no
string label, actions data that is not an object, and an `actions` or `templates` value that is
present but not an array.

- The predicate tags only a whole subject-file record, cited at `/result/files/<i>`, and
  computes the four tags from it together; any other pointer yields none. A record that does
  not validate is a predicate error (section 8.3 step 0).
- No tags from a record whose file is not a subject input of the envelope (path and sha256
  among its `inputs`, under `input/`) or is not a subject file of the board (`board.subject.files`;
  ADR-0030 section 14.1: an envelope written by hand may list another file; the uncited reading of
  8.1 step 1, whose tags only lower a verdict, reads the envelope's inputs, ADR-0030 section 14.4
  (b)), or that was measured
  with other trust anchors, AI rules
  or source-type table than the installed ones (`tools.trust_list_sha256`,
  `tools.ai_rules_sha256`, `tools.source_types_sha256`; a record without the last, made before
  M4-08, gives none either; a skill update under a run is then `GATES_CHANGED`, section 9).
- No C2PA tag from a summary intake cut or partly refused (`truncated`, `dropped`), or whose
  chain cannot be walked (more than 16 manifests, a fork or a cycle); its AI-generated
  `c2pa.created` action, if one is visible, is `META_AI`.
- **Claim-value match** of `C2PA_CAPTURE` for a claim target: for a time claim, every signed
  capture time of the active manifest that carries a valid RFC 3339 zone (each `c2pa.created`
  action's `when`, and the EXIF assertion's `DateTimeOriginal` with `OffsetTimeOriginal`) lies
  in `[start, end]`, compared exactly (fractions to the nanosecond), and there is at least one;
  a time without a zone, with an offset outside RFC 3339 or that does not parse is left out; when the active manifest signs no
  capture time, its signature time (`signature_time`, the time the signer put on the claim signature) stands in for
  it, as an upper bound of the capture: the claim's `[start, end]` must contain it. This holds only for the active
  manifest of a capture as `C2PA_CAPTURE` defines it (a `c2pa.created` action with a capture source type and no
  `parentOf` ingredient); a manifest with ingredients or edits gets no time match from its signature time (ADR-0030
  section 6); for a place claim with coordinates, the signed GPS
  position lies within `radius_m` of the point (haversine on a sphere of radius 6 371 008.8 m).
  Other claims (no value, a name-only place, `event`, `source`, `other`) get no
  `C2PA_CAPTURE`; hypothesis targets get it without comparison.

Test-only schemas (`irr.test/1`) may register arbitrary tags for unit tests of the board.

**What a contradiction rests on** (M5-04). `check` builds, from the cited file, a note for each
`CONTEXT_CONTRA`, `FACTCHECK_MATCH`, `FACTCHECK_AI` and `FACTCHECK_EDIT` an item carries
(`register_gate_note`), and the verdict shows the note of each such tag that decides a claim
status (`FACTCHECK_AI` and `FACTCHECK_EDIT`: that decides `AI_GENERATED` or `MANIPULATED`):
`CONTEXT_CONTRA (E<n>): the sun
was between <min> and <max> degrees over the claimed time and place; the crop <path, at most 120
characters> shows <observation>`; `FACTCHECK_MATCH (E<n>): <publisher> rates "<claim reviewed,
at most 200 characters>" as "<rating, at most 120 characters>" on a page whose own picture is
this one (<page URL>)`; `FACTCHECK_AI (E<n>): <publisher> rates "<claim reviewed>" as
"<rating>" on a page that shows this picture (<URL>)`, the same for `FACTCHECK_EDIT` (ADR-0030
section 3). External and agent-chosen text in a note is cleaned of invisible
characters, put on one line and cut; when several reviews qualify, the first in page order is
shown. A note is display: it gives, removes and weighs nothing.

## 8. Statuses

### 8.0 Gate items

A **gate item** for a target and a direction is an evidence item of kind `computed` or `read`
with that target and that direction and a strength of at least 1.5. A gate below is satisfied only by a
tag carried by a gate item for the status's target in the stated direction ("supporting" or
"contradicting"). Tags on `observed`, `inferred` or `detector` items, on items of strength below 1.5, or
on items for another target or direction, never satisfy a gate; the verdict output lists them
with a note. This keeps the kind caps of section 4 binding: weak evidence cannot borrow the
authority of a measured file (ADR-0007). An item of strength below 1.5 is neither a
gate, nor an independent origin, nor corroboration (ADR-0030 section 7; strength 1 adds no weight, ln 1 = 0).

A `C2PA_CAPTURE` from an intake record read without exiftool (`metadata.extractor` not
`exiftool`) satisfies no gate either (ADR-0028 Q2): `check` warns `NO_EXIFTOOL`, the verdict
lists the tag as `not counted:` and notes `missing: AUTHENTIC needs a C2PA_CAPTURE read with
exiftool`; the tag still counts in the conflict check. Cost, stated: no `AUTHENTIC` through
C2PA without exiftool (`doctor.py` reports it as required).

Exception: the conflict check (8.1 step 1) considers the tags of every evidence item, whatever
its kind, target, direction and strength. A conflict only stops a verdict, so it is detected
wherever the tags appear, and the kind the agent chose cannot hide it (ADR-0013 section 6).

**A timeline covers the run (B-099, ADR-0023 section 3.1).** `ORIGIN_TRACED`, `ORIGIN_AI` and
`LOCAL_EDIT` from an `irr.firstseen/1` record satisfy a gate only when an `irr.match/1` record
among its inputs (latest ledger line, same bytes) lists among its own inputs, by path and
sha256, every `irr.fetch/1` output recorded in the run (latest ledger line per path) that
holds at least one fetched image item (`kind: image`, outcome `fetched`, with a body: what
`match.py` compares, also one fetched with `fetch.py --url`), or that cannot be read as
recorded (missing, changed, reached through a link, malformed: what it held is unknown, so it
must be listed with the bytes of its ledger line); an output with page items only (a claim's
news page, say), or an intact one of another run, need not be listed. Otherwise the item keeps its tags for
the conflict check, `check` warns `PARTIAL_TIMELINE` (section 9), and the verdict lists them as
`not counted:` "from <file>, a timeline that does not cover every fetch output of the run".
`fetch.py` never replaces a recorded fetch output (a repeated call writes
`pages/fetch-<sha8>-2.json`, `-3`, ...; an `--out` onto one is refused), so what an earlier call
fetched stays required (ADR-0023 amendment 1). A record made before a later fetch, or from a
`--fetch` subset, stops counting until `match.py`
(which reads every recorded fetch output by default) and `firstseen.py` are re-run and the new
record is cited. `NEAR_DUP` and `EARLIER_COPY` are unaffected: a subset can hide an earlier
copy, never invent one. This is a board rule over the run's ledger, outside the predicates
(which see only the cited file, I9): `check` computes it and `verdict` applies it.

### 8.1 Integrity (evaluated in this order; first match wins)

1. **Conflict:** a conflict pair present on any evidence items, of any kind, target,
   direction and strength (8.0, exception) → `CONFLICT`. The pairs (ADR-0008, ADR-0016
   section 4):

   | Capture side | Against |
   |---|---|
   | `C2PA_CAPTURE` | `C2PA_AI`, `ORIGIN_AI`, `META_AI`, `WATERMARK_AI`, `FACTCHECK_AI`, `LOCAL_EDIT`, `FACTCHECK_EDIT` |
   | `ORIGIN_TRACED` | `C2PA_AI`, `ORIGIN_AI`, `META_AI`, `WATERMARK_AI`, `FACTCHECK_AI` |
   | `TRACED_HOLD` | `C2PA_AI`, `ORIGIN_AI`, `META_AI`, `WATERMARK_AI`, `FACTCHECK_AI` |

   `FACTCHECK_AI` forms the pairs `ORIGIN_AI` forms, and `FACTCHECK_EDIT` the pair `LOCAL_EDIT`
   forms (ADR-0030 section 3). A contradicting item that clamp (2) of section 3 spares counts as
   showing `C2PA_CAPTURE` in the conflict check (ADR-0030 section 12). `TRACED_HOLD` (an
   `ORIGIN_TRACED` that a failed archive lookup withholds) forms the pairs `ORIGIN_TRACED` forms,
   the one against `NEAR_LIMIT_HOLD` (a withheld `ORIGIN_AI`) included: an item may carry both,
   and then the run cannot tell whether the credited or the AI-labelled copy came first
   (ADR-0030 section 13).

   Unsigned AI metadata or an unsigned watermark does not override a signed capture, an attributed earliest copy does
   not override an AI tag, and an archived edited variant does not silently make a signed
   capture `MANIPULATED`: each pair stops the verdict, and the note names every pair shown
   (`conflict: <capture tag> (E<n>) and <tag> (E<m>) are shown by the cited evidence; <why>, so
   no verdict is given`). A pair of `ORIGIN_TRACED` or `TRACED_HOLD` against `NEAR_LIMIT_HOLD`,
   which may stand for a withheld AI tag or a withheld edit, gives the hold's own `<why>` (this
   run cannot rule out an AI-labelled copy or a later edit), not that an AI tag says the media is
   AI-generated (ADR-0030 section 13, B-251). A contradiction that clamp (2) spares and that the
   note names as `C2PA_CAPTURE` is explained at the note's end (`E<n> contradicts C<k> with a
   signed value outside it, which counts as C2PA_CAPTURE`; ADR-0030 section 14.3).

   **Every latest timeline of the run** (ADR-0025 section 7, B-183, decided by the maintainer
   on 2026-11-13): besides the tags of the cited items, the conflict check reads the latest
   ledger line of every recorded `irr.firstseen/1` output of the run, cited or not, and adds
   the conflict-side tags it shows (`ORIGIN_AI` at `/result/earliest`, `LOCAL_EDIT` at each
   `/result/candidates/<i>`, `NEAR_LIMIT_HOLD` at either) as if cited, so an agent cannot hide a
   conflict by citing the record at another pointer or not at all. The tags are evaluated with
   target `H:authentic` and no claim value (the conflict check needs no claim). A record that
   is not a traced output (it does not trace to the subject, or names another run) counts too,
   since its tags can only lower a verdict. Every timeline the run recorded is kept (ADR-0032
   Q7 (b'), decided by the maintainer on 2026-11-30): `RunDir.write_output` refuses to replace a
   recorded `irr.firstseen/1` output (exit 4, SCRIPT-CONTRACT section 9) and `firstseen.py`
   writes a re-run to the first free path (`timeline/firstseen-<sha8>.json`,
   `timeline/firstseen-<sha8>-2.json`, ...), so each timeline stays the latest line of its own
   path and its conflict-side tags always count; a ledger with more than one `irr.firstseen/1`
   line at one path (a run of an older build) is a predicate error (`a superseded timeline at
   <path> can no longer be read: start a new run`). One exception, the **outage lift**: a hold
   that an older latest timeline shows only because a lookup answered `unavailable`
   (`TRACED_HOLD`, or a `NEAR_LIMIT_HOLD` of a failed whole-subject lookup or of an `edited`
   row whose order a failed lookup leaves unknown; not one of a row near a limit, a tie or a
   same-second order) is not read, cited or not, when a later latest timeline (a later ledger
   line) on the same match record (the same sha256 of its `irr.match/1` input) holds an
   answered lookup (`found`, `none` or `digest_mismatch`) for every candidate whose lookup the
   older one failed; every other tag of the older timeline stays, and 8.3 step 5 (B-100) reads
   the answering rows in place of its failed-lookup copies, cited or not, so an answer that
   dates the copy before a time claim still withholds `AUTHENTIC`. A pair found this way gives `CONFLICT`, and the note
   names the file and pointer of the uncited tag (`<tag> in <file> at <pointer> (not cited)
   against <capture tag> (E<n>); <why>`). A latest line whose file is missing, holds other bytes
   than the ledger records, is reached through a link (or another hard link), does not
   validate, or on which a predicate fails is a predicate error (8.3 step 0), as is a path
   whose firstseen output was replaced by an output of another schema and a ledger that cannot
   be read: deleting, editing or overwriting an uncited timeline never removes a conflict.
   Stated cost (ADR-0032 Q7): a timeline re-run to correct an earlier one (a fixed script, a
   capture the archive dropped) no longer lifts the earlier record's conflict; only an answered
   outage does, and the remedy is a new run. Stated gap (B-307, strict xfail
   `test_an_outage_in_the_first_run_lets_a_dropped_capture_lift_origin_ai`): a lifted hold may
   stand for an `ORIGIN_AI` the outage withheld, which the answer would have shown; the lift does
   not re-read the older timeline with the answers in place. Stated gap: a ledger line removed by hand removes
   the record from this check (the ledger stops accidents, not a forger, section 4).
   **Every latest intake and watermark record of the run** (ADR-0028 Q2 (b) and Q3 (b),
   decided by the maintainer on 2026-11-20): the same holds for every recorded `irr.intake/1`
   output, read at every `/result/files/<i>` (`C2PA_AI` and `META_AI` of any subject file;
   `C2PA_AI_EDIT`, which forms no pair and withholds `AUTHENTIC`, 8.3 step 5), and every
   recorded `irr.aigen/1` output, read at every `/result/pictures/<i>/watermarks/<j>`
   (`WATERMARK_AI`): a capture of one subject file conflicts with an AI declaration or a
   watermark of another, and citing only a fallback reading of a file never hides what an
   exiftool reading of it shows. An unreadable latest intake or watermark output is a
   predicate error, as for timelines (`timeline_errors` names its schema). **Every subject file
   is measured** (section 1; M6-09, decided by the maintainer on 2026-11-20): a subject file
   that no latest intake output records is a predicate error too ("no latest irr.intake/1
   output of the run measures this subject file"), also in a run that holds no intake output at
   all, so the verdict is `UNVERIFIED` until `intake.py` has run (no verdict, `AUTHENTIC` through
   `ORIGIN_TRACED` included, rests on a subject whose metadata and C2PA store nobody read). A
   record measures a file only when the intake predicate reads it: the file among the
   envelope's `inputs`, measured with the installed trust list, AI rules and source-type table
   (section 7); a record the predicate ignores shows no tags, so it stands in for nothing (a
   skill update under a run therefore asks for a new `intake.py` run). A record that read the
   file with no metadata extractor (`metadata.extractor: none`) does not measure it (ADR-0032
   Q1): `no metadata extractor read this subject file (extractor none): install exiftool and run
   intake.py again`; a C2PA store the SDK could not parse (`read_error`) alone does not change
   measuring (the report shows it `Invalid`). A reading without exiftool (`pillow` or `none`)
   measures a file only while no latest intake output of the run holds an `exiftool` reading of
   that file (matched by its sha256), whatever tables it was made with (ADR-0032 Q2): `an
   exiftool reading of this subject file exists in the run: run intake.py again with exiftool`;
   and `RunDir.write_output` refuses an intake output that replaces an exiftool reading of a
   subject file with a reading of it without exiftool (exit 4, SCRIPT-CONTRACT section 9), so
   the exiftool record stays a latest output. Measuring only one file
   of a two-file subject, or re-running intake for one file onto the record of both, never hides
   the other; and `RunDir.write_output` refuses an output that replaces a recorded output of its
   own schema while dropping a subject file its inputs listed (SCRIPT-CONTRACT section 9), so a
   narrower `intake.py` or `aigen.py` run cannot supersede the record of another file. These
   tags add no evidence, satisfy no gate and only lower a verdict. Like B-099 and B-100 this is a board rule over the run's ledger, outside the
   predicates (I9): `check` computes it (`uncited_conflict_tags` and `timeline_errors` in
   `check --json`) and `verdict` applies it.
   Cost, stated: a stale or partial timeline still in the run can lower a verdict; the remedy
   is a new run.
2. **`AI_GENERATED`:** `score(H:ai_generated) >= T` and a supporting gate item for
   `H:ai_generated` carries at least one of:
   - `C2PA_AI` or `FACTCHECK_AI`, or
   - `META_AI`, `ORIGIN_AI` or `WATERMARK_AI`, with a second origin that says it is
     AI-generated: the supporting gate items for `H:ai_generated` that say so come from at
     least two distinct canonical origins, at least one of them outside (`domain:`, `account:`
     or `service:`), as `SUPPORTED` needs two origins (8.2; ADR-0029, decided by the maintainer
     on 2026-11-23, replacing ADR-0013 section 7, ADR-0015 section 6, ADR-0016 section 3 and
     ADR-0021 section 6). An item says so when it carries an AI tag (`C2PA_AI`, `META_AI`,
     `ORIGIN_AI`, `WATERMARK_AI` or `FACTCHECK_AI`) or is a `read` item (its quote passed the
     quote check); a `computed` item without one (an `EARLIER_COPY` row, a timeline without an
     AI tag) is no origin (ADR-0032 Q5). Another group of the same origin is not enough: all
     intake and watermark evidence has origin `subject`, so a second reading of the file (a
     `read` item quoting `intake.json`, another family, the watermark of the same picture) is
     one origin, and so are two readings of one site: for this rule an `ORIGIN_AI` counts under
     the canonical origin of the page its statement was read from (the row's `page_url`, the
     page's final URL after redirects), whatever its `page_origin_basis` says, so it and a quote
     of the page are one origin (ADR-0032 Q4; scoring, other gates and `check`'s origin
     comparison keep the row's origin). An item of origin `agent` counts as no origin, and no
     item counts whose origin a `NEAR_LIMIT_HOLD` removes: the canonical origin of an item
     carrying one (of any kind, target or direction), and both origins every hold shown in a
     latest `irr.firstseen/1` output of the run (cited or not) or in a cited record can stand
     for, the held row's own (`row_origin`) and, for a row read from a page, the page's
     (ADR-0032 Q3; at `/result/earliest` without an earliest copy, the rows the hold stands
     for are the whole-subject candidates carrying an AI statement that tie for the earliest
     date or whose lookup failed). Adding a supporting gate item never removes `AI_GENERATED`,
     except an item carrying `NEAR_LIMIT_HOLD`, which removes its origins (a withheld
     `ORIGIN_AI` decides nothing). Stated cost (ADR-0032 Q5): a `read` quote counts as an origin
     whatever it says; the quote check proves the words are on the page, not that they are about
     AI, which is the agent's judgement (ADR-0029). Stated cost: a picture carrying the open watermark payload and a
     page of another site saying it was made with AI are two origins, so `AI_GENERATED` from
     them is as strong as those two sources; a phrase on a page can be negated or quoted, a
     watermark copied, and rules cannot read context.
3. **`MANIPULATED`:** `score(H:manipulated) >= T` and a supporting gate item for
   `H:manipulated` carries `LOCAL_EDIT`, `C2PA_AI_EDIT` or `FACTCHECK_EDIT` (ADR-0017 section 4;
   ADR-0030 section 3).
4. **`AUTHENTIC_CAPTURE`:** `score(H:authentic) >= T`, a supporting gate item for `H:authentic`
   carries `C2PA_CAPTURE` or `ORIGIN_TRACED`, and `score(H:manipulated) < T` and
   `score(H:ai_generated) < T`, each counting its **supporting evidence alone** (its supporting
   groups with the detector cap; ADR-0025 amendment A4, B-193, B-194, decided by the maintainer
   on 2026-11-17): a doubt the evidence raises is not lifted by evidence against it, of any
   kind (`missing: AUTHENTIC needs the evidence supporting <H> below T ..., whatever
   contradicts it`).
5. Otherwise **`UNKNOWN`**.

### 8.2 Claims

- **`CONTRADICTED`:** `score(C) <= −T` and at least one contradicting gate item for `C` carries
  `EARLIER_COPY`, `CONTEXT_CONTRA` or `FACTCHECK_MATCH`; `FACTCHECK_MATCH` counts only for a
  `time`, `place` or `event` claim (a review rates the picture's stated context; the predicate
  does not see a claim's kind, as `C2PA_CAPTURE` counts only for time and place claims for
  `SUPPORTED`; ADR-0026 section 6), so on an item contradicting a `source` or `other` claim it
  is listed as `not counted:`.
- **`SUPPORTED`:** `score(C) >= T` and either the supporting gate items for `C` come from at
  least two distinct canonical origins, or a supporting gate item for `C` carries
  `C2PA_CAPTURE` (for `time` and `place` claims only).
- Otherwise **`UNVERIFIED`**.

### 8.3 Final verdict (precedence order)

0. **Predicate error** on any evidence item (section 7, warning `PREDICATE_ERROR`) →
   `UNVERIFIED` with confidence `none`, whatever the statuses (ADR-0012). The item's tags are
   unknown, and a lost `META_AI`, `ORIGIN_AI`, `WATERMARK_AI`, `FACTCHECK_AI`, `LOCAL_EDIT`,
   `FACTCHECK_EDIT`, `C2PA_AI_EDIT` or `EARLIER_COPY` could let a stronger verdict through
   (ADR-0032 W2). Integrity and claim statuses are still derived from the tags that
   were computed; the statuses that hold and the verdict they would give are secondary
   findings, and the report carries one note per affected item:
   `predicate error: E<n> (<file>): gate tags unknown (<schema>); the verdict is UNVERIFIED
   until the error is fixed`. An item that had a predicate error when it was added
   (`predicate_error_at_add`) keeps it when its cited output later stops tracing
   (`UNTRACED_ENVELOPE`, e.g. after an upstream output was re-run): `check` reports
   `PREDICATE_ERROR` with "predicate error when added; the cited output no longer traces:
   start a new run" instead of "tags known to be none" (ADR-0015 section 7, B-063). A latest
   `irr.firstseen/1` output of the run whose conflict tags are unknown (8.1 step 1, cited or
   not) is a predicate error too: `check` warns `PREDICATE_ERROR` without an evidence ID, naming
   the file, and the note is `predicate error: <file> (a latest irr.firstseen/1 output of the
   run, cited or not): <reason>; ...` (ADR-0025 section 7).
1. Integrity `CONFLICT` → `UNVERIFIED` with a conflict note.
2. Integrity `AI_GENERATED` → `AI_GENERATED`.
3. Integrity `MANIPULATED` → `MANIPULATED`.
4. Any claim `CONTRADICTED` → `OUT_OF_CONTEXT`.
5. Integrity `AUTHENTIC_CAPTURE`, at least one `time`, `place` or `event` claim on the board,
   and every `time`, `place` and `event` claim `SUPPORTED` → `AUTHENTIC`. Without a context
   claim the context was never tested, so the verdict is `UNVERIFIED` and the integrity status
   is reported as a secondary finding (ADR-0008).
   `AUTHENTIC` is also withheld while any `irr.firstseen/1` record cited by an item of the
   board (any kind, target, direction or strength) holds a candidate of a `NEAR_DUP` class with
   an `archived_at` more than 24 hours before the `start` of a time claim of the board with a
   value (the `EARLIER_COPY` margin): the verdict is `UNVERIFIED`, the integrity status a
   secondary finding, and a note names the record, the candidate and the claim (`missing:
   AUTHENTIC needs no cited timeline showing a copy archived more than 24 hours before a time
   claim: the cited timeline <file> shows candidate <id> archived <time>, before C<n>; cite it
   against C<n>`; one per claim, the earliest such copy). It is withheld as well while such a
   record holds a `NEAR_DUP`-class candidate whose archive lookup failed (`archive_status:
   unavailable`) and the board has a time claim with a value: its date could be such a copy
   (`... the lookup of candidate <id> in the cited timeline <file> failed, so it may be a copy
   archived before C<n>; run firstseen.py again and cite the new record`; ADR-0023 amendment 2;
   the re-run writes a new path, and its answer lifts the older record's outage, 8.1 step 1,
   ADR-0032 Q7 (b')); `none` and `digest_mismatch` are answers and hold nothing. `AUTHENTIC` is
   withheld as well while a latest `irr.match/1` output of the run, cited or not, holds a row
   of a class above `different` (a flagged `different` row counts: rows near a limit count as
   copies here) whose candidate no latest `irr.firstseen/1` output of the run covers, one whose
   inputs name that match record and whose rows include the candidate's ID (ADR-0032 Q6):
   `missing: AUTHENTIC needs a recorded timeline of every copy the run matched: <match file>
   candidate <id> has none; run firstseen.py on <match file>`, one per match file, naming its
   first uncovered candidate; a latest match record that cannot be read as recorded (missing,
   changed, not parsing) withholds it too (`... <match file> cannot be read as recorded, so its
   copies are unknown; start a new run`). Nothing dated such a copy, so it may be older than the
   capture;
   `OUT_OF_CONTEXT` and `AI_GENERATED` do not need it and are never withheld by it. An unreadable
   match record's rule was decided by the maintainer on 2026-12-01 (M7-05 review). Stated gap
   (B-308, strict xfail `test_a_narrower_match_rerun_removes_a_matched_copy_from_q6`): Q6 reads
   the latest match record of each path, so a narrower `match.py` re-run onto the default path
   drops a copy from it, and a fetch output never matched is not read. `AUTHENTIC` is withheld as well
   while any subject file shows `C2PA_AI_EDIT`, cited by an item of any kind, target,
   direction or strength, or in a latest intake output of the run that no item cites (8.1 step
   1; ADR-0028 Q3 (b) 3): `missing: AUTHENTIC needs no subject file with a signed AI edit:
   <file> at <pointer> (not cited) shows C2PA_AI_EDIT`; `MANIPULATED` still needs a cited gate
   item (8.1 step 3). A cited `irr.firstseen/1` record that
   does not validate, at any pointer or none, is a predicate error (step 0): its copies are
   unknown, never none. A verdict-time board check (ADR-0023
   section 3.8, B-100): it adds no evidence and only lowers a verdict; cited against the claim,
   the copy gives `OUT_OF_CONTEXT` (step 4).
6. Otherwise `UNVERIFIED`.

The board's verdict is the same in both judgement modes; in an open run the agent's verdict is
stated beside it in the report (ADR-0035), and no rule here reads the setting.

The verdict output always lists every claim status, the integrity status, all target scores,
and which gate tags (with evidence IDs) justified the verdict. Tags that did not count because
their item is not a gate item (8.0) are listed with that reason. Secondary findings (e.g.
AI-generated **and** a contradicted time claim) are reported too.

**Open notes** (ADR-0029, decided by the maintainer on 2026-11-23). Every verdict, whatever it
is, also lists:

- one `open: C<n> (<kind>) is UNVERIFIED: SUPPORTED needs ...; CONTRADICTED needs ...; ...`
  note per `time`, `place` or `event` claim whose status is `UNVERIFIED`: the conditions of
  8.2 it misses in each direction and the items that cite it (grouped by direction, kind and
  origin, with `counted as <origin>` where a merge counts it under another), or "no evidence
  cites it";
- one `open: <hypothesis> reaches the threshold (...) but <verdict> needs ...` note per
  hypothesis whose score is at or beyond T while its status (8.1) does not hold: the condition
  it misses (for `H:ai_generated`, the second origin; for `H:manipulated`, the edit tag).

An `UNVERIFIED` verdict keeps its `missing:` notes (what the closest verdicts lack) as well.
Open notes decide nothing: no verdict, status, score, confidence or gate depends on them.

### 8.4 Confidence

- **high:** the verdict's gate is satisfied by gate items from at least two distinct canonical
  origins (or by a C2PA tag), and the deciding score is at least `2T` in magnitude.
- **medium:** the gate is satisfied and the deciding score is at least `T` in magnitude.
- **none:** for `UNVERIFIED`.

## 9. Check

`board.py check` exits 1 if any **violation** exists, 0 otherwise.

Violations: cited file missing, changed (sha256), or outside the run directory (a path through
a symlink or junction, or a file with a second hard link, counts as outside); pointer no longer
resolves; `read` quote no longer found; a `computed` item citing a file that is not an output
envelope (`COMPUTED_NOT_OUTPUT`), or not a traced output (`OUTPUT_UNTRACED`: an envelope of
another run, its ledger line is gone or names other bytes, its inputs no longer reach the
subject, the ledger cannot be read, or it is one of the board's own outputs), or naming a
family its schema no longer declares (`FAMILY_UNDECLARED`); a detector family on another kind
than `detector`, or a `detector` item naming a detector family its cited schema does not (or no
longer) declare (`FAMILY_UNDECLARED`, sections 4 and 7); an item of another kind citing a
detector-only schema (`DETECTOR_ONLY`, section 5); detector output for another target or
direction than its own, a `detector` item with target `H:authentic`, or one with a claim as
target that cites no schema with an item rule (`DETECTOR_TARGET`, section 4); an item the cited record's item rule
refuses (`CONTEXT_RULE`, section 4: a weather record cited to support, or for another target
than its own time or place claim, or made for another value of that claim; a sun record cited
by another kind or family than `computed` and `sun`, to support, for another target or value,
or at anything but a rule of the record for which the item's computed tags hold
`CONTEXT_CONTRA`: "the sun check shows no mismatch at <pointer> for <claim>"); `computed` items naming two
families for one output (`FAMILY_SPLIT`); a `read` item citing neither a fetched `.txt` nor an
allowed recorded output, or quoting a production schema without a declared origin or resolver
(`READ_NOT_FETCHED`, sections 4 and 5), or quoting the requester's words echoed from the fetch
item's URLs ("the quote is part of the URL that was requested", B-089, ADR-0025 section 3); an
item whose origin is
not the one the
rules derive, declared, resolved, of a fetched file, `subject` for a `detector` item on a file
about the subject, or `agent` (`ORIGIN_MISMATCH`, section 5);
an item citing a schema with an origin resolver at a pointer it does not resolve, or a fetched
file without a registrable domain (`ORIGIN_UNRESOLVED`); an item citing one of the board's own outputs
(`BOARD_OUTPUT_CITED`); a stored cited schema that differs from the cited file's
(`SCHEMA_CHANGED`, a hand edit of `board.json`); evidence target not on the board; origin merge
citing a missing or changed file, or an object that does not link its two origins, or naming
`subject` or `agent`, or a fetch redirect from a redirect hub ("<domain> is a redirect hub: it
redirects to <n> sites (<domains>); its redirects merge nothing", B-091), or an open redirect
("<domain> forwarded to an address its request named (an open redirect); redirects of that
kind merge nothing (ADR-0025 section 5)", B-162) (`MERGE_UNSUPPORTED`;
also a merge from before merges had a pointer);
stored gate tags that differ from the tags recomputed from the
cited file (`GATES_CHANGED`, ADR-0009); an `observed` item citing anything but a picture
(`OBSERVED_NOT_PICTURE`, section 4); an item of any kind citing a file under `report/`
(`BOARD_OUTPUT_CITED`); a `detector` item whose family is not the cited plugin result's or
method's, or that cites a result that is not `ok`, or a map of another method
(`DETECTOR_MISMATCH`, section 4); the family `weather` on an item citing anything but a weather
record (`FAMILY_UNDECLARED`); a `read` item quoting a fetch with a URL too long to record
(`READ_URL_UNRECORDED`, section 4); an item above strength 2 that a clamp of section 3 lowers to 2
by the tags its file shows now and by whether the record signs the claim's value (R-11, R-11b;
ADR-0032 W3): a hand edit of `board.json`, an item added before the clamp
existed, or a contradiction kept before another latest intake reading of its file showed the AI
side (`STRENGTH_UNCLAMPED`, ADR-0030 sections 7 and 14.2); a weather or sun item whose record names another value of
its other claim (`CONTEXT_RULE`, "made for another value of C<n>"); `board.json`'s withdrawals
and the run's ledger-recorded withdraw records (`board/withdraw-E<n>.json`) disagree, in either
direction: a withdrawn item without a latest recorded withdraw record whose content (ID, time,
reason) matches its withdrawal, a recorded withdraw record whose item is not withdrawn, a path
the ledger records more than once, or a record that names another item than its path
(`WITHDRAWAL_UNRECORDED`, ADR-0032 Q11; the hint names the remedy, "withdraw the item again with
board.py evidence withdraw", or a new run; `report.py` makes the same comparison through one
helper, so `check`, `verdict` and `report.py` give one answer). On a withdrawn item only the file violations
and the `GATES_CHANGED` of a lost tag apply (section 3, "Withdrawn items"; ADR-0031 section 1): the remedy for any other violation of an item is to
withdraw it and add a corrected item (after a rule change, the same item again; after `GATES_CHANGED`, citing a
record written again onto a new path), or a new run.

Warnings (reported, exit 0): claims with no evidence; no `time`, `place` or `event` claim on the
board; targets supported only by `observed`, `inferred` or `detector` items; integrity
`CONFLICT`; strengths that were clamped (`STRENGTH_CLAMPED`, with the cap or a clamp of ADR-0030
sections 7 and 12 that lowered them); a predicate error on an item (`PREDICATE_ERROR`, section
7: the verdict is `UNVERIFIED`, 8.3 step 0); an envelope of a schema with predicates that is not
a traced output of this run (`UNTRACED_ENVELOPE`: no tags, known to be none, so the verdict is
not held); an item whose `ORIGIN_TRACED`, `ORIGIN_AI` or `LOCAL_EDIT` comes from a timeline that
does not cover every fetch output of the run (`PARTIAL_TIMELINE`, 8.0: the message names the
outputs its match record did not compare; the tags count for the conflict check only); a latest
`irr.firstseen/1` output of the run whose conflict tags are unknown (`PREDICATE_ERROR` without
an evidence ID, 8.1 step 1; also an intake or watermark output, ADR-0028); an intake record
cited by any item whose `metadata.extractor` is not `exiftool` (`NO_EXIFTOOL`: "no C2PA_CAPTURE
from a reading without exiftool; install exiftool and run intake.py again"; its items are
`no_exiftool` in `check --json`, 8.0); a time claim longer than 31 days or a place claim with
`radius_m` over 50,000 (`WIDE_CLAIM`: "C<n> spans <days> days|a radius of <km> km; a verdict
says little about it"; ADR-0028 Q9, B-048: display thresholds only, the verdict is unchanged).
`check` also collects the dated `NEAR_DUP`-class candidates of every cited `irr.firstseen/1` record
(`timeline_copies` in `check --json`), which `verdict` reads for 8.3 step 5, and the
conflict-side tags of every latest `irr.firstseen/1` output of the run that no item shows
(`uncited_conflict_tags`, with file and pointer; `timeline_errors` for those whose tags are
unknown), which `verdict` reads for 8.1 step 1.

A predicate error is a defect of the skill or of an output, not a violation by the board's
content, so `check` exits 0 and `verdict` writes `report/verdict.json` with `UNVERIFIED` and the
note of 8.3 step 0 (ADR-0012).

**One skill version per run.** No command re-tags existing evidence: predicates and the data
they use (source-type tables, AI-metadata rules, trust lists) belong to the installed skill
version, and a run uses one version (ADR-0013 section 8). An item added while its predicate
worked stores its tags; if the skill is updated under the run, the recomputed tags can differ
(also when a predicate now fails: its tags are then empty), which is `GATES_CHANGED`, and its
message names that cause and the two remedies (ADR-0031 section 1): run the script that wrote the
cited file again onto a new path, withdraw the item and add it again citing the new record; or
start a new run. On a withdrawn item `GATES_CHANGED` remains only when a stored tag is lost
(section 3), and its message names a new run as the remedy. The new item stores the tags the installed version computes; the withdrawn one
keeps its stored tags, which nothing reads (its recomputed tags count in the conflict check). So
the one version holds for each active item, not for the whole board. Without the re-run, the
installed predicates read a record an older script wrote. A record made with other tables than
the installed ones yields no tags (ADR-0013 section 8); a script whose algorithm changed while
its record's fields did not is read as written, which the re-run removes. Only a predicate error present since
the item was added (stored tags empty too) reaches 8.3 step 0.

`check` compares the board with its cited files, not with earlier states of `board.json`:
evidence or merges deleted from `board.json` by hand are not detected. That needs no defence,
since every such board is reachable through the CLI by not adding the item or merge.

In claims mode `check` also reports `INPUT_CHANGED`, `SPAN_NOT_IN_INPUT` and `TARGET_MODE`
(section 11.7).

`board.py verdict` refuses (exit 1) while violations exist. Report generation uses `verdict`.

## 10. Invariants (must be covered by tests)

- **I1** Only `observed`, `inferred` and `detector` evidence can never produce a verdict other
  than `UNVERIFIED`; its tags (`WATERMARK_AI` among them) can still give integrity `CONFLICT`
  through either conflict pair (8.1 step 1).
- **I2** Detector-only evidence never produces `AI_GENERATED` or `MANIPULATED`.
- **I3** Adding items to an existing group (same target, direction, counted origin and label,
  section 5) never increases that target's score beyond the group's maximum: items of one
  family or kind, and items citing outputs of one schema with a declared origin or of schemas
  of one resolver group (with one derived origin), count once whatever their kinds, families,
  pointers or files. An added item no stronger than the group's
  strongest item of its own class (detector output, or other evidence) changes no score; a
  non-detector item that reaches a maximum set by detector output is new non-detector evidence
  for that part, which the detector cap (section 4) no longer reduces (maintainer decision,
  M3-11).
- **I4** The verdict, statuses and scores are independent of the order in which evidence and
  merges were added.
- **I5** Modifying or deleting any cited file makes `check` fail and `verdict` refuse.
- **I6** A `read` item whose quote is absent from the cited file is rejected at add time.
- **I7** `OUT_OF_CONTEXT` is only produced when a contradicting gate item (section 8.0) for the
  contradicted claim carries `EARLIER_COPY`, `CONTEXT_CONTRA` or `FACTCHECK_MATCH`.
- **I8** Strengths above a kind's cap are clamped; non-finite or < 1.0 strengths are rejected.
- **I9** Gate tags depend only on the cited file content, the pointer, and the target and its
  value (`CONTEXT_CONTRA` depends on which of the record's claims the target is), and, for the
  intake tags, on the board's subject files, fixed at `init` (ADR-0030 section 14.1), never on
  `why`, `family`, `origin`, `strength`, `direction` or `kind` (two exceptions: `SOURCE_QUOTED` is
  given to `read` items of a claims-mode board only, and `OFFICE_RECORD` to such items by the
  item's quote, the target claim's kind and span, the checked text and the addresses of the page's
  fetch too, 11.5). Whether a tag counts for a status is decided by section 8.
- **I10** `AUTHENTIC` is never produced while any `time`, `place` or `event` claim is not
  `SUPPORTED`, nor on a board without such a claim.
- **I11** Tags carried by `observed`, `inferred` or `detector` items, by items of strength below 1.5 (ADR-0030 section 7), or
  by items for another target or direction, never satisfy a gate (section 8.0); they count only
  for the conflict check, which reads every item for both pairs (`C2PA_CAPTURE` and
  `ORIGIN_TRACED` against the AI tags `C2PA_AI`, `ORIGIN_AI`, `META_AI`, `WATERMARK_AI` and
  `FACTCHECK_AI`, `C2PA_CAPTURE` against `LOCAL_EDIT` and `FACTCHECK_EDIT`; 8.0, exception).
- **I12** A board with a predicate error on any item yields `UNVERIFIED` (8.3 step 0).
- **I13** A `read` item that is accepted (and passes `check`) cites a fetched `.txt` or a
  recorded output of this run whose schema is neither the board's own nor `irr.revsearch/1`,
  `irr.fetch/1`, `irr.match/1`, `irr.firstseen/1`, `irr.forensics/1`, `irr.aigen/1`,
  `irr.detectors/1`, `irr.context/1`, `irr.factcheck/1` or `irr.search/1`, and is not a production schema without a declared origin or resolver
  (section 4, B-094); in claims mode it may also cite a ClaimReview pointer of `irr.fetch/1` (11.4).
- **I14** An `observed` or `inferred` item carries `agent`, whatever it cites (B-088). Any other
  item citing a fetched file, or an object of a schema with an origin resolver, and a
  `detector` item citing a file about the subject (`input/`, `intake/thumbs/`,
  `intake/keyframes/`, `match/frames/`, `search/upload/`, `forensics/maps/`, `aigen/plugin-input/`), carries the
  derived origin (section 5): a web-archive capture's is the archived site's, and one that
  hides the original URL has none (B-090, B-161), a fetched
  picture's or a fetch image item's is its candidate's page origin wherever its bytes were
  listed (B-133, B-138 d), and a match or firstseen row's is its page's only with a page origin
  basis, else its picture's host (B-096, B-112); a typed origin that differs is refused.
- **I14a** (M4-11, M5-06) A quote echoed from a listed part of any URL the fetch passed through
  (query values, fragment, `;` parameters, the path after a search route; a shared run of 4
  words suffices) is never `read` evidence (B-089, B-159, B-160); a redirect from a redirect hub,
  or one whose request named its target, merges nothing (B-091, B-162); near-duplicates of two
  keyframes, or two crops whose areas do not intersect, are not linked (B-098); a failing
  predicate on an untraced envelope is a predicate error (B-093).
- **I14b** (M4-13) `ORIGIN_TRACED`, `ORIGIN_AI` and `LOCAL_EDIT` from a timeline that does not
  cover every fetch output of the run holding a fetched image never satisfy a gate (they still
  count for the conflict check; B-099); `AUTHENTIC` is never produced while a cited
  `irr.firstseen/1` record shows a `NEAR_DUP`-class copy archived more than 24 hours before the
  `start` of a time claim, or one whose archive lookup failed while the board has a time claim
  with a value (B-100, ADR-0023 amendment 2); `ORIGIN_TRACED` is never given while an `edited`
  candidate, an overlay row or a whole-subject candidate is `unavailable` or an `edited`
  candidate or an overlay row was archived no later than the earliest copy (ADR-0030
  section 11), for a video subject, or for a mirrored earliest copy; `LOCAL_EDIT` is never
  given to a page picture or while a `NEAR_DUP` copy was archived no later than the edited
  variant (B-138, B-139, B-127, B-137).
- **I14c** (M5-05) A cited `C2PA_CAPTURE` or `ORIGIN_TRACED` and a conflict-side tag
  (`ORIGIN_AI`, `LOCAL_EDIT`, `NEAR_LIMIT_HOLD`) that the latest ledger line of any recorded
  `irr.firstseen/1` output of the run shows, cited at that pointer, at another pointer or not at
  all, never give a verdict (`CONFLICT`, 8.1 step 1); a latest such output whose tags are
  unknown gives `UNVERIFIED` (8.3 step 0); adding an uncited timeline never moves a verdict to
  a stronger one (except the outage lift: a later timeline on the same match record that answers
  every failed lookup of an older one lifts that one's outage holds, ADR-0032 Q7 (b')), never changes a claim status or a score, and never satisfies a gate
  (ADR-0025 section 7, B-183).
- **I14d** (M5-05) `AUTHENTIC_CAPTURE` (and so `AUTHENTIC`) is never derived while the
  supporting evidence alone of `H:manipulated` or of `H:ai_generated` has a likelihood ratio of
  10 or more, whatever contradicts it (8.1 step 4, ADR-0025 amendment A4).
- **I14e** (M6-21) An archive lookup that failed never makes
  `AI_GENERATED` easier to reach: while a whole-subject candidate of a timeline is `unavailable`, its
  `/result/earliest` gives no `ORIGIN_AI`, and shows `NEAR_LIMIT_HOLD` when the earliest copy
  carries an AI statement (ADR-0030 section 10); where a failed lookup withholds, or may
  withhold, `ORIGIN_TRACED`, the record shows `TRACED_HOLD`, which a cited item carries into the
  conflict check on the capture side, so an outage never removes the capture side of a conflict
  (ADR-0030 section 13).
- **I15** Without `C2PA_AI` or `FACTCHECK_AI` on a supporting gate item, `AI_GENERATED` needs
  `ORIGIN_AI`, `META_AI` or `WATERMARK_AI` on a supporting gate item and supporting gate items from
  at least two distinct canonical origins, at least one outside, each carrying an AI tag or being
  a `read` item (ADR-0032 Q5); `agent`, the origin of an item carrying `NEAR_LIMIT_HOLD`, and the
  row and page origins of every hold of a latest timeline, cited or not (ADR-0032 Q3), count as
  none; an `ORIGIN_AI` counts under the origin of the page its statement was read from
  (ADR-0032 Q4) (8.1 step 2, ADR-0029).
- **I16** An item of family `ela`, `noise`, `jpeg-dq`, `copy-move` or `ai-detector:*`, or citing
  a detector-only schema, is never anything but `detector` (sections 4 and 5).
- **I17** An item of a forensic family supports `H:manipulated` and an item of family
  `ai-detector:*` or `watermark`, or citing `irr.aigen/1`, supports `H:ai_generated`, never
  another target or direction; and no item of kind `detector`, of any family and citing any
  file, has target `H:authentic` (ADR-0025 section 1), or a claim unless the cited schema's
  item rule judges it (the weather record; amendment A1); so no detector item can contradict
  `H:authentic` or support it, directly or through a claim (section 4). `observed` and
  `inferred` items may contradict `H:authentic` within their caps (amendment A2).
- **I18** An item citing an `irr.weather/1` envelope, under any file name and of any run, is a
  `detector` item that contradicts the time or place claim the record names; it never
  supports, never targets a hypothesis or another claim, and never carries a gate tag
  (section 4, ADR-0026 section 3).
- **I19** An item citing an `irr.context/1` envelope, under any file name and of any run, is a
  `computed` item of family `sun` that contradicts the time or place claim the record names,
  at a rule of the record that gives it `CONTEXT_CONTRA` (recomputed, never the stored
  `mismatch`); it never supports, never targets a hypothesis or another claim, and is never
  `read`, `observed`, `inferred` or `detector` evidence (section 4, ADR-0026 sections 1 to 4).
- **I20** (M6-06, ADR-0028 Q1) An accepted `observed` item cites a file whose first bytes
  announce an image; no accepted item of any kind cites a file under `report/`.
- **I21** (M6-06, ADR-0028 Q4, Q12) An accepted `detector` item citing an `irr.detectors/1` or
  `irr.forensics/1` record names the plugin or method of the `ok` result it points at, and one
  citing a forensic map names the map's method; only an item citing an `irr.weather/1` record
  names the family `weather`.
- **I22** (M6-06, M6-09, ADR-0028 Q2, Q3) A `C2PA_CAPTURE` from an intake record read without
  exiftool never satisfies a gate; a conflict-side tag (`C2PA_AI`, `META_AI`, `WATERMARK_AI`)
  that the latest intake or watermark output of the run shows for any subject file, cited or
  not, gives `CONFLICT` against a cited capture-side tag; `AUTHENTIC` is never produced while
  any subject file shows `C2PA_AI_EDIT`; such an output whose tags are unknown gives
  `UNVERIFIED`, and so does a subject file that no latest intake output of the run measures (a
  record the intake predicate does not read measures nothing), also when the run holds no
  intake output at all (M6-09).
- **I23** (M6-06, ADR-0028 Q6, Q7, Q8, Q11) An `edited` row of unknown order shows
  `NEAR_LIMIT_HOLD`; a `read` quote of a fetch with an unrecorded URL, or one that shares 4 words
  with a query parameter name, is never accepted; a weather or sun item whose record names
  another value of either of its claims is refused.
- **I24** (M6-06, ADR-0028 Q13) `FACTCHECK_MATCH` on a row of a picture only a page's ClaimReview
  names holds only when every condition of section 7 holds and the naming review's own rating is
  `false_context`.
- **I25** (M6-18, ADR-0030 sections 1-3; M6-27, ADR-0031 section 2) A row with `overlay: true`
  never gives `LOCAL_EDIT`, and a row near a limit is never re-classed as an overlay; a picture
  of a review page other than its lead pictures, that the review does not name, takes the
  review's rating only when the page carries one review or all its reviews fall in one rating
  class and the review's own `url` is the page's final URL (ADR-0030 section 11) or names it by
  the same article slug under the same fact-checker table entry with the query exact (ADR-0031
  section 2; never a generic segment or one under 12 decoded characters, and never for a match record
  made without the installed slug table); a rating of class `ai_generated` or `altered`
  that holds a denial word gives neither `FACTCHECK_AI` nor `FACTCHECK_EDIT`; `FACTCHECK_MATCH`,
  `FACTCHECK_AI` and `FACTCHECK_EDIT` never meet on one row (each one's excluding classes are
  every other class), and a page that also carries a review of another class gives none of
  them; `FACTCHECK_AI` decides `AI_GENERATED` and `FACTCHECK_EDIT` decides `MANIPULATED` alone
  (at medium confidence from one origin), and each gives `CONFLICT` against `C2PA_CAPTURE`
  (and `FACTCHECK_AI` against `ORIGIN_TRACED`) on any items.
- **I26** (M7-05, ADR-0032 Q1, Q2, Q6, Q7) A subject file that only intake records with no
  metadata extractor read (`none`), or only readings without exiftool while the run holds an
  exiftool reading of it, gives `UNVERIFIED`; `RunDir.write_output` never replaces a recorded
  timeline, nor an exiftool reading of a subject file with a reading without exiftool; a ledger
  holding two timelines at one path gives `UNVERIFIED`; `AUTHENTIC` is never produced while a
  latest match record holds a copy no latest timeline covers; a hold of an older timeline is
  dropped only when it comes from failed lookups that a later timeline on the same match record
  answered, and every other tag of a recorded timeline counts in the conflict check.
- **I27** (M7-05, ADR-0032 Q8, Q11, Q12) A flagged `edited` row withholds another row's
  `LOCAL_EDIT` as a copy would and gives no tag; a board whose withdrawals and recorded withdraw
  records disagree is a violation (`verdict` refuses); a withdrawn item raises no `FAMILY_SPLIT`.
- **I28** (M9-05, ADR-0036 section 4 rules 1-2) In claims mode, pages of listed influence-network
  sites (any subdomain, any copy on a listed archive or proxy) are one origin, `network:<id>`,
  and an item of a listed network is never a gate item and adds no weight, whatever its
  strength, tags, typed origin or merges: listed sites never give, lift or lower `SUPPORTED` or
  `CONTRADICTED`. A supporting item of the input's own origin (its final URL's domain or its
  URL's domain as given, after merges; the whole network when the input's site is listed) is never a gate item for `SUPPORTED` and adds no weight (one
  exception: a statistics office's record on an open office path, I33); a contradicting one still
  counts. Media mode derives no `network:` origin.
- **I29** (M9-06, ADR-0036 section 4 rule 3) In claims mode, two pages that one latest
  `irr.textmatch/1` output of the run clusters never count as two origins for `SUPPORTED`, and
  two pages that one of its contradicting parts joins (11.5) never count as two origins for
  `CONTRADICTED`, whether or not an item cites the comparison; a page clustered with the input
  text is the input's own origin. The input text, a listed site's page (or one a recorded merge
  joins to a listed site) and a page without a derivable origin never join two contradicting
  items, and a page that pairs with the input text joins one only by words outside the input. Neither `SUPPORTED` nor `CONTRADICTED` is given while a
  page a claim's items of that direction count (for `CONTRADICTED`, other than network items)
  is missing from every single latest comparison that holds the others, or while a latest
  comparison cannot be read as recorded. Media mode reads no `irr.textmatch/1` output.
- **I30** (M9-07, ADR-0036 section 5) `SOURCE_QUOTED` and `FACTCHECK_RATED` are given on a
  claims-mode board only, and only from an `irr.fetch/1` output that this run recorded and that
  still has the ledger's bytes. No review of a page outside `data/factcheckers.json`, no file the
  agent wrote and no discovery record (`irr.search/1`, `irr.factcheck/1`, `irr.revsearch/1`)
  gives either, and a rating never counts in the direction its class does not support.
- **I31** (M10-01, ADR-0038 section 1) In claims mode, items from two domains of one entry of
  `data/factcheckers.json` never count as two origins, for a claim or against it, and an item from
  one of them never supports a text that comes from another. Merging them never raises the
  number of gate origins of a claim (leaving a page tied to a listed site out of the
  contradicting parts can, 11.5), is never written to the board, and does not exist in media mode.
- **I32** (M10-02, ADR-0038 section 3) A review rated `false_context` whose claim, as the row keeps
  it, matches a pattern of `ai_generated`, `altered` or `fakery_claims` gives no fact-check tag and
  withholds that of every other review of its page. The rule only removes `FACTCHECK_MATCH`: it
  never adds a tag, and changes neither `FACTCHECK_AI`, `FACTCHECK_EDIT` nor `FACTCHECK_RATED`.
  Without the tag, clamp (1) of section 3 applies to an item against a time claim (stated cost,
  accepted by the maintainer on 2026-12-24: the claim can then be `SUPPORTED`, and `AUTHENTIC` be
  reached, where the tag withheld both).
- **I33** (M11-01, ADR-0039 section 1) `OFFICE_RECORD` is given on a claims-mode board only, only
  from an `irr.fetch/1` output that this run recorded, only for a page of
  `data/statistics-offices.json` and only for a `number` claim. It never counts for `CONTRADICTED`,
  never raises the number of origins of a claim, and never gives `high`. While a counted gate item
  contradicts the claim, the claim's score, status and confidence are those of a board without the
  tag. An item of a listed network has no weight whatever it carries.

## 11. Claims mode

A claims-mode board checks the claims of a text (a post or an article) instead of a picture
(ADR-0036, task M9-04). Sections 2-9 apply unless this section says otherwise: claims, evidence
items, kinds and caps (section 4), origins with their merges (section 5), scoring (section 6),
gate items (8.0) and `check` (section 9). The subject, the integrity hypotheses and the integrity
status (8.1) do not exist in claims mode; the gates of 8.2 and the verdict of 8.3 are replaced
by 11.5 and 11.6. A run holds one mode (`board.json` `mode`: `media` or `claims`); a picture in
the post is checked in its own media run.

### 11.1 Input

`board.py init --mode claims` takes the text with `--text FILE` (pasted, or typed out from a
screenshot and marked `--transcribed`) and/or the page it comes from with `--url URL`. The text
is untrusted data: UTF-8 (a BOM removed), at most 64 KiB, invisible characters removed
(`untrusted.strip_invisible`, multi-line), not blank; it is written read-only to
`input/text.txt` and the board's `input` records it (`text`, with its sha256), the URL as given,
its origin (`domain:` of the URL's registrable domain, as for a fetched page, section 5), and
`transcribed`. A URL that is not `http(s)`, longer than 2,048 characters, holds whitespace or
control characters, carries user info or a secret query parameter (the names `http.py` redacts:
the board stores and shows the URL), or has no registrable domain is refused (exit 2). The run is named after the sha256 of the cleaned text
(of the URL when only a URL is given). `--subject` and `--context` are refused in claims mode,
`--text`, `--url` and `--transcribed` in media mode.

With `--url` alone the input is **pending**: `board.py input set --fetch <record> --pointer
/result/items/<i>` takes it from a recorded `irr.fetch/1` output of the run (the latest ledger
line with the file's bytes, as for a `computed` item; section 9, `OUTPUT_UNTRACED`) whose item
at the pointer was requested from the board's URL (in the visible-ASCII form `fetch.py`
records) and is a page with a visible-text file. The
text is cleaned as above and copied to `input/text.txt`, `input.fetch` records the record and
pointer, and `input.origin` becomes `domain:` of the item's final URL. A set input, another URL,
an item that is not a page or has no text, and an untraced record are refused (exit 2). While
the input is pending, `claim add` and `skip add` are refused ("set the input first: board.py
input set").

### 11.2 Claims and spans

Claim kinds in claims mode: `event`, `quote` (a named person or body said given words), `number`
(a statistic or amount), `time`, `place`, `other` (values as in section 2). `source` is refused
in claims mode, `quote` and `number` in media mode. Every claims-mode claim cites its **span**:
words of the input, at most 500 characters, found in `input/text.txt` as a `read` quote is
(`textnorm.quote_in_file`) with at least 8 letters or digits; else `claim add` exits 2 ("the
span is not in the input"). A claim the text implies cites the sentence that implies it. Media
mode refuses `--span`.

A claim whose span overlaps that of a not-checked entry with the reason `private` (11.3) is refused
(exit 2; ADR-0039 section 5, M11-05). Two spans **overlap** when some occurrence of one in
`input/text.txt` shares a character with some occurrence of the other, both found as above; spans
that only stand side by side do not. The message names the entry by its ID and repeats none of its
words.

### 11.3 Not checked

Opinions, predictions, claims about a private person and other statements the run does not check
are recorded with `board.py skip add --span SPAN --reason opinion|prediction|private|other` as
`not_checked` entries `N1`, `N2`, ...; the span rule of 11.2 applies. They are listed by `show`
and `rank` and decide nothing.

A `private` entry whose span overlaps (11.2) a claim's is refused too (exit 2; ADR-0039 section 5,
M11-05): a claim cannot be removed, so a new run without that claim is needed. Entries with another
reason may overlap a claim. Both refusals apply when a claim or an entry is added: `check` reports no
overlap, and a board that already holds one is read as before.

### 11.4 Targets and items

Evidence targets are claim IDs only: a hypothesis target is refused. `detector` and `observed`
items are refused (there is no picture to measure or observe). Every other rule of sections 3-5
applies; an item's file traces when its inputs reach `input/text.txt` (section 9,
`OUTPUT_UNTRACED`, with the input text in place of the subject files).

A `read` item may also cite one ClaimReview of a fetched page (`irr.fetch/1` at
`/result/items/<i>/claim_reviews/<j>`, a recorded output of this run) and must then quote the
claim it reviewed: the quote is in that object's `claimReviewed`, by the rules of section 4 (at
least 8 letters or digits, not the requester's own words from the URL). Its origin is the
page's, and it counts in one group with an item quoting that page's `.txt` (section 5). At any
other pointer of `irr.fetch/1`, for any other field of the review (its rating, its URL), and in
media mode `read` stays refused (`READ_NOT_FETCHED`, `QUOTE_MISSING`). Whether the review rates
*this* claim, and not a similar one, is the agent's reading: the board does not compare them.

### 11.5 Gate tags

`SOURCE_QUOTED`, `FACTCHECK_RATED` and `OFFICE_RECORD` (section 7) are the claims-mode gate tags.
`OFFICE_RECORD` always stands beside `SOURCE_QUOTED` on the same item.

- **Tracing.** An `irr.fetch/1` record lists no inputs, so it never reaches the input text. For
  these tags it is enough that the record is an output of this run with the ledger's bytes
  and this run's ID, the condition a `read` item quoting a fetched `.txt` already meets (section
  4); a record that is not in the ledger, was changed, or belongs to another run gives none.
  It gives no other tag, and a `computed` item citing `irr.fetch/1` stays refused.
- **Direction of a rating.** `FACTCHECK_RATED` counts for `CONTRADICTED` only on a contradicting
  item whose rating is of a false class (`false_context`, `altered`, `ai_generated`), and for
  `SUPPORTED` only on a supporting item of class `true`. Any other combination is listed as `not
  counted: the rating <class> does not support|contradict the claim: E<n> carries
  FACTCHECK_RATED for C<n> (<direction>)`: the item is no gate item. A **false rating cited as
  support** (by an item of any kind) also adds nothing to the score, as an item of a listed
  network, so it cannot lift weak sources over the threshold; its note ends `, which adds no
  weight`. A true rating cited as contradicting keeps its weight: a true rating of the opposite
  statement does speak against the claim. An item whose review gives no tag (a mixed rating, an
  unlisted site's review, an archived copy of a review page) keeps its weight, as does a quote of
  the review page's own text: the board cannot tell what a quoted sentence means (stated limit; decided by the maintainer on 2026-12-21). The false classes hold
  ratings such as "missing context", and "mostly true" is a true rating: the verdict shows the
  note with the rating as the page states it.
- **A statistics office's own record** (`OFFICE_RECORD`, ADR-0039 section 1, M11-01).
  - *The page.* `data/statistics-offices.json` lists Eurostat, the national statistical offices of
    the EU, EFTA and other OECD member states, and for the United States the Census Bureau, the Bureau
    of Labor Statistics and the Bureau of Economic Analysis (`data/README.md` names its source). An
    entry whose host is a registrable domain lists every host under it; any other entry lists that
    host alone, with or without `www.`; with a `path`, the URL's path must be that path or go on
    after it with `/`. The host is read as the origin reads it. A URL with a backslash, and a path
    with a `.` or `..` segment or a percent-encoded `/`, `\` or `.`, is on no office's site.
  - *The figure.* The figures of a text are its runs of digits, in any script's decimal digits,
    joined by single separators (`.`, `,`, `·`, `'`, `’`, a space, a no-break space, a thin space, a
    narrow no-break space). A point directly before the digits is a decimal mark where a number can
    begin: at the start of a text, after an opening bracket or a gap (but not a space behind a digit,
    a point or a `�`, which can be a digit, 2026-12-28), or after a dash, a currency or a mathematical sign that stands in such a place (a
    currency sign or a plus not after a gap, where it can stand behind a word). `.5` and `-.5` are
    0.5. After a letter (or a sign on one) or another point it is not theirs: `No.5` holds 5. After
    anything else nobody can tell what number the digits are, since the point can end a sentence
    before a note mark (`7.2 %.5`, `5.2 billion €.5`, `aged 65 and +.5`) or stand in a number torn
    apart (`7 .2`). A comma or a middle dot at the start of a text, after a gap or an opening
    bracket, or after a sign that stands there, can be a decimal mark, a bullet or a slip (`,5`,
    `-,5`), so nobody can tell either; elsewhere, also after a currency sign behind a number, it
    ends what stands before it (`10%,5%`, `10 €,5 €`). Such digits count as cut (2): they show
    nothing, and a span that holds them has no record. Any other mark ends a figure. A figure is
    read as a number (decided by the maintainer on 2026-12-27, M11-07). A *whole number* is digits
    alone, or groups of three after one to three digits with one kind of mark (`.`, `,`, an
    apostrophe, a space). A *decimal* is a whole number, then `.`, `,` or `·`, a mark it holds once,
    and any digits: `3.7` and `3,7` are both 3.7, `1.234.567,89` is 1234567.89. A number of more
    than one digit that begins with 0 is no whole number, and 0 starts no group: `0,123` is only
    0.123. A comma or a point before exactly three digits can be either, so `389,200` is read as
    389200 and as 389.200. Some figures are no number (`3.5.2026`, `2026 389,200`, `007`). A figure
    that can be a whole number from 1900 to 2099 is read as a year, also when it is written `2,026`
    or `.2026`, but not `20.26`: it is never enough on its own.
  - *The comparison* (its conditions decided by the maintainer on 2026-12-26, after the audits of
    M11-01). (1) The quote holds **every** figure of the claim's span, years too, and the span holds
    one at least that is no year: with "1,200 people on 3 May" a quote of the date alone gives no
    tag. It holds a figure when one of its own is the same number and gives at least as many
    decimals (2026-12-27, M11-07): `7,2` never shows `72`; `67.0` shows `67`, but `67`, perhaps
    rounded, does not show `67.0`. Decided on 2026-12-28: a figure that can be either is compared as
    the whole number, so `7,200` does not show `7.2`; and two figures that are no number are the
    same when they are written alike, a comma and a point being one mark. (2) Figures are read where
    the words stand, the quote's in the page's text and the span's in the checked text, and only
    **whole** ones count: `1,200` cut out of `1,200,000` is no figure of the page, `3` of `3½` or
    `3 ½` is none either, nor is a figure beside a `�`, a character that nobody can name and that
    can be a digit, directly or behind one separator on either side (`7�2`, `�5`, `7,�`, `� 200`;
    decided by the maintainer on 2026-12-28, M11-10), and a span that cuts a number has no
    record, nor has one that holds a `�`, which can be a figure that the page lacks (decided the
    same day). A line break, a tab or a
    wider gap than one space joins no digits, though a quote reads over it. (3) A figure that the
    page's addresses (requested, redirected, final) hold in a part the echo rule reads (section 4:
    the query, the fragment, `;` parameters, the path after a search route) is the requester's and
    does not count, however it is spelled there (`1,200.00`, `0001200`, over two query parameters).
    An address is read by its digits alone, so `6.7` there takes `67` away too. The span's figure is
    looked for, a decimal also without the zeros at its end (`67` takes `67.0`), and so is the
    page's figure that shows it (a page's `6.70` for `6.7`), also with further zeros behind a mark
    (`6.700`) unless the quote holds the span's figures digit for digit as they were compared before
    M11-07, when a middle dot joined no digits and `20.26` was a year (2026-12-28). A figure that
    can be either is looked for as the whole number only. Nor does any figure count when such a part
    holds a value recorded as `REDACTED`. A plain year in an address (`2026`) picks the period and
    takes no decimal away (`20.26`), unless a zero stands directly before it, also one of another
    parameter (`page=0&year=2026`), which counts as a mark; a zero behind it counts as further zeros
    do; a span's `1,950` is a number there, its `1950` a year (a stated gap). Another path segment
    is not read, the stated gap of the echo rule, and a number that the page prints in another form
    than the address (`1200` as "1.2 thousand", or `72` behind a year, "2026 72") is not recognised.
  - *Its limits.* The comparison can only withhold the tag. `1,234`, `1.234` and `1234` count as
    equal, so a factor of 1,000 can hide there. A mark between two numbers of a list or a date
    (`3,4`, `3·4`, `5.10`) reads as a decimal mark, and so does a point behind a dash or a
    mathematical sign that stands for itself at the end of a sentence (`shown as –.3`, `marked ~.3`,
    with the note mark 3). A mark that the list above lacks cuts a number in two, so a page's
    `7´200` or `7⋅2` also shows 200 or 2. And a quote with the right number for another period,
    unit, place or definition passes the board, so the agent must see it. The span decides which
    figures are compared: over words without the claim's number it compares what they hold, and the
    report prints the span beside the claim. `fetch.py` stores every gap inside a line as one space
    and a raised mark as a digit, so on a fetched page only a line break keeps two numbers apart:
    "Week 1" and "200" in one line of a `<pre>` table read as `1200`, and `120` with the note mark 1
    as `1201` (the cells of an ordinary table are lines of their own). A tab of the checked text is
    stored as a space too. For the same reason the tag is withheld where a year and a number stand
    one space apart ("2026 389,200" is read as one figure).
  - *Its place.* The tag counts in one place only, the second way to `SUPPORTED` of 11.6. On a
    contradicting item the item counts by its `SOURCE_QUOTED`, as any page's. The tag gets no
    `not counted:` note of its own, since the note on `SOURCE_QUOTED` covers the item.

Every other tag decides nothing in claims mode: on any item it is listed as `not counted:
media-mode tag: E<n> carries <TAG> for C<n> (<direction>), which decides nothing in claims mode`
(`NEAR_DUP`, which decides no status in media mode either, is not listed). A claims-mode tag on
an item that is not a gate item (8.0) is listed as `not counted:` with its reason, as in media
mode.

Origins count as in section 5, except that merges apply to contradicting items too: canonical
origins after the board's merges for every item, so copies of one denial (one site under two
names, near-identical page text) are one origin against a claim, as copies of one report are one
origin for it. For contradicting items a text cluster joins only pages that stay connected
without the input text, a listed site's pages and the pages without a derivable origin, and a
page that holds the input text joins only by its words outside it: two denials that each quote
the input, or that a listed site republished, are not joined by that (decided by the maintainer on 2026-12-21, M9-06). Two origin
rules of ADR-0036 section 4 (M9-05) then narrow the gate items, a third (M9-06) merges and
withholds by page text, and a fourth (ADR-0038 section 1, M10-01) merges the domains of one listed
fact-checker; the board applies them, the agent cannot change them.

- **Influence networks.** `data/influence-networks.json` lists the domains that a published
  source places in an influence network (each list with its source, date and licence; see
  `data/README.md`). In claims mode, an item whose derived origin (section 5, steps 1-3) is
  `domain:<d>`, with `<d>` a listed registrable domain, gets the origin `network:<id>` instead:
  every page of the network is one origin. A copy on a listed archive or proxy (section 5,
  step 3) reads the site's URL, so a copy of a listed site's page is listed too. Every entry is
  a registrable domain: a list that names an exact host on a shared host is refused (the skill
  stops as a broken install) until every lookup can match one (decided by the maintainer on
  2026-12-19).
  An agent-given origin must equal it (`ORIGIN_MISMATCH`), and a `network:` origin is never
  derived in media mode. An item of a listed network is **never a gate item** in claims mode
  (for either direction): an item whose own origin is `network:<id>` or a listed site's
  `domain:` key (one the agent typed where the board derives none), and an item with a listed
  site among the origins merged with its counted one (a site serving a listed site's page);
  for a contradicting item only a redirect or a declared merge does this (of its own site, or
  of another domain of the same listed fact-checker, M10-01), since no text
  cluster joins a contradicting item through a listed site's page (the near-identical page
  text rule below; decided by the maintainer on 2026-12-21).
  Nor does it count in the score (section 6), in either direction: the verdict's scores,
  ratios and confidence are those of the board without it, as for a withdrawn item (decided by
  the maintainer on 2026-12-19). The verdict lists such items as `not counted: <list name>
  lists <domain> as part of <network name>: E<n> adds no weight and counts for no gate` (a
  project-written entry adds the report it cites), attributed to the list, never in the
  skill's own voice; an item stored as `network:<id>` whose listed domain `check` did not
  trace reads `E<n> carries origin network:<id>, a listed influence network, and adds no weight
  and counts for no gate`.
- **The input's own origin.** A supporting item whose counted origin is the input's own is not
  a gate item for `SUPPORTED` and adds no weight to the score (decided by the maintainer on
  2026-12-19): the input's `domain:` origin (11.1, the final URL's domain after `input set`),
  the domain of the input's URL as given (they differ after a redirect to another domain;
  ADR-0036 section 4 rule 2), each one's canonical origin after merges, and
  `network:<id>` when the input's site is listed (then the whole network is the input's
  origin). The verdict lists such items as `not counted: E<n> comes from the input's own origin
  <origin>, which does not support its own claims: it adds no weight and counts for no gate (an
  item of it that contradicts a claim still counts)`. A contradicting item of the input's
  origin still counts, in the score and for `CONTRADICTED`. One exception (ADR-0039 section 1,
  M11-01): an item with `OFFICE_RECORD` on a claim whose office path is open (11.6) keeps its weight
  and is a gate item of that path. It is not one of the two origins of the ordinary path, whose
  score leaves its weight out. While a gate item contradicts the claim the exception does not
  hold, so no condition of `CONTRADICTED` changes. A pasted text without a URL has no
  origin of its own. An item that is both of a listed network and of the input's own origin gets
  one `not counted:` note, the network's (M10-01).

- **Near-identical page text** (ADR-0036 section 4 rule 3, M9-06). `textmatch.py` compares the
  visible text (`.txt`) of every fetched page item of the fetch outputs it is given, and the
  input text, by shingles of 5 words: a pair is near-identical when at least 0.6 of the shorter
  text's shingles are in the other; a text under 40 words is in no pair. Clusters are the
  connected components of the pairs (`irr.textmatch/1`, `textmatch/textmatch-<sha8>.json`).
  For every **latest** `irr.textmatch/1` output of the run, cited or not, the board merges the
  origins of each cluster's pages (union-find with the declared merges, the canonical key the
  smallest), deriving each page's origin as for a `read` item quoting its `.txt` (section 5 step
  3 and the network rule above), never from the record; a listed site's page merges both its
  `domain:` key and its network's key, so an item joined to it is attributed to the list that
  names the site. A cluster holding the input text also merges into the input's origin, and its
  pages' origins are the input's own (the rule above), also for a pasted text without a URL.
  Contradicting items count over narrower clusters: the parts of each cluster that stay
  connected by its near-identical pairs once these are left out, each part of two pages or
  more: the input text; every page of a listed site, or of a site a recorded redirect or
  declared merge joins to a listed site (or to which it joins another domain of the same listed
  fact-checker, M10-01); and every page whose origin no longer derives (its
  fetch output gone, an archive link that hides the page's URL), which no item can count. A
  pair that touches a page pairing with the input text (the input's own page, a repost, a
  debunk quoting the post) counts only when the two texts still match with every shingle of
  the input removed from both, each keeping at least 36 shingles (40 words): two copies of
  one debunk stay one origin, while a repost, or two debunks that share only the quoted post,
  join nothing. A page holds the input text when it pairs with it or carries at least 0.6 of
  the input's own shingles, so the pages holding a post under 40 words are found too (an input
  under 5 words has no shingles). Stated limits (decided by the maintainer on 2026-12-21): two
  copies of a text that is mostly, or partly, the post's own words (a statement the post
  quotes, a short debunk, a 40-word denial using all of a 5-word input) can keep under 36
  shingles outside it and count as separate origins against it; and a page holding a version
  of the post with a few words changed (an edit, OCR errors) is not found to hold it, so a
  repost of that version can join two denials (the claim stays `UNVERIFIED`). The board reads those texts again as recorded; one that changed makes the
  comparison unreadable. Sharing words with the input or with a listed site says nothing about
  who wrote a denial. A text merge never raises a count of supporting origins; for
  contradicting items a recorded merge that ties a page to a listed site can raise one (the
  page no longer joins the denials it holds). Nothing is stored on the board: `show` prints each
  item's stored origin, while the scores `show` and `rank` print are the verdict's, text merges
  and the weights of 11.5 included (M9-08).

  **Withholding.** `SUPPORTED` is withheld from a claim while the pages its active supporting
  `computed` and `read` items count (the fetched `.txt` a `read` item quotes; the visible text
  of the `irr.fetch/1` item whose pointer an item cites, such as the page of a ClaimReview) are
  not all texts, by path and sha256, of **one** latest `irr.textmatch/1` output: `missing:
  SUPPORTED needs claim C<n> (<kind>) SUPPORTED: a text comparison of every page it counts:
  <file> is in none; run textmatch.py`, or `... in one record: no textmatch output holds all of
  <files>; run textmatch.py with every fetch output of the run` when each page was compared
  but in different records (two pages never compared with each other could be copies). While a
  latest `irr.textmatch/1` output cannot be read as recorded (missing, changed, malformed, of
  another run, or listing a text it does not name among its inputs), what it merged is unknown
  and `SUPPORTED` is withheld from every claim: `... text comparisons that can be read as
  recorded: <file> cannot be read as recorded; run textmatch.py again onto it, or start a new
  run`. An item that cites a ClaimReview of a page fetched **without a visible text** (none listed, or
  an empty one, as for a page drawn by a script) counts a page
  that no comparison can hold, so its claim's status waits as well, in both directions: `...
  the fetched page of E<n> (<url>) has no visible text to compare; fetch it again and cite the
  new record, or withdraw the item` (decided by the maintainer on 2026-12-21, M9-07). `CONTRADICTED` is withheld in the same way (decided by the maintainer on 2026-12-21),
  as merges join contradicting origins too: while the pages a claim's active contradicting
  `computed` and `read` items count, other than network items (they add nothing, and their
  pages join no contradicting part), are not all texts of one latest comparison, or while a
  latest comparison cannot be read, `missing: CONTRADICTED needs <the same condition>, for
  claim C<n>`. Media mode ignores `irr.textmatch/1` (no merge, no withholding), and
  `textmatch.py` refuses a media run.

  A near-identical pair says two pages share most of their wording, not who copied whom, nor
  that either is true. A pair not found says nothing: a translated, summarised or rewritten copy
  shares few shingles and stays its own origin, and a text under 40 words (often a whole social
  media post) is not compared, so a page that holds a short input is not found to be its copy.
  Clusters merge whole domains, so a page that reproduces several stories, such as an
  aggregator, can join independent reports into one origin: a claim can then stay `UNVERIFIED`
  although two outlets reported or denied it independently.

- **One publisher's domains** (ADR-0038 section 1, M10-01; decided by the maintainer on
  2026-12-24). The registrable domains of one entry of `data/factcheckers.json` (`ap.org` and
  `apnews.com`; `reuters.com` and `reutersagency.com`) are one origin, for a claim and against
  it. After the declared and the text merges, the origins `domain:<d>` of an entry's domains that
  are present on the board (an active item's origin, an origin in a merge or in a text cluster,
  the input's origin or that of its URL) are merged when there are two or more, in the map of
  each direction; the canonical key is the smallest, as in section 5, and every rule for merged
  origins applies: one group's weight, the input's own origin (a text from one domain is not
  supported by the other), a listed network joined to one of them. A host an entry gives on a
  shared domain (`poligrafo.sapo.pt`) is not joined: its pages' origin is the shared domain.
  The board derives this from the installed table on every read; nothing is stored or declared.
  The verdict says so where an item's origin is concerned: `one source: <publisher> publishes
  both <a> and <b>, so E<n>, E<m> count as one origin`. Which domains belong to one owner is
  known for listed fact-checkers only: the method asks the agent for any other organisation, and
  for pages that rest on one statement (ADR-0038 section 2). One false rating of a listed
  fact-checker still decides alone (11.6). Stated cost (kept by the maintainer on 2026-12-24):
  the rule takes weight from the side the publisher is on, so two denials on one publisher's
  domains weigh as one, and the other side can reach `SUPPORTED` (or, when the publisher
  supports, `CONTRADICTED`) where two origins would have left the claim `UNVERIFIED`; and a
  redirect or declared merge that joins a listed site to one of the domains takes the weight of
  both, for and against a claim.

A listed site says who placed it in the network on the list's date; it says nothing about one
page, and a site of a network that no bundled list names is unknown to the skill. A change of the
lists changes the origins `check` derives: after an update, `check` reports `ORIGIN_MISMATCH`
on a stored item whose listing changed, and the verdict waits until it is resolved.

### 11.6 Statuses, verdict and confidence

For each claim, after kind caps and grouping (sections 4-6):

- **`CONTRADICTED`:** `score(C) <= −T` and either a contradicting gate item for `C` carrying
  `FACTCHECK_RATED`, or contradicting gate items for `C` carrying `SOURCE_QUOTED` or
  `FACTCHECK_RATED` from at least two distinct canonical origins.
- **`SUPPORTED`:** `score(C) >= T` and supporting gate items for `C` carrying `SOURCE_QUOTED` or
  `FACTCHECK_RATED` from at least two distinct canonical origins (one supporting
  `FACTCHECK_RATED` item is not enough); **or**, for a claim of kind `number` (the *office path*,
  ADR-0039 section 1, M11-01), `score(C) >= T`, a supporting gate item for `C` carries
  `OFFICE_RECORD`, and no gate item contradicts `C`, whatever that item carries. Both ways wait for
  the text comparison of 11.5, and neither counts an item of a listed network, for or against.
- Otherwise **`UNVERIFIED`**.

The verdict, in precedence order:

0. A predicate error (8.3 step 0) → `UNVERIFIED` with confidence `none`; the statuses and the
   verdict the computed tags alone give are secondary findings.
1. Any claim `CONTRADICTED` → `CONTRADICTED`.
2. At least one claim, and every claim `SUPPORTED` → `SUPPORTED`.
3. Otherwise `UNVERIFIED` (`missing: no claim` on a board without claims; else the `missing:`
   notes of the closest verdict).

Confidence follows 8.4. The verdict's gate is, for `CONTRADICTED`, that of the contradicted
claim with the largest magnitude (the smallest likelihood ratio; on a tie `high` if any of the
tied claims has it), and for `SUPPORTED`, that of the weakest supported claim (on a tie `medium`
if any has it): `high` when its gate items come from at least two distinct canonical origins
and the score is at least `2T` in magnitude, else `medium`; `none` for `UNVERIFIED`. A claim
supported by the office path alone has `medium`, whatever its score, and so has a `SUPPORTED`
verdict with such a claim. Its deciding gate names `OFFICE_RECORD` and the item, and the verdict,
`report.md` and `answer.md` say that the claim rests on the office's own record: as its one source
when no other item with weight supports it, else that the evidence is not enough without it.
Where the ordinary conditions hold too, they give the gate and the confidence. Open notes (8.3,
ADR-0029) are written for every `UNVERIFIED` claim of any kind; there are no hypothesis notes.

`irr.verdict/1` carries `mode`; in claims mode its verdict is `SUPPORTED`, `CONTRADICTED` or
`UNVERIFIED` and `integrity` is null. Its `network_sources` list the items of a listed network
whose listed domain `check` traced or the item's origin names (11.5), sorted by evidence ID:
`evidence`, `domain` (the listed entry), `network` and `network_name`, `lists` (the names of the
lists that name the domain) and `cited` (the reports of a project-written entry), for the
report (M9-08); a media-mode verdict carries the field empty. `evidence.py` refuses a claims-mode
run (exit 2): it draws a picture's evidence.

### 11.7 Check

Besides every check of section 9 that applies to its items, `check` reports in claims mode
(violations, exit 1):

- `INPUT_CHANGED`: `input/text.txt` is missing, unreadable, or its sha256 differs from the
  board's; or the input is not what `init` or `input set` writes: a text that cleaning (11.1)
  would change, a board input that differs from the one the ledger-recorded `board/init.json`
  holds (`init` records it; for a fetched input, the URL it was pending on), or a fetched input
  that its fetch record no longer gives (same cleaned text, origin and reference);
- `SPAN_NOT_IN_INPUT`: a claim's or a not-checked entry's span is not in `input/text.txt`
  (11.2);
- `TARGET_MODE`: a hypothesis target, a `detector` or `observed` item, or a claim of a kind of
  the other mode (11.2, 11.4); in media mode, a claims-only kind.

The warning `NO_CONTEXT_CLAIM` (no `time`, `place` or `event` claim) is media mode only.
