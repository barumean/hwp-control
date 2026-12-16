"""Portable HWPX verification helpers — stdlib only, no Hangul, no project deps.

Run from any working directory:
    python hwpx_check.py text     FILE.hwpx [--structure] [--mark-breaks]
    python hwpx_check.py sections FILE.hwpx
    python hwpx_check.py tables   FILE.hwpx [--brief | --cells]
    python hwpx_check.py breaks   FILE.hwpx
    python hwpx_check.py find     FILE.hwpx TEXT
    python hwpx_check.py compare  BEFORE.hwpx AFTER.hwpx
    python hwpx_check.py diff     BEFORE.hwpx AFTER.hwpx
    python hwpx_check.py manifest FILE.hwpx

`text` prints one paragraph per line (table cells and other nested paragraphs
included, in document order). A forced line break (Shift+Enter) inside a
paragraph is a real line break in that output; `--mark-breaks` prints it as ⏎
instead, so every output line is exactly one paragraph. `--structure` also
prefixes each line with where it is: `[@12]` body paragraph 12, `[@12 table 3
(2,1)]` a cell, `[@12 caption table 3]`, `[@12 header]`, `[@12 footer]`,
`[@12 footnote]`, `[@12 endnote]`, `[@12 textbox]`; automatic numbers
(caption numbers) are shown with the value stored in the file.

`tables` prints JSON; `--brief` prints one line per table, `--cells` one line
per cell (`table T (ROW,COL) 'text'`) for finding labels and empty cells.
`breaks` lists forced page/column breaks and section starts with the paragraph
they sit on. `find` numbers every occurrence of TEXT in `text` order (the
number is what `hwpx_edit.py replace --nth` takes).

The guide text of an unfilled click-here field (누름틀 안내문) is not document
text and is left out everywhere. `compare` exits 1 and prints differences when
table geometry or per-cell text changed (including text moving between cells
or paragraphs). `diff` prints every paragraph that was added, removed, or
changed, with its location, and every forced page break that appeared or
disappeared; it exits 1 when there is any. `manifest` exits 1 on any
structural problem. Import the functions to build custom verification
gates.
"""
import difflib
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


LINE_BREAK_MARK = "\u23ce"  # ⏎


def run_text(node, line_break="\n"):
    parts = [node.text or ""]
    for child in node:
        if child.tag == HP + "lineBreak":
            parts.append(line_break)
        else:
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


CONTAINERS = {
    HP + "header": "header",
    HP + "footer": "footer",
    HP + "footNote": "footnote",
    HP + "endNote": "endnote",
    HP + "drawText": "textbox",
}


def para_entries(para, base, counter, line_break="\n", numbers=False, label=None):
    """(label, text, paragraph) for a paragraph and the paragraphs nested in it.

    Same order and same text as para_lines(). `base` is the body paragraph's
    label (`@N`); `counter` is a one-item list holding the next table index,
    advanced in document order so indices match table_specs(). With
    numbers=True automatic numbers (hp:autoNum) are shown with their stored value.
    """
    label = base if label is None else label
    own, before, after = [], [], []
    ends = {end.get("beginIDRef") for end in para.iter(HP + "fieldEnd")}
    guide = None

    def walk(node, where, table):
        nonlocal guide
        for child in node:
            tag = child.tag
            if tag == HP + "t":
                if guide is None:
                    own.append(run_text(child, line_break))
            elif tag == HP + "p":
                (after if any(own) else before).extend(
                    para_entries(child, base, counter, line_break, numbers, where))
            elif tag == HP + "fieldBegin":
                if (guide is None and child.get("type") == "CLICK_HERE"
                        and child.get("dirty", "0") in ("0", "false")
                        and child.get("id") in ends):
                    guide = child.get("id")
            elif tag == HP + "fieldEnd":
                if child.get("beginIDRef") == guide:
                    guide = None
            elif tag == HP + "tbl":
                index = counter[0]
                counter[0] += 1
                walk(child, where, index)
            elif tag == HP + "tc" and table is not None:
                addr = child.find(HP + "cellAddr")
                cell = (f"({addr.get('rowAddr')},{addr.get('colAddr')})"
                        if addr is not None else "(?,?)")
                walk(child, f"{base} table {table} {cell}", None)
            elif tag == HP + "caption":
                of = f" table {table}" if table is not None else ""
                walk(child, f"{base} caption{of}", None)
            elif tag in CONTAINERS:
                walk(child, f"{where} {CONTAINERS[tag]}", None)
            else:
                if numbers and tag == HP + "autoNum" and guide is None:
                    own.append(child.get("num", "#"))
                walk(child, where, table)

    walk(para, label, None)
    text = "".join(own)
    if not text and (before or after):
        return before + after
    return before + [(label, text, para)] + after


def section_roots(path):
    """[(part name, parsed root)] in reading order."""
    with zipfile.ZipFile(path) as zf:
        parts, _ = spine_sections(zf)
        return [(name, ET.fromstring(zf.read(name))) for name in parts]


def body_paragraphs(roots):
    """Top-level paragraphs of every section, in order: [(part, root, paragraph)]."""
    return [(name, root, para) for name, root in roots
            for para in top_paragraphs(root)]


def entries(roots, line_break="\n", numbers=False):
    """(label, text, paragraph) for the whole document, in `text` order."""
    counter, out = [0], []
    for index, (_, _, para) in enumerate(body_paragraphs(roots)):
        out.extend(para_entries(para, f"@{index}", counter, line_break, numbers))
    return out


def text_segments(para):
    """A paragraph's own text as pieces of contiguous text: [(slots, guide)].

    A slot is (element, "text" | "tail"). Text stays contiguous across run and
    hp:t boundaries (a word split by formatting); any element in between — tab,
    line break, field marker, object — ends the piece. `guide` marks the guide
    text of an unfilled click-here field, which is not document text.
    """
    ends = {end.get("beginIDRef") for end in para.iter(HP + "fieldEnd")}
    pieces, current, guide = [], [], None

    def cut():
        nonlocal current
        if current:
            pieces.append((current, guide is not None))
        current = []

    for node in para:
        if node.tag != HP + "run":
            cut()
            continue
        for child in node:
            if child.tag != HP + "t":
                cut()
                for mark in child.iter():
                    if (mark.tag == HP + "fieldBegin" and guide is None
                            and mark.get("type") == "CLICK_HERE"
                            and mark.get("dirty", "0") in ("0", "false")
                            and mark.get("id") in ends):
                        guide = mark.get("id")
                    elif mark.tag == HP + "fieldEnd" and mark.get("beginIDRef") == guide:
                        guide = None
                continue
            current.append((child, "text"))
            for inner in child:
                cut()
                current = [(inner, "tail")]
    cut()
    return pieces


def find_all(text, needle):
    """Start offsets of the non-overlapping occurrences, left to right."""
    hits, cursor = [], 0
    while needle:
        hit = text.find(needle, cursor)
        if hit < 0:
            break
        hits.append(hit)
        cursor = hit + len(needle)
    return hits


def occurrences(roots, needle):
    """Every occurrence of needle that lies inside one piece of contiguous text.

    Returned in `text` order as dicts: entry (index into entries()), label,
    line (the paragraph text), para, piece (index into text_segments(para)),
    start (offset inside that piece).
    """
    found = []
    for index, (label, line, para) in enumerate(entries(roots)):
        for piece, (slots, guide) in enumerate(text_segments(para)):
            if guide:
                continue
            joined = "".join(getattr(elem, attr) or "" for elem, attr in slots)
            for start in find_all(joined, needle):
                found.append({"entry": index, "label": label, "line": line,
                              "para": para, "piece": piece, "start": start})
    return found


def find_lines(roots, needle):
    """(`find` output lines, number of occurrences that can be replaced one by one)."""
    hits = occurrences(roots, needle)
    lines = [f"{number}: [{hit['label']}] {hit['line']!r}"
             for number, hit in enumerate(hits)]
    total = sum(text.count(needle) for _, text, _ in entries(roots))
    if total > len(hits):
        lines.append(f"NOTE: {total - len(hits)} more occurrence(s) span a tab, line "
                     "break, field marker, or object and cannot be replaced one by one")
    if not hits:
        lines.append(f"{needle!r} not found")
    return lines, len(hits)


def forced_breaks(roots):
    """Forced page/column breaks and section starts: [{para, kind, nested, text}]."""
    found, index = [], 0
    for number, (_, root) in enumerate(roots):
        for position, para in enumerate(top_paragraphs(root)):
            first = next((line for line in para_lines(para) if line.strip()), "")
            if number and position == 0:
                found.append({"para": index, "kind": "section", "nested": False,
                              "text": first})
            for inner in para.iter(HP + "p"):
                for attr, kind in (("pageBreak", "page"), ("columnBreak", "column")):
                    if inner.get(attr) == "1":
                        text = first if inner is para else next(
                            (line for line in para_lines(inner) if line.strip()), "")
                        found.append({"para": index, "kind": kind,
                                      "nested": inner is not para, "text": text})
            index += 1
    return found


def break_lines(breaks):
    names = {"page": "page break before", "column": "column break before",
             "section": "new section starts at"}
    return [f"{names[item['kind']]} @{item['para']}"
            + (" (inside a table cell or box)" if item["nested"] else "")
            + f" {item['text'][:40]!r}" for item in breaks]


def break_diff_lines(before_roots, after_roots):
    """Forced breaks removed (-) or added (+), matched by the paragraph text."""
    old, new = forced_breaks(before_roots), forced_breaks(after_roots)
    key = lambda item: (item["kind"], item["nested"], item["text"])
    matcher = difflib.SequenceMatcher(None, [key(item) for item in old],
                                      [key(item) for item in new], autojunk=False)
    out = []
    for op, b0, b1, a0, a1 in matcher.get_opcodes():
        if op != "equal":
            out.extend("- " + line for line in break_lines(old[b0:b1]))
            out.extend("+ " + line for line in break_lines(new[a0:a1]))
    return out


def structure_lines(roots, labels=True, numbers=True):
    """One line per paragraph, forced line breaks as ⏎, optionally labelled."""
    def tag(label, para):
        if label.startswith("@") and label[1:].isdigit():
            label += " page-break" if para.get("pageBreak") == "1" else ""
            label += " column-break" if para.get("columnBreak") == "1" else ""
        return f"[{label}] "

    return [(tag(label, para) if labels else "") + text
            for label, text, para in entries(roots, LINE_BREAK_MARK, numbers and labels)]


def diff_lines(before_roots, after_roots):
    """Paragraphs removed (-) or added (+) between two documents, with labels."""
    before = entries(before_roots, LINE_BREAK_MARK)
    after = entries(after_roots, LINE_BREAK_MARK)
    matcher = difflib.SequenceMatcher(
        None, [text for _, text, _ in before], [text for _, text, _ in after],
        autojunk=False)
    out = []
    for op, b0, b1, a0, a1 in matcher.get_opcodes():
        if op == "equal":
            continue
        out.extend(f"- [{label}] {text}" for label, text, _ in before[b0:b1])
        out.extend(f"+ [{label}] {text}" for label, text, _ in after[a0:a1])
    return out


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
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    if "--version" in argv[1:2]:
        import os
        try:
            with open(os.path.join(os.path.dirname(os.path.dirname(
                    os.path.abspath(__file__))), "VERSION"), encoding="utf-8") as fh:
                version = fh.read().strip() or "unknown"
        except OSError:
            version = "unknown"
        print("hwp-control " + version)
        return 0
    flags = [arg for arg in argv[1:] if arg.startswith("--")]
    args = [arg for arg in argv[1:] if not arg.startswith("--")]
    if len(args) < 2:
        print(__doc__)
        return 2
    cmd, path = args[0], args[1]
    if cmd == "text":
        if "--structure" in flags or "--mark-breaks" in flags:
            lines = structure_lines(section_roots(path), "--structure" in flags)
            sys.stdout.write("\n".join(lines) + "\n" if lines else "")
            return 0
        text = document_text(path)
        sys.stdout.write(text + "\n" if text else "")
        return 0
    if cmd == "breaks":
        lines = break_lines(forced_breaks(section_roots(path)))
        print("\n".join(lines) if lines else "no forced page or column breaks")
        return 0
    if cmd == "find":
        if len(args) < 3 or not args[2]:
            print("find needs FILE and TEXT")
            return 2
        lines, hits = find_lines(section_roots(path), args[2])
        print("\n".join(lines))
        return 0 if hits else 1
    if cmd == "diff":
        if len(args) < 3:
            print("diff needs BEFORE and AFTER")
            return 2
        before, after = section_roots(path), section_roots(args[2])
        lines, moved = diff_lines(before, after), break_diff_lines(before, after)
        for line in lines + moved:
            print(line)
        print("text identical" if not lines else f"{len(lines)} changed line(s)")
        if moved:
            print(f"{len(moved)} forced break change(s)")
        return 1 if lines or moved else 0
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
