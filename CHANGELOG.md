# Changelog

## [1.1.1] - 2026-12-18

Fixes from field use (`dev/improvements/feedback/field-feedback-bindata.md`).

- `hwpx_check.py verify-edit` and `hwp_com.py rebuild` compared BinData by
  entry name. Hangul renumbers BinData entries when it saves, so an unmodified
  document with pictures failed and nothing was written (field reports: 28
  problems on a document whose 24 BinData entries and 45 pictures were all
  unchanged; `보고자료양식`, where `image2.jpg` and `image3.jpg` traded names
  after HWPX -> HWP -> HWPX). BinData is now compared by content (SHA-256):
  entries that were only renamed, renumbered, duplicated, or merged pass, with
  a `NOTE` saying so (no such `NOTE` when the names did not change). Every
  object with an `instid` (picture, OLE object, shape with an image fill) must
  still show the content it showed before; this also catches two pictures
  swapped and a picture pointed at other BinData, which the old check passed.
  When every picture position still shows the same content but instids now
  name other objects (reassigned by a save), that is a `NOTE`, not a failure.
  `--allow bindata=N` now counts distinct contents.
- `identical_problems` (rebuild: EDITED vs the package Hangul saved) still
  compares only the number of BinData entries; its docstring now says so. A
  content check there waits for a live check that Hangul keeps picture bytes
  when it saves an externally edited file.
- `--out` in a folder that does not exist: `hwp_com.py` ran Hangul and ended
  with "Hangul did not write … (save_as returned False)"; `hwpx_edit.py`
  finished the edit and then crashed (exit 1). Both now stop first with exit 2
  and `output folder does not exist: …`; nothing is created.
- `hwp_com.py --log` in a missing folder crashed before the `RESULT` line and
  the done file; the folder is now created, as for `--done-file`. A log file
  that cannot be opened ends with exit 2, a `RESULT` line, and the done file.
- `selftest`: the sample gets two small pictures, and the `rebuild` step now
  also requires them, so it exercises BinData (still 42 steps).
- `verify_improvements.py`: B01.a (renamed or renumbered entries, references
  that follow their images, reassigned instids: pass), B01.b (replaced,
  missing, swapped, re-pointed, deleted pictures fail), B01.c (a duplicated
  picture passes with `--allow pic=1`; new content needs `--allow bindata=1`),
  B02.a (`--out` in a missing folder), B02.b (`--log` in a missing folder).
- README and SKILL.md: `verify-edit` and `rebuild` compare BinData by content;
  the `output folder does not exist` message; the selftest sample.

### Status (1.1.1)

- Offline: `python dev/improvements/verify_improvements.py` → pass=69 fail=0
  skip=1 (W60.a needs `--live`). B01.a–c and B02.a–b fail on 1.1.0.
- Not run on Hangul yet. The live test of 2026-12-18 ran 1.1.0 (`main`): its
  `rebuild` failure on `보고자료양식` and the missing `NOTE` are 1.1.0
  behaviour. The field report's own fix (another implementation of the same
  design) passed `rebuild` on an unmodified 45-picture document and
  `selftest` 42/42. Still to run live: `selftest` with the new sample
  pictures, and `rebuild` on `보고자료양식`.

## [1.1.0] - 2026-12-16

Phase 0 — foundation (work order `dev/improvements/WORK_ORDER.md`).

- W01: UTF-8 console output. Every script reconfigures stdout and stderr to
  UTF-8 (`errors="backslashreplace"`) at the start of `main()`, so `⏎` and
  Korean paths print correctly on cp949 consoles and under `python -I`.
- W02: `VERSION` file and this changelog; `--version` on every script prints
  `hwp-control X.Y.Z`. `hwp_text.py` imports `olefile` lazily, so `--help` and
  `--version` work without it.
- W03: new `scripts/hwpx_lib.py` shared library (`read_part`, `serialize`,
  `strip_layout`, `write_package` with original ZipInfo, `HeaderRegistry`,
  table walker `iter_tables` / `table_cells` / `column_widths` /
  `nested_tables`). `hwpx_edit.py` now uses it instead of private copies.

Phases 1–4 — guarded edits, captions, table edits, COM operation.

- W10: `hwpx_edit.py replace-batch --pairs TSV` (OLD, NEW, COUNT, SCOPE `all|cell T:R:C|@N`; every mismatch listed, nothing written); `hwp_com.py replace --pairs` routes 3/4-column files through it.
- W11: `set-cell T:R:C NEW --expect OLD [--loose] [--collapse]` rewrites a plain-text cell only when it holds the expected text.
- W12: `fill` refusals name the blocking element (`hp:tbl`, `hp:pic`, …) and point to `set-cell`.
- W13: `--expect-pages N|same` on `convert`, `replace`, `fill`, `rebuild` and every XML-route command; `hwp_com.page_guard`.
- W14: `hwpx_check.py objects FILE [AFTER] [--allow TAG=DELTA]`; every `hwpx_edit` command checks the object inventory and prints `OBJECTS same` / `OBJECTS <tag> <±n>, … (expected)`.
- W15: `hwpx_check.py verify-edit BEFORE AFTER [--allow] [--max-changed]`; `hwp_com.py rebuild ORIGINAL EDITED.hwpx --out OUT` saves an externally edited HWPX through Hangul and verifies it.
- W16: `scripts/imgutil.py` (BMP→PNG, crop, contact sheet); `hwp_com.py render`; `layout-diff --render-changed DIR`.
- W20: `hwpx_check.py captions [--json]` with MISMATCH, DUPLICATE, LEADING-EMPTY, NO-PREFIX flags.
- W21: `hwpx_check.py numbered [--json]` lists numbered objects (in-cell, caption, effective number).
- W22: `hwpx_check.py refs [--json] [--expand-ranges]` checks `<표 1.2.1>` references against caption keys.
- W23: `hwpx_edit.py renumber --restart PARA [--type] [--sync-only]` (newNum + caption resync) and `numbering (--object N | --in-cells) --type … [--force]`; both on the `hwp_com.py` XML route.
- W24: `references/report-conventions.md` (caption convention, particles after numbers).
- W30: `delete-row --table T --row R [--count N]` (merged cells shrink; a rowSpan starting in the range is refused).
- W31: `col-width --table T --col C (--hu|--mm) --take-from C2 [--force]` keeps the table width.
- W32: `cell-margin --table T [--left/--right/--top/--bottom] [--mm] [--cells]` with no-effect, narrow-column and row-growth NOTEs.
- W33: `insert-before ANCHOR TEXT [--like]` (not before a section's first paragraph).
- W34: `hwpx_check.py lint` (L001–L006: ignored cell margins, narrow numeric columns, itemCnt, dangling IDRefs, numbered in-cell objects, oversized pictures).
- W40: `hwp_com.py` `--done-file` / `--log`; the last stdout line is always `RESULT OK|FAIL <cmd> exit=<n> pages=<n|-> out=<path|->`.
- W41: `PROGRESS <elapsed>s <stage>` lines on stderr (`--quiet` hides them).
- W42: Hwp.exe hygiene: launched PIDs recorded and only those killed; `--kill-stale`; `probe` lists running Hwp.exe.
- W43: `convert … --pages A-B` for PDF output (print range).
- W45: `pages [--range A-B] [--tsv]` skips header/footer lines; `layout-diff` prints `FIRST-DIVERGENCE` (normalized unless `--raw`).
- W47: batch `convert FILE … --outdir DIR --to hwp|hwpx|pdf` in one Hangul session.
- W48: `--merge-cells` for `hwpx_check.py text --structure`, `hwp_text.py --structure`, `hwp_com.py info --structure`.

Phases 5–6 — documentation and selftest.

- W50: `references/hwpx-xml-editing.md` gains the layout drift checklist, cell margin precedence, narrow columns, and caption numbering sections.
- W51: `SKILL.md` fast-path rows for every new command and option, the absolute-path rule, `## Output locations`, `## Long jobs`.
- W53: README and this changelog list the new commands.
- W60: `hwp_com.py selftest` grows from 26 to 42 steps (batch convert, page-count guard, PDF page range, `pages --range --tsv`, first divergence, `render`, `rebuild`, `replace --pairs` with counts, `set-cell`, `delete-row`, `col-width`, `cell-margin`, `insert-before`, `renumber`, `done-file`); the sample table is 3×3.

### Status (1.1.0)

Written without a Hangul run: everything below that touches Hangul is verified
statically only (`py_compile`, `--help`, unit checks of the pure helpers in
`verify_improvements.py`, and reading the code); nothing launched Hwp.exe.

- W01–W03, W10–W12, W14, W15 (`verify-edit`), W20–W24, W30–W34, W48 (`hwpx_check`/`hwp_text`), W50, W51, W53: **done**, verified by `verify_improvements.py` (no Hangul).
- W13 `--expect-pages`: **done**; the pure `page_guard` and argument validation are verified; the page counts read from Hangul in a live run are statically verified only.
- W16 `render`, `layout-diff --render-changed`: **partial**; `imgutil` (BMP→PNG, crop, contact sheet) is unit-verified; the COM call `CreatePageImage` (whether `pgno` is 0- or 1-based) is statically verified only and must be confirmed live.
- W15 `rebuild`: **partial**; paths/arguments verified (exit 2 before launch); the Hangul open/save/compare flow is statically verified only.
- W23 / W30–W33 / W10 on `.hwp` (XML route through Hangul): **partial**; the HWPX edits are verified, the Hangul export → edit → save → read-back route is statically verified only (it is what the new selftest steps exercise).
- W40 `--done-file`/`--log`/`RESULT` line, W41 `PROGRESS`: **done**; the watchdog (exit 3) path is statically verified only.
- W42 Hwp.exe hygiene: **partial**; `parse_tasklist_csv` / `stale_pids` are unit-verified; PID tracking, `--kill-stale` and killing only the recorded PID are statically verified only.
- W43 `convert --pages` (print-to-PDF range): **partial**; the action and range-name candidates (`PrintToPDF`/`Print`, `Custom`/`PageCustom`/`Range`) are untested; an unsupported version exits 2 and never exports every page.
- W45 `pages --range --tsv`, `FIRST-DIVERGENCE`: **done** for the pure helpers; the page listing from `GetPageText` is statically verified only.
- W47 batch `convert`: **partial**; argument rules verified, the one-session batch run is statically verified only.
- W60 selftest: **partial**; 16 steps added (42 in total) with the labels the work order names, `build_sample` now builds a 3×3 table; written and `py_compile`d but never run. Not covered: a sample with a real caption (`renumber (hwp)` restarts at paragraph @0 in a document without captions).

**Verified live** afterwards on Windows 11, Hangul 9.6.1.11564 (supersedes the
"statically only" notes above for what the selftest exercises):

- `python -B scripts/hwp_com.py selftest` → `SELFTEST: 42/42 passed`, exit 0;
  `verify_improvements.py --live` → `pass=65 fail=0` (W60.a PASS). This covers
  batch convert, `--expect-pages` (pass and guard failure), `--done-file`,
  `rebuild`, `render`, `pages --range --tsv`, `FIRST-DIVERGENCE`, and the XML
  route on `.hwp` for `replace --pairs` counts, `set-cell`, `delete-row`,
  `col-width`, `cell-margin`, `insert-before`, `renumber`. A Hwp.exe the user had
  open was reported (`NOTE: … already running`) and left untouched.
- W16: `CreatePageImage` `pgno` is **0-based** — verified live: `render --page 1`
  produced page 1.
- W43: **done**. The working method is the `PrintToPDF` action (fallback
  `Print`) on `HParameterSet.HPrint` with `Device = PrintDevice("PDF")` (3),
  `Range = PrintRange("Custom")` (4), `RangeCustom = "A-B"` and the item
  **`filename`** (lower case: the generated COM wrapper is case-sensitive and has
  no `FileName`, which was the cause of the first live failure). No dialog, no
  printer change needed; PDFs of ranges `2-2`, `1-2`, `1` of a 2-page document
  had 1, 2, 1 pages. `convert` still checks the PDF's page count and fails
  (exit 1) if the range was not applied; an unsupported version exits 2.
- Selftest fixes found live: the `pages --range --tsv` check now looks for a
  line starting `2<TAB>` (the output may begin with a `NOTE:` line), and the
  cleanup removes sub-folders (the `--outdir` batch folder) instead of failing
  with "directory not empty".
- Still statically only: the watchdog/timeout path (exit 3), `--kill-stale`
  and killing a recorded PID after a failed quit (no hang occurred).

Run on Windows with Hangul to complete the verification:

```
python -B scripts/hwp_com.py selftest
python dev/improvements/verify_improvements.py --live
```

## [1.0.0]

Baseline (commit `1d38747`): `hwp_com.py` (Hangul COM automation, XML route,
selftest), `hwpx_check.py` (read-only HWPX inspection and diff), `hwpx_edit.py`
(verified one-shot HWPX edits: replace, fill, width, delete-range, move-range,
insert-after, join, page-break), `hwp_text.py` (HWP 5.0 text without Hangul).
