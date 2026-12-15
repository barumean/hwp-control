# COM content editing

Text, table, picture, and field operations through Hangul automation actions. Adapted from [jkf87/hwp-mcp](https://github.com/jkf87/hwp-mcp) (MIT; see NOTICE.md), `src/tools/hwp_controller.py` — shown in raw `win32com` style (`hwp` = `HWPFrame.HwpObject`); `pyhwpx` exposes the same actions via `hwp.hwp`, `hwp.HAction`, `hwp.HParameterSet`.

## Contents

- [Raw COM connection](#raw-com-connection-alternative-to-pyhwpx)
- [Documents](#documents)
- [Text and paragraphs](#text-and-paragraphs)
- [Character shape (font)](#character-shape-font)
- [Table creation](#table-creation)
- [Picture insertion](#picture-insertion)
- [Find and replace](#find-and-replace)
- [Cell navigation and editing](#cell-navigation-and-editing)
- [Label-based form filling](#label-based-form-filling)
- [누름틀 fields](#누름틀-click-here-fields)
- [Position, selection, misc](#position-selection-misc)

## Raw COM connection (alternative to pyhwpx)

```python
import winreg
import win32com.client
from importlib.resources import files

dll_path = str(files("pyhwpx").joinpath("FilePathCheckerModule.dll"))
value_name = "FilePathCheckerModule"
for key_path in (r"Software\HNC\HwpAutomation\Modules",
                 r"Software\HNC\HwpUserAction\Modules"):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_path, 0,
                            winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, dll_path)

try:
    hwp = win32com.client.GetActiveObject("HWPFrame.HwpObject")
except Exception:
    hwp = win32com.client.Dispatch("HWPFrame.HwpObject")
if not hwp.RegisterModule("FilePathCheckDLL", value_name):
    raise RuntimeError("보안 모듈 등록 실패 — 파일 작업을 시작하지 않습니다")
hwp.XHwpWindows.Item(0).Visible = True
```

- `RegisterModule(ModuleType, ModuleData)`: the first argument is the module type `"FilePathCheckDLL"`; the second is the registry value name whose data holds the DLL path — not the path itself (Hancom automation guide; pyhwpx `register_module()` defaults to this pair). Check the return value immediately and stop before any file operation if registration failed.
- `GetActiveObject` attaches to a running window; `Dispatch` may open a new one. For isolated batch work prefer pyhwpx `Hwp(new=True)` (control-recipes.md).
- `SetMessageBoxMode` flags: `0x00010000` auto-OK, `0x00020000` auto-Cancel, `0x00100000` choose "don't save", `0x00000000` restore dialogs. Use `0x2FFF1` for broad auto-answer (add `0x00100000` → `0x12FFF1` to auto-discard "save changes?" prompts). File-access prompts are excluded regardless.

## Documents

```python
pset = hwp.HParameterSet.HFileOpenSave
hwp.HAction.GetDefault("FileOpen", pset.HSet)
pset.filename = abs_path
pset.Format = "HWP"
hwp.HAction.Execute("FileOpen", pset.HSet)

hwp.SaveAs(abs_path, "HWP", "")
hwp.Save()
hwp.HAction.Run("FileClose")
hwp.HAction.Run("FileNew")
text = hwp.GetTextFile("TEXT", "")
```

`FileCloseAll` / `FileSaveAll` act on all open documents. `GetTextFile("TEXT", "")` returns plain body text without formatting.

## Text and paragraphs

```python
hwp.HAction.GetDefault("InsertText", hwp.HParameterSet.HInsertText.HSet)
hwp.HParameterSet.HInsertText.Text = text
hwp.HAction.Execute("InsertText", hwp.HParameterSet.HInsertText.HSet)
hwp.HAction.Run("BreakPara")
```

- `InsertText` inserts at the caret. For multi-line text, split on `\n`, insert each line, and run `BreakPara` between lines.
- `BreakPara` starts a new paragraph.

## Character shape (font)

```python
hwp.HAction.GetDefault("CharShape", hwp.HParameterSet.HCharShape.HSet)
cs = hwp.HParameterSet.HCharShape
cs.FaceNameHangul = font_name
cs.FaceNameLatin = font_name
cs.Height = pt * 100
cs.Bold = True
cs.Italic = False
cs.UnderlineType = 0
hwp.HAction.Execute("CharShape", cs.HSet)
```

- Applies to the current selection, or to text typed next when nothing is selected.
- `Height` is HwpUnit: 10pt = 1000. Font names exist per script: `FaceNameHangul/Latin/Hanja/Japanese/Other/Symbol/User`.
- To restyle just-inserted text: save `GetPos()` before inserting, then `SelectText(start_pos, end_pos)` and run `CharShape`.

## Table creation

```python
hwp.HAction.GetDefault("TableCreate", hwp.HParameterSet.HTableCreation.HSet)
tc = hwp.HParameterSet.HTableCreation
tc.Rows = rows
tc.Cols = cols
tc.WidthType = 0
tc.HeightType = 1
tc.HeightValue = 1000
tc.CreateItemArray("ColWidth", cols)
for i in range(cols):
    tc.ColWidth.SetItem(i, col_width_hu)
hwp.HAction.Execute("TableCreate", tc.HSet)
```

`WidthType`: 0 = fit to column, 1 = absolute (`WidthValue`). `HeightType`: 0 = auto, 1 = absolute (`HeightValue`, cell height in HU).

## Picture insertion

```python
pic_ctrl = hwp.InsertPicture(Path=abs_path, Embedded=True, sizeoption=0)
props = pic_ctrl.Properties
print(props.Item("Width"), props.Item("Height"),
      props.Item("NumberingType"), props.Item("TreatAsChar"))
```

Use the raw COM method `InsertPicture(Path, Embedded, sizeoption, Reverse, watermark, Effect, Width, Height)`; it returns the new control. Verified on Hancom Office NEO (HWP 9.6): the `HAction` "InsertPicture" / `HParameterSet.HInsertPicture` route does not exist there. `sizeoption`: 0 = original size, 1 = explicit `Width`/`Height` (mm), 2 = fit cell, 3 = fit cell keeping ratio. `Embedded`: True embeds, False links. Resize via `ctrl.Properties` (control-recipes.md, Pictures). pyhwpx `hwp.insert_picture(path)` wraps this method.

## Find and replace

```python
hwp.HAction.Run("MoveDocBegin")
pset = hwp.HParameterSet.HFindReplace
hwp.HAction.GetDefault("RepeatFind", pset.HSet)
pset.FindString = label
pset.FindRegExp = 0
pset.IgnoreMessage = 1
pset.Direction = 0
found = hwp.HAction.Execute("RepeatFind", pset.HSet)
```

- `RepeatFind` finds the next occurrence; repeat it to reach the n-th match. `Direction` 0 = forward.
- Replace: `GetDefault("AllReplace", ...)`, set `FindString` / `ReplaceString`, execute. **`AllReplace` returns False even on success** — treat "no exception" as success.
- Run `MoveDocBegin` first for deterministic searches.
- `AllReplace` covers the whole document: body, table cells, captions, header and footer.
- To change one occurrence only, or one table cell, do not count `RepeatFind` hits by hand: `scripts/hwp_com.py replace FILE OLD NEW --nth N | --after TEXT | --cell T:R:C | --anchor CELLTEXT --move DIR` does it on the HWPX export and verifies the result (`info FILE --find OLD` numbers the occurrences). For many replacements use `replace FILE --pairs FILE.tsv`: one Hangul session, one verification.
- Field report (Hangul 9.6.1): `RepeatFind` from the document start visits occurrences in the order `scripts/hwp_text.py` prints the text. With a forced line break selected, `get_selected_text()` returns an empty string.

## Moving and deleting paragraphs

Prefer `scripts/hwp_com.py delete-range | move-range | insert-after | join | page-break` (SKILL.md, fast path). They edit the HWPX export, where a paragraph and everything attached to it move as one element, and verify the saved result.

Selecting paragraphs and running `Cut`/`Paste` through the caret has two hazards seen in field use (Hangul 9.6.1):

- A forced page break (Ctrl+Enter) can end up on a different paragraph than before. It is a paragraph attribute, so `ParagraphShape.PagebreakBefore` reads 0 and does not reveal it; list forced breaks with `hwp_com.py info FILE --breaks` before and after. To remove one through the caret, go to the very start of the paragraph that carries it and run `DeleteBack`; `hwp_com.py page-break FILE PARAGRAPH --off` does the same on the file.
- The paragraph settings of the pasted block's last paragraph are applied to the paragraph at the paste position. Check the paragraph after the pasted block.

After any such edit compare page starts: `hwp_com.py layout-diff BEFORE AFTER`.

## Cell navigation and editing

- Move between cells: `TableRightCell`, `TableLeftCell`, `TableUpperCell`, `TableLowerCell`.
- Fix the caret inside a cell: `TableSelCell` then `Cancel` (block removed, caret stays). Optionally `CharRight` + `CharLeft` to settle the position.
- Inside a cell, `SelectAll` selects the cell's content only:
  - Replace: `SelectAll` → `EditCut` → `InsertText`.
  - Prepend: `MoveSelCellBegin` → `Cancel` → `InsertText`.
  - Append: `SelectAll` → `Cancel` → `MoveLineEnd` → `InsertText`.
- Read cell text: `TableSelCell` → `Copy` → read the clipboard (`win32clipboard`, `CF_UNICODETEXT`). COM has no direct cell-text getter.

## Label-based form filling

Prefer the bundled commands: `scripts/hwp_com.py fill FILE LABEL=VALUE` (or `scripts/hwpx_edit.py fill` without Hangul) finds the label cell and its right/lower neighbour from the HWPX cell addresses, refuses occupied cells, and verifies the saved result. Use the caret recipe below only for what they refuse or do not cover (appending to a cell that already has text, multi-step paths, cells holding objects).

1. `MoveDocBegin`, then `RepeatFind` the label (repeat for the n-th occurrence).
2. `TableSelCell` → `Cancel` to anchor the caret in the label cell.
3. Step to the target cell (`TableRightCell` for the cell right of the label, `TableLowerCell` below, etc.).
4. Replace/prepend/append as above.

Paths like `["대표자", "<down>", "<right>"]` combine label searches with direction steps to reach nested layouts (hwp-mcp `fill_cell_by_path`).

## 누름틀 (click-here) fields

```python
hwp.CreateField(Direction="이름", memo="이름을 입력하는 필드", name="name")
names = hwp.GetFieldList(Number=1, option=0x02).split("\x02")
hwp.PutFieldText(Field="name", Text="홍길동")
value = hwp.GetFieldText(Field="name")
```

Use the raw COM methods (verified on Office NEO; the `HGo_*` actions / `HParameterSet.HGo` route does not exist there):

- `CreateField(Direction, memo, name)` creates a click-here field at the caret.
- `GetFieldList(Number, option)` returns field names joined by `\x02`. `Number`: 0 plain, 1 `name{{n}}` per occurrence, 2 `name{{count}}`. `option`: `0x01` cell fields only, `0x02` click-here only, `0x04` within selection.
- `PutFieldText(Field, Text)` fills fields; `GetFieldText(Field)` reads them. Field names repeat across a form: address the n-th match with `name{{n}}`, and pass multiple fields/values joined by `\x02`.

Java alternative without Hangul: hwplib `FieldFinder` (without-hangul.md).

## Position, selection, misc

- `GetPos()` returns a position tuple; `SetPos(*pos)` restores it; `SelectText(start, end)` selects between two positions.
- `Undo` / `Redo` actions step the edit history.
- `hwp.Run("PageSetup3 {orient} {left} {right} {top} {bottom}")` sets orientation (0 portrait / 1 landscape) and margins in HU — macro-style command with arguments.
