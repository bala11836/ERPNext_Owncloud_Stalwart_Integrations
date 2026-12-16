# Visible cells in spreadsheets (Alt+;)

## 1. What it is for, and who uses it

Everyone who works in filtered spreadsheets in the office editor (ONLYOFFICE, opened from Drive). With a filter on,
ONLYOFFICE's paste also writes into the rows the filter hides, so pasted values land on rows nobody sees. Our
plugin **Visible cells** adds Excel's **Alt+;** ("select visible cells only") and makes paste and fill on that
selection write only into the visible rows. The admin installs it once with the editor; there is nothing to set.

## 2. Setting it up from scratch

1. The plugin is part of the editor stack: `integrations/onlyoffice/plugins/visiblecells` is copied into the runtime
   (mount `editor_onlyoffice_3`) and mounted read-only as the editor's plugin folder
   `/var/www/onlyoffice/documentserver/sdkjs-plugins/visiblecells` (`deployment/stacks/editor-onlyoffice.compose.json`).
2. Deploying the editor stack is enough: ONLYOFFICE lists every folder in its plugin folder and starts this one with
   every spreadsheet. A new mount means the editor container is recreated once (about two minutes without the
   editor; open files are saved first, see [office editor](office-editor.md)).
3. **Check at the end** (filtered test sheet, made-up data): the checklist in section 5.

## 3. The workflow

**Select only the visible cells**

1. Filter the list as usual.
2. Select the cells to work on: a block, whole columns, or the whole sheet.
3. Press **Alt+;**. The selection now holds only the visible cells; hidden rows (and hidden columns) are left out.
   The same command is in the cell menu (right-click): **Select visible cells (Alt+;)**.

**Then, on that selection:**

| To | Press | What happens |
|---|---|---|
| Copy the visible rows (for example to another sheet or another file) | Ctrl+C, then Ctrl+V where they go | Only the visible rows are copied; they arrive one under the other. |
| Paste into the visible rows | Ctrl+V | The first copied row goes into the first visible row, the next into the next visible row, and so on. Hidden rows are not touched. One copied row (or one value) goes into every visible row of the selection. |
| Fill the first row down | Ctrl+D | The first visible row is copied into the other visible rows; formulas follow their row (`=C2*2` becomes `=C7*2` in row 7). |
| Clear | Delete | Only the visible cells are cleared. |
| Undo | Ctrl+Z | Each paste or fill is one step. |

**Without the keyboard** (for example on a tablet): the cell menu has **Paste into visible rows** (a small window:
press Ctrl+V or paste in it, then **Paste**) and **Fill down into visible rows**.

**Good to know**

- Copy, Delete, Ctrl+D and dragging the fill handle already skip the rows a *filter* hides in ONLYOFFICE, also
  without Alt+;. Paste is the one that does not; that is why paste needs Alt+; first.
- A paste starts at the top-left selected cell. If more rows are pasted than the selection shows, the plugin carries on
  into the next visible rows below it, still skipping hidden ones.
- An empty value in the pasted rows empties that cell but keeps its formatting, comments, data validation and
  conditional formatting (P272, 16 December 2026; before, the cell was cleared completely).
- Text and numbers are pasted as values. A copied formula arrives as its result (that is what the clipboard
  carries); use Ctrl+D to copy a formula down.
- While a cell is being typed in, Alt+; and Ctrl+D do what the editor normally does.

## 4. The logic

- **Alt+; as in Excel** (owner, 14 December 2026: "i need the same key combination like how microsoft works.
  Alt+;"; "its a deal breaker"). Excel's own key, so nobody learns a new one.
- **Only what ONLYOFFICE lacks is added** (checked on 10.0.0 build 169, 14 December 2026): its copy, Delete,
  Ctrl+D and fill handle already skip filtered rows, and its copy of a selection of several areas already copies
  only those areas. It has no command that selects the visible cells, and its paste writes into hidden rows (into
  one cell as well as into a selection of several areas, where it repeats the block at every area). The plugin adds
  the selection, and paste and fill-down that write only into visible rows.
- **Plain text from the clipboard:** the plugin reads the clipboard's text (tab between cells, a line between rows),
  the same text any spreadsheet program puts there, so it also works for data copied from another file or program.
- **One undo step per paste or fill**, so a mistake is one Ctrl+Z away.

## 5. The code, settings and the check

- **Code:** `integrations/onlyoffice/plugins/visiblecells` (`scripts/core.js`: the logic, no editor needed;
  `scripts/code.js`: the commands, menu and keyboard; `paste.html` and `scripts/paste.js`: the paste window).
  Register entry OFFICE-9 in `docs/upstream-customizations.md` lists what it relies on.
- **Settings:** none. Two limits are fixed in the code: at most 5,000 separate areas in one selection, and 200,000
  rows looked at in one go (a filtered list of 5,000 rows takes about a quarter of a second).
- **Tests:** `tests/test_onlyoffice_visiblecells.py` and `tests/onlyoffice_visiblecells.test.js`.
- **Checklist after every editor upgrade** (test site, a filtered sheet with made-up data, a "payments" layout with
  hidden rows in between):
  1. select a block of the list, Alt+;: only the visible rows are selected;
  2. Ctrl+C, then Ctrl+V on another sheet: the visible rows arrive one under the other;
  3. select an empty column next to the list, Alt+;, Ctrl+V three lines: they land in the first three visible rows,
     the hidden rows stay as they were;
  4. a formula in the first row, select the column, Alt+;, Ctrl+D: every visible row has it, with its own row number;
  5. Alt+; then Delete: hidden cells keep their values;
  6. Ctrl+Z after 3 and 4: one step each.
