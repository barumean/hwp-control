"""Read HWP 5.0 body text without Hangul — needs `olefile` (pip install olefile).

Run from any working directory:
    python hwp_text.py FILE.hwp [--structure [--merge-cells]] [--mark-breaks]
                       [--out OUT.txt]

Sections are returned in numeric order (Section2 before Section10). Tabs stay
tab characters and each paragraph ends with a newline. Consecutive literal code
units are decoded together as UTF-16LE so supplementary characters (e.g. 𠮷
U+20BB7) survive a UTF-8 save. With --out, writes UTF-8 and re-reads it
to confirm the round-trip.

By default a forced line break (Shift+Enter) and a paragraph end both print as
a newline, and empty paragraphs are skipped. `--mark-breaks` prints exactly one
line per paragraph (empty ones included) and shows a forced line break as ⏎.
`--structure` does the same and prefixes each line with where it is: `[@12]`
body paragraph 12 of the document, `[@12 table 3 (2,1)]` a table cell (table,
row, column from 0, tables counted in document order), `[@12 caption table 3]`,
`[@12 header]`, `[@12 footer]`, `[@12 footnote]`, `[@12 endnote]`,
`[@12 textbox]`. `page-break` / `column-break` after the number marks a forced
break before that paragraph. Automatic numbers (caption and footnote numbers)
are shown with the value stored in the file. Lines come in record order: a
paragraph first, then the cells, captions, headers and notes anchored in it.
`--merge-cells` (with --structure) prints a multi-paragraph table cell once:
consecutive lines of the same cell joined with ` | `.

Adapted from jkf87/hwp-mcp (https://github.com/jkf87/hwp-mcp, MIT),
src/tools/hwp_reader.py. See NOTICE.md.
"""
import argparse
import re
import struct
import sys
import zlib

EXTENDED = {1, 2, 3, 11, 12, 14, 15, 16, 17, 18, 21, 22, 23}
INLINE = {4, 5, 6, 7, 8, 9, 19, 20}
LINE_BREAK_MARK = "\u23ce"  # ⏎
PARA_HEADER, PARA_TEXT, CTRL_HEADER, LIST_HEADER, TABLE = 66, 67, 71, 72, 77
LIST_NAMES = {"head": "header", "foot": "footer", "fn  ": "footnote",
              "en  ": "endnote", "tcmt": "comment"}


def para_text(payload, line_break="\n", para_end="\n", numbers=None):
    """Text of one PARA_TEXT record.

    Code 10 is a forced line break and code 13 the paragraph end. `numbers`
    is an iterator of texts for the automatic-number controls (code 18).
    """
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
            if code == 9:
                out.append("\t")
            elif code == 18 and numbers is not None:
                out.append(next(numbers, "#"))
            offset += 16
        elif code == 10:
            out.append(line_break)
            offset += 2
        elif code == 13:
            out.append(para_end)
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


def records(raw):
    """(tag, level, payload) for each record of a section stream."""
    pos = 0
    while pos + 4 <= len(raw):
        record = struct.unpack_from("<I", raw, pos)[0]
        pos += 4
        size = (record >> 20) & 0xFFF
        if size == 0xFFF:
            size = struct.unpack_from("<I", raw, pos)[0]
            pos += 4
        yield record & 0x3FF, (record >> 10) & 0x3FF, raw[pos:pos + size]
        pos += size


def read_version():
    """Content of the VERSION file next to scripts/, or 'unknown'."""
    import os
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "VERSION")
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip() or "unknown"
    except OSError:
        return "unknown"


def section_streams(path):
    """Decompressed BodyText section streams in numeric order, or None when the
    document is password-protected (only its preview text is readable)."""
    import olefile  # lazy: --help/--version work without it
    with olefile.OleFileIO(path) as ole:
        header = ole.openstream("FileHeader").read()
        if not header.startswith(b"HWP Document File"):
            raise ValueError("not an HWP 5.0 file")
        flags = struct.unpack_from("<I", header, 36)[0]
        if flags & 0x02:
            return None, ole.openstream("PrvText").read().decode("utf-16-le")
        entries = sorted((entry for entry in ole.listdir()
                          if entry[0] == "BodyText"), key=section_number)
        streams = []
        for entry in entries:
            raw = ole.openstream(entry).read()
            streams.append(zlib.decompress(raw, -15) if flags & 0x01 else raw)
        return streams, None


def read_hwp_text(path):
    streams, preview = section_streams(path)
    if streams is None:
        return [preview]
    return ["".join(para_text(payload) for tag, _, payload in records(raw)
                    if tag == PARA_TEXT) for raw in streams]


def section_paragraphs(raw, first_body=0, first_table=0):
    """Paragraphs of one section in record order: dicts with label, flags,
    payload (PARA_TEXT bytes or b""), numbers (automatic-number texts)."""
    paragraphs, open_paras, ctrls, lists = [], [], [], {}
    body, table = first_body, first_table
    base = "@?"
    for tag, level, payload in records(raw):
        while ctrls and ctrls[-1]["level"] >= level:
            ctrls.pop()
        while open_paras and open_paras[-1]["level"] >= level:
            open_paras.pop()
        for key in [key for key in lists if key > level]:
            del lists[key]
        if tag == PARA_HEADER:
            flags = []
            if level == 0:
                base = label = f"@{body}"
                body += 1
                kind = payload[11] if len(payload) > 11 else 0
                if kind & 0x04:
                    flags.append("page-break")
                if kind & 0x08:
                    flags.append("column-break")
            else:
                label = lists.get(level, f"{base} nested")
            para = {"level": level, "label": label, "flags": flags,
                    "payload": b"", "numbers": []}
            paragraphs.append(para)
            open_paras.append(para)
        elif tag == PARA_TEXT:
            if open_paras and open_paras[-1]["level"] == level - 1:
                open_paras[-1]["payload"] = payload
        elif tag == CTRL_HEADER:
            kind = payload[:4][::-1].decode("latin-1")
            ctrl = {"level": level, "kind": kind, "table": None, "cells": False}
            if kind == "tbl ":
                ctrl["table"] = table
                table += 1
            elif kind == "atno" and open_paras and len(payload) >= 10:
                attr, number = struct.unpack_from("<IH", payload, 4)
                # numbering kind 0 is the page number, which is not stored
                open_paras[-1]["numbers"].append(str(number) if attr & 0xF else "#")
            ctrls.append(ctrl)
        elif tag == TABLE:
            if ctrls and ctrls[-1]["kind"] == "tbl ":
                ctrls[-1]["cells"] = True
        elif tag == LIST_HEADER:
            ctrl = ctrls[-1] if ctrls else None
            holder = open_paras[-1]["label"] if open_paras else base
            if ctrl is None:
                name = f"{holder} list"
            elif ctrl["kind"] == "tbl ":
                if ctrl["cells"] and len(payload) >= 12:
                    col, row = struct.unpack_from("<HH", payload, 8)
                    name = f"{base} table {ctrl['table']} ({row},{col})"
                else:
                    name = f"{base} caption table {ctrl['table']}"
            elif ctrl["kind"] == "gso ":
                name = (f"{base} caption" if level == ctrl["level"] + 1
                        else f"{holder} textbox")
            else:
                name = f"{holder} {LIST_NAMES.get(ctrl['kind'], ctrl['kind'].strip())}"
            lists[level] = name
    return paragraphs, body, table


def structure_lines(path, labels=True):
    """Per section, one line per paragraph with forced line breaks as ⏎."""
    streams, preview = section_streams(path)
    if streams is None:
        return [preview.split("\n")]
    sections, body, table = [], 0, 0
    for raw in streams:
        paragraphs, body, table = section_paragraphs(raw, body, table)
        lines = []
        for para in paragraphs:
            text = para_text(para["payload"], LINE_BREAK_MARK, "",
                             iter(para["numbers"]) if labels else None)
            tag = " ".join([para["label"]] + para["flags"])
            lines.append(f"[{tag}] {text}" if labels else text)
        sections.append(lines)
    return sections


CELL_LINE = re.compile(r"^\[([^\]]* table \d+ \(\d+,\d+\))\] ?(.*)$", re.S)


def merge_cell_lines(lines):
    """Join consecutive `[… table T (r,c)] text` lines of the same cell with ` | `."""
    out, last = [], None
    for line in lines:
        match = CELL_LINE.match(line)
        if match and last is not None and match.group(1) == last:
            out[-1] += " | " + match.group(2)
            continue
        out.append(line)
        last = match.group(1) if match else None
    return out


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version="hwp-control " + read_version())
    ap.add_argument("file")
    ap.add_argument("--structure", action="store_true",
                    help="one line per paragraph, prefixed with its location")
    ap.add_argument("--mark-breaks", action="store_true",
                    help="one line per paragraph; forced line breaks shown as \u23ce")
    ap.add_argument("--merge-cells", action="store_true",
                    help="with --structure: one line per table cell, paragraphs joined "
                         "with ' | '")
    ap.add_argument("--out", help="write joined text as UTF-8 and verify round-trip")
    args = ap.parse_args()
    if args.structure or args.mark_breaks:
        sections = ["".join(line + "\n" for line in (
                        merge_cell_lines(lines) if args.merge_cells and args.structure
                        else lines))
                    for lines in structure_lines(args.file, args.structure)]
    else:
        sections = read_hwp_text(args.file)
    joined = "".join(sections)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(joined)
        with open(args.out, encoding="utf-8") as fh:
            if fh.read() != joined:
                raise SystemExit("UTF-8 round-trip mismatch")
        print(f"{len(sections)} sections -> {args.out} (UTF-8 round-trip OK)")
    else:
        print(f"{len(sections)} sections")
        for i, text in enumerate(sections):
            print(f"--- Section{i} ---")
            print(text)


if __name__ == "__main__":
    main()
