"""One-shot HWPX edits with built-in verification — stdlib only, no Hangul.

Run from any working directory:
    python hwpx_edit.py replace FILE.hwpx --cell TABLE:ROW:COL OLD NEW [--out OUT.hwpx]
    python hwpx_edit.py width   FILE.hwpx --table TABLE (--mm MM | --hu HU) [--out OUT.hwpx]

`replace` matches text across run boundaries (a word split by formatting) and
replaces every occurrence in the cell's own paragraphs; it stops with exit 2 if
an occurrence spans a tab, line break, field marker, or object.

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


def run(args):
    src = os.path.abspath(args.file)
    out = os.path.abspath(args.out or default_out(src))
    if src == out:
        raise EditError("output must differ from the source (originals are never modified)")
    if not os.path.isfile(src):
        raise EditError(f"source not found: {src}")
    roots = load_sections(src)
    before_specs = chk.table_specs(src)
    before_body = nontable_text(roots)
    edited = {}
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
        edited[name] = serialize(root)
        expected_specs = copy.deepcopy(before_specs)
        for cell in expected_specs[tindex]["cells"]:
            if (cell["row"], cell["col"]) == (row, col):
                cell["text"] = chk.block_text(tc, tables=False)
        summary = (f"replace table {tindex} cell ({row},{col}): "
                   f"{args.old!r} -> {args.new!r} ({count} occurrence(s))")
    else:
        target = args.hu if args.hu is not None else round(args.mm * 7200 / 25.4)
        name, root, tbl = find_table(roots, args.table)
        current = scale_width(tbl, target)
        if current is None:
            print(f"OK width table {args.table}: already within {WIDTH_TOL} HU "
                  f"of {target} HU; no output written")
            return 0
        edited[name] = serialize(root)
        expected_specs = before_specs
        summary = f"width table {args.table}: {current} -> {target} HU"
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
        if args.cmd == "width":
            got = after_specs[args.table]["width"]
            if abs(got - target) > WIDTH_TOL:
                diffs.append(f"saved width {got} HU not within {WIDTH_TOL} of {target}")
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
    args = parser.parse_args(argv)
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
