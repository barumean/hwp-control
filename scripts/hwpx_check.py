"""Portable HWPX verification helpers — stdlib only, no Hangul, no project deps.

Run from any working directory:
    python hwpx_check.py text     FILE.hwpx
    python hwpx_check.py sections FILE.hwpx
    python hwpx_check.py tables   FILE.hwpx [--brief | --cells]
    python hwpx_check.py compare  BEFORE.hwpx AFTER.hwpx
    python hwpx_check.py manifest FILE.hwpx

`text` prints one paragraph per line (table cells and other nested paragraphs
included, in document order). `tables` prints JSON; `--brief` prints one line
per table, `--cells` one line per cell (`table T (ROW,COL) 'text'`) for finding
labels and empty cells. The guide text of an unfilled click-here field
(누름틀 안내문) is not document text and is left out of `text`, `tables`, and
`compare`. `compare` exits 1 and prints differences when
table geometry or per-cell text changed (including text moving between cells
or paragraphs). `manifest` exits 1 on any structural problem. Import the
functions to build custom verification gates.
"""
import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"

CHILD_TEXT = {
    HP + "lineBreak": "\n",
    HP + "tab": "\t",
    HP + "fwSpace": "\u2007",
    HP + "nbSpace": "\u00a0",
    HP + "hyphen": "-",
}


def run_text(node):
    parts = [node.text or ""]
    for child in node:
        parts.append(CHILD_TEXT.get(child.tag, ""))
        parts.append(child.tail or "")
    return "".join(parts)


def para_lines(para, tables=True):
    """Lines of text for one paragraph, nested paragraphs included.

    The paragraph's own text is one line. Paragraphs nested inside it (table
    cells, text boxes, notes) come before or after that line, depending on
    which side of the first own text they sit in the XML. With tables=False,
    nested tables are left out (their cells are reported as their own table).

    Text between the fieldBegin/fieldEnd of an unfilled click-here field
    (type CLICK_HERE, dirty off) is the field's guide text, which Hangul may
    or may not write into the file; it is skipped so both forms read the same.
    """
    own, before, after = [], [], []
    ends = {end.get("beginIDRef") for end in para.iter(HP + "fieldEnd")}
    guide = None

    def walk(node):
        nonlocal guide
        for child in node:
            if child.tag == HP + "t":
                if guide is None:
                    own.append(run_text(child))
            elif child.tag == HP + "p":
                (after if any(own) else before).extend(para_lines(child, tables))
            elif child.tag == HP + "fieldBegin":
                if (guide is None and child.get("type") == "CLICK_HERE"
                        and child.get("dirty", "0") in ("0", "false")
                        and child.get("id") in ends):
                    guide = child.get("id")
            elif child.tag == HP + "fieldEnd":
                if child.get("beginIDRef") == guide:
                    guide = None
            elif tables or child.tag != HP + "tbl":
                walk(child)

    walk(para)
    text = "".join(own)
    if not text and (before or after):
        return before + after
    return before + [text] + after


def top_paragraphs(node):
    """Paragraphs under node that are not nested inside another paragraph."""
    for child in node:
        if child.tag == HP + "p":
            yield child
        else:
            yield from top_paragraphs(child)


def block_text(node, tables=True):
    """Text under node, one paragraph per line."""
    lines = []
    for para in top_paragraphs(node):
        lines.extend(para_lines(para, tables))
    return "\n".join(lines)


def width_holder(tbl):
    """Element carrying the table width: the hp:sz child (OWPML), else hp:tbl."""
    size = tbl.find(HP + "sz")
    return size if size is not None and size.get("width") else tbl


def _section_num(name):
    return int(re.search(r"section(\d+)\.xml$", name).group(1))


def section_parts(zf):
    names = [n for n in zf.namelist()
             if re.fullmatch(r"Contents/section\d+\.xml", n)]
    return sorted(names, key=_section_num)


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def spine_sections(zf):
    """Resolve content.hpf spine -> ordered section part names; validate refs."""
    problems = []
    if "Contents/content.hpf" not in zf.namelist():
        return section_parts(zf), ["missing Contents/content.hpf"]
    root = ET.fromstring(zf.read("Contents/content.hpf"))
    items = {}
    spine = []
    for el in root.iter():
        kind = _local(el.tag)
        if kind == "item":
            items[el.get("id")] = el.get("href")
        elif kind == "itemref":
            spine.append(el.get("idref"))
    names = set(zf.namelist())
    ordered = []
    for idref in spine:
        if idref not in items:
            problems.append(f"spine idref {idref!r} has no manifest item")
            continue
        href = items[idref]
        if href not in names:
            problems.append(f"manifest href {href!r} (id={idref}) missing from ZIP")
            continue
        if re.fullmatch(r"Contents/section\d+\.xml", href):
            ordered.append(href)
    if not ordered:
        ordered = section_parts(zf)
    return ordered, problems


def document_text(path, tables=True):
    """Whole text, one paragraph per line; tables=False leaves table cells out."""
    with zipfile.ZipFile(path) as zf:
        parts, _ = spine_sections(zf)
        return "\n".join(block_text(ET.fromstring(zf.read(name)), tables)
                         for name in parts)


def table_specs(path):
    with zipfile.ZipFile(path) as zf:
        parts, _ = spine_sections(zf)
        tables = []
        for name in parts:
            root = ET.fromstring(zf.read(name))
            for tbl in root.iter(HP + "tbl"):
                cells = []
                for tr in tbl.findall(HP + "tr"):
                    for tc in tr.findall(HP + "tc"):
                        addr = tc.find(HP + "cellAddr")
                        span = tc.find(HP + "cellSpan")
                        cells.append({
                            "row": int(addr.get("rowAddr")),
                            "col": int(addr.get("colAddr")),
                            "rowSpan": int(span.get("rowSpan")),
                            "colSpan": int(span.get("colSpan")),
                            "text": block_text(tc, tables=False),
                        })
                cells.sort(key=lambda c: (c["row"], c["col"]))
                tables.append({
                    "part": name,
                    "rowCnt": int(tbl.get("rowCnt")),
                    "colCnt": int(tbl.get("colCnt")),
                    "width": int(width_holder(tbl).get("width") or 0),
                    "cells": cells,
                })
        return tables


def cell_lines(specs):
    """One line per cell: `table T (ROW,COL) 'text'`, merged spans noted."""
    lines = []
    for index, spec in enumerate(specs):
        for cell in spec["cells"]:
            span = ""
            if (cell["rowSpan"], cell["colSpan"]) != (1, 1):
                span = f" [spans {cell['rowSpan']}x{cell['colSpan']}]"
            lines.append(f"table {index} ({cell['row']},{cell['col']}) "
                         f"{cell['text']!r}{span}")
    return lines


def compare_tables(before, after, text=True):
    """Differences in table count, dimensions, addresses, merges, and (unless
    text=False) per-cell text."""
    diffs = []
    if len(before) != len(after):
        diffs.append(f"table count {len(before)} -> {len(after)}")
    for i, (b, a) in enumerate(zip(before, after)):
        if (b["rowCnt"], b["colCnt"]) != (a["rowCnt"], a["colCnt"]):
            diffs.append(f"table {i}: dimensions "
                         f"{b['rowCnt']}x{b['colCnt']} -> {a['rowCnt']}x{a['colCnt']}")
        bmap = {(c["row"], c["col"]): c for c in b["cells"]}
        amap = {(c["row"], c["col"]): c for c in a["cells"]}
        if set(bmap) != set(amap):
            diffs.append(f"table {i}: cell address set changed")
        for key in sorted(set(bmap) & set(amap)):
            bc, ac = bmap[key], amap[key]
            if (bc["rowSpan"], bc["colSpan"]) != (ac["rowSpan"], ac["colSpan"]):
                diffs.append(f"table {i} cell {key}: merge geometry "
                             f"{bc['rowSpan']}x{bc['colSpan']} -> "
                             f"{ac['rowSpan']}x{ac['colSpan']}")
            if text and bc["text"] != ac["text"]:
                diffs.append(f"table {i} cell {key}: text "
                             f"{bc['text']!r} -> {ac['text']!r}")
    return diffs


def check_manifest(path):
    problems = []
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        if not names or names[0] != "mimetype":
            problems.append("mimetype is not the first ZIP entry")
        elif zf.getinfo("mimetype").compress_type != zipfile.ZIP_STORED:
            problems.append("mimetype is compressed (must be ZIP_STORED)")
        _, ref_problems = spine_sections(zf)
        problems.extend(ref_problems)
        for name in names:
            if name.endswith(".xml") or name.endswith(".hpf"):
                try:
                    ET.fromstring(zf.read(name))
                except ET.ParseError as exc:
                    problems.append(f"{name}: XML parse error {exc}")
    return problems


def main(argv):
    flags = [arg for arg in argv[1:] if arg.startswith("--")]
    args = [arg for arg in argv[1:] if not arg.startswith("--")]
    if len(args) < 2:
        print(__doc__)
        return 2
    cmd, path = args[0], args[1]
    if cmd == "text":
        text = document_text(path)
        sys.stdout.write(text + "\n" if text else "")
        return 0
    if cmd == "sections":
        with zipfile.ZipFile(path) as zf:
            parts, problems = spine_sections(zf)
        print("\n".join(parts))
        for p in problems:
            print("PROBLEM:", p)
        return 1 if problems else 0
    if cmd == "tables":
        specs = table_specs(path)
        if "--brief" in flags:
            for index, spec in enumerate(specs):
                mm = spec["width"] * 25.4 / 7200
                print(f"table {index}: {spec['part']} {spec['rowCnt']}x{spec['colCnt']} "
                      f"width={spec['width']}HU ({mm:.1f}mm) cells={len(spec['cells'])}")
        elif "--cells" in flags:
            print("\n".join(cell_lines(specs)) or "tables: none")
        else:
            print(json.dumps(specs, ensure_ascii=False, indent=2))
        return 0
    if cmd == "compare":
        if len(args) < 3:
            print("compare needs BEFORE and AFTER")
            return 2
        diffs = compare_tables(table_specs(path), table_specs(args[2]))
        for d in diffs:
            print("DIFF:", d)
        print("tables identical" if not diffs else f"{len(diffs)} difference(s)")
        return 1 if diffs else 0
    if cmd == "manifest":
        problems = check_manifest(path)
        for p in problems:
            print("PROBLEM:", p)
        print("manifest OK" if not problems else f"{len(problems)} problem(s)")
        return 1 if problems else 0
    print("unknown command:", cmd)
    return 2


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv))
    except (OSError, zipfile.BadZipFile, ET.ParseError) as exc:
        print("ERROR:", exc)
        raise SystemExit(2)
