# M5-09: Fixture trimming tool and privacy check for fact-check recordings

- Status: done
- Tags: none (synthetic inputs only; the recordings are applied in M5-10)
- Depends on: M5-08 (the tracker constants)
- Read first: `tests/fixtures/http/factcheck/README.md`; `tests/fixtures/http/README.md`
  (cache-entry format); `docs/dev/validation/M5-07-validate-context-and-factchecks.md`
  ("Fixtures (step 9)", "Follow-ups" N-2); `CLAUDE.md` (rules 5-7, "Never commit ... media
  without a recorded licence", "No personal data in the repo"); `scripts/dev/factcheck_tables.py`
  (`record`, `_leaks`)

## Goal

M5-10 commits real review pages and real Fact Check Tools API answers as test fixtures. Before
that, the repository gets a tool that trims a recorded cache entry to an allowlist, and a test
that fails when any fact-check fixture holds personal data, a secret, tracking or media. Both are
built and tested here on synthetic inputs, so the maintainer's recordings are only ever handled
by a tool that has already been reviewed.

## Deliverables

1. **`scripts/dev/trim_factcheck_fixture.py`**, a CLI with tests. It is deterministic, and its
   output depends only on the input bytes.
   - `page <entry.json> --out <dir>`: trims a recorded review page (cache entry `.json` +
     `.body`) to the allowlist below and writes a new `.json` + `.body` pair. It recomputes
     `bytes` and `sha256`. If it rewrites the URL, it also recomputes `key` and the file name.
   - `api <entry.json> --out <dir>`: the same for a Fact Check Tools API answer.
   - `check <path>...`: runs the privacy checks over existing files (the same code as the test).
   - `scan-key <path>...`: reads `IRR_FACTCHECK_API_KEY` and reports only whether its value
     occurs anywhere (exit 1 if it does). When the variable is unset, empty or `proxy`, it exits 2
     and says that no scan ran, so a "no" always means a real scan (as `factcheck_tables.py
     record` refuses the API host). It is meant for the maintainer's own terminal, never a Claude
     session (M5-10).
   - Every command refuses to write when a check fails (exit 1).
   - The report lists the kind, count, file and JSON path or element of each replacement or
     refusal. **It never prints a removed or matched value.**
2. **The allowlist** (what a trimmed page keeps; everything else is dropped):
   - `<head>`: `<title>`; `meta name="description"`; `link rel="canonical"`; `og:title`,
     `og:description`, `og:url`, `og:type`, `og:site_name`, `og:image` and `og:image:*`;
     `twitter:card`, `twitter:title`, `twitter:description` and `twitter:image`. Not
     `twitter:creator`, `twitter:site:id`, `author`, `article:author` or any `fb:`/profile tag.
   - JSON-LD blocks reduced to the keys the fact-check code reads:
     - `@context`, `@type`, `@graph`, `url`, `name`, `headline`, `datePublished`,
       `dateModified`, `claimReviewed`;
     - `reviewRating` (`@type`, `ratingValue`, `bestRating`, `worstRating`, `alternateName`,
       `name`);
     - `itemReviewed` (`@type`, `datePublished`, `appearance`, `author`);
     - `author`, `publisher` (`@type`, `name`, `url`, `logo` as a URL, and `sameAs` of a
       publisher organisation: an `Organization` node, under `author`, under `publisher` or at
       the top level, whose `name` or `url` is the page's publisher), and `image` (a URL, or an
       `ImageObject` with `url`, `contentUrl`, `width` and `height`; `fetch.py` reads
       `contentUrl` first). `appearance` keeps `@type`, `url` and `contentUrl` of each entry.

     Not `articleBody`, `description` under a person, `comment`, `@id` of a person, or any key
     not listed. A key the tests need later is added to the allowlist in a reviewed change.
   - Persons: every node that is a person, by `@type` `Person` or by its role (an `author`,
     `editor`, `creator` or `itemReviewed.author` that is not the publisher organisation),
     becomes `{"@type": "Person", "name": "Person <n>"}`.
   - Links to posts: every `appearance` or other URL on a social platform or post host becomes
     `https://example.invalid/post/<n>`. When a test needs the URL's form, the URL is invented
     with the same form instead.
   - Picture addresses: the pictures the page names, as bare `<img src>` elements, in order.
   - API answers keep the documented fields. `claimant` becomes `Claimant <n>`. The claim
     `text` and review `title` are kept, as the code reads them; they are free text and may name
     a private person, so M5-10's reading by eye covers them.
   - Stored headers: `content-type` and `date` only.
3. **The privacy check** (`check`, and a test over every file in `tests/fixtures/http/factcheck/`,
   pages, API answers and `ifcn/` included). It fails on any of:
   - a `Person` with a name other than `Person <n>`, or a `claimant` other than `Claimant <n>`;
   - an e-mail address; a `gravatar.com` URL; a `/schema/person/` `@id`; `articleBody`;
     `comment`;
   - a URL on a social platform or post host (closed list below) outside a publisher
     organisation's `sameAs`, as defined in the allowlist. This exception keeps
     `fullfact-ceasefire-photo.html` (its `sameAs` under `author`) and
     `snopes-hurricane-milton.html` (top-level organisation nodes) passing as they are, so
     organisation profiles are allowed and individuals' posts are not;
   - a key-shaped string: `AIza[0-9A-Za-z_-]{35}`; `apiKey`, `api_key`, `*_api_key`, `token`,
     `secret`, `password` or `client_secret` with a value (the API's documented
     `nextPageToken` is exempt by name); a `key=` query parameter; a base64 run of 32 or more
     characters, at least one of them not a hex digit, within 40 characters of `key`. The cache
     metadata fields `key` and `sha256` and the fixtures' file names (hex digests) are exempt;
   - inline app config (`__NEXT_DATA__`, `firebaseConfig`, `window.__`), and any `<script>`
     other than `application/ld+json`;
   - tracking: the M5-08 tracker constants, `gtag(`, `fbq(`, IDs of the forms `UA-<n>-<n>`,
     `G-<10 alphanumerics>`, `GTM-<alphanumerics>`, `ca-pub-<digits>`;
   - a `set-cookie` or `cookie` header, or any header other than `content-type` and `date`;
   - a body whose `content-type` is not `text/html` or `application/json` (no media without a
     recorded licence);
   - a local path (`C:\Users\`, `/home/`, `/Users/`). When run locally, also the current OS user
     name and git `user.email`, read at run time and reported only as "found: yes".
4. **The social-platform and post host list**, a closed module constant in the script, reused by
   the test:
   - `twitter.com`, `x.com`, `t.co`, `facebook.com`, `fb.com`, `fb.watch`, `instagram.com`,
     `threads.net`, `tiktok.com`, `youtube.com`, `youtu.be`;
   - `t.me`, `telegram.me`, `wa.me`, `whatsapp.com`, `vk.com`, `ok.ru`, `reddit.com`,
     `linkedin.com`, `pinterest.com`, `snapchat.com`, `bsky.app`, `weibo.com`, `truthsocial.com`;
   - any subdomain of these;
   - a Wayback or archive.today URL whose archived URL is on one of them (`origin.archived_url`).

5. **Written fixtures brought in line.** The written API answers' claimants (`Facebook posts`,
   `Social media posts`, `X user`) become `Claimant <n>` in
   `tests/fixtures/factcheck_fixtures.py`, and the pairs are regenerated. Tests that read a
   claimant follow.

## Interface

`uv run python scripts/dev/trim_factcheck_fixture.py page|api <entry.json> --out <dir>`,
`check <path>...` and `scan-key <path>...`. Exit codes: 0 ok, 1 a check failed (nothing
written), 2 bad arguments. `check_fixture(path) -> list[Finding]` is importable for the test,
where `Finding` holds `(kind, file, location)` and never a value.

## Acceptance criteria

1. On synthetic entries the trimmer keeps exactly the allowlist and replaces persons, claimants
   and post links. It recomputes `bytes`, `sha256` and, for a rewritten URL, `key`, and its
   output is byte-identical on a second run.
2. The privacy test fails on a planted fixture for each kind of leak: a person's name in
   `author`; a person without `@type` in `editor`; a `claimant` name; an e-mail; a gravatar URL;
   a `/schema/person/` id; `articleBody`; a social post URL (and a `t.co` link, and a Wayback
   capture of a post); an `AIza` key; a `firebaseConfig` block; `__NEXT_DATA__`; `UA-`, `G-`,
   `GTM-` and `ca-pub-` IDs; a `set-cookie` header; an image body; a local path. It passes on
   every committed fact-check fixture today, Full Fact's and Snopes' included.
3. No command prints a removed or matched value (a test captures the output for each planted
   leak and finds no value in it). `scan-key` reports only yes or no, and exits 2 with no scan
   when the variable is unset, empty or `proxy` (tested).
4. `verify.sh` (full) passes, and the `reviewer` checks the allowlist and the checks against the
   leak kinds of M5-07's recordings, as the M5-07 review counted them: gravatar, person ids,
   `articleBody`, e-mail addresses, The Quint's inline keys and the Matomo pixel.

## Out of scope

Reading or committing the M5-07 recordings (M5-10).

## Decisions

- **Three committed fixtures changed so the check passes as specified** (it is not loosened for
  them):
  - The written API answers' claimants are `Claimant 1` to `3` (deliverable 5).
  - Their stored headers are `content-type` only. `HttpClient` also stores `content-length`, so
    `make_recordings` keeps only `content-type` and `date` after recording
    (`keep_fixture_headers`). This changes `recorded_at`, which the currency test ignores.
  - `written-es-maldita.html`: its claimant (`itemReviewed.author`, an `Organization` named
    "Redes sociales") is now `{"@type": "Person", "name": "Person 1"}`. By the role rule,
    anyone in `author` who is not the publisher organisation counts as a person, and the
    trimmer would make the same change.
- **Who the publisher is:** the host of the entry's URL (else `og:url`, else the canonical
  link). A publisher organisation is an `Organization` whose `url` is on that host, or whose
  `name` matches `og:site_name` or an organisation node already found on that host. This lets
  AFP's second review, whose author has a name and no URL, count as the publisher.
- **A JSON-LD block that is not JSON** is kept as the fixed placeholder `{"not JSON": }`. None
  of its text is kept, and the reader's "malformed JSON-LD block ignored" note stays as it is on
  the page (a test compares `page_claim_reviews` before and after the trim).
- **A tracking parameter** (`utm_*`, `fbclid`, `gclid` and others in `TRACKING_PARAMS`) is the
  only URL rewrite. It is applied to the entry's `request_url` and `url`, which recomputes the
  key and the file name.
- **Checks added beyond the spec:**
  - a cloud project number (`projects/<n>`; Google error messages carry one);
  - a `Person` with any key besides `@type` and `name` (a profile URL names the person);
  - `organization_owner.name` (IFCN);
  - secret query parameters in relative URLs;
  - `scan-key` also looks for the key's JSON-escaped and URL-encoded forms.
- **After the review** (two blocking findings, fixed with planted tests):
  - A `@type` is read by the last segment of its IRI or prefixed name, in lower case:
    `http(s)://schema.org/Person`, `schema.org/Person/`, `schema:Person`, `sdo:Person`,
    `foaf:Person`, `http://xmlns.com/foaf/0.1/Person`, `person` and `{"@id": "Person"}` are
    all persons (the second round added the forms after `schema:Person`). A `@type` that is
    not text is a check finding.
  - Every kept string goes through one rule. A `data:` value is dropped (`ImageObject`,
    `appearance`, `logo`), and a link on a social host is replaced, with or without a scheme.
    The check refuses `data:` media anywhere.
  - Also fixed from the non-blocking list:
    - A node without a readable type keeps only `@context` and `@graph`; the check refuses such
      a node with a `name` at the top level or in a `@graph`.
    - A string `publisher`, or an untyped `publisher` object, that is not the publisher
      becomes `Person <n>`. The check reads this role in JSON-LD only, because the API's
      documented `publisher` is a fact-checker's `{name, site}`.
    - More role keys count as persons (`OTHER_PERSON_ROLES`).
    - Person metas (`author`, `article:author`, `twitter:creator`, `fb:*`, `profile:*`) are
      refused.
    - A person in a JSON-LD block that is not JSON is refused, and so are `articleBody` and
      `comment` keys found in raw text.
    - `data-type` no longer passes as `type`.
    - Relative tracker paths are refused.
    - Gravatar `<img>` elements are dropped.
    - Secret key names are compared without case, `-` and `_`, by ending (`apikey`, `token`,
      `secret`, `password`; paging tokens exempt).
    - `key` counts only as a word, a name part or a known compound (`apikey`, `sitekey`,
      `accesskey` ...), so `turkey`, `hockey` and `keynote` no longer refuse a slug.
    - The publisher is matched by host. A subdomain relation counts only when the shorter
      host is itself a registrable domain, so `afp.com` owns `factuel.afp.com`, while
      `co.uk` and a sibling on a shared portal (`jane.sapo.pt` for `poligrafo.sapo.pt`) own
      nothing.
    - A social host written after a `/` without a scheme (an archive capture such as
      `web.archive.org/web/2024/twitter.com/...`) is a social link.
    - Redirect hops lose tracking parameters.
    - The self-check gets the entry's URL.
    - Fixed `<meta>` labels.
    - Bad Unicode and deep nesting give a refusal, not a traceback.
    - `--help` prints the whole docstring.
- **Local identity checks** (the OS user name and the git `user.email`) run only when `CI` is
  unset. The git `user.name` is not checked: a common first name would match ordinary words
  (review). Values shorter than 4 characters or generic (`user`, `runner`, `admin` and others,
  `GENERIC_NAMES`) are skipped, since they would match ordinary words.
- **Report locations** print only known schema key names; any other key, being page text,
  prints as `?`.
- **The "near `key`" rule** ignores the word `keywords` (a JSON-LD key next to URL slugs).
- **`README.md` in the fixture folder** gets the text scans only: it is prose, not a fixture.

## Outcome

- `scripts/dev/trim_factcheck_fixture.py`: `page` and `api` trim a recorded cache entry to the
  allowlist and refuse to write output that fails the check. `check` runs the privacy checks;
  `scan-key` reports only yes or no, and exits 2 when no key is set.
- `tests/test_trim_factcheck_fixture.py`: the allowlist, digests, key, determinism, one planted
  leak of each kind, and no value in any report, on synthetic inputs.
- `tests/test_factcheck_fixture_privacy.py`: the check over every committed fact-check fixture.
- Docs: `docs/TESTING.md`, `docs/DATA-SOURCES.md`, and the fixture README.
- Deviations: the Maldita claimant and the header filter (Decisions).

## Follow-ups

- (review) CDN hosts that serve post and profile pictures (`pbs.twimg.com/profile_images`,
  `fbcdn.net`, `cdninstagram.com`) are not on the closed social list; adding them is a spec
  change.
- (review) An `itemReviewed.author` organisation named exactly like `og:site_name` counts as
  the publisher and keeps its `sameAs`.
- (review) A node of any type other than `Person` keeps `name` and `url`, for example
  `{"@type": "Thing", "name": ...}`. This is within the allowlist; such free text is read by eye
  in M5-10. Limiting the top-level node types would be a spec change.

- The allowlist keeps no `article:published_time` or `article:modified_time` meta. `fetch.py`
  lists them among the dates a page states, so a trimmed page states fewer dates. No fact-check
  test reads them. Add them to `PAGE_METAS` in a reviewed change if M5-10 needs them.
