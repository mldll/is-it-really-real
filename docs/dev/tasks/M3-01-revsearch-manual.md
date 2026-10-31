# M3-01: `revsearch.py` manual mode (search links, result import)

- Status: done
- Tags: none
- Depends on: M3-00
- Read first: `docs/decisions/0014-reverse-search-engines-and-upload-policy.md` (all),
  `docs/SCRIPT-CONTRACT.md`, `irr_common/media.py` (re-encoding, `sniff_media_type`),
  `irr_common/board_store.py` (`subject_file`), `docs/DATA-SOURCES.md` ("Web services")

## Goal

The default way to find copies of the subject: `revsearch.py links` tells the person (or an
agent with a browser tool) where to search and which file to upload, and `revsearch.py import`
turns the result URLs they copied from an engine into an `irr.revsearch/1` candidate list that
`fetch.py --candidates` (M3-02) can fetch. Nothing leaves the machine and nothing is fetched
here. Candidates are leads: they carry no gate tags and cannot be cited as `computed`
(ADR-0014 decision 5).

## Deliverables

- `scripts/revsearch.py` with subcommands `links` and `import` (the `api` subcommand is M3-05).
- `irr_common/revsearch_model.py` (pydantic only).
- `irr_common/media.py`: `reencode_without_metadata(image, out, *, quality=90, max_side=2048)`
  (new: oriented pixels, RGB, JPEG, no EXIF, XMP, ICC or other segments; also used by M3-05).
- `irr_common/gates/revsearch.py`: `register_families("irr.revsearch/1", ())` (no families) and
  no predicates; the origin resolver is added by M3-09.
- `data/search-engines.json` (new): per engine (`google-lens`, `bing`, `yandex`, `tineye`) the
  search-by-URL template and the upload page URL, with the date checked; listed in
  `data/README.md`.
- Tests `tests/test_revsearch.py`.
- Docs: ARCHITECTURE inventory (`revsearch.py` row: "manual links and import; API mode M3-05"),
  run directory (`search/`), DATA-SOURCES rows for the four engines ("manual links").

## Interface

```
revsearch.py links --run DIR [--file input/<name>] [--image-url URL] [--out PATH]
revsearch.py import --run DIR --engine ENGINE --results PATH [--file input/<name>] [--out PATH]
```

- `links` writes `search/upload/<sha8>.jpg`, a copy of the subject re-encoded by
  `irr_common.media` without metadata (JPEG quality 90, longest side at most 2048 px; for a
  video the first keyframe of `intake/keyframes/<sha8>/keyframes.json`, so `intake.py` must have
  run), and an `irr.revsearch/1` envelope with `candidates: []` and `links`: one per engine,
  the search-by-URL link when `--image-url` is given (URL-encoded into the template), else the
  upload page. stdout lists the links and the path of the file to upload.
- `import` reads `--results`: a UTF-8 text file the agent or person wrote, one result per
  line, `PAGE_URL` or `PAGE_URL<TAB>IMAGE_URL`, `#` comments and blank lines ignored, in the
  engine's order (line order = rank). At most 200 lines; `http`/`https` URLs only; a line that
  is not a valid URL pair is skipped with a warning naming its line number. The results file is
  external text: it is copied to `search/imported/<sha256>.txt` and listed in `inputs`.
- `--file` picks one subject file when the board has several (default: the only one; exit 2
  if ambiguous).
- Default `--out`: `search/revsearch-<engine or "links">-<sha8>.json`.

```python
class SearchLink(BaseModel):
    engine: Literal["google-lens", "bing", "yandex", "tineye"]
    url: str
    mode: Literal["by_url", "upload_page"]


class Candidate(BaseModel):
    id: str  # "K1", "K2", ... in rank order
    engine: str  # engine name, or "manual"
    rank: int  # 1-based
    page_url: str | None  # normalised: scheme and host lowercased, fragment removed;
    # None for an image an API found without a page (M3-05)
    image_url: str | None
    page_domain: str  # registrable domain of the page, else of the image URL (display only;
    # never an origin: origins come from fetched final URLs, ADR-0015 section 3)
    title: UntrustedText | None  # engine-reported page title (API mode)
    crawl_date: str | None  # engine-reported (API mode only; None here)
    imported: bool  # True for `import`


class RevsearchResult(BaseModel):
    subject: InputRef
    upload: InputRef | None  # the metadata-free copy, when written
    links: list[SearchLink]
    candidates: list[Candidate]
    engine: str | None
```

Exit codes: 0 written; 2 bad arguments, missing subject, unreadable results file, a video
without keyframes; 4 `--out` refused. No network: the script imports no HTTP client
(contract test).

## Acceptance criteria

1. `links` for an image writes the metadata-free copy (EXIF GPS of the camera fixture absent,
   checked with `irr_common.metadata`), its sha256 in the envelope, and one upload-page link per
   engine; with `--image-url`, four `by_url` links with the URL encoded.
2. `links` for a video uses the first keyframe (exit 2 if `keyframes.json` is missing).
3. `import` keeps line order as rank, skips comments and blank lines, normalises URLs, assigns
   `K1..Kn`, records `page_domain`, copies the results file under `search/imported/` and lists
   it in `inputs`; an invalid line gives a warning with its number and is skipped.
4. More than 200 result lines: the first 200 are kept with a warning.
5. The envelope traces to the subject (`inputs` lists the subject file) and is a recorded
   output; `irr.revsearch/1` registers no families and no predicates, so a `computed` item
   citing it is refused (`FAMILY_UNDECLARED` / not citable as `computed`).
6. No network: no `irr_common.http` import in `revsearch.py` for these subcommands; `--offline`
   is accepted and has no effect.
7. Determinism: same inputs give the same `result` (the re-encoded copy is byte-identical on one
   platform; tests compare its decoded pixels and absence of metadata, not bytes across
   platforms).
8. `--help` says what a candidate means and does not mean: an engine's report that a similar
   picture appears on a page, not that it does, nor when.

## Out of scope

API mode (M3-05), fetching candidates (M3-02), any browser automation (ADR-0014 decision 2).

## Decisions

- **`reencode_without_metadata(image, *, quality, max_side) -> bytes`** rather than writing to
  `out`: it follows `make_thumbnail` next to it (media.py decodes and encodes; scripts write
  files). The pixels are pasted into a new image, so no EXIF, XMP, ICC, comment or C2PA segment
  can be carried over by Pillow.
- **URL rules of `import`:** a result URL must be absolute `http`/`https` with a host, at most
  2048 characters, without whitespace, control characters or a user part (`user@host`);
  scheme and host are lowercased (port kept), the fragment dropped, an empty path becomes `/`.
  Spaces must be percent-encoded, as browsers copy them. `--image-url` follows the same rules.
- **`--engine manual`** is accepted for `import` (a list of unknown source, `engine: "manual"`).
- **Results file limit 4 MiB** (exit 2 above it), far above 200 lines of URLs.
- **Video subjects:** `keyframes.json` must be a recorded `irr.keyframes/1` output listing the
  subject, and its first frame must still match its sha256; the envelope lists it in `inputs`.
- **`page_domain`** uses `irr_common.origin.normalize_origin` (the board's registrable-domain
  rule), falling back to the host for IP addresses and local names; it is display only.
- **Hidden characters in URLs** (reviewer): a URL with a character of category Cc (DEL
  included), Cf (right-to-left override, zero-width space), Co, Cn, Zl, Zp or Zs is refused, so
  a candidate cannot show one address and lead to another; IPv6 literals keep their brackets.
  Line numbers count `\n` only (`splitlines` also splits at form feeds and U+2028).
- **Side files are not outputs:** the upload copy and the imported list are written through
  `RunDir.output_path` and listed with sha256 (`result.upload`, `inputs`), not recorded in the
  ledger (they are not envelopes, like thumbnails, B-047); `--out` may not point into
  `search/upload/` or `search/imported/` (exit 4). M3-05 sends the upload copy and names it by
  sha256 in its envelope.
- **`--results` must be a regular file** (a FIFO or device would block the read).
- Tests were written before the implementation and run together with it.

## Outcome

- `scripts/revsearch.py` with `links` (metadata-free upload copy, search-by-URL or upload-page
  links from `data/search-engines.json`) and `import` (result lists into `irr.revsearch/1`
  candidates); models in `irr_common/revsearch_model.py`, `media.reencode_without_metadata`,
  `irr_common/gates/revsearch.py` (no families, no predicates).
- Tests `tests/test_revsearch.py` (29): every criterion plus the reviewer's URL, line-number,
  limit and reserved-path cases; no network module is loaded (subprocess check).
- Deviation: `reencode_without_metadata` returns bytes instead of writing to `out` (Decisions).

## Follow-ups

- The engines' URL templates in `data/search-engines.json` could not be opened from the cloud
  session; re-checked in M3-08 from a local machine (its runbook lists them) - by: M3-08.
- EXIF orientation of the upload copy is applied by `media.open_image` (covered by the media
  tests), not tested again through `revsearch.py links` - by: any.
