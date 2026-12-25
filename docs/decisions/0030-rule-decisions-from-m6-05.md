# 0030. Rule decisions from the M6-05 real end-to-end runs

- Status: accepted
- Approved: maintainer, 2026-11-25 (M6-11 decision rounds 3-5, with the use cases of the M6-05 runs, the
  recommendation and the result before and after); the exact EVIDENCE-RULES wording is approved in
  the M6-11 task spec (archived at the M6 close: `git show c734c1e:docs/dev/tasks/M6-11-decisions-from-m6-05.md`), "Rule texts for approval", and copied below under "Approved wording"
  (R-1 to R-7 as drafted, R-8 with the corrections after the review); section 11 and its wording R-10 approved by
  the maintainer on 2026-11-26 (PR #155); section 12 decided by the maintainer on 2026-11-27 (after
  PR #158, the recommended option (a) of each question), its wording R-11 approved
  by the maintainer on 2026-11-27 (after PR #159), and its amendments R-11b and R-11c the same
  day (after the M6-22 evidence-auditor and its re-audit); section 13 decided by the maintainer on
  2026-11-27 (after PR #161, option (a); its follow-ups after PR #164); section 14 decided by the maintainer on 2026-11-27 (after PR #162); section 11 (2) amended by the
  maintainer on 2026-12-09 (M7-09: "made it up" in `denials`)
- Date: 2026-11-25
- Task: M6-11 (from M6-05); implemented by M6-18 (sections 1-3), M6-19 (sections 4-5), M6-20 (sections 6-7),
  M6-15 (section 8), M6-17 (section 9), M6-21 (section 10; decided by the maintainer on 2026-11-25 after M6-14),
  M6-18 follow-up (section 11; decided by the maintainer on 2026-11-26 after PR #154), M6-22
  (section 12; decided by the maintainer on 2026-11-27 after PR #158), M6-23 (section 13; decided by the
  maintainer on 2026-11-27 after PR #161), M6-24 (section 14; decided by the maintainer on 2026-11-27 after PR #162)
- Amends: ADR-0007, ADR-0008, ADR-0011, ADR-0013 section 4, ADR-0016 section 1, ADR-0017, ADR-0019 section 9,
  ADR-0023 sections 3.2, 3.3 (section 11), 3.9 and 4.3, ADR-0025 amendment A5 (section 10), ADR-0026 section 6; EVIDENCE-RULES
  sections 3, 4, 7, 8.0, 8.1, 9 (I14b, I14e, I25)
- Amended by: [ADR-0038](0038-rule-decisions-after-claims-mode.md) section 3, 2026-12-24 (implemented in M10-02):
  sections 2-3, a `false_context` rating of a claim that the picture is fake, AI-made, edited or staged is
  `ambiguous`: it gives no tag and, like every ambiguous review, keeps the page's other reviews from giving one
- Merge: a maintainer-role session may merge the implementing PRs when the merged EVIDENCE-RULES wording equals the
  approved wording below (maintainer, M6-11, option b); since 2026-11-26 `docs/dev/WORKFLOW.md`, "Merge policy"
  applies instead: the decisions of this ADR are approved, and a PR whose every EVIDENCE-RULES edit maps to them
  may be merged by a maintainer-role session; contributor sessions leave the PR open for the maintainer

## Context

M6-05 ran the skill as a user would on 8 fresh fact-checked items, each without keys and with the Fact Check key (16
runs). No verdict was wrong, but 6 of 8 (no keys) and 5 of 8 (keys) ended `UNVERIFIED` where the fact-check
decided. In most misses the run had found the deciding material and a rule or a matching detail kept it from a gate.
The maintainer's aim: the expected verdict with no misses, by surgical changes; the evidence model stays.

## Decision

1. **A border overlay is no edit** (R2: an earlier copy that is a broadcaster's social card with a logo in a
   corner was `edited`). A pair that would be `edited` whose differing blocks all lie in one connected region that
   touches the border and covers at most 5 % of the overlap is `near_duplicate` with `overlay: true`. It counts for
   `NEAR_DUP` and `EARLIER_COPY`; it never gives `LOCAL_EDIT`. The overlay test comes before section 5's flag; a row
   near a limit by the existing flags is never re-classed.
2. **A review's own picture** (R3, and 3 of 8 in M5-07: the subject shown in the review's body while the lead
   picture was the fact-checker's stamped card). For `FACTCHECK_MATCH`, when the review names no picture, any
   picture the page shows (basis `listed` or `engine`) qualifies besides the lead picture, when the page carries
   exactly one review or all its reviews fall in one rating class.
3. **Fact-check ratings of AI and edits** (R4, R5, R6: a listed fact-checker's review shows the subject and rates it
   AI-made or altered). `FACTCHECK_AI` (class `ai_generated`, supports `H:ai_generated`) and `FACTCHECK_EDIT`
   (class `altered`, supports `H:manipulated`) under `FACTCHECK_MATCH`'s conditions, with mirrored excluding classes;
   8.1 step 2 accepts `FACTCHECK_AI` as `C2PA_AI`, step 3 `FACTCHECK_EDIT` as `LOCAL_EDIT`; they conflict with a
   signed capture or a traced origin as the tags they stand beside. The ratings table classifies the labels met.
4. **A frame of a video** (R7: a 2015 news page shows a frame between two keyframes). A candidate that matches no
   keyframe is compared with frames sampled every 0.25 s within 2 s of the keyframe nearest to it by perceptual
   hash (at most 17); a match to such a frame counts as a keyframe match does.
5. **Alignment stability** (the Linux replay of R1: a deciding row `crop` 37.75 dB on Windows, `edited` 32.79 dB on
   Linux, unflagged). A deterministic least-squares refinement on the RANSAC inliers; an `edited` row that is not an
   overlay and whose difference covers at most 1.5 % of the overlap while the rest meets its copy limit is near a
   limit.
6. **The signature time of a camera capture** (R8: a `Trusted` capture that signs no capture time). For a capture
   manifest as `C2PA_CAPTURE` defines it, the signature time stands in, as an upper bound of the capture, for a time
   claim's match; a manifest with ingredients gets none; place claims are unchanged.
7. **Strength floor and clamps** (R3, R6, R8; B-019/B-228: `nextafter(1, 2)` as a gate item). A gate item and an
   independent origin need strength at least 1.5. Two clamps to 2 (`STRENGTH_CLAMPED`): a `match` or `firstseen`
   item against a time claim that carries neither `EARLIER_COPY` nor `FACTCHECK_MATCH`; a `c2pa` item on a time or
   place claim without a `C2PA_CAPTURE` for it.
8. **A withdrawn evidence item** (keyed R5 and R8: restarted runs because a wrong item could not be taken back).
   `board.py evidence withdraw` keeps the item and its reason; it adds no score, gate, origin or corroboration, but its
   tags still count in the conflict check and a timeline it cites still withholds `AUTHENTIC`.
9. **Search order (procedure, no EVIDENCE-RULES change; amends ADR-0019 section 9).** The one question is asked
   once; answer (1) gates every reverse search. The APIs whose keys are set, Bing, then `match.py` and `firstseen.py`; stop only on a copy that
   can decide; otherwise Google Lens in the person's own browser when (3) allows it (no Google check in a signed-in
   browser, against 13 of 13 in the `browsersearch.py` window), the window when only (2) does; then the own
   browser's further views. `firstseen.py` may run after each stage (since B-242 as an unrecorded
   stop test, `--stop-test`, with one recorded timeline per run; ADR-0019 section 9 amendment).
   I-010 is accepted for Lens.
10. **An archive outage never eases an AI verdict** (decided by the maintainer on 2026-11-25, option (a), from the
    evidence-auditor's audit of M6-14). Use case: a real photo, first published with a credit by an agency (M1),
    later reposted by a site that calls it "AI-generated" (M2). When M1's Wayback lookup fails (`unavailable`, no
    date), M2 becomes the earliest copy and gives `ORIGIN_AI`; with a second outside origin (a quote of another page
    calling it AI) the verdict is `AI_GENERATED`, where without the outage M1 is the earliest copy and gives
    `ORIGIN_TRACED`. B-138 a already withholds `ORIGIN_TRACED` while a whole-subject copy is `unavailable`, and
    amendment A5 holds when the `unavailable` copy itself carries an AI statement; a copy with a credit or no
    statement was not covered. Decision: while a whole-subject candidate of the record (`may_be_earliest`) is
    `unavailable`, `/result/earliest` gives no `ORIGIN_AI`; when the earliest copy carries an AI statement it shows
    `NEAR_LIMIT_HOLD` instead, which the conflict check reads on the AI side and whose origin 8.1 step 2 does not let
    corroborate. Rejected: (b) withhold only when the `unavailable` copy carries a credit (leaves the case of a
    statement-free earliest copy open); (c) keep it as a stated cost.
11. **Three follow-ups of sections 1-3** (decided by the maintainer on 2026-11-26, after PR #154, from the M6-18
    reviewer's and evidence-auditor's findings; the recommended option each time).
    1. *An overlay row withholds `ORIGIN_TRACED` as an `edited` row did.* Use case: a broadcaster's social card
       (a logo in a corner) archived before the credited earliest copy says that copy may not be the first
       publication. While classed `edited` it withheld `ORIGIN_TRACED` (B-138 b; B-138 a when its lookup
       failed); section 1 made it `near_duplicate`, which withholds nothing, so `AUTHENTIC` could pass where it
       could not before. Decision: (a) an overlay row withholds `ORIGIN_TRACED` exactly where an `edited` row
       does. Rejected: (b) accept it as a stated cost. Section 1's "counts like any `NEAR_DUP` class" is
       otherwise unchanged (`NEAR_DUP`, `EARLIER_COPY`, never `LOCAL_EDIT`).
    2. *Denials of an AI origin or an edit.* Use case: a real photo is shared as "AI"; a fact-checker rates it
       "Wrongly labelled as AI-generated", and before this section that rating decided `AI_GENERATED` alone
       through `FACTCHECK_AI`. Decision (second round, option (a), after the review and audit of the first
       implementation): the ratings table (version 3) has a list `denials` ("wrongly", "falsely",
       "incorrectly", "mistakenly", "erroneously", "mislabel*", "untrue", "incorrect", "baseless", "unfounded",
       "nope"; "mislabel*" also split as "mis-label*" and "mis label*"), read only for a rating whose class
       would be `ai_generated` or `altered`: such a rating that also
       holds a denial word is `ambiguous`. A false-context rating with the same words keeps its class ("Unfounded
       claim: old photo", "Old photo falsely described as recent"). The words are English only (a stated
       cost; the maintainer kept the other languages out for now). "false" is no denial word, as "False:
       AI-generated" is a common AI rating. Rejected: (b) the first round's phrases in `ambiguous` (they took
       `FACTCHECK_MATCH` from false-context ratings that use them and missed "mislabelled", "mistakenly
       labelled", "... baseless"); (c) no denial handling.
       Amended by the maintainer on 2026-12-09 (M7-09, table version 4): "made it up" joins `denials`, so "AI
       made it up" (a caption invented, after "ai made it" became an AI label) gives no tag while "False: he made
       it up" keeps its class. The M7-09 audit's other finding stays a stated cost, as option (b) was rejected
       here: "Unaltered: nothing new added" is `false_context`, since "unaltered" and "unedited" in `ambiguous`
       would take `FACTCHECK_MATCH` from ratings such as "Unedited video shared out of context".
    3. *Only a review of the page itself lends its rating to a body picture.* Use case: a page whose one
       ClaimReview reviews another article of the same fact-checker (a related-article card, a roundup) lent
       that article's AI rating to every picture the page shows. Decision: section 2's alternative ("any other
       picture the page shows") holds only when R's own `url` is the page's final URL, both compared after
       `tie_url` with the fragment dropped and repeated and trailing slashes in the path merged
       (`gates.match.page_key`; second round, option (a): Snopes' markup writes `https://www.snopes.com//fact-check/
       ...` for its page `/fact-check/...`, while the five M6-05 review pages and four of five recorded real
       pages match exactly). The host and the query stay exact. A picture R names and the page's lead pictures
       are unchanged. Rejected: the exact comparison after `tie_url` (fails Snopes); a stated gap.

12. **The clamps by direction and for every intake citation** (decided by the maintainer on
    2026-11-27 after PR #158, from the M6-20 evidence-auditor and a re-check of section 7; the
    recommended option (a) of each question). Section 7's clamps, implemented word for word,
    left three cases:
    1. *A signed time that contradicts the claim* (B-246, introduced by section 7). Use case: a
       genuine signed capture whose camera signed 21 November, shared as "20 November", with two
       pages that repeat the wrong day. The agent cites the signed time against the time claim at
       20; section 7 clamps it to 2, because `C2PA_CAPTURE` (a *matching* signed value) is
       missing, which the wording read as "the claim's value is not signed". Before section 7:
       5 x 4 / 20 = 1, `UNVERIFIED`; after it: 5 x 4 / 2 = 10, `AUTHENTIC` (medium). Decision
       (a): an intake record that signs a value of the claim's kind outside the claim keeps its
       strength against the claim. Rejected: (b) clamp `c2pa` items only when they support (an
       inflated contradiction from a record that signs nothing would keep 20 and, with a weak
       tagged contradiction, reach `OUT_OF_CONTEXT`); (c) a contradiction tag for a signed time
       outside the claim (parked: a new rule, not needed to stop the wrong verdict).
    2. *Another family on the same intake record* (B-244, open before section 7). Use case: the
       same board signed a day late, plus a page at 1.5; an item of family `metadata` at 20 on the
       time claim, citing the record that signs nothing in that day, lifts the subject group to
       20 (20 x 1.5 = 30, `AUTHENTIC`); M6-05 saw agents rate unsigned EXIF at 10-20 (R3, R6,
       R8). Decision (a): the clamp covers any item citing an `irr.intake/1` record, of any kind
       or family. Rejected: (b) a cap on the whole intake group at verdict time (the same effect,
       more machinery); (c) a stated cost.
    3. *A tag spares an item in either direction* (B-245, open before section 7). Use case: rows
       showing copies archived years before the claimed day carry `EARLIER_COPY`; one cited by
       mistake as *supporting* the time claim keeps 20 and cancels the contradiction (1/20 x 20
       = 1: `OUT_OF_CONTEXT` becomes `UNVERIFIED`; two such rows from two sites make the claim
       `SUPPORTED`). Decision (a): a tag spares an item only in the direction it decides:
       `EARLIER_COPY` and `FACTCHECK_MATCH` when contradicting, `C2PA_CAPTURE` when supporting.
       Rejected: (b) leave it (it only lowers or withholds a verdict).

    One principle covers the three: a clamp applies unless the cited record shows the claim's
    value (signed, or as an earlier copy or review) in the item's own direction.
    4. *Four cases where wording R-11 kept a contradiction the principle does not* (decided by
       the maintainer on 2026-11-27, from the M6-22 evidence-auditor; wording R-11b). (a) A
       signed capture whose file metadata also declares AI, cited only against the time claim,
       kept 20 and with a weak earlier copy (1.5) gave `OUT_OF_CONTEXT`, while citing the same
       record for `H:authentic` gives a conflict: a record carrying `C2PA_AI`, `C2PA_AI_EDIT` or
       `META_AI`, or read without exiftool, signs no value. (b) A signature time after the
       claim is consistent with a capture in it (it bounds the capture from above): it counts
       against the claim only before the claim's start. (c) A manifest that signs one time
       inside the claim and one outside showed the claimed time too: a record contradicts only
       when every signed value lies outside the claim. (d) A video's container `creation_time`
       (`irr.keyframes/1`, in the intake group, which anyone can set) escaped clamp (2): the
       clamp covers every record of the intake group. Each only clamps more.
    5. *A kept contradiction beside an AI signal elsewhere* (decided by the maintainer on
       2026-11-27, from the M6-22 re-audit; wording R-11c). R-11b read the AI side of the cited
       record only: a clean signed capture of one subject file beside a file that declares AI,
       an uncited second reading that declares AI, or an uncited open watermark
       (`WATERMARK_AI`) still let a kept contradiction and a weak earlier copy reach
       `OUT_OF_CONTEXT`, while the same record cited for `H:authentic` gives a conflict.
       Decision: (A) a contradicting item that clamp (2) spares counts as showing
       `C2PA_CAPTURE` in the conflict check, which already reads every subject file's latest
       intake output, every latest timeline and every watermark record; (B) on a board with
       more than one subject file no contradiction is spared (one file signing the claimed day
       beside another signing another day showed the claim too; checking every file's reading
       was the rejected, larger alternative); (C) an exiftool reading with the error note
       ("tags may be incomplete") signs no value, as a reading without exiftool does. A record
       of an envelope input that is not a subject file of the board (a hand-written envelope)
       still gets intake tags: pre-existing, backlog B-247. Implemented by
    M6-22 (wording R-11, approved by the maintainer on 2026-11-27).
13. **A failed lookup never removes the capture side of a conflict** (decided by the maintainer on
    2026-11-27 after PR #161, option (a), from the M6-21 evidence-auditor; B-250). Use case: section
    10's, with the subject's own unsigned AI metadata (`META_AI`) in place of the repost's
    `ORIGIN_AI`. The agency's credited first publication (M1), cited at `/result/earliest`, gives
    `ORIGIN_TRACED`, which conflicts with `META_AI`: `CONFLICT`. When M1's Wayback lookup fails,
    B-138 a withholds `ORIGIN_TRACED`, the M6-21 hold on the later copy removes only that copy's
    origin, and `META_AI` (origin subject) with one outside page saying AI reaches `AI_GENERATED`.
    The same happens when M1 is the only copy (then no earliest copy is left to cite), and when the
    failed row is an `edited` or overlay row. An outage thus makes `AI_GENERATED` easier to reach,
    which I14e's first sentence forbids. The path needs the agent to cite the credited copy: an
    uncited `ORIGIN_TRACED` never forms a conflict, so without the citation the board is
    `AI_GENERATED` with or without the outage. Decision (a): **a capture-side hold**. A new tag,
    `TRACED_HOLD`, shows where a failed archive lookup (`archive_status: unavailable`) withholds,
    or may withhold, `ORIGIN_TRACED`:
    1. at `/result/earliest`, when the earliest copy meets every condition of `ORIGIN_TRACED` and
       only the failed-lookup clause of B-138 a (an `edited` candidate, an overlay row or a
       whole-subject candidate is `unavailable`) withholds it;
    2. at `/result/earliest` and at the candidate's own `/result/candidates/<i>`, when a
       whole-subject candidate (`may_be_earliest`) whose lookup failed carries an attribution and
       would meet the conditions of `ORIGIN_TRACED` as the earliest copy, apart from those its
       unknown date decides (a page with basis `engine` or `listed`, no AI statement, not
       `mirrored`, not flagged, the record's subject not a video): it may be the earliest copy.

    It decides no verdict, satisfies no gate and adds no origin. The conflict check (8.1 step 1)
    reads it on the capture side with the pairs `ORIGIN_TRACED` forms (against `C2PA_AI`,
    `ORIGIN_AI`, `META_AI`, `WATERMARK_AI`, `FACTCHECK_AI`, and against `NEAR_LIMIT_HOLD`, which
    stands for a withheld `ORIGIN_AI`), on cited items only, as for `ORIGIN_TRACED`: an uncited
    timeline's capture side never lowers a verdict, so the uncited reading of 8.1 step 1 stays
    conflict-side. Consequence: section 10's use case without `META_AI` (the later copy saying AI
    and holding, the failed credited copy holding on the capture side) is `CONFLICT` when the agent
    cites the earliest copy, where M6-21 gave `UNKNOWN`: the run cannot tell which publication came
    first; both are not `AI_GENERATED`, and the change only lowers a verdict. Rejected: (b) narrow
    I14e's first sentence to `ORIGIN_AI` (keeps the easing as a stated cost). Implemented by M6-23;
    Claude writes the EVIDENCE-RULES wording (`docs/dev/WORKFLOW.md`, "Merge policy").
    The pairing with `NEAR_LIMIT_HOLD` and its consequence were confirmed by the maintainer on 2026-11-27
    (the verdict the person sees is `UNVERIFIED` either way; only the stated reason changes, from
    "not enough evidence" to "conflicting evidence").
    Two follow-ups from the M6-23 evidence-auditor (decided by the maintainer on 2026-11-27 after
    PR #164; implemented by M6-24):
    - *The hold against an edit-side hold* (B-251). `TRACED_HOLD` pairs with every
      `NEAR_LIMIT_HOLD`, also one that stands for a withheld `LOCAL_EDIT` (an `edited` row of
      unknown order): a cited credited earliest copy beside a failed `edited` row, with an
      independent `LOCAL_EDIT`, gives `CONFLICT` where it gave `MANIPULATED`, and the note says
      "an AI tag says the media is AI-generated". Decision: keep the pairing (it only lowers a
      verdict); the conflict note gives a pair against `NEAR_LIMIT_HOLD` its own reason (a held
      AI or edit tag: this run cannot rule the AI-labelled copy or the later edit out), for
      `ORIGIN_TRACED` and `TRACED_HOLD` alike. Rejected: pairing only with an AI-side hold (the
      hold would have to record which tag it stands for).
    - *No earliest copy left to cite* (B-252). When the outage leaves no earliest copy (a lone
      credited copy, or remaining copies that tie), the agent's citation of `/result/earliest`
      is refused without naming the failed credited row, so unless the agent cites that row the
      capture side is lost. Decision (a): the refusal's hint names each failed credited row that
      shows `TRACED_HOLD` (`/result/candidates/<i>`, its `M<n>`) and says to cite it. Rejected:
      (b) reading an uncited `TRACED_HOLD` at such a row (a capture-side tag would then count
      uncited).
14. **Three follow-ups of section 12** (decided by the maintainer on 2026-11-27 after PR #162, the
    recommended option each time; from the M6-22 re-audits; B-247, B-248, B-249). Each needs a
    record written by hand: none arises in a run that `intake.py` measures.
    1. *A record of a file that is not a subject file of the board* (B-247, pre-existing). Use case:
       an intake envelope written by hand whose inputs are the subject and another file under
       `input/` traces to the subject, so the other file's record carries `C2PA_CAPTURE` for
       `H:authentic` and, since section 12, keeps a contradiction at 20. Decision: EVIDENCE-RULES
       section 7's "a subject file of the envelope" reads as a subject file of the board
       (`board.subject.files`); a record of any other file gives no intake tag and signs no value.
    2. *A generative edit in another reading of the cited file* (B-248). Use case: two latest intake
       readings of one subject file, the cited one clean and an uncited one recording
       `C2PA_AI_EDIT` (a second, differing reading of the same bytes only comes from a hand-written
       record). The cited reading keeps a contradiction at 20 and, with a weak earlier copy, gives
       `OUT_OF_CONTEXT`, although the other reading would have clamped it. Decision: section 12.4
       (a)'s check (`C2PA_AI`, `C2PA_AI_EDIT`, `META_AI`, a reading without exiftool) reads every
       latest intake output of the run's readings of that subject file, not only the cited one.
    3. *The conflict note of a spared contradiction* (B-249, display). The note names such an item
       as the capture side (`against C2PA_CAPTURE (E1)`) while E1 shows no tag in `check`, `show` or
       the evidence table. Decision: the note says why, e.g. "E1 contradicts C1 with a signed value
       outside it, which counts as C2PA_CAPTURE"; the 8.1 step 1 note format gains that form.

    Each only clamps more or changes wording. Implemented by M6-24; Claude writes the EVIDENCE-RULES
    wording.
    4. *Four questions of the M6-24 review and audit* (decided by the maintainer on 2026-11-27, the
       recommended option each time). (a) *Every reading must pass*: a record signs a value only when
       every latest intake output's reading of the same bytes (the same sha256, under any path) would
       itself sign it: it is a reading the predicate reads of a subject file of the board, carries
       `C2PA_CAPTURE` for `H:authentic`, shows no AI side, was read with exiftool without an error, and
       signs values all outside the claim. Use cases (M6-24 audit): a second reading without a trusted
       signature, the same bytes recorded under `input/./<name>`, a reading made with other rule
       tables, and a reading that signs the claimed day each let a clean cited reading keep 20 and
       reach `OUT_OF_CONTEXT`. Rejected: keep the narrow check (AI side and exiftool, by path). (b) *The
       uncited reading keeps reading every file*: 14.1 applies to cited records; the conflict check's
       uncited reading of every latest intake output (8.1 step 1) keeps reading every file its
       envelope lists, as its tags only lower a verdict. Rejected: apply 14.1 there too (a
       hand-written AI record of another file would then stop no verdict). (c) *An unreadable reading*:
       while a latest intake output cannot be read as recorded (changed, missing, linked), no record
       signs a value (what it shows is unknown; the run is `UNVERIFIED` anyway by 8.3 step 0).
       Rejected: skip that output. (d) *A hand edit of the subject files* (`board.json`'s
       `subject.files` changed after `init`) is not detected by `check`; it needs a forger: backlog
       B-253, strict `[ARCH]` xfail. Each only clamps more.

## Consequences

- On the M6-05 data the projected verdicts reach the expected ones for all 8 items (with the procedure changes of
  M6-17 for R2 and R7, and the timeline fixes of M6-14 for R4 and R5); M6-12 checks it.
- New stated costs: a real edit confined to a small region at the border is read as an overlay (it still withholds
  nothing it withheld before as an `edited` row only through `LOCAL_EDIT`); a review page with one review lends its
  rating to every picture it shows (narrowed by section 11 (3) to a review of the page itself); a fact-checker's AI
  or edit rating decides at medium confidence alone, as its false-context rating already did; a device that signs
  long after capture would stretch a time claim's match (camera captures sign at once).
- Unchanged: G15 (an original with a colour shift stays `different`; matching after a tone fit stays off, M4-14);
  revisit with M7-01's benchmark if edits without a fact-check matter (B-240). G13: `/result/earliest` keeps the
  decision of 2026-11-13 (a flagged row may be the earliest copy).
- Section 10, stated cost: a picture that is AI-made and whose earliest copy says so gets no `AI_GENERATED` through
  `ORIGIN_AI` while any whole-subject copy's lookup failed, until `firstseen.py` runs again with the archive
  answering; `C2PA_AI` and the fact-check tags still decide alone. Before M6-14 one failed lookup was enough as
  well; M6-14's second lookup for mod_pagespeed names makes `unavailable` somewhat more frequent.
- Section 11, stated costs: a denial without a denial word ("Claims it was AI-generated are false") still gives
  `FACTCHECK_AI` or `FACTCHECK_EDIT`; so does a denial in another language of the ratings table, as `denials`
  holds English words only ("Faussement présenté comme généré par IA"; decided by the maintainer on 2026-11-26,
  for now); a real AI or edit rating that holds a denial word ("Incorrect: the image is
  AI-generated") gives no tag (the safe side); a page whose own review gives its `url` with another query or host
  spelling lends no rating to a body picture; a real edit at the border read as an overlay withholds
  `ORIGIN_TRACED` but never gives `LOCAL_EDIT`.
- Stated gap: the sweep of every latest timeline (8.1 step 1) reads `irr.firstseen/1` only, so an uncited
  `FACTCHECK_AI` or `FACTCHECK_EDIT` row does not join the conflict check (as an uncited `FACTCHECK_MATCH` row does not).

- Section 12, stated costs: an honest unsigned EXIF date or GPS position supports a time or
  place claim at strength 2 at most, so such a claim needs a second source (a page at 5 with it
  reaches ratio 10); a `match` or `firstseen` item never supports a time claim above 2; an item
  that contradicts a claim with a signed value outside it keeps its strength and, beside any
  contradicting gate item carrying `EARLIER_COPY`, `CONTEXT_CONTRA` or `FACTCHECK_MATCH`, can
  help reach `OUT_OF_CONTEXT` (the signed value is strong evidence against the claim); a board
  started before M6-22 with an item the new clamp lowers fails `check` with `STRENGTH_UNCLAMPED`
  (withdraw the item and add it again).

## Approved wording

The EVIDENCE-RULES wording below was approved word for word by the maintainer on 2026-11-25; the implementing
tasks copy it.

### Wording R-1 (G3, M6-18): an overlay at the border is no edit

**ADR-0030 "Rule decisions from M6-05"**, section 1. Context: R2, an earlier copy that is a broadcaster's social card
(a logo in a corner) was `edited` and decided nothing.

`match.py` (ADR-0016 section 1 amended): a pair that would be `edited` whose differing blocks all lie in one connected
region that touches the picture's border and covers at most 5 % of the overlap is classed `near_duplicate`, with
`overlay: true` and the region's box on the row. The overlay test is decided before the near-limit tests of ADR-0030 section 5; a row near a limit by
the existing flags (within 1.5 dB of a PSNR limit, 0.2 points of the region minimum, the tone-mapped fallback) is never
re-classed.

EVIDENCE-RULES, the `NEAR_DUP` row, appended: "A `near_duplicate` row with `overlay: true` (a difference confined to
one region at the border, at most 5 % of the overlap: a logo, a caption bar, a watermark; ADR-0030 section 1) counts
like any `NEAR_DUP` class."
EVIDENCE-RULES, the `LOCAL_EDIT` row, appended to the conditions: "and the candidate is not a row with `overlay:
true` (a border overlay is a publisher's mark, not an edit of the scene; ADR-0030 section 1)".

### Wording R-2 (G4, M6-18): a review's own picture

**ADR-0030 section 2** (amends ADR-0026 section 6). Context: R3, M5-07 (3 of 8): the subject was shown in the
review's body, while the lead picture was the fact-checker's stamped card.

EVIDENCE-RULES, the `FACTCHECK_MATCH` row: "or, when R names none, a lead picture of the page (`og:image`,
`twitter:image`)" becomes "or, when R names none, a lead picture of the page (`og:image`, `twitter:image`) or any
other picture the page shows (a page picture with basis `listed` or `engine`), the latter only when the page carries
exactly one review or all its reviews fall in one rating class (ADR-0030 section 2)".

### Wording R-3 (G27, M6-18): fact-check ratings of AI and of edits

**ADR-0030 section 3** (amends ADR-0026 section 6 and 8.1 steps 2-3). Context: R4, R5, R6: a listed fact-checker's
review shows the subject and rates it AI-made or altered; no gate read it.

EVIDENCE-RULES, two new rows after `FACTCHECK_MATCH`:
- "`FACTCHECK_AI` | `irr.match/1` (pointer `/result/candidates/<i>`) | every condition of `FACTCHECK_MATCH` (as
  amended by ADR-0030 section 2), except that R's rating is in the class `ai_generated` and the excluding classes
  are `false_context`, `altered`, `satire`, `mixed`, `true` and `ambiguous`; it supports `H:ai_generated` only |
  M6"
- "`FACTCHECK_EDIT` | `irr.match/1` (pointer `/result/candidates/<i>`) | every condition of `FACTCHECK_MATCH` (as
  amended by ADR-0030 section 2), except that R's rating is in the class `altered` and the excluding classes are
  `false_context`, `ai_generated`, `satire`, `mixed`, `true` and `ambiguous`; it supports `H:manipulated` only |
  M6"

8.1 step 2, first bullet: "`C2PA_AI`, or" becomes "`C2PA_AI` or `FACTCHECK_AI`, or".
8.1 step 3: "carries `LOCAL_EDIT` or `C2PA_AI_EDIT`" becomes "carries `LOCAL_EDIT`, `C2PA_AI_EDIT` or
`FACTCHECK_EDIT`".
Conflict pairs (8.1 step 1): `C2PA_CAPTURE` and `ORIGIN_TRACED` against `FACTCHECK_AI` as against `ORIGIN_AI`;
`C2PA_CAPTURE` against `FACTCHECK_EDIT` as against `LOCAL_EDIT`.
"What a contradiction rests on" gains the same note form for `FACTCHECK_AI` and `FACTCHECK_EDIT`.
`data/factcheck-ratings.json`: "Made With AI", "AI Plane Fire", "AI-Doctored" in `ai_generated`; "Altered Image" in
`altered`; "Old Photo" in `false_context` (the labels met in M6-05).
Confidence (8.4): unchanged (one review is one origin: medium; with a second origin's gate item, high).

### Wording R-4 (G17, M6-19): a frame of a video, not only a keyframe

**ADR-0030 section 4** (amends ADR-0023 section 3.9). Context: R7, a 2015 news page shows a frame of the video
between two keyframes (`no_keyframe_near`).

`match.py`: for a video subject, a candidate that matches no keyframe is compared with frames sampled around the
keyframe nearest to it by perceptual hash (every 0.25 s within 2 s, at most 17 frames); the best is kept with its
time (`frame_time_s`, `keyframe: null`, `sampled_from` the keyframe index). Same thresholds and flags as a
keyframe.
EVIDENCE-RULES, the `EARLIER_COPY` row: "a candidate matching one keyframe of a video counts" becomes "a candidate
matching one frame of a video counts (a keyframe, or a frame `match.py` sampled near one; ADR-0030 section 4)".

### Wording R-5 (G22, M6-19): alignment stability

**ADR-0030 section 5** (amends ADR-0023 section 4.3). Context: the Linux replay of R1, a deciding row `crop` on
Windows and `edited` on Linux, unflagged.

`match.py`: after RANSAC, the transform is refined by a least-squares fit on the inliers (deterministic), and the
classes are decided on the refined transform.
EVIDENCE-RULES, "Rows near a limit", the sentence "its class was decided within 1.5 dB of a PSNR limit or 0.2
points of the region minimum, or by the tone-mapped fallback" gains: ", or it is an `edited` row that is not an overlay
row (its difference does not touch the border; ADR-0030 section 1) whose differing blocks cover at most 1.5 % of the overlap while the PSNR outside them meets its copy class's limit (a residual of
the alignment can cross the `edited` limit on another build; ADR-0030 section 5)".

### Wording R-6 (G21, G24, M6-20): the signature time of a camera capture

**ADR-0030 section 6** (amends ADR-0013 section 4 and ADR-0017). Context: R8, a `Trusted` Pixel capture whose
manifest signs no capture time; its signature time is the moment of capture.

EVIDENCE-RULES, "Claim-value match" of `C2PA_CAPTURE` for a time claim: after "(each `c2pa.created` action's `when`,
and the EXIF assertion's `DateTimeOriginal` with `OffsetTimeOriginal`)" add: "; when the active manifest signs no
capture time, its signature time (`signature_time`, the time the signer put on the claim signature) stands in for
it, as an upper bound of the capture: the claim's `[start, end]` must contain it. This holds only for the active
manifest of a capture as `C2PA_CAPTURE` defines it (a `c2pa.created` action with a capture source type and no
`parentOf` ingredient); a manifest with ingredients or edits gets no time match from its signature time (ADR-0030
section 6)".
Place claims: unchanged (no signed GPS, no `C2PA_CAPTURE` for the place).

### Wording R-7 (G5, B-228, M6-20): strength clamps and the floor

**ADR-0030 section 7** (amends ADR-0007 and ADR-0008, resolves B-019/B-228). Context: R3, R6, R8 strengths above
what the cited file shows; `nextafter(1, 2)` as a gate item.

EVIDENCE-RULES 8.0: "and a strength above 1" becomes "and a strength of at least 1.5"; "on items of strength 1"
becomes "on items of strength below 1.5"; the last sentence becomes "An item of strength below 1.5 is neither a
gate, nor an independent origin, nor corroboration (ADR-0030 section 7; strength 1 adds no weight, ln 1 = 0)."
EVIDENCE-RULES section 4, after "Strength above the kind's cap is clamped": "Two more clamps, to 2, reported as
`STRENGTH_CLAMPED` with the reason (ADR-0030 section 7): an item of family `match` or `firstseen` whose target is
a time claim and that carries neither `EARLIER_COPY` nor `FACTCHECK_MATCH` (its row shows no earlier existence
and no review of the claim); an item of family `c2pa` whose target is a time or place claim and that
carries no `C2PA_CAPTURE` for it (the claim's value is not signed)."

### Wording R-8 (G26, M6-15): a withdrawn evidence item

**ADR-0030 section 8** (amends ADR-0011). Context: keyed R5 and R8, agents restarted the run because a wrong item
could not be taken back.

EVIDENCE-RULES section 3, new paragraph: "**Withdrawn items** (ADR-0030 section 8). `board.py evidence withdraw`
marks an item withdrawn with a reason and a time; the item stays in `board.json` and the ledger, and the report lists
it under "Withdrawn". A withdrawn item adds no score, satisfies no gate, is no origin and no corroboration. Its tags
still count in the conflict check (8.1 step 1), and a timeline it cites still withholds `AUTHENTIC` (8.3 step 5):
withdrawing never hides a conflict or an earlier copy. A withdrawn item cannot be withdrawn again or superseded."

### Wording R-9 (section 10, M6-21): an outage never eases an AI verdict

The rule (option (a)) was decided by the maintainer on 2026-11-25, and the wording below was approved word for word
by the maintainer on 2026-11-25 (after PR #147): a maintainer-role session may merge the M6-21 PR when the merged
EVIDENCE-RULES wording equals it, as for R-1 to R-8.

EVIDENCE-RULES section 7, `ORIGIN_AI` row, after "kept for a video subject (B-127);": "never while a whole-subject
candidate of the record (one that may be the earliest copy: `identical`, `recompressed`, `resized`, `crop` with
`covers_subject`, or a flagged `different` row) is `unavailable`: its date is unknown, so it may be the earliest
copy, as for `ORIGIN_TRACED` (B-138 a; ADR-0030 section 10);"

EVIDENCE-RULES section 7, `NEAR_LIMIT_HOLD` row, after the amendment A5 clause ("... amendment A5, B-195)"): ", or a
record whose earliest copy carries an AI statement while a whole-subject candidate's archive lookup failed (the
`ORIGIN_AI` withheld by ADR-0030 section 10)"

EVIDENCE-RULES section 9, new invariant after I14d: "**I14e** (M6-21) An archive lookup that failed never makes
`AI_GENERATED` easier to reach: while a whole-subject candidate of a timeline is `unavailable`, its
`/result/earliest` gives no `ORIGIN_AI`, and shows `NEAR_LIMIT_HOLD` when the earliest copy carries an AI statement
(ADR-0030 section 10)."

### Wording R-10 (section 11, M6-18 follow-up): overlay rows, denials, the page's own review

The rules were decided by the maintainer on 2026-11-26 (after PR #154, with a second round on items 2 and 3); the
wording below was approved word for word by the maintainer on 2026-11-26 (PR #155). Each item gives the text that
is added (in quotes) and where.

EVIDENCE-RULES section 7, `ORIGIN_TRACED` row:
- "no `edited` candidate has an `archived_at`" becomes "no `edited` candidate and no row with `overlay: true` has an
  `archived_at`";
- "and no `edited` or whole-subject candidate is `unavailable`" becomes "and no `edited` candidate, row with
  `overlay: true` or whole-subject candidate is `unavailable`";
- "ADR-0023 sections 3.2, 3.3, 3.9, 3.10)." becomes "ADR-0023 sections 3.2, 3.3, 3.9, 3.10; an overlay row
  withholds the tag as it did while classed `edited`, ADR-0030 section 11)."

EVIDENCE-RULES section 7, `FACTCHECK_MATCH` row, after "fall in one rating class (ADR-0030 section 2)": "and R's own
`url` is the page's final URL, both compared after `tie_url` with the fragment dropped and repeated and trailing
slashes in the path merged (a review of another article of the same fact-checker lends its rating to no picture but
the ones it names or the page's lead pictures; ADR-0030 section 11)".

EVIDENCE-RULES section 7, `FACTCHECK_AI` row, after "it supports `H:ai_generated` only": "; a rating that would be
`ai_generated` and also holds a word of the table's `denials` ("wrongly", "mislabelled", "unfounded", ...) is
`ambiguous` (a denial of the AI origin; ADR-0030 section 11)".

EVIDENCE-RULES section 7, `FACTCHECK_EDIT` row, after "it supports `H:manipulated` only": "; a rating that would be
`altered` and also holds a word of the table's `denials` ("wrongly", "mislabelled", "unfounded", ...) is `ambiguous`
(a denial of the edit; ADR-0030 section 11)".

EVIDENCE-RULES section 7, "Rows near a limit": "an `edited` candidate withholds `ORIGIN_TRACED`" becomes "an
`edited` candidate or an overlay row withholds `ORIGIN_TRACED`".

EVIDENCE-RULES section 9, I14b: "`ORIGIN_TRACED` is never given while an `edited` or whole-subject candidate is
`unavailable` or an `edited` candidate was archived no later than the earliest copy," becomes "`ORIGIN_TRACED` is
never given while an `edited` candidate, an overlay row or a whole-subject candidate is `unavailable` or an `edited`
candidate or an overlay row was archived no later than the earliest copy (ADR-0030 section 11),".

EVIDENCE-RULES section 9, I25: "only when the page carries one review or all its reviews fall in one rating class;"
becomes "only when the page carries one review or all its reviews fall in one rating class and the review's own
`url` is the page's final URL (ADR-0030 section 11); a rating of class `ai_generated` or `altered` that holds a
denial word gives neither `FACTCHECK_AI` nor `FACTCHECK_EDIT`;".

The denial words themselves are data (`data/factcheck-ratings.json` version 3, `denials`).

### Wording R-11 (section 12, M6-22): the clamps by direction and for every intake citation

**Approved word for word by the maintainer on 2026-11-27** (after PR #159; the rule was decided
the same day). It
replaces the clamp sentence of wording R-7 in EVIDENCE-RULES section 3 ("Two more clamps, to 2,
... (the claim's value is not signed)."); the rest of R-7 (the floor of 8.0) is unchanged.

EVIDENCE-RULES section 3, after "Strength above the kind's cap is **clamped** and the clamp is
reported; the requested value is kept as `strength_requested`.":

"Two more clamps, to 2, reported as `STRENGTH_CLAMPED` with the reason (ADR-0030 sections 7 and
12). Each spares an item only when its cited record shows the claim's value in the item's own
direction. (1) An item of family `match` or `firstseen` whose target is a time claim, unless it
contradicts the claim and carries `EARLIER_COPY` or `FACTCHECK_MATCH` (its row shows an earlier
existence or a review of the claim, which only contradict it). (2) An item of any kind or family
that cites an `irr.intake/1` record and whose target is a time or place claim, unless it supports
the claim and carries `C2PA_CAPTURE` for it (the record signs a value that matches the claim), or
it contradicts the claim, carries no `C2PA_CAPTURE` for it, and the record signs a value of the
claim's kind (a signed value outside the claim). A record signs a value of a claim's kind when
the cited file would carry `C2PA_CAPTURE` for `H:authentic` and its active manifest signs, for a
time claim, a capture time with a valid RFC 3339 zone or, under the claim-value match of section
7, a signature time that stands in for one, and, for a place claim with coordinates, a GPS
position. A time or GPS position that the manifest does not sign (EXIF or XMP of the file) is
never a signed value, whatever family cites it."

EVIDENCE-RULES section 9, the `STRENGTH_UNCLAMPED` violation: "a clamp of section 4" becomes "a
clamp of section 3"; the warnings' "the clamp of ADR-0030 section 7" becomes "a clamp of ADR-0030
sections 7 and 12".

### Wording R-11b (section 12.4, M6-22): three amendments of R-11

**Approved by the maintainer on 2026-11-27** (after the M6-22 evidence-auditor). Three edits of
the R-11 text in EVIDENCE-RULES section 3:

1. "cites an `irr.intake/1` record" becomes "cites a record of the intake group (`irr.intake/1`,
   `irr.keyframes/1`)".
2. ", or it contradicts the claim, carries no `C2PA_CAPTURE` for it, and the record signs a value
   of the claim's kind (a signed value outside the claim)" becomes ", or it contradicts the claim
   and the record signs a value of the claim's kind, every one outside the claim (a signature
   time standing in for a capture time counts only when it lies before the claim's start: it
   bounds the capture from above)".
3. "A record signs a value of a claim's kind when the cited file would carry `C2PA_CAPTURE` for
   `H:authentic`" gains ", carries none of `C2PA_AI`, `C2PA_AI_EDIT` and `META_AI`, and was read
   with exiftool".

### Wording R-11c (section 12.5, M6-22): the conflict check and two more cases

**Approved by the maintainer on 2026-11-27** (after the M6-22 re-audit).

1. EVIDENCE-RULES 8.1 step 1, after "and `FACTCHECK_EDIT` the pair `LOCAL_EDIT` forms (ADR-0030
   section 3).": "A contradicting item that clamp (2) of section 3 spares counts as showing
   `C2PA_CAPTURE` in the conflict check (ADR-0030 section 12)."
2. EVIDENCE-RULES section 3, clamp (2), after "(... it bounds the capture from above)": "; on a
   board with more than one subject file no contradicting item is spared".
3. EVIDENCE-RULES section 3: "and was read with exiftool" becomes "and was read with exiftool
   without an error (no note that its tags may be incomplete)".
