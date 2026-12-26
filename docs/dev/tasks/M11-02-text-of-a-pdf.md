# M11-02: The text of a PDF

- Status: done
- Tags: none
- Depends on: none
- Read first: `docs/decisions/0039-claims-mode-extended.md` section 2, `docs/SCRIPT-CONTRACT.md`, `scripts/fetch.py` (`Fetcher.fetch`,
  `_page`, `FetchItem`, `FetchNote`, `page_gave`, `summary_lines`), `irr_common/visible_text.py`, `irr_common/tools.py`
  (`run_tool`), `irr_common/outputs.py` (`fetched_file`)

## Goal

In a claims run, a fetched PDF gives its visible text, which can be quoted and compared like that of a web page.

## Deliverables

- `irr_common/pdf_text.py` (the child process's work and its caller), `scripts/fetch.py`, the pinned dependency in
  `pyproject.toml` and the PEP 723 header of `fetch.py`.
- `docs/DATA-SOURCES.md` or the dependency's place in the docs (version, licence), `docs/LIMITATIONS.md` (scans),
  `references/claims-method.md` (one sentence), synthetic PDF fixtures with the script that makes them.

## Interface

- **When.** The board's mode is `claims` and the body begins with `%PDF-` within its first 1024 bytes, whatever the content type
  says. In a media run, and in a run without a board, the outcome stays `unsupported_type`: page statements and credits of
  media mode are not made for PDFs.
- **Limits.** The body up to the client's 25 MiB; the first 300 pages; the text up to the existing limit for page text; 30 s for
  the child process. A limit reached is a note, never an error of the whole fetch.
- **The child process.** Python with the same interpreter, `-I`, through `run_tool`; the file's path in, UTF-8 JSON out. A crash, a
  time-out or malformed output gives the note `pdf_unreadable`. Nothing of the PDF is executed, no form is filled, no link followed.
- **Visible text.** Characters are read per page in PDFium's order and dropped when the render mode is invisible (3 or 7), when the
  fill (or the stroke, for stroked text) is fully transparent, when the size on the page is under 1 pt, or when the box lies outside
  the page's crop box. White text on an unknown background is kept and is a stated limit. PDFium's `U+0002` at a line end (a
  joined hyphenation) is removed; the lines and pages are joined with line breaks, then the text is cleaned as every page text is.
- **The item.** `outcome: fetched`, `kind: page`, the body in `pages/<sha>-<url8>.pdf`, the text in `.txt` beside it, the title
  from the document's metadata, marked untrusted. No AI statements, credits, images or reviews are read from a PDF.
- **Notes** (closed list extended): `pdf_no_visible_text` (a scan or an empty file), `pdf_page_limit`, `pdf_unreadable` (also for a
  file that needs a password). The summary line says "no visible text (a scan?)" for the first.
- **Version.** `pypdfium2==5.16.0`, exact, since the call that reads the render mode is marked experimental in PDFium. If a newer
  version is out, take it only when every test passes with it.

## Acceptance criteria

1. In a claims run, a two-page PDF with English, German and Ukrainian text gives a `.txt` whose words are the file's; a quote from it
   is accepted, carries `SOURCE_QUOTED`, and `textmatch.py` compares the page.
2. Text in render mode 3, transparent text, text of 0.5 pt and text outside the crop box is not in the `.txt`; a quote of it is
   refused. A PDF with such text only gives `pdf_no_visible_text` and no quotable page.
3. In a media run the same address gives `unsupported_type`, and no file is written.
4. A truncated file, random bytes after `%PDF-`, a file with a password and a child that hangs (a stand-in) each give
   `pdf_unreadable`, exit 0 for the fetch, and leave no process behind.
5. An HTML page served as `application/pdf`, and a PDF served as `text/html`, are each read as what they are.
6. The same file gives the same bytes of text twice. The fixtures are made by a script in the repository and hold no third-party
   content.
7. The inline-dependency check and `bash scripts/dev/verify.sh` pass, on Linux and in the `windows` workflow.

## Out of scope

Reading scans (OCR); tables as tables; images inside a PDF; PDFs in media mode; other document types.

## Decisions

- **Version 5.16.1**, not 5.16.0: it was out on 2026-12-26 and every test passes with it (`pyproject.toml`,
  `docs/DATA-SOURCES.md`).
- **Transparent groups.** Text in a form XObject that is drawn fully transparent counts as transparent, although PDFium
  reports the text itself as opaque (`irr_common/pdf_text.py`, `_unpainted`).
- **Hidden text objects are switched off before PDFium reads the text** (review): dropping their characters afterwards glued
  the visible ones around them ("12", hidden, "000" read "12000") and lost a visible line drawn over an identical hidden one.
- **Type 3 fonts** are measured by the font's largest glyph on the page (half a point at least), since their font size says nothing about their
  size on the page (review).
- **2 GiB of memory** for the child on Linux (review: 600 KB unpacked to 4 GB); macOS may refuse the limit, Windows has only
  the time limit.
- **"Outside the crop box"** means that the centre of the character's box is outside, so a line of which only a sliver
  reaches the page is dropped. The crop box is the one the page inherits, cut to the media box.
- **"Size on the page"** is the smaller of the glyph's two scales, so text squeezed flat is dropped too.
- **`text` is null** for `pdf_no_visible_text` and `pdf_unreadable`: no `.txt` is written, so there is nothing to quote. The text
  limit reuses the note of web pages, "visible text cut at 1,000,000 characters".
- **A web page that names `%PDF-`** in its first 1024 bytes stays a web page: HTML markup before the marker decides
  (`fetch.py`, `is_pdf`; review: any markup, not a list of tags).
- **Dates:** the server's `Last-Modified` is kept, as for pages; the PDF's own dates are not read.
- `is_claims_run` moved from `factcheck.py` to `irr_common/board_store.py`, since `fetch.py` asks the same.

## Outcome

- In a claims run `fetch.py` stores a PDF's visible text beside the file; it can be quoted, compared and set as the input like
  the text of a web page. Media runs and runs without a board refuse PDFs as before.
- The work and its caller are in `irr_common/pdf_text.py`: PDFium in a child process, with the spec's limits and one on memory.
- Fixtures are written at test time by `tests/fixtures/pdf_fixtures.py`; no binary is committed.
- Deviations: version 5.16.1, and hidden text is switched off before the page is read instead of dropped afterwards (Decisions).
- Not run: the `windows` workflow (criterion 7), which runs with the release checks (M11-90).

## Follow-ups

- Windows: the test of a hanging child does not check there that no process is left (criterion 4 is checked on Linux);
  look once on Windows with the release checks - by: M11-90
- A look at real PDFs from statistics offices and at older TeX files (Type 3 fonts), with the pilot - by: M11-90
- Text cut away by a clipping path or a mask, and text on a hidden layer, is kept (stated limits); drop it if the pilot meets
  such a file - by: M11-99
- Type 3 fonts, rare or crafted (review): a decimal point under about 4.7 pt that is the only glyph of its font on the page is
  lost ("3.5" reads "3 5"); one large glyph lets tiny text of the same font through; a font whose own matrix is uneven is
  misjudged; text of about 0.7-1 pt is kept. Look for them in the older TeX files and tighten if met - by: M11-90
