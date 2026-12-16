"""Shared HWPX helpers — stdlib only (zipfile + xml.etree.ElementTree), no Hangul.

Imported by `hwpx_edit.py` (and the scripts built on it). Nothing here prints or
touches the console; every function either returns a value or raises.

Contents
    NS, HH/HC/HP/HS      namespace URIs and `{uri}` tag prefixes
    register_namespaces  make ElementTree write the hh/hc/hp/hs prefixes
    read_part            parse one package entry into an Element
    serialize            Element -> UTF-8 XML bytes (declaration included)
    strip_layout         drop cached line layout (hp:linesegarray)
    write_package        copy a package, replacing/adding entries, ZipInfo kept
    HeaderRegistry       clone/dedupe charPr, paraPr, borderFill in header.xml
    iter_tables, table_cells, column_widths, nested_tables   table walker
    read_version         the text of the VERSION file (for --version)

Units: HWPUNIT (HU), 7200 per inch, so 1 mm = 283.46 HU.
"""
import copy
import os
import xml.etree.ElementTree as ET
import zipfile
from collections import namedtuple

NS = {
    "hh": "http://www.hancom.co.kr/hwpml/2011/head",
    "hc": "http://www.hancom.co.kr/hwpml/2011/core",
    "hp": "http://www.hancom.co.kr/hwpml/2011/paragraph",
    "hs": "http://www.hancom.co.kr/hwpml/2011/section",
}
HH = "{%s}" % NS["hh"]
HC = "{%s}" % NS["hc"]
HP = "{%s}" % NS["hp"]
HS = "{%s}" % NS["hs"]

MIMETYPE = "mimetype"


def read_version(script_file):
    """Content of `VERSION` one folder above the script, or 'unknown'."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(script_file))),
                        "VERSION")
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip() or "unknown"
    except OSError:
        return "unknown"


# --------------------------------------------------------------------------
# Parts and packages
# --------------------------------------------------------------------------

def register_namespaces():
    """Register hh/hc/hp/hs so serialised XML keeps the Hangul prefixes."""
    for prefix, uri in NS.items():
        ET.register_namespace(prefix, uri)


def read_part(path, name):
    """Parse the package entry `name` of the ZIP at `path`; returns its root."""
    with zipfile.ZipFile(path) as zf:
        return ET.fromstring(zf.read(name))


def serialize(root):
    """UTF-8 XML bytes with an XML declaration and the registered prefixes."""
    register_namespaces()
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True)


def strip_layout(node):
    """Remove hp:linesegarray from every hp:p under `node` (Hangul rebuilds it)."""
    for para in node.iter(HP + "p"):
        for seg in para.findall(HP + "linesegarray"):
            para.remove(seg)


def write_package(src, dst, edited, added=None):
    """Write a copy of package `src` to `dst`.

    Every entry of `src` is copied in its original order with its original
    ZipInfo (compression type, timestamp, attributes); bytes of names in
    `edited` are replaced. Names in `edited` or `added` that `src` lacks are
    appended after the originals (`added` entries are deflated, stamped now).
    `mimetype` is written first and stored uncompressed, as the OCF format
    requires. `dst` may not be `src`.
    """
    added = dict(added or {})
    if os.path.abspath(str(src)) == os.path.abspath(str(dst)):
        raise ValueError("write_package: dst must differ from src")
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w") as zout:
        items = zin.infolist()
        items = ([i for i in items if i.filename == MIMETYPE]
                 + [i for i in items if i.filename != MIMETYPE])
        present = set()
        for item in items:
            present.add(item.filename)
            data = edited.get(item.filename)
            if data is None:
                data = zin.read(item.filename)
            info = copy.copy(item)
            if item.filename == MIMETYPE:
                info.compress_type = zipfile.ZIP_STORED
            zout.writestr(info, data)
        extra = [(n, d) for n, d in edited.items() if n not in present]
        extra += [(n, d) for n, d in added.items() if n not in present]
        for name, data in extra:
            if name in present:
                continue
            present.add(name)
            info = zipfile.ZipInfo(name, date_time=_now())
            info.compress_type = zipfile.ZIP_DEFLATED
            zout.writestr(info, data)


def _now():
    import time
    return time.localtime()[:6]


# --------------------------------------------------------------------------
# header.xml: style definitions
# --------------------------------------------------------------------------

# kind -> (container tag, item count attribute lives on the container)
_KINDS = {
    "charPr": "charProperties",
    "paraPr": "paraProperties",
    "borderFill": "borderFills",
}
_COUNTED = (("charProperties", "charPr"), ("paraProperties", "paraPr"),
            ("borderFills", "borderFill"), ("styles", "style"))
# charPr children whose presence/attributes describe the visual "look"
_LOOK_TAGS = ("bold", "italic", "underline", "strikeout", "supscript", "subscript")


def _canon(node, skip_id=False):
    """Hashable canonical form of an element (attribute order irrelevant)."""
    attrs = tuple(sorted((k, v) for k, v in node.attrib.items()
                         if not (skip_id and k == "id")))
    return (node.tag, attrs, (node.text or "").strip(),
            tuple(_canon(child) for child in node), (node.tail or "").strip())


class HeaderRegistry:
    """Add-or-reuse access to charPr / paraPr / borderFill definitions.

    `reg = HeaderRegistry(header_root)`; edit `reg.root` afterwards and write it
    back with `serialize`. New definitions are appended with id = max + 1 and
    the container's `itemCnt` is updated. Two definitions that differ only by
    `id` are the same definition, so asking twice returns the same id.
    """

    def __init__(self, header_root):
        self.root = header_root
        self._index = {}   # kind -> {canonical key: id}

    # -- lookup helpers ----------------------------------------------------
    def _container(self, kind):
        if kind not in _KINDS:
            raise ValueError(f"unknown kind {kind!r}; use one of {', '.join(_KINDS)}")
        found = self.root.find(".//" + HH + _KINDS[kind])
        if found is None:
            raise KeyError(f"header has no {_KINDS[kind]} element")
        return found

    def _items(self, kind):
        return self._container(kind).findall(HH + kind)

    def get(self, kind, item_id):
        """The definition element with this id."""
        for item in self._items(kind):
            if item.get("id") == str(item_id):
                return item
        raise KeyError(f"{kind} id={item_id} not found in header")

    def _keys(self, kind):
        keys = self._index.get(kind)
        if keys is None:
            keys = {}
            for item in self._items(kind):
                keys.setdefault(_canon(item, skip_id=True), item.get("id"))
            self._index[kind] = keys
        return keys

    def _add_or_find(self, kind, node):
        key = _canon(node, skip_id=True)
        keys = self._keys(kind)
        if key in keys:
            return keys[key]
        container = self._container(kind)
        ids = [int(i.get("id")) for i in container.findall(HH + kind)
               if (i.get("id") or "").isdigit()]
        new_id = str(max(ids) + 1 if ids else 0)
        node.set("id", new_id)
        container.append(node)
        container.set("itemCnt", str(len(container.findall(HH + kind))))
        keys[key] = new_id
        return new_id

    # -- public ------------------------------------------------------------
    def clone(self, kind, src_id, attrs):
        """Id of `src_id`'s definition with `attrs` applied (created if new).

        `attrs` maps attribute name -> new value (None removes the attribute).
        With nothing to change the source id comes back unchanged.
        """
        src = self.get(kind, src_id)
        node = copy.deepcopy(src)
        for name, value in (attrs or {}).items():
            if value is None:
                node.attrib.pop(name, None)
            else:
                node.set(name, str(value))
        if _canon(node, skip_id=True) == _canon(src, skip_id=True):
            return str(src_id)
        return self._add_or_find(kind, node)

    def derive_char(self, target_id, keep_from_id):
        """charPr like `target_id` but with the look of `keep_from_id`.

        Taken from `keep_from_id`: the `textColor` attribute and the child
        elements bold, italic, underline, strikeout, supscript, subscript
        (present or absent, with their attributes). Everything else (size,
        font, spacing, ...) stays as in `target_id`. Deduplicated.
        """
        target = self.get("charPr", target_id)
        keep = self.get("charPr", keep_from_id)
        node = copy.deepcopy(target)
        if keep.get("textColor") is not None:
            node.set("textColor", keep.get("textColor"))
        else:
            node.attrib.pop("textColor", None)
        kept = {c.tag: c for c in keep if c.tag.replace(HH, "") in _LOOK_TAGS}
        children, missing = [], dict(kept)
        for child in node:
            if child.tag.replace(HH, "") in _LOOK_TAGS:
                if child.tag in kept and child.tag in missing:
                    children.append(copy.deepcopy(kept[child.tag]))
                    del missing[child.tag]
            else:
                children.append(child)
        keep_order = [c.tag for c in keep]
        for tag, source in missing.items():
            # place after the nearest preceding sibling (in `keep`) already present
            pos = 0
            for earlier in keep_order[:keep_order.index(tag)]:
                for index, child in enumerate(children):
                    if child.tag == earlier:
                        pos = index + 1
            children.insert(pos, copy.deepcopy(source))
        for child in list(node):
            node.remove(child)
        node.extend(children)
        if _canon(node, skip_id=True) == _canon(target, skip_id=True):
            return str(target_id)
        return self._add_or_find("charPr", node)

    def item_count_problems(self):
        """`itemCnt` attributes that disagree with the number of children."""
        problems = []
        for container, child in _COUNTED:
            for node in self.root.iter(HH + container):
                actual = len(node.findall(HH + child))
                if node.get("itemCnt") != str(actual):
                    problems.append(f"{container} itemCnt={node.get('itemCnt')} "
                                    f"but {actual} {child} element(s)")
        return problems

    def sync_item_counts(self):
        """Set every itemCnt to the real child count; returns the number fixed."""
        fixed = 0
        for container, child in _COUNTED:
            for node in self.root.iter(HH + container):
                actual = str(len(node.findall(HH + child)))
                if node.get("itemCnt") != actual:
                    node.set("itemCnt", actual)
                    fixed += 1
        return fixed


# --------------------------------------------------------------------------
# Tables
# --------------------------------------------------------------------------

Cell = namedtuple("Cell", "tc row col row_span col_span width height")


def iter_tables(roots):
    """[(part, root, tbl)] for every table, nested ones included.

    `roots` is a list of (part name, section root). Order and numbering are
    those of `hwpx_check.table_specs`: document order, a table before the
    tables nested in it.
    """
    return [(part, root, tbl) for part, root in roots for tbl in root.iter(HP + "tbl")]


def _int(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def table_cells(tbl):
    """The table's own cells (not those of nested tables) in file order."""
    cells = []
    for tr in tbl.findall(HP + "tr"):
        for tc in tr.findall(HP + "tc"):
            addr, span, size = (tc.find(HP + "cellAddr"), tc.find(HP + "cellSpan"),
                                tc.find(HP + "cellSz"))
            if addr is None:
                continue
            cells.append(Cell(
                tc, _int(addr.get("rowAddr"), 0), _int(addr.get("colAddr"), 0),
                _int(span.get("rowSpan"), 1) if span is not None else 1,
                _int(span.get("colSpan"), 1) if span is not None else 1,
                _int(size.get("width"), 0) if size is not None else 0,
                _int(size.get("height"), 0) if size is not None else 0))
    return cells


def column_widths(tbl):
    """Width of each column in HU (length colCnt); None where not derivable.

    Columns of colSpan=1 cells are read directly. A merged cell whose span has
    exactly one unknown column then gives it as `width - sum(known)`; repeated
    until nothing more can be solved.
    """
    count = _int(tbl.get("colCnt"), 0)
    widths = [None] * count
    cells = table_cells(tbl)
    for cell in cells:
        if cell.col_span == 1 and 0 <= cell.col < count and widths[cell.col] is None:
            widths[cell.col] = cell.width
    changed = True
    while changed:
        changed = False
        for cell in cells:
            span = range(cell.col, min(cell.col + cell.col_span, count))
            unknown = [c for c in span if widths[c] is None]
            if len(unknown) == 1:
                rest = cell.width - sum(widths[c] for c in span if widths[c] is not None)
                if rest >= 0:
                    widths[unknown[0]] = rest
                    changed = True
    return widths


def nested_tables(tc):
    """Tables directly inside the cell's paragraphs (not tables inside those)."""
    found = []

    def walk(node):
        for child in node:
            if child.tag == HP + "tbl":
                found.append(child)
            else:
                walk(child)

    walk(tc)
    return found
