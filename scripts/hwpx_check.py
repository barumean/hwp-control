"""Portable HWPX verification helpers — stdlib only, no Hangul, no project deps.

Run from any working directory:
    python hwpx_check.py text     FILE.hwpx
    python hwpx_check.py sections FILE.hwpx
    python hwpx_check.py tables   FILE.hwpx [--brief]
    python hwpx_check.py compare  BEFORE.hwpx AFTER.hwpx
    python hwpx_check.py manifest FILE.hwpx

`compare` exits 1 and prints differences when table geometry or per-cell text
changed (including text moving between cells). `manifest` exits 1 on any
structural problem. Import the functions to build custom verification gates.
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


def document_text(path):
    with zipfile.ZipFile(path) as zf:
        parts, _ = spine_sections(zf)
        out = []
        for name in parts:
            root = ET.fromstring(zf.read(name))
            out.extend(run_text(t) for t in root.iter(HP + "t"))
        return "".join(out)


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
                        text = "".join(run_text(t) for t in tc.iter(HP + "t"))
                        cells.append({
                            "row": int(addr.get("rowAddr")),
                            "col": int(addr.get("colAddr")),
                            "rowSpan": int(span.get("rowSpan")),
                            "colSpan": int(span.get("colSpan")),
                            "text": text,
                        })
                cells.sort(key=lambda c: (c["row"], c["col"]))
                tables.append({
                    "part": name,
                    "rowCnt": int(tbl.get("rowCnt")),
                    "colCnt": int(tbl.get("colCnt")),
                    "width": int(tbl.get("width") or 0),
                    "cells": cells,
                })
        return tables


def compare_tables(before, after):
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
            if bc["text"] != ac["text"]:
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
    if len(argv) < 3:
        print(__doc__)
        return 2
    cmd, path = argv[1], argv[2]
    if cmd == "text":
        sys.stdout.write(document_text(path))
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
        if "--brief" in argv[3:]:
            for index, spec in enumerate(specs):
                mm = spec["width"] * 25.4 / 7200
                print(f"table {index}: {spec['part']} {spec['rowCnt']}x{spec['colCnt']} "
                      f"width={spec['width']}HU ({mm:.1f}mm) cells={len(spec['cells'])}")
        else:
            print(json.dumps(specs, ensure_ascii=False, indent=2))
        return 0
    if cmd == "compare":
        if len(argv) < 4:
            print("compare needs BEFORE and AFTER")
            return 2
        diffs = compare_tables(table_specs(path), table_specs(argv[3]))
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
    raise SystemExit(main(sys.argv))
