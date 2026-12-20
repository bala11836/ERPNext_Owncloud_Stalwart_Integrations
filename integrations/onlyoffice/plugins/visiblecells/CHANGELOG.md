# Change log

## 1.3.0

- Ctrl+PageUp / Ctrl+PageDown move between the Desk's tabs (Drive and its files) instead of switching sheets: the editor
  posts the `file-tab` message to the top page; Alt+PageUp / Alt+PageDown switch sheets again, as ONLYOFFICE does
  (P277, owner, 20 December 2026).

## 1.2.0

- Alt+Home / Alt+End go to the previous / next sheet (hidden sheets skipped). Alt+PageUp / Alt+PageDown no longer
  switch sheets: the editor posts a `file-tab` message to the top page instead, for file tabs (P275).
- Letting go of Alt after Alt+;, one of these keys, or Alt+↑ / Alt+↓ (ONLYOFFICE's own lists and filter) no longer
  shows ONLYOFFICE's key tips, which took the next letter typed (P275).

## 1.1.0

- The spreadsheet's filter window works with the keyboard alone: Tab cycles search box, list of values and menu;
  arrows and Enter in the menu; C clears the column's filter; Enter applies (P272).
- A sheet whose panes are frozen while its view starts below row 1 is frozen again from the top when it opens or is
  chosen, so the rows above the frozen area can be reached (P272).

## 1.0.1

- An empty pasted value clears only the cell's contents (`ClearContents()`); its formatting, comments, data
  validation and conditional formatting stay (P272, as asked in ONLYOFFICE's review of the marketplace copy).

## 1.0.0

- First version: Alt+; selects the visible cells of the selection; on such a selection Ctrl+V pastes and Ctrl+D
  fills only into the visible rows; the same three actions in the cell menu, with a paste window.
