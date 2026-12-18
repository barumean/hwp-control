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
    python hwpx_edit.py insert-before FILE.hwpx ANCHOR TEXT [--like PARAGRAPH]
    python hwpx_edit.py replace-batch FILE.hwpx --pairs PAIRS.tsv
    python hwpx_edit.py set-cell     FILE.hwpx T:R:C NEW --expect OLD [--loose] [--collapse]
    python hwpx_edit.py delete-row   FILE.hwpx --table T --row R [--count N]
    python hwpx_edit.py col-width    FILE.hwpx --table T --col C (--hu N | --mm X)
                                     --take-from C2 [--force]
    python hwpx_edit.py cell-margin  FILE.hwpx --table T [--left N] [--right N]
                                     [--top N] [--bottom N] [--mm] [--cells]
    python hwpx_edit.py renumber     FILE.hwpx --restart PARAGRAPH [...]
                                     [--type TABLE,PICTURE|all] [--sync-only]
    python hwpx_edit.py numbering    FILE.hwpx (--object N ... | --in-cells)
                                     --type NONE|TABLE|PICTURE|EQUATION [--force]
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
`insert-before` mirrors `insert-after` (not before a section's first
paragraph); the anchor keeps its forced break.

`replace-batch` reads UTF-8 lines `OLD<TAB>NEW[<TAB>COUNT[<TAB>SCOPE]]`
(blank lines ignored). COUNT is the exact number of occurrences expected
(empty or `*` = at least one); SCOPE is `all` (default), `cell T:R:C` (that
cell's own paragraphs) or `@N` (body paragraph N with everything nested in it).
Pairs apply top to bottom, each counted on the text left by the earlier ones,
with the matching rules of `replace`. Any mismatch prints one `ERROR: line n:`
per bad line, writes nothing, exit 2; success prints one `PAIR n:` line each.
`set-cell` rewrites a plain-text cell's whole text when it equals `--expect`
(`--loose`: whitespace ignored; `--collapse`: drop extra paragraphs); `\\n` in
NEW is a forced line break. `delete-row` removes table rows, shrinking merged
cells that reach into them (a merged cell starting in them must go entirely).
`col-width` sets one column and takes the difference from `--take-from`, so the
table width stays. `cell-margin` sets the table's inner margin (`hp:inMargin`),
or with `--cells` every cell's own margin (`hasMargin=1`), and NOTEs when it has
no visible effect, leaves a column narrow, or makes rows taller.

`renumber` restarts caption numbering (`hp:newNum num=1`) at body paragraphs
for the given types and sets every caption's stored number to the number its
object really gets (`--sync-only`: only that). `numbering` changes objects'
numberingType (`--object N` as `hwpx_check.py numbered` lists them, or
`--in-cells`: numbered objects in table cells without a caption, which eat
caption numbers) and resyncs; NONE on a captioned object needs `--force`.

Never modifies the source unless --in-place is given (use that only on a
working copy). The edit is written to a temp file, reopened, and verified
(requested change applied, everything else preserved, manifest OK, object
inventory changed only as the edit implies: `OBJECTS same` or `OBJECTS <tag>
<+-n>, ... (expected)`) before it replaces the output path. On any failed check the previous output file is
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
import hwpx_lib as lib
from hwpx_lib import serialize, strip_layout, write_package  # noqa: F401  (re-exported)

HP = chk.HP
WIDTH_TOL = 30
NAMESPACES = lib.NS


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


def split_pair(item):
    name, sep, value = item.partition("=")
    if not sep or not name:
        raise EditError(f"expected NAME=VALUE, got {item!r}")
    return name, value.replace("\r\n", "\n")


def squash(text):
    return "".join(text.split())


def table_cells(tbl):
    """The table's own cells as (tc, row, col, rowSpan, colSpan)."""
    return [(c.tc, c.row, c.col, c.row_span, c.col_span) for c in lib.table_cells(tbl)]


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
    blocking = blocking_children(paras)
    if blocking:
        raise EditError(f"{where} holds an object or a field ({', '.join(blocking)}), "
                        "not plain empty space; fill a field by its name with "
                        "hwp_com.py fill, or edit the cell in Hangul (set-cell refuses "
                        "such cells too; for a plain-text cell use: set-cell "
                        "TABLE:ROW:COL NEW --expect OLD)")
    existing = chk.block_text(tc, tables=False)
    if existing.strip():
        raise EditError(f"{where} already contains {existing!r}; to change existing text "
                        "use: replace --cell TABLE:ROW:COL OLD NEW, or set-cell "
                        "TABLE:ROW:COL NEW --expect OLD")
    run = paras[0].find(HP + "run") if paras else None
    if run is None:
        raise EditError(f"{where} has no text run to fill")
    fill_run(run, value)
    for seg in paras[0].findall(HP + "linesegarray"):
        paras[0].remove(seg)


def blocking_children(paras):
    """`hp:<name>` of every element that makes a paragraph more than plain text runs."""
    names = []

    def note(node):
        name = "hp:" + node.tag.rsplit("}", 1)[-1]
        if name not in names:
            names.append(name)

    for para in paras:
        for node in para:
            if node.tag == HP + "linesegarray":
                continue
            if node.tag != HP + "run":
                note(node)
                continue
            for child in node:
                if child.tag == HP + "t":
                    continue
                if child.tag == HP + "ctrl" and len(child):
                    for inner in child:
                        note(inner)
                else:
                    note(child)
    return names


def fill_run(run, value):
    """Make `run` hold exactly `value` (\\n -> hp:lineBreak) in one hp:t."""
    texts = run.findall(HP + "t")
    at = list(run).index(texts[0]) if texts else len(run)
    for t in texts:
        run.remove(t)
    t = ET.Element(HP + "t")
    run.insert(at, t)
    lines = value.split("\n")
    t.text = lines[0]
    for line in lines[1:]:
        ET.SubElement(t, HP + "lineBreak").tail = line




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


OBJECT_TAGS = chk.INVENTORY_TAGS


def object_delta(nodes, sign=-1):
    """{tag: sign * count} of the inventory objects in nodes (each node included)."""
    return {tag: sign * count for tag, count in chk.count_objects(nodes).items() if count}


def publish(src, out, roots, names, diffs, summary, notes=(), delta=None):
    """Shared tail: temp package -> manifest check -> diffs(tmp) -> object
    inventory -> replace out.

    `delta` is the object-inventory change the edit is expected to make
    ({tag: +-n}; None or {} = no change). The temp package's inventory must
    equal inventory(src) + delta exactly; on success `OBJECTS same` or
    `OBJECTS <tag> <+-n>, ... (expected)` is printed.
    """
    delta = {key: value for key, value in (delta or {}).items() if value}
    edited = {name: serialize(root) for name, root in roots if name in names}
    tmp_fd, tmp = tempfile.mkstemp(prefix=".hwpx_edit_", suffix=".hwpx",
                                   dir=os.path.dirname(out))
    os.close(tmp_fd)
    try:
        write_package(src, tmp, edited)
        problems = chk.check_manifest(tmp)
        found = diffs(tmp)
        _, inventory = chk.inventory_check(chk.object_inventory(src),
                                           chk.object_inventory(tmp), delta, strict=True)
        problems += inventory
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
    print(chk.objects_summary(delta))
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


def finish(src, out, roots, blocks, expected, summary, notes=(), touched=None, delta=None):
    """Save a paragraph edit; `touched` are the blocks whose sections changed."""
    names = {block["part"] for block in (blocks if touched is None else touched)}
    for name, root in roots:
        if name in names:
            strip_layout(root)

    def diffs(tmp):
        return block_diffs(expected, load_model(tmp)[1])

    return publish(src, out, roots, names, diffs, summary, notes, delta)


def delete_range_cmd(args, src, out):
    roots, blocks = load_model(src)
    start, end = take_range(blocks, args)
    if end - start == len(blocks):
        raise EditError("refusing to delete every paragraph of the document")
    delta = object_delta([block["para"] for block in blocks[start:end]])
    for block in blocks[start:end]:
        block["root"].remove(block["para"])
    expected = [plain(block) for block in blocks[:start] + blocks[end:]]
    summary = (f"delete {end - start} paragraph(s) {show(blocks, start)} .. "
               f"{show(blocks, end - 1)}")
    return finish(src, out, roots, blocks, expected, summary,
                  break_notes(blocks, start, end, "the break was deleted with it"),
                  blocks[start:end], delta)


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
    return insert_paragraphs(args, src, out, before=False)


def insert_before_cmd(args, src, out):
    return insert_paragraphs(args, src, out, before=True)


def insert_paragraphs(args, src, out, before):
    roots, blocks = load_model(src)
    index = find_para(blocks, args.anchor)
    anchor = blocks[index]
    if before and any(True for _ in anchor["para"].iter(HP + "secPr")):
        raise EditError(f"paragraph @{index} is the first paragraph of a section and carries "
                        "its page settings; nothing can be inserted before it (use "
                        "insert-after on it, or insert-before the next paragraph)")
    model = blocks[find_para(blocks, args.like)] if args.like else blocks[index]
    lines = args.text.replace("\r\n", "\n").split("\n")
    position = list(anchor["root"]).index(anchor["para"]) + (0 if before else 1)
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
    cut = index if before else index + 1
    expected = ([plain(block) for block in blocks[:cut]] + added
                + [plain(block) for block in blocks[cut:]])
    notes = []
    if before and (anchor["page"] or anchor["column"]):
        notes.append(f"paragraph {show(blocks, index)} keeps its forced "
                     f"{'page' if anchor['page'] else 'column'} break; the new paragraph(s) "
                     "stay before the break (end of the previous page)")
    summary = (f"insert {len(lines)} paragraph(s) {'before' if before else 'after'} "
               f"{show(blocks, index)}")
    return finish(src, out, roots, blocks, expected, summary, notes, touched=[anchor], delta={})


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


HU_PER_MM = 7200 / 25.4
MIN_COLUMN = 283          # 1 mm
NARROW_TEXT = 3969        # 14 mm


def mm(hu):
    return f"{hu / HU_PER_MM:.1f}"


def part_of(roots):
    """{id(paragraph): part name} for every hp:p of the document."""
    return {id(para): name for name, root in roots for para in root.iter(HP + "p")}


def own_texts(roots):
    """Own text of every hp:p in document order (one item per paragraph element)."""
    return [own_text(para) for _, root in roots for para in root.iter(HP + "p")]


def parse_cell_address(text, what="TABLE:ROW:COL"):
    try:
        tindex, row, col = (int(part) for part in text.strip().split(":"))
    except ValueError:
        raise EditError(f"expected {what}, got {text!r}")
    return tindex, row, col


def table_publish(src, out, roots, name, expected_specs, summary, check=None, notes=(),
                  delta=None):
    """Save a table edit: tables as expected_specs, other text unchanged, check(tmp_roots)."""
    before_body = nontable_text(load_sections(src))

    def diffs(tmp):
        tmp_roots = load_sections(tmp)
        found = chk.compare_tables(expected_specs, chk.table_specs(tmp))
        if nontable_text(tmp_roots) != before_body:
            found.append("body text outside tables changed")
        if check:
            found.extend(check(tmp_roots))
        return found

    return publish(src, out, roots, {name}, diffs, summary, notes, delta)


def strip_table_layout(tbl):
    for para in tbl.iter(HP + "p"):
        for seg in para.findall(HP + "linesegarray"):
            para.remove(seg)


# --- replace-batch -------------------------------------------------------------

def read_pairs(path):
    """Parse the TSV: [(line, old, new, count|None, scope text)] and problems."""
    try:
        with open(path, "rb") as fh:
            data = fh.read().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise EditError(f"cannot read --pairs file {path!r}: {exc}")
    pairs, problems = [], []
    for number, line in enumerate(data.split("\n"), 1):
        line = line.rstrip("\r")
        if not line.strip():
            continue
        cols = line.split("\t")
        if len(cols) < 2 or len(cols) > 4:
            problems.append(f"line {number}: expected OLD<TAB>NEW[<TAB>COUNT[<TAB>SCOPE]], "
                            f"got {len(cols)} column(s)")
            continue
        old, new = cols[0], cols[1]
        count = cols[2].strip() if len(cols) > 2 else ""
        scope = cols[3].strip() if len(cols) > 3 else ""
        if not old:
            problems.append(f"line {number}: OLD must not be empty")
            continue
        if count in ("", "*"):
            count = None
        elif count.isdigit():
            count = int(count)
        else:
            problems.append(f"line {number}: COUNT must be an integer, '*' or empty, "
                            f"got {count!r}")
            continue
        pairs.append((number, old, new, count, scope or "all"))
    if not pairs and not problems:
        problems.append("the --pairs file holds no pairs")
    return pairs, problems


def scope_paragraphs(roots, scope, tables, body):
    """The hp:p elements a SCOPE covers (None = all), or raise EditError."""
    if scope == "all":
        return None
    if scope.startswith("cell "):
        tindex, row, col = parse_cell_address(scope[5:], "cell T:R:C")
        if not 0 <= tindex < len(tables):
            raise EditError(f"table {tindex} not found (document has {len(tables)} table(s))")
        return {id(para) for para in chk.top_paragraphs(find_cell(tables[tindex][2], row, col))}
    if scope.startswith("@") and scope[1:].isdigit():
        index = int(scope[1:])
        if index >= len(body):
            raise EditError(f"paragraph {scope} not found (document has {len(body)} body "
                            "paragraph(s))")
        return {id(para) for para in body[index][2].iter(HP + "p")}
    raise EditError(f"SCOPE must be 'all', 'cell T:R:C' or '@N', got {scope!r}")


def count_in_scope(roots, old, wanted):
    """(replaceable hits, all hits incl. those spanning tabs/objects, paragraphs hit)."""
    hits, total, paras = 0, 0, []
    for _, root in roots:
        for para in root.iter(HP + "p"):
            if wanted is not None and id(para) not in wanted:
                continue
            text = own_text(para)
            if old not in text:
                continue
            total += len(chk.find_all(text, old))
            here = sum(len(chk.find_all("".join(getattr(e, a) or "" for e, a in slots), old))
                       for slots, guide in chk.text_segments(para) if not guide)
            if here:
                hits += here
                paras.append(para)
    return hits, total, paras


def replace_batch_cmd(args, src, out):
    """Apply OLD->NEW pairs in order, each guarded by an expected count in a scope.

    Returns the exit code. Expected object-inventory delta: none.
    """
    pairs, problems = read_pairs(args.pairs)
    roots = load_sections(src)
    before_specs = chk.table_specs(src)
    before_texts = own_texts(roots)
    tables = lib.iter_tables(roots)
    body = chk.body_paragraphs(roots)
    parts = part_of(roots)
    touched, done = {}, []
    for number, old, new, count, scope in pairs:
        try:
            wanted = scope_paragraphs(roots, scope, tables, body)
        except EditError as exc:
            problems.append(f"line {number}: {exc}")
            continue
        hits, total, paras = count_in_scope(roots, old, wanted)
        where = "the document" if scope == "all" else scope
        if total > hits:
            problems.append(f"line {number}: {total - hits} occurrence(s) of {old!r} in "
                            f"{where} span a tab, line break, field marker, or object")
        if (count is None and hits == 0) or (count is not None and hits != count):
            problems.append(f"line {number}: expected {'1+' if count is None else count} x "
                            f"{old!r} in {where}, found {hits}")
        for para in paras:
            for slots, guide in chk.text_segments(para):
                if not guide:
                    replace_in_segment(slots, old, new)
            for seg in para.findall(HP + "linesegarray"):
                para.remove(seg)
            touched[id(para)] = para
        done.append((number, hits, old, new, scope))
    if problems:
        line_of = lambda text: int(text[5:].split(":", 1)[0]) if text.startswith("line ") else 0
        for problem in sorted(problems, key=line_of):
            print("ERROR:", problem)
        print(f"ERROR: {len(problems)} problem(s) in {args.pairs}; nothing written")
        return 2
    planned = own_texts(roots)
    targeted = {index for index, para in enumerate(
        para for _, root in roots for para in root.iter(HP + "p")) if id(para) in touched}
    if len(planned) != len(before_texts) or any(
            a != b and index not in targeted
            for index, (a, b) in enumerate(zip(before_texts, planned))):
        raise EditError("internal: paragraphs outside the targets changed while planning")
    names = {parts[id(para)] for para in touched.values()}

    def diffs(tmp):
        found = []
        after = own_texts(load_sections(tmp))
        if len(after) != len(planned):
            found.append(f"paragraph count {len(planned)} -> {len(after)}")
        else:
            bad = [index for index, (a, b) in enumerate(zip(planned, after)) if a != b]
            found.extend(f"paragraph {index}: expected {planned[index]!r}, got {after[index]!r}"
                         for index in bad[:8])
        found.extend(chk.compare_tables(before_specs, chk.table_specs(tmp), text=False))
        return found

    for number, hits, old, new, scope in done:
        print(f"PAIR {number}: {hits} x {old!r} -> {new!r} [{scope}]")
    total = sum(item[1] for item in done)
    summary = (f"replace-batch {len(done)} pair(s), {total} occurrence(s) in "
               f"{len(touched)} paragraph(s)")
    return publish(src, out, roots, names, diffs, summary, delta={})


# --- set-cell --------------------------------------------------------------------

def cell_objects(paras):
    """`hp:<name>` of objects/fields in the paragraphs (caption numbers allowed)."""
    names = []
    for para in paras:
        for elem in para.iter():
            local = elem.tag.rsplit("}", 1)[-1]
            if elem.tag == HP + "ctrl":
                for inner in elem:
                    inner_local = inner.tag.rsplit("}", 1)[-1]
                    if inner_local not in ("autoNum", "fieldEnd") and \
                            "hp:" + inner_local not in names:
                        names.append("hp:" + inner_local)
            elif local in SET_CELL_BLOCKERS and "hp:" + local not in names:
                names.append("hp:" + local)
    return names


SET_CELL_BLOCKERS = {"tbl", "pic", "fieldBegin", "equation", "ole", "container", "rect",
                     "ellipse", "line", "arc", "polygon", "curve", "connectLine", "textart",
                     "video", "chart", "footNote", "endNote", "drawText"}


def set_cell_cmd(args, src, out):
    """Overwrite one cell's whole text, guarded by --expect. Expected inventory delta: none."""
    tindex, row, col = parse_cell_address(args.address)
    expect = args.expect.replace("\r\n", "\n")
    value = args.new.replace("\r\n", "\n")
    roots = load_sections(src)
    before_specs = chk.table_specs(src)
    name, _, tbl = find_table(roots, tindex)
    tc = find_cell(tbl, row, col)
    where = f"cell {tindex}:{row}:{col}"
    paras = list(chk.top_paragraphs(tc))
    blocking = cell_objects(paras)
    if blocking:
        raise EditError(f"{where} holds {', '.join(blocking)} (an object or a field); set-cell "
                        "only rewrites plain-text cells. Use replace --cell for text next to "
                        "the object, or edit the cell in Hangul")
    current = chk.block_text(tc, tables=False)
    same = (squash(current) == squash(expect)) if args.loose else (current == expect)
    if not same:
        raise EditError(f"--expect does not match: {where} holds {current!r}, not "
                        f"{expect!r}{' (whitespace ignored)' if args.loose else ''}; "
                        "nothing written")
    if not paras:
        raise EditError(f"{where} has no paragraph")
    if len(paras) > 1 and not args.collapse:
        raise EditError(f"{where} has {len(paras)} paragraphs; pass --collapse to keep the "
                        "first paragraph (with the new text) and drop the others")
    first = paras[0]
    for para in paras[1:]:
        for parent in tc.iter():
            if para in list(parent):
                parent.remove(para)
                break
    runs = first.findall(HP + "run")
    keep = next((run for run in runs
                 if any(chk.run_text(t) for t in run.findall(HP + "t"))), runs[0] if runs else None)
    if keep is None:
        keep = ET.Element(HP + "run", {"charPrIDRef": "0"})
        first.insert(0, keep)
    for run in runs:
        if run is keep:
            continue
        for t in run.findall(HP + "t"):
            run.remove(t)
        if len(run) == 0:
            first.remove(run)
    fill_run(keep, value)
    for seg in first.findall(HP + "linesegarray"):
        first.remove(seg)
    text = chk.block_text(tc, tables=False)
    if text != value:
        raise EditError(f"{where}: wrote {value!r} but the cell reads {text!r}")
    expected_specs = copy.deepcopy(before_specs)
    for cell in expected_specs[tindex]["cells"]:
        if (cell["row"], cell["col"]) == (row, col):
            cell["text"] = value
    dropped = f", {len(paras) - 1} paragraph(s) dropped" if len(paras) > 1 else ""
    summary = f"set-cell {where}: {current!r} -> {value!r}{dropped}"
    return table_publish(src, out, roots, name, expected_specs, summary, delta={})


# --- delete-row --------------------------------------------------------------------

def row_heights(tbl):
    """Height of each row (length rowCnt) from rowSpan-1 cells, then merged cells."""
    count = int(tbl.get("rowCnt") or 0)
    heights = [None] * count
    cells = lib.table_cells(tbl)
    for cell in cells:
        if cell.row_span == 1 and 0 <= cell.row < count and heights[cell.row] is None:
            heights[cell.row] = cell.height
    changed = True
    while changed:
        changed = False
        for cell in cells:
            span = range(cell.row, min(cell.row + cell.row_span, count))
            unknown = [r for r in span if heights[r] is None]
            if len(unknown) == 1:
                rest = cell.height - sum(heights[r] for r in span if heights[r] is not None)
                if rest >= 0:
                    heights[unknown[0]] = rest
                    changed = True
    return heights


def delete_row_cmd(args, src, out):
    """Remove rows R..R+N-1 of a table.

    Expected inventory delta: the removed hp:tc and every object inside them.
    """
    first, count = args.row, args.count
    if count < 1 or first < 0:
        raise EditError("--row must be >= 0 and --count >= 1")
    roots = load_sections(src)
    before_specs = chk.table_specs(src)
    name, _, tbl = find_table(roots, args.table)
    row_cnt = int(tbl.get("rowCnt") or 0)
    last = first + count
    if last > row_cnt:
        raise EditError(f"table {args.table} has {row_cnt} row(s); rows {first}..{last - 1} "
                        "do not exist")
    if count == row_cnt:
        raise EditError("refusing to delete every row of the table (delete the table's "
                        "paragraph with delete-range instead)")
    heights = row_heights(tbl)
    unknown = [r for r in range(first, last) if heights[r] is None]
    if unknown:
        raise EditError(f"cannot determine the height of row(s) {unknown} of table "
                        f"{args.table} (no single-row cell)")
    removed_height = sum(heights[first:last])
    cells = lib.table_cells(tbl)
    for cell in cells:
        end = cell.row + cell.row_span
        if first <= cell.row < last and end > last:
            raise EditError(f"cell ({cell.row},{cell.col}) starts in the deleted rows but its "
                            f"rowSpan {cell.row_span} reaches row {end - 1}; delete those rows "
                            "too (--count) or split the merged cell in Hangul first")
    all_tables = [t for _, _, t in lib.iter_tables(roots)]
    gone = [cell.tc for cell in cells if first <= cell.row < last]
    nested_ids = {id(t) for tc in gone for t in tc.iter(HP + "tbl")}
    nested_index = [i for i, t in enumerate(all_tables) if id(t) in nested_ids]
    delta = object_delta(gone)

    trs = tbl.findall(HP + "tr")
    by_position = len(trs) == row_cnt and all(
        cell.row == position for position, tr in enumerate(trs)
        for cell in lib.table_cells(tbl) if cell.tc in list(tr))
    for cell in cells:
        size, addr, span = (cell.tc.find(HP + "cellSz"), cell.tc.find(HP + "cellAddr"),
                            cell.tc.find(HP + "cellSpan"))
        if first <= cell.row < last:
            continue
        if cell.row >= last:
            addr.set("rowAddr", str(cell.row - count))
        elif cell.row + cell.row_span > first:
            overlap = range(first, min(cell.row + cell.row_span, last))
            span.set("rowSpan", str(cell.row_span - len(overlap)))
            if size is not None:
                size.set("height", str(cell.height - sum(heights[r] for r in overlap)))
    if by_position:
        for tr in trs[first:last]:
            tbl.remove(tr)
    else:
        for tr in trs:
            for tc in gone:
                if tc in list(tr):
                    tr.remove(tc)
            if len(tr) == 0:
                tbl.remove(tr)
    for zone_list in tbl.findall(HP + "cellzoneList"):
        for zone in list(zone_list):
            start = int(zone.get("startRowAddr", "0"))
            end = int(zone.get("endRowAddr", "0"))
            start = start if start < first else (first if start < last else start - count)
            end = end if end < first else (first - 1 if end < last else end - count)
            if start > end:
                zone_list.remove(zone)
            else:
                zone.set("startRowAddr", str(start))
                zone.set("endRowAddr", str(end))
    tbl.set("rowCnt", str(row_cnt - count))
    size = tbl.find(HP + "sz")
    before_height = None
    if size is not None and (size.get("height") or "").isdigit():
        before_height = int(size.get("height"))
        size.set("height", str(before_height - removed_height))
    strip_table_layout(tbl)

    expected_specs = [spec for i, spec in enumerate(copy.deepcopy(before_specs))
                      if i not in nested_index]
    spec = expected_specs[args.table]
    spec["rowCnt"] = row_cnt - count
    kept = []
    for cell in spec["cells"]:
        if first <= cell["row"] < last:
            continue
        if cell["row"] >= last:
            cell["row"] -= count
        elif cell["row"] + cell["rowSpan"] > first:
            cell["rowSpan"] -= min(cell["row"] + cell["rowSpan"], last) - first
        kept.append(cell)
    spec["cells"] = kept

    def check(tmp_roots):
        found = []
        _, _, after = find_table(tmp_roots, args.table)
        if before_height is not None:
            want = before_height - removed_height
            got = after.find(HP + "sz").get("height")
            if got != str(want):
                found.append(f"table {args.table} height {got}, expected {want}")
        heights_after = row_heights(after)
        if heights_after != heights[:first] + heights[last:]:
            found.append(f"row heights {heights_after}, expected "
                         f"{heights[:first] + heights[last:]}")
        return found

    rows = f"row {first}" if count == 1 else f"rows {first}..{last - 1}"
    summary = (f"delete-row table {args.table} {rows}: {len(gone)} cell(s) removed, "
               f"height -{removed_height} HU")
    return table_publish(src, out, roots, name, expected_specs, summary, check, delta=delta)


# --- col-width ----------------------------------------------------------------------

def col_width_cmd(args, src, out):
    """Widen/narrow column C, taking the difference from column C2.

    Expected inventory delta: none.
    """
    roots = load_sections(src)
    before_specs = chk.table_specs(src)
    name, _, tbl = find_table(roots, args.table)
    widths = lib.column_widths(tbl)
    if any(width is None for width in widths):
        missing = [c for c, width in enumerate(widths) if width is None]
        raise EditError(f"cannot resolve the width of column(s) {missing} of table "
                        f"{args.table} from its cells; use width to scale the whole table")
    count = len(widths)
    col, donor = args.col, args.take_from
    for value, what in ((col, "--col"), (donor, "--take-from")):
        if not 0 <= value < count:
            raise EditError(f"{what} {value}: table {args.table} has columns 0..{count - 1}")
    if col == donor:
        raise EditError("--col and --take-from must be different columns")
    target = args.hu if args.hu is not None else round(args.mm * HU_PER_MM)
    if target < MIN_COLUMN:
        raise EditError(f"column width {target} HU is below {MIN_COLUMN} HU (1 mm)")
    new = list(widths)
    new[col] = target
    new[donor] = widths[donor] - (target - widths[col])
    if new[donor] < MIN_COLUMN:
        raise EditError(f"column {donor} would become {new[donor]} HU, below {MIN_COLUMN} HU "
                        f"(1 mm); it is {widths[donor]} HU ({mm(widths[donor])} mm) now")
    cells = lib.table_cells(tbl)
    if not args.force:
        holders = [cell for cell in cells
                   if cell.col <= donor < cell.col + cell.col_span and lib.nested_tables(cell.tc)]
        if holders and new[donor] < widths[donor]:
            where = ", ".join(f"({cell.row},{cell.col})" for cell in holders)
            raise EditError(f"column {donor} holds a nested table in cell(s) {where}; narrowing "
                            "it may squeeze or overflow that table. Pass --force to do it "
                            "anyway (then check the nested table width)")
    for cell in cells:
        span = range(cell.col, cell.col + cell.col_span)
        if col in span or donor in span:
            cell.tc.find(HP + "cellSz").set("width", str(sum(new[c] for c in span)))
    strip_table_layout(tbl)

    def check(tmp_roots):
        _, _, after = find_table(tmp_roots, args.table)
        found = []
        got = lib.column_widths(after)
        if got != new:
            found.append(f"column widths {got}, expected {new}")
        bad = [f"({c.row},{c.col})" for c in lib.table_cells(after)
               if c.width != sum(new[x] for x in range(c.col, c.col + c.col_span))]
        if bad:
            found.append(f"cell widths do not add up in {', '.join(bad[:6])}")
        return found

    summary = (f"col-width table {args.table}: column {col} {widths[col]} -> {target} HU, "
               f"column {donor} {widths[donor]} -> {new[donor]} HU; table width "
               f"{sum(new)} HU kept")
    return table_publish(src, out, roots, name, before_specs, summary, check, delta={})


# --- cell-margin ----------------------------------------------------------------------

SIDES = ("left", "right", "top", "bottom")


def effective_margin(tbl, tc):
    """(left, right, top, bottom) Hangul applies to a cell's text."""
    source = tc.find(HP + "cellMargin") if tc.get("hasMargin") == "1" else None
    if source is None:
        source = tbl.find(HP + "inMargin")
    return tuple(int(source.get(side, "0")) if source is not None else 0 for side in SIDES)


def cell_margin_cmd(args, src, out):
    """Set a table's inMargin (or every own cell's cellMargin with --cells).

    Expected inventory delta: none.
    """
    given = {side: getattr(args, side) for side in SIDES if getattr(args, side) is not None}
    if not given:
        raise EditError("give at least one of --left, --right, --top, --bottom")
    values = {}
    for side, value in given.items():
        hu = round(value * HU_PER_MM) if args.mm else value
        if hu < 0 or (not args.mm and value != int(value)):
            raise EditError(f"--{side} {value}: give a whole number of HU >= 0 (or use --mm)")
        values[side] = int(hu)
    roots = load_sections(src)
    before_specs = chk.table_specs(src)
    name, _, tbl = find_table(roots, args.table)
    cells = lib.table_cells(tbl)
    before = {id(cell.tc): effective_margin(tbl, cell.tc) for cell in cells}
    notes = []
    if args.cells:
        for cell in cells:
            margin = cell.tc.find(HP + "cellMargin")
            if margin is None:
                margin = ET.SubElement(cell.tc, HP + "cellMargin")
            if cell.tc.get("hasMargin") != "1":
                # the cell now uses its own margins: keep the sides not given as they look
                for side, current in zip(SIDES, before[id(cell.tc)]):
                    margin.set(side, str(current))
            for side, hu in values.items():
                margin.set(side, str(hu))
            cell.tc.set("hasMargin", "1")
    else:
        margin = tbl.find(HP + "inMargin")
        if margin is None:
            margin = ET.Element(HP + "inMargin", {side: "0" for side in SIDES})
            first_row = tbl.find(HP + "tr")
            tbl.insert(list(tbl).index(first_row) if first_row is not None else len(tbl),
                       margin)
        for side, hu in values.items():
            margin.set(side, str(hu))
        if cells and all(cell.tc.get("hasMargin") == "1" for cell in cells):
            notes.append(f"every cell of table {args.table} has hasMargin=1 (its own "
                         "cellMargin), so the table inMargin has no visible effect; use --cells")
    after = {id(cell.tc): effective_margin(tbl, cell.tc) for cell in cells}
    grew_lr = any(sum(after[key][:2]) > sum(before[key][:2]) for key in after)
    grew_tb = any(sum(after[key][2:]) > sum(before[key][2:]) for key in after)
    if grew_lr:
        widths = lib.column_widths(tbl)
        for column, width in enumerate(widths):
            if width is None:
                continue
            text = min((width - sum(after[id(cell.tc)][:2]) for cell in cells
                        if cell.col == column and cell.col_span == 1), default=None)
            if text is not None and text < NARROW_TEXT:
                notes.append(f"column {column} text width {text} HU ({mm(text)} mm) is narrow; "
                             "numbers may wrap (widen it with col-width)")
    if grew_tb:
        notes.append("row heights grow; the page count may change; check with layout-diff")
    strip_table_layout(tbl)
    expected = {id(cell.tc): (cell.row, cell.col) for cell in cells}
    want_cells = {expected[key]: value for key, value in after.items()}

    def check(tmp_roots):
        _, _, after_tbl = find_table(tmp_roots, args.table)
        got = {(cell.row, cell.col): effective_margin(after_tbl, cell.tc)
               for cell in lib.table_cells(after_tbl)}
        if got != want_cells:
            bad = [key for key in want_cells if got.get(key) != want_cells[key]]
            return [f"effective cell margins differ in {bad[:6]}"]
        return []

    where = "every cell's cellMargin" if args.cells else "inMargin"
    summary = (f"cell-margin table {args.table} {where}: "
               + ", ".join(f"{side}={hu}" for side, hu in values.items()) + " HU")
    return table_publish(src, out, roots, name, before_specs, summary, check, notes, delta={})


# --- renumber / numbering ---------------------------------------------------------

NUMBER_TYPES = chk.NUMBER_TYPES


def parse_types(text):
    """--type of renumber: 'TABLE,PICTURE' | 'all' -> ['TABLE', 'PICTURE', ...]."""
    if text.strip().lower() == "all":
        return list(NUMBER_TYPES)
    types = []
    for item in text.split(","):
        item = item.strip().upper()
        if item not in NUMBER_TYPES:
            raise EditError(f"--type {text!r}: use a comma list of {', '.join(NUMBER_TYPES)}, "
                            "or all")
        if item not in types:
            types.append(item)
    if not types:
        raise EditError("--type must name at least one of " + ", ".join(NUMBER_TYPES))
    return types


def resync_captions(roots, header):
    """Set every caption autoNum `num` to its effective number.

    Returns (changes, captions): changes = [(caption, old num, new num)].
    """
    _, captions = chk.numbering_model(roots, header)
    changes = []
    for cap in captions:
        if cap["effective"] is not None and cap["num"] != cap["effective"]:
            cap["autonum"].set("num", str(cap["effective"]))
            changes.append((cap, cap["num"], cap["effective"]))
            for seg in cap["para"].findall(HP + "linesegarray"):
                cap["para"].remove(seg)
    return changes, captions


def numbering_state(roots):
    """What renumber/numbering verify: numberingType of every object and the
    stored num of every caption autoNum, in document order."""
    types = [elem.get("numberingType") for _, root in roots for elem in root.iter()
             if elem.get("numberingType") is not None]
    nums = [(elem.get("numType"), elem.get("num")) for _, root in roots
            for elem in root.iter(HP + "autoNum")]
    news = [(elem.get("numType"), elem.get("num")) for _, root in roots
            for elem in root.iter(HP + "newNum")]
    return types, nums, news


def numbering_publish(src, out, roots, blocks, header, summary, notes=(), delta=None):
    """Save a numbering edit: text unchanged, numbering state as planned, no
    caption number out of step with its object."""
    names = {name for name, _ in roots}
    expected_blocks = [plain(block) for block in blocks]
    planned = numbering_state(roots)

    def diffs(tmp):
        tmp_roots, tmp_blocks = load_model(tmp)
        found = block_diffs(expected_blocks, tmp_blocks)
        state = numbering_state(tmp_roots)
        for what, want, got in zip(("numberingType", "caption autoNum", "newNum"),
                                   planned, state):
            if want != got:
                found.append(f"{what} values {got} differ from the plan {want}")
        _, captions = chk.numbering_model(tmp_roots, chk.header_root_of(tmp))
        found.extend(f"caption [{cap['label']}] {cap['type']} num={cap['num']} but the "
                     f"object is number {cap['effective']}"
                     for cap in captions
                     if cap["effective"] is not None and cap["num"] != cap["effective"])
        return found

    return publish(src, out, roots, names, diffs, summary, notes, delta)


def unnumbered_captions(captions):
    return [f"caption [{cap['label']}] {cap['type']} belongs to an object that is not "
            f"numbered as {cap['type']}; its number cannot be resynced (check with "
            "hwpx_check.py captions / numbered)"
            for cap in captions if cap["effective"] is None]


def restart_position(para):
    """(run, index) where a newNum ctrl goes: first child of the first run, after
    the section/column definitions of a section's first paragraph."""
    run = para.find(HP + "run")
    if run is None:
        run = ET.Element(HP + "run", {"charPrIDRef": last_char_shape(para)})
        para.insert(0, run)
    index = 0
    for child in run:
        if child.tag == HP + "secPr" or (child.tag == HP + "ctrl"
                                         and child.find(HP + "colPr") is not None):
            index += 1
            continue
        break
    return run, index


def renumber_cmd(args, src, out):
    """Restart caption numbering at body paragraphs (hp:newNum) and resync every
    caption number. Expected inventory delta: the added newNum."""
    types = parse_types(args.type)
    if not args.restart and not args.sync_only:
        raise EditError("give --restart PARAGRAPH (repeatable), or --sync-only")
    if args.restart and args.sync_only:
        raise EditError("--sync-only resyncs only; it takes no --restart")
    roots, blocks = load_model(src)
    header = chk.header_root_of(src)
    added, lines = 0, []
    for ref in args.restart:
        index = find_para(blocks, ref)
        para = blocks[index]["para"]
        have = {elem.get("numType") for elem in para.iter(HP + "newNum")
                if elem.get("num") == "1"}
        run, at = restart_position(para)
        for kind in types:
            if kind in have:
                lines.append(f"RESTART {show(blocks, index)} {kind}: already restarts at 1")
                continue
            ctrl = ET.Element(HP + "ctrl")
            ET.SubElement(ctrl, HP + "newNum", {"num": "1", "numType": kind})
            run.insert(at, ctrl)
            at += 1
            added += 1
            have.add(kind)
            lines.append(f"RESTART {show(blocks, index)} {kind}: numbering restarts at 1")
        for seg in para.findall(HP + "linesegarray"):
            para.remove(seg)
    changes, captions = resync_captions(roots, header)
    for cap, old, new in changes:
        lines.append(f"RESYNC caption [{cap['label']}] {cap['type']} {old} -> {new}")
    if not added and not changes:
        for line in lines:
            print(line)
        print("OK renumber: every caption number already matches; no output written")
        return 0
    for line in lines:
        print(line)
    summary = f"renumber: {added} restart(s) added, {len(changes)} caption number(s) resynced"
    return numbering_publish(src, out, roots, blocks, header, summary,
                             unnumbered_captions(captions), {"newNum": added})


def numbering_cmd(args, src, out):
    """Set numberingType of numbered objects; resync caption numbers afterwards.
    Expected inventory delta: none."""
    if bool(args.object) == bool(args.in_cells):
        raise EditError("give --object N (repeatable) or --in-cells")
    roots, blocks = load_model(src)
    header = chk.header_root_of(src)
    objects, _ = chk.numbering_model(roots, header)
    listing = "hwpx_check.py numbered FILE"
    if args.in_cells:
        targets = [obj for obj in objects if obj["in_cell"] and not obj["caption"]]
        if not targets:
            print("OK numbering: no numbered object without a caption inside a table cell; "
                  "no output written")
            return 0
    else:
        targets = []
        for number in args.object:
            if not 0 <= number < len(objects):
                raise EditError(f"--object {number}: the document has {len(objects)} numbered "
                                f"object(s), 0..{len(objects) - 1}; list them with {listing}")
            if objects[number] not in targets:
                targets.append(objects[number])
    kind = args.type
    lines = []
    for obj in targets:
        elem = obj["element"]
        cap = elem.find(HP + "caption")
        autonums = list(cap.iter(HP + "autoNum")) if cap is not None else []
        if kind == "NONE" and autonums and not args.force:
            raise EditError(f"object {obj['index']} [{obj['label']}] {obj['tag']} has a "
                            "caption with a number; NONE would leave that caption without "
                            "a number source. Pass --force to do it anyway")
        old = elem.get("numberingType")
        elem.set("numberingType", kind)
        if kind != "NONE":
            for autonum in autonums:
                autonum.set("numType", kind)
        lines.append(f"NUMBERING object {obj['index']} [{obj['label']}] {obj['tag']} "
                     f"{old} -> {kind}")
    changes, captions = resync_captions(roots, header)
    for cap, old, new in changes:
        lines.append(f"RESYNC caption [{cap['label']}] {cap['type']} {old} -> {new}")
    for line in lines:
        print(line)
    if not changes and all(obj["numberingType"] == kind for obj in targets):
        print(f"OK numbering: already {kind}; no output written")
        return 0
    summary = (f"numbering: {len(targets)} object(s) set to {kind}, {len(changes)} caption "
               "number(s) resynced")
    return numbering_publish(src, out, roots, blocks, header, summary,
                             unnumbered_captions(captions), {})


def check_args(args):
    """Argument checks that need neither the file nor Hangul (hwp_com.py runs
    them before it launches Hangul). Raises EditError."""
    cmd = args.cmd
    if cmd == "renumber":
        parse_types(args.type)
        if not args.restart and not args.sync_only:
            raise EditError("give --restart PARAGRAPH (repeatable), or --sync-only")
        if args.restart and args.sync_only:
            raise EditError("--sync-only resyncs only; it takes no --restart")
    elif cmd == "numbering":
        if bool(args.object) == bool(args.in_cells):
            raise EditError("give --object N (repeatable) or --in-cells")
    elif cmd == "set-cell":
        parse_cell_address(args.address)
    elif cmd == "delete-row":
        if args.count < 1 or args.row < 0:
            raise EditError("--row must be >= 0 and --count >= 1")
    elif cmd == "cell-margin":
        if all(getattr(args, side) is None for side in SIDES):
            raise EditError("give at least one of --left, --right, --top, --bottom")
    elif cmd == "replace-batch":
        _, problems = read_pairs(args.pairs)
        if problems:
            raise EditError(f"{args.pairs}: " + "; ".join(problems))


COMMANDS = {
    "replace": replace_cmd,
    "width": width_cmd,
    "delete-range": delete_range_cmd,
    "move-range": move_range_cmd,
    "insert-after": insert_after_cmd,
    "join": join_cmd,
    "page-break": page_break_cmd,
    "fill": lambda args, src, out: fill(src, out, args.pairs, args.below, args.cell)[0],
    "insert-before": insert_before_cmd,
    "replace-batch": replace_batch_cmd,
    "set-cell": set_cell_cmd,
    "delete-row": delete_row_cmd,
    "col-width": col_width_cmd,
    "cell-margin": cell_margin_cmd,
    "renumber": renumber_cmd,
    "numbering": numbering_cmd,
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
    if not os.path.isdir(os.path.dirname(out)):
        raise EditError(f"output folder does not exist: {os.path.dirname(out)} "
                        "(create it first, or give another --out)")
    check_args(args)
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
    inb = command("insert-before", "add a paragraph before ANCHOR")
    inb.add_argument("anchor", metavar="ANCHOR")
    inb.add_argument("text", metavar="TEXT")
    inb.add_argument("--like", metavar="PARAGRAPH",
                     help="copy the paragraph and character shape from this paragraph")
    output(inb)
    bat = command("replace-batch", "replace OLD->NEW pairs from a TSV, each with an "
                  "expected count and scope")
    bat.add_argument("--pairs", required=True, metavar="TSV",
                     help="UTF-8 lines OLD<TAB>NEW[<TAB>COUNT[<TAB>SCOPE]]; COUNT = exact "
                          "number of occurrences expected (empty or * = at least one); "
                          "SCOPE = all (default) | cell T:R:C | @N")
    output(bat)
    sce = command("set-cell", "overwrite a table cell's whole text, guarded by --expect")
    sce.add_argument("address", metavar="T:R:C")
    sce.add_argument("new", metavar="NEW")
    sce.add_argument("--expect", required=True, metavar="OLD",
                     help="the cell's current text ('' for an empty cell); paragraphs "
                          "joined by a line break")
    sce.add_argument("--loose", action="store_true",
                     help="compare --expect with all whitespace removed")
    sce.add_argument("--collapse", action="store_true",
                     help="allow a multi-paragraph cell: keep the first paragraph only")
    output(sce)
    drw = command("delete-row", "delete table rows (merged cells shrink)")
    drw.add_argument("--table", type=int, required=True)
    drw.add_argument("--row", type=int, required=True, help="first row to delete (from 0)")
    drw.add_argument("--count", type=int, default=1, help="number of rows (default 1)")
    output(drw)
    cwd = command("col-width", "set one column's width, taking the difference from another")
    cwd.add_argument("--table", type=int, required=True)
    cwd.add_argument("--col", type=int, required=True)
    size = cwd.add_mutually_exclusive_group(required=True)
    size.add_argument("--hu", type=int)
    size.add_argument("--mm", type=float)
    cwd.add_argument("--take-from", type=int, required=True, metavar="C2",
                     help="column that gives (or takes) the difference")
    cwd.add_argument("--force", action="store_true",
                     help="allow narrowing a column that holds a nested table")
    output(cwd)
    mar = command("cell-margin", "set a table's inner margins (or every cell's with --cells)")
    mar.add_argument("--table", type=int, required=True)
    for side in SIDES:
        mar.add_argument("--" + side, type=float, metavar="N")
    mar.add_argument("--mm", action="store_true", help="read the values as mm (default HU)")
    mar.add_argument("--cells", action="store_true",
                     help="set every own cell's cellMargin and hasMargin=1 instead of inMargin")
    output(mar)
    ren = command("renumber", "restart caption numbering at paragraphs (newNum) and resync "
                  "every caption number")
    ren.add_argument("--restart", action="append", default=[], metavar="PARAGRAPH",
                     help="body paragraph (@N or leading text) where numbering restarts at 1 "
                          "(repeatable)")
    ren.add_argument("--type", default="TABLE,PICTURE", metavar="TYPES",
                     help="comma list of TABLE, PICTURE, EQUATION, or all "
                          "(default TABLE,PICTURE)")
    ren.add_argument("--sync-only", action="store_true",
                     help="only set every caption's stored number to its effective number")
    output(ren)
    num = command("numbering", "set the numbering type of numbered objects (e.g. NONE for "
                  "pictures in cells), then resync caption numbers")
    which = num.add_mutually_exclusive_group()
    which.add_argument("--object", action="append", type=int, default=[], metavar="N",
                       help="object index as hwpx_check.py numbered lists it (repeatable)")
    which.add_argument("--in-cells", action="store_true",
                       help="every numbered object inside a table cell without a caption")
    num.add_argument("--type", required=True, choices=("NONE",) + NUMBER_TYPES)
    num.add_argument("--force", action="store_true",
                     help="allow NONE on an object whose caption carries a number")
    output(num)


def build_parser():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version",
                        version="hwp-control " + lib.read_version(__file__))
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
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    args = parse(build_parser(), argv)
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
