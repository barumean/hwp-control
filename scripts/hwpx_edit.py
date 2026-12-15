"""One-shot HWPX edits with built-in verification — stdlib only, no Hangul.

Run from any working directory:
    python hwpx_edit.py replace FILE.hwpx OLD NEW (--cell TABLE:ROW:COL |
                        --anchor CELLTEXT [--move left|right|up|down ...] |
                        --nth N | --after TEXT)
    python hwpx_edit.py fill    FILE.hwpx LABEL=VALUE [...] [--below LABEL=VALUE]
                                [--cell TABLE:ROW:COL=VALUE]
    python hwpx_edit.py width   FILE.hwpx --table TABLE (--mm MM | --hu HU)
    python hwpx_edit.py delete-range FILE.hwpx START [END] [--inclusive]
    python hwpx_edit.py move-range   FILE.hwpx START [END] [--inclusive]
                                     (--before TARGET | --after TARGET)
    python hwpx_edit.py insert-after FILE.hwpx ANCHOR TEXT [--like PARAGRAPH]
    python hwpx_edit.py join         FILE.hwpx PARAGRAPH [--sep TEXT] [--line-breaks]
    python hwpx_edit.py page-break   FILE.hwpx PARAGRAPH (--on | --off)
Every command takes --out OUT.hwpx (default FILE_edited.hwpx) or --in-place.

`replace` matches text across run boundaries (a word split by formatting) and
stops with exit 2 if an occurrence spans a tab, line break, field marker, or
object. `--cell` replaces every occurrence in one table cell; `--anchor` names
that cell by its whole text (spaces ignored, `TEXT{{n}}` for the n-th match)
and `--move` steps from it to a neighbour. `--nth N` replaces only the N-th
occurrence in the document (from 0, numbered as `hwpx_check.py find` prints
them); `--after TEXT` replaces the first occurrence that follows TEXT.

`fill` writes into empty table cells (forms without click-here fields).
`LABEL=VALUE` fills the cell to the right of the cell whose whole text is LABEL
(spaces ignored, merged cells handled); `--below` fills the cell underneath;
`--cell` addresses a cell directly. `LABEL{{n}}` picks the n-th matching label
(from 0) when several cells carry the same text. A target that already holds
text, an object, or a field stops the command with exit 2.

The paragraph commands work on body paragraphs (not on paragraphs inside
table cells). A paragraph is named `@N` (its number in `hwpx_check.py text
FILE --structure`) or by the text it starts with (spaces ignored; it must
match one paragraph, `TEXT{{n}}` picks the n-th). `delete-range` removes START
up to but not including END (only START when END is omitted; `--inclusive`
removes END too). `move-range` moves the same kind of range before or after
TARGET. `insert-after` adds a paragraph formatted like ANCHOR (or like
`--like`); a line break in TEXT starts another paragraph. `join` merges the
next paragraph into PARAGRAPH, or with `--line-breaks` removes the forced line
breaks (Shift+Enter) inside it. `page-break` sets or clears the forced page
break before a paragraph. A forced page break belongs to its paragraph: it
moves or disappears with it, and the command says so in a NOTE.

Never modifies the source unless --in-place is given (use that only on a
working copy). The edit is written to a temp file, reopened, and verified
(requested change applied, everything else preserved, manifest OK) before it
replaces the output path. On any failed check the previous output file is
kept. Exit codes: 0 verified, 1 verification failed, 2 usage/target error.
"""
import argparse
import copy
import os
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hwpx_check as chk

HP = chk.HP
WIDTH_TOL = 30
NAMESPACES = {
    "hh": "http://www.hancom.co.kr/hwpml/2011/head",
    "hc": "http://www.hancom.co.kr/hwpml/2011/core",
    "hp": "http://www.hancom.co.kr/hwpml/2011/paragraph",
    "hs": "http://www.hancom.co.kr/hwpml/2011/section",
}


class EditError(Exception):
    pass


def load_sections(path):
    with zipfile.ZipFile(path) as zf:
        parts, problems = chk.spine_sections(zf)
        if problems:
            raise EditError("; ".join(problems))
        roots = [(name, ET.fromstring(zf.read(name))) for name in parts]
    return roots


def find_table(roots, index):
    tables = [(name, root, tbl)
              for name, root in roots for tbl in root.iter(HP + "tbl")]
    if not 0 <= index < len(tables):
        raise EditError(f"table {index} not found (document has {len(tables)} table(s))")
    return tables[index]


def find_cell(tbl, row, col):
    for tr in tbl.findall(HP + "tr"):
        for tc in tr.findall(HP + "tc"):
            addr = tc.find(HP + "cellAddr")
            if (addr is not None and int(addr.get("rowAddr")) == row
                    and int(addr.get("colAddr")) == col):
                return tc
    raise EditError(f"cell ({row},{col}) not found in target table")


def nontable_text(roots):
    out = []
    for name, root in roots:
        inside = set()
        for tbl in root.iter(HP + "tbl"):
            for t in tbl.iter(HP + "t"):
                inside.add(id(t))
        out.append("".join(chk.run_text(t) for t in root.iter(HP + "t")
                           if id(t) not in inside))
    return out


def own_text(para):
    """The paragraph's own visible text (nested paragraphs and guide text excluded)."""
    return next((text for _, text, node in chk.para_entries(para, "@", [0])
                 if node is para), "")


def replace_in_segment(slots, old, new, only=None):
    """Replace occurrences inside one piece of contiguous text.

    `only` limits the edit to occurrences starting at those offsets.
    """
    texts = [getattr(elem, attr) or "" for elem, attr in slots]
    joined = "".join(texts)
    bounds, pos = [], 0
    for text in texts:
        bounds.append((pos, pos + len(text)))
        pos += len(text)
    pieces = [[] for _ in slots]

    def keep(start, end):
        for index, (low, high) in enumerate(bounds):
            if max(low, start) < min(high, end):
                pieces[index].append(joined[max(low, start):min(high, end)])

    hits = [hit for hit in chk.find_all(joined, old) if only is None or hit in only]
    cursor = 0
    for hit in hits:
        keep(cursor, hit)
        owner = next(index for index, (low, high) in enumerate(bounds)
                     if low <= hit < high)
        pieces[owner].append(new)
        cursor = hit + len(old)
    keep(cursor, len(joined))
    for (elem, attr), before, parts in zip(slots, texts, pieces):
        if "".join(parts) != before:
            setattr(elem, attr, "".join(parts))
    return len(hits)


def strip_layout(node):
    """Drop cached line layout (hp:linesegarray); Hangul rebuilds it on open."""
    for para in node.iter(HP + "p"):
        for seg in para.findall(HP + "linesegarray"):
            para.remove(seg)


def replace_in_cell(tc, old, new):
    """Replace every occurrence in the cell's own paragraphs (nested tables excluded)."""
    count = 0
    for para in chk.top_paragraphs(tc):
        before = own_text(para)
        if old not in before:
            continue
        count += sum(replace_in_segment(slots, old, new)
                     for slots, guide in chk.text_segments(para) if not guide)
        if own_text(para) != before.replace(old, new):
            raise EditError(f"an occurrence of {old!r} spans a tab, line break, field "
                            "marker, or object; use the manual recipe in "
                            "references/hwpx-xml-editing.md instead")
        for seg in para.findall(HP + "linesegarray"):
            para.remove(seg)
    return count


def scale_width(tbl, target):
    holder = chk.width_holder(tbl)
    current = int(holder.get("width") or 0)
    if current <= 0:
        raise EditError("target table has no positive width (hp:sz)")
    if holder.get("widthRelTo", "ABSOLUTE") != "ABSOLUTE":
        raise EditError("target table width is relative "
                        f"(widthRelTo={holder.get('widthRelTo')}), not an absolute size")
    if abs(current - target) <= WIDTH_TOL:
        return None
    scale = target / current
    cells = []
    for tr in tbl.findall(HP + "tr"):
        for tc in tr.findall(HP + "tc"):
            addr = tc.find(HP + "cellAddr")
            span = tc.find(HP + "cellSpan")
            size = tc.find(HP + "cellSz")
            if addr is None or span is None or size is None:
                raise EditError("target table cell lacks cellAddr/cellSpan/cellSz")
            cells.append((int(addr.get("colAddr")), int(span.get("colSpan")), size))
    col_cnt = int(tbl.get("colCnt"))
    grid = {}
    for col, span, size in cells:
        if span == 1:
            grid[col] = int(size.get("width"))
    if len(grid) == col_cnt:
        new_cols = {col: round(width * scale) for col, width in grid.items()}
        new_cols[col_cnt - 1] += target - sum(new_cols.values())
        for col, span, size in cells:
            size.set("width", str(sum(new_cols[c] for c in range(col, col + span))))
    else:
        for col, span, size in cells:
            size.set("width", str(round(int(size.get("width")) * scale)))
    holder.set("width", str(target))
    for para in tbl.iter(HP + "p"):
        for seg in para.findall(HP + "linesegarray"):
            para.remove(seg)
    return current


def serialize(root):
    for prefix, uri in NAMESPACES.items():
        ET.register_namespace(prefix, uri)
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True)


def write_package(src, dst, edited):
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w") as zout:
        for item in zin.infolist():
            data = edited.get(item.filename)
            if data is None:
                data = zin.read(item.filename)
            zout.writestr(item, data)


def split_pair(item):
    name, sep, value = item.partition("=")
    if not sep or not name:
        raise EditError(f"expected NAME=VALUE, got {item!r}")
    return name, value.replace("\r\n", "\n")


def squash(text):
    return "".join(text.split())


def table_cells(tbl):
    """The table's own cells as (tc, row, col, rowSpan, colSpan)."""
    cells = []
    for tr in tbl.findall(HP + "tr"):
        for tc in tr.findall(HP + "tc"):
            addr, span = tc.find(HP + "cellAddr"), tc.find(HP + "cellSpan")
            if addr is not None and span is not None:
                cells.append((tc, int(addr.get("rowAddr")), int(addr.get("colAddr")),
                              int(span.get("rowSpan")), int(span.get("colSpan"))))
    return cells


def find_label(tables, label):
    """Locate the cell whose whole text is the label: (table index, cells, cell)."""
    name, index = label, None
    if label.endswith("}}") and "{{" in label:
        name, _, number = label[:-2].rpartition("{{")
        if not number.isdigit():
            raise EditError(f"bad label index in {label!r}; use LABEL{{{{n}}}} with n from 0")
        index = int(number)
    wanted = squash(name)
    if not wanted:
        raise EditError("label must not be empty")
    hits = []
    for tindex, (_, _, tbl) in enumerate(tables):
        cells = table_cells(tbl)
        for cell in cells:
            if squash(chk.block_text(cell[0], tables=False)) == wanted:
                hits.append((tindex, cells, cell))
    if not hits:
        raise EditError(f"label {name!r} not found; a label must be the whole text of a "
                        "table cell (spaces ignored). List the cells with: "
                        "hwpx_check.py tables FILE --cells")
    if index is None:
        if len(hits) > 1:
            where = ", ".join(f"table {t} ({cell[1]},{cell[2]})" for t, _, cell in hits)
            raise EditError(f"label {name!r} matches {len(hits)} cells: {where}; pick one "
                            f"with {name}{{{{n}}}} (n from 0) or use --cell")
        index = 0
    if index >= len(hits):
        raise EditError(f"label {name!r} has only {len(hits)} match(es); "
                        f"{label!r} is out of range")
    return hits[index]


def neighbor(cells, label_cell, below):
    """The cell right of (or below) the label cell, merged cells included."""
    _, row, col, row_span, col_span = label_cell
    for cell in cells:
        _, r, c, rs, cs = cell
        if below and r == row + row_span and c <= col < c + cs:
            return cell
        if not below and c == col + col_span and r <= row < r + rs:
            return cell
    return None


def set_cell_text(tc, value, where):
    """Put value into an empty cell, keeping the cell's own character shape."""
    paras = list(chk.top_paragraphs(tc))
    for para in paras:
        for node in para:
            if node.tag == HP + "linesegarray":
                continue
            if node.tag != HP + "run" or any(child.tag != HP + "t" for child in node):
                raise EditError(f"{where} holds an object or a field (table, picture, 누름틀), "
                                "not plain empty space; fill a field by its name with "
                                "hwp_com.py fill, or edit the cell in Hangul")
    existing = chk.block_text(tc, tables=False)
    if existing.strip():
        raise EditError(f"{where} already contains {existing!r}; to change existing text "
                        "use: replace --cell TABLE:ROW:COL OLD NEW")
    run = paras[0].find(HP + "run") if paras else None
    if run is None:
        raise EditError(f"{where} has no text run to fill")
    t = run.find(HP + "t")
    if t is None:
        t = ET.SubElement(run, HP + "t")
    for child in list(t):
        t.remove(child)
    lines = value.split("\n")
    t.text = lines[0]
    for line in lines[1:]:
        ET.SubElement(t, HP + "lineBreak").tail = line
    for seg in paras[0].findall(HP + "linesegarray"):
        paras[0].remove(seg)


def fill(src, out, right=(), below=(), cells=()):
    """Fill empty table cells and save a verified copy.

    right/below: "LABEL=VALUE" items; cells: "TABLE:ROW:COL=VALUE" items.
    Returns (exit code, targets); each target has table, row, col, value, text
    (the cell text after the edit) and label.
    """
    roots = load_sections(src)
    before_specs = chk.table_specs(src)
    tables = [(name, root, tbl) for name, root in roots for tbl in root.iter(HP + "tbl")]
    planned = []
    for items, is_below in ((right, False), (below, True)):
        for item in items:
            label, value = split_pair(item)
            tindex, table, label_cell = find_label(tables, label)
            target = neighbor(table, label_cell, is_below)
            if target is None:
                side = "below" if is_below else "to the right of"
                raise EditError(f"no cell {side} label {label!r} "
                                f"(table {tindex} cell ({label_cell[1]},{label_cell[2]}))")
            planned.append((tindex, target[0], target[1], target[2], value, label))
    for item in cells:
        address, value = split_pair(item)
        try:
            tindex, row, col = (int(part) for part in address.split(":"))
        except ValueError:
            raise EditError(f"expected TABLE:ROW:COL=VALUE, got {item!r}")
        if not 0 <= tindex < len(tables):
            raise EditError(f"table {tindex} not found (document has {len(tables)} table(s))")
        planned.append((tindex, find_cell(tables[tindex][2], row, col), row, col, value, None))
    if not planned:
        raise EditError("nothing to fill; give LABEL=VALUE, --below, or --cell")
    seen, targets, names = set(), [], set()
    expected_specs = copy.deepcopy(before_specs)
    for tindex, tc, row, col, value, label in planned:
        where = f"table {tindex} cell ({row},{col})"
        if (tindex, row, col) in seen:
            raise EditError(f"{where} is targeted more than once")
        seen.add((tindex, row, col))
        set_cell_text(tc, value, where)
        text = chk.block_text(tc, tables=False)
        if text.strip() != value.strip():
            raise EditError(f"{where}: wrote {value!r} but the cell reads {text!r}")
        for cell in expected_specs[tindex]["cells"]:
            if (cell["row"], cell["col"]) == (row, col):
                cell["text"] = text
        names.add(tables[tindex][0])
        targets.append({"table": tindex, "row": row, "col": col, "value": value,
                        "text": text, "label": label})
    summary = "fill " + ", ".join(
        f"table {t['table']} cell ({t['row']},{t['col']})"
        + (f" [{t['label']}]" if t["label"] else "") + f" = {t['value']!r}" for t in targets)
    return save_verified(src, out, roots, names, expected_specs, summary), targets


def save_verified(src, out, roots, names, expected_specs, summary, check=None):
    """Write the edited parts to a temp package, verify it, then replace out."""
    before_body = nontable_text(load_sections(src))

    def diffs(tmp):
        after_specs = chk.table_specs(tmp)
        found = chk.compare_tables(expected_specs, after_specs)
        if nontable_text(load_sections(tmp)) != before_body:
            found.append("body text outside tables changed")
        if check:
            found.extend(check(after_specs))
        return found

    return publish(src, out, roots, names, diffs, summary)


def publish(src, out, roots, names, diffs, summary, notes=()):
    """Shared tail: temp package -> manifest check -> diffs(tmp) -> replace out."""
    edited = {name: serialize(root) for name, root in roots if name in names}
    tmp_fd, tmp = tempfile.mkstemp(prefix=".hwpx_edit_", suffix=".hwpx",
                                   dir=os.path.dirname(out))
    os.close(tmp_fd)
    try:
        write_package(src, tmp, edited)
        problems = chk.check_manifest(tmp)
        found = diffs(tmp)
        if problems or found:
            for problem in problems:
                print("PROBLEM:", problem)
            for diff in found:
                print("DIFF:", diff)
            print(f"FAIL verification; {out} left untouched")
            return 1
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    for note in notes:
        print("NOTE:", note)
    print(f"OK {summary}; verified; saved {out}")
    return 0


# --- replace -----------------------------------------------------------------

DIRECTIONS = ("left", "right", "up", "down")


def step(cells, cell, direction):
    """The neighbouring cell in one direction, merged cells included."""
    _, row, col, row_span, col_span = cell
    for other in cells:
        _, r, c, rs, cs = other
        if direction == "right" and c == col + col_span and r <= row < r + rs:
            return other
        if direction == "left" and c + cs == col and r <= row < r + rs:
            return other
        if direction == "down" and r == row + row_span and c <= col < c + cs:
            return other
        if direction == "up" and r + rs == row and c <= col < c + cs:
            return other
    return None


def resolve_cell(tables, args):
    """(table index, tc, row, col) from --cell or --anchor/--move."""
    if args.cell:
        try:
            tindex, row, col = (int(part) for part in args.cell.split(":"))
        except ValueError:
            raise EditError(f"expected TABLE:ROW:COL, got {args.cell!r}")
        if not 0 <= tindex < len(tables):
            raise EditError(f"table {tindex} not found (document has {len(tables)} table(s))")
        return tindex, find_cell(tables[tindex][2], row, col), row, col
    tindex, cells, cell = find_label(tables, args.anchor)
    for direction in args.move:
        nxt = step(cells, cell, direction)
        if nxt is None:
            raise EditError(f"no cell {direction} of table {tindex} cell ({cell[1]},{cell[2]}) "
                            f"while moving from anchor {args.anchor!r}")
        cell = nxt
    return tindex, cell[0], cell[1], cell[2]


def single_replacement(before, after, old, new):
    """True when after is before with exactly one occurrence of old replaced."""
    start = before.find(old)
    while start >= 0:
        if before[:start] + new + before[start + len(old):] == after:
            return True
        start = before.find(old, start + 1)
    return False


def replace_cmd(args, src, out):
    if not args.old:
        raise EditError("OLD text must not be empty")
    chosen = [name for name in ("cell", "anchor", "nth", "after")
              if getattr(args, name) is not None]
    if len(chosen) != 1:
        raise EditError("choose one of --cell, --anchor, --nth, --after")
    if args.move and not args.anchor:
        raise EditError("--move needs --anchor")
    roots = load_sections(src)
    before_specs = chk.table_specs(src)
    if chosen[0] in ("cell", "anchor"):
        tables = [(name, root, tbl) for name, root in roots for tbl in root.iter(HP + "tbl")]
        tindex, tc, row, col = resolve_cell(tables, args)
        count = replace_in_cell(tc, args.old, args.new)
        if count == 0:
            raise EditError(f"{args.old!r} not found in table {tindex} cell ({row},{col}); "
                            "check the cell text with hwpx_check.py tables "
                            "(a nested table's text belongs to that table's own cells)")
        expected_specs = copy.deepcopy(before_specs)
        for cell in expected_specs[tindex]["cells"]:
            if (cell["row"], cell["col"]) == (row, col):
                cell["text"] = chk.block_text(tc, tables=False)
        summary = (f"replace table {tindex} cell ({row},{col}): "
                   f"{args.old!r} -> {args.new!r} ({count} occurrence(s))")
        return save_verified(src, out, roots, {tables[tindex][0]}, expected_specs, summary)

    hits = chk.occurrences(roots, args.old)
    if not hits:
        raise EditError(f"{args.old!r} not found (or every occurrence spans a tab, line "
                        "break, field marker, or object)")
    if chosen[0] == "nth":
        if not 0 <= args.nth < len(hits):
            raise EditError(f"{args.old!r} has {len(hits)} occurrence(s); --nth {args.nth} is "
                            "out of range (counted from 0; list them with hwpx_check.py find)")
        number = args.nth
    else:
        marks = chk.occurrences(roots, args.after)
        if len(marks) != 1:
            raise EditError(f"--after text {args.after!r} occurs {len(marks)} time(s); it must "
                            "occur exactly once (make it longer)")
        mark = marks[0]
        edge = (mark["entry"], mark["piece"], mark["start"] + len(args.after))
        number = next((index for index, hit in enumerate(hits)
                       if (hit["entry"], hit["piece"], hit["start"]) >= edge), None)
        if number is None:
            raise EditError(f"no occurrence of {args.old!r} after {args.after!r}")
    hit = hits[number]
    before_lines = [text for _, text, _ in chk.entries(roots)]
    slots = chk.text_segments(hit["para"])[hit["piece"]][0]
    replace_in_segment(slots, args.old, args.new, only={hit["start"]})
    for seg in hit["para"].findall(HP + "linesegarray"):
        hit["para"].remove(seg)
    names = {name for name, root in roots
             if any(para is hit["para"] for para in root.iter(HP + "p"))}

    def diffs(tmp):
        found = []
        after_lines = [text for _, text, _ in chk.entries(chk.section_roots(tmp))]
        changed = [index for index, (a, b) in enumerate(zip(before_lines, after_lines))
                   if a != b]
        if len(before_lines) != len(after_lines):
            found.append(f"paragraph count {len(before_lines)} -> {len(after_lines)}")
        elif changed != [hit["entry"]] or not single_replacement(
                before_lines[hit["entry"]], after_lines[hit["entry"]], args.old, args.new):
            found.append("the text change is not the one requested replacement: "
                         + "; ".join(f"line {i + 1}: {before_lines[i]!r} -> {after_lines[i]!r}"
                                     for i in changed[:3]) if changed else
                         "the text did not change")
        after_specs = chk.table_specs(tmp)
        shape = chk.compare_tables(before_specs, after_specs, text=False)
        texts = [diff for diff in chk.compare_tables(before_specs, after_specs)
                 if diff not in shape]
        return found + shape + (texts if len(texts) > 1 else [])

    summary = (f"replace occurrence {number} of {args.old!r} -> {args.new!r} "
               f"at [{hit['label']}]")
    return publish(src, out, roots, names, diffs, summary)


# --- paragraphs --------------------------------------------------------------

def load_model(path, roots=None):
    """Body paragraphs with what verification needs: text, tables, forced breaks."""
    roots = roots or load_sections(path)
    specs = chk.table_specs(path)
    counter, blocks, offset = [0], [], 0
    for index, (name, root, para) in enumerate(chk.body_paragraphs(roots)):
        items = chk.para_entries(para, f"@{index}", counter)
        tables = sum(1 for _ in para.iter(HP + "tbl"))
        blocks.append({
            "part": name, "root": root, "para": para,
            "own": next((text for _, text, node in items if node is para), ""),
            "nested": [text for _, text, node in items if node is not para],
            "specs": specs[offset:offset + tables],
            "page": para.get("pageBreak") == "1",
            "column": para.get("columnBreak") == "1",
        })
        offset += tables
    return roots, blocks


def plain(block, **changes):
    """A block as verification compares it (no element references)."""
    return dict({key: block[key] for key in ("own", "nested", "specs", "page", "column")},
                **changes)


def block_diffs(expected, actual):
    found = []
    if len(expected) != len(actual):
        found.append(f"paragraph count: expected {len(expected)}, got {len(actual)}")
    for index, (exp, act) in enumerate(zip(expected, actual)):
        if (exp["own"], exp["nested"]) != (act["own"], act["nested"]):
            found.append(f"paragraph @{index}: expected {[exp['own']] + exp['nested']!r}, "
                         f"got {[act['own']] + act['nested']!r}")
        if (exp["page"], exp["column"]) != (act["page"], act["column"]):
            found.append(f"paragraph @{index}: forced break flags differ")
        if len(found) > 8:
            found.append("...")
            break
    flat = lambda blocks: [spec for block in blocks for spec in block["specs"]]
    return found + chk.compare_tables(flat(expected), flat(actual))


def find_para(blocks, ref):
    """Index of the body paragraph named by @N or by its leading text."""
    if ref.startswith("@") and ref[1:].isdigit():
        index = int(ref[1:])
        if index >= len(blocks):
            raise EditError(f"paragraph {ref} not found (document has {len(blocks)} "
                            "body paragraph(s))")
        return index
    name, pick = ref, None
    if ref.endswith("}}") and "{{" in ref:
        name, _, number = ref[:-2].rpartition("{{")
        if not number.isdigit():
            raise EditError(f"bad index in {ref!r}; use TEXT{{{{n}}}} with n from 0")
        pick = int(number)
    wanted = squash(name)
    if not wanted:
        raise EditError("paragraph text must not be empty")
    hits = [index for index, block in enumerate(blocks)
            if squash(block["own"]).startswith(wanted)]
    listing = "hwpx_check.py text FILE --structure"
    if not hits:
        raise EditError(f"no body paragraph starts with {name!r}; list paragraphs with: {listing}")
    if pick is None:
        if len(hits) > 1:
            where = ", ".join(f"@{index}" for index in hits[:8])
            raise EditError(f"{len(hits)} body paragraphs start with {name!r}: {where}; "
                            f"use a longer text, {name}{{{{n}}}} (n from 0), or @N")
        pick = 0
    if pick >= len(hits):
        raise EditError(f"only {len(hits)} body paragraph(s) start with {name!r}; "
                        f"{ref!r} is out of range")
    return hits[pick]


def show(blocks, index):
    return f"@{index} {blocks[index]['own'][:30]!r}"


def take_range(blocks, args):
    start = find_para(blocks, args.start)
    if args.end is None:
        end = start + 1
    else:
        end = find_para(blocks, args.end) + (1 if args.inclusive else 0)
        if end <= start:
            raise EditError(f"END ({args.end!r}) must come after START ({args.start!r})")
    chosen = blocks[start:end]
    for offset, block in enumerate(chosen):
        if any(True for _ in block["para"].iter(HP + "secPr")):
            raise EditError(f"paragraph @{start + offset} is the first paragraph of a section "
                            "and carries its page settings; it cannot be deleted or moved "
                            "(change its text with replace instead)")
    begins = {mark.get("id") for block in chosen
              for mark in block["para"].iter(HP + "fieldBegin")}
    ends = {mark.get("beginIDRef") for block in chosen
            for mark in block["para"].iter(HP + "fieldEnd")}
    if begins != ends:
        raise EditError("the range cuts through a field (누름틀, hyperlink, ...) that starts "
                        "or ends outside it; widen or narrow the range")
    return start, end


def break_notes(blocks, start, end, what):
    return [f"paragraph {show(blocks, index)} carries a forced "
            f"{'page' if blocks[index]['page'] else 'column'} break; {what}"
            for index in range(start, end)
            if blocks[index]["page"] or blocks[index]["column"]]


def finish(src, out, roots, blocks, expected, summary, notes=(), touched=None):
    """Save a paragraph edit; `touched` are the blocks whose sections changed."""
    names = {block["part"] for block in (blocks if touched is None else touched)}
    for name, root in roots:
        if name in names:
            strip_layout(root)

    def diffs(tmp):
        return block_diffs(expected, load_model(tmp)[1])

    return publish(src, out, roots, names, diffs, summary, notes)


def delete_range_cmd(args, src, out):
    roots, blocks = load_model(src)
    start, end = take_range(blocks, args)
    if end - start == len(blocks):
        raise EditError("refusing to delete every paragraph of the document")
    for block in blocks[start:end]:
        block["root"].remove(block["para"])
    expected = [plain(block) for block in blocks[:start] + blocks[end:]]
    summary = (f"delete {end - start} paragraph(s) {show(blocks, start)} .. "
               f"{show(blocks, end - 1)}")
    return finish(src, out, roots, blocks, expected, summary,
                  break_notes(blocks, start, end, "the break was deleted with it"),
                  blocks[start:end])


def move_range_cmd(args, src, out):
    roots, blocks = load_model(src)
    start, end = take_range(blocks, args)
    target = find_para(blocks, args.before if args.before is not None else args.after)
    if start <= target < end:
        raise EditError("the target paragraph is inside the range being moved")
    anchor = blocks[target]
    if args.before is not None and any(True for _ in anchor["para"].iter(HP + "secPr")):
        raise EditError(f"paragraph @{target} is the first paragraph of a section; nothing "
                        "can be placed before it (use --after, or the previous paragraph)")
    moved = blocks[start:end]
    for block in moved:
        block["root"].remove(block["para"])
    position = list(anchor["root"]).index(anchor["para"]) + (0 if args.before is not None else 1)
    for offset, block in enumerate(moved):
        anchor["root"].insert(position + offset, block["para"])
    rest = blocks[:start] + blocks[end:]
    at = rest.index(anchor) + (0 if args.before is not None else 1)
    expected = [plain(block) for block in rest[:at] + moved + rest[at:]]
    side = "before" if args.before is not None else "after"
    summary = (f"move {end - start} paragraph(s) {show(blocks, start)} .. "
               f"{show(blocks, end - 1)} {side} {show(blocks, target)}")
    return finish(src, out, roots, blocks, expected, summary,
                  break_notes(blocks, start, end, "the break moved with it"),
                  moved + [anchor])


def last_char_shape(para):
    runs = para.findall(HP + "run")
    return runs[-1].get("charPrIDRef", "0") if runs else "0"


def insert_after_cmd(args, src, out):
    roots, blocks = load_model(src)
    index = find_para(blocks, args.anchor)
    model = blocks[find_para(blocks, args.like)] if args.like else blocks[index]
    lines = args.text.replace("\r\n", "\n").split("\n")
    anchor = blocks[index]
    position = list(anchor["root"]).index(anchor["para"]) + 1
    for offset, line in enumerate(lines):
        para = ET.Element(HP + "p", dict(model["para"].attrib))
        if para.get("id") is not None:
            para.set("id", "0")
        para.set("pageBreak", "0")
        para.set("columnBreak", "0")
        run = ET.SubElement(para, HP + "run",
                            {"charPrIDRef": last_char_shape(model["para"])})
        ET.SubElement(run, HP + "t").text = line
        anchor["root"].insert(position + offset, para)
    added = [{"own": line, "nested": [], "specs": [], "page": False, "column": False}
             for line in lines]
    expected = ([plain(block) for block in blocks[:index + 1]] + added
                + [plain(block) for block in blocks[index + 1:]])
    summary = f"insert {len(lines)} paragraph(s) after {show(blocks, index)}"
    return finish(src, out, roots, blocks, expected, summary, touched=[anchor])


def join_cmd(args, src, out):
    roots, blocks = load_model(src)
    index = find_para(blocks, args.paragraph)
    block, para = blocks[index], blocks[index]["para"]
    notes = []
    if args.line_breaks:
        count = 0
        for run in para.findall(HP + "run"):
            for t in run.findall(HP + "t"):
                for child in list(t):
                    if child.tag != HP + "lineBreak":
                        continue
                    at = list(t).index(child)
                    tail = args.sep + (child.tail or "")
                    if at == 0:
                        t.text = (t.text or "") + tail
                    else:
                        t[at - 1].tail = (t[at - 1].tail or "") + tail
                    t.remove(child)
                    count += 1
        if count == 0:
            raise EditError(f"paragraph {show(blocks, index)} has no forced line break; "
                            "to merge it with the next paragraph, drop --line-breaks")
        expected = [plain(item) for item in blocks]
        expected[index] = plain(block, own=block["own"].replace("\n", args.sep))
        summary = f"remove {count} forced line break(s) in {show(blocks, index)}"
    else:
        if index + 1 >= len(blocks) or blocks[index + 1]["root"] is not block["root"]:
            raise EditError(f"paragraph {show(blocks, index)} has no following paragraph in "
                            "its section to join with")
        nxt = blocks[index + 1]
        if nxt["page"] or nxt["column"]:
            notes.append(f"paragraph {show(blocks, index + 1)} carried a forced break; "
                         "joining removed it")
        if args.sep:
            run = ET.SubElement(para, HP + "run", {"charPrIDRef": last_char_shape(para)})
            ET.SubElement(run, HP + "t").text = args.sep
        for child in list(nxt["para"]):
            if child.tag != HP + "linesegarray":
                para.append(child)
        nxt["root"].remove(nxt["para"])
        merged = plain(block, own=block["own"] + args.sep + nxt["own"],
                       nested=block["nested"] + nxt["nested"],
                       specs=block["specs"] + nxt["specs"])
        expected = ([plain(item) for item in blocks[:index]] + [merged]
                    + [plain(item) for item in blocks[index + 2:]])
        summary = f"join {show(blocks, index + 1)} into {show(blocks, index)}"
    return finish(src, out, roots, blocks, expected, summary, notes, [block])


def page_break_cmd(args, src, out):
    roots, blocks = load_model(src)
    index = find_para(blocks, args.paragraph)
    block = blocks[index]
    if block["page"] == args.on:
        print(f"OK page-break {show(blocks, index)}: already "
              f"{'set' if args.on else 'clear'}; no output written")
        return 0
    if args.on and any(True for _ in block["para"].iter(HP + "secPr")):
        raise EditError(f"paragraph @{index} is the first paragraph of a section, which "
                        "already starts a new page")
    block["para"].set("pageBreak", "1" if args.on else "0")
    expected = [plain(item) for item in blocks]
    expected[index] = plain(block, page=args.on)
    summary = (f"{'set' if args.on else 'clear'} the forced page break before "
               f"{show(blocks, index)}")
    return finish(src, out, roots, blocks, expected, summary, touched=[block])


def width_cmd(args, src, out):
    roots = load_sections(src)
    before_specs = chk.table_specs(src)
    target = args.hu if args.hu is not None else round(args.mm * 7200 / 25.4)
    name, root, tbl = find_table(roots, args.table)
    current = scale_width(tbl, target)
    if current is None:
        print(f"OK width table {args.table}: already within {WIDTH_TOL} HU "
              f"of {target} HU; no output written")
        return 0

    def width_ok(after_specs):
        got = after_specs[args.table]["width"]
        if abs(got - target) > WIDTH_TOL:
            return [f"saved width {got} HU not within {WIDTH_TOL} of {target}"]
        return []

    summary = f"width table {args.table}: {current} -> {target} HU"
    return save_verified(src, out, roots, {name}, before_specs, summary, width_ok)


COMMANDS = {
    "replace": replace_cmd,
    "width": width_cmd,
    "delete-range": delete_range_cmd,
    "move-range": move_range_cmd,
    "insert-after": insert_after_cmd,
    "join": join_cmd,
    "page-break": page_break_cmd,
    "fill": lambda args, src, out: fill(src, out, args.pairs, args.below, args.cell)[0],
}


def run(args):
    src = os.path.abspath(args.file)
    if args.in_place and args.out:
        raise EditError("give --out or --in-place, not both")
    out = src if args.in_place else os.path.abspath(args.out or default_out(src))
    if src == out and not args.in_place:
        raise EditError("output must differ from the source (originals are never modified); "
                        "to overwrite a working copy on purpose, use --in-place")
    if not os.path.isfile(src):
        raise EditError(f"source not found: {src}")
    return COMMANDS[args.cmd](args, src, out)


def default_out(src):
    stem, ext = os.path.splitext(src)
    return stem + "_edited" + ext


def add_replace_selectors(parser):
    """Options that narrow `replace` to one cell or one occurrence."""
    parser.add_argument("--cell", metavar="TABLE:ROW:COL",
                        help="replace every occurrence in this table cell")
    parser.add_argument("--anchor", metavar="CELLTEXT",
                        help="name the cell by its whole text instead of --cell")
    parser.add_argument("--move", action="append", default=[], choices=DIRECTIONS,
                        help="step from the --anchor cell to a neighbour (repeatable)")
    parser.add_argument("--nth", type=int, metavar="N",
                        help="replace only the N-th occurrence in the document (from 0)")
    parser.add_argument("--after", metavar="TEXT",
                        help="replace the first occurrence that follows TEXT")


def add_commands(sub, common=(), only=None):
    """Add the edit commands to a subparsers object (hwp_com.py reuses them)."""
    def command(name, text):
        if only is not None and name not in only:
            return argparse.ArgumentParser()  # built and dropped
        cmd = sub.add_parser(name, help=text, parents=list(common))
        cmd.add_argument("file")
        return cmd

    def output(cmd):
        cmd.add_argument("--out")
        cmd.add_argument("--in-place", action="store_true",
                         help="overwrite FILE itself (working copies only)")

    def paragraph_range(cmd):
        cmd.add_argument("start", metavar="START")
        cmd.add_argument("end", metavar="END", nargs="?")
        cmd.add_argument("--inclusive", action="store_true", help="include END in the range")

    rep = command("replace", "replace text in one table cell or at one occurrence")
    rep.add_argument("old")
    rep.add_argument("new")
    add_replace_selectors(rep)
    output(rep)
    wid = command("width", "scale a table to a target width")
    wid.add_argument("--table", type=int, required=True)
    unit = wid.add_mutually_exclusive_group(required=True)
    unit.add_argument("--mm", type=float)
    unit.add_argument("--hu", type=int)
    output(wid)
    fil = command("fill", "fill empty table cells by label or address")
    fil.add_argument("pairs", nargs="*", metavar="LABEL=VALUE",
                     help="fill the cell to the right of the label cell")
    fil.add_argument("--below", action="append", default=[], metavar="LABEL=VALUE",
                     help="fill the cell below the label cell (repeatable)")
    fil.add_argument("--cell", action="append", default=[], metavar="TABLE:ROW:COL=VALUE",
                     help="fill a cell by address (repeatable)")
    output(fil)
    dele = command("delete-range", "delete body paragraphs START up to (not including) END")
    paragraph_range(dele)
    output(dele)
    mov = command("move-range", "move body paragraphs before or after another paragraph")
    paragraph_range(mov)
    place = mov.add_mutually_exclusive_group(required=True)
    place.add_argument("--before", metavar="TARGET")
    place.add_argument("--after", metavar="TARGET")
    output(mov)
    ins = command("insert-after", "add a paragraph after ANCHOR")
    ins.add_argument("anchor", metavar="ANCHOR")
    ins.add_argument("text", metavar="TEXT")
    ins.add_argument("--like", metavar="PARAGRAPH",
                     help="copy the paragraph and character shape from this paragraph")
    output(ins)
    joi = command("join", "merge the next paragraph into PARAGRAPH")
    joi.add_argument("paragraph", metavar="PARAGRAPH")
    joi.add_argument("--sep", default="", metavar="TEXT",
                     help="text to put at the joint (for example a space)")
    joi.add_argument("--line-breaks", action="store_true",
                     help="remove the forced line breaks inside PARAGRAPH instead")
    output(joi)
    brk = command("page-break", "set or clear the forced page break before PARAGRAPH")
    brk.add_argument("paragraph", metavar="PARAGRAPH")
    state = brk.add_mutually_exclusive_group(required=True)
    state.add_argument("--on", action="store_true")
    state.add_argument("--off", dest="on", action="store_false")
    output(brk)


def build_parser():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_commands(parser.add_subparsers(dest="cmd", required=True))
    return parser


def parse(parser, argv):
    args, extra = parser.parse_known_args(argv)
    if extra and args.cmd == "fill" and not any(item.startswith("-") for item in extra):
        args.pairs += extra  # older argparse: LABEL=VALUE given after an option
    elif extra:
        parser.error("unrecognized arguments: " + " ".join(extra))
    return args


def main(argv=None):
    args = parse(build_parser(), argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    try:
        return run(args)
    except EditError as exc:
        print("ERROR:", exc)
        return 2
    except (zipfile.BadZipFile, ET.ParseError, KeyError, ValueError) as exc:
        print("ERROR:", exc)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
