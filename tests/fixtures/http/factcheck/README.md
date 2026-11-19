# Fact-check fixtures (M5-03, M5-10)

Four kinds of files, used by `tests/test_factcheck.py`, `tests/test_fetch_claimreview.py`,
`tests/test_factcheck_rules.py`, `tests/test_factcheck_match_pipeline.py` and
`tests/test_factcheck_real_pages.py`; `tests/test_factcheck_fixture_privacy.py` checks every
file. Shared constants: `tests/fixtures/factcheck_fixtures.py`.

## Fact Check Tools API answers: WRITTEN, not recorded

The `<key>.body` / `<key>.json` pairs in this directory (format: `../README.md`) are answers of
`factchecktools.googleapis.com` **written by hand** from the API's discovery document
(`v1alpha1`, revision 20261108: `claims:search` answers `claims[*]`, `claims:imageSearch`
answers `results[*].claim`) and from the error format observed in M5-00 (403 "Method doesn't
allow unregistered callers", 400 with `ErrorInfo.reason` `API_KEY_INVALID`). The claims are
invented around the review addresses of the page fixtures. No request was made to the service:
only `[MAINTAINER]` tasks call a keyed service (`docs/dev/WORKFLOW.md`, "API keys"). Real
answers recorded in M5-07 are in `recorded/` (below).

Regenerate with `uv run python -m tests.fixtures.factcheck_fixtures`. The test key never
appears in them (request headers are not stored). Each `claimant` is `Claimant <n>`, and the
stored headers are `content-type` and `date` only (the generator drops the `content-length` the
HTTP client stores), as the privacy check requires (below).

## Fact Check Tools API answers: RECORDED (`recorded/`)

Five real answers of `factchecktools.googleapis.com`, recorded on 2026-11-18 in M5-07 on the
maintainer's machine and trimmed in M5-10 by `scripts/dev/trim_factcheck_fixture.py api`
(documented fields only, each `claimant` as `Claimant <n>`, headers `content-type` and `date`).
The maintainer's `scan-key` over the trimmed files reported no key. Request headers (the key)
were never stored. `tests/test_factcheck_real_pages.py` replays them offline:

| Call | Reviews |
|---|---|
| `--query "Palestinians celebrating ceasefire old photo" --language en` | Full Fact |
| `--query "calles de Madrid basura después del Orgullo" --language es` | Newtral |
| `--query "Malabar Gold showroom empty boycott photo" --language en` | The Quint, BOOM |
| `--query "Hurricane Milton from space" --language en` | Snopes (two reviews) |
| `--image-url <BOOM's .webp picture> --language en` | BOOM, The Quint |

They do not replace the written answers above. No recorded answer has a second page, a
refusal (403, 400), an empty answer or an entry with odd text, which the tests of `factcheck.py`
need. The written image-search answer stays too: it names the written Reuters page that the
`factcheck.py` tests follow, and the written answers are generated together into the folder
whose files the currency test compares.

## Review pages (`pages/`)

Each file is trimmed to what the tests read: the `<head>` (title, `og:` and `twitter:` values),
the JSON-LD blocks and the addresses of the pictures the page names. No article body, no image
bytes; every `Person` in the markup is replaced by `{"@type": "Person", "name": "Person <n>"}`.
Tests serve the pictures as synthetic images.

| File | Source |
|---|---|
| `fullfact-ceasefire-photo.html` | recorded 2026-11-16 from <https://fullfact.org/online/palestinians-celebrating-ceasefire-old-photo-2021/> (M3-08 case C1); rating as a sentence |
| `snopes-hurricane-milton.html` | recorded 2026-11-16 from <https://www.snopes.com/fact-check/hurricane-milton-from-space/> (M3-08 case C3); rating "Mixture"; a tracking pixel removed |
| `written-es-maldita.html` | **written**: Spanish, the review in a `@graph`, `image` as a relative string, the claimant as `Person 1` |
| `written-fr-afp.html` | **written**: French, two reviews in a top-level list, `image` as an `ImageObject`, a separate `twitter:image` |
| `written-de-correctiv.html` | **written**: German, `itemReviewed.appearance` with an `ImageObject` and a `CreativeWork` |
| `written-pt-aosfatos.html` | **written**: Portuguese, `@type` as a list, a relative review address, one malformed JSON-LD block |
| `written-uk-voxukraine.html` | **written**: Ukrainian |
| `written-en-reuters.html` | **written**: a Reuters review on `reuters.com` (the review-domain map), `appearance` that is not a picture |
| `boom-malabar-gold-showroom.html` | recorded 2026-11-18 from <https://www.boomlive.in/fact-check/fake-news-old-photo-malabar-gold-showroom-boycott-call-online-factcheck-29769> (M5-07 F4); rating "False"; the review names its `.webp` picture: `FACTCHECK_MATCH` |
| `maldita-madrid-orgullo-basura.html` | recorded 2026-11-18 from <https://maldita.es/malditobulo/20220711/madrid-orgullo-lgtbi-2022-basura/>; rating "Bulo"; no picture in the review, so the lead picture is its own |
| `correctiv-afghanistan-evakuierungsflug.html` | recorded 2026-11-18 from <https://correctiv.org/faktencheck/2021/08/20/afghanistan-altes-foto-zu-evakuierungsflug-der-bundeswehr-im-umlauf/>; no ClaimReview markup (its Matomo pixel dropped) |
| `aosfatos-rua-25-de-marco.html` | recorded 2026-11-18 from <https://www.aosfatos.org/noticias/foto-antiga-da-rua-25-de-marco-cheia-circula-em-posts-como-se-fosse-recente/>; rating "distorcido"; `@type` as a list; the review names a picture the page does not show (B-198); `og:image` with a bare query key (M5-08 N-3) |

The four pages recorded on 2026-11-18 were trimmed in M5-10 by
`scripts/dev/trim_factcheck_fixture.py page` and read by eye. The written pages stay, because
each covers a markup shape no recorded page has:
- `written-es-maldita.html`: a review in a `@graph`, with `image` as a relative string;
- `written-de-correctiv.html`: `itemReviewed.appearance` with an `ImageObject` and a
  `CreativeWork`;
- `written-pt-aosfatos.html`: a relative review address and a malformed JSON-LD block;
- the AFP, VoxUkraine and Reuters pages: publishers or languages that nothing was recorded for.

The written pages carry a `WRITTEN fixture` comment. Their claims, addresses and pictures are
invented; only the shape of the markup follows what such publishers publish. They state nothing
those publishers said.

## IFCN signatories (`ifcn/`)

`signatories-2026-11-16.json`: the answer of
`https://ifcn-cop-prod-server-8q9x7.ondigitalocean.app/api/organization/signatories` on
2026-11-16, trimmed with `scripts/dev/refresh_factcheckers.py --trim`: every organisation with
only `name`, `signatory_status` and `organization_owner.website` / `.languages`; each
`organization_owner.name` (a person) replaced by `Person <n>`; ids, dates, countries and
assessor objects dropped. `data/factcheckers.json` is rebuilt from it byte for byte in a test.

## Privacy check and trimming (M5-09)

Every file here passes `scripts/dev/trim_factcheck_fixture.py check`
(`tests/test_factcheck_fixture_privacy.py`). A new recording is trimmed with its `page` or `api`
command (an allowlist of what the fact-check code reads; persons as `Person <n>`, claimants as
`Claimant <n>`, post links as `https://example.invalid/post/<n>`), and the maintainer runs
`scan-key` over it in their own terminal. Every file is then read by eye before it is committed:
the check cannot judge free text.
