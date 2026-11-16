# M5-03: `factcheck.py` (search links, Fact Check Tools API), ClaimReview markup in `fetch.py`, the fact-checker and rating tables

- Status: awaiting-maintainer (implemented; the PR changes `docs/EVIDENCE-RULES.md` sections 4 and 5)
- Tags: none (changes `docs/EVIDENCE-RULES.md` sections 4 and 5: the PR waits for the maintainer)
- Depends on: M5-00
- Read first: `docs/decisions/0026-context-and-factcheck-gates.md` sections 6 and 7;
  `docs/SCRIPT-CONTRACT.md` (section 6, exit 4 for a refusal by policy); `docs/DATA-SOURCES.md`
  (Fact Check Tools, fact-checker sites, the upload policy paragraph);
  `skills/is-it-really-real/scripts/revsearch.py` (links mode, API mode with a key from the
  environment, candidate records and `K<n>` ids), `fetch.py` (`--candidates`, page pictures,
  `PageFacts`, `image_urls`), `irr_common/visible_text.py`, `irr_common/fetch_model.py`,
  `irr_common/origin.py`, `data/attribution-rules.json` (a closed rule table with a hash)

## Goal

The agent can find existing fact-checks from publishers worldwide and fetch them so that
`match.py` can compare their pictures with the subject. `factcheck.py links` gives search links
without any key; `factcheck.py api` (with `IRR_FACTCHECK_API_KEY`) lists reviews from Google's
ClaimReview index by text, or by the public URL of a copy an engine already found. `fetch.py`
takes those review URLs as page candidates and reads the ClaimReview markup and the lead picture
the publisher's page states. Two dated tables, the fact-checkers (IFCN signatories, all regions)
and the rating classes (several languages), serve M5-04's predicate.

## Deliverables

- `skills/is-it-really-real/scripts/factcheck.py` (PEP 723), subcommands `links` and `api`;
  `irr_common/factcheck_model.py` (`irr.factcheck/1`); `irr_common/engines/factchecktools.py`;
  `irr_common/factcheck_rules.py` (`classify_rating`, `publisher_for(url)`), shared with M5-04.
- `data/factcheckers.json`, built by `scripts/dev/refresh_factcheckers.py` (tests on a trimmed
  recorded answer):
  - source: the IFCN signatories API (`/api/organization/signatories`, the URL the signatories
    page's script names; `docs/dev/DEV-SETUP.md`); statuses `Verified Signatory` and
    `In Renewal` only; the script's test fixture is a trimmed answer that keeps only the fields
    the script reads, with every person's name replaced by a placeholder (`Person 1`, ...) and
    assessor objects and ids dropped (a test checks every `organization_owner.name` in the
    fixture is a placeholder);
  - per publisher: `name`, `status`, `domains` (registrable domains), `languages`; **no personal
    names** (the answer's `organization_owner.name`, assessor names and ids are dropped);
  - `domains` come from `organization_owner.website` (its registrable domain; a value without a
    scheme, such as `www.efectococuyo.com`, is read as `https://`, case-folded), plus the curated
    map `scripts/dev/factchecker-review-domains.json` for publishers whose reviews appear on
    another domain than the IFCN website, each entry with a review URL that shows it: at least
    Reuters (IFCN website `reutersagency.com`, reviews on `reuters.com`) and AP Fact Check
    (`ap.org`, reviews on `apnews.com`); the script prints every publisher whose website domain
    does not contain a word of its name, for the maintainer to check at the next refresh;
  - a domain on a shared host (registrable domain in the public suffix list's private section,
    or one of `blogspot.com`, `wordpress.com`, `medium.com`, `substack.com`, `github.io`,
    `facebook.com`, `instagram.com`, `x.com`, `twitter.com`, `youtube.com`, `t.me`) is kept as the
    exact host name, never as the registrable domain, so other sites on that host are not
    "listed"; a website on a social or publishing platform (`facebook.com`, `instagram.com`,
    `x.com`, `twitter.com`, `youtube.com`, `t.me`, `medium.com`, `substack.com`) is dropped and
    printed, since even its exact host would list the whole platform (no listed publisher used
    one on 2026-11-13).
- `data/factcheck-sites.json`: the publishers `links` searches, a curated subset of
  `data/factcheckers.json` covering every region (each entry must be a listed publisher; test):
  AFP Fact Check, Reuters, AP Fact Check, Full Fact, Snopes, PolitiFact, FactCheck.org, Lead
  Stories, AAP FactCheck, Africa Check, dpa, CORRECTIV, EFE Verifica, Newtral, Maldita.es,
  Chequeado, Aos Fatos, Agência Lupa, BOOM, Newschecker, Rappler, Pagella Politica, Facta,
  Demagog (Poland), StopFake, Vox Ukraine (statuses as read on 2026-11-13; one dropped by a later
  refresh is removed with it). Each entry: `name`, `domain`, `languages`.
- `data/factcheck-ratings.json`: rating classes over normalised text (`textnorm.normalize_text`,
  whole-word or whole-phrase patterns), `false_context` and the excluding classes `altered`,
  `ai_generated`, `satire`, `mixed`, `true`, `ambiguous`; an excluding match wins. Seed patterns
  per language (the task adds every rating string its fixtures show, each with a test):
  - en: `false_context`: false, mostly false, misleading, out of context, missing context, lacks
    context, miscaptioned, wrong context, old photo, old image, old video, outdated; `altered`:
    altered, digitally altered, doctored, edited, manipulated image, photoshopped;
    `ai_generated`: ai-generated, generated by ai, deepfake, synthetic; `satire`: satire,
    parody; `mixed`: mixture, mixed, half true, partly false; `true`: true, correct, accurate,
    correct attribution; `ambiguous`: fake, fake news.
  - es: falso, engañoso, sin contexto, fuera de contexto, foto antigua, video antiguo; excluding:
    alterado, manipulado (`altered`), generado por ia (`ai_generated`), sátira, verdadero.
  - fr: faux, trompeur, hors contexte, sorti de son contexte, photo ancienne; excluding: retouché,
    modifié, généré par ia, satire, vrai.
  - de: falsch, irreführend, aus dem zusammenhang gerissen, fehlender kontext, altes foto;
    excluding: manipuliert, bearbeitet, ki-generiert, satire, richtig.
  - pt: falso, enganoso, fora de contexto, sem contexto, foto antiga; excluding: adulterado,
    montagem, gerado por ia, sátira, verdadeiro.
  - uk: неправда, старе фото, старе відео, вирвано з контексту; excluding: змонтовано,
    згенеровано ші, сатира, правда; `ambiguous`: фейк, маніпуляція.
  - Negation and authenticity tokens in any language are `ambiguous` (so a sentence rating that
    denies a false context gives no tag): not, isn't, no, never, real, genuine, authentic, no es,
    n'est pas, nicht, não, не, ні, справжн*.
- `fetch.py` and `irr_common/visible_text.py`, additive fields of page items:
  - `claim_reviews` (at most 5): ClaimReview JSON-LD (a top-level object, a list or `@graph`;
    `@type` `ClaimReview` or a list containing it): `url`, `date_published`, `claim_reviewed`
    (untrusted, at most 500 characters), `rating` (`alternate_name`, `name`, `rating_value`,
    `best_rating`, `worst_rating`; untrusted, cleaned as other page text), `author` (`name`,
    `url`; untrusted), `image_urls` (from ClaimReview `image` and `itemReviewed.appearance`, each
    a string URL, an `ImageObject` (its `contentUrl`, else `url`) or a list of these;
    `appearance` counts only when it is an `ImageObject`; resolved like `<img src>`); a review
    without `url` is kept with `url` null;
  - `lead_image_urls`: the page's `og:image` and `twitter:image` URLs, resolved, in that order.
- `fetch.py --candidates` also takes an `irr.factcheck/1` output: each review URL becomes a
  page-only candidate with id `K<n>` in review order (`CandidateRef.revsearch_sha256` is the
  factcheck record's sha256, `engine` false), so page pictures are fetched (ADR-0020).
- `doctor.py`: `IRR_FACTCHECK_API_KEY` in the API-key line.
- Recorded responses under `tests/fixtures/http/factcheck/`, each trimmed to what the tests read
  (the `<head>`, the JSON-LD blocks, the picture URLs; no article body, no image bytes; source
  URL and date in the fixture README, per `tests/fixtures/http/README.md`, "Recording"); the
  pictures they name are served in tests by synthetic images, as the M3 fetch tests do:
  - recorded live: Full Fact's review of M3-08 C1 (rating sentence) and Snopes' review of C3
    ("Mixture"), whose hosts the environment allows;
  - written from the real markup shapes, marked as written (as the TinEye fixtures are): one
    review page each in Spanish, French, German, Portuguese and Ukrainian with the seed ratings,
    and a Reuters page on `reuters.com` (review-domain map); M5-07 records real pages of other
    publishers and adds their rating strings;
  - API answers written from the discovery document's schema, and the 403 ("Method doesn't allow
    unregistered callers") and 400 (`API_KEY_INVALID`) error answers written from the error
    format observed in M5-00, all marked as written. This task makes **no request to
    `factchecktools.googleapis.com`** at all: a key saved as a network secret is injected into
    every request to that host, so even a "keyless" call could carry the maintainer's key
    (`CLAUDE.md` rule 5, `docs/dev/WORKFLOW.md`, "API keys"). Live API tests are marked `live`,
    and M5-07 records real answers.
- Docs: `docs/ARCHITECTURE.md` (inventory, `factcheck/` in the run directory, the `irr.fetch/1`
  fields), `docs/DATA-SOURCES.md` (rows verified, the upload policy paragraph: what `api` sends),
  `docs/EVIDENCE-RULES.md` section 4 (`irr.factcheck/1` is not quotable, as `irr.revsearch/1`;
  I13) and section 5 (its origin: a resolver by review URL domain; never a gate source).

## Interface

```
factcheck.py links --run RUN [--query TEXT] [--language CODE]
factcheck.py api   --run RUN (--query TEXT | --image-url URL) [--language CODE] [--max-age-days N]
                   [--limit N] [--offline] [--out PATH]
```

- `links`: the query defaults to the first 12 words of the subject's claimed context (untrusted
  text, cleaned); prints and records the Fact Check Explorer link
  (`https://toolbox.google.com/factcheck/explorer/search/<query>;hl=<language>`; the form is
  confirmed by one click in M5-07, since `toolbox.google.com` is not reachable from the session)
  and a `site:<domain> <query>` search link (Bing) per entry of `data/factcheck-sites.json` whose
  languages include `--language` (all entries without it). No network.
- `api`: the key only from `IRR_FACTCHECK_API_KEY` (never an argument; missing: exit 3 with the
  hint to use `links`). The value `proxy` means "send no key header: the cloud environment's
  network secret adds it" (checked on 2026-11-13 in a maintainer session: a call without any key
  header answered 200 through the `irr-dev` proxy; whether the proxy replaces a header value the
  client sends was not checked, so the script sends none). Any other value is sent in the
  `X-goog-api-key` header (accepted by the API: a test call on
  2026-11-13 gave the same `API_KEY_INVALID` answer as the `key` parameter; a header keeps the key
  out of URLs, logs and cache keys); `GET
  https://factchecktools.googleapis.com/v1alpha1/claims:search` with `query`, `languageCode`,
  `maxAgeDays`, `pageSize`, or `claims:imageSearch` with `imageUri`, `languageCode`, `pageSize`
  (the discovery document lists no `maxAgeDays` for image search: `--max-age-days` with
  `--image-url` is exit 2); `pageSize` is `--limit` (default 20, at most 50), following
  `nextPageToken`. 403 and 400 `API_KEY_INVALID`: exit 3 "refused the key"; 429: exit 3.
- `--image-url` (privacy, ADR-0026 section 7): only the image URL (requested or final) of a
  `NEAR_DUP`-class row, not near a limit, of a recorded `irr.match/1` output of this run, whose
  picture an engine found (row basis `engine`) or a fetched page lists (basis `listed`). Any
  other URL, an imported candidate, a `fetch.py --url` item or the subject is exit 4 (refused by
  policy): such URLs can be private or signed links to the subject itself, which only
  `revsearch.py --allow-upload` may send.
- Result (`irr.factcheck/1`, `factcheck/factcheck-<sha8 of the request without the key>.json`):
  `mode` (`links` or `api`), `query` or `image_url`, `links` (links mode), and `reviews` (API
  mode), each with `claim_text`, `claimant`, `claim_date`, `publisher_name`, `publisher_site`,
  `url`, `title`, `textual_rating`, `review_date`, `language` (all external text untrusted), and
  `listed_publisher` (display only). `tools.factcheckers_sha256`.
- Stdout summary: up to 10 reviews (publisher, rating, date, URL), then "Fetch the review pages
  (fetch.py --candidates <this file>) and compare their pictures (match.py): a review counts
  only when its page shows the picture (ADR-0026)."

## Acceptance criteria

0. Every path of this task works without `IRR_FACTCHECK_API_KEY` (the default); the keyed path is
   optional and tested only offline.
1. `links` without a key or network prints the Explorer link and one `site:` link per selected
   site; the query is cleaned untrusted text; the record has no `reviews`.
2. `api` without `IRR_FACTCHECK_API_KEY` is exit 3 naming the variable and `links`; the key never
   appears in the envelope, a URL, the cache key, stdout or logs (B-007; a dummy key in tests);
   with the value `proxy` the request carries no `X-goog-api-key` header (test on the recorded
   request).
3. `api --image-url` accepts only an `engine` or `listed` `NEAR_DUP`-class, not-near-limit row's
   image URL of a recorded match output of this run; an imported candidate's URL, a
   `fetch.py --url` item's URL, the subject's path and an arbitrary URL are exit 4.
4. The written API answers parse into `reviews` with every field; paging stops at `--limit`;
   offline replay is byte-identical; an all-miss offline run is exit 3; the recorded 403 and 400
   answers are exit 3 "refused the key".
5. `fetch.py` reads the Full Fact fixture's ClaimReview (`rating.alternate_name` "This is an old
   photo. It shows Palestinians celebrating a ceasefire in May 2021.", date 2025-01-21) and its
   `lead_image_urls` (its `og:image`), and Snopes' (`Mixture`); markup in `@graph`, a list, a
   nested `itemReviewed`, and malformed JSON-LD (ignored, noted) are covered; at most 5 reviews;
   text cleaned and bounded.
6. `fetch.py --candidates <irr.factcheck/1>` fetches each review URL as a page-only candidate with
   its page pictures and the ids of the Interface.
7. `data/factcheckers.json` holds only `Verified Signatory` and `In Renewal` publishers, no
   field that holds a person's name (test over the file's keys), includes publishers from at
   least five continents, maps Reuters to `reuters.com` and AP Fact Check to `apnews.com`, and
   keys shared hosts by exact host; `refresh_factcheckers.py` reproduces it from the recorded
   answer; every `data/factcheck-sites.json` entry is a listed publisher.
8. `classify_rating(text) -> str | None` returns `false_context` for "False", "Mostly false",
   "Misleading", "Out of context", "Miscaptioned", the Full Fact sentence above and each seed
   pattern in each language; an excluding class for "Mixture", "False: AI-generated image",
   "Altered", "Satire", "True", "Fake", "This is not an old photo", "Not misleading", "Genuine
   photo"; None for an empty or unknown rating. Every rating string of the fixtures has a test.
9. `irr.factcheck/1` declares a resolver (repository test), has no gate predicate, and a `read`
   item quoting it is refused (as for `irr.revsearch/1`).

## Out of scope

`FACTCHECK_MATCH` and copying reviews into match rows (M5-04); claims mode (M8).

## Decisions

Judgement calls made while implementing (the maintainer reviews the first four with the
EVIDENCE-RULES change):

1. **`irr.factcheck/1` counts in the `irr.match/1` group.** The spec asks for a resolver by
   review URL domain. Its group is `irr.match/1`, as for `irr.fetch/1`, so a `detector` item on a
   review row and the items on its fetched page or match row count once per target and
   direction. A group of its own would let one review count twice. The schema declares no
   families (never `computed`) and is in `READ_REFUSED_SCHEMAS`.
2. **`--image-url` and imported candidates.** The Interface says both "a fetched page lists
   (basis `listed`)" and "an imported candidate ... is exit 4". Both hold: a row of basis
   `engine` is accepted; a row of basis `listed` only when its candidate's record is a recorded
   output of this run that an index wrote (`reported_by_an_index`: an `irr.revsearch/1` record of
   mode `api` or of a live browser search, or an `irr.factcheck/1` record of mode `api`). An
   imported list, a record parsed from a saved page, a `links` record and a missing, edited or
   other-run record are refused, whatever the page lists: an unlisted share page fetched through
   its secret link names its (often signed) picture too (reviewer finding; the first version
   accepted every `listed` row).
3. **Policy before key.** `api` checks arguments (exit 2), then the `--image-url` policy (exit
   4), then reads the key (exit 3), so a refused URL is refused with or without a key.
4. **Shared hosts `sapo.pt`, `uol.com.br` and `hkbu.edu.hk`** were added to the refresh
   script's shared-host list (the last one a university whose fact-check desk is one host,
   `factcheck.hkbu.edu.hk`; reviewer finding). Signatories live there (`poligrafo.sapo.pt`, `greenefact.sapo.pt`,
   `noticias.uol.com.br`); neither domain is in the Public Suffix List's private section, and
   both host other people's blogs and sites, so their registrable domain would have listed
   those too. `publisher_for` matches such an entry by exact host (with or without `www.`).
5. **Language ids.** The IFCN answer gives languages (and countries) as its own numeric ids.
   `scripts/dev/ifcn-languages.json` maps the ids to ISO 639 codes, from the language table in
   the signatories page's script (read 2026-11-16); the refresh stops at an unmapped id of a
   listed publisher instead of guessing.
6. **"Five continents" test.** The table holds no countries (the spec's four fields only), so
   the test names one known publisher per continent (Africa Check, BOOM, Full Fact, PolitiFact,
   AAP FactCheck, Chequeado).
7. **Review-domain evidence.** `www.reuters.com` answered 401 and `apnews.com` 403 to the
   session, so no single review could be opened. The map records the fact-check section
   addresses (`https://www.reuters.com/fact-check/`, `https://apnews.com/ap-fact-check`) as
   known, each marked as not opened; M5-07 opens them (Follow-ups).
8. **Summary of `links`.** The contract allows 25 lines; 26 sites plus the Explorer link do not
   fit. The summary prints the Explorer link and the first 18 site links, then "... N more site
   links in the record (narrow with --language)"; the record always holds all of them. With
   `--language` every selected site is printed while a language selects at most 18 (`en`
   selects 15 today).
9. **Explorer link without `--language`** has no `;hl=` part (the spec's form names a
   language; none is invented).
10. **ClaimReview objects are read at the top level, in lists and in `@graph` only.** One
    nested in another object's property (`mentions`, `mainEntity`) is not the page's own
    statement and is not read. `itemReviewed` may be an object or a list of objects.
11. **`date_published`** keeps the markup's value when it is an ISO 8601 date or date-time (as
    written, so Full Fact's `2025-01-21` stays a date); anything else is null. Numbers in a
    rating (`ratingValue: 1`) are kept as text.
12. **Fixture layout.** API answers are in the replay format in
    `tests/fixtures/http/factcheck/`; page fixtures are plain trimmed HTML in `pages/` (served by
    a `MockTransport`, as the M3 fetch tests serve pages), the IFCN answer in `ifcn/`. Every
    `Person` in page markup is replaced by a placeholder, as in the IFCN answer.
13. **Extra patterns.** `ai generated` (without the hyphen) was added to `ai_generated`: an
    excluding pattern, so it can only remove a tag.
14. **PEP 723 header.** `factcheck.py` lists numpy and Pillow: it imports `normalise_url` from
    `revsearch_common.py`, which imports `media.py` (as `revsearch.py` does).

15. **`--out` guard.** `factcheck.py` refuses (exit 4) an `--out` that names `board.json` or a
    path the ledger records as another schema's output (auditor findings: `links --out
    pages/fetch-<x>.json` replaced a recorded fetch output, which a timeline must cover, and
    `--out board.json` replaced the board). Its own earlier record may be replaced.
16. **`publisher_for` compares A-labels as written.** A label such as `xn--fullfact-` decodes to
    plain `fullfact` without being that name; decoding it (as `origin.py` does for origin keys)
    let another host pass for a listed one (reviewer finding). The table holds ASCII names.
17. **More excluding patterns** (reviewer finding): "partially false", "half false" and their
    Spanish, French, German and Portuguese forms are `mixed`; `kein`, `pas`, `non`, `nem`, `ni`
    and similar negations are `ambiguous`. All excluding, so they only remove tags.
18. **`IRR_FACTCHECK_API_KEY=proxy`** is read in any letter case.

## Outcome

Done. `factcheck.py` (`links`, `api`), `irr.factcheck/1` (resolver, no families, no predicate,
not quotable), ClaimReview markup and lead pictures in `irr.fetch/1`, `fetch.py --candidates` on
a factcheck record, the three data tables and the refresh script, `IRR_FACTCHECK_API_KEY` in
`doctor.py`. No request was made to `factchecktools.googleapis.com`; the API fixtures are
written. Tests by criterion: `tests/test_factcheck.py` (AC 0-4, 9), `tests/test_fetch_claimreview.py`
(AC 5-6), `tests/test_factcheck_rules.py` (AC 7-8), `tests/adversarial/test_board_m5_03_attacks.py`
(the auditor's attacks).

Reviews: the `reviewer` found one blocking issue (decision 2, fixed) and the `evidence-auditor`
two `--out` overwrites (decision 15, fixed); every citation attack on the record failed (only
`observed` and `inferred` items can cite it, with origin `agent`).

## Follow-ups

- M5-04: EVIDENCE-RULES section 7 still names `irr.factcheck/1` as the source of
  `FACTCHECK_MATCH`; ADR-0026 puts the tag on the `irr.match/1` row. M5-04 changes the row.
- M5-04: no `detector` item can cite a factcheck record today (no detector families declared),
  so the resolver's `domain:` origin is never carried by an item; it only refuses pointers.
- M5-07: open the two review-domain addresses (`https://www.reuters.com/fact-check/`,
  `https://apnews.com/ap-fact-check`: 401 and 403 from the session) and replace them by one
  review URL each; confirm the Explorer link form by one click; record real API answers and
  real pages of other publishers, and add their rating strings.
- M5-07: one end-to-end run (`fetch.py`, `match.py`, `factcheck.py api --image-url`) on real
  records, to pin the `--image-url` policy to what the producers write (the tests build match
  rows by hand).
- Backlog: `context.py`, `match.py` and `revsearch.py` also take an `--out` that names a
  recorded fetch output (only `fetch.py` refuses; `context.py` refuses `board.json`). A general
  guard in `RunDir.write_output` (never replace a recorded output of another schema) would
  close it for every script; it changes the script contract, so it is the maintainer's call.
- Maintainer check at the next refresh: the publishers printed by `refresh_factcheckers.py`
  ("no word of its name"), and whether more shared hosts (university or portal domains) should
  be keyed by exact host.
