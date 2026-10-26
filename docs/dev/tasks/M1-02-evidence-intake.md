# M1-02: Evidence intake - kinds, caps, file hashing, pointers, quote verification

- Status: in-progress
- Tags: none
- Depends on: M1-01
- Read first: `docs/EVIDENCE-RULES.md` (sections 3-5, 9), `docs/research/verification-landscape.md` (section 5)

## Goal

Evidence can be added to the board only if it cites an existing file inside the run directory,
resolves its JSON pointer, quotes text that really exists (for `read`), declares a valid origin,
and respects the caps of its kind.

## Deliverables

- `skills/is-it-really-real/scripts/irr_common/board_evidence.py`
- `skills/is-it-really-real/scripts/irr_common/textnorm.py` (quote normalisation)
- `skills/is-it-really-real/scripts/irr_common/jsonpointer.py` (RFC 6901 resolution)
- `board.py evidence add` subcommand
- `tests/test_board_evidence.py`, `tests/test_textnorm.py`, `tests/test_jsonpointer.py`
- Runtime dependency `tldextract` for registrable domains, used **offline** with its bundled
  suffix list (`suffix_list_urls=()`; no network fetch)

## Interface

```python
KIND_CAPS = {"computed": 20.0, "read": 10.0, "observed": 3.0, "inferred": 2.0, "detector": 3.0}

class EvidenceSpec(BaseModel):
    target: str; direction: Literal["supports", "contradicts"]
    kind: Literal["computed", "read", "observed", "inferred", "detector"]
    strength: float; file: str; pointer: str | None = None; quote: str | None = None
    origin: str; family: str | None = None; why: str

class AddResult(BaseModel): evidence: Evidence; clamped: bool; notes: list[str]

def normalize_origin(raw: str) -> str
    # "subject" | "agent" | "domain:<registrable domain>" | "account:<platform>/<handle>" | "service:<name>"
    # lower-cases; "domain:https://www.News.Example.co.uk/a" -> "domain:example.co.uk"; invalid -> BadInputError
def normalize_text(s: str) -> str     # NFKC, casefold, unify quotes/dashes, collapse whitespace
def quote_in_file(path: Path, quote: str) -> bool   # .txt/.md: whole text; .json: any single string value
def add_evidence(board: Board, run: RunDir, spec: EvidenceSpec) -> tuple[Board, AddResult]
```

CLI:

```
board.py evidence add --run DIR --target T --direction D --kind K --strength S --file REL
                      --origin O --why TEXT [--pointer P] [--quote Q] [--family F]
```

Prints `E<n> added` plus any clamp note (`strength 8 clamped to 3 for kind observed`).

Rules (from EVIDENCE-RULES): file must exist, be a regular file inside the run directory (no
symlink escape); `file_sha256` recorded; pointer required to resolve when given (only for `.json`
files); `read` requires a quote of at least 8 normalised characters found in the file; `computed`
and `detector` require `family`; strength must be finite and >= 1.0 (else reject), above cap ->
clamp and keep `strength_requested`; `why` 1-500 chars; target must be an existing claim ID or a
hypothesis ID. `.html` files are not accepted for `read` until M3-02 adds visible-text extraction
(reject with a hint to cite the extracted `.txt`).

## Acceptance criteria

1. Valid evidence of each kind is added with `E<n>` IDs, correct `file_sha256`, and caps applied:
   `observed` 8 -> 3, `computed` 50 -> 20, `read` 4 -> 4.
2. Rejected with exit 2 and nothing written: missing file; path escaping the run (`../x`, absolute
   path, symlink pointing outside); pointer that does not resolve; pointer on a non-JSON file;
   `read` without quote; quote not in file; quote shorter than 8 normalised characters;
   `detector`/`computed` without family; strength `nan`, `inf`, `0.5`, `-2`; unknown target;
   unknown kind or direction; `why` empty or over 500 characters.
3. Quote matching is exact after normalisation: matches across different whitespace, curly vs
   straight quotes, en dash vs hyphen, and case; does **not** match with a missing word, a typo,
   or text split across two JSON string values.
4. `normalize_origin` handles: `domain:www.bbc.co.uk` -> `domain:bbc.co.uk`;
   `domain:https://Sub.Example.com/path?q=1` -> `domain:example.com`; `account:X/SomeHandle` ->
   `account:x/somehandle`; rejects `domain:` with no host, unknown prefixes, and whitespace-only.
   No network access happens (tldextract bundled list only).
5. JSON pointer resolution follows RFC 6901 including `~0`/`~1` escapes and array indices; `-`
   and out-of-range indices do not resolve.
6. The board's `revision` increases by one per successful add and is unchanged after a rejection.

## Carried over

From M1-01:

- `KIND_CAPS` and the file-free add-time rules (cap, clamp consistency, `read` quote, `family`)
  already live in `irr_common/board_model.py` (`Evidence` validator); import them, do not
  duplicate them.
- `tests/adversarial/test_board_load_trust.py::test_non_normalised_origin_is_not_loaded` is a
  strict `xfail`: once `normalize_origin` exists, a board whose origins are not normalised must
  be refused at load (or reported by `check`); make the test pass and drop the marker.

## Out of scope

Gate tag computation (M1-03, stored as an empty set here), origin merges and scoring (M1-04).

## Decisions

1. Out-of-run paths (`../x`, absolute, symlink out) exit 2, not 4: the spec and EVIDENCE-RULES
   section 3 say "rejected at add time (exit 2)". `resolve_cited_file` maps
   `PathOutsideRunError` to BadInputError.
2. A cited path may contain no symlink or junction at all, also one that stays inside the run:
   the stored path must keep naming the same file for `check`. `.` segments are dropped and the
   canonical path is stored. `board.json` cannot be cited (it changes with every save).
3. `normalize_origin` lives in `irr_common/origin.py` (re-exported from `board_evidence`), so
   `board_model` can refuse non-canonical origins at load (`check_origin` on `Evidence.origin`
   and both `OriginMerge` origins) without a circular import; the M1-01 strict xfail now passes.
4. Origin forms: lower-cased after NFKC; surrounding whitespace dropped; `domain:` accepts a
   host or URL, converts IDN to `xn--`, refuses IP addresses, local names and bare public
   suffixes; ICANN suffixes only (private suffixes such as `github.io` collapse to their owner,
   which understates, never overstates, independence); `account:` drops a leading `@` from the
   handle; platform and service names are `[a-z0-9._-]`. tldextract runs with
   `cache_dir=None`, `suffix_list_urls=()`. See the `origin` module docstring.
5. `family` is normalised (NFKC, lowercase, trimmed) and must match `FAMILY_RE`
   (`[a-z0-9._-]`, one optional `:` as in `ai-detector:<name>`); the model refuses other
   spellings at load, for the same reason as origins (grouping keys on it).
6. A quote is verified whenever one is given, for any kind; it is required only for `read`.
   With a pointer, a JSON quote is searched only below the pointed object
   (`quote_in_file(..., pointer=...)`, a keyword argument beyond the spec's signature).
   Quotes are limited to 1000 characters (`QUOTE_MAX`, also in the model; CLAUDE.md rule 6).
7. `quote_in_file` accepts `.txt`, `.md`, `.json` (suffix case-insensitive); `.html`/`.htm`
   are refused with a hint to cite the extracted `.txt`; other types are refused. Files over
   16 MiB are refused with exit 4 (size limit, SCRIPT-CONTRACT section 6). Text is read as
   UTF-8 with an optional BOM; JSON is parsed by `envelope.load_json` (made public, was
   `_load_json`: strict, duplicate keys and NaN refused).
8. Quote normalisation maps the curly single quotes and `‹›` to `'`, the curly double quotes
   and `«»` to `"`, and hyphen/dash/minus variants to `-`; single and double quotes stay
   distinct. NFKC is applied again after casefolding so normalisation is idempotent.
9. JSON pointer array indices are ASCII digits without leading zeros; `-` never resolves.
10. `show` lists each evidence item on one line (`describe_evidence`).

## Outcome

## Follow-ups
