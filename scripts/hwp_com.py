"""Control Hangul through COM with built-in verification.

Needs Windows + Hancom Hangul + `pip install pyhwpx`. Run from any directory:
    python hwp_com.py probe   [--launch]
    python hwp_com.py info    FILE [--cells] [--structure] [--breaks] [--find TEXT]
    python hwp_com.py pages   FILE
    python hwp_com.py layout-diff BEFORE AFTER
    python hwp_com.py convert FILE --out OUT.(hwp|hwpx|pdf)
    python hwp_com.py replace FILE OLD NEW
    python hwp_com.py replace FILE --pairs PAIRS.tsv [--skip-missing]
    python hwp_com.py replace FILE OLD NEW (--nth N | --after TEXT |
                              --cell TABLE:ROW:COL |
                              --anchor CELLTEXT [--move left|right|up|down ...])
    python hwp_com.py fill    FILE NAME=VALUE [...] [--below LABEL=VALUE]
                              [--cell TABLE:ROW:COL=VALUE]
    python hwp_com.py delete-range FILE START [END] [--inclusive]
    python hwp_com.py move-range   FILE START [END] [--inclusive]
                                   (--before TARGET | --after TARGET)
    python hwp_com.py insert-after FILE ANCHOR TEXT [--like PARAGRAPH]
    python hwp_com.py join         FILE PARAGRAPH [--sep TEXT] [--line-breaks]
    python hwp_com.py page-break   FILE PARAGRAPH (--on | --off)
    python hwp_com.py width        FILE --table TABLE (--mm MM | --hu HU)
    python hwp_com.py selftest [--keep]
Editing commands take --out OUT (default FILE_edited.EXT) or --in-place.

`probe` reports whether the COM route is usable (works on any OS; `--launch`
also starts Hangul once). `info` prints pages, tables, and field values;
`--cells` adds every table cell's text, `--structure` every paragraph with its
location (`[@12]`, `[@12 table 3 (2,1)]`, `[@12 caption table 3]`, `[@12
header]`, ...; forced line breaks shown as ⏎), `--breaks` the forced page
breaks, `--find TEXT` the numbered occurrences of TEXT. `pages` prints each
page's first line and character count and marks pages with few characters.
`layout-diff` compares two files: page count, changed paragraphs, forced page
breaks, and where each page starts (it exits 1 when they differ). `convert`
changes format (HWP <-> HWPX, or to PDF).

`replace FILE OLD NEW` replaces text in the whole document, header, footer and
captions included. `--pairs` runs many replacements in one Hangul session and
verifies once: a UTF-8 file with one `OLD<TAB>NEW` per line, applied top to
bottom; a pair that is not found stops the command before anything is written
unless `--skip-missing` is given. With `--nth`, `--after`, `--cell`, or
`--anchor` only one occurrence or one table cell is changed (see hwpx_edit.py
for these options and for the paragraph commands below).

`fill` fills a form. `NAME=VALUE` sets the field called NAME (click-here field
or cell field; every field with that name, `NAME{{n}}` only the n-th). When no
field has that name, NAME is taken as a label: the cell whose whole text is
NAME (spaces ignored), and VALUE goes into the empty cell to its right.
`--below` fills the cell under a label, `--cell` a cell by address.

`delete-range`, `move-range`, `insert-after`, `join`, `page-break`, and `width`
are the hwpx_edit.py commands, usable on .hwp as well. A paragraph is named
`@N` (as `info --structure` numbers it) or by the text it starts with. These
commands, position-specific `replace`, and cell `fill` all work the same way:
Hangul exports an HWPX copy, hwpx_edit.py edits that copy, Hangul reopens it
and saves it in the output format, and the saved file is read back once more
and compared with the edit.

`selftest` builds a sample document in a temp folder and runs every command
against it, printing PASS/FAIL per step.

Never modifies the source unless --in-place is given (use that only on a
working copy). Hangul runs hidden in its own instance, writes a candidate
file, and the candidate is reopened and checked (requested change applied,
table structure, other text, and forced page breaks preserved) before it
replaces the output path. Exit codes: 0 verified, 1 verification failed
(previous output kept), 2 usage/target/environment error, 3 Hangul stopped
responding. A hidden Hangul is given 180 seconds plus 30 per MB of the files
involved; `--timeout` sets another limit.

For other COM work, import the session helpers instead of rebuilding them:
    from hwp_com import hwp_session, open_document, export
    with hwp_session() as hwp:          # pyhwpx.Hwp; hwp.hwp is the raw COM object
        open_document(hwp, path)
        ...
        export(hwp, out_path, "HWP")
Do not name your own script after a standard-library module (inspect.py,
string.py, types.py, ...): it would be imported in place of that module and
pyhwpx would fail to load.
"""
import argparse
import collections
import contextlib
import copy
import importlib.util
import io
import os
import platform
import struct
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hwpx_check as chk
import hwpx_edit

FORMATS = {".hwp": "HWP", ".hwpx": "HWPX", ".pdf": "PDF"}
SECURITY_VALUE = "FilePathCheckerModule"
SECURITY_KEYS = (r"Software\HNC\HwpAutomation\Modules",
                 r"Software\HNC\HwpUserAction\Modules")
HANGUL_FREE = "hwpx_check.py, hwpx_edit.py, hwp_text.py"
DEFAULT_TIMEOUT = 180
TIMEOUT_PER_MB = 30
XML_COMMANDS = ("width", "delete-range", "move-range", "insert-after", "join", "page-break")
SPARSE_SHARE = 0.4


class ComError(Exception):
    pass


# --- session ---------------------------------------------------------------

def register_security_module(hwp):
    """Register the file-access module so Hangul does not prompt 접근 허용."""
    import winreg
    from importlib.resources import files

    dll = str(files("pyhwpx").joinpath("FilePathCheckerModule.dll"))
    if not os.path.isfile(dll):
        return False
    for key_path in SECURITY_KEYS:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_path, 0,
                                winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, SECURITY_VALUE, 0, winreg.REG_SZ, dll)
    return bool(hwp.hwp.RegisterModule("FilePathCheckDLL", SECURITY_VALUE))


def launch(visible=False):
    """Start an isolated Hangul instance and return the pyhwpx.Hwp object."""
    if sys.platform != "win32":
        raise ComError("COM automation needs Windows with Hancom Hangul; "
                       f"use the Hangul-free scripts ({HANGUL_FREE})")
    try:
        from pyhwpx import Hwp
    except ImportError as exc:
        raise ComError(f"pyhwpx is not usable ({exc}); run: pip install pyhwpx")
    hwp = last = None
    for attempt in range(3):
        if attempt:
            time.sleep(3)
        try:
            hwp = Hwp(new=True, visible=visible)
            break
        except Exception as exc:
            last = exc
    if hwp is None:
        raise ComError(f"could not start Hangul: {last}")
    hwp.hwp.SetMessageBoxMode(0x2FFF1)
    if not register_security_module(hwp):
        if not visible:
            quit_hangul(hwp)
            raise ComError("security module registration failed; rerun with --visible "
                           "and click 접근 허용 when Hangul asks")
        print("WARN: security module registration failed; "
              "click 접근 허용 when Hangul asks")
    return hwp


def quit_hangul(hwp, timeout=10):
    """Discard the open document and quit, on a dedicated COM thread."""
    try:
        import pythoncom
        import win32com.client

        stream = pythoncom.CoMarshalInterThreadInterfaceInStream(
            pythoncom.IID_IDispatch, hwp.hwp._oleobj_)

        def work():
            pythoncom.CoInitialize()
            try:
                raw = pythoncom.CoGetInterfaceAndReleaseStream(
                    stream, pythoncom.IID_IDispatch)
                app = win32com.client.Dispatch(raw)
                document = app.XHwpDocuments.Active_XHwpDocument
                if document:
                    document.Clear(option=1)
                app.Quit()
            finally:
                pythoncom.CoUninitialize()

        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        thread.join(timeout)
        if thread.is_alive():
            print(f"WARN: Hangul did not quit within {timeout}s; a popup is probably "
                  "waiting. Click 확인 or end Hwp.exe in Task Manager")
    except Exception as exc:
        print(f"WARN: could not quit Hangul cleanly ({exc}); "
              "end Hwp.exe in Task Manager if it is still running")


def start_watchdog(seconds):
    """Exit with code 3 if Hangul blocks (usually on a hidden dialog)."""
    def fire():
        print(f"TIMEOUT: Hangul did not finish within {seconds}s. Either the file needs "
              "longer (rerun with a larger --timeout, for example --timeout 1200), or a "
              "dialog is waiting (password, recovery, 접근 허용; rerun with --visible to "
              "see it). A hidden Hwp.exe may still be running: end it in Task Manager "
              "first", file=sys.__stdout__, flush=True)
        os._exit(3)

    timer = threading.Timer(seconds, fire)
    timer.daemon = True
    timer.start()
    return timer


def session_timeout(args, *paths):
    """--timeout as given; otherwise 180 s plus 30 s per MB of the files involved."""
    if args.timeout is not None:
        return args.timeout
    size = sum(os.path.getsize(path) for path in paths if os.path.isfile(path))
    return DEFAULT_TIMEOUT + TIMEOUT_PER_MB * (size // 2 ** 20)


@contextlib.contextmanager
def hwp_session(visible=False, timeout=DEFAULT_TIMEOUT):
    """Launch Hangul, yield the pyhwpx.Hwp object, always quit afterwards.

    The watchdog covers the whole session when Hangul is hidden; pass
    timeout=0 (or visible=True) to wait indefinitely. A large file needs more
    than the default: several minutes for tens of MB.
    """
    watchdog = start_watchdog(timeout) if timeout and not visible else None
    try:
        hwp = launch(visible)
        try:
            yield hwp
        finally:
            quit_hangul(hwp)
    finally:
        if watchdog:
            watchdog.cancel()


# --- documents -------------------------------------------------------------

def protection(path):
    """Why Hangul cannot open the file for editing, or None (best effort)."""
    path = Path(path)
    suffix = path.suffix.lower()
    try:
        if suffix == ".hwp" and importlib.util.find_spec("olefile"):
            import olefile

            with olefile.OleFileIO(str(path)) as ole:
                header = ole.openstream("FileHeader").read()
            flags = struct.unpack_from("<I", header, 36)[0]
            if flags & 0x02:
                return "password-protected"
            if flags & 0x04:
                return "a distribution-only (배포용) document"
        elif suffix == ".hwpx":
            with zipfile.ZipFile(path) as zf:
                if ("META-INF/manifest.xml" in zf.namelist()
                        and b"encryption-data" in zf.read("META-INF/manifest.xml")):
                    return "password-protected"
    except Exception:
        return None
    return None


def open_document(hwp, path, edit=True):
    """Open path from disk in place of the current document; force edit mode."""
    path = Path(path).resolve()
    if not path.is_file():
        raise ComError(f"file not found: {path}")
    reason = protection(path)
    if reason:
        raise ComError(f"{path.name} is {reason}; it cannot be opened for editing "
                       "and this skill does not bypass that")
    try:
        hwp.hwp.XHwpDocuments.Active_XHwpDocument.Clear(option=1)
    except Exception:
        pass
    if not hwp.open(str(path)):
        raise ComError(f"Hangul could not open {path.name} (open elsewhere, damaged, "
                       "password-protected, or distribution-only)")
    if not edit:
        return
    try:
        mode = hwp.EditMode
    except Exception:
        return
    if mode != 1:
        hwp.EditMode = 1
        if hwp.EditMode != 1:
            raise ComError(f"{path.name} is read-only or in form mode; edits would be "
                           "silently ignored")


def export(hwp, path, fmt):
    """Save the current document to path; fail unless a non-empty file appears."""
    path = Path(path).resolve()
    if path.exists():
        path.unlink()
    result = hwp.save_as(str(path), format=fmt)
    if not path.is_file() or path.stat().st_size == 0:
        raise ComError(f"Hangul did not write {path.name} (save_as returned {result!r})")


def page_count(hwp):
    try:
        return int(hwp.PageCount)
    except Exception:
        return None


def read_fields(hwp):
    """Field values keyed by indexed name (`name{{0}}`, `name{{1}}`, ...)."""
    raw = hwp.hwp.GetFieldList(Number=1, option=0) or ""
    fields = {}
    for name in raw.split("\x02"):
        if name:
            value = hwp.hwp.GetFieldText(Field=name) or ""
            fields[name] = value.rstrip("\x02").replace("\r\n", "\n")
    return fields


def replace_all(hwp, old, new):
    """Case-sensitive literal replace over the whole document.

    AllReplace returns False even on success; judge by the saved result.
    """
    raw = hwp.hwp
    pset = raw.HParameterSet.HFindReplace
    raw.HAction.GetDefault("AllReplace", pset.HSet)
    pset.Direction = raw.FindDir("AllDoc")
    pset.FindString = old
    pset.ReplaceString = new
    pset.MatchCase = 1
    pset.FindRegExp = 0
    pset.ReplaceMode = 1
    pset.IgnoreMessage = 1
    pset.FindType = 1
    raw.HAction.Execute("AllReplace", pset.HSet)


def read_package(path):
    """What the stdlib parser reads from an HWPX file."""
    roots = chk.section_roots(str(path))
    return {"roots": roots,
            "tables": chk.table_specs(str(path)),
            "text": chk.document_text(str(path)),
            "body": chk.document_text(str(path), tables=False),
            "breaks": [(item["para"], item["kind"], item["nested"])
                       for item in chk.forced_breaks(roots)]}


def snapshot(hwp, path, temp_hwpx, fields=False, pages=False):
    """Open path from disk and read it back through a fresh HWPX export."""
    open_document(hwp, path, edit=False)
    state = {"pages": page_count(hwp),
             "fields": read_fields(hwp) if fields else {}}
    if pages:
        state["page_rows"] = page_rows(hwp, state["pages"] or 0)
    export(hwp, temp_hwpx, "HWPX")
    state.update(read_package(temp_hwpx))
    return state


def page_rows(hwp, count):
    """Per page, as Hangul lays the document out: first line and character count.

    GetPageText returns the page's body text first, then the text of its
    tables and text boxes, so `first` is the first body line when there is one.
    """
    rows = []
    for index in range(count):
        text = hwp.hwp.GetPageText(pgno=index, option=0xFFFFFFFF) or ""
        lines = [line.strip() for line in text.replace("\r", "\n").split("\n")
                 if line.strip()]
        rows.append({"first": lines[0] if lines else "",
                     "chars": sum(len("".join(line.split())) for line in lines)})
    return rows


def sparse_pages(rows):
    """(median characters per page, indexes of pages far below it)."""
    counts = sorted(row["chars"] for row in rows)
    median = counts[len(counts) // 2] if counts else 0
    return median, [index for index, row in enumerate(rows)
                    if row["chars"] < SPARSE_SHARE * median]


# --- files -----------------------------------------------------------------

def retry_file(action, tries=10, delay=0.5):
    """Hangul releases file locks late; retry until the action succeeds."""
    for attempt in range(tries):
        try:
            action()
            return True
        except FileNotFoundError:
            return True
        except PermissionError:
            if attempt < tries - 1:
                time.sleep(delay)
    return False


@contextlib.contextmanager
def workspace():
    """A private temp directory, removed afterwards (only this run's files)."""
    run_dir = Path(tempfile.mkdtemp(prefix="hwp-control-"))
    try:
        yield run_dir
    finally:
        for item in run_dir.iterdir():
            retry_file(item.unlink)
        if not retry_file(run_dir.rmdir):
            print(f"WARN: temp files left in {run_dir}")


def resolve_paths(args, default_suffix=None):
    src = Path(args.file).resolve()
    if not src.is_file():
        raise ComError(f"source not found: {src}")
    if src.suffix.lower() not in (".hwp", ".hwpx"):
        raise ComError(f"unsupported source type {src.suffix!r} (need .hwp or .hwpx)")
    in_place = getattr(args, "in_place", False)
    if in_place and args.out:
        raise ComError("give --out or --in-place, not both")
    if in_place:
        out = src
    elif args.out:
        out = Path(args.out).resolve()
    elif default_suffix:
        out = src.with_name(src.stem + default_suffix + src.suffix)
    else:
        raise ComError("--out is required")
    if out == src and not in_place:
        raise ComError("output must differ from the source (originals are never modified); "
                       "to overwrite a working copy on purpose, use --in-place")
    if out.suffix.lower() not in FORMATS:
        raise ComError(f"unsupported output type {out.suffix!r} (use .hwp, .hwpx, or .pdf)")
    candidate = out.with_name(out.stem + "_checking" + out.suffix)
    if candidate.exists():
        raise ComError(f"{candidate} already exists; move or delete it and rerun")
    args.candidate = candidate
    return src, out, candidate


def publish(candidate, out, problems, summary, notes=()):
    for note in notes:
        print("NOTE:", note)
    if problems:
        for problem in problems:
            print("PROBLEM:", problem)
        print(f"FAIL verification; {out} left untouched")
        return 1
    if not retry_file(lambda: os.replace(candidate, out)):
        print(f"FAIL could not replace {out}; it is locked. Close it in Hangul and rerun")
        return 1
    print(f"OK {summary}; verified; saved {out}")
    return 0


def first_difference(expected, actual):
    exp_lines, act_lines = expected.split("\n"), actual.split("\n")
    for index, (exp, act) in enumerate(zip(exp_lines, act_lines)):
        if exp != act:
            return f"line {index + 1}: expected {exp!r}, got {act!r}"
    return f"line count {len(exp_lines)} -> {len(act_lines)}"


def cell_problems(expected_tables, body, state):
    """Every cell's text and the text outside tables, against what is expected."""
    problems = chk.compare_tables(expected_tables, state["tables"])
    if body != state["body"]:
        problems.append("text outside tables changed: "
                        + first_difference(body, state["body"]))
    return problems


def page_note(before, after):
    if before is not None and after is not None and before != after:
        return [f"page count changed {before} -> {after}; check the layout "
                "(hwp_com.py layout-diff BEFORE AFTER)"]
    return []


def break_problems(expected, actual):
    """Forced page/column breaks and section starts must sit where expected."""
    def names(items):
        return ", ".join(f"{kind} break at @{para}" + (" (nested)" if nested else "")
                         for para, kind, nested in items)

    lost = [item for item in expected if item not in actual]
    added = [item for item in actual if item not in expected]
    problems = []
    if lost:
        problems.append("forced break missing: " + names(lost))
    if added:
        problems.append("unexpected forced break: " + names(added))
    return problems


def field_names(fields):
    """How many fields carry each name (the `{{n}}` index dropped)."""
    return collections.Counter(key[:key.rfind("{{")] for key in fields)


# --- commands --------------------------------------------------------------

def cmd_probe(args):
    print(f"platform: {platform.platform()}")
    print(f"python: {platform.python_version()}")
    print("olefile (HWP text extraction): "
          + ("installed" if importlib.util.find_spec("olefile") else "missing"))
    reasons = []
    if sys.platform != "win32":
        reasons.append("not Windows")
    else:
        import winreg

        try:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "HWPFrame.HwpObject"))
            print("Hangul COM server (HWPFrame.HwpObject): registered")
        except OSError:
            print("Hangul COM server (HWPFrame.HwpObject): not registered")
            reasons.append("Hangul is not installed")
        if importlib.util.find_spec("pyhwpx"):
            from importlib import metadata
            print(f"pyhwpx: {metadata.version('pyhwpx')}")
        else:
            print("pyhwpx: missing")
            reasons.append("pyhwpx is missing (pip install pyhwpx)")
        for key_path in SECURITY_KEYS:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                    dll = winreg.QueryValueEx(key, SECURITY_VALUE)[0]
                state = "ok" if os.path.isfile(dll) else f"points to missing file {dll}"
            except OSError:
                state = "not set (set on first run)"
            print(f"security module [{key_path}]: {state}")
    if reasons:
        print(f"COM: unavailable ({'; '.join(reasons)}). "
              f"Use the Hangul-free scripts: {HANGUL_FREE}")
        return 0
    if args.launch:
        with hwp_session(args.visible, session_timeout(args)) as hwp:
            print(f"Hangul version: {hwp.hwp.Version}")
        print("COM: available (launch, security module, and quit succeeded)")
    else:
        print("COM: available (not launched; add --launch to start Hangul once)")
    return 0


def existing(path):
    path = Path(path).resolve()
    if not path.is_file():
        raise ComError(f"file not found: {path}")
    return path


def cmd_info(args):
    src = existing(args.file)
    with workspace() as run_dir, \
            hwp_session(args.visible, session_timeout(args, src)) as hwp:
        state = snapshot(hwp, src, run_dir / "info.hwpx", fields=True)
    print(f"file: {src}")
    print(f"pages: {state['pages'] if state['pages'] is not None else 'unknown'}")
    for index, spec in enumerate(state["tables"]):
        print(f"table {index}: {spec['rowCnt']}x{spec['colCnt']} "
              f"width={spec['width']}HU ({spec['width'] * 25.4 / 7200:.1f}mm) "
              f"cells={len(spec['cells'])}")
    if not state["tables"]:
        print("tables: none")
    if args.cells:
        for line in chk.cell_lines(state["tables"]):
            print(line)
    for name, value in state["fields"].items():
        print(f"field {name} = {value!r}")
    if not state["fields"]:
        print("fields: none")
    if args.breaks:
        print("\n".join(chk.break_lines(chk.forced_breaks(state["roots"])))
              or "forced breaks: none")
    if args.find:
        print("\n".join(chk.find_lines(state["roots"], args.find)[0]))
    if args.structure:
        print("\n".join(chk.structure_lines(state["roots"])))
    return 0


def few_characters(rows):
    median, sparse = sparse_pages(rows)
    return [f"page {index + 1} has few characters ({rows[index]['chars']}; the median "
            f"page has {median}); it starts {rows[index]['first'][:30]!r}"
            for index in sparse]


def cmd_pages(args):
    src = existing(args.file)
    with workspace() as run_dir, \
            hwp_session(args.visible, session_timeout(args, src)) as hwp:
        state = snapshot(hwp, src, run_dir / "pages.hwpx", pages=True)
    print(f"file: {src}")
    print(f"pages: {state['pages'] if state['pages'] is not None else 'unknown'}")
    for index, row in enumerate(state["page_rows"]):
        print(f"page {index + 1}: {row['chars']} chars | {row['first'][:60]}")
    for line in few_characters(state["page_rows"]):
        print("NOTE:", line)
    print("\n".join(chk.break_lines(chk.forced_breaks(state["roots"])))
          or "forced breaks: none")
    return 0


def cmd_layout_diff(args):
    old, new = existing(args.before), existing(args.after)
    with workspace() as run_dir, \
            hwp_session(args.visible, session_timeout(args, old, new)) as hwp:
        before = snapshot(hwp, old, run_dir / "before.hwpx", pages=True)
        after = snapshot(hwp, new, run_dir / "after.hwpx", pages=True)

    def listing(title, lines):
        if not lines:
            print(f"{title}: same")
            return
        print(f"{title}: {len(lines)} change(s)")
        shown = lines if not args.limit else lines[:args.limit]
        for line in shown:
            print("  " + line)
        if len(shown) < len(lines):
            print(f"  ... {len(lines) - len(shown)} more (--limit 0 shows all)")

    same_pages = before["pages"] == after["pages"]
    print(f"pages: {before['pages']}" + (" (same)" if same_pages else f" -> {after['pages']}"))
    text = chk.diff_lines(before["roots"], after["roots"])
    breaks = chk.break_diff_lines(before["roots"], after["roots"])
    rows_a, rows_b = before["page_rows"], after["page_rows"]
    first = lambda rows, index: (repr(rows[index]["first"][:50]) if index < len(rows)
                                 else "(no such page)")
    starts = [f"page {index + 1}: {first(rows_a, index)} -> {first(rows_b, index)}"
              for index in range(max(len(rows_a), len(rows_b)))
              if first(rows_a, index) != first(rows_b, index)]
    listing("text", text)
    listing("forced breaks", breaks)
    listing("page starts", starts)
    for name, rows in ((old.name, rows_a), (new.name, rows_b)):
        for line in few_characters(rows):
            print(f"NOTE: {name}: {line}")
    return 0 if same_pages and not (text or breaks or starts) else 1


def cmd_convert(args):
    src, out, candidate = resolve_paths(args)
    fmt = FORMATS[out.suffix.lower()]
    problems, notes = [], []
    with workspace() as run_dir, \
            hwp_session(args.visible, session_timeout(args, src)) as hwp:
        if fmt == "PDF":
            open_document(hwp, src, edit=False)
            pages = page_count(hwp)
            export(hwp, candidate, fmt)
        else:
            before = snapshot(hwp, src, run_dir / "before.hwpx")
            open_document(hwp, src, edit=False)
            export(hwp, candidate, fmt)
            after = snapshot(hwp, candidate, run_dir / "after.hwpx")
            pages = after["pages"]
    if fmt == "PDF":
        with open(candidate, "rb") as fh:
            if fh.read(5) != b"%PDF-":
                problems.append("output is not a PDF file")
    else:
        problems += chk.compare_tables(before["tables"], after["tables"])
        if before["text"] != after["text"]:
            problems.append("text changed: " + first_difference(before["text"], after["text"]))
        problems += break_problems(before["breaks"], after["breaks"])
        if fmt == "HWPX":
            problems += chk.check_manifest(str(candidate))
        notes = page_note(before["pages"], after["pages"])
    summary = f"convert {src.name} -> {fmt}"
    if pages is not None:
        summary += f" ({pages} page(s))"
    return publish(candidate, out, problems, summary, notes)


def read_pairs(path):
    """[(OLD, NEW)] from a UTF-8 file with one OLD<TAB>NEW per line."""
    try:
        with open(path, encoding="utf-8-sig", newline="") as fh:
            lines = fh.read().split("\n")
    except OSError as exc:
        raise ComError(f"cannot read {path}: {exc}")
    except UnicodeDecodeError:
        raise ComError(f"{path} is not UTF-8; save it as UTF-8 and rerun")
    pairs = []
    for number, line in enumerate(lines, 1):
        line = line.rstrip("\r")
        if not line.strip():
            continue
        columns = line.split("\t")
        if len(columns) != 2 or not columns[0]:
            raise ComError(f"{path} line {number}: expected OLD<TAB>NEW, got {line!r}")
        pairs.append((columns[0], columns[1]))
    if not pairs:
        raise ComError(f"{path} holds no OLD<TAB>NEW lines")
    return pairs


def cmd_replace(args):
    positional = any(getattr(args, name) is not None
                     for name in ("cell", "anchor", "nth", "after"))
    if args.pairs:
        if args.old is not None or positional or args.move:
            raise ComError("--pairs takes the place of OLD NEW and of the position options")
        pairs = read_pairs(args.pairs)
    elif args.old is None or args.new is None:
        raise ComError("give OLD and NEW, or --pairs FILE")
    elif not args.old:
        raise ComError("OLD text must not be empty")
    elif positional or args.move:
        return cmd_xml(args)
    else:
        pairs = [(args.old, args.new)]
    src, out, candidate = resolve_paths(args, "_edited")
    if out.suffix.lower() == ".pdf":
        raise ComError("replace writes .hwp or .hwpx; convert the result to PDF afterwards")

    def apply(text):
        for old, new in done:
            text = text.replace(old, new)
        return text

    with workspace() as run_dir, \
            hwp_session(args.visible, session_timeout(args, src)) as hwp:
        before = snapshot(hwp, src, run_dir / "before.hwpx", fields=True)
        done, counts, missing, text = [], [], [], before["text"]
        for old, new in pairs:
            count = text.count(old)
            if count:
                done.append((old, new))
                counts.append(count)
                text = text.replace(old, new)
            else:
                missing.append(old)
        if missing and not (args.skip_missing and done):
            listed = ", ".join(repr(old) for old in missing)
            if not args.pairs:
                raise ComError(f"{listed} not found in {src.name}")
            if not done:
                raise ComError(f"none of the {len(pairs)} pair(s) occurs in {src.name}")
            raise ComError(f"not found in {src.name} ({len(missing)} of {len(pairs)} "
                           f"pair(s)): {listed}. Nothing was written; correct the list, "
                           "or add --skip-missing to apply the rest")
        open_document(hwp, src)
        for old, new in done:
            replace_all(hwp, old, new)
        export(hwp, candidate, FORMATS[out.suffix.lower()])
        after = snapshot(hwp, candidate, run_dir / "after.hwpx", fields=True)
    expected_tables = copy.deepcopy(before["tables"])
    for spec in expected_tables:
        for cell in spec["cells"]:
            cell["text"] = apply(cell["text"])
    problems = chk.compare_tables(expected_tables, after["tables"])
    if after["text"] != text:
        problems.append("text is not the expected replacement: "
                        + first_difference(text, after["text"]))
    problems += break_problems(before["breaks"], after["breaks"])
    # AllReplace writes the guide text of empty click-here fields into the file.
    # The text comparison ignores guide text, so confirm with Hangul's own
    # field values that every field holds what it should (empty ones still empty).
    expected_fields = {key: apply(value) for key, value in before["fields"].items()}
    if after["fields"] != expected_fields:
        changed = [key for key in expected_fields
                   if after["fields"].get(key) != expected_fields[key]]
        problems.append("field values changed: " + ", ".join(
            f"{key}: expected {expected_fields[key]!r}, got {after['fields'].get(key)!r}"
            for key in changed) if changed else
            f"field list changed: {list(expected_fields)} -> {list(after['fields'])}")
    notes = page_note(before["pages"], after["pages"])
    if args.pairs:
        if not problems:
            for (old, new), count in zip(done, counts):
                print(f"{count} x {old!r} -> {new!r}")
        if missing:
            notes.insert(0, f"skipped {len(missing)} pair(s) not found: "
                         + ", ".join(repr(old) for old in missing))
        summary = f"replace {len(done)} pair(s), {sum(counts)} occurrence(s)"
    else:
        summary = f"replace {args.old!r} -> {args.new!r} ({counts[0]} occurrence(s))"
    return publish(candidate, out, problems, summary, notes)


def cmd_xml(args):
    """Edit Hangul's HWPX export with hwpx_edit.py; Hangul saves and rereads it."""
    src, out, candidate = resolve_paths(args, "_edited")
    if out.suffix.lower() == ".pdf":
        raise ComError(f"{args.cmd} writes .hwp or .hwpx; convert the result to PDF afterwards")
    with workspace() as run_dir, \
            hwp_session(args.visible, session_timeout(args, src)) as hwp:
        before = snapshot(hwp, src, run_dir / "before.hwpx", fields=True)
        edited, log = run_dir / "edited.hwpx", io.StringIO()
        job = copy.copy(args)
        job.file, job.out, job.in_place = str(run_dir / "before.hwpx"), str(edited), False
        try:
            with contextlib.redirect_stdout(log):
                code = hwpx_edit.run(job)
        except hwpx_edit.EditError as exc:
            raise ComError(f"{exc} (paragraph numbers, cells, and occurrences as "
                           f"`hwp_com.py info {src.name} --structure` shows them)")
        lines = log.getvalue().strip().splitlines()
        if code or not edited.is_file():
            # A failed check of the XML edit, or nothing to change.
            print("\n".join(line for line in lines if not line.startswith("FAIL ")))
            if code:
                print(f"FAIL verification of the XML edit; {out} left untouched")
            return code
        expected = read_package(edited)
        open_document(hwp, edited)
        export(hwp, candidate, FORMATS[out.suffix.lower()])
        after = snapshot(hwp, candidate, run_dir / "after.hwpx", fields=True)
    # The saved file, as Hangul reads it back, must hold exactly the edit.
    problems = chk.compare_tables(expected["tables"], after["tables"])
    if expected["text"] != after["text"]:
        problems.append("text differs from the edit: "
                        + first_difference(expected["text"], after["text"]))
    problems += break_problems(expected["breaks"], after["breaks"])
    if args.cmd == "width" and args.table < len(after["tables"]):
        want, got = (state["tables"][args.table]["width"] for state in (expected, after))
        if abs(want - got) > hwpx_edit.WIDTH_TOL:
            problems.append(f"table {args.table} width: expected {want} HU, got {got} HU")
    had, have = field_names(before["fields"]), field_names(after["fields"])
    if have - had or (had - have and args.cmd != "delete-range"):
        problems.append(f"field list changed: {list(before['fields'])} "
                        f"-> {list(after['fields'])}")
    summary = next(line for line in lines if line.startswith("OK "))
    summary = summary[3:].split("; verified; saved ")[0]
    notes = [line[6:] for line in lines if line.startswith("NOTE: ")]
    notes.append("the edit was made in an HWPX copy exported by Hangul, which Hangul "
                 f"then reopened and saved as {out.suffix.lower()}")
    return publish(candidate, out, problems, summary,
                   notes + page_note(before["pages"], after["pages"]))


def cmd_fill(args):
    src, out, candidate = resolve_paths(args, "_edited")
    if out.suffix.lower() == ".pdf":
        raise ComError("fill writes .hwp or .hwpx; convert the result to PDF afterwards")
    if not (args.pairs or args.below or args.cell):
        raise ComError("nothing to fill; give NAME=VALUE, --below LABEL=VALUE, "
                       "or --cell TABLE:ROW:COL=VALUE")
    pairs = []
    for item in args.pairs:
        name, sep, value = item.partition("=")
        if not sep or not name:
            raise ComError(f"expected NAME=VALUE, got {item!r}")
        pairs.append((name, value, item))
    notes, problems = [], []
    with workspace() as run_dir, \
            hwp_session(args.visible, session_timeout(args, src)) as hwp:
        before = snapshot(hwp, src, run_dir / "before.hwpx", fields=True)
        field_targets, labels = {}, []
        for name, value, item in pairs:
            if "{{" in name:
                matches = [name] if name in before["fields"] else []
            else:
                matches = [key for key in before["fields"]
                           if key[:key.rfind("{{")] == name]
            for key in matches:
                field_targets[key] = value
            if not matches:
                labels.append(item)
        base, cell_targets = src, []
        if labels or args.below or args.cell:
            # Cells without a field: edit the HWPX copy Hangul just exported,
            # then let Hangul reopen that copy and save it in the output format.
            base, log = run_dir / "cells.hwpx", io.StringIO()
            try:
                with contextlib.redirect_stdout(log):
                    code, cell_targets = hwpx_edit.fill(
                        str(run_dir / "before.hwpx"), str(base),
                        labels, args.below, args.cell)
            except hwpx_edit.EditError as exc:
                known = ", ".join(before["fields"]) or "none"
                raise ComError(f"{exc} (fields in {src.name}: {known})")
            if code:
                print(log.getvalue().strip())
                print(f"FAIL verification of the cell edit; {out} left untouched")
                return 1
            notes.append("cells were written into an HWPX copy exported by Hangul, which "
                         f"Hangul then reopened and saved as {out.suffix.lower()}")
        expected_tables = copy.deepcopy(before["tables"])
        for target in cell_targets:
            for cell in expected_tables[target["table"]]["cells"]:
                if (cell["row"], cell["col"]) == (target["row"], target["col"]):
                    cell["text"] = target["text"]
        if cell_targets and field_targets:
            # A field value may land anywhere, so the final text cannot be
            # compared cell by cell; check Hangul's reading of the cell edit first.
            middle = snapshot(hwp, base, run_dir / "middle.hwpx")
            problems += ["before the field fill: " + problem for problem in
                         cell_problems(expected_tables, before["body"], middle)]
        open_document(hwp, base)
        for key, value in field_targets.items():
            hwp.hwp.PutFieldText(Field=key, Text=value)
        export(hwp, candidate, FORMATS[out.suffix.lower()])
        after = snapshot(hwp, candidate, run_dir / "after.hwpx", fields=True)
    # Field values, as Hangul reads them back. A cell field whose cell was
    # filled as a cell target now reports that value; that is the request.
    expected_fields = dict(before["fields"], **field_targets)
    cell_values = {target["value"].strip() for target in cell_targets}
    if list(after["fields"]) != list(expected_fields):
        problems.append(f"field list changed: {list(expected_fields)} "
                        f"-> {list(after['fields'])}")
    for key, value in expected_fields.items():
        got = after["fields"].get(key)
        if got is None or got == value:
            continue
        if key not in field_targets and got.strip() in cell_values:
            continue
        problems.append(f"field {key}: expected {value!r}, got {got!r}")
    # Tables: structure always. With cell targets only, every cell's text and
    # the text outside tables must match as well.
    if cell_targets and not field_targets:
        problems += cell_problems(expected_tables, before["body"], after)
    else:
        problems += chk.compare_tables(before["tables"], after["tables"], text=False)
        got_cells = {(index, cell["row"], cell["col"]): cell["text"]
                     for index, spec in enumerate(after["tables"])
                     for cell in spec["cells"]}
        for target in cell_targets:
            got = got_cells.get((target["table"], target["row"], target["col"]))
            if got != target["text"]:
                problems.append(f"table {target['table']} cell ({target['row']},"
                                f"{target['col']}): expected {target['text']!r}, got {got!r}")
    problems += break_problems(before["breaks"], after["breaks"])
    filled = [f"{key}={value!r}" for key, value in field_targets.items()]
    filled += [f"table {t['table']} cell ({t['row']},{t['col']})"
               + (f" [{t['label']}]" if t["label"] else "") + f"={t['value']!r}"
               for t in cell_targets]
    return publish(candidate, out, problems, "fill " + ", ".join(filled),
                   notes + page_note(before["pages"], after["pages"]))


def build_sample(hwp, path):
    """Create a small document (paragraph, 2x2 table, click-here field) and save it."""
    steps = (
        ("paragraph", lambda: (hwp.insert_text("hwp-control selftest Draft 가나다"),
                               hwp.HAction.Run("BreakPara"))),
        ("table", lambda: (hwp.create_table(2, 2), hwp.insert_text("Draft"),
                           hwp.HAction.Run("MoveDocEnd"), hwp.HAction.Run("BreakPara"))),
        ("field", lambda: hwp.create_field("name", "이름", "hwp-control selftest")),
    )
    for label, action in steps:
        try:
            action()
        except Exception as exc:
            print(f"sample: could not add {label}: {type(exc).__name__}: {exc}")
    export(hwp, path, "HWP")


def cmd_selftest(args):
    work = Path(tempfile.mkdtemp(prefix="hwp-control-selftest-"))
    flags = ([] if args.timeout is None else ["--timeout", str(args.timeout)]) \
        + (["--visible"] if args.visible else [])
    results = []

    def step(label, run, argv, check=None, expect=0):
        argv = [str(item) for item in argv]
        print(f"--- {label}: {' '.join(argv)}", flush=True)
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            code = run(argv)
        output = captured.getvalue()
        print(output, end="")
        ok = code == expect
        if ok and check:
            try:
                ok = bool(check(output))
                if not ok:
                    print("check failed: the output or result is not what the step expects")
            except Exception as exc:
                print(f"check failed: {type(exc).__name__}: {exc}")
                ok = False
        results.append((label, ok))
        print(f"{'PASS' if ok else 'FAIL'} {label} (exit {code})", flush=True)
        return ok

    com = lambda argv: main(argv + flags)
    sample, as_hwpx = work / "sample.hwp", work / "sample.hwpx"
    print(f"--- build sample: {sample}", flush=True)
    try:
        with hwp_session(args.visible, session_timeout(args)) as hwp:
            print(f"Hangul version: {hwp.hwp.Version}")
            build_sample(hwp, sample)
    except Exception:
        with contextlib.suppress(OSError):
            work.rmdir()
        raise
    step("info", com, ["info", sample])
    have_hwpx = step("convert hwp->hwpx", com, ["convert", sample, "--out", as_hwpx])
    step("convert hwp->pdf", com, ["convert", sample, "--out", work / "sample.pdf"])
    step("replace (hwp)", com, ["replace", sample, "Draft", "Final"])
    step("fill (hwp)", com, ["fill", sample, "name=홍길동", "--out", work / "filled.hwp"])
    step("fill cells by label and address (hwp)", com,
         ["fill", sample, "Draft=홍길동", "--below", "Draft=총무팀",
          "--cell", "0:1:1=2026", "--out", work / "cells.hwp"])
    step("fill cell + field together (hwp)", com,
         ["fill", sample, "Draft=홍길동", "name=김철수", "--out", work / "mixed.hwp"])
    if have_hwpx:
        text = chk.document_text(str(as_hwpx))
        tables = chk.table_specs(str(as_hwpx))
        print(f"sample.hwpx: {text.count('Draft')} x 'Draft', {len(tables)} table(s), "
              f"table 0 width {tables[0]['width'] if tables else 'n/a'} HU")
        step("replace (hwpx)", com, ["replace", as_hwpx, "Draft", "Final",
                                     "--out", work / "replaced.hwpx"],
             lambda out: "Draft" not in chk.document_text(str(work / "replaced.hwpx")))
        narrow, cell = work / "narrow.hwpx", work / "cell.hwpx"
        if step("hwpx_edit width (no Hangul)", hwpx_edit.main,
                ["width", as_hwpx, "--table", "0", "--mm", "100", "--out", narrow]):
            step("Hangul reopens the width edit", com,
                 ["convert", narrow, "--out", work / "narrow.hwp"])
        if step("hwpx_edit replace --cell (no Hangul)", hwpx_edit.main,
                ["replace", as_hwpx, "--cell", "0:0:0", "Draft", "Final", "--out", cell]):
            step("Hangul reopens the cell edit", com,
                 ["convert", cell, "--out", work / "cell.hwp"])
        labeled = work / "labeled.hwpx"
        if step("hwpx_edit fill (no Hangul)", hwpx_edit.main,
                ["fill", as_hwpx, "Draft=홍길동", "--cell", "0:1:1=총무팀",
                 "--out", labeled]):
            step("Hangul reopens the filled cells", com,
                 ["convert", labeled, "--out", work / "labeled.hwp"])
    step("info --structure --breaks --find (hwp)", com,
         ["info", sample, "--structure", "--breaks", "--find", "Draft"],
         lambda out: "0: [@" in out and "table 0 (0,0)] Draft" in out)
    pairs = work / "pairs.tsv"
    pairs.write_text("Draft\tFinal\n가나다\t라마바\n", encoding="utf-8")
    step("replace --pairs (hwp)", com,
         ["replace", sample, "--pairs", pairs, "--out", work / "pairs.hwp"],
         lambda out: "2 x 'Draft' -> 'Final'" in out and "1 x '가나다' -> '라마바'" in out)
    step("replace --nth (hwp)", com,
         ["replace", sample, "Draft", "Final", "--nth", "1", "--out", work / "nth.hwp"],
         lambda out: "occurrence 1" in out)
    step("replace --anchor (hwp)", com,
         ["replace", sample, "Draft", "Final", "--anchor", "Draft",
          "--out", work / "anchor.hwp"])
    step("width (hwp)", com,
         ["width", sample, "--table", "0", "--mm", "100", "--out", work / "width.hwp"])
    added = work / "added.hwp"
    if step("insert-after (hwp)", com, ["insert-after", sample, "@0", "새 문단", "--out", added]):
        step("join (hwp)", com, ["join", added, "@0", "--sep", " ", "--out", work / "joined.hwp"])
        step("page-break --on --in-place (hwp)", com,
             ["page-break", added, "새 문단", "--on", "--in-place"])
        step("pages (hwp)", com, ["pages", added],
             lambda out: "pages: 2" in out
             and "새 문단" in out.split("page 2:")[1].splitlines()[0])
        step("layout-diff (hwp)", com, ["layout-diff", sample, added],
             lambda out: "pages: 1 -> 2" in out and "+ page break before" in out, expect=1)
        moved = work / "moved.hwp"
        if step("move-range (hwp)", com,
                ["move-range", added, "새 문단", "--after", "@2", "--out", moved]):
            step("delete-range (hwp)", com,
                 ["delete-range", moved, "새 문단", "--out", work / "deleted.hwp"])
    passed = sum(ok for _, ok in results)
    failed = [label for label, ok in results if not ok]
    if failed or args.keep:
        print(f"files kept in {work}")
    else:
        for item in work.iterdir():
            retry_file(item.unlink)
        retry_file(work.rmdir)
    print(f"SELFTEST: {passed}/{len(results)} passed"
          + (f"; failed: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version",
                        version="hwp-control " + hwpx_edit.lib.read_version(__file__))
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--visible", action="store_true",
                        help="show the Hangul window (to see a blocking dialog)")
    common.add_argument("--timeout", type=int,
                        help="seconds before a hidden Hangul is treated as hung (default "
                             f"{DEFAULT_TIMEOUT} plus {TIMEOUT_PER_MB} per MB of the "
                             "files; 0 = wait forever)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    def output(cmd):
        cmd.add_argument("--out")
        cmd.add_argument("--in-place", action="store_true",
                         help="overwrite FILE itself (working copies only)")

    cmd = sub.add_parser("probe", parents=[common], help="report whether COM is usable")
    cmd.add_argument("--launch", action="store_true", help="also start Hangul once")
    cmd.set_defaults(func=cmd_probe)
    cmd = sub.add_parser("info", parents=[common], help="pages, tables, field values")
    cmd.add_argument("file")
    cmd.add_argument("--cells", action="store_true", help="also list every table cell's text")
    cmd.add_argument("--structure", action="store_true",
                     help="also list every paragraph with its location")
    cmd.add_argument("--breaks", action="store_true", help="also list forced page breaks")
    cmd.add_argument("--find", metavar="TEXT", help="also number the occurrences of TEXT")
    cmd.set_defaults(func=cmd_info)
    cmd = sub.add_parser("pages", parents=[common],
                         help="first line and character count of every page")
    cmd.add_argument("file")
    cmd.set_defaults(func=cmd_pages)
    cmd = sub.add_parser("layout-diff", parents=[common],
                         help="compare pages, text, and forced breaks of two files")
    cmd.add_argument("before")
    cmd.add_argument("after")
    cmd.add_argument("--limit", type=int, default=40,
                     help="lines shown per list (default 40; 0 = all)")
    cmd.set_defaults(func=cmd_layout_diff)
    cmd = sub.add_parser("convert", parents=[common], help="HWP <-> HWPX, or to PDF")
    cmd.add_argument("file")
    cmd.add_argument("--out", required=True)
    cmd.set_defaults(func=cmd_convert)
    cmd = sub.add_parser("replace", parents=[common],
                         help="replace text: everywhere, from a list, or at one place")
    cmd.add_argument("file")
    cmd.add_argument("old", nargs="?")
    cmd.add_argument("new", nargs="?")
    cmd.add_argument("--pairs", metavar="FILE",
                     help="UTF-8 file with one OLD<TAB>NEW per line, applied in order")
    cmd.add_argument("--skip-missing", action="store_true",
                     help="with --pairs: apply the rest when some OLD is not found")
    hwpx_edit.add_replace_selectors(cmd)
    output(cmd)
    cmd.set_defaults(func=cmd_replace)
    cmd = sub.add_parser("fill", parents=[common],
                         help="fill fields, or empty table cells by label or address")
    cmd.add_argument("file")
    cmd.add_argument("pairs", nargs="*", metavar="NAME=VALUE",
                     help="a field name, else a label cell (fills the cell to its right)")
    cmd.add_argument("--below", action="append", default=[], metavar="LABEL=VALUE",
                     help="fill the cell below the label cell (repeatable)")
    cmd.add_argument("--cell", action="append", default=[], metavar="TABLE:ROW:COL=VALUE",
                     help="fill a cell by address (repeatable)")
    output(cmd)
    cmd.set_defaults(func=cmd_fill)
    hwpx_edit.add_commands(sub, [common], only=XML_COMMANDS)
    for name in XML_COMMANDS:
        sub.choices[name].set_defaults(func=cmd_xml)
    cmd = sub.add_parser("selftest", parents=[common],
                         help="build a sample document and run every command on it")
    cmd.add_argument("--keep", action="store_true", help="keep the test files")
    cmd.set_defaults(func=cmd_selftest)
    args, extra = parser.parse_known_args(argv)
    if extra and args.cmd == "fill" and not any(item.startswith("-") for item in extra):
        args.pairs += extra  # older argparse: NAME=VALUE given after an option
    elif extra:
        parser.error("unrecognized arguments: " + " ".join(extra))
    try:
        return args.func(args)
    except ComError as exc:
        print("ERROR:", exc)
        return 2
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}")
        return 2
    finally:
        candidate = getattr(args, "candidate", None)
        if candidate and candidate.exists():
            retry_file(candidate.unlink)


if __name__ == "__main__":
    raise SystemExit(main())
