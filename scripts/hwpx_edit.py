"""One-shot HWPX edits with built-in verification — stdlib only, no Hangul.

Run from any working directory:
    python hwpx_edit.py replace FILE.hwpx --cell TABLE:ROW:COL OLD NEW [--out OUT.hwpx]
    python hwpx_edit.py width   FILE.hwpx --table TABLE (--mm MM | --hu HU) [--out OUT.hwpx]
    python hwpx_edit.py fill    FILE.hwpx LABEL=VALUE [...] [--below LABEL=VALUE]
                                [--cell TABLE:ROW:COL=VALUE] [--out OUT.hwpx]

`replace` matches text across run boundaries (a word split by formatting) and
replaces every occurrence in the cell's own paragraphs; it stops with exit 2 if
an occurrence spans a tab, line break, field marker, or object.

`fill` writes into empty table cells (forms without click-here fields).
`LABEL=VALUE` fills the cell to the right of the cell whose whole text is LABEL
(spaces ignored, merged cells handled); `--below` fills the cell underneath;
`--cell` addresses a cell directly. `LABEL{{n}}` picks the n-th matching label
(from 0) when several cells carry the same text. A target that already holds
text, an object, or a field stops the command with exit 2.

Never modifies the source. The edit is written to a temp file, reopened, and
verified (requested change applied, everything else preserved, manifest OK)
before it replaces the output path. On any failed check the previous output
file is kept. Exit codes: 0 verified, 1 verification failed, 2 usage/target error.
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
    return "".join(chk.run_text(t) for run in para.findall(HP + "run")
                   for t in run.findall(HP + "t"))


def text_segments(para):
    """Group a paragraph's text slots into runs of contiguous text.

    A slot is (element, "text" | "tail"). Text stays contiguous across run and
    hp:t boundaries (a word split by formatting); any element in between — tab,
    line break, field marker, object — ends the segment.
    """
    segments, current = [], []
    for node in para:
        if node.tag != HP + "run":
            segments.append(current)
            current = []
            continue
        for child in node:
            if child.tag != HP + "t":
                segments.append(current)
                current = []
                continue
            current.append((child, "text"))
            for inner in child:
                segments.append(current)
                current = [(inner, "tail")]
    segments.append(current)
    return [segment for segment in segments if segment]


def replace_in_segment(slots, old, new):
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

    count = cursor = 0
    while True:
        hit = joined.find(old, cursor)
        if hit < 0:
            break
        keep(cursor, hit)
        owner = next(index for index, (low, high) in enumerate(bounds)
                     if low <= hit < high)
        pieces[owner].append(new)
        cursor = hit + len(old)
        count += 1
    keep(cursor, len(joined))
    for (elem, attr), before, parts in zip(slots, texts, pieces):
        if "".join(parts) != before:
            setattr(elem, attr, "".join(parts))
    return count


def replace_in_cell(tc, old, new):
    """Replace every occurrence in the cell's own paragraphs (nested tables excluded)."""
    count = 0
    for para in chk.top_paragraphs(tc):
        before = own_text(para)
        if old not in before:
            continue
        count += sum(replace_in_segment(segment, old, new)
                     for segment in text_segments(para))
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


def default_out(src):
    stem, ext = os.path.splitext(src)
    return stem + "_edited" + ext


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
    edited = {name: serialize(root) for name, root in roots if name in names}
    tmp_fd, tmp = tempfile.mkstemp(prefix=".hwpx_edit_", suffix=".hwpx",
                                   dir=os.path.dirname(out))
    os.close(tmp_fd)
    try:
        write_package(src, tmp, edited)
        problems = chk.check_manifest(tmp)
        after_specs = chk.table_specs(tmp)
        diffs = chk.compare_tables(expected_specs, after_specs)
        if nontable_text(load_sections(tmp)) != before_body:
            diffs.append("body text outside tables changed")
        if check:
            diffs.extend(check(after_specs))
        if problems or diffs:
            for problem in problems:
                print("PROBLEM:", problem)
            for diff in diffs:
                print("DIFF:", diff)
            print(f"FAIL verification; {out} left untouched")
            return 1
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    print(f"OK {summary}; verified; saved {out}")
    return 0


def run(args):
    src = os.path.abspath(args.file)
    out = os.path.abspath(args.out or default_out(src))
    if src == out:
        raise EditError("output must differ from the source (originals are never modified)")
    if not os.path.isfile(src):
        raise EditError(f"source not found: {src}")
    if args.cmd == "fill":
        return fill(src, out, args.pairs, args.below, args.cell)[0]
    roots = load_sections(src)
    before_specs = chk.table_specs(src)
    if args.cmd == "replace":
        tindex, row, col = (int(part) for part in args.cell.split(":"))
        name, root, tbl = find_table(roots, tindex)
        tc = find_cell(tbl, row, col)
        if not args.old:
            raise EditError("OLD text must not be empty")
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
        return save_verified(src, out, roots, {name}, expected_specs, summary)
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


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    rep = sub.add_parser("replace", help="replace text inside one table cell")
    rep.add_argument("file")
    rep.add_argument("--cell", required=True, metavar="TABLE:ROW:COL")
    rep.add_argument("old")
    rep.add_argument("new")
    rep.add_argument("--out")
    wid = sub.add_parser("width", help="scale a table to a target width")
    wid.add_argument("file")
    wid.add_argument("--table", type=int, required=True)
    unit = wid.add_mutually_exclusive_group(required=True)
    unit.add_argument("--mm", type=float)
    unit.add_argument("--hu", type=int)
    wid.add_argument("--out")
    fil = sub.add_parser("fill", help="fill empty table cells by label or address")
    fil.add_argument("file")
    fil.add_argument("pairs", nargs="*", metavar="LABEL=VALUE",
                     help="fill the cell to the right of the label cell")
    fil.add_argument("--below", action="append", default=[], metavar="LABEL=VALUE",
                     help="fill the cell below the label cell (repeatable)")
    fil.add_argument("--cell", action="append", default=[], metavar="TABLE:ROW:COL=VALUE",
                     help="fill a cell by address (repeatable)")
    fil.add_argument("--out")
    args, extra = parser.parse_known_args(argv)
    if extra and args.cmd == "fill" and not any(item.startswith("-") for item in extra):
        args.pairs += extra  # older argparse: LABEL=VALUE given after an option
    elif extra:
        parser.error("unrecognized arguments: " + " ".join(extra))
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
