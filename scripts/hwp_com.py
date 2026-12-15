"""Control Hangul through COM with built-in verification.

Needs Windows + Hancom Hangul + `pip install pyhwpx`. Run from any directory:
    python hwp_com.py probe   [--launch]
    python hwp_com.py info    FILE [--cells]
    python hwp_com.py convert FILE --out OUT.(hwp|hwpx|pdf)
    python hwp_com.py replace FILE OLD NEW [--out OUT]
    python hwp_com.py fill    FILE NAME=VALUE [...] [--below LABEL=VALUE]
                              [--cell TABLE:ROW:COL=VALUE] [--out OUT]
    python hwp_com.py selftest [--keep]

`probe` reports whether the COM route is usable (works on any OS; `--launch`
also starts Hangul once). `info` prints pages, tables, and field values;
`--cells` adds every table cell's text. `convert` changes format (HWP <-> HWPX,
or to PDF). `replace` replaces text in the whole document.

`fill` fills a form. `NAME=VALUE` sets the field called NAME (click-here field
or cell field; every field with that name, `NAME{{n}}` only the n-th). When no
field has that name, NAME is taken as a label: the cell whose whole text is
NAME (spaces ignored), and VALUE goes into the empty cell to its right.
`--below` fills the cell under a label, `--cell` a cell by address. Cells are
written into an HWPX copy exported by Hangul (see hwpx_edit.py fill), which
Hangul then reopens and saves in the output format.

`selftest` builds a sample document in a temp folder and runs every command
(plus the Hangul-free HWPX edits) against it, printing PASS/FAIL per step.

Never modifies the source. Hangul runs hidden in its own instance, writes a
candidate file, and the candidate is reopened and checked (requested change
applied, table structure and other text preserved) before it replaces the
output path. Exit codes: 0 verified, 1 verification failed (previous output
kept), 2 usage/target/environment error, 3 Hangul stopped responding.

For other COM work, import the session helpers instead of rebuilding them:
    from hwp_com import hwp_session, open_document, export
    with hwp_session() as hwp:          # pyhwpx.Hwp; hwp.hwp is the raw COM object
        open_document(hwp, path)
        ...
        export(hwp, out_path, "HWP")
"""
import argparse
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

FORMATS = {".hwp": "HWP", ".hwpx": "HWPX", ".pdf": "PDF"}
SECURITY_VALUE = "FilePathCheckerModule"
SECURITY_KEYS = (r"Software\HNC\HwpAutomation\Modules",
                 r"Software\HNC\HwpUserAction\Modules")
HANGUL_FREE = "hwpx_check.py, hwpx_edit.py, hwp_text.py"
DEFAULT_TIMEOUT = 180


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
        print(f"TIMEOUT: Hangul did not respond within {seconds}s; a dialog is probably "
              "waiting (password, recovery, 접근 허용). A hidden Hwp.exe may still be "
              "running: end it in Task Manager, then rerun with --visible to see the "
              "dialog", flush=True)
        os._exit(3)

    timer = threading.Timer(seconds, fire)
    timer.daemon = True
    timer.start()
    return timer


@contextlib.contextmanager
def hwp_session(visible=False, timeout=DEFAULT_TIMEOUT):
    """Launch Hangul, yield the pyhwpx.Hwp object, always quit afterwards.

    The watchdog covers the whole session when Hangul is hidden; pass
    timeout=0 (or visible=True) to wait indefinitely.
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


def snapshot(hwp, path, temp_hwpx, fields=False):
    """Open path from disk and read it back through a fresh HWPX export."""
    open_document(hwp, path, edit=False)
    state = {"pages": page_count(hwp),
             "fields": read_fields(hwp) if fields else {}}
    export(hwp, temp_hwpx, "HWPX")
    state["tables"] = chk.table_specs(str(temp_hwpx))
    state["text"] = chk.document_text(str(temp_hwpx))
    state["body"] = chk.document_text(str(temp_hwpx), tables=False)
    return state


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
    if args.out:
        out = Path(args.out).resolve()
    elif default_suffix:
        out = src.with_name(src.stem + default_suffix + src.suffix)
    else:
        raise ComError("--out is required")
    if out == src:
        raise ComError("output must differ from the source (originals are never modified)")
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
        return [f"page count changed {before} -> {after}; check the layout in Hangul"]
    return []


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
        with hwp_session(args.visible, args.timeout) as hwp:
            print(f"Hangul version: {hwp.hwp.Version}")
        print("COM: available (launch, security module, and quit succeeded)")
    else:
        print("COM: available (not launched; add --launch to start Hangul once)")
    return 0


def cmd_info(args):
    src = Path(args.file).resolve()
    if not src.is_file():
        raise ComError(f"source not found: {src}")
    with workspace() as run_dir, hwp_session(args.visible, args.timeout) as hwp:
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
    return 0


def cmd_convert(args):
    src, out, candidate = resolve_paths(args)
    fmt = FORMATS[out.suffix.lower()]
    problems, notes = [], []
    with workspace() as run_dir, hwp_session(args.visible, args.timeout) as hwp:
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
        if fmt == "HWPX":
            problems += chk.check_manifest(str(candidate))
        notes = page_note(before["pages"], after["pages"])
    summary = f"convert {src.name} -> {fmt}"
    if pages is not None:
        summary += f" ({pages} page(s))"
    return publish(candidate, out, problems, summary, notes)


def cmd_replace(args):
    src, out, candidate = resolve_paths(args, "_edited")
    if out.suffix.lower() == ".pdf":
        raise ComError("replace writes .hwp or .hwpx; convert the result to PDF afterwards")
    if not args.old:
        raise ComError("OLD text must not be empty")
    with workspace() as run_dir, hwp_session(args.visible, args.timeout) as hwp:
        before = snapshot(hwp, src, run_dir / "before.hwpx", fields=True)
        count = before["text"].count(args.old)
        if count == 0:
            raise ComError(f"{args.old!r} not found in {src.name}")
        open_document(hwp, src)
        replace_all(hwp, args.old, args.new)
        export(hwp, candidate, FORMATS[out.suffix.lower()])
        after = snapshot(hwp, candidate, run_dir / "after.hwpx", fields=True)
    expected_tables = copy.deepcopy(before["tables"])
    for spec in expected_tables:
        for cell in spec["cells"]:
            cell["text"] = cell["text"].replace(args.old, args.new)
    problems = chk.compare_tables(expected_tables, after["tables"])
    expected_text = before["text"].replace(args.old, args.new)
    if after["text"] != expected_text:
        problems.append("text is not the expected replacement: "
                        + first_difference(expected_text, after["text"]))
    # AllReplace writes the guide text of empty click-here fields into the file.
    # The text comparison ignores guide text, so confirm with Hangul's own
    # field values that every field holds what it should (empty ones still empty).
    expected_fields = {key: value.replace(args.old, args.new)
                       for key, value in before["fields"].items()}
    if after["fields"] != expected_fields:
        changed = [key for key in expected_fields
                   if after["fields"].get(key) != expected_fields[key]]
        problems.append("field values changed: " + ", ".join(
            f"{key}: expected {expected_fields[key]!r}, got {after['fields'].get(key)!r}"
            for key in changed) if changed else
            f"field list changed: {list(expected_fields)} -> {list(after['fields'])}")
    summary = f"replace {args.old!r} -> {args.new!r} ({count} occurrence(s))"
    return publish(candidate, out, problems, summary,
                   page_note(before["pages"], after["pages"]))


def cmd_fill(args):
    import hwpx_edit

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
    with workspace() as run_dir, hwp_session(args.visible, args.timeout) as hwp:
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
    import hwpx_edit

    work = Path(tempfile.mkdtemp(prefix="hwp-control-selftest-"))
    flags = ["--timeout", str(args.timeout)] + (["--visible"] if args.visible else [])
    results = []

    def step(label, run, argv, check=None):
        print(f"--- {label}: {' '.join(argv)}", flush=True)
        code = run(argv)
        ok = code == 0
        if ok and check:
            try:
                ok = bool(check())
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
        with hwp_session(args.visible, args.timeout) as hwp:
            print(f"Hangul version: {hwp.hwp.Version}")
            build_sample(hwp, sample)
    except Exception:
        with contextlib.suppress(OSError):
            work.rmdir()
        raise
    step("info", com, ["info", str(sample)])
    have_hwpx = step("convert hwp->hwpx", com, ["convert", str(sample), "--out", str(as_hwpx)])
    step("convert hwp->pdf", com, ["convert", str(sample), "--out", str(work / "sample.pdf")])
    step("replace (hwp)", com, ["replace", str(sample), "Draft", "Final"])
    step("fill (hwp)", com, ["fill", str(sample), "name=홍길동", "--out", str(work / "filled.hwp")])
    step("fill cells by label and address (hwp)", com,
         ["fill", str(sample), "Draft=홍길동", "--below", "Draft=총무팀",
          "--cell", "0:1:1=2026", "--out", str(work / "cells.hwp")])
    step("fill cell + field together (hwp)", com,
         ["fill", str(sample), "Draft=홍길동", "name=김철수", "--out", str(work / "mixed.hwp")])
    if have_hwpx:
        text = chk.document_text(str(as_hwpx))
        tables = chk.table_specs(str(as_hwpx))
        print(f"sample.hwpx: {text.count('Draft')} x 'Draft', {len(tables)} table(s), "
              f"table 0 width {tables[0]['width'] if tables else 'n/a'} HU")
        step("replace (hwpx)", com, ["replace", str(as_hwpx), "Draft", "Final",
                                     "--out", str(work / "replaced.hwpx")],
             lambda: "Draft" not in chk.document_text(str(work / "replaced.hwpx")))
        narrow, cell = work / "narrow.hwpx", work / "cell.hwpx"
        if step("hwpx_edit width (no Hangul)", hwpx_edit.main,
                ["width", str(as_hwpx), "--table", "0", "--mm", "100", "--out", str(narrow)]):
            step("Hangul reopens the width edit", com,
                 ["convert", str(narrow), "--out", str(work / "narrow.hwp")])
        if step("hwpx_edit replace --cell (no Hangul)", hwpx_edit.main,
                ["replace", str(as_hwpx), "--cell", "0:0:0", "Draft", "Final",
                 "--out", str(cell)]):
            step("Hangul reopens the cell edit", com,
                 ["convert", str(cell), "--out", str(work / "cell.hwp")])
        labeled = work / "labeled.hwpx"
        if step("hwpx_edit fill (no Hangul)", hwpx_edit.main,
                ["fill", str(as_hwpx), "Draft=홍길동", "--cell", "0:1:1=총무팀",
                 "--out", str(labeled)]):
            step("Hangul reopens the filled cells", com,
                 ["convert", str(labeled), "--out", str(work / "labeled.hwp")])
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
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--visible", action="store_true",
                        help="show the Hangul window (to see a blocking dialog)")
    common.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT,
                        help="seconds before a hidden Hangul is treated as hung "
                             f"(default {DEFAULT_TIMEOUT}; 0 = wait forever)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    cmd = sub.add_parser("probe", parents=[common], help="report whether COM is usable")
    cmd.add_argument("--launch", action="store_true", help="also start Hangul once")
    cmd.set_defaults(func=cmd_probe)
    cmd = sub.add_parser("info", parents=[common], help="pages, tables, field values")
    cmd.add_argument("file")
    cmd.add_argument("--cells", action="store_true", help="also list every table cell's text")
    cmd.set_defaults(func=cmd_info)
    cmd = sub.add_parser("convert", parents=[common], help="HWP <-> HWPX, or to PDF")
    cmd.add_argument("file")
    cmd.add_argument("--out", required=True)
    cmd.set_defaults(func=cmd_convert)
    cmd = sub.add_parser("replace", parents=[common], help="replace text in the whole document")
    cmd.add_argument("file")
    cmd.add_argument("old")
    cmd.add_argument("new")
    cmd.add_argument("--out")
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
    cmd.add_argument("--out")
    cmd.set_defaults(func=cmd_fill)
    cmd = sub.add_parser("selftest", parents=[common],
                         help="build a sample document and run every command on it")
    cmd.add_argument("--keep", action="store_true", help="keep the test files")
    cmd.set_defaults(func=cmd_selftest)
    args, extra = parser.parse_known_args(argv)
    if extra and args.cmd == "fill" and not any(item.startswith("-") for item in extra):
        args.pairs += extra  # older argparse: NAME=VALUE given after an option
    elif extra:
        parser.error("unrecognized arguments: " + " ".join(extra))
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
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
