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
