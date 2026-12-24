# M10-04: Scripts say what they did and what comes next

- Status: done
- Tags: none
- Depends on: none
- Read first: `docs/SCRIPT-CONTRACT.md`, `scripts/fetch.py`, `scripts/factcheck.py` (`NEXT_STEP`, `import_summary`, the
  epilog), `scripts/textmatch.py` (docstring, epilog), `scripts/board.py` (`one_line`, the `verdict` summary),
  `irr_common/http.py` (`_parse_url`, `_check_url`), `irr_common/board_evidence.py` (`resolve_cited_file`),
  `references/claims-method.md` steps 3, 6 and 7

## Goal

The pilot of claims mode showed places where a script stops, stays silent or points to the wrong next step, so the agent
had to read the JSON or guess. This task corrects the scripts. No origin, gate, score or verdict changes.

## Deliverables

`scripts/{fetch,factcheck,textmatch,board}.py`, `irr_common/{http,board_evidence}.py` and their tests. The method text
follows in M10-06.

## Interface

1. **An invalid `xn--` host is one refused item** (B-357). `https://xn--a/x`, `https://xn--/` and
   `https://xn--zzzzzzz99999.com/` raise from `httpx.URL.host` and stop the batch. `_parse_url` returns None for them, so
   they are "invalid URL" like others: the item's outcome is `refused`, the rest is fetched. A redirect to such a host
   ends that item the same way.
2. **Candidates left out** (B-365). When `--candidates` holds more than `--top` (default 20), the summary and the
   envelope's `warnings` say `<n> of <m> candidates not fetched (--top <k>): run again with --top <m>`. For every record
   type `--candidates` takes, counted after duplicates are removed.
3. **What each page gave** (B-366). The summary line of a fetched page adds the path of its visible text and its number of
   ClaimReviews when there are any: `text pages/<name>.txt, 2 reviews`. The limits of the summary (25 lines, 15 items)
   stay; when items are cut, the line that says so names the record.
4. **The next step in a claims run** (B-367). `factcheck.py` reads the run's mode: in a claims run `api` and `import`
   print `fetch.py ... --top <n> --page-pictures 0`, then the quote and `textmatch.py`; in a media run the text of today.
   `--help` shows both, each named with its mode.
5. **`textmatch.py --help`** (B-368) shows `pages/fetch-<sha8>.json`, in the docstring too.
6. **Notes are not cut** (B-369). In a claims run `board.py verdict` prints `missing:` and `open:` notes whole. Long ones
   wrap at a word, continuation lines indented. If the summary limit would drop notes, its last line gives the number and
   `board.py verdict`'s output file.
7. **A path that starts with the run folder** (B-370). `--file r/<run>/pages/a.txt` is refused as today; when the path
   without the run folder names a file of the run, the hint is `paths are relative to the run: --file pages/a.txt`. The
   script does not accept the long form.

## Acceptance criteria

1. A batch of a good address, each of the three invalid ones and another good one: exit 0, two pages, three `refused`
   items. A redirect to `https://xn--a/` gives an item, not a traceback.
2. 21 candidates without `--top`: the warning with 1 of 21; 20 candidates: none; the same for a `search`, a `factcheck` and
   a `revsearch` record.
3. The printed text path exists in the run and can be given to `evidence add --file` unchanged; a page without text prints
   none.
4. In a claims run neither `api` nor `import` prints `--page-pictures 8` or `match.py`; in a media run the output is
   byte-identical to today's.
5. The help texts name only files the scripts write (a test compares the pattern with a real record's name).
6. A 900-character `open:` note is printed whole in a claims run; the summary keeps its line limit.
7. The hint of item 7 for a relative and an absolute path; no hint when the shorter path names no file, or leaves the run.
8. No verdict, tag or origin of any test changes; `bash scripts/dev/verify.sh` passes.

## Out of scope

Other defaults of `--top`; the text of the references; media-mode notes.

## Decisions

- **Redirect to an invalid host (item 1).** httpx reads the host of a redirect's target while it sends, also with
  redirects off, so the error is caught there (`http.HttpClient._send`). The item is `refused` as in the spec, through
  `BlockedAddressError` and not `BadInputError`: the caller's own URL was good. A location that is no URL at all stays
  `unavailable`, as before.
- **Names the resolver cannot encode** (`https://a..b.org/`, a label over 63 characters) stopped a batch the same way
  (`getaddrinfo` raises `UnicodeError`), so they are "invalid URL" too.
- **Repeated candidates (item 2).** `--top` still counts the record's rows, so what a call fetches is unchanged. The
  counts are of distinct candidates, by page and picture (the API lists a page once per claim it reviews); the `--top` named is the smallest
  that leaves none out, which with repeated rows can be more than the number of candidates.
- **More than one call can fetch (item 2).** A reverse search holds up to 200 candidates of two URLs each, a call takes 50
  URLs: the warning then names the largest `--top` that is not refused, if any, and `--url` for the rest
  (`fetch.left_out`).
- **Summary limit (item 6).** A note is printed whole or not at all. The last line before the path counts what is not
  shown by kind (notes, warnings, other lines). Only `missing:` and `open:` are printed whole; other notes are cut at 400
  characters as before. Lines are 200 characters wide, so that several notes fit in the 25 lines.
- **Run folder in a path (item 7).** Recognised as the last parts of the run's own path, or as a path that leads to the run
  from the working directory. `board.py input set` follows the same rule and names its own argument, `--fetch`. A path
  on a Windows network share the run is not on gets no hint: looking there would open a connection.
- A claims run whose fact-check record holds no review gets no next step: there is nothing to fetch.

## Outcome

- `http.py`: an invalid host, given or redirected to, is one refused item. `fetch.py`: the warning for candidates left out,
  and each page's text path and number of reviews. `factcheck.py`: the next step of the run's mode, both in `--help`.
  `textmatch.py`: the names `fetch.py` writes. `board.py` and `board_evidence.py`: whole notes in a claims run, the hint for
  a path with the run folder.
- Tests: `tests/test_m10_04_script_messages.py` (new), by acceptance criterion. `docs/ARCHITECTURE.md` is current. The demo transcript
  (`docs/assets/readme/`) is regenerated: only the lines `fetch.py` prints changed.

## Follow-ups

- `references/claims-method.md` still says that `fetch.py` does not say what `--top` left out, that it prints only the
  addresses, that the next step `factcheck.py` prints is for media runs, and that the summary of `verdict` cuts long notes.
  By: M10-06 (as the deliverables say), with the docstring of
  `test_every_fetch_of_imported_addresses_names_their_number`.
