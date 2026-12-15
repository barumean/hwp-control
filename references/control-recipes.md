# HWP control recipes

Concrete, verified techniques for controlling Hangul through COM automation. Every snippet is self-contained: it defines the helpers it uses, or points to a helper bundled with this skill under `scripts/`. Copy the skill folder anywhere and run from any working directory.

Dependencies for this COM route: Windows, Hancom Office Hangul (verified on Office NEO, HWP 9.6), and `pyhwpx` (`pip install pyhwpx`). `hwp` is a `pyhwpx.Hwp` instance; `hwp.hwp` is the raw COM automation object. Without Hangul, use the Hangul-free routes in [without-hangul.md](without-hangul.md) and [hwpx-xml-editing.md](hwpx-xml-editing.md).

Bundled verification helpers (stdlib only, run from any directory):

- `scripts/hwpx_check.py` — mixed-content text (optionally one paragraph per line with its location), numeric section order, per-table cell geometry/text, forced page breaks, before/after comparison (`compare`, `diff`), manifest/spine validation.
- `scripts/hwp_text.py` — HWP 5.0 binary text extraction without Hangul (needs `olefile`); `--structure` adds locations and forced breaks.
- `scripts/hwp_com.py` — the session setup, open/edit-mode check, quit, and temp cleanup below, packaged as `hwp_session()`, `open_document()`, `export()`, `snapshot()`. Import these in new scripts (`sys.path.insert(0, "<skill>/scripts")`) rather than copying the snippets.

## Contents

- [Session setup](#session-setup)
- [Open and edit mode](#open-and-edit-mode)
- [Structure analysis via temp HWPX](#structure-analysis-via-temp-hwpx)
- [Control traversal](#control-traversal)
- [Entering a table and walking cells](#entering-a-table-and-walking-cells)
- [Cell borders and fill](#cell-borders-and-fill)
- [Table width via HWPML re-insertion](#table-width-via-hwpml-re-insertion) — verify with [Save and verify](#save-and-verify)
- [Pictures and object properties](#pictures-and-object-properties)
- [Page and cell metrics](#page-and-cell-metrics)
- [Quit and temp-file cleanup](#quit-and-temp-file-cleanup)
- [Save and verify](#save-and-verify)

## Session setup

```python
import time
from pyhwpx import Hwp

hwp = None
for attempt in range(3):
    if attempt:
        time.sleep(3)
    try:
        hwp = Hwp(new=True, visible=False)
        break
    except Exception:
        continue
if hwp is None:
    raise RuntimeError("한글을 실행하지 못했습니다")

hwp.hwp.SetMessageBoxMode(0x2FFF1)
```

`new=True` always creates an isolated instance. With the default `new=False`, pyhwpx attaches to an already-open Hangul window (possibly the user's), hides it, and quits it at the end. The first launch after boot can be slow, hence the retries.

`0x2FFF1` auto-answers most dialogs with their default button. To also auto-answer "save changes?" with *don't save* when discarding dirty documents, add the `0x00100000` bit (`0x12FFF1`). Hancom deliberately excludes the file-access prompt (접근 허용); register the security module instead:

```python
import winreg
from importlib.resources import files

dll = str(files("pyhwpx").joinpath("FilePathCheckerModule.dll"))
value_name = "FilePathCheckerModule"
for key_path in (r"Software\HNC\HwpAutomation\Modules",
                 r"Software\HNC\HwpUserAction\Modules"):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_path, 0,
                            winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, dll)
if not hwp.hwp.RegisterModule("FilePathCheckDLL", value_name):
    raise RuntimeError("보안 모듈 등록 실패 — 파일 작업을 시작하지 않습니다")
```

Both registry keys are required: pyhwpx writes only `HwpUserAction`, and without `HwpAutomation` registration fails and the prompt keeps appearing. `RegisterModule`'s second argument is the registry *value name* whose data holds the DLL path — not the path itself. Check the return value immediately. Password and document-recovery dialogs still need the user. If the DLL is missing or registration fails, tell the user to click 접근 허용 manually.

## Open and edit mode

```python
if not hwp.open(str(path)):
    raise RuntimeError("문서를 열 수 없습니다")
if hwp.EditMode != 1:
    hwp.EditMode = 1
    if hwp.EditMode != 1:
        raise RuntimeError("편집 불가 상태(읽기 전용/양식 모드)")
```

In read-only or form mode, edit actions are silently ignored — every table reports 0 cells. Check immediately after opening; some Hangul versions cannot read `EditMode` (proceed in that case). If the file is open in another Hangul window, close that first. Encrypted/distribution-only documents fail at `open()`.

## Structure analysis via temp HWPX

COM cannot reliably report cell addresses or merges, so save a temporary HWPX and parse its XML. Each run gets its own directory; cleanup removes only files this run created.

```python
import re
import tempfile
import time
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

NS = {"hp": "http://www.hancom.co.kr/hwpml/2011/paragraph"}
HP = f"{{{NS['hp']}}}"


def delete_temp_file(path, tries=10, delay=0.5):
    """Hangul releases file locks late; retry until the file is gone."""
    path = Path(path)
    for _ in range(tries):
        try:
            path.unlink()
            return True
        except FileNotFoundError:
            return True
        except PermissionError:
            time.sleep(delay)
    return False


run_dir = Path(tempfile.mkdtemp(prefix="hwp-control-"))
tmp = run_dir / "analysis.hwpx"
if not hwp.save_as(str(tmp), format="HWPX"):
    raise RuntimeError("임시 HWPX 저장 실패")
with zipfile.ZipFile(tmp) as z:
    parts = sorted((n for n in z.namelist()
                    if re.fullmatch(r"Contents/section\d+\.xml", n)),
                   key=lambda n: int(re.search(r"section(\d+)\.xml$", n).group(1)))
    for name in parts:
        section = ET.fromstring(z.read(name))
        for tbl in section.iter(f"{HP}tbl"):
            n_rows = int(tbl.get("rowCnt"))
            n_cols = int(tbl.get("colCnt"))
            for tr in tbl.findall(f"{HP}tr"):
                for tc in tr.findall(f"{HP}tc"):
                    addr = tc.find("hp:cellAddr", NS)
                    span = tc.find("hp:cellSpan", NS)
hwp.open(str(src))
delete_temp_file(tmp)
run_dir.rmdir()
```

- Sort sections by **numeric** suffix (`section2` before `section10`); a plain lexicographic `sorted()` puts `section10` first. `scripts/hwpx_check.py sections FILE.hwpx` prints the correct order and validates the spine.
- `save_as` makes the temp file the current document, so it stays locked. Reopen the original (or `hwp.HAction.Run("FileNew")`) before deleting or XML-patching the temp file.
- Table structure: `rowCnt`/`colCnt` on `tbl`; iterate direct `tr`/`tc` children only (nested tables carry their own `tbl`); `cellAddr` (`rowAddr`, `colAddr`) and `cellSpan` (`rowSpan`, `colSpan`) give the anchor→span map.
- Verification text: concatenate the mixed content of every `hp:t` — initial `.text` plus each child's `.tail`, mapping `hp:lineBreak`→`\n`, `hp:tab`→`\t`, `hp:fwSpace`→U+2007, `hp:nbSpace`→U+00A0 — so deleting a line break, tab, or fixed-width space is detected. `scripts/hwpx_check.py text FILE.hwpx` does this across sections in document order; `tables` adds per-cell geometry and text.
- A pre-existing file next to the source (e.g. an old `_분석용.hwpx`) is never touched: cleanup only removes this run's `run_dir`.

## Control traversal

```python
tables = []
ctrl = hwp.HeadCtrl
while ctrl:
    if ctrl.CtrlID == "tbl":
        tables.append(ctrl)
    ctrl = ctrl.Next
```

- Controls form a linked list from `HeadCtrl`. Tables: `CtrlID == "tbl"`; pictures: `UserDesc == "그림"`.
- The XML table count and COM control count must match; abort on mismatch. After any table re-insertion, re-collect — earlier references are dead.

## Entering a table and walking cells

```python
hwp.set_pos_by_set(ctrl.GetAnchorPos(0))
hwp.hwp.FindCtrl()
hwp.HAction.Run("ShapeObjTableSelCell")
hwp.HAction.Run("Cancel")
```

- `Cancel` removes the cell block but leaves the caret inside the cell. Fallback action if entry fails: `ShapeObjTextBoxEdit`. Verify entry by reading the cell address and raise on failure — silent failure produces misleading "0 cells" results.
- Current cell address: `hwp.hwp.KeyIndicator()` returns a tuple whose last item contains an `(A1)`-style address. Parse with `re.compile(r"\(([A-Z]+)(\d+)\)")`; letters are base-26 columns (A=1), digits are 1-based rows; convert to 0-based. Outside any cell there is no match.

```python
import re

CELL_ADDR = re.compile(r"\(([A-Z]+)(\d+)\)")


def current_cell_addr(hwp):
    match = CELL_ADDR.search(str(hwp.hwp.KeyIndicator()))
    if not match:
        return None
    col = 0
    for ch in match.group(1):
        col = col * 26 + (ord(ch) - ord("A") + 1)
    return (int(match.group(2)) - 1, col - 1)


def walk_cells(hwp, max_steps):
    visited = set()
    prev = None
    for _ in range(max_steps):
        addr = current_cell_addr(hwp)
        pos = hwp.get_pos()
        if addr is None or (addr, pos) == prev:
            break
        if pos not in visited:
            visited.add(pos)
            yield addr
        prev = (addr, pos)
        hwp.HAction.Run("TableRightCell")
```

- `TableRightCell` steps one cell right, wrapping rows; merged cells get visited repeatedly, so dedupe by position. Stop when address+position repeat (last cell). Bound the loop (e.g. `4 * cell_count + 16`).

## Cell borders and fill

```python
hwp.HAction.Run("TableCellBlock")
pset = hwp.HParameterSet.HCellBorderFill
hwp.HAction.GetDefault("CellBorderFill", pset.HSet)
for side, rule in sides.items():
    pset.HSet.SetItem(f"BorderType{side}", rule["type"])
    pset.HSet.SetItem(f"BorderWidth{side}", rule["width"])
    if side != "Left":
        pset.HSet.SetItem(f"BorderColor{side}", rule["color"])
hwp.HAction.Execute("CellBorderFill", pset.HSet)
```

- Sides: `Top`, `Bottom`, `Left`, `Right`. Type/width are internal codes (`LINE_TYPES` 0–11, `LINE_WIDTHS` 0–15); color is a BGR integer.
- `BorderColorLeft` is missing from the automation interface (Hancom bug). Left color must be patched in HWPX XML (`leftBorder`) after saving.

```python
LINE_TYPES = {"없음": 0, "실선": 1, "파선": 2, "점선": 3, "일점쇄선": 4,
              "이점쇄선": 5, "긴파선": 6, "원형점선": 7, "이중실선": 8,
              "얇고굵은이중선": 9, "굵고얇은이중선": 10, "삼중선": 11}
LINE_WIDTHS = {"0.1mm": 0, "0.12mm": 1, "0.15mm": 2, "0.2mm": 3, "0.25mm": 4,
               "0.3mm": 5, "0.4mm": 6, "0.5mm": 7, "0.6mm": 8, "0.7mm": 9,
               "1.0mm": 10, "1.5mm": 11, "2.0mm": 12, "3.0mm": 13,
               "4.0mm": 14, "5.0mm": 15}
```

```python
pset = hwp.HParameterSet.HCellBorderFill
hwp.HAction.GetDefault("CellFill", pset.HSet)
pset.FillAttr.type = 1
pset.FillAttr.WindowsBrush = 1
pset.FillAttr.WinBrushFaceColor = bgr_color
pset.FillAttr.WinBrushHatchColor = 0
pset.FillAttr.WinBrushFaceStyle = -1
hwp.HAction.Execute("CellFill", pset.HSet)
hwp.HAction.Run("Cancel")
```

- Solid fill: `type=1` (WinBrush) with the values above. Clear fill: `type=0`, `WindowsBrush=0` (NullBrush). To leave fill untouched, skip `CellFill`.

## Table width via HWPML re-insertion

Total table width is recomputed from column widths, so `ctrl.Properties.Width` and table/cell property actions cannot change it. The reliable method extracts the table as HWPML, scales cell widths, and re-inserts it. Validate at every destructive step:

1. Enter the table; current width = `hwp.CellShape.Item("Width")`.
2. For document-width targets subtract outside margins: `hwp.get_table_outside_margin_left(as_="hwpunit")` + `hwp.get_table_outside_margin_right(as_="hwpunit")`.
3. Skip if within `WIDTH_TOL = 30` HU (≈0.1 mm) of target, or in fit mode already narrower than target.
4. Select the table for extraction: with the caret inside the table (step 1), run `hwp.HAction.Run("SelectCtrlFront")` once. **Validate the selection before deleting:** `sel = hwp.CurSelectedCtrl` must be non-null with `sel.UserDesc == "표"` (and the target table). Do not use `move_to_ctrl`+`MoveSelRight` here — from inside a cell it fails to select the control, so `saveblock` exports the whole document and the re-insertion loses the table. A single `SelectCtrlFront` from inside the entered table is bounded and safe; only pyhwpx's unbounded `SelectCtrlFront` loop can hang on picture frames.
5. Extract: `orig = hwp.GetTextFile("HWPML2X", "saveblock")`. Parse and **confirm a `TABLE` element exists** (`block.find(".//TABLE") is not None`); abort otherwise. Multiply every `CELL` element's `Width` by `target/current`, serialize with `ET.tostring(block, encoding="UTF-16").decode("utf-16")`.
6. Set `ViewProperties.OptionFlag` to 6 unless already 2 or 6 (control codes visible → exact delete/insert positions); restore the old flag afterwards.
7. Re-select for deletion with `hwp.move_to_ctrl(ctrl)` then `hwp.MoveSelRight()`, run `hwp.HAction.Run("Delete")`, then `ret = hwp.SetTextFile(new_text, format="HWPML2X", option="insertfile")`. From the Delete onward `ctrl` is a dead reference. Do not run `SelectCtrlFront` again while the table is already selected — it can hang the Delete.
8. **Handle insertion failure:** `SetTextFile` returns an int and may return `1` even when it inserts nothing (e.g. empty/invalid payload). Treat `ret == 0` **or** a missing table control after insertion (`first_table(hwp) is None`) as failure: re-insert `orig` to restore the table, then raise/report. Never trust the return value alone.

```python
ret = hwp.SetTextFile(new_text, format="HWPML2X", option="insertfile")
if ret == 0 or first_table(hwp) is None:
    hwp.SetTextFile(orig, format="HWPML2X", option="insertfile")
    raise RuntimeError(f"표 삽입 실패(SetTextFile={ret}) — 원래 표로 복구")
```

After re-insertion, control counts can change: re-collect controls, re-analyze via a fresh temp HWPX if counts differ, and abort if already-processed tables changed order or structure.

Verify the saved result via [Save and verify](#save-and-verify): reopen, enter the target table, read back `hwp.CellShape.Item("Width")` (accept within `WIDTH_TOL = 30` HU), and run `scripts/hwpx_check.py compare SOURCE.hwpx RESULT.hwpx` to confirm cell merges (`cellSpan`) and per-cell text (tabs and line breaks included) are unchanged.

## Pictures and object properties

Insert pictures with the raw COM method (verified on Office NEO). The `HAction` "InsertPicture" / `HParameterSet.HInsertPicture` route does **not** exist in NEO:

```python
pic_ctrl = hwp.hwp.InsertPicture(Path=abs_path, Embedded=True, sizeoption=0)
props = pic_ctrl.Properties
cur_w = props.Item("Width")
cur_h = props.Item("Height")
props.SetItem("Width", target_hu)
props.SetItem("Height", round(cur_h * target_hu / cur_w))
pic_ctrl.Properties = props
```

- `InsertPicture(Path, Embedded, sizeoption, Reverse, watermark, Effect, Width, Height)` returns the new control. `sizeoption`: 0 = original size, 1 = explicit Width/Height (mm), 2 = fit cell (no aspect ratio), 3 = fit cell keeping ratio. `Embedded`: True embeds, False links.
- Pattern: read `props.Item(name)`, modify with `SetItem`, assign back to `ctrl.Properties`.
- `NumberingType`: 없음=0, 그림=1, 표=2, 수식=3. `TreatAsChar`: 0/1 (글자처럼 취급).
- Keep picture aspect ratio by scaling height with width. pyhwpx `hwp.insert_picture(path)` wraps the same method.

## Page and cell metrics

```python
act = hwp.hwp.CreateAction("PageSetup")
pset = act.CreateSet()
act.GetDefault(pset)
pd = pset.Item("PageDef")
edit_w = (pd.Item("PaperWidth") - pd.Item("LeftMargin")
          - pd.Item("RightMargin") - gutter)
```

- Edit width = paper − left/right margins − gutter (`GutterLen`; treat unreadable as 0). Multi-section documents: this reads the first section only.
- Inner width of the cell containing an object (for nested tables/pictures): move to the anchor, `FindCtrl`, confirm `hwp.is_cell()`, then:

```python
pset = hwp.HParameterSet.HShapeObject
hwp.HAction.GetDefault("TablePropertyDialog", pset.HSet)
cell = pset.ShapeTableCell
margin = (cell.MarginLeft + cell.MarginRight if cell.HasMargin == 1
          else pset.CellMarginLeft + pset.CellMarginRight)
inner = max(0, round(cell.Width - margin))
```

## Quit and temp-file cleanup

COM proxies must be marshaled into the thread that uses them:

```python
import threading
import pythoncom
import win32com.client

stream = pythoncom.CoMarshalInterThreadInterfaceInStream(
    pythoncom.IID_IDispatch, hwp.hwp._oleobj_)


def _do_quit():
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


thread = threading.Thread(target=_do_quit, daemon=True)
thread.start()
thread.join(timeout=10)
```

- The unmarshaled object is a raw `PyIDispatch`; wrap it with `win32com.client.Dispatch` or named automation members fail.
- `Clear(option=1)` closes the document without saving; `Quit()` exits Hangul. If the join times out, a popup is usually waiting — tell the user to click 확인.
- Hangul releases file locks late: use the retrying `delete_temp_file` defined in [Structure analysis](#structure-analysis-via-temp-hwpx). If a temp file is still locked when the process exits, spawn a detached subprocess that retries deletion after a short sleep, and log the path if that fails too. Keep each run's temp files in its own `tempfile.mkdtemp` directory so cleanup never touches another run's files.

## Save and verify

Verify the saved result **before** replacing any existing output:

1. Reopen the edited file in Hangul; `save_as` to a candidate path (e.g. `<result>_checking.<ext>`) with format matching the source (`HWP`/`HWPX`).
2. `save_as` again to a fresh temp HWPX and extract its text and tables the same way as the source — mixed content included, so tabs, line breaks, and fixed-width spaces must match too. Use `scripts/hwpx_check.py`:
   - `compare SOURCE.hwpx CANDIDATE.hwpx` — flags any change in table count, dimensions, cell addresses, merge geometry (`cellSpan`), or per-cell text (including text moving between cells).
   - `manifest CANDIDATE.hwpx` — mimetype first/stored, every XML part parses, manifest hrefs and spine idrefs resolve.
3. For formatting tasks, measure the requested change on the reopened result: enter the target table and read `hwp.CellShape.Item("Width")` (accept within `WIDTH_TOL = 30` HU); confirm merge geometry and per-cell text via `compare`.
4. For targeted replacements, confirm the intended cell/field/passage holds the new value **and** matching text elsewhere is unchanged (compare full document text outside the target).
5. Only when every check passes, `os.replace(candidate, output)`. On any failure, fail and leave any existing result file untouched.
