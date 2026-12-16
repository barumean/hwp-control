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

## [1.0.0]

Baseline (commit `1d38747`): `hwp_com.py` (Hangul COM automation, XML route,
selftest), `hwpx_check.py` (read-only HWPX inspection and diff), `hwpx_edit.py`
(verified one-shot HWPX edits: replace, fill, width, delete-range, move-range,
insert-after, join, page-break), `hwp_text.py` (HWP 5.0 text without Hangul).
