# WORK ORDER — hwp-control improvements (field feedback round 1)

Audience: an AI coding agent working in this repository. Terse by design.
Baseline: commit `1d38747`. Inputs: `dev/improvements/feedback/field-notes-reformat.md` (= **N**, items A1–A7, C) and `dev/improvements/feedback/field-feedback-edit.md` (= **F**, items 1.1–3.7).
Acceptance: `dev/improvements/verify_improvements.py` (= **V**). Every contract below that V checks is marked `[V:ID]`.

---

## 0. Rules (read first)

1. **V is the contract.** Do not edit V to make a check pass. If you believe a check is wrong, leave it failing, explain why in the final report, and continue.
2. Run `python dev/improvements/verify_improvements.py` before starting (baseline: R01–R07, W04.a, W12.a PASS; everything else FAIL) and after each phase. `--only W3,R` runs a subset; `-v` prints tracebacks; `--keep` keeps the fixture (`fixture_보고서.hwpx`) for inspection.
3. R-checks (existing behaviour) must stay PASS at every commit.
4. Stdlib only in `scripts/` (plus the existing optional `olefile`, `pyhwpx`, `pywin32`). No lxml, PIL, PyMuPDF. Python ≥ 3.9 syntax. `[V:W04.a]`
5. Keep every existing command, option, output line, and exit code backward compatible. New behaviour = new subcommand or new option. Exit codes stay: 0 verified, 1 verification failed (output untouched), 2 usage/target/environment error (nothing written), 3 Hangul timeout.
6. Every new **editing** command follows the existing pattern: edit in memory → write temp package → reopen → verify (requested change present, everything else unchanged, manifest OK, object inventory as expected) → `os.replace` onto the output. On any problem: print `PROBLEM:`/`DIFF:` lines, `FAIL …`, exit 1, output untouched. Default output `<src>_edited.<ext>`, `--out`, `--in-place` (same semantics as today).
7. Validation of arguments happens **before** Hangul is launched (V runs on Linux and relies on this for usage-error checks).
8. Every new XML command in `hwpx_edit.py` must also be reachable from `hwp_com.py` through the existing XML route (`XML_COMMANDS` + `cmd_xml`): Hangul exports HWPX → `hwpx_edit` edits → Hangul saves `.hwp`/`.hwpx` → read back and compared.
9. Work on branch `claude/lucid-hawking-loo41e` (or the branch you are told). Commit per phase with a message naming the W-IDs. Do not push to `main`.
10. You probably have no Hangul. Implement COM parts carefully, keep pure logic in importable functions (V unit-tests them), and add selftest steps (W60) for live verification by a human on Windows. Report clearly which parts are verified only statically.

## 1. Already present — do NOT rebuild

| Request | Existing | Action |
|---|---|---|
| N-A1 per-page first line without PDF | `hwp_com.py pages` (uses `GetPageText`), `layout-diff` | extend only (W45) |
| F-1.6 `insert-before`/`--like` | `insert-after --like` exists | add `insert-before` only (W33) |
| F-1.3 fill into `<hp:run/>` without `hp:t` | already works (V W12.a PASS at baseline) | keep; improve refusal message (W12) |
| N-A3 zip rewrite preserving ZipInfo | `hwpx_edit.write_package` already passes the original `ZipInfo` | move into `hwpx_lib` (W03) |
| N-A7 default output `_edited`, temp workspace | `resolve_paths`, `workspace()` | document only (W51) |

---

## 2. Work items

### Phase 0 — foundation

**W01 UTF-8 console output** (N-A6, F-3.1) `[V:W01.a–c]`
- In each of `hwp_com.py`, `hwpx_check.py`, `hwpx_edit.py`, `hwp_text.py` (and new entry scripts): first statement of `main()` (before argparse can print):
  `sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")` and `sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")` (guard with `hasattr`). Write both calls literally in each script — V greps for `stdout.reconfigure(…encoding="utf-8"` and `stderr.reconfigure(…encoding="utf-8"`. Do it in `main()`, not at import (importing must not change the caller's streams).
- Reason: `python -I` ignores `PYTHONUTF8`; cp949 consoles crash or escape `⏎`.
- SKILL.md: remove the sentence that `⏎` prints as `⏎` under cp949 (`[V:W51.a]` checks it is gone); state output is always UTF-8.

**W02 Version** (F-3.7) `[V:W02.a–b]`
- Add `VERSION` (single line `X.Y.Z`; use `1.1.0`) and `CHANGELOG.md` with heading `## [1.1.0] - YYYY-MM-DD` listing changes by W-ID; add a `## [1.0.0]` entry describing baseline `1d38747`.
- Every script supports `--version` → prints `hwp-control X.Y.Z` (read `VERSION` relative to the script folder; fallback `unknown`), exit 0.
- `hwp_text.py`: import `olefile` lazily (inside the functions that need it) so `--help`/`--version` work without it; keep the current error text when it is missing and needed.

**W03 Shared HWPX library `scripts/hwpx_lib.py`** (N-A3) `[V:W03.a–e]`
Stdlib + `xml.etree.ElementTree`. Public API (exact names):
- `NS` (hh, hc, hp, hs), `register_namespaces()`.
- `read_part(path, name) -> Element`; `serialize(root) -> bytes` (XML declaration, UTF-8, registered prefixes); `strip_layout(node)` (remove `hp:linesegarray` from every `hp:p` under node).
- `write_package(src, dst, edited: dict[str, bytes], added: dict[str, bytes] | None = None)`: copy every entry of `src` in order with its original `ZipInfo` (compress_type, date_time), replacing bytes for names in `edited`; append `added`; `mimetype` first and `ZIP_STORED`.
- `class HeaderRegistry(header_root)` — attribute `.root`:
  - `clone(kind, src_id, attrs: dict) -> str` for kind in `charPr|paraPr|borderFill`: deep-copy the definition with `id=src_id`, apply attribute changes; if the result equals (canonical XML ignoring `id`) an existing definition return that id (with `attrs` empty this returns `src_id`); else append with id = max+1, update parent `itemCnt`. Cache for speed.
  - `derive_char(target_id, keep_from_id) -> str`: charPr = target's definition, but `textColor` attribute and the child elements `bold, italic, underline, strikeout, supscript, subscript` (present/absent and their attributes) taken from `keep_from_id`; deduplicated like `clone`.
  - `item_count_problems() -> list[str]` (`itemCnt` vs children for charProperties, paraProperties, borderFills, styles); `sync_item_counts()`.
- Table walker:
  - `iter_tables(roots) -> list[(part, root, tbl)]` in the same order and indices as `hwpx_check.table_specs` (document order, nested included).
  - `table_cells(tbl) -> list[Cell]`, `Cell = namedtuple("Cell", "tc row col row_span col_span width height")`, the table's own cells only (not nested).
  - `column_widths(tbl) -> list[int | None]` length `colCnt`: from colSpan=1 cells; then repeatedly solve merged cells whose span has exactly one unknown column (`width − sum(known)`); `None` if unresolved.
  - `nested_tables(tc) -> list[tbl]`: `hp:tbl` elements inside the cell's own paragraphs, not deeper ones.
- `hwpx_edit.py` imports these; no private copies of `write_package`, `serialize`, `strip_layout` (re-export by import is fine). Refactor `hwpx_edit.table_cells` callers onto the lib or keep it as a thin wrapper.

### Phase 1 — edit with guards, verify in one step (F priority 1)

**W10 `replace-batch` with hit-count guard and scope** (F-1.1) `[V:W10.a–d]`
- `hwpx_edit.py replace-batch FILE --pairs TSV [--out|--in-place]`.
- TSV (UTF-8, BOM allowed): `OLD<TAB>NEW[<TAB>COUNT[<TAB>SCOPE]]`; blank lines ignored. `COUNT`: integer, or empty/`*` = any ≥ 1. `SCOPE`: `all` (default) | `cell T:R:C` (that cell's own paragraphs) | `@N` (body paragraph N and everything nested in it: cells, captions, notes).
- Pairs apply top to bottom; a pair's count is measured in its scope on the text **as left by earlier pairs**. Matching = `hwpx_check.occurrences` semantics (across runs; an occurrence spanning tab/line break/field/object is an error).
- Plan all pairs first. If any COUNT mismatches or OLD is absent: print one line per bad pair, `ERROR: line <n>: expected <COUNT> x 'OLD' in <scope>, found <k>`, exit 2, write nothing. Lines with no problem must not be listed.
- Success: one line per pair `PAIR <n>: <k> x 'OLD' -> 'NEW' [<scope>]`, then the usual `OK …` line. Verification: every paragraph not targeted unchanged; targeted paragraphs equal the planned text; tables/objects unchanged.
- `hwp_com.py replace --pairs TSV`: 2-column files keep today's `AllReplace` behaviour; a file with any 3rd/4th column is routed through the XML route as `replace-batch`. Update `replace --help` to describe `COUNT` and `SCOPE`.

**W11 `set-cell` with expectation** (F-1.2) `[V:W11.a–b]`
- `hwpx_edit.py set-cell FILE T:R:C NEW --expect OLD [--loose] [--collapse]` (`--expect` required; `--expect ""` for an empty cell).
- Current value = `hwpx_check.block_text(tc, tables=False)` (paragraphs joined by `\n`). Must equal OLD exactly (`--loose`: compare with all whitespace removed). Else exit 2 with `ERROR: … cell T:R:C holds '<current>' …`.
- Refuse (exit 2) a cell holding any object or field (`hp:tbl`, `hp:pic`, `hp:ctrl` other than `autoNum`, `hp:fieldBegin`, drawing objects); name the element.
- Cell with >1 paragraph: exit 2 mentioning `--collapse`; with `--collapse` keep the first paragraph, drop the others.
- Write NEW into the first paragraph: keep the `charPrIDRef` of the first run that has text (else the first run); remove text from other runs; `\n` in NEW → `hp:lineBreak`; strip that paragraph's linesegarray. Verify: only that cell's text changed.

**W12 Fill refusal message** (F-1.3) `[V:W12.a–b]`
- Keep current behaviour (empty run without `hp:t` is fillable). When `set_cell_text` refuses, the message must name the blocking element(s) as `hp:<localname>` (e.g. `hp:tbl, hp:pic`) and point to `set-cell`.

**W13 Page-count guard** (F-3.2, N-A4) `[V:W13.a–c]`
- `hwp_com.py`: `--expect-pages N|same` on `convert`, `replace`, `fill`, `rebuild`, and every XML-route command (`width`, `delete-range`, `move-range`, `insert-after`, `insert-before`, `join`, `page-break`, `set-cell`, `delete-row`, `col-width`, `cell-margin`, `replace-batch`, `renumber`, `numbering`).
- Pure function `hwp_com.page_guard(spec, before, after) -> list[str]`: `spec None` → `[]`; `"same"` → problem if `after != before`; digits → problem if `after != int(spec)`; anything else → `ValueError`. Problem text contains `page count`.
- Bad value → exit 2 before launch, message contains `expect-pages`. A guard problem is a verification failure (exit 1, output untouched).

**W14 Object inventory** (F-3.4, F-priority 1) `[V:W14.a–c]`
- `hwpx_check.py objects FILE` → one line `OBJECTS key=value …` with counts (local tag names, whole package incl. header/footer/notes): `tbl tc pic equation ole container rect ellipse line arc polygon curve connectLine textart video chart autoNum newNum fieldBegin footNote endNote header footer`, plus `bindata` = ZIP entries under `BinData/`. Zero counts may be omitted.
- `hwpx_check.py objects BEFORE AFTER [--allow TAG=DELTA …]` → `DELTA <tag> <before> -> <after> (<±n>)[ allowed]` per changed key, then `objects identical` or `<n> difference(s)`; exit 1 if any delta not allowed.
- `hwpx_check.py` may switch to argparse; keep all current invocations and outputs working (R-checks).
- Every `hwpx_edit` editing command verifies the inventory of its temp output against `before + expected_delta` and prints on success one line: `OBJECTS same` or `OBJECTS <tag> <±n>, … (expected)`. Expected deltas: `delete-range` = objects inside the removed paragraphs (negative); `delete-row` = removed `tc` (and objects in them); `renumber` = added `newNum`; all others 0. Unexpected delta → `PROBLEM:` + exit 1.

**W15 One-step edit verification and HWP round trip** (F-3.4, N-A4) `[V:W15.a–b]`
- `hwpx_check.py verify-edit BEFORE AFTER [--allow TAG=DELTA …] [--max-changed N]`. Checks: manifest, object inventory (with `--allow`), forced breaks, paragraph text diff. `changed` = Σ over non-equal opcodes of `max(removed, added)` of the paragraph-level SequenceMatcher used by `diff`. Prints the `diff` lines (capped at 40) and last line:
  `RESULT OK|FAIL verify-edit changed=<n> objects=<same|allowed|diff> bindata=<same|diff> breaks=<same|diff> manifest=<ok|bad>`. FAIL (exit 1) when objects/bindata diff, manifest bad, or changed > max.
- `hwp_com.py rebuild ORIGINAL EDITED.hwpx --out OUT.(hwp|hwpx) [--allow …] [--max-changed N] [--expect-pages …]`: for an HWPX edited by any external tool. EDITED not `.hwpx` → exit 2 before launch (message contains `.hwpx`). Steps: snapshot ORIGINAL; open EDITED in Hangul; save candidate; snapshot candidate; (a) candidate vs EDITED must be identical (text, tables, breaks, inventory) — Hangul must not have dropped anything; (b) ORIGINAL vs candidate through the `verify-edit` logic. Publish or fail as usual. This replaces the user's hand-written post-check (F-3.4).

**W16 Page images and contact sheet** (F-3.3, F-priority 1) `[V:W16.a–c]`
- New `scripts/imgutil.py` (stdlib: struct, zlib): `read_bmp(data) -> (w, h, rows)` (24/32-bit BI_RGB, bottom-up and top-down; rows = top-down RGB bytes), `crop(w, h, rows, box)` (`box=(x0,y0,x1,y1)` px, end-exclusive), `write_png(w, h, rows) -> bytes` (8-bit RGB), `bmp_to_png(data, clip=None)`, `mm_to_px(mm, dpi) = round(mm / 25.4 * dpi)`, `contact_sheet(images, columns=2, gap=8, background=(255,255,255)) -> (w, h, rows)`: uniform cells of max width × max height, row-major, image at the cell's top-left, `gap` px between cells, no outer border.
- `hwp_com.py render FILE (--page N | --pages A-B) (--out PNG | --outdir DIR) [--dpi 150] [--clip X0,Y0,X1,Y1]` (clip in mm from page top-left). Use COM `CreatePageImage(path, pgno, resolution, depth=24, format="bmp")` (verify live whether `pgno` is 0- or 1-based and document it), then `imgutil`. Bad `--clip` → exit 2 before launch, message contains `clip`.
- `hwp_com.py layout-diff … --render-changed DIR [--render-limit 6]`: PNGs of the first divergent pages of both files plus `contact_sheet.png` (before | after per row).

### Phase 2 — captions, numbering, references (F priority 2)

Model (document in W50): objects (`hp:tbl`, `hp:pic`, `hp:equation`, other drawing objects with `numberingType`) whose `numberingType != NONE` consume the next number of their type in document order (nested objects included). `hp:ctrl/hp:newNum num=K numType=T` sets the next number of type T to K. A caption's `hp:autoNum` displays its parent object's number. Typed prefix = text in the caption paragraph before the `autoNum` (e.g. `<표 3.7.`). **Key** = prefix with leading `<` and whitespace removed, kind word separated by one space, + effective number: `<표 1.1.` + 1 → `표 1.1.1`. Kind words: `표, 그림, 수식, 사진, Table, Figure`.

**W20 `captions`** (F-2.1, N-C) `[V:W20.a–b]`
- `hwpx_check.py captions FILE [--json]`. One record per caption containing an `autoNum`, document order: `label` (as `text --structure`, e.g. `@3 caption table 0`, `@5 caption`), `type` (TABLE|PICTURE|EQUATION), `prefix` (raw), `key`, `num` (stored int), `effective` (int), `flags` ⊆ `MISMATCH` (num ≠ effective), `DUPLICATE` (same key twice), `LEADING-EMPTY` (an empty paragraph before the caption text), `NO-PREFIX`.
- Text output per record: `CAPTION [<label>] <TYPE> key='<key>' num=<n> effective=<e>[ <FLAG>…]`, then `captions: <n>, flagged: <m>`. Exit 1 if any MISMATCH or DUPLICATE, else 0.

**W21 `numbered`** (F-2.1) `[V:W21.a]`
- `hwpx_check.py numbered FILE [--json]`: every object with `numberingType != NONE`, document order. JSON: `index` (from 0), `label`, `tag` (local name), `numberingType`, `in_cell` (bool: inside any `hp:tc`), `caption` (bool: has `hp:caption` with autoNum), `effective`. Text: `OBJECT <index> [<label>] <tag> numberingType=<T> in_cell=<0|1> caption=<0|1> effective=<n>`; add `NOTE:` for in-cell numbered objects without caption ("consumes a caption number").

**W22 `refs`** (F-2.1) `[V:W22.a]`
- `hwpx_check.py refs FILE [--json] [--expand-ranges]`. Scan every entry except captions with `<\s*(표|그림|수식|사진|Table|Figure)\s*(\d+(?:\.\d+)*)\s*(?:\([^)]*\))?\s*>`; `<A>~<B>` yields both endpoints (`--expand-ranges` also every number between, same prefix, last component). Compare key with the `captions` keys.
- JSON records: `label`, `text` (matched ref), `key`, `status` (`OK|MISSING`). Text: `REF [<label>] '<text>' key='<key>' OK|MISSING`, last line `refs: <n> checked, <m> missing`. Exit 1 if any missing.

**W23 `renumber` and `numbering`** (F-1.7, F-2.1) `[V:W23.a–b]`
- `hwpx_edit.py renumber FILE --restart PARA [--restart PARA …] [--type TABLE,PICTURE|all] [--sync-only]`: PARA = body paragraph (`@N` or leading text, as other commands). Insert `<hp:ctrl><hp:newNum num="1" numType="T"/></hp:ctrl>` as first child of the paragraph's first run (after `secPr`/`colPr` ctrls in a section's first paragraph) for each type in `--type` (default `TABLE,PICTURE`; `all` adds EQUATION); skip types already reset there. Then resync every caption `autoNum num` to its effective number. `--sync-only`: resync only. Verify: text unchanged, `captions` has no MISMATCH, inventory delta = added newNum.
- `hwpx_edit.py numbering FILE (--object N … | --in-cells) --type NONE|TABLE|PICTURE|EQUATION [--force]`: set `numberingType`; `N` = `numbered` index; `--in-cells` = numbered objects inside cells without caption. Setting NONE on an object whose caption has an `autoNum` → exit 2 mentioning `--force`. Resync stored nums afterwards.
- Typed prefixes are edited with `replace-batch` (document the recipe in W50).

**W24 Korean report conventions doc** (F-2.1 particles, N-C) `[V:W24.a]`
- New `references/report-conventions.md`, linked from SKILL.md: caption convention (`chapter.section.number`, typed prefix + autoNum, newNum per section), and the particle rule after numbers: choose by the reading of the last digit/unit — table of digits 0–9 (영 일 이 삼 사 오 육 칠 팔 구) with 받침 yes/no and the pairs `은/는, 이/가, 을/를, 와/과, 으로/로` (ㄹ받침 1/7/8 take `로`); also 십/백/천/만 and common units (%, m, km, kg, 원, 개, 명, 년, 월, 일). Example: `<그림 4.4.5>는`, `<표 3.1>을`, `10%를`.

### Phase 3 — table edits, lint (F priority 3)

**W30 `delete-row`** (F-1.4) `[V:W30.a–b]`
- `hwpx_edit.py delete-row FILE --table T --row R [--count N]`. Remove rows R…R+N−1: `rowCnt −= N`; later `rowAddr −= N`; a cell starting above and spanning into the range → `rowSpan` and `cellSz height` reduced by the removed part; a cell **starting** in the range with `rowSpan` reaching beyond it → exit 2 (message contains `rowSpan`); table `hp:sz height −=` removed row heights (row height = height of a rowSpan-1 cell in it); strip linesegarray in the table. Verify: expected table spec, other text unchanged, inventory delta.

**W31 `col-width`** (F-1.5, F-2.3, N-A5.1/A5.5) `[V:W31.a–b]`
- `hwpx_edit.py col-width FILE --table T --col C (--hu N | --mm X) --take-from C2 [--force]`. Widths from `hwpx_lib.column_widths` (unresolvable → exit 2). New C = N, C2 −= (N − old C). Every cell whose span covers C or C2 gets width = sum of its columns' new widths; table `hp:sz width` unchanged. Refuse (exit 2): C2 below 283 HU (1 mm); C2 holds a nested table (message contains `nested` and `--force`) unless `--force`.

**W32 `cell-margin`** (F-1.5, F-2.2, N-A5.1/A5.2) `[V:W32.a–b]`
- `hwpx_edit.py cell-margin FILE --table T [--left N] [--right N] [--top N] [--bottom N] [--mm] [--cells]` (HU by default; `--mm` reads values as mm).
- Default: set `hp:inMargin` attributes given. `--cells`: set every own cell's `hp:cellMargin` attributes given and `hasMargin="1"`.
- NOTEs (exit 0): (a) without `--cells` and every cell has `hasMargin="1"`: `NOTE: … hasMargin=1 … no visible effect; use --cells`; (b) left+right grows and some column's text width (col width − effective left − right) < 3969 HU (14 mm): `NOTE: column <c> text width <w> HU (<mm> mm) is narrow; numbers may wrap …`; (c) top/bottom grows: `NOTE: row heights grow; the page count may change; check with layout-diff`.

**W33 `insert-before`** (F-1.6) `[V:W33.a]`
- `hwpx_edit.py insert-before FILE ANCHOR TEXT [--like PARAGRAPH]`, mirror of `insert-after`; new paragraphs get `pageBreak="0"`; the anchor keeps its forced break; refuse before a section's first paragraph (exit 2).

**W34 `lint`** (F-2.2, F-2.3, N-A5) `[V:W34.a–c]`
- `hwpx_check.py lint FILE`. Lines `LINT <code> <ERROR|WARN> [<location>] <message>`; last line `lint: <e> error(s), <w> warning(s)`; exit 1 iff errors.
  - L001 WARN: table `inMargin` all 0, some own cell `hasMargin="0"` with non-zero `cellMargin` (margins ignored; text touches borders).
  - L002 WARN: column text width < 3969 HU and a cell in it holds numeric text (`^[\d.,/%+\-~() ]+$`, ≥ 3 chars).
  - L003 ERROR: `itemCnt` mismatch in header.xml.
  - L004 ERROR: `charPrIDRef`, `paraPrIDRef`, `borderFillIDRef`, `styleIDRef` used in sections but undefined; `binaryItemIDRef` not in the manifest.
  - L005 WARN: object in a cell with `numberingType != NONE` and no caption.
  - L006 WARN: summed width of pictures in one cell paragraph > the cell's text width.
  - (optional) L007 WARN: heading-like paragraph (style name starts `개요`) without `keepWithNext` — only if cheap.

### Phase 4 — COM operation (F priority 4, N-A1/A2/A4)

**W40 Completion signal** (N-A2) `[V:W40.a]`
- All `hwp_com.py` subcommands: `--done-file PATH`, `--log PATH`. Last stdout line always: `RESULT <OK|FAIL> <cmd> exit=<code> pages=<n|-> out=<path|->` (OK iff exit 0). `--log` tees all stdout/stderr. `--done-file` is written atomically (temp + replace) with exactly that last line, on every exit path: success, verification failure, `ComError`, unexpected exception, and the watchdog (exit 3: write before `os._exit`).

**W41 Progress** (F-3.3) `[V:W41.a]`
- stderr lines `PROGRESS <elapsed>s <stage>`; first one `PROGRESS 0s start <cmd>` before launching Hangul; stages at least: launch, open, export, reopen, verify, and every 30 s while waiting on a long COM call where feasible. `--quiet` (common option on every subcommand) suppresses them. Never on stdout.

**W42 Hwp.exe hygiene** (N-A2, F-3.6) `[V:W42.a]`
- Pure helpers in `hwp_com`: `parse_tasklist_csv(text) -> sorted unique list[int]` (output of `tasklist /FI "IMAGENAME eq Hwp.exe" /FO CSV /NH`; the "INFO: No tasks…" line → `[]`); `stale_pids(registry, running) -> sorted(set(registry) & set(running))`.
- `probe` prints `Hwp.exe running: <pid, …|none>` (non-Windows: `Hwp.exe running: n/a (not Windows)`).
- `hwp_session`: list PIDs before launch; the new PID = after − before; record it in `<tempdir>/hwp-control/launched_pids.json` and remove it after a clean quit; print `NOTE: Hwp.exe already running before launch (PIDs …); left untouched` when pre-existing; on timeout or failed quit, kill **only** the recorded PID. `--kill-stale` (all commands): kill PIDs from the registry that are still running (previous runs' orphans) and print `KILLED stale Hwp.exe <pid>`. Never touch any other Hwp.exe (the user's own windows).

**W43 PDF page range** (N-A1, F-3.3) `[V:W43.a]`
- `convert … --pages A-B` only with `.pdf` output (else exit 2, message mentions `pdf`). Implement via the print-to-PDF action with a custom range (probe the action/parameter names live; if unsupported on the installed version, exit 2 with a clear message — never silently export everything).

**W45 Faster, sharper page comparison** (N-A1) `[V:W45.a]`
- Pure helpers in `hwp_com`: `normalize_line(s)`: strip leading bullets `-–—◦•⦁·∙○●▪■□◆◇※` and spaces repeatedly, then remove all whitespace. `first_divergence(rows_a, rows_b, raw=False) -> (page_1based, first_a, first_b)` or `(None, None, None)`; compares `normalize_line(row["first"])` (raw: exact), missing page → `None` on that side, returns the original strings. `parse_page_range("3-5") -> (3, 5)`, `"4" -> (4, 4)`, invalid/zero/descending → `ValueError`. `first_body_line(lines, exclude) -> str`: first line whose normalized form is not in normalized `exclude` and is not a page number (`^[-–—\s]*\d+[-–—\s]*$`, `^\d+\s*/\s*\d+$`); `""` if none.
- `pages FILE [--range A-B] [--tsv]` (`--tsv`: `<page>\t<chars>\t<first>` lines). Exclude header/footer text (from the document's `[@N header|footer]` entries) via `first_body_line`.
- `layout-diff`: print `FIRST-DIVERGENCE page=<n> before=<repr> after=<repr>` (or `FIRST-DIVERGENCE none`) right after the `pages:` line; use normalization unless `--raw`.
- Acceptance (live): 100-page document → seconds, output < 10 KB.

**W47 Batch convert** (N-A4) `[V:W47.a]`
- `convert FILE [FILE …] (--out OUT | --outdir DIR --to hwp|hwpx|pdf) [--expect-pages N|same] [--pages A-B]`: one Hangul session; per file `CONVERT <src> -> <out> pages <before> -> <after> OK|FAIL[ <reason>]`; exit 1 if any FAIL. `--out` with several files → exit 2 mentioning `--outdir`. Output name in `--outdir`: `<stem>.<ext>`; refuse to overwrite a source.

**W48 `--merge-cells`** (F-3.5) `[V:W48.a]`
- `hwpx_check.py text --structure --merge-cells`, `hwp_text.py --structure --merge-cells`, `hwp_com.py info --structure --merge-cells`: consecutive lines with the same cell label (`… table T (r,c)`) are printed once, texts joined with ` | `.

### Phase 5 — documentation (F priority 5, N-A5/A7)

**W50 `references/hwpx-xml-editing.md`** `[V:W50.a]` — add sections with these exact headings:
- `## Layout drift checklist`: numbered list (≥ 9) of N-A5 items 1–9, each with cause, detection, fix; must mention `inMargin`, `lineSpacing`, `treatAsChar`, `keepWithNext`, nested tables, pictures, and `layout-diff`.
- `## Cell margin precedence`: `hasMargin="0"` → `hp:cellMargin` ignored, table `hp:inMargin` applies; `hasMargin="1"` → own `cellMargin`; link `lint` L001 and `cell-margin`.
- `## Narrow columns`: F-2.3 fix = widen the column and narrow a neighbour in every row (`col-width`), not character spacing.
- `## Caption numbering`: the model above, `autoNum`, `newNum`, `numberingType`, in-cell pictures consuming numbers, and the commands `captions`, `numbered`, `refs`, `renumber`, `numbering`, plus the typed-prefix recipe with `replace-batch`.

**W51 SKILL.md** `[V:W51.a]`
- Fast-path rows for every new command/option: `replace-batch, set-cell, delete-row, col-width, cell-margin, insert-before, renumber, numbering, captions, numbered, refs, objects, verify-edit, lint, rebuild, render, --expect-pages, --done-file, --merge-cells, --outdir`.
- Rule: always pass **absolute paths** (the agent's shell may reset its working directory).
- New heading `## Output locations` (N-A7): scratch/check files (PDF, PNG, temp HWPX) go to the system temp dir or a dedicated work folder, never next to the deliverable; deliverable = `--out` or `<name>_edited.<ext>`; never overwrite the original.
- UTF-8 output statement (W01); recommended long-job pattern: `--done-file`, `--log`, `--expect-pages same`.
- Keep SKILL.md < 320 lines: move detail into references.

**W53 README.md + CHANGELOG.md** `[V:W53.a]` — README lists the new commands (`replace-batch`, `set-cell`, `captions`, `verify-edit`, `rebuild` at least); CHANGELOG entries by W-ID.

### Phase 6 — live selftest

**W60 Extend `hwp_com.py selftest`** `[V:W60.a, live only]`
Add steps with exactly these labels (V looks for `PASS <label> (exit`): `convert --batch`, `convert --expect-pages same`, `expect-pages guard fails` (expect exit 1), `convert pdf --pages`, `pages --range --tsv`, `layout-diff first divergence`, `render page`, `rebuild`, `replace --pairs counts (hwp)`, `set-cell (hwp)`, `delete-row (hwp)`, `col-width (hwp)`, `cell-margin (hwp)`, `insert-before (hwp)`, `renumber (hwp)`, `done-file`. Extend `build_sample` as needed (e.g. a 3×3 table, a caption) and keep all existing steps. Update the selftest count in SKILL.md.

---

## 3. Order and commits

| Phase | IDs | Commit message prefix |
|---|---|---|
| 0 | W01 W02 W03 | `Foundation: UTF-8 output, VERSION, hwpx_lib` |
| 1 | W10–W16 | `Guarded batch edits, set-cell, page guard, object inventory, verify-edit, rebuild, render` |
| 2 | W20–W24 | `Captions, numbering, reference checks` |
| 3 | W30–W34 | `Table row/column/margin edits, insert-before, lint` |
| 4 | W40–W48 | `COM: done-file, progress, PID hygiene, page ranges, batch convert, merge-cells` |
| 5–6 | W50–W60 | `Docs and selftest` |

Run V after each phase; all R-checks and that phase's W-checks must PASS before committing. Run each script's `--help` once after argparse changes.

## 4. Definition of done

- `python dev/improvements/verify_improvements.py` → `fail=0` (on Linux only W60.a SKIPs).
- `python -m py_compile scripts/*.py` clean.
- No new third-party imports; `hwpx_edit.py`/`hwpx_check.py` still run with plain `python -I -B` from any directory.
- Final report (in chat, also appended to CHANGELOG under the version): per W-ID → done / partial / not done, with what is verified statically only (COM parts), any V check you believe is wrong and why, and the exact Windows command list for a human to run live: `python -B scripts/hwp_com.py selftest` and `python dev/improvements/verify_improvements.py --live`.
