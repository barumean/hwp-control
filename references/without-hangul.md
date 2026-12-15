# Working without Hangul

COM automation needs Windows with Hancom Office Hangul installed. Everywhere else, read the HWP 5.0 binary directly or use one of the external projects below. The binary recipe is adapted from [jkf87/hwp-mcp](https://github.com/jkf87/hwp-mcp) (MIT; see NOTICE.md), `src/tools/hwp_reader.py`, checked against Hancom's public HWP 5.0 file-format spec (한글 문서 파일 형식 5.0). A runnable copy is bundled at `scripts/hwp_text.py` (`pip install olefile`): `python hwp_text.py FILE.hwp --out OUT.txt` extracts sections in numeric order and verifies the UTF-8 round-trip.

## Contents

- [HWP 5.0 binary format](#hwp-50-binary-format)
- [PARA_TEXT decoding](#para_text-decoding)
- [Structure beyond text](#structure-beyond-text)
- [Fallbacks and limits](#fallbacks-and-limits)
- [Project catalog](#project-catalog)
- [Choosing a route](#choosing-a-route)

## HWP 5.0 binary format

- OLE2 compound file (`olefile`). The `FileHeader` stream starts with `HWP Document File`.
- Flags: little-endian uint32 at offset 36 — bit 0 compressed, bit 1 password, bit 2 distribution (배포용).
- Body text lives in `BodyText/Section0`, `Section1`, … streams; each is raw-deflate compressed when bit 0 is set: `zlib.decompress(raw, -15)`.
- Each stream is a flat sequence of records: header uint32 LE → tag = bits 0–9 (`& 0x3FF`), level = bits 10–19, size = bits 20–31; size `0xFFF` means the next 4 bytes hold the real size. `level` builds the tree (cells nest under tables); a flat walk still visits every record.
- Tags (`HWPTAG_BEGIN` = 0x10): `PARA_HEADER` 66, `PARA_TEXT` 67, `CTRL_HEADER` 71, `LIST_HEADER` 72, `TABLE` 77.

## PARA_TEXT decoding

UTF-16LE code units; values 0–31 are controls, not characters:

- Extended controls {1,2,3,11,12,14,15,16,17,18,21,22,23} and inline controls {4,5,6,7,8,9,19,20} each occupy 8 code units (16 bytes): code + 6 units of data + code. Skip the whole group. Tab (9) is inline, so it also takes 16 bytes.
- Char controls occupy 1 code unit: 10 line break, 13 paragraph end, 24 hyphen, 30 non-breaking space, 31 fixed-width space.
- Values ≥ 32 are literal text. Decode consecutive literal code units together as UTF-16LE so surrogate pairs (supplementary Hanja, emoji) stay intact — decoding unit-by-unit with `chr()` splits them and breaks a UTF-8 save.

```python
import struct
import zlib
import olefile

EXTENDED = {1, 2, 3, 11, 12, 14, 15, 16, 17, 18, 21, 22, 23}
INLINE = {4, 5, 6, 7, 8, 9, 19, 20}

def para_text(payload):
    out = []
    run_start = None
    offset = 0
    while offset + 2 <= len(payload):
        code = struct.unpack_from("<H", payload, offset)[0]
        if code >= 32:
            if run_start is None:
                run_start = offset
            offset += 2
            continue
        if run_start is not None:
            out.append(payload[run_start:offset].decode("utf-16-le"))
            run_start = None
        if code in EXTENDED or code in INLINE:
            offset += 16
        elif code in (10, 13):
            out.append("\n")
            offset += 2
        elif code == 24:
            out.append("-")
            offset += 2
        elif code in (30, 31):
            out.append(" ")
            offset += 2
        else:
            offset += 2
    if run_start is not None:
        out.append(payload[run_start:].decode("utf-16-le"))
    return "".join(out)

def section_number(entry):
    return int(entry[1][len("Section"):])

def read_hwp_text(path):
    with olefile.OleFileIO(path) as ole:
        header = ole.openstream("FileHeader").read()
        if not header.startswith(b"HWP Document File"):
            raise ValueError("not an HWP 5.0 file")
        flags = struct.unpack_from("<I", header, 36)[0]
        if flags & 0x02:
            return [ole.openstream("PrvText").read().decode("utf-16-le")]
        entries = sorted((entry for entry in ole.listdir()
                          if entry[0] == "BodyText"), key=section_number)
        sections = []
        for entry in entries:
            raw = ole.openstream(entry).read()
            if flags & 0x01:
                raw = zlib.decompress(raw, -15)
            texts = []
            pos = 0
            while pos + 4 <= len(raw):
                record = struct.unpack_from("<I", raw, pos)[0]
                pos += 4
                tag = record & 0x3FF
                size = (record >> 20) & 0xFFF
                if size == 0xFFF:
                    size = struct.unpack_from("<I", raw, pos)[0]
                    pos += 4
                if tag == 67:
                    texts.append(para_text(raw[pos:pos + size]))
                pos += size
            sections.append("".join(texts))
        return sections
```

This also picks up table-cell text (nested `LIST_HEADER` records); use `level` when you need the structure. `section_number` sorts by numeric suffix, so `Section2` precedes `Section10`.

Verify extraction against the success criteria: save the joined text as UTF-8, re-read it, and confirm Hangul, Hanja, and supplementary characters (e.g. 𠮷 U+20BB7) survive and sections appear in document order.

## Structure beyond text

- `CTRL_HEADER` payload starts with a 4-char ID stored reversed: `tbl ` → table, `gso ` → shape object.
- `TABLE` record: row/col counts as `<HH` at payload offset 4.
- `LIST_HEADER` (cell): col, row, colspan, rowspan as `<HHHH` at payload offset 8.
- Records form a tree through `level`. A `LIST_HEADER` and its paragraphs sit at the same level, under the `CTRL_HEADER` that owns them: `tbl ` (a caption list before the `TABLE` record, cell lists after it), `head`/`foot` (header/footer), `fn  `/`en  ` (footnote/endnote), `gso ` (caption list directly under the control, text-box list deeper).
- `PARA_HEADER` payload byte 11 holds the forced breaks of the paragraph: `0x01` section, `0x02` multi-column, `0x04` page, `0x08` column. An empty paragraph has no `PARA_TEXT` record.
- In `PARA_TEXT`, code 10 is a forced line break (Shift+Enter) and code 13 the paragraph end; code 18 is an automatic number (caption or footnote number), whose value is in the paragraph's `atno` control (UINT16 at payload offset 8).
- `scripts/hwp_text.py FILE.hwp --structure` uses the above to print one line per paragraph with its location (`[@12 table 3 (2,1)]`, `[@12 caption table 3]`, `[@12 header]`, …), forced line breaks as `⏎`, and `page-break` on paragraphs that carry a forced page break.
- Writing binary HWP requires the full spec (DocInfo, char shapes, …) — use hwplib instead of hand-rolling.

## Fallbacks and limits

- The `PrvText` stream is a UTF-16LE plain-text preview, readable even for password/distribution documents.
- This recipe is HWP 5.0 only. HWP 3.x and HWPX are different formats (HWPX → hwpx-xml-editing.md).
- Encrypted/distribution documents fail COM editing — report, do not bypass; reading the preview is fine.

## Project catalog

- [edwardkim/rhwp](https://github.com/edwardkim/rhwp) — Rust + WASM, MIT. Parses/edits/renders HWP 5.0 and HWPX; SVG/PNG/PDF export; CLI `cargo install rhwp`; npm `@rhwp/core`; VS Code and browser extensions; 30 hwpctl-compatible actions. HWPML support limited to 2.9/2.91. The wiki includes an HWP 5.0 spec errata; PRs target `devel`.
- [neolord0/hwplib](https://github.com/neolord0/hwplib) — Java, Apache-2.0, Maven `kr.dogfoot:hwplib` (v1.1.11). Binary HWP read/write; `TextExtractor`, `FieldFinder` (누름틀), `ControlFinder`; table row insert/merge/delete, images, hyperlinks. No encrypted files, no format conversion, no page counts. Siblings: `hwpxlib` (HWPX), `hwp2hwpx` (conversion), `hwpdrawer` (rendering).
- [chrisryugj/kordoc](https://github.com/chrisryugj/kordoc) — Node, MIT, npm. Converts HWP 3/5, HWPX, HWPML, PDF, DOCX, XLSX, and images → Markdown/JSON; Markdown → HWPX/HWP; `to-hwpx`; MCP server via `npx -y kordoc setup`. Offline: `KORDOC_OFFLINE=1`, `KORDOC_ROOT`.
- [jkf87/hwp-mcp](https://github.com/jkf87/hwp-mcp) — Python MCP server, MIT. Windows COM control tools plus cross-platform `hwp_read_file`. Run `uvx --from git+https://github.com/jkf87/hwp-mcp hwp-mcp`; the PyPI package named `hwp-mcp` is a different project.
- [Canine89/hwpxskill](https://github.com/Canine89/hwpxskill) — Python agent skill for XML-first HWPX editing with verification guards (hwpx-xml-editing.md). Refuses `.hwp` writes by design. No license declared.

## Choosing a route

| Need | Route |
|---|---|
| Highest-fidelity editing on Windows with Hangul | COM (control-recipes.md, content-editing.md) |
| Surgical HWPX text/style edit, any OS | Direct XML (hwpx-xml-editing.md) or hwpxskill |
| Read/convert without Hangul | kordoc, hwplib `TextExtractor`, or the recipe above |
| Rendering or a cross-platform engine | rhwp |
| MCP integration | hwp-mcp (Windows control) or kordoc (conversion) |
| Writing binary HWP | hwplib — do not hand-roll |

Licenses as checked on 2026-12-15: rhwp MIT, hwplib Apache-2.0, kordoc MIT, hwp-mcp MIT (stated in its README and `pyproject.toml`; it has no LICENSE file), hwpxskill none declared (all rights reserved by default: use it as a tool or link to it, do not copy its code). Details are in NOTICE.md; check again before vendoring code.
