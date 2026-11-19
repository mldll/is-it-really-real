# M5-09: Fixture trimming tool and privacy check for fact-check recordings

- Status: ready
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

## Outcome

## Follow-ups
