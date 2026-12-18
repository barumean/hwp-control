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
    python hwpx_check.py objects  FILE.hwpx [AFTER.hwpx [--allow TAG=DELTA ...]]
    python hwpx_check.py verify-edit BEFORE.hwpx AFTER.hwpx [--allow TAG=DELTA ...]
                                     [--max-changed N]
    python hwpx_check.py captions FILE.hwpx [--json]
    python hwpx_check.py numbered FILE.hwpx [--json]
    python hwpx_check.py refs     FILE.hwpx [--json] [--expand-ranges]
    python hwpx_check.py lint     FILE.hwpx

`text --structure --merge-cells` prints a multi-paragraph table cell once,
its paragraphs joined with ` | `.

`objects` counts objects (tbl tc pic equation ... autoNum newNum fieldBegin
footNote endNote header footer, bindata = BinData entries) in the whole
package; with two files it prints `DELTA tag before -> after (+n)` and exits 1
unless every change is accepted by an exact `--allow TAG=DELTA`.
`verify-edit` checks an edited package in one step (manifest, objects,
BinData, forced breaks, paragraph diff) and ends with `RESULT OK|FAIL
verify-edit changed=N objects=same|allowed|diff bindata=... breaks=...
manifest=ok|bad`. BinData is compared by content, not by entry name (Hangul
renumbers the entries when it saves), and every picture or other object with
an instid must still show the content it showed before.
`captions`, `numbered` and `refs` apply the caption numbering model: objects
with numberingType != NONE take the next number of their type in document
order (nested ones included), hp:newNum resets it, a caption's autoNum shows
its object's number. `captions` flags MISMATCH (stored != effective),
DUPLICATE, LEADING-EMPTY, NO-PREFIX (exit 1 on the first two); `refs` checks
`<표 1.2.1>`-style references against the caption keys (exit 1 if missing).
`lint` reports L001-L007 layout/consistency findings (exit 1 on errors).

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
import hashlib
import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
HH = "{http://www.hancom.co.kr/hwpml/2011/head}"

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


def para_entries(para, base, counter, line_break="\n", numbers=False, label=None,
                 seen=None):
    """(label, text, paragraph) for a paragraph and the paragraphs nested in it.

    Same order and same text as para_lines(). `base` is the body paragraph's
    label (`@N`); `counter` is a one-item list holding the next table index,
    advanced in document order so indices match table_specs(). With
    numbers=True automatic numbers (hp:autoNum) are shown with their stored value.
    `seen`, when a dict, receives id(paragraph) -> label for every paragraph
    visited, including those left out of the result (no text of their own).
    """
    label = base if label is None else label
    if seen is not None:
        seen[id(para)] = label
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
                    para_entries(child, base, counter, line_break, numbers, where, seen))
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


def entries(roots, line_break="\n", numbers=False, seen=None):
    """(label, text, paragraph) for the whole document, in `text` order.

    `seen`: optional dict filled with id(paragraph) -> label (see para_entries).
    """
    counter, out = [0], []
    for index, (_, _, para) in enumerate(body_paragraphs(roots)):
        out.extend(para_entries(para, f"@{index}", counter, line_break, numbers,
                                seen=seen))
    return out


def paragraph_labels(roots):
    """id(paragraph) -> `text --structure` label, for every hp:p of the document."""
    seen = {}
    entries(roots, seen=seen)
    return seen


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


def _paragraph_opcodes(before_roots, after_roots):
    """(before entries, after entries, SequenceMatcher opcodes) on paragraph text."""
    before = entries(before_roots, LINE_BREAK_MARK)
    after = entries(after_roots, LINE_BREAK_MARK)
    matcher = difflib.SequenceMatcher(
        None, [text for _, text, _ in before], [text for _, text, _ in after],
        autojunk=False)
    return before, after, matcher.get_opcodes()


def changed_count(before_roots, after_roots):
    """Paragraphs changed: sum over non-equal opcodes of max(removed, added)."""
    _, _, opcodes = _paragraph_opcodes(before_roots, after_roots)
    return sum(max(b1 - b0, a1 - a0) for op, b0, b1, a0, a1 in opcodes if op != "equal")


def diff_lines(before_roots, after_roots):
    """Paragraphs removed (-) or added (+) between two documents, with labels."""
    before, after, opcodes = _paragraph_opcodes(before_roots, after_roots)
    out = []
    for op, b0, b1, a0, a1 in opcodes:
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


# --------------------------------------------------------------------------
# Object inventory (objects, verify-edit)
# --------------------------------------------------------------------------

INVENTORY_TAGS = (
    "tbl", "tc", "pic", "equation", "ole", "container", "rect", "ellipse", "line",
    "arc", "polygon", "curve", "connectLine", "textart", "video", "chart",
    "autoNum", "newNum", "fieldBegin", "footNote", "endNote", "header", "footer")
INVENTORY_KEYS = INVENTORY_TAGS + ("bindata",)
_CONTENT_PART = re.compile(r"Contents/(section|masterpage)\d+\.xml")


def count_objects(nodes):
    """{tag: count} of INVENTORY_TAGS (local names) in the subtrees of `nodes`.

    `nodes` is an iterable of Elements (section roots, removed paragraphs, a
    table cell, ...); each node itself is counted too. `bindata` is not set.
    """
    counts = dict.fromkeys(INVENTORY_TAGS, 0)
    for node in nodes:
        for elem in node.iter():
            if isinstance(elem.tag, str):
                name = _local(elem.tag)
                if name in counts:
                    counts[name] += 1
    return counts


def content_part_names(zf):
    """Section parts in spine order, then any other section/master-page parts."""
    spine, _ = spine_sections(zf)
    rest = sorted((n for n in zf.namelist() if _CONTENT_PART.fullmatch(n)
                   and n not in spine), key=lambda n: (not n.startswith("Contents/s"), n))
    return list(spine) + rest


def object_inventory(path):
    """Object inventory of a whole HWPX package: {key: count} for INVENTORY_KEYS.

    Counts local tag names in every section and master-page part (headers,
    footers, notes, captions, nested tables included); `bindata` is the number
    of ZIP entries under BinData/. Every key is present (zero included).
    """
    with zipfile.ZipFile(path) as zf:
        roots = [ET.fromstring(zf.read(name)) for name in content_part_names(zf)]
        counts = count_objects(roots)
        counts["bindata"] = sum(1 for name in zf.namelist()
                                if name.startswith("BinData/") and not name.endswith("/"))
    return counts


def inventory_line(counts):
    """`OBJECTS key=value ...` with the non-zero counts."""
    body = " ".join(f"{key}={counts[key]}" for key in INVENTORY_KEYS if counts.get(key))
    return "OBJECTS " + (body or "none")


def parse_allow(specs):
    """["pic=-1", "autoNum=-1"] -> {"pic": -1, "autoNum": -1}; ValueError if bad."""
    allow = {}
    for spec in specs or ():
        match = re.fullmatch(r"\s*(\w+)\s*=\s*([+-]?\d+)\s*", spec)
        if not match or match.group(1) not in INVENTORY_KEYS:
            raise ValueError(f"--allow {spec!r}: expected TAG=DELTA with TAG one of "
                             + ", ".join(INVENTORY_KEYS))
        allow[match.group(1)] = int(match.group(2))
    return allow


def inventory_delta(before, after):
    """{key: after - before} for the keys whose count changed (inventory order)."""
    return {key: after.get(key, 0) - before.get(key, 0) for key in INVENTORY_KEYS
            if after.get(key, 0) != before.get(key, 0)}


def inventory_check(before, after, allow=None, strict=False, keys=INVENTORY_KEYS):
    """Compare two inventories. Returns (DELTA lines, problems).

    A changed count is fine when `allow[key]` equals the delta exactly. With
    strict=True `allow` is the expected delta: a key in `allow` whose count did
    not change by that amount is a problem too (hwpx_edit's own verification).
    Only `keys` are compared.
    """
    allow = allow or {}
    lines, problems = [], []
    for key in keys:
        old, new = before.get(key, 0), after.get(key, 0)
        delta = new - old
        expected = allow.get(key, 0)
        if delta == 0 and not (strict and expected):
            continue
        ok = delta == expected
        lines.append(f"DELTA {key} {old} -> {new} ({delta:+d})" + (" allowed" if ok else ""))
        if not ok:
            want = f", expected {expected:+d}" if key in allow else ""
            problems.append(f"object count {key} {old} -> {new} ({delta:+d}{want})")
    return lines, problems


def objects_summary(delta):
    """hwpx_edit's success line: `OBJECTS same` or `OBJECTS tbl -1, tc -9 (expected)`."""
    delta = {key: value for key, value in delta.items() if value}
    if not delta:
        return "OBJECTS same"
    return "OBJECTS " + ", ".join(f"{key} {value:+d}" for key, value in delta.items()) \
        + " (expected)"


def bindata_bytes(path):
    """{name: CRC32} of the ZIP entries under BinData/."""
    with zipfile.ZipFile(path) as zf:
        return {info.filename: info.CRC for info in zf.infolist()
                if info.filename.startswith("BinData/") and not info.filename.endswith("/")}


# BinData by content. Hangul renumbers BinData entries when it saves (the same
# picture can come back as image7.png instead of image3.png), so entry names
# say nothing about whether a picture changed; compare SHA-256 digests.

def _digest(zf, info):
    """SHA-256 of one ZIP entry, read in 1 MiB chunks (pictures can be tens of MB)."""
    digest = hashlib.sha256()
    with zf.open(info) as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def manifest_items(zf):
    """{item id: href} from Contents/content.hpf ({} when it is missing)."""
    if "Contents/content.hpf" not in zf.namelist():
        return {}
    root = ET.fromstring(zf.read("Contents/content.hpf"))
    return {el.get("id"): el.get("href") for el in root.iter()
            if isinstance(el.tag, str) and _local(el.tag) == "item"}


def _own_refs(elem):
    """binaryItemIDRef values under elem in document order, not entering nested
    objects that carry their own instid (a picture inside a group or a cell)."""
    refs, stack = [], [elem]
    while stack:
        node = stack.pop()
        ref = node.get("binaryItemIDRef")
        if ref is not None:
            refs.append(ref)
        stack.extend(child for child in reversed(node)
                     if isinstance(child.tag, str) and child.get("instid") is None)
    return refs


def bindata_contents(path):
    """BinData of a package by content: (digests, objects, sequence).

    digests: {entry name: SHA-256} of the ZIP entries under BinData/.
    objects: {instid: [(tag, part, shown), ...]} for every object with an
    instid that references BinData (pictures, OLE objects, shapes with an
    image fill); `shown` is a tuple of (binaryItemIDRef, href, digest) in
    document order, href/digest None when the reference does not resolve.
    sequence: the digest behind every binaryItemIDRef of the section and
    master-page parts, in document order: what each picture position shows.
    """
    with zipfile.ZipFile(path) as zf:
        digests = {info.filename: _digest(zf, info) for info in zf.infolist()
                   if info.filename.startswith("BinData/") and not info.filename.endswith("/")}
        items = manifest_items(zf)
        objects, sequence = {}, []
        for part in content_part_names(zf):
            for elem in ET.fromstring(zf.read(part)).iter():
                if not isinstance(elem.tag, str):
                    continue
                if elem.get("binaryItemIDRef") is not None:
                    sequence.append(digests.get(items.get(elem.get("binaryItemIDRef"))))
                if elem.get("instid") is None:
                    continue
                refs = _own_refs(elem)
                if refs:
                    shown = tuple((ref, items.get(ref), digests.get(items.get(ref)))
                                  for ref in refs)
                    objects.setdefault(elem.get("instid"), []).append(
                        (_local(elem.tag), part, shown))
    return digests, objects, sequence


def _shown_text(shown):
    """Entry names an object shows, for messages ('-' when it shows nothing)."""
    names = []
    for ref, href, digest in shown:
        if href is None:
            names.append(f"{ref} (no manifest item)")
        elif digest is None:
            names.append(f"{href} (missing)")
        else:
            names.append(href)
    return ", ".join(names) or "-"


def _instid_order(instid):
    try:
        return (0, int(instid), "")
    except ValueError:
        return (1, 0, instid)


def bindata_check(before, after, allow=None):
    """Compare the BinData of `after` with `before` by content, not by name.

    Returns (notes, problems, status), status same|allowed|diff.
    - Contents: a content that disappeared or appeared is a problem unless
      the number of distinct contents changed by exactly allow["bindata"]; one
      disappearing while another appears (a replaced picture) is always a
      problem.
    - Objects: every object present in both files (matched by instid) must
      still show a content it showed before. This catches swapped pictures
      and changed references, which leave the set of contents as it was.
      Objects without an instid get only the content check. When every
      picture position still shows what it showed before (same digest
      sequence in document order), instids that now name other objects were
      reassigned by a save: a NOTE, not a problem.
    Entries that were only renamed, renumbered, duplicated, or merged pass.
    """
    allow = allow or {}
    old_digests, old_objects, old_sequence = bindata_contents(before)
    new_digests, new_objects, new_sequence = bindata_contents(after)
    old_set, new_set = set(old_digests.values()), set(new_digests.values())
    gone = sorted(name for name, digest in old_digests.items() if digest not in new_set)
    added = sorted(name for name, digest in new_digests.items() if digest not in old_set)
    problems = []
    if gone or added:
        net = len(new_set - old_set) - len(old_set - new_set)
        if (gone and added) or net != allow.get("bindata", 0):
            problems += [f"BinData content removed: {name}" for name in gone]
            problems += [f"BinData content added: {name}" for name in added]
    common = set(old_objects) & set(new_objects)
    mismatched = []
    for instid in sorted(common, key=_instid_order):
        now = {tuple(digest for _, _, digest in shown) for _, _, shown in new_objects[instid]}
        for tag, part, shown in old_objects[instid]:
            if tuple(digest for _, _, digest in shown) in now:
                continue
            was, is_now = _shown_text(shown), _shown_text(new_objects[instid][0][2])
            if was == is_now:
                is_now += " (same name, other bytes)"
            mismatched.append(f"{tag} instid={instid} in {part} shows other content: "
                              f"{was} -> {is_now}")
            break
    notes = []
    if mismatched and old_sequence == new_sequence:
        notes.append(f"NOTE: {len(mismatched)} object instid(s) now name other objects, but "
                     "every picture position shows what it showed before (instids "
                     "reassigned by a save)")
        mismatched = []
    problems += mismatched
    if old_digests != new_digests and not gone and not added:
        notes.append(f"NOTE: BinData entries renamed or regrouped ({len(old_digests)} -> "
                     f"{len(new_digests)}); every content is still present")
    if old_objects and new_objects and not common:
        notes.append("NOTE: no object instid matches between the two files; the per-object "
                     "BinData check was skipped")
    status = "diff" if problems else ("allowed" if gone or added else "same")
    return notes, problems, status


# --------------------------------------------------------------------------
# Captions and numbering model (captions, numbered, refs; renumber/numbering)
# --------------------------------------------------------------------------

CAPTION_KINDS = ("표", "그림", "수식", "사진", "Table", "Figure")
NUMBER_TYPES = ("TABLE", "PICTURE", "EQUATION")
_KIND_RE = re.compile("|".join(sorted(CAPTION_KINDS, key=len, reverse=True)))
_START_ATTRS = (("tbl", "TABLE"), ("pic", "PICTURE"), ("equation", "EQUATION"))
REF_RE = re.compile(r"<\s*(표|그림|수식|사진|Table|Figure)\s*(\d+(?:\.\d+)*)\s*"
                    r"(?:\([^)]*\))?\s*>")


def _int_or(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def begin_numbers(header_root=None):
    """First number per type from header.xml `hh:beginNum` (default 1)."""
    begin = dict.fromkeys(NUMBER_TYPES, 1)
    if header_root is not None:
        for node in header_root.iter():
            if isinstance(node.tag, str) and _local(node.tag) == "beginNum":
                for attr, kind in _START_ATTRS:
                    begin[kind] = _int_or(node.get(attr), 1) or 1
                break
    return begin


def caption_key(prefix, number):
    """Reference key of a caption: `<표 1.1.` + 1 -> `표 1.1.1`.

    Whitespace and leading `<` are removed from the typed prefix, the kind word
    (표, 그림, 수식, 사진, Table, Figure) is separated by one space and the
    number appended. Without a kind word the compacted prefix + number.
    """
    compact = re.sub(r"\s+", "", prefix or "").lstrip("<")
    shown = "?" if number is None else str(number)
    match = _KIND_RE.match(compact)
    if match:
        return f"{match.group(0)} {compact[match.end():]}{shown}"
    return compact + shown


def _text_before(para, target):
    """Own text of `para` before the element `target` (an hp:autoNum)."""
    parts = []
    for run in para:
        if run.tag != HP + "run":
            continue
        for child in run:
            if child is target or any(node is target for node in child.iter()):
                return "".join(parts)
            if child.tag == HP + "t":
                parts.append(run_text(child))
    return "".join(parts)


def numbering_model(roots, header_root=None):
    """Numbered objects and caption numbers in document order.

    Model: every object (hp:tbl, hp:pic, hp:equation, drawing objects ...)
    whose `numberingType` is not NONE takes the next number of its type in
    document order, nested objects included; `hp:newNum num=K numType=T` makes
    K the next number of T; a section's `hp:startNum` tbl/pic/equation > 0
    does the same at the section start; the first numbers come from header
    `hh:beginNum` (default 1). A caption's hp:autoNum shows its object's number.

    Returns (objects, captions), lists of dicts:
      objects:  index, label, tag, numberingType, in_cell, caption, effective,
                element (the object Element)
      captions: label, type, prefix, key, num (stored, int or None), effective
                (int or None when the owning object is not numbered with that
                type), flags (MISMATCH, DUPLICATE, LEADING-EMPTY, NO-PREFIX),
                autonum, object, para, caption (Elements)
    Elements are live: set `autonum.set("num", str(effective))` to resync.
    """
    labels = paragraph_labels(roots)
    next_num = begin_numbers(header_root)
    objects, captions = [], []

    def walk(node, para, in_cell, owner, caption):
        for child in node:
            tag = child.tag
            if not isinstance(tag, str):
                continue
            local = _local(tag)
            if tag == HP + "p":
                walk(child, child, in_cell, owner, caption)
                continue
            if local == "startNum":
                for attr, kind in _START_ATTRS:
                    value = _int_or(child.get(attr), 0)
                    if value > 0:
                        next_num[kind] = value
            elif tag == HP + "newNum":
                kind = child.get("numType")
                value = _int_or(child.get("num"), None)
                if kind and value is not None:
                    next_num[kind] = value
            elif tag == HP + "autoNum" and caption is not None:
                kind = child.get("numType")
                obj, obj_kind, obj_num = owner if owner else (None, None, None)
                effective = obj_num if obj_kind is not None and obj_kind == kind else None
                captions.append({
                    "label": labels.get(id(para), "?"), "type": kind,
                    "prefix": _text_before(para, child),
                    "num": _int_or(child.get("num"), None), "effective": effective,
                    "autonum": child, "object": obj, "para": para, "caption": caption})
            kind = child.get("numberingType")
            if kind is not None:
                number = None
                if kind != "NONE":
                    number = next_num.get(kind, 1)
                    next_num[kind] = number + 1
                    cap = child.find(HP + "caption")
                    objects.append({
                        "index": len(objects), "label": labels.get(id(para), "?"),
                        "tag": local, "numberingType": kind, "in_cell": in_cell,
                        "caption": cap is not None and cap.find(".//" + HP + "autoNum")
                        is not None,
                        "effective": number, "element": child})
                walk(child, para, in_cell, (child, None if kind == "NONE" else kind, number),
                     caption)
            elif tag == HP + "tc":
                walk(child, para, True, owner, caption)
            elif tag == HP + "caption":
                walk(child, para, in_cell, owner, child)
            else:
                walk(child, para, in_cell, owner, caption)

    for _, root in roots:
        walk(root, None, False, None, None)

    for cap in captions:
        number = cap["effective"] if cap["effective"] is not None else cap["num"]
        cap["key"] = caption_key(cap["prefix"], number)
        flags = []
        if cap["num"] != cap["effective"]:
            flags.append("MISMATCH")
        earlier = []
        for para in top_paragraphs(cap["caption"]):
            if para is cap["para"]:
                break
            earlier.append(para)
        if any(not "".join(para_lines(p)).strip() for p in earlier):
            flags.append("LEADING-EMPTY")
        if not _KIND_RE.match(re.sub(r"\s+", "", cap["prefix"]).lstrip("<")):
            flags.append("NO-PREFIX")
        cap["flags"] = flags
    seen = {}
    for cap in captions:
        seen[cap["key"]] = seen.get(cap["key"], 0) + 1
    for cap in captions:
        if seen[cap["key"]] > 1:
            cap["flags"].insert(1 if "MISMATCH" in cap["flags"] else 0, "DUPLICATE")
    return objects, captions


def header_root_of(path):
    """Parsed Contents/header.xml, or None."""
    with zipfile.ZipFile(path) as zf:
        if "Contents/header.xml" not in zf.namelist():
            return None
        return ET.fromstring(zf.read("Contents/header.xml"))


def numbering_of(path):
    """numbering_model() of the HWPX file at `path`."""
    return numbering_model(section_roots(path), header_root_of(path))


CAPTION_FIELDS = ("label", "type", "prefix", "key", "num", "effective", "flags")
NUMBERED_FIELDS = ("index", "label", "tag", "numberingType", "in_cell", "caption",
                   "effective")


def caption_lines(captions):
    """(`captions` output lines, exit code)."""
    lines = []
    for cap in captions:
        eff = "-" if cap["effective"] is None else cap["effective"]
        num = "-" if cap["num"] is None else cap["num"]
        lines.append(f"CAPTION [{cap['label']}] {cap['type']} key={cap['key']!r} num={num} "
                     f"effective={eff}" + "".join(" " + flag for flag in cap["flags"]))
    flagged = sum(1 for cap in captions if cap["flags"])
    lines.append(f"captions: {len(captions)}, flagged: {flagged}")
    bad = any(flag in ("MISMATCH", "DUPLICATE") for cap in captions for flag in cap["flags"])
    return lines, 1 if bad else 0


def numbered_lines(objects):
    lines = []
    for obj in objects:
        lines.append(f"OBJECT {obj['index']} [{obj['label']}] {obj['tag']} "
                     f"numberingType={obj['numberingType']} in_cell={int(obj['in_cell'])} "
                     f"caption={int(obj['caption'])} effective={obj['effective']}")
        if obj["in_cell"] and not obj["caption"]:
            lines.append(f"NOTE: object {obj['index']} sits in a table cell without a "
                         f"caption but is numbered as {obj['numberingType']}: it consumes "
                         "a caption number (hwpx_edit.py numbering --in-cells --type NONE)")
    lines.append(f"numbered: {len(objects)}")
    return lines


def find_refs(roots, keys, expand_ranges=False):
    """Bracketed references (`<표 1.2.1>`) outside captions, checked against keys.

    Returns dicts: label, text (the matched reference), key, status (OK|MISSING).
    `<A>~<B>` gives both endpoints; with expand_ranges also every number in
    between when A and B differ only in the last component.
    """
    keys = set(keys)
    found = []
    for label, text, _ in entries(roots):
        if re.search(r"(^| )caption( |$)", label):
            continue
        matches = list(REF_RE.finditer(text))
        for pos, match in enumerate(matches):
            items = [(match.group(0), f"{match.group(1)} {match.group(2)}")]
            if expand_ranges and pos + 1 < len(matches):
                nxt = matches[pos + 1]
                head_a, _, last_a = match.group(2).rpartition(".")
                head_b, _, last_b = nxt.group(2).rpartition(".")
                if (re.fullmatch(r"\s*~\s*", text[match.end():nxt.start()])
                        and match.group(1) == nxt.group(1) and head_a == head_b
                        and int(last_a) + 1 < int(last_b)):
                    span = text[match.start():nxt.end()]
                    for number in range(int(last_a) + 1, int(last_b)):
                        inner = f"{head_a}.{number}" if head_a else str(number)
                        items.append((span, f"{match.group(1)} {inner}"))
            for shown, key in items:
                found.append({"label": label, "text": shown, "key": key,
                              "status": "OK" if key in keys else "MISSING"})
    return found


def ref_lines(refs):
    lines = [f"REF [{ref['label']}] {ref['text']!r} key={ref['key']!r} {ref['status']}"
             for ref in refs]
    missing = sum(1 for ref in refs if ref["status"] == "MISSING")
    lines.append(f"refs: {len(refs)} checked, {missing} missing")
    return lines, 1 if missing else 0


# --------------------------------------------------------------------------
# verify-edit
# --------------------------------------------------------------------------

def verify_edit(before, after, allow=None, max_changed=None, diff_cap=40):
    """One-step check of an edited HWPX `after` against the original `before`.

    Checks: manifest of `after`, object inventory (deltas must match `allow`,
    a {key: delta} dict), BinData by content and per object (`bindata_check`;
    `allow["bindata"]` is the expected change in distinct contents), forced
    breaks, paragraph text diff.
    changed = sum over non-equal opcodes of max(removed, added) paragraphs.
    Fails when objects or bindata differ (beyond `allow`), the manifest is
    bad, or changed > max_changed (None = no limit). Forced break changes are
    reported, not failed.

    Returns a dict: ok, changed, objects (same|allowed|diff), bindata
    (same|allowed|diff), breaks (same|diff), manifest (ok|bad), problems,
    lines (output lines without the result), result (the RESULT line).
    """
    allow = dict(allow or {})
    manifest = check_manifest(after)
    old_roots, new_roots = section_roots(before), section_roots(after)
    text = diff_lines(old_roots, new_roots)
    changed = changed_count(old_roots, new_roots)
    moved = break_diff_lines(old_roots, new_roots)
    old_inv, new_inv = object_inventory(before), object_inventory(after)
    delta_lines, problems = inventory_check(old_inv, new_inv, allow, keys=INVENTORY_TAGS)
    objects = "diff" if problems else ("allowed" if delta_lines else "same")

    bin_notes, bin_problems, bindata = bindata_check(before, after, allow)

    lines = [f"PROBLEM: {p}" for p in manifest]
    lines += delta_lines
    lines += bin_notes
    lines += [f"PROBLEM: {p}" for p in problems + bin_problems]
    shown = text + moved
    lines += shown[:diff_cap]
    if len(shown) > diff_cap:
        lines.append(f"... {len(shown) - diff_cap} more diff line(s)")
    if max_changed is not None and changed > max_changed:
        lines.append(f"PROBLEM: {changed} paragraph(s) changed, more than --max-changed "
                     f"{max_changed}")
    ok = not (manifest or problems or bin_problems
              or (max_changed is not None and changed > max_changed))
    result = (f"RESULT {'OK' if ok else 'FAIL'} verify-edit changed={changed} "
              f"objects={objects} bindata={bindata} breaks={'diff' if moved else 'same'} "
              f"manifest={'bad' if manifest else 'ok'}")
    return {"ok": ok, "changed": changed, "objects": objects, "bindata": bindata,
            "breaks": "diff" if moved else "same", "manifest": "bad" if manifest else "ok",
            "problems": manifest + problems + bin_problems, "lines": lines,
            "result": result}


def identical_problems(first, second):
    """Differences between two HWPX files that should hold the same document:
    paragraph text, tables (geometry and cell text), forced breaks, and the
    object inventory, which counts BinData entries but does not compare their
    content: whether Hangul keeps picture bytes unchanged when it saves an
    externally edited file has not been checked live, so a content check here
    could fail on every picture. [] when identical. (hwp_com rebuild: EDITED
    vs the package Hangul saved from it; ORIGINAL vs the result goes through
    verify_edit, which compares BinData by content.)"""
    a_roots, b_roots = section_roots(first), section_roots(second)
    problems = [f"text {line}" for line in diff_lines(a_roots, b_roots)]
    problems += compare_tables(table_specs(first), table_specs(second))
    problems += [f"break {line}" for line in break_diff_lines(a_roots, b_roots)]
    _, inv = inventory_check(object_inventory(first), object_inventory(second))
    problems += inv
    return problems


# --------------------------------------------------------------------------
# lint
# --------------------------------------------------------------------------

NARROW_TEXT_HU = 3969      # 14 mm
NUMERIC_RE = re.compile(r"^[\d.,/%+\-~() ]+$")


def _margins(tbl, tc):
    """Effective (left, right, top, bottom) of a cell: own cellMargin when
    hasMargin=1, else the table's inMargin."""
    source = tc.find(HP + "cellMargin") if tc.get("hasMargin") == "1" else \
        tbl.find(HP + "inMargin")
    if source is None:
        return (0, 0, 0, 0)
    return tuple(_int_or(source.get(side), 0) for side in ("left", "right", "top", "bottom"))


def _own_pictures(para):
    """hp:pic elements of a paragraph's own runs (not inside nested tables/paragraphs)."""
    found = []

    def walk(node):
        for child in node:
            if child.tag == HP + "pic":
                found.append(child)
            elif child.tag not in (HP + "p", HP + "tbl"):
                walk(child)

    walk(para)
    return found


def _object_width(obj):
    for name in ("sz", "curSz"):
        size = obj.find(HP + name)
        if size is not None and _int_or(size.get("width"), 0):
            return _int_or(size.get("width"), 0)
    return 0


def lint_findings(path):
    """Layout/consistency findings: [(code, severity, location, message)].

    L001 WARN table inMargin 0 while cells with hasMargin=0 carry cellMargin
    L002 WARN column text width < 14 mm holding numeric text
    L003 ERROR itemCnt mismatch in header.xml
    L004 ERROR IDRef used in sections but undefined (char/para/borderFill/style,
               binaryItemIDRef vs the manifest)
    L005 WARN numbered object in a cell without caption
    L006 WARN pictures of one cell paragraph wider than the cell's text width
    L007 WARN heading paragraph (style 개요…) without keepWithNext
    """
    here = __import__("os").path.dirname(__import__("os").path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import hwpx_lib

    roots = section_roots(path)
    header = header_root_of(path)
    labels = paragraph_labels(roots)
    parents = {}
    for _, root in roots:
        for parent in root.iter():
            for child in parent:
                parents[child] = parent

    def where(elem):
        node = elem
        while node is not None and node.tag != HP + "p":
            node = parents.get(node)
        return labels.get(id(node), "?") if node is not None else "?"

    found = []
    tables = [tbl for _, root in roots for tbl in root.iter(HP + "tbl")]
    for index, tbl in enumerate(tables):
        loc = f"{where(tbl)} table {index}"
        cells = hwpx_lib.table_cells(tbl)
        inner = tbl.find(HP + "inMargin")
        inner_zero = inner is None or all(_int_or(inner.get(s), 0) == 0
                                          for s in ("left", "right", "top", "bottom"))
        ignored = [c for c in cells if c.tc.get("hasMargin", "0") != "1"
                   and c.tc.find(HP + "cellMargin") is not None
                   and any(_int_or(c.tc.find(HP + "cellMargin").get(s), 0)
                           for s in ("left", "right", "top", "bottom"))]
        if inner_zero and ignored:
            found.append(("L001", "WARN", loc,
                          f"inMargin is 0 and {len(ignored)} cell(s) have hasMargin=0 with a "
                          "non-zero cellMargin: those margins are ignored and text touches "
                          "the borders (hwpx_edit.py cell-margin)"))
        narrow = {}
        for cell in cells:
            left, right, _, _ = _margins(tbl, cell.tc)
            text_width = cell.width - left - right
            if cell.col_span == 1 and text_width < NARROW_TEXT_HU:
                value = block_text(cell.tc, tables=False).strip()
                if len(value) >= 3 and NUMERIC_RE.match(value):
                    narrow.setdefault(cell.col, (text_width, value))
            for para in top_paragraphs(cell.tc):
                pics = _own_pictures(para)
                total = sum(_object_width(pic) for pic in pics)
                if pics and total > text_width:
                    found.append(("L006", "WARN", f"{loc} ({cell.row},{cell.col})",
                                  f"{len(pics)} picture(s) {total} HU wide in a cell with "
                                  f"text width {text_width} HU ({text_width * 25.4 / 7200:.1f}"
                                  " mm): they will be shrunk or overflow"))
        for col, (width, value) in sorted(narrow.items()):
            found.append(("L002", "WARN", loc,
                          f"column {col} text width {width} HU ({width * 25.4 / 7200:.1f} mm) "
                          f"is narrow for numbers like {value!r}: they may wrap "
                          "(hwpx_edit.py col-width)"))

    defined = {"charPrIDRef": set(), "paraPrIDRef": set(), "borderFillIDRef": set(),
               "styleIDRef": set()}
    if header is not None:
        registry = hwpx_lib.HeaderRegistry(header)
        for problem in registry.item_count_problems():
            found.append(("L003", "ERROR", "header.xml", problem))
        for tag, attr in (("charPr", "charPrIDRef"), ("paraPr", "paraPrIDRef"),
                          ("borderFill", "borderFillIDRef"), ("style", "styleIDRef")):
            defined[attr] = {node.get("id") for node in header.iter(HH + tag)}
    with zipfile.ZipFile(path) as zf:
        items = set()
        if "Contents/content.hpf" in zf.namelist():
            for node in ET.fromstring(zf.read("Contents/content.hpf")).iter():
                if isinstance(node.tag, str) and _local(node.tag) == "item":
                    items.add(node.get("id"))
    dangling = {}
    for _, root in roots:
        for elem in root.iter():
            for attr, ids in defined.items():
                value = elem.get(attr)
                if value is not None and header is not None and value not in ids:
                    dangling.setdefault((attr, value), []).append(elem)
            value = elem.get("binaryItemIDRef")
            if value is not None and value not in items:
                dangling.setdefault(("binaryItemIDRef", value), []).append(elem)
    for (attr, value), elems in dangling.items():
        home = "the manifest (content.hpf)" if attr == "binaryItemIDRef" else "header.xml"
        found.append(("L004", "ERROR", where(elems[0]),
                      f"{attr}={value} used {len(elems)}x but not defined in {home}"))

    objects, _ = numbering_model(roots, header)
    for obj in objects:
        if obj["in_cell"] and not obj["caption"]:
            found.append(("L005", "WARN", obj["label"],
                          f"{obj['tag']} (numbered object {obj['index']}) in a cell has "
                          f"numberingType={obj['numberingType']} and no caption: it consumes "
                          "a caption number (hwpx_edit.py numbering --in-cells --type NONE)"))

    if header is not None:
        styles = {node.get("id"): node for node in header.iter(HH + "style")}
        keep = {}
        for node in header.iter(HH + "paraPr"):
            brk = node.find(HH + "breakSetting")
            keep[node.get("id")] = brk is not None and brk.get("keepWithNext") == "1"
        loose = {}
        for _, root in roots:
            for para in root.iter(HP + "p"):
                style = styles.get(para.get("styleIDRef"))
                if style is not None and (style.get("name") or "").startswith("개요") \
                        and not keep.get(para.get("paraPrIDRef"), True):
                    loose.setdefault(style.get("name"), []).append(para)
        for name, paras in loose.items():
            found.append(("L007", "WARN", labels.get(id(paras[0]), "?"),
                          f"{len(paras)} heading paragraph(s) in style {name!r} without "
                          "keepWithNext: a heading can end a page"))
    return found


def lint_lines(findings):
    lines = [f"LINT {code} {severity} [{loc}] {message}"
             for code, severity, loc, message in findings]
    errors = sum(1 for f in findings if f[1] == "ERROR")
    warnings = sum(1 for f in findings if f[1] == "WARN")
    lines.append(f"lint: {errors} error(s), {warnings} warning(s)")
    return lines, 1 if errors else 0


# --------------------------------------------------------------------------
# --merge-cells
# --------------------------------------------------------------------------

_CELL_LINE = re.compile(r"^\[([^\]]* table \d+ \(\d+,\d+\))\] ?(.*)$", re.S)


def merge_cell_lines(lines):
    """Join consecutive `[… table T (r,c)] text` lines of the same cell with ` | `."""
    out, last = [], None
    for line in lines:
        match = _CELL_LINE.match(line)
        if match and last is not None and match.group(1) == last:
            out[-1] += " | " + match.group(2)
            continue
        out.append(line)
        last = match.group(1) if match else None
    return out


# --------------------------------------------------------------------------
# command line
# --------------------------------------------------------------------------

NEW_COMMANDS = ("objects", "verify-edit", "captions", "numbered", "refs", "lint")


def _strip(records, fields):
    return [{key: record[key] for key in fields} for record in records]


def run_new_command(cmd, argv):
    """objects / verify-edit / captions / numbered / refs / lint (argparse)."""
    import argparse
    ap = argparse.ArgumentParser(prog=f"hwpx_check.py {cmd}")
    if cmd == "objects":
        ap.description = ("Object inventory (`OBJECTS key=value ...`); with AFTER, the "
                          "deltas (`DELTA tag before -> after (+n)`), exit 1 unless allowed.")
        ap.add_argument("file")
        ap.add_argument("after", nargs="?")
        ap.add_argument("--allow", action="append", default=[], metavar="TAG=DELTA",
                        help="accept this exact change of a count (repeatable)")
    elif cmd == "verify-edit":
        ap.description = ("Check an edited HWPX against the original: manifest, object "
                          "inventory, BinData, forced breaks, paragraph diff. BinData is "
                          "compared by content, not by entry name, and every object with "
                          "an instid must still show the picture it showed before. Last "
                          "line `RESULT OK|FAIL verify-edit changed=N objects=... "
                          "bindata=... breaks=... manifest=...`; exit 1 on FAIL. "
                          "--allow bindata=N accepts N more (or fewer) distinct contents.")
        ap.add_argument("file", metavar="BEFORE")
        ap.add_argument("after", metavar="AFTER")
        ap.add_argument("--allow", action="append", default=[], metavar="TAG=DELTA",
                        help="accept this exact change of an object count (repeatable)")
        ap.add_argument("--max-changed", type=int, metavar="N",
                        help="fail when more than N paragraphs changed")
    else:
        ap.description = {
            "captions": "Captions with an automatic number: stored vs effective number, "
                        "reference key, flags MISMATCH DUPLICATE LEADING-EMPTY NO-PREFIX; "
                        "exit 1 on MISMATCH or DUPLICATE.",
            "numbered": "Objects with numberingType != NONE in document order.",
            "refs": "Bracketed references (<표 1.2.1>) checked against caption keys; "
                    "exit 1 if any is missing.",
            "lint": "Layout and consistency lint (L001-L007); exit 1 on errors.",
        }[cmd]
        ap.add_argument("file")
        if cmd != "lint":
            ap.add_argument("--json", action="store_true", help="print JSON")
        if cmd == "refs":
            ap.add_argument("--expand-ranges", action="store_true",
                            help="<A>~<B>: also check every number in between")
    args = ap.parse_args(argv)
    try:
        allow = parse_allow(getattr(args, "allow", None))
    except ValueError as exc:
        print("ERROR:", exc)
        return 2

    if cmd == "objects":
        before = object_inventory(args.file)
        if not args.after:
            print(inventory_line(before))
            return 0
        after = object_inventory(args.after)
        lines, problems = inventory_check(before, after, allow)
        for line in lines:
            print(line)
        print("objects identical" if not lines else f"{len(lines)} difference(s)")
        return 1 if problems else 0
    if cmd == "verify-edit":
        report = verify_edit(args.file, args.after, allow, args.max_changed)
        for line in report["lines"]:
            print(line)
        print(report["result"])
        return 0 if report["ok"] else 1
    if cmd == "lint":
        lines, code = lint_lines(lint_findings(args.file))
        print("\n".join(lines))
        return code
    objects, captions = numbering_of(args.file)
    if cmd == "captions":
        lines, code = caption_lines(captions)
        data = _strip(captions, CAPTION_FIELDS)
    elif cmd == "numbered":
        lines, code = numbered_lines(objects), 0
        data = _strip(objects, NUMBERED_FIELDS)
    else:
        refs = find_refs(section_roots(args.file), [c["key"] for c in captions],
                         args.expand_ranges)
        lines, code = ref_lines(refs)
        data = refs
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print("\n".join(lines))
    return code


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
    if len(argv) > 1 and argv[1] in NEW_COMMANDS:
        return run_new_command(argv[1], argv[2:])
    if argv[1:] in (["--help"], ["-h"]):
        print(__doc__)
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
            if "--merge-cells" in flags and "--structure" in flags:
                lines = merge_cell_lines(lines)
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
