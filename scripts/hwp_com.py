"""Control Hangul through COM with built-in verification.

Needs Windows + Hancom Hangul + `pip install pyhwpx`. Run from any directory:
    python hwp_com.py probe   [--launch]
    python hwp_com.py info    FILE [--cells] [--structure [--merge-cells]] [--breaks]
                              [--find TEXT]
    python hwp_com.py pages   FILE [--range A-B] [--tsv]
    python hwp_com.py layout-diff BEFORE AFTER [--raw] [--render-changed DIR
                                  [--render-limit 6]]
    python hwp_com.py render  FILE (--page N | --pages A-B) (--out PNG | --outdir DIR)
                              [--dpi 150] [--clip X0,Y0,X1,Y1]
    python hwp_com.py convert FILE --out OUT.(hwp|hwpx|pdf) [--pages A-B]
    python hwp_com.py convert FILE [FILE ...] --outdir DIR --to hwp|hwpx|pdf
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
    python hwp_com.py insert-before FILE ANCHOR TEXT [--like PARAGRAPH]
    python hwp_com.py replace-batch FILE --pairs PAIRS.tsv
    python hwp_com.py set-cell     FILE T:R:C NEW --expect OLD [--loose] [--collapse]
    python hwp_com.py delete-row   FILE --table T --row R [--count N]
    python hwp_com.py col-width    FILE --table T --col C (--hu N | --mm X) --take-from C2
    python hwp_com.py cell-margin  FILE --table T [--left N] [--right N] [--top N]
                                   [--bottom N] [--mm] [--cells]
    python hwp_com.py renumber     FILE --restart PARAGRAPH [...] [--type ...] [--sync-only]
    python hwp_com.py numbering    FILE (--object N ... | --in-cells) --type NONE|... [--force]
    python hwp_com.py rebuild ORIGINAL EDITED.hwpx --out OUT.(hwp|hwpx)
                              [--allow TAG=DELTA ...] [--max-changed N]
    python hwp_com.py selftest [--keep]
Editing commands take --out OUT (default FILE_edited.EXT) or --in-place.
Commands that write a document take --expect-pages N|same (a different page
count is a verification failure). Every command takes --done-file PATH (the
final `RESULT OK|FAIL <cmd> exit=<code> pages=<n|-> out=<path|->` line, written
atomically on every exit path), --log PATH (copy of all output), --quiet (no
`PROGRESS <elapsed>s <stage>` lines on stderr), and --kill-stale (end Hwp.exe
processes that earlier runs started and left behind; never any other Hwp.exe).

`probe` reports whether the COM route is usable (works on any OS; `--launch`
also starts Hangul once). `info` prints pages, tables, and field values;
`--cells` adds every table cell's text, `--structure` every paragraph with its
location (`[@12]`, `[@12 table 3 (2,1)]`, `[@12 caption table 3]`, `[@12
header]`, ...; forced line breaks shown as ⏎), `--breaks` the forced page
breaks, `--find TEXT` the numbered occurrences of TEXT. `pages` prints each
page's first body line (header/footer text and page numbers skipped) and
character count and marks pages with few characters. `layout-diff` compares
two files: page count, the first page whose start differs (FIRST-DIVERGENCE;
bullets and spaces ignored unless --raw), changed paragraphs, forced page
breaks, and where each page starts (it exits 1 when they differ). `render`
writes page images (PNG). `convert` changes format (HWP <-> HWPX, or to PDF),
one file or many in one Hangul session.

`replace FILE OLD NEW` replaces text in the whole document, header, footer and
captions included. `--pairs` runs many replacements in one Hangul session and
verifies once: a UTF-8 file with one `OLD<TAB>NEW` per line, applied top to
bottom; a pair that is not found stops the command before anything is written
unless `--skip-missing` is given. A list with a third COUNT column (exact number
of occurrences expected; empty or `*` = at least one) or a fourth SCOPE column
(`all`, `cell T:R:C`, `@N`) runs as `replace-batch` through the XML route.
With `--nth`, `--after`, `--cell`, or `--anchor` only one occurrence or one
table cell is changed (see hwpx_edit.py for these options and for the
paragraph commands below).

`fill` fills a form. `NAME=VALUE` sets the field called NAME (click-here field
or cell field; every field with that name, `NAME{{n}}` only the n-th). When no
field has that name, NAME is taken as a label: the cell whose whole text is
NAME (spaces ignored), and VALUE goes into the empty cell to its right.
`--below` fills the cell under a label, `--cell` a cell by address.

`delete-range`, `move-range`, `insert-after`, `join`, `page-break`, `width`,
`insert-before`, `replace-batch`, `set-cell`, `delete-row`, `col-width`,
`cell-margin`, `renumber`, and `numbering` are the hwpx_edit.py commands,
usable on .hwp as well. A paragraph is named
`@N` (as `info --structure` numbers it) or by the text it starts with. These
commands, position-specific `replace`, and cell `fill` all work the same way:
Hangul exports an HWPX copy, hwpx_edit.py edits that copy, Hangul reopens it
and saves it in the output format, and the saved file is read back once more
and compared with the edit.

`rebuild` takes an HWPX edited by any other tool: Hangul opens EDITED and
saves OUT; the saved file must hold exactly what EDITED holds (text, tables,
forced breaks, object inventory), and ORIGINAL vs OUT must pass
`hwpx_check.py verify-edit` (`--allow`, `--max-changed`).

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
import json
import os
import platform
import re
import shutil
import struct
import subprocess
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
# Commands routed through hwpx_edit.py (Hangul exports HWPX, hwpx_edit edits it,
# Hangul saves the result). Adding a name here is all it takes: the command is
# picked up from hwpx_edit.add_commands when hwpx_edit.py defines it (names it
# does not define yet are skipped), routed to cmd_xml, and gets --expect-pages.
XML_COMMANDS = ("width", "delete-range", "move-range", "insert-after", "join", "page-break",
                "insert-before", "set-cell", "delete-row", "col-width", "cell-margin",
                "replace-batch", "renumber", "numbering")
SPARSE_SHARE = 0.4


class ComError(Exception):
    pass


# --- pure helpers (unit-tested without Hangul) -----------------------------

def page_guard(spec, before, after):
    """Problems for --expect-pages: None, "same", or a page count (digits).

    Any other spec raises ValueError. Unknown counts (None) are a problem
    whenever a spec is given.
    """
    if spec is None:
        return []
    spec = str(spec).strip()
    if spec == "same":
        if before is None or after is None:
            return [f"page count unknown ({before} -> {after}); --expect-pages same "
                    "cannot be checked"]
        if after != before:
            return [f"page count changed {before} -> {after} (--expect-pages same)"]
        return []
    if not spec.isdigit() or int(spec) <= 0:
        raise ValueError(f"--expect-pages takes a page count or 'same', not {spec!r}")
    if after is None:
        return [f"page count unknown; expected {int(spec)} (--expect-pages {spec})"]
    if after != int(spec):
        return [f"page count {after}, expected {int(spec)} (--expect-pages {spec})"]
    return []


def parse_page_range(text):
    """'3-5' -> (3, 5); '4' -> (4, 4); pages count from 1. ValueError otherwise."""
    match = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", str(text))
    if not match:
        raise ValueError(f"page range {text!r}: use A-B or N (pages from 1)")
    first = int(match.group(1))
    last = int(match.group(2)) if match.group(2) else first
    if first < 1 or last < first:
        raise ValueError(f"page range {text!r}: pages start at 1 and A must not exceed B")
    return first, last


BULLETS = "-–—◦•⦁·∙○●▪■□◆◇※"
PAGE_NUMBER_LINE = (re.compile(r"^[-–—\s]*\d+[-–—\s]*$"), re.compile(r"^\d+\s*/\s*\d+$"))


def normalize_line(text):
    """A line without leading bullets and without any whitespace (for comparison)."""
    text = text or ""
    while True:
        stripped = text.lstrip(BULLETS + " \t　 ")
        if stripped == text:
            break
        text = stripped
    return "".join(text.split())


def first_divergence(rows_a, rows_b, raw=False):
    """(page from 1, first line a, first line b) of the first differing page start.

    Compares normalize_line(row["first"]) unless raw. A page missing on one
    side counts as different and gives None for that side. (None, None, None)
    when every page starts the same.
    """
    key = (lambda s: s) if raw else normalize_line
    for index in range(max(len(rows_a), len(rows_b))):
        a = rows_a[index]["first"] if index < len(rows_a) else None
        b = rows_b[index]["first"] if index < len(rows_b) else None
        if a is None or b is None or key(a) != key(b):
            return index + 1, a, b
    return None, None, None


def first_body_line(lines, exclude=()):
    """The first line that is neither header/footer text (exclude) nor a page number."""
    skip = {normalize_line(item) for item in exclude}
    skip.discard("")
    for line in lines:
        norm = normalize_line(line)
        if not norm or norm in skip:
            continue
        if any(pattern.match(line.strip()) for pattern in PAGE_NUMBER_LINE):
            continue
        return line
    return ""


def parse_tasklist_csv(text):
    """Sorted unique PIDs from `tasklist /FO CSV /NH` output ("INFO: ..." -> [])."""
    pids = set()
    for line in (text or "").splitlines():
        match = re.match(r'\s*"[^"]*"\s*,\s*"(\d+)"', line)
        if match:
            pids.add(int(match.group(1)))
    return sorted(pids)


def stale_pids(registry, running):
    """PIDs recorded by earlier runs that are still running."""
    return sorted(set(registry) & set(running))


def merge_cell_lines(lines):
    """Consecutive structure lines of the same table cell joined with ' | '."""
    out, last = [], None
    for line in lines:
        match = re.match(r"^\[([^\]]*table \d+ \(\d+,\d+\))\] ?(.*)$", line)
        label = match.group(1) if match else None
        if label is not None and label == last:
            out[-1] += " | " + match.group(2)
        else:
            out.append(line)
        last = label
    return out


def parse_clip(text):
    """'X0,Y0,X1,Y1' (mm from the page's top-left) -> four floats."""
    parts = str(text).split(",")
    try:
        values = tuple(float(part) for part in parts)
    except ValueError:
        values = ()
    if len(values) != 4:
        raise ValueError(f"--clip takes X0,Y0,X1,Y1 in mm, not {text!r}")
    x0, y0, x1, y1 = values
    if min(values) < 0 or x1 <= x0 or y1 <= y0:
        raise ValueError(f"--clip {text!r}: need 0 <= X0 < X1 and 0 <= Y0 < Y1 (mm)")
    return values


def pdf_page_count(data):
    """Pages in a PDF (best effort, stdlib only); None when it cannot tell."""
    pages = len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", data))
    if pages:
        return pages
    counts = [int(n) for n in re.findall(rb"/Type\s*/Pages\b[^>]*?/Count\s+(\d+)", data)]
    counts += [int(n) for n in re.findall(rb"/Count\s+(\d+)[^>]*?/Type\s*/Pages\b", data)]
    return max(counts) if counts else None


# --- run state: RESULT line, --done-file, --log, PROGRESS ------------------

RUN = {"cmd": None, "start": None, "quiet": True, "done_file": None, "log": None,
       "pages": None, "out": None, "pids": [], "last": 0.0, "stage": ""}
RUN_LOCK = threading.Lock()


def progress(stage):
    """`PROGRESS <elapsed>s <stage>` on stderr unless --quiet."""
    if RUN["start"] is None:
        return
    with RUN_LOCK:
        RUN["last"], RUN["stage"] = time.monotonic(), stage
        if RUN["quiet"]:
            return
        elapsed = int(time.monotonic() - RUN["start"])
        try:
            print(f"PROGRESS {elapsed}s {stage}", file=sys.stderr, flush=True)
        except Exception:
            pass


def start_heartbeat(period=30):
    """While a long COM call blocks, report every `period` s that it is still running."""
    stop = threading.Event()

    def beat():
        while not stop.wait(5):
            if time.monotonic() - RUN["last"] >= period:
                stage = RUN["stage"].split(" (")[0]
                progress(f"{stage} (still running)")

    threading.Thread(target=beat, daemon=True).start()
    return stop


def result_line(code):
    pages = RUN["pages"] if RUN["pages"] is not None and code == 0 else "-"
    out = RUN["out"] if RUN["out"] and code == 0 else "-"
    return (f"RESULT {'OK' if code == 0 else 'FAIL'} {RUN['cmd'] or '-'} exit={code} "
            f"pages={pages} out={out}")


def write_done_file(path, line):
    """Write the RESULT line atomically (temp file + replace)."""
    if not path:
        return
    path = Path(path).resolve()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        with open(temp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(line + "\n")
        os.replace(temp, path)
    except OSError as exc:
        print(f"WARN: could not write --done-file {path}: {exc}", file=sys.stderr)


class Tee(io.TextIOBase):
    """Write to a stream and to the --log file."""

    def __init__(self, stream, log):
        self.stream, self.log = stream, log

    def write(self, text):
        self.stream.write(text)
        with contextlib.suppress(Exception):
            self.log.write(text)
            self.log.flush()
        return len(text)

    def flush(self):
        self.stream.flush()

    @property
    def encoding(self):
        return getattr(self.stream, "encoding", "utf-8")


def finish(code):
    """Print the RESULT line last and write it to --done-file."""
    line = result_line(code)
    print(line, flush=True)
    write_done_file(RUN["done_file"], line)
    return line


# --- Hwp.exe processes -----------------------------------------------------

def registry_path():
    return Path(tempfile.gettempdir()) / "hwp-control" / "launched_pids.json"


def running_hwp_pids():
    """PIDs of running Hwp.exe processes; None when that cannot be listed."""
    if sys.platform != "win32":
        return None
    try:
        proc = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Hwp.exe", "/FO", "CSV", "/NH"],
                              capture_output=True, timeout=30,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_tasklist_csv(proc.stdout.decode("mbcs" if os.name == "nt" else "utf-8",
                                                 "replace"))


def load_registry():
    try:
        with open(registry_path(), encoding="utf-8") as fh:
            return sorted({int(pid) for pid in json.load(fh)})
    except (OSError, ValueError, TypeError):
        return []


def save_registry(pids):
    path = registry_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        with open(temp, "w", encoding="utf-8") as fh:
            json.dump(sorted(set(pids)), fh)
        os.replace(temp, path)
    except OSError:
        pass


def kill_pid(pid):
    """Force-end one process by PID (only PIDs this tool launched)."""
    try:
        proc = subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                              timeout=30,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def kill_recorded():
    """Kill the Hwp.exe this run launched (timeout or failed quit), if still running."""
    for pid in list(RUN["pids"]):
        running = running_hwp_pids() or []
        if pid in running and kill_pid(pid):
            print(f"KILLED Hwp.exe {pid} (launched by this run)", file=sys.__stdout__,
                  flush=True)
        save_registry([p for p in load_registry() if p != pid])
        RUN["pids"].remove(pid)


def kill_stale():
    """--kill-stale: end Hwp.exe processes earlier runs launched and left behind."""
    running = running_hwp_pids()
    if running is None:
        print("NOTE: --kill-stale: cannot list Hwp.exe processes here")
        return
    registry = load_registry()
    for pid in stale_pids(registry, running):
        if kill_pid(pid):
            print(f"KILLED stale Hwp.exe {pid}")
        else:
            print(f"WARN: could not end stale Hwp.exe {pid}")
    # Forget PIDs that are no longer running (they may be reused by other programs).
    save_registry([pid for pid in registry if pid in (running_hwp_pids() or [])])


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
    progress("launch")
    before = running_hwp_pids()
    if before:
        print("NOTE: Hwp.exe already running before launch (PIDs "
              + ", ".join(map(str, before)) + "); left untouched")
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
    record_launch(before)
    hwp.hwp.SetMessageBoxMode(0x2FFF1)
    if not register_security_module(hwp):
        if not visible:
            quit_hangul(hwp)
            raise ComError("security module registration failed; rerun with --visible "
                           "and click 접근 허용 when Hangul asks")
        print("WARN: security module registration failed; "
              "click 접근 허용 when Hangul asks")
    return hwp


def record_launch(before):
    """Remember the PID of the Hwp.exe just started (after - before).

    Only an unambiguous single new PID is recorded, so a Hwp.exe started at the
    same moment by someone else is never taken for ours.
    """
    after = running_hwp_pids()
    if before is None or after is None:
        return
    new = sorted(set(after) - set(before))
    if len(new) == 1:
        RUN["pids"].append(new[0])
        save_registry(load_registry() + new)
    elif new:
        print(f"NOTE: several new Hwp.exe processes ({', '.join(map(str, new))}); "
              "none recorded, none will be killed")


def forget_launch(wait=10):
    """After a clean quit: wait for our Hwp.exe to exit, then drop it from the registry."""
    deadline = time.monotonic() + wait
    for pid in list(RUN["pids"]):
        while pid in (running_hwp_pids() or []) and time.monotonic() < deadline:
            time.sleep(0.5)
        if pid in (running_hwp_pids() or []):
            continue  # still running: kill_recorded() handles it
        save_registry([p for p in load_registry() if p != pid])
        RUN["pids"].remove(pid)


def quit_hangul(hwp, timeout=10):
    """Discard the open document and quit, on a dedicated COM thread.

    True when Hangul confirmed the quit within `timeout` seconds.
    """
    progress("quit")
    done = []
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
                done.append(True)
            finally:
                pythoncom.CoUninitialize()

        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        thread.join(timeout)
        if thread.is_alive():
            print(f"WARN: Hangul did not quit within {timeout}s; a popup is probably "
                  "waiting" + ("; ending the Hwp.exe this run started" if RUN["pids"] else
                               ". Click 확인 or end Hwp.exe in Task Manager"))
    except Exception as exc:
        print(f"WARN: could not quit Hangul cleanly ({exc}); "
              "end Hwp.exe in Task Manager if it is still running")
    return bool(done)


def start_watchdog(seconds):
    """Exit with code 3 if Hangul blocks (usually on a hidden dialog)."""
    def fire():
        print(f"TIMEOUT: Hangul did not finish within {seconds}s. Either the file needs "
              "longer (rerun with a larger --timeout, for example --timeout 1200), or a "
              "dialog is waiting (password, recovery, 접근 허용; rerun with --visible to "
              "see it).", file=sys.__stdout__, flush=True)
        try:
            kill_recorded()  # only the Hwp.exe this run started
            if RUN["pids"] or not RUN.get("tracked"):
                print("A hidden Hwp.exe may still be running: end it in Task Manager "
                      "(or rerun with --kill-stale)", file=sys.__stdout__, flush=True)
            line = result_line(3)
            print(line, file=sys.__stdout__, flush=True)
            if RUN["log"]:
                with contextlib.suppress(Exception):
                    RUN["log"].write(line + "\n")
                    RUN["log"].flush()
            write_done_file(RUN["done_file"], line)
        finally:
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
    heartbeat = start_heartbeat()
    try:
        hwp = launch(visible)
        RUN["tracked"] = bool(RUN["pids"])
        try:
            yield hwp
        finally:
            if quit_hangul(hwp):
                forget_launch()
            kill_recorded()
    finally:
        heartbeat.set()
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
    progress(f"open {path.name}")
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
    progress(f"export {fmt} {path.name}")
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


def snapshot(hwp, path, temp_hwpx, fields=False, pages=False, page_range=None):
    """Open path from disk and read it back through a fresh HWPX export.

    pages=True adds `page_rows` (all pages, or page_range=(first, last)).
    """
    open_document(hwp, path, edit=False)
    state = {"pages": page_count(hwp),
             "fields": read_fields(hwp) if fields else {}}
    if pages:
        progress("pages")
        state["page_rows"] = page_rows(hwp, state["pages"] or 0, page_range)
    export(hwp, temp_hwpx, "HWPX")
    state.update(read_package(temp_hwpx))
    if pages:
        exclude = margin_texts(state["roots"])
        for row in state["page_rows"]:
            row["first"] = first_body_line(row.pop("lines"), exclude)
    return state


def margin_texts(roots):
    """Lines of header and footer text (they repeat at the top/bottom of pages)."""
    lines = set()
    for label, text, _ in chk.entries(roots, "\n"):
        if label.endswith(" header") or label.endswith(" footer"):
            lines.update(line.strip() for line in text.split("\n") if line.strip())
    return lines


def page_rows(hwp, count, page_range=None):
    """Per page, as Hangul lays the document out: text lines and character count.

    GetPageText returns the page's body text first, then the text of its
    tables and text boxes (header/footer text may come first; snapshot()
    removes it when it picks the page's first line). Each row carries `page`
    (from 1), `lines`, and `chars`; `first` is set to lines[0] here.
    """
    first, last = page_range or (1, count)
    rows = []
    for number in range(first, min(last, count) + 1):
        text = hwp.hwp.GetPageText(pgno=number - 1, option=0xFFFFFFFF) or ""
        lines = [line.strip() for line in text.replace("\r", "\n").split("\n")
                 if line.strip()]
        rows.append({"page": number, "lines": lines, "first": lines[0] if lines else "",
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
    if not out.parent.is_dir():
        raise ComError(f"output folder does not exist: {out.parent} "
                       "(create it first, or give another --out)")
    candidate = out.with_name(out.stem + "_checking" + out.suffix)
    if candidate.exists():
        raise ComError(f"{candidate} already exists; move or delete it and rerun")
    args.candidate = candidate
    return src, out, candidate


def publish(candidate, out, problems, summary, notes=(), pages=None):
    """Replace out with the verified candidate, or report the problems (exit 1).

    pages: the output's page count, reported on the RESULT line.
    """
    progress("verify")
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
    RUN["out"], RUN["pages"] = str(out), pages
    print(f"OK {summary}; verified; saved {out}")
    return 0


def guard(args, before, after):
    """--expect-pages problems (the value was validated before Hangul started)."""
    return page_guard(getattr(args, "expect_pages", None), before, after)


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
    if sys.platform != "win32":
        print("Hwp.exe running: n/a (not Windows)")
    else:
        running = running_hwp_pids()
        if running is None:
            print("Hwp.exe running: unknown (tasklist failed)")
        else:
            print("Hwp.exe running: " + (", ".join(map(str, running)) or "none"))
            stale = stale_pids(load_registry(), running)
            if stale:
                print("NOTE: left behind by earlier runs: " + ", ".join(map(str, stale))
                      + " (any command with --kill-stale ends them)")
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
    RUN["pages"] = state["pages"]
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
        lines = chk.structure_lines(state["roots"])
        if args.merge_cells:
            lines = merge_cell_lines(lines)
        print("\n".join(lines))
    return 0


def few_characters(rows):
    median, sparse = sparse_pages(rows)
    return [f"page {rows[index].get('page', index + 1)} has few characters "
            f"({rows[index]['chars']}; the median page has {median}); it starts "
            f"{rows[index]['first'][:30]!r}"
            for index in sparse]


def cmd_pages(args):
    src = existing(args.file)
    page_range = parse_page_range(args.range) if args.range else None
    with workspace() as run_dir, \
            hwp_session(args.visible, session_timeout(args, src)) as hwp:
        state = snapshot(hwp, src, run_dir / "pages.hwpx", pages=True, page_range=page_range)
    RUN["pages"] = state["pages"]
    if page_range and state["pages"] is not None and page_range[0] > state["pages"]:
        raise ComError(f"--range {args.range}: {src.name} has {state['pages']} page(s)")
    if args.tsv:
        for row in state["page_rows"]:
            first = " ".join(row["first"].split("\t"))
            print(f"{row['page']}\t{row['chars']}\t{first}")
        return 0
    print(f"file: {src}")
    print(f"pages: {state['pages'] if state['pages'] is not None else 'unknown'}")
    for row in state["page_rows"]:
        print(f"page {row['page']}: {row['chars']} chars | {row['first'][:60]}")
    for line in few_characters(state["page_rows"]):
        print("NOTE:", line)
    print("\n".join(chk.break_lines(chk.forced_breaks(state["roots"])))
          or "forced breaks: none")
    return 0


# --- page images -----------------------------------------------------------

def render_page(hwp, number, dpi, run_dir, clip=None):
    """(width, height, rows) of page `number` (from 1) of the open document.

    Uses the raw COM call CreatePageImage(Path, pgno, resolution, depth, Format).
    pgno is 0-based there: pyhwpx's create_page_image(pgno=1) passes pgno=0 for
    the first page (pyhwpx/core.py). LIVE-CHECK on the installed Hangul: render
    --page 1 of a document whose pages differ and compare with the window.
    """
    import imgutil

    progress(f"render page {number}")
    bmp = Path(run_dir) / f"page_{number}_{dpi}.bmp"
    if bmp.exists():
        bmp.unlink()
    hwp.hwp.CreatePageImage(Path=str(bmp), pgno=number - 1, resolution=int(dpi),
                            depth=24, Format="bmp")
    if not bmp.is_file() or bmp.stat().st_size == 0:
        raise ComError(f"Hangul did not write an image of page {number}")
    data = bmp.read_bytes()
    retry_file(bmp.unlink)
    try:
        image = imgutil.read_bmp(data)
        if clip:
            box = tuple(imgutil.mm_to_px(value, dpi) for value in clip)
            image = imgutil.crop(*image, box)
    except ValueError as exc:
        raise ComError(f"page {number} image: {exc} (--clip is in mm from the page's "
                       "top-left corner)")
    return image


def save_png(image, path):
    import imgutil

    path = Path(path)
    temp = path.with_name(path.stem + "_writing.png")
    temp.write_bytes(imgutil.write_png(*image))
    if not retry_file(lambda: os.replace(temp, path)):
        raise ComError(f"could not write {path}; it is locked")


def cmd_render(args):
    src = existing(args.file)
    first, last = parse_page_range(args.pages or args.page)
    if args.out and last > first:
        raise ComError("--out takes one page; use --outdir DIR for a page range")
    clip = parse_clip(args.clip) if args.clip else None
    if args.out:
        targets = [Path(args.out).resolve()]
        if targets[0].suffix.lower() != ".png":
            raise ComError("render writes PNG files; give --out NAME.png")
        targets[0].parent.mkdir(parents=True, exist_ok=True)
    else:
        outdir = Path(args.outdir).resolve()
        outdir.mkdir(parents=True, exist_ok=True)
        targets = [outdir / f"{src.stem}_p{number}.png" for number in range(first, last + 1)]
    with workspace() as run_dir, \
            hwp_session(args.visible, session_timeout(args, src)) as hwp:
        open_document(hwp, src, edit=False)
        count = page_count(hwp)
        if count is not None and last > count:
            raise ComError(f"{src.name} has {count} page(s); cannot render page {last}")
        for number, target in zip(range(first, last + 1), targets):
            image = render_page(hwp, number, args.dpi, run_dir, clip)
            save_png(image, target)
            print(f"RENDER page {number} -> {target} ({image[0]}x{image[1]} px, "
                  f"{args.dpi} dpi)")
    RUN["pages"] = count
    RUN["out"] = str(targets[0] if args.out else Path(args.outdir).resolve())
    return 0


def render_changed(hwp, run_dir, outdir, docs, pages, dpi):
    """PNGs of `pages` of both documents and a before | after contact sheet."""
    import imgutil

    outdir = Path(outdir).resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    blank = (1, 1, [b"\xff\xff\xff"])
    images = {}
    for side, path, count in docs:
        open_document(hwp, path, edit=False)
        for number in pages:
            if count is not None and number > count:
                images[side, number] = blank
                continue
            image = render_page(hwp, number, dpi, run_dir)
            target = outdir / f"{side}_p{number}.png"
            save_png(image, target)
            print(f"RENDER {side} page {number} -> {target}")
            images[side, number] = image
    sheet = imgutil.contact_sheet([images[side, number] for number in pages
                                   for side in ("before", "after")], columns=2)
    target = outdir / "contact_sheet.png"
    save_png(sheet, target)
    print(f"RENDER contact sheet (before | after, pages {', '.join(map(str, pages))}) "
          f"-> {target}")


def cmd_layout_diff(args):
    old, new = existing(args.before), existing(args.after)
    with workspace() as run_dir, \
            hwp_session(args.visible, session_timeout(args, old, new)) as hwp:
        before = snapshot(hwp, old, run_dir / "before.hwpx", pages=True)
        after = snapshot(hwp, new, run_dir / "after.hwpx", pages=True)
        rows_a, rows_b = before["page_rows"], after["page_rows"]
        divergence = first_divergence(rows_a, rows_b, raw=args.raw)
        render = []
        if args.render_changed and divergence[0] is not None:
            key = (lambda s: s) if args.raw else normalize_line
            render = [number for number in range(divergence[0],
                                                  max(len(rows_a), len(rows_b)) + 1)
                      if number > len(rows_a) or number > len(rows_b)
                      or key(rows_a[number - 1]["first"]) != key(rows_b[number - 1]["first"])]
            render = render[:max(1, args.render_limit)]
            render_changed(hwp, run_dir, args.render_changed,
                           (("before", old, before["pages"]), ("after", new, after["pages"])),
                           render, args.render_dpi)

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
    RUN["pages"] = after["pages"]
    print(f"pages: {before['pages']}" + (" (same)" if same_pages else f" -> {after['pages']}"))
    if divergence[0] is None:
        print("FIRST-DIVERGENCE none")
    else:
        print(f"FIRST-DIVERGENCE page={divergence[0]} before={divergence[1]!r} "
              f"after={divergence[2]!r}")
    text = chk.diff_lines(before["roots"], after["roots"])
    breaks = chk.break_diff_lines(before["roots"], after["roots"])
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
    if args.render_changed and not render:
        print("RENDER none (every page starts the same)")
    return 0 if same_pages and not (text or breaks or starts) else 1


# --- convert ---------------------------------------------------------------

# Candidate names for the print-to-PDF route with a custom page range. Hangul
# converts these names to its own codes (PrintRange()/PrintDevice()).
# Verified live on Hangul 9.6.1.11564: PrintToPDF (and Print) with
# Device=PrintDevice("PDF") (3), Range=PrintRange("Custom") (4), RangeCustom
# "A-B" and the item `filename` (lower case; the generated COM wrapper is
# case-sensitive, `FileName` does not exist) writes exactly pages A..B with no
# dialog. Nothing is printed unless the device was switched to PDF and a file
# name set.
PDF_PRINT_ACTIONS = ("PrintToPDF", "Print")
PDF_RANGE_NAMES = ("Custom", "PageCustom", "Range")
PDF_DEVICE_NAMES = ("PDF", "Pdf")


def export_pdf_range(hwp, path, first, last):
    """Print pages first..last of the open document to a PDF file.

    Raises ComError (exit 2) when this Hangul version does not accept the
    settings; it never falls back to exporting every page.
    """
    path = Path(path).resolve()
    progress(f"export PDF pages {first}-{last} {path.name}")
    if path.exists():
        path.unlink()
    raw, errors = hwp.hwp, []
    for action in PDF_PRINT_ACTIONS:
        try:
            pset = raw.HParameterSet.HPrint
            raw.HAction.GetDefault(action, pset.HSet)
            device = range_code = None
            for name in PDF_DEVICE_NAMES:
                with contextlib.suppress(Exception):
                    device = raw.PrintDevice(name)
                    break
            for name in PDF_RANGE_NAMES:
                with contextlib.suppress(Exception):
                    range_code = raw.PrintRange(name)
                    break
            if device is None or range_code is None:
                errors.append(f"{action}: PDF device or custom range not known")
                continue
            pset.Device = device
            pset.Range = range_code
            pset.RangeCustom = f"{first}-{last}"
            pset.filename = str(path)
            raw.HAction.Execute(action, pset.HSet)
        except Exception as exc:
            errors.append(f"{action}: {type(exc).__name__}: {exc}")
            continue
        for _ in range(20):  # the PDF printer may finish the file a moment later
            if path.is_file() and path.stat().st_size:
                return
            time.sleep(0.5)
        errors.append(f"{action}: no file written")
    raise ComError("this Hangul version did not export a page range to PDF ("
                   + "; ".join(errors) + "); convert without --pages to export every "
                   "page, or print the range from Hangul")


def convert_one(hwp, run_dir, src, candidate, fmt, args, tag=""):
    """Write src as fmt to candidate and check it -> (problems, notes, pages before, after)."""
    problems, notes = [], []
    if fmt == "PDF":
        open_document(hwp, src, edit=False)
        before_pages = page_count(hwp)
        if args.pages:
            first, last = parse_page_range(args.pages)
            if before_pages is not None and last > before_pages:
                raise ComError(f"--pages {args.pages}: {src.name} has {before_pages} page(s)")
            export_pdf_range(hwp, candidate, first, last)
            expected = last - first + 1
        else:
            export(hwp, candidate, fmt)
            expected = before_pages
        with open(candidate, "rb") as fh:
            data = fh.read()
        after_pages = None
        if not data.startswith(b"%PDF-"):
            problems.append("output is not a PDF file")
        else:
            after_pages = pdf_page_count(data)
            if after_pages is None:
                notes.append("could not count the PDF's pages; Hangul's layout count is used")
                after_pages = expected
            elif args.pages and after_pages != expected:
                problems.append(f"PDF has {after_pages} page(s), expected {expected} "
                                f"(--pages {args.pages}); the range was not applied")
    else:
        before = snapshot(hwp, src, run_dir / f"{tag}before.hwpx")
        open_document(hwp, src, edit=False)
        export(hwp, candidate, fmt)
        progress("reopen")
        after = snapshot(hwp, candidate, run_dir / f"{tag}after.hwpx")
        before_pages, after_pages = before["pages"], after["pages"]
        problems += chk.compare_tables(before["tables"], after["tables"])
        if before["text"] != after["text"]:
            problems.append("text changed: " + first_difference(before["text"], after["text"]))
        problems += break_problems(before["breaks"], after["breaks"])
        if fmt == "HWPX":
            problems += chk.check_manifest(str(candidate))
        notes = page_note(before_pages, after_pages)
    problems += guard(args, before_pages, after_pages)
    return problems, notes, before_pages, after_pages


def convert_jobs(args):
    """[(src, out, candidate)] for convert, validated before Hangul starts."""
    files = list(args.file)
    if args.out and args.outdir:
        raise ComError("give --out (one file) or --outdir DIR --to FORMAT, not both")
    if not args.out and not args.outdir:
        raise ComError("give --out OUT (one file) or --outdir DIR --to hwp|hwpx|pdf")
    if args.out:
        if len(files) > 1:
            raise ComError(f"--out takes one file; for {len(files)} files use "
                           "--outdir DIR --to hwp|hwpx|pdf")
        if args.to:
            raise ComError("--to goes with --outdir; with --out the extension sets the format")
        args.file = files[0]
        out_suffix = Path(args.out).suffix.lower()
    else:
        if not args.to:
            raise ComError("--outdir needs --to hwp|hwpx|pdf")
        out_suffix = "." + args.to
    if args.pages and out_suffix != ".pdf":
        raise ComError("--pages A-B selects pages of a PDF export; the output must be .pdf")
    if args.pages:
        parse_page_range(args.pages)
    if args.out:
        return [resolve_paths(args)]
    outdir = Path(args.outdir).resolve()
    jobs, seen = [], {}
    for name in files:
        src = Path(name).resolve()
        if not src.is_file():
            raise ComError(f"source not found: {src}")
        if src.suffix.lower() not in (".hwp", ".hwpx"):
            raise ComError(f"unsupported source type {src.suffix!r} ({src.name}; "
                           "need .hwp or .hwpx)")
        out = outdir / (src.stem + out_suffix)
        if out == src:
            raise ComError(f"{out} would overwrite its source; choose another --outdir")
        if out in seen:
            raise ComError(f"{seen[out].name} and {src.name} would both be written to {out}")
        if out in {Path(item).resolve() for item in files}:
            raise ComError(f"{out} would overwrite another source; choose another --outdir")
        seen[out] = src
        candidate = out.with_name(out.stem + "_checking" + out.suffix)
        if candidate.exists():
            raise ComError(f"{candidate} already exists; move or delete it and rerun")
        jobs.append((src, out, candidate))
    return jobs


def cmd_convert(args):
    jobs = convert_jobs(args)
    if args.out:
        src, out, candidate = jobs[0]
        fmt = FORMATS[out.suffix.lower()]
        with workspace() as run_dir, \
                hwp_session(args.visible, session_timeout(args, src)) as hwp:
            problems, notes, _, pages = convert_one(hwp, run_dir, src, candidate, fmt, args)
        summary = f"convert {src.name} -> {fmt}"
        if args.pages:
            summary += f" pages {args.pages}"
        if pages is not None:
            summary += f" ({pages} page(s))"
        return publish(candidate, out, problems, summary, notes, pages)
    outdir = Path(args.outdir).resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    fmt = FORMATS["." + args.to]
    args.candidates = [candidate for _, _, candidate in jobs]
    failed = 0
    with workspace() as run_dir, \
            hwp_session(args.visible, session_timeout(args, *(src for src, _, _ in jobs))) as hwp:
        for index, (src, out, candidate) in enumerate(jobs):
            progress(f"convert {index + 1}/{len(jobs)} {src.name}")
            before = after = None
            try:
                problems, notes, before, after = convert_one(
                    hwp, run_dir, src, candidate, fmt, args, tag=f"{index}_")
            except Exception as exc:  # one bad file must not stop the batch
                problems, notes = [str(exc) if isinstance(exc, ComError)
                                   else f"{type(exc).__name__}: {exc}"], []
            for note in notes:
                print(f"NOTE: {src.name}: {note}")
            for problem in problems:
                print(f"PROBLEM: {src.name}: {problem}")
            if not problems and not retry_file(lambda: os.replace(candidate, out)):
                problems = [f"{out.name} is locked"]
            if problems:
                failed += 1
                if candidate.exists():
                    retry_file(candidate.unlink)
            status = "OK" if not problems else "FAIL " + problems[0]
            print(f"CONVERT {src} -> {out} pages {before if before is not None else '-'} -> "
                  f"{after if after is not None else '-'} {status}", flush=True)
    print(f"convert: {len(jobs) - failed} of {len(jobs)} file(s) OK"
          + (f", {failed} failed (their outputs left untouched)" if failed else ""))
    if not failed:
        RUN["out"] = str(outdir)
    return 1 if failed else 0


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


def pair_columns(path):
    """Most tab-separated columns on any non-blank line of a --pairs file (0 if unreadable)."""
    try:
        with open(path, encoding="utf-8-sig", newline="") as fh:
            lines = fh.read().split("\n")
    except (OSError, UnicodeDecodeError):
        return 0  # read_pairs reports it
    return max((len(line.rstrip("\r").split("\t")) for line in lines
                if line.strip()), default=0)


def cmd_replace(args):
    positional = any(getattr(args, name) is not None
                     for name in ("cell", "anchor", "nth", "after"))
    if args.pairs:
        if args.old is not None or positional or args.move:
            raise ComError("--pairs takes the place of OLD NEW and of the position options")
        if pair_columns(args.pairs) > 2:
            # COUNT/SCOPE columns: guarded batch through the XML route
            if args.skip_missing:
                raise ComError("--skip-missing does not apply to a --pairs file with COUNT "
                               "or SCOPE columns (every line's COUNT is checked)")
            _, problems = hwpx_edit.read_pairs(args.pairs)
            if problems:
                raise ComError(f"{args.pairs}: " + "; ".join(problems))
            return cmd_xml(args, "replace-batch")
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
    problems += guard(args, before["pages"], after["pages"])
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
    return publish(candidate, out, problems, summary, notes, after["pages"])


def cmd_xml(args, cmd=None):
    """Edit Hangul's HWPX export with hwpx_edit.py; Hangul saves and rereads it.

    cmd: the hwpx_edit command to run (default args.cmd; `replace --pairs` with
    COUNT/SCOPE columns runs `replace-batch`).
    """
    cmd = cmd or args.cmd
    src, out, candidate = resolve_paths(args, "_edited")
    if out.suffix.lower() == ".pdf":
        raise ComError(f"{cmd} writes .hwp or .hwpx; convert the result to PDF afterwards")
    with workspace() as run_dir, \
            hwp_session(args.visible, session_timeout(args, src)) as hwp:
        before = snapshot(hwp, src, run_dir / "before.hwpx", fields=True)
        edited, log = run_dir / "edited.hwpx", io.StringIO()
        job = copy.copy(args)
        job.cmd = cmd
        job.file, job.out, job.in_place = str(run_dir / "before.hwpx"), str(edited), False
        try:
            with contextlib.redirect_stdout(log):
                code = hwpx_edit.run(job)
        except hwpx_edit.EditError as exc:
            raise ComError(f"{exc} (paragraph numbers, cells, and occurrences as "
                           f"`hwp_com.py info {src.name} --structure` shows them)")
        lines = log.getvalue().strip().splitlines()
        progress("edit (hwpx_edit)")
        if code or not edited.is_file():
            # A failed check of the XML edit, or nothing to change.
            print("\n".join(line for line in lines if not line.startswith("FAIL ")))
            if code == 1:
                print(f"FAIL verification of the XML edit; {out} left untouched")
            elif code:
                print(f"nothing written; {out} left untouched")
            return code
        expected = read_package(edited)
        progress("reopen")
        open_document(hwp, edited)
        export(hwp, candidate, FORMATS[out.suffix.lower()])
        after = snapshot(hwp, candidate, run_dir / "after.hwpx", fields=True)
    # The saved file, as Hangul reads it back, must hold exactly the edit.
    problems = chk.compare_tables(expected["tables"], after["tables"])
    if expected["text"] != after["text"]:
        problems.append("text differs from the edit: "
                        + first_difference(expected["text"], after["text"]))
    problems += break_problems(expected["breaks"], after["breaks"])
    if cmd == "width" and args.table < len(after["tables"]):
        want, got = (state["tables"][args.table]["width"] for state in (expected, after))
        if abs(want - got) > hwpx_edit.WIDTH_TOL:
            problems.append(f"table {args.table} width: expected {want} HU, got {got} HU")
    had, have = field_names(before["fields"]), field_names(after["fields"])
    if have - had or (had - have and cmd not in ("delete-range", "delete-row")):
        problems.append(f"field list changed: {list(before['fields'])} "
                        f"-> {list(after['fields'])}")
    problems += guard(args, before["pages"], after["pages"])
    summary = next(line for line in lines if line.startswith("OK "))
    summary = summary[3:].split("; verified; saved ")[0]
    # hwpx_edit's own report (PAIR, RESYNC, OBJECTS, ... lines), NOTEs below
    for line in lines:
        if not line.startswith(("OK ", "NOTE: ")):
            print(line)
    notes = [line[6:] for line in lines if line.startswith("NOTE: ")]
    notes.append("the edit was made in an HWPX copy exported by Hangul, which Hangul "
                 f"then reopened and saved as {out.suffix.lower()}")
    return publish(candidate, out, problems, summary,
                   notes + page_note(before["pages"], after["pages"]), after["pages"])


def rebuild_paths(args):
    """Validate rebuild's arguments (no Hangul): (original, edited, allow)."""
    edited = Path(args.edited).resolve()
    if edited.suffix.lower() != ".hwpx":
        raise ComError(f"rebuild: EDITED must be an .hwpx file (the HWPX another tool "
                       f"edited), not {edited.name!r}")
    try:
        allow = chk.parse_allow(args.allow)
    except ValueError as exc:
        raise ComError(str(exc))
    if args.max_changed is not None and args.max_changed < 0:
        raise ComError("--max-changed must be 0 or more")
    if Path(args.out).suffix.lower() not in (".hwp", ".hwpx"):
        raise ComError(f"rebuild writes .hwp or .hwpx, not {Path(args.out).suffix!r}")
    if not edited.is_file():
        raise ComError(f"EDITED not found: {edited}")
    original = Path(args.file).resolve()
    if not original.is_file():
        raise ComError(f"ORIGINAL not found: {original}")
    return original, edited, allow


def cmd_rebuild(args):
    """Let Hangul save an externally edited HWPX; check nothing was lost.

    (a) the package Hangul saves must hold exactly what EDITED holds (text,
    tables, forced breaks, object inventory); (b) ORIGINAL vs the saved file
    must pass verify-edit (--allow, --max-changed); plus --expect-pages.
    """
    original, edited, allow = rebuild_paths(args)
    args.in_place = False
    src, out, candidate = resolve_paths(args)
    fmt = FORMATS[out.suffix.lower()]
    with workspace() as run_dir:
        with hwp_session(args.visible, session_timeout(args, original, edited)) as hwp:
            before = snapshot(hwp, original, run_dir / "original.hwpx")
            progress("rebuild")
            open_document(hwp, edited)
            export(hwp, candidate, fmt)
            after = snapshot(hwp, candidate, run_dir / "candidate.hwpx")
        progress("verify")
        problems = ["Hangul changed the edit: " + problem for problem in
                    chk.identical_problems(str(edited), str(run_dir / "candidate.hwpx"))]
        print("REBUILD candidate vs EDITED: "
              + ("identical" if not problems else f"{len(problems)} difference(s)"))
        report = chk.verify_edit(str(run_dir / "original.hwpx"),
                                 str(run_dir / "candidate.hwpx"), allow, args.max_changed)
    for line in report["lines"]:
        if not line.startswith("PROBLEM: "):
            print(line)
    print("VERIFY-EDIT " + report["result"][len("RESULT "):])
    problems += report["problems"]
    if args.max_changed is not None and report["changed"] > args.max_changed:
        problems.append(f"{report['changed']} paragraph(s) changed, more than "
                        f"--max-changed {args.max_changed}")
    problems += guard(args, before["pages"], after["pages"])
    summary = (f"rebuild {edited.name} -> {fmt} ({report['changed']} paragraph(s) changed "
               f"against {original.name})")
    return publish(candidate, out, problems, summary,
                   page_note(before["pages"], after["pages"]), after["pages"])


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
    problems += guard(args, before["pages"], after["pages"])
    filled = [f"{key}={value!r}" for key, value in field_targets.items()]
    filled += [f"table {t['table']} cell ({t['row']},{t['col']})"
               + (f" [{t['label']}]" if t["label"] else "") + f"={t['value']!r}"
               for t in cell_targets]
    return publish(candidate, out, problems, "fill " + ", ".join(filled),
                   notes + page_note(before["pages"], after["pages"]), after["pages"])


def insert_sample_pictures(hwp, folder):
    """Two small pictures of different colours in the current paragraph, then a
    new paragraph. Two BinData entries let the rebuild step catch a check that
    compares BinData by entry name (Hangul renumbers entries when it saves)."""
    import imgutil
    for name, rgb in (("selftest_red.png", (200, 30, 30)), ("selftest_blue.png", (30, 30, 200))):
        png = Path(folder) / name
        png.write_bytes(imgutil.write_png(8, 8, [bytes(rgb) * 8] * 8))
        hwp.hwp.InsertPicture(Path=str(png), Embedded=True, sizeoption=0)
    hwp.HAction.Run("BreakPara")


def build_sample(hwp, path):
    """Create a small document (paragraph, 3x3 table, two small pictures, click-here
    field) and save it."""
    steps = (
        ("paragraph", lambda: (hwp.insert_text("hwp-control selftest Draft 가나다"),
                               hwp.HAction.Run("BreakPara"))),
        ("table", lambda: (hwp.create_table(3, 3), hwp.insert_text("Draft"),
                           hwp.HAction.Run("MoveDocEnd"), hwp.HAction.Run("BreakPara"))),
        ("pictures", lambda: insert_sample_pictures(hwp, Path(path).parent)),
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
    second, batch_dir = work / "sample2.hwp", work / "batch"
    shutil.copyfile(sample, second)
    step("convert --batch", com,
         ["convert", sample, second, "--outdir", batch_dir, "--to", "hwpx"],
         lambda out: "convert: 2 of 2 file(s) OK" in out
         and (batch_dir / "sample.hwpx").is_file() and (batch_dir / "sample2.hwpx").is_file())
    step("convert --expect-pages same", com,
         ["convert", sample, "--out", work / "same.hwp", "--expect-pages", "same"])
    step("expect-pages guard fails", com,
         ["convert", sample, "--out", work / "guard.hwp", "--expect-pages", "99"],
         lambda out: "page count" in out and not (work / "guard.hwp").exists(), expect=1)
    done_file = work / "done.txt"
    step("done-file", com, ["info", sample, "--done-file", done_file],
         lambda out: done_file.is_file()
         and done_file.read_text(encoding="utf-8").strip() == out.strip().splitlines()[-1]
         and done_file.read_text(encoding="utf-8").startswith("RESULT OK info exit=0"))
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
        pictures = chk.object_inventory(str(as_hwpx))["bindata"]
        print(f"sample.hwpx: {text.count('Draft')} x 'Draft', {len(tables)} table(s), "
              f"table 0 width {tables[0]['width'] if tables else 'n/a'} HU, "
              f"{pictures} BinData entr(ies)")

        def rebuilt_with_pictures(out):
            if pictures < 2:
                print(f"the sample holds {pictures} BinData entr(ies); this step needs the "
                      "two sample pictures (see 'sample: could not add pictures' above)")
            return "VERIFY-EDIT OK" in out and pictures >= 2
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
            step("rebuild", com,
                 ["rebuild", as_hwpx, cell, "--out", work / "rebuilt.hwp",
                  "--max-changed", "1"],
                 rebuilt_with_pictures)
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
    counted = work / "counted.tsv"
    counted.write_text("Draft\tFinal\t2\tall\n가나다\t라마바\t1\n", encoding="utf-8")
    step("replace --pairs counts (hwp)", com,
         ["replace", sample, "--pairs", counted, "--out", work / "counted.hwp"],
         lambda out: "PAIR 1: 2 x 'Draft' -> 'Final'" in out)
    step("set-cell (hwp)", com,
         ["set-cell", sample, "0:0:0", "Final", "--expect", "Draft",
          "--out", work / "setcell.hwp"],
         lambda out: "set-cell" in out and "'Draft' -> 'Final'" in out)
    step("delete-row (hwp)", com,
         ["delete-row", sample, "--table", "0", "--row", "2",
          "--out", work / "delrow.hwp"],
         lambda out: "delete-row table 0" in out)
    step("col-width (hwp)", com,
         ["col-width", sample, "--table", "0", "--col", "0", "--mm", "30",
          "--take-from", "1", "--out", work / "colwidth.hwp"],
         lambda out: "col-width table 0" in out)
    step("cell-margin (hwp)", com,
         ["cell-margin", sample, "--table", "0", "--left", "200", "--right", "200",
          "--out", work / "margin.hwp"],
         lambda out: "cell-margin table 0" in out)
    step("insert-before (hwp)", com,
         ["insert-before", sample, "@2", "앞 문단", "--out", work / "before.hwp"],
         lambda out: "paragraph(s) before" in out)
    step("renumber (hwp)", com,
         ["renumber", sample, "--restart", "@0", "--type", "TABLE",
          "--out", work / "renumber.hwp"],
         lambda out: "RESTART" in out and "numbering restarts at 1" in out)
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
        step("convert pdf --pages", com,
             ["convert", added, "--out", work / "page1.pdf", "--pages", "1-1"],
             lambda out: (work / "page1.pdf").is_file())
        step("pages --range --tsv", com, ["pages", added, "--range", "2-2", "--tsv"],
             lambda out: any(line.startswith("2\t") and "새 문단" in line
                             for line in out.splitlines()))
        step("layout-diff first divergence", com, ["layout-diff", sample, added],
             lambda out: "FIRST-DIVERGENCE page=2" in out, expect=1)
        png = work / "page1.png"
        step("render page", com, ["render", added, "--page", "1", "--out", png],
             lambda out: png.is_file() and png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n")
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
        for item in work.iterdir():  # files, and folders such as --outdir batch
            retry_file(lambda item=item: shutil.rmtree(item) if item.is_dir()
                       else item.unlink())
        with contextlib.suppress(OSError):
            retry_file(work.rmdir)
        if work.exists():
            print(f"NOTE: could not remove {work}; delete it by hand")
    print(f"SELFTEST: {passed}/{len(results)} passed"
          + (f"; failed: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


def add_expect_pages(cmd):
    """--expect-pages for a command that writes a document (one line per command)."""
    cmd.add_argument("--expect-pages", metavar="N|same",
                     help="fail verification (exit 1, output untouched) unless the result "
                          "has N pages, or as many pages as the source with 'same'")


def xml_route(cmd):
    """Route a hwpx_edit command through cmd_xml (Hangul exports, edits, saves)."""
    add_expect_pages(cmd)
    cmd.set_defaults(func=cmd_xml)


def build_parser():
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
    common.add_argument("--done-file", metavar="PATH",
                        help="when the command ends (also on failure or timeout), write the "
                             "final RESULT line to PATH (atomically)")
    common.add_argument("--log", metavar="PATH", help="also write all output to PATH")
    common.add_argument("--quiet", action="store_true",
                        help="no PROGRESS lines on stderr")
    common.add_argument("--kill-stale", action="store_true",
                        help="first end Hwp.exe processes that earlier runs of this tool "
                             "started and left behind (never any other Hwp.exe)")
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
    cmd.add_argument("--merge-cells", action="store_true",
                     help="with --structure: print a table cell's paragraphs on one line, "
                          "joined with ' | '")
    cmd.add_argument("--breaks", action="store_true", help="also list forced page breaks")
    cmd.add_argument("--find", metavar="TEXT", help="also number the occurrences of TEXT")
    cmd.set_defaults(func=cmd_info)
    cmd = sub.add_parser("pages", parents=[common],
                         help="first line and character count of every page")
    cmd.add_argument("file")
    cmd.add_argument("--range", metavar="A-B", help="only pages A to B (from 1)")
    cmd.add_argument("--tsv", action="store_true",
                     help="print PAGE<TAB>CHARS<TAB>FIRST LINE per page, nothing else")
    cmd.set_defaults(func=cmd_pages)
    cmd = sub.add_parser("layout-diff", parents=[common],
                         help="compare pages, text, and forced breaks of two files")
    cmd.add_argument("before")
    cmd.add_argument("after")
    cmd.add_argument("--limit", type=int, default=40,
                     help="lines shown per list (default 40; 0 = all)")
    cmd.add_argument("--raw", action="store_true",
                     help="FIRST-DIVERGENCE compares page starts exactly (default: ignore "
                          "bullets and whitespace)")
    cmd.add_argument("--render-changed", metavar="DIR",
                     help="write PNGs of the first divergent pages of both files and "
                          "contact_sheet.png (before | after per row) to DIR")
    cmd.add_argument("--render-limit", type=int, default=6,
                     help="pages rendered with --render-changed (default 6)")
    cmd.add_argument("--render-dpi", type=int, default=72,
                     help="resolution of --render-changed images (default 72)")
    cmd.set_defaults(func=cmd_layout_diff)
    cmd = sub.add_parser("render", parents=[common], help="page images as PNG")
    cmd.add_argument("file")
    which = cmd.add_mutually_exclusive_group(required=True)
    which.add_argument("--page", metavar="N", help="one page (from 1)")
    which.add_argument("--pages", metavar="A-B", help="pages A to B (with --outdir)")
    where = cmd.add_mutually_exclusive_group(required=True)
    where.add_argument("--out", metavar="PNG", help="output file (one page)")
    where.add_argument("--outdir", metavar="DIR", help="output folder: STEM_pN.png per page")
    cmd.add_argument("--dpi", type=int, default=150, help="resolution (default 150)")
    cmd.add_argument("--clip", metavar="X0,Y0,X1,Y1",
                     help="crop to this box, in mm from the page's top-left corner")
    cmd.set_defaults(func=cmd_render)
    cmd = sub.add_parser("convert", parents=[common],
                         help="HWP <-> HWPX, or to PDF; one file or many")
    cmd.add_argument("file", nargs="+", metavar="FILE")
    cmd.add_argument("--out", help="output file (one FILE); the extension sets the format")
    cmd.add_argument("--outdir", metavar="DIR",
                     help="output folder for one or more files: DIR/STEM.EXT (needs --to)")
    cmd.add_argument("--to", choices=("hwp", "hwpx", "pdf"), help="format with --outdir")
    cmd.add_argument("--pages", metavar="A-B",
                     help="PDF output only: print pages A to B (from 1) to the PDF")
    add_expect_pages(cmd)
    cmd.set_defaults(func=cmd_convert)
    cmd = sub.add_parser("replace", parents=[common],
                         help="replace text: everywhere, from a list, or at one place")
    cmd.add_argument("file")
    cmd.add_argument("old", nargs="?")
    cmd.add_argument("new", nargs="?")
    cmd.add_argument("--pairs", metavar="FILE",
                     help="UTF-8 file, one OLD<TAB>NEW[<TAB>COUNT[<TAB>SCOPE]] per line, "
                          "applied in order. Two columns: Hangul's replace-all over the whole "
                          "document. With COUNT (exact number of occurrences expected; empty "
                          "or * = at least one) and/or SCOPE (all | cell T:R:C | @N = body "
                          "paragraph N and what is nested in it) the list runs as "
                          "replace-batch through the XML route: any count mismatch lists "
                          "every bad line and writes nothing (exit 2)")
    cmd.add_argument("--skip-missing", action="store_true",
                     help="with a two-column --pairs file: apply the rest when some OLD is "
                          "not found")
    hwpx_edit.add_replace_selectors(cmd)
    output(cmd)
    add_expect_pages(cmd)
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
    add_expect_pages(cmd)
    cmd.set_defaults(func=cmd_fill)
    cmd = sub.add_parser("rebuild", parents=[common],
                         help="save an HWPX edited by another tool through Hangul, verified "
                              "against the original")
    cmd.add_argument("file", metavar="ORIGINAL", help="the document before the edit")
    cmd.add_argument("edited", metavar="EDITED.hwpx", help="the edited HWPX")
    cmd.add_argument("--out", required=True, metavar="OUT",
                     help="output .hwp or .hwpx (never ORIGINAL)")
    cmd.add_argument("--allow", action="append", default=[], metavar="TAG=DELTA",
                     help="object count change the edit is meant to make, e.g. pic=-1 "
                          "(repeatable; tags as hwpx_check.py objects prints them; "
                          "bindata=N counts distinct picture contents, not entries)")
    cmd.add_argument("--max-changed", type=int, metavar="N",
                     help="fail when more than N paragraphs changed against ORIGINAL")
    add_expect_pages(cmd)
    cmd.set_defaults(func=cmd_rebuild)
    hwpx_edit.add_commands(sub, [common], only=XML_COMMANDS)
    for name in XML_COMMANDS:
        if name in sub.choices:  # names hwpx_edit.py does not define yet are skipped
            xml_route(sub.choices[name])
    cmd = sub.add_parser("selftest", parents=[common],
                         help="build a sample document and run every command on it")
    cmd.add_argument("--keep", action="store_true", help="keep the test files")
    cmd.set_defaults(func=cmd_selftest)
    return parser


def validate(args):
    """Argument checks that need no Hangul (run before it is launched)."""
    try:
        page_guard(getattr(args, "expect_pages", None), 1, 1)
    except ValueError as exc:
        raise ComError(str(exc))
    if args.cmd in XML_COMMANDS:
        try:
            hwpx_edit.check_args(args)
        except hwpx_edit.EditError as exc:
            raise ComError(str(exc))
    if args.cmd == "rebuild":
        rebuild_paths(args)
    try:
        if getattr(args, "clip", None):
            parse_clip(args.clip)
        if args.cmd == "render":
            parse_page_range(args.pages or args.page)
            if args.dpi <= 0 or args.dpi > 1200:
                raise ValueError("--dpi must be between 1 and 1200")
        if args.cmd == "pages" and args.range:
            parse_page_range(args.range)
        if args.cmd == "convert" and args.pages:
            parse_page_range(args.pages)
        if args.cmd == "layout-diff" and args.render_changed:
            if args.render_limit < 1 or not 0 < args.render_dpi <= 1200:
                raise ValueError("--render-limit must be at least 1 and --render-dpi "
                                 "between 1 and 1200")
    except ValueError as exc:
        raise ComError(str(exc))


def prescan(argv):
    """cmd, --done-file, --log, --quiet from raw argv (for argparse errors)."""
    found = {"cmd": None, "done_file": None, "quiet": "--quiet" in argv}
    for index, item in enumerate(argv):
        if found["cmd"] is None and not item.startswith("-"):
            found["cmd"] = item
        if item == "--done-file" and index + 1 < len(argv):
            found["done_file"] = argv[index + 1]
        elif item.startswith("--done-file="):
            found["done_file"] = item.split("=", 1)[1]
    return found


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    argv = sys.argv[1:] if argv is None else [str(item) for item in argv]
    saved = dict(RUN, pids=list(RUN["pids"]))  # selftest calls main() again
    now = time.monotonic()
    RUN.update(cmd=None, start=None, quiet=True, done_file=None, log=None, pages=None,
               out=None, pids=[], last=now, stage="")
    streams, log = (sys.stdout, sys.stderr), None
    try:
        parser = build_parser()
        try:
            args, extra = parser.parse_known_args(argv)
            if extra and args.cmd == "fill" and not any(item.startswith("-") for item in extra):
                args.pairs += extra  # older argparse: NAME=VALUE given after an option
            elif extra:
                parser.error("unrecognized arguments: " + " ".join(extra))
        except SystemExit as exc:
            if exc.code not in (0, None):
                pre = prescan(argv)
                RUN.update(cmd=pre["cmd"], done_file=pre["done_file"])
                finish(2)
            raise
        RUN.update(cmd=args.cmd, start=now, quiet=args.quiet, done_file=args.done_file)
        if args.log:
            try:  # like --done-file, a missing folder is created
                log_path = Path(args.log).resolve()
                log_path.parent.mkdir(parents=True, exist_ok=True)
                log = open(log_path, "w", encoding="utf-8", newline="")
            except OSError as exc:
                print(f"ERROR: cannot write the --log file {args.log}: {exc}")
                finish(2)
                return 2
            RUN["log"] = log
            sys.stdout, sys.stderr = Tee(sys.stdout, log), Tee(sys.stderr, log)
        progress(f"start {args.cmd}")
        try:
            validate(args)
            if args.kill_stale:
                kill_stale()
            code = args.func(args)
        except ComError as exc:
            print("ERROR:", exc)
            code = 2
        except Exception as exc:
            print(f"ERROR: {type(exc).__name__}: {exc}")
            code = 2
        finally:
            for candidate in [getattr(args, "candidate", None)] + list(
                    getattr(args, "candidates", [])):
                if candidate and candidate.exists():
                    retry_file(candidate.unlink)
        code = code if isinstance(code, int) else 2
        progress(f"end exit={code}")
        finish(code)
        return code
    finally:
        sys.stdout.flush()
        sys.stdout, sys.stderr = streams
        if log:
            log.close()
        RUN.update(saved)


if __name__ == "__main__":
    raise SystemExit(main())
