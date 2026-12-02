# Case studies

Four real items, each with a published fact-check, checked end to end by an agent that had only
the installed skill. They come from the end-to-end validation of November 2026 (M6-05) and its
re-validation after the fixes (M6-12); the runs are summarised in
[`VALIDATION.md`](VALIDATION.md#m6-agent-integration-closed-2026-11-30).

How the runs were made: one fresh Claude Code session per run, on Windows 11, given the file and
a prompt written from the post. The maintainer answered the skill's one question (upload, the
Google check, the agent's own browser) with yes. Each item ran once without any API key and once
with the Fact Check Tools key; no reverse-search API key was available.

What these items are not: a measure. They shaped the fixes that followed them, so they show how
the skill reaches or misses a verdict, not how often. The measure is the benchmark on held-out
items ([`BENCHMARK.md`](BENCHMARK.md)). No media is reproduced here: each item links its review.

## Contents

- [Summary](#summary)
- [1. A train derailment photo shared with a new date](#1-a-train-derailment-photo-shared-with-a-new-date)
- [2. A picture of a burning plane after a cartel leader's death](#2-a-picture-of-a-burning-plane-after-a-cartel-leaders-death)
- [3. A picture shared as an original news-agency photo](#3-a-picture-shared-as-an-original-news-agency-photo)
- [4. A video shared as footage of US strikes in Iran](#4-a-video-shared-as-footage-of-us-strikes-in-iran)

## Summary

| Item | Kind | Expected verdict (from the fact-check) | First runs (no key; Fact Check key) | After the fixes |
|---|---|---|---|---|
| 1 | out of context | `OUT_OF_CONTEXT` | `UNVERIFIED`; `OUT_OF_CONTEXT` (high) | `OUT_OF_CONTEXT` (high), live run |
| 2 | AI-generated | `AI_GENERATED` | `AI_GENERATED` (medium); `UNVERIFIED` | `AI_GENERATED` (medium), live run |
| 3 | edited | `MANIPULATED` | `UNVERIFIED`; `UNVERIFIED` | `MANIPULATED` (medium), recorded runs re-measured offline |
| 4 | video | `OUT_OF_CONTEXT` | `UNVERIFIED`; `UNVERIFIED` | `UNVERIFIED`, live run (a miss) |

No run gave a verdict that contradicts its fact-check.

## 1. A train derailment photo shared with a new date

- **Claim:** the photo shows a train that derailed near Toledo on 28 October 2026 (post in
  Spanish, Spain).
- **Fact-check:** [Maldita](https://maldita.es/desinfo/20261028/imagen-muestra-un-el-tren-descarrilado-en-toledo-el-28-de-octubre-de-2026/),
  28 October 2026, rated "Falso".
- **What the skill found** (the live run after the fixes): copies of the same picture on two
  independent news sites, both archived on 19 January 2026, nine months before the claimed day.
  One of them carries a broadcaster's logo at the border of the picture.
- **Verdict:** `OUT_OF_CONTEXT` (high): two earlier copies from two origins.
- **How it got there:** the first run without keys stopped its search on the broadcaster's
  logo-branded copy, which the pixel comparison classed as edited, so it could not decide, and
  ended `UNVERIFIED`. In the run with the Fact Check key, Bing found no copy, so Google Lens ran
  and found two January 2026 copies on two sites: `OUT_OF_CONTEXT` (high). Two fixes followed:
  the search goes on past a copy that cannot decide, and a logo at the picture's border is no
  edit. The live run after them reached `OUT_OF_CONTEXT` (high) without a reverse-search key.

## 2. A picture of a burning plane after a cartel leader's death

- **Claim:** the picture shows an aircraft on fire after the killing of a cartel leader in
  Mexico, February 2026 (post in English).
- **Fact-check:** [Lead Stories](https://leadstories.com/hoax-alert/2026/02/fact-check-plane-fire-picture-after-cartel-leader-killing-is-ai-generated.html),
  22 February 2026: the picture is AI-generated.
- **What the skill found:** the review's own identical copy, which is also the earliest archived
  copy, on a page that states the picture was made with AI and rates it so; and a second
  fact-checker's copy as an independent origin. No detector decided anything.
- **Verdict:** `AI_GENERATED` (medium).
- **How it got there:** the first run without keys reached the verdict. The run with the key
  found the same copy under a renamed address that lost its archive date, and ended
  `UNVERIFIED`; reading such names was fixed, and the re-measured run (its timeline fetched again
  and the copies cited on the AI hypothesis) gives `AI_GENERATED` (high).
  The live run after the fixes reached `AI_GENERATED` (medium).

## 3. A picture shared as an original news-agency photo

- **Claim:** the picture is an original AP News photo of a US president (post in English).
- **Fact-check:** [Lead Stories](https://leadstories.com/hoax-alert/2026/05/fact-check-its-an-edited-image-of-trump-not-original-ap-news-photo-showing-how-he-really-looked.html),
  18 May 2026, rated "Altered Image".
- **What the skill found:** the agency original, aligned with the shared picture but in shifted
  colours, so the pixel comparison could not locate the edit (16.9 dB in one run, 19.1 dB in
  the other); and the review's own copy of the picture with its "altered" rating.
- **Verdict:** `MANIPULATED` (medium), from the review's rated copy.
- **How it got there:** both first runs ended `UNVERIFIED`: a review's copy counted only for a
  context claim, not for an edit. Since the fix, a review's own copy with an "altered" or
  "AI-generated" rating counts for that finding. The verdict comes from the recorded runs
  re-measured offline after the fix (in the keyed run, through an item the re-measure added: the
  agent's own item had a strength too low to decide); no live run was repeated for this item. The edit itself is
  still not located against the colour-shifted original ([`LIMITATIONS.md`](LIMITATIONS.md)).

## 4. A video shared as footage of US strikes in Iran

- **Claim:** the video shows recent US strikes in Iran (post in English).
- **Fact-check:** [PolitiFact](https://politifact.com/article/2026/mar/02/these-videos-dont-show-us-strikes-in-iran-and-coun/),
  2 March 2026: the video is older footage.
- **What the skill found:** a 2015 news page with a still of the same footage, but in another
  rendition (a square still against the circulating vertical re-encode). Compared with frames
  sampled across the whole video, it aligns only at 18-24 dB, below the limits for a copy. Other
  pages showed a composite of three panels or other stills that did not align. One
  fact-checker's review of the same post refused automated fetching (HTTP 403), so its rating
  could not count.
- **Verdict:** `UNVERIFIED`, a miss: the review shows the video is older than claimed.
- **What would settle it:** a copy of the same rendition archived before the claim, or a review
  page that shows a clean frame of it ([`LIMITATIONS.md`](LIMITATIONS.md)).
