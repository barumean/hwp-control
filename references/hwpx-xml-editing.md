# Direct HWPX XML editing

HWPX is a ZIP container of OWPML XML, so text and style parts can be edited on any OS without Hangul. Rules adapted from [Canine89/hwpxskill](https://github.com/Canine89/hwpxskill) (no license declared, so the rules are restated here and its code is not copied; see NOTICE.md). When Hangul reopens and re-saves the file after the edit (the COM round-trip route), it rebuilds layout and rewrites the ZIP itself; for standalone edits that never pass through Hangul, follow every rule below. Bundled helpers run from any directory with stdlib only: `scripts/hwpx_check.py` (text, tables, compare, manifest) and `scripts/hwpx_edit.py` (one-shot cell replacement, empty-cell filling by label or address, and table-width scaling with the verification gates below built in — prefer it for simple tasks).

## Container layout

- `mimetype` — must stay the first ZIP entry, stored uncompressed (`ZIP_STORED`).
- `Contents/content.hpf` — OPF package (`opf` namespace): `opf:manifest` items map `id`→`href` (ZIP-root-relative, e.g. `Contents/section0.xml`), and `opf:spine` `itemref idref=…` gives the reading order. Process sections in spine order; validate every spine idref resolves to a manifest item whose href exists in the ZIP.
- `Contents/header.xml` — char/para properties, border fills, styles (`hh` namespace).
- `Contents/section0.xml`, `section1.xml`, … — body content (`hp` namespace).
- `BinData/` — embedded images; also `settings.xml`, `version.xml`, `META-INF/`.

## Namespaces

```python
import xml.etree.ElementTree as ET

NS = {
    "hh": "http://www.hancom.co.kr/hwpml/2011/head",
    "hc": "http://www.hancom.co.kr/hwpml/2011/core",
    "hp": "http://www.hancom.co.kr/hwpml/2011/paragraph",
    "hs": "http://www.hancom.co.kr/hwpml/2011/section",
}
for prefix, uri in NS.items():
    ET.register_namespace(prefix, uri)
```

Register all four before writing, or ElementTree emits `ns0`/`ns1` prefixes. Hancom accepts any prefix as long as the URI is right, but the standard prefixes are safest.

## header.xml consistency

- `itemCnt` must equal the number of children: `charProperties` → `hh:charPr`, `paraProperties` → `hh:paraPr`, `borderFills` → `hh:borderFill`, `styles` → `hh:style`. Recount after adding or removing definitions.
- Every `charPrIDRef` / `paraPrIDRef` / `borderFillIDRef` used in a section must exist in `header.xml`.

## Section and table structure

- The first run of `section0.xml` carries `secPr` + `colPr` (page/section properties) — never drop it.
- An empty paragraph is `<hp:t/>`; keep the element.
- A forced page break (Ctrl+Enter) is `pageBreak="1"` on the `hp:p` that starts the new page, a forced column break `columnBreak="1"`. They belong to that paragraph: moving or deleting the paragraph moves or deletes the break. This is not the paragraph-shape option (`hh:paraPr` … `pageBreakBefore`).
- Deleting, moving, inserting, or joining body paragraphs: never touch the section's first paragraph (it carries `secPr`), never separate an `hp:fieldBegin` from its `hp:fieldEnd`, move a paragraph as a whole element (tables and pictures anchored in it come along), and strip `hp:linesegarray` from the whole section afterwards because every following line moves. `scripts/hwpx_edit.py delete-range | move-range | insert-after | join | page-break` implement this with verification; use them rather than hand-editing.
- Preserve `rowCnt`/`colCnt`, `cellSpan`, `cellMargin`; keep column/cell width sums consistent with the table width.

## Mixed content in hp:t — the critical rule

`hp:t` interleaves text with child controls such as `hp:fwSpace` (fixed-width space) and `hp:lineBreak`. Text lives in `.text` and in each child's `.tail`.

- Read with `itertext()` or walk text/tail; `.text` alone loses everything after the first child.
- When replacing text, preserve the child elements and their order.
- Never repack pretty-printed XML: indentation inside `hp:t` renders as literal text. Keep pretty copies for inspection only and edit the original document.

## hp:linesegarray

Each paragraph caches its line layout in `hp:linesegarray`. After a text change the cache is stale and Hangul may show corruption/tamper warnings or misrendered lines.

```python
HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
for seg in modified_para.findall(f"{HP}linesegarray"):
    modified_para.remove(seg)
```

Strip it from every paragraph you changed; Hangul recomputes it on open. The COM round-trip route can skip this because its result always goes through a Hangul open→save round-trip.

## Writing the ZIP

Best fidelity: replace only changed entries and copy every other entry's original compressed bytes and local headers (hwpxskill `write_raw_preserving_zip`).

Acceptable when Hangul re-saves afterwards: rewrite all entries but reuse each `ZipInfo` so `compress_type` (and the stored `mimetype`) survives:

```python
import zipfile

with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w") as zout:
    for item in zin.infolist():
        data = edited.get(item.filename)
        if data is None:
            data = zin.read(item.filename)
        zout.writestr(item, data)
```

`edited` maps part names to new bytes. Never deflate `mimetype` or move it from the first position.

## Verification gates (hwpxskill)

- Structure: ZIP opens, every XML part parses, `mimetype` first and stored, manifest covers all parts. `scripts/hwpx_check.py manifest FILE.hwpx` checks this plus spine idref → manifest href → ZIP existence.
- Section order: iterate sections by numeric suffix (`section2` before `section10`), or follow the spine. A lexicographic sort misorders `section10`; `scripts/hwpx_check.py sections FILE.hwpx` prints the correct order.
- Text equality: extracted body text differs from the original only in the intended places; for replacements, matching text outside the target location must be unchanged. Preserve tabs and line breaks (`scripts/hwpx_check.py text` maps `hp:tab`→`\t`, `hp:lineBreak`→`\n`). `scripts/hwpx_check.py diff BEFORE.hwpx AFTER.hwpx` lists every added or removed paragraph with its location, and every forced page break that appeared or disappeared.
- Table geometry: for formatting edits, compare per-cell address, `cellSpan`, and text before/after with `scripts/hwpx_check.py compare BEFORE.hwpx AFTER.hwpx`; it flags text moving between cells.
- Page drift: compare per-paragraph/per-cell character counts against budgets; large growth risks repagination.
- Content residue: required keywords present, forbidden leftovers absent.

## Units

Same HwpUnit as COM: 1 inch = 7200 HU, 1 pt = 100 HU (10pt font → `height="1000"`), 1 mm ≈ 283.5 HU. Reference values: A4 page 59528 × 84186, 30 mm = 8504, 150 mm = 42520.

## Layout drift checklist

Each item changed the page count or line wraps in a real edit. After any edit that touches table geometry or styles, run `hwp_com.py layout-diff BEFORE AFTER` (page count, `FIRST-DIVERGENCE`, first line of every page) and `hwpx_check.py lint FILE`.

1. **Table `inMargin` left/right grew (e.g. 0 → 0.5 mm).** Cause: text width drops by about 1 mm per cell, so narrow numeric columns (< ~14 mm) wrap ("2.696" splits). Detect: `lint` L002, `cell-margin` NOTE "text width … is narrow". Fix: keep the old margin when a table has a narrow column, or widen only that column (`col-width`).
2. **Table `inMargin` top/bottom grew.** Cause: every row gets taller; whole chapters gained pages (19 → 21, 54 → 56). Detect: `cell-margin` NOTE "row heights grow"; `layout-diff` page count. Fix: leave top/bottom alone or accept and re-check page starts.
3. **A cell paragraph style was replaced and `lineSpacing` changed (130% → 140%).** Cause: line height, hence row height, changes. Detect: compare `paraPr` `lineSpacing` of old and new style; `layout-diff`. Fix: keep the original `lineSpacing` when it is smaller than the target style's.
4. **A table shrank but inline pictures did not.** Cause: three pictures in one paragraph that fit at 160 mm wrap at 150 mm; a picture's size is independent of the table. Detect: `lint` L006 (summed picture width > cell text width). Fix: scale all pictures of that paragraph by the same ratio.
5. **A column holding nested tables lost width.** Cause: the inner table keeps its width and its numbers wrap, or it overflows. Detect: `tables --cells` shows the nested table's own index; `col-width` refuses without `--force` ("nested"). Fix: take width from sibling columns, never from the one with a nested table.
6. **A `treatAsChar` table is one inline object.** Cause: it is never split across pages, so one extra row line of height pushes the whole table to the next page. Detect: `layout-diff` shows the page starting with the table. Fix: shave row heights or margins so the table fits again, or allow the table to move deliberately.
7. **A heading is orphaned at a page bottom.** Cause: content above shrank, so the heading now sits last on a page. Detect: `layout-diff` first-line list; heading text is the last line of a page (`pages`). Fix: set `keepWithNext="1"` in the heading's `paraPr` `breakSetting`.
8. **Empty legacy-style spacer paragraphs** (e.g. after a figure) have style-dependent heights. Cause: replacing their style moves the following content. Detect: first line per page differs after a style mapping. Fix: compare `layout-diff` after every style mapping; restore the spacer's style.
9. **Column width estimated from text length was capped** (a cap of 4200 HU let a 14-character line shrink and wrap). Detect: `lint` L002, `pages --tsv` wrapped lines. Fix: never cap long text when computing widths; take the maximum over all cells of the column.

## Cell margin precedence

Hangul has two margin sources per cell. `hp:cell` `hasMargin="0"` → the cell's own `hp:cellMargin` is **ignored** and the table's `hp:inMargin` applies. `hasMargin="1"` → the cell uses its own `cellMargin`. So changing `inMargin` has no visible effect when every cell has `hasMargin="1"`, and a non-zero `cellMargin` on a `hasMargin="0"` cell does nothing (text touches the border).

- `hwpx_check.py lint FILE` reports the second case as **L001**.
- `hwpx_edit.py cell-margin FILE --table T --left N …` sets `inMargin`; add `--cells` to set every own cell's `cellMargin` and `hasMargin="1"`. It prints a NOTE when `inMargin` would have no effect (use `--cells`).

## Narrow columns

A numeric column narrower than about 14 mm (3969 HU) wraps its numbers. Do not fix this with character spacing (`spacing`) or a smaller font: widen the column and narrow a neighbour **in every row** with `hwpx_edit.py col-width FILE --table T --col C --mm X --take-from C2`. The table's total width is unchanged, merged cells covering C or C2 are re-summed, and the command refuses to push C2 below 1 mm or to take width from a column holding a nested table (`--force` overrides). Widths come from `hwpx_lib.column_widths`; an unresolvable merged layout stops with exit 2. `lint` L002 finds the columns to fix.

## Caption numbering

Model: objects (`hp:tbl`, `hp:pic`, `hp:equation`, other drawing objects) with `numberingType` ≠ `NONE` each consume the next number of their type (TABLE, PICTURE, EQUATION) in document order, nested objects included — **a picture inside a table cell consumes a picture number even without a caption**. `hp:ctrl/hp:newNum num="K" numType="T"` sets the next number of type T to K (restart per section: `num="1"`). A caption's `hp:autoNum` displays its parent object's number; its stored `num` attribute can go stale. The typed prefix is the text before the `autoNum` (`<표 3.7.`), so the **key** is the prefix without `<`, one space after the kind word, plus the effective number: `<표 1.1.` + 1 → `표 1.1.1`.

Commands:

- `hwpx_check.py captions FILE [--json]` — one record per caption: key, stored `num`, `effective`, flags `MISMATCH`, `DUPLICATE`, `LEADING-EMPTY`, `NO-PREFIX`; exit 1 on MISMATCH/DUPLICATE.
- `hwpx_check.py numbered FILE [--json]` — every object with `numberingType` ≠ `NONE`, whether it sits in a cell, whether it has a caption. In-cell objects without caption are the usual cause of off-by-one numbers.
- `hwpx_check.py refs FILE [--expand-ranges]` — checks every `<표 3.1>`/`<그림 4.4.5>` reference against the caption keys (`OK|MISSING`).
- `hwpx_edit.py renumber FILE --restart PARA [--restart PARA …] [--type TABLE,PICTURE|all] [--sync-only]` — inserts `newNum` at the given paragraphs and resyncs every caption's stored `num`.
- `hwpx_edit.py numbering FILE (--object N … | --in-cells) --type NONE|TABLE|PICTURE|EQUATION [--force]` — changes `numberingType` (e.g. NONE for in-cell pictures) and resyncs.

Typed-prefix recipe: after `renumber`/`numbering` change numbers, the typed part (`<표 3.7.`) is plain text. Fix it with `replace-batch`, one line per caption, scoped and counted so a wrong hit stops everything:

```
<표 3.7.<TAB><표 3.8.<TAB>1<TAB>@41
```

Then `captions FILE` and `refs FILE` must show no MISMATCH/DUPLICATE/MISSING (the reference text in the body is changed with the same TSV; see `references/report-conventions.md` for the particle after the number).
