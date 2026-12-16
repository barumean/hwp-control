# hwp-control skill: field feedback and improvement requests

Audience: an AI agent maintaining this skill (`barumean/hwp-control`, tested at commit `1d38747`).
Environment: Windows 11, Hancom Hangul 9.6, pyhwpx 1.7.2, Python 3.13, Git Bash and PowerShell.
Task: review and edit three Korean report chapters (HWP 41 MB, HWPX 80 MB / 109 pages, HWP 17 MB). Edits covered numeric cells, typos, caption renumbering, table row deletion, and layout fixes.

Overall: reading (`hwpx_check.py text --structure`) and verified conversion (`hwp_com.py convert`) worked well and caused no data loss. The location syntax `[@N table T (r,c)]` and the rule "never modify the source, write to a separate output, reopen and verify" were useful. The gaps below forced me to write my own tooling.

Not tested: `hwp_com.py layout-diff` and `replace --pairs`. Some requests below may be partly covered by them.

## 1. Missing capabilities (I wrote custom lxml code for each)

| # | Need | What exists | Requested |
|---|---|---|---|
| 1.1 | Batch edit with a hit-count guard: every `OLD -> NEW` must match exactly N times, otherwise abort before writing | `replace --pairs` applies a TSV list; it has no expected-count column and cannot mix in `--cell` targets | TSV columns `OLD<TAB>NEW<TAB>expected_count[<TAB>scope]` where scope is `all`, `cell T:R:C`, or `@N` |
| 1.2 | Set a whole table cell and assert its current value (`expect=X`) | `replace --cell` only substitutes substrings | `set-cell FILE T:R:C NEW --expect OLD` |
| 1.3 | Write into an empty cell by address | `fill` is label-driven; `--cell TABLE:ROW:COL=VALUE` exists but refuses cells holding any object | Allow empty runs (`<hp:run charPrIDRef=.../>` with no `hp:t`), which are the common case |
| 1.4 | Delete a table row | none | `delete-row FILE T ROW`: update `rowCnt`, shift later `rowAddr`, reduce table `sz height`, handle `rowSpan`, drop stale `linesegarray` |
| 1.5 | Change inner cell margin or one column's width | `width` only sets the whole table width | `cell-margin`, `col-width FILE T COL --hu N --take-from COL2` (keeps the width sum) |
| 1.6 | Insert a paragraph before an anchor (clone of another paragraph) | `insert-after` only | `insert-before`, or `--like` for both |
| 1.7 | Restart caption numbering per section, edit typed caption prefix, change an object's `numberingType` | not covered | see 2.1 and 2.2 |

## 2. Report-specific knowledge missing from the docs and tools

### 2.1 Caption numbering (`autoNum`, `newNum`, `numberingType`)

- In this document family, a caption is a typed prefix plus an auto number: `<hp:t>&lt;그림 4.4.</hp:t><hp:ctrl><hp:autoNum num="2" numType="PICTURE">…</hp:autoNum></hp:ctrl><hp:t>&gt; title</hp:t>`.
- Body references such as `<그림 4.4.5>` are typed text, not cross-reference fields.
- The counter runs through the whole chapter unless a `hp:ctrl/hp:newNum num="1" numType="PICTURE|TABLE"` sits in a paragraph before the first object of a section. That is how chapters 3 and 5 restart per section; chapter 4 had none.
- Result in chapter 4: captions like `1.38`, `2.1.4`, `1.5`, and `표 10`. Typed references pointed at different, existing captions, so nothing looked wrong.
- An object counts toward a number only if `numberingType` is `PICTURE` or `TABLE`. A picture inside a cell with `numberingType="PICTURE"` silently consumes a caption number. Chapter 3 had 1 such picture and chapter 5 had 2. In chapter 4 all 184 in-table pictures were already `NONE`.

Requests:
- Add `hwpx_check.py captions FILE`: for each caption print the section/paragraph, the displayed number (typed prefix + effective counter after `newNum` resets), and the stored `num`; flag mismatches.
- List every object whose `numberingType != NONE`, by tag and by whether it is inside a table cell.
- Add a reference checker: scan body text for `<그림 X>` / `<표 X>` (also ranges like `<그림 4.4.5>~<그림 4.4.12>` and `<그림 4.5.2 (a)>`) and report references with no matching caption.
- Add `hwpx_edit.py renumber` or document the recipe: insert `newNum` ctrls into section-heading runs, rewrite the typed prefix preceding the `autoNum` ctrl, keep `num` consistent.
- Document the Korean particle rule needed after replacing numbers in prose (은/는, 을/를 depend on the last digit's reading); easy to get wrong when making ranges.

### 2.2 Cell margin precedence

`hp:tc@hasMargin="0"` means `hp:tc/hp:cellMargin` is ignored and the table's `hp:inMargin` applies. The file had `cellMargin left="510" … top="141"` on every cell but `inMargin` all `0`, so text touched the borders. Changing `cellMargin` has no effect. Add this to `references/hwpx-xml-editing.md`. A checker that flags "`cellMargin` set but `hasMargin=0` and `inMargin=0`" would catch it.

### 2.3 Narrow-column wrapping

Restoring a value such as `26/30` into a narrow numeric column wrapped it to `26/3` + `0`. Document the fix: widen that column and narrow its neighbour in every row of the table so the width sum stays equal, instead of touching font spacing.

## 3. Tooling friction

1. **Encoding conflict.** The skill says to run scripts that read untrusted data with `python -I`, and to set `PYTHONUTF8=1`. `-I` ignores `PYTHON*` environment variables, so UTF-8 mode is off and `print()` of `⏎` (U+23CE) raises `UnicodeEncodeError: 'cp949'`. Fix inside every script: `sys.stdout.reconfigure(encoding="utf-8")` at startup (also stderr).
2. **No page-count guard.** I inserted one extra caption line into a table; the table below moved to a new page and the chapter grew from 19 to 20 pages. I only saw it after a full Hangul PDF render. Request `--expect-pages N` (or "same as source") on edit and convert commands, failing before the output replaces the target. Also a combined "convert, per-page text diff, contact sheet of changed pages" command. I wrote `pages.py` and a PyMuPDF contact-sheet script myself.
3. **Large files are slow and silent.** An 80 MB, 109-page HWPX to PDF took several minutes and the output was 141 MB. An earlier attempt was interrupted. Requests: progress lines on stderr, `--pages A-B` for PDF export, and `render FILE --page N [--clip x0,y0,x1,y1] --dpi D` to export a region as PNG (needed to read values inside drawings; I used PyMuPDF zoom crops repeatedly).
4. **HWP editing is a three-step round trip.** For binary `.hwp`: HWP to HWPX (Hangul), edit XML, HWPX to HWP (Hangul). Each Hangul step took minutes on 40 MB. I added my own post-check: element counts (`pic`, `tbl`, `tc`, `equation`, …), `BinData` file count, and a paragraph-level text diff against the pre-edit XML. Request a single `edit-roundtrip` command that does this and prints one pass/fail summary.
5. **Cell text is split across lines.** `text --structure` prints each paragraph of a multi-paragraph cell on its own line with the same key `[@N table T (r,c)]`. I merged them with `awk` every time. Request `--merge-cells` (join with ` | `).
6. **No visibility of the user's own Hangul.** After my conversions the user's open Hangul window (a chapter document) was gone. I could not determine whether my COM run closed it. Request: `probe` lists existing `Hwp.exe` PIDs; `hwp_com.py` records the PID it launched, closes only that PID, and prints before/after PID lists.
7. **Skill version is not recorded.** After overwriting the skill folder from the repo I had to diff against commits to learn the previous version. Add a `VERSION` or `CHANGELOG.md`.

## 4. Priority

1. One command that edits and verifies together: hit-count batch edit, page-count guard, object/BinData count check, text diff, contact sheet of changed pages.
2. `captions` and reference checker (2.1).
3. Table edit commands: `set-cell --expect`, `delete-row`, `col-width`, `cell-margin` (1.2 to 1.5).
4. UTF-8 stdout fix, progress output, `--pages`, `render --clip`.
5. Docs: 2.1 to 2.3 in `references/hwpx-xml-editing.md`.
