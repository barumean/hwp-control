# Changelog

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

## [1.0.0]

Baseline (commit `1d38747`): `hwp_com.py` (Hangul COM automation, XML route,
selftest), `hwpx_check.py` (read-only HWPX inspection and diff), `hwpx_edit.py`
(verified one-shot HWPX edits: replace, fill, width, delete-range, move-range,
insert-after, join, page-break), `hwp_text.py` (HWP 5.0 text without Hangul).
