# hwp-control: field notes and improvement proposals (for AI agents)

Audience: an AI agent maintaining `skill/hwp-control-main`. Source: a real task that bulk-reformatted three long reports (Ch.3 .hwp 54 pp, Ch.4 .hwpx 109 pp / 80 MB, Ch.5 .hwp 19 pp) to a house style while keeping pagination identical. Verify each item against the current scripts before implementing; some capability may already exist under another name.

## A. Friction observed (ordered by cost)

### A1. Pagination check is slow and heavy
- Only route used: `hwp_com.py convert X.hwpx --out X.pdf`, then compare with PyMuPDF.
- Cost: Ch.4 export took minutes and produced a 141 MB PDF; one pass over 3 chapters ran sequentially. About 14 full iterations were needed.
- Missing: a mode that returns page count plus per-page first body line without writing a PDF; a page-range export; a "first diverging page" report between two documents.
- Proposal:
  - `hwp_com.py pages FILE [--first-lines] [--range A-B]` printing `page<TAB>first-body-line`, excluding header/footer/page-number lines (use Hangul's page text API if available, else PDF text of a range only).
  - `hwp_com.py layout-diff A B` should print the first diverging page number and both first lines, then exit 1. Normalize leading bullets (`-`, `◦`, `•`, `⦁`) and whitespace before comparing (an unnormalized compare gave false positives).
- Acceptance: a 100-page document is checked in seconds, output < 10 KB.

### A2. No completion signal for long COM jobs
- A backgrounded shell wrapper reported "completed" while Hangul was still exporting (a `*_checking.pdf` temp file existed and `Hwp.exe` was alive). Needed a manual done-marker file plus a Monitor loop.
- Proposal: `--done-file PATH` (written only after the verified output exists), `--log PATH`, and one final stdout line `OK|FAIL <op> <pages> <output>`. Warn if an orphan `Hwp.exe` from a previous run is alive; offer `--kill-stale`.

### A3. No shared library for low-level HWPX edits
- Re-implemented inside `report-style/scripts/fix_format.py`: clone-and-register `charPr`/`paraPr`/`borderFill` (new id, dedupe cache, recompute `itemCnt` in `header.xml`), strip `hp:linesegarray` from changed paragraphs, rewrite the zip preserving `mimetype` first/stored and the original `ZipInfo`, derive a `charPr` from a target style while keeping color/bold/italic/sup/sub/underline/strike.
- Proposal: extract these into `scripts/hwpx_lib.py` (stdlib + lxml) and have `hwpx_edit.py` and downstream scripts import it. Also provide a table walker: cell list with `(row, col, colSpan, rowSpan, width, height)`, column widths inferred through merged cells, and nested-table iteration (direct `hp:tbl` children of a cell's paragraphs).

### A4. `.hwp` requires a convert round trip with no batch mode
- Ch.3/Ch.5: HWP -> HWPX -> edit -> HWP; each conversion launches Hangul separately.
- Proposal: `hwp_com.py convert --batch A B C --outdir DIR` using one Hangul session; print per-file page counts before and after; optional `--expect-pages-equal SRC` to fail when the converted file's page count differs from the source.

### A5. No knowledge base of "why pagination changed"
Each item below changed page count or line wraps during this task. Add them to `references/hwpx-xml-editing.md` as a checklist, with detection hints:
1. Changing table `inMargin` left/right from 0 to 0.5 mm narrows text width by ~1 mm per cell; narrow numeric columns (< ~14 mm) wrap ("2.696" splits). Keep the old margin when a table has a narrow column, or widen only long-text columns by the added margin.
2. Changing top/bottom `inMargin` raises every row height; page count grew (Ch.5 19 -> 21, Ch.3 54 -> 56).
3. Replacing a cell paragraph style changes line spacing (130% -> 140%) and therefore row height; keep the original `lineSpacing` when it is smaller than the target style's.
4. Shrinking a table does not shrink inline pictures: three pictures in one paragraph that fit at 160 mm wrap at 150 mm. Scale all pictures in a paragraph by the same ratio when their summed width (plus gaps) exceeds the cell content width.
5. A nested table inside a cell must not be narrower than its content needs: shrinking the outer column wrapped numbers in the inner table. Exclude columns that contain nested tables from width reduction; take the width from sibling columns.
6. A `treatAsChar` table is one inline object and is never split across pages: +1 row-line of height can push the whole table to the next page.
7. A heading orphaned at a page bottom appears when content above it shrinks; set `keepWithNext="1"` on the heading's `paraPr` `breakSetting`.
8. Empty legacy-styled spacer paragraphs (for example the paragraph after a figure) have style-dependent heights; replacing their style can move content. Compare first lines per page after every style mapping.
9. Estimating needed column width from text length must not cap long text (an earlier cap of 4200 HU let a 14-character line shrink and wrap).

### A6. Encoding and path handling
- Needed `python -X utf8 -B` on every call (Korean paths and stdout); the shell working directory resets between calls, so absolute paths were required.
- Proposal: call `sys.stdout.reconfigure(encoding="utf-8")` at import in every bundled script; document "always pass absolute paths" in SKILL.md.

### A7. Output location policy is undefined
- The source-protection rule is good (never overwrite the original), but where to put work files, check PDFs and the final deliverable is left to the agent.
- Proposal: default scratch files to the system temp dir and the final output to a sibling `<name>_edited.<ext>` only when no `--out` is given; state in SKILL.md that check PDFs must not be left next to the deliverable.

## B. Worked well (keep)
- `convert` prints page count and a "verified" marker.
- `hwpx_check.py compare` (table structure) and `diff` (text) separated intended changes (caption whitespace, added markers) from unintended ones. A paragraph-level normalized text comparison (ignore whitespace and bullet glyphs) was the final preservation check.
- Source files were never modified.

## C. Style-compliance facts learned (for report-style, not hwp-control)
- Caption numbering is `chapter.section.number`: typed prefix (`<표 3.7.`) + auto number, with `hp:newNum` (numType TABLE / PICTURE, num=1) restarting the count per section. All 200 captions in the three chapters already followed this; the only defect was one caption with a leading empty paragraph.
- Style definitions can be compared with `report-style/scripts/extract_style.py --compare style.json`; the bulk fixer is `report-style/scripts/fix_format.py` (`--keep-vmargin` preserves pagination).
