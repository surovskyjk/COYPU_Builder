# T-289 — The library by title, and docks that show their content at 1280 px

**Milestone:** Phase 4, interface. **Findings:** F428, F412, F411, F443, F320. **Depends on:** T-286. **ADRs:** 0016, 0022, 0023.

## Contract, in this order (cut from the end)

1. **Titles (F428).** An item or assembly may carry an optional `title: {en, cs}` (each 1 to 60 characters). `catalogue.list` sends it, and the
   client shows it in the interface's language on the library's tiles and lists, in the placement card, the Inspector's object header and the
   issue text's object name; without one, the name with its underscores turned into spaces and its first letter raised. The name stays the
   identity. Search finds both titles, the name and the keywords. Titles for all built-in items and the bundled packs' items, assemblies and
   sections that the library lists.
   - A tile shows two lines of the title before an ellipsis, and the full title, the name and the pack in its tooltip.
   - Changing a shipped text moves its hash. Regenerate what pins hashes (F341) with its own script, and name each file in the report.
     If the pins make this too wide, keep the titles in one table beside the catalogue, by name, instead of in the items: say which you chose.
2. **The issue list (F412).** At 1280 × 800 it shows at least six issues: the details of the selected issue go under a divider the user can move
   (position kept in the user settings), or beside the list when the dock is wide. A selected row scrolls fully into view.
3. **The Model tab (F443).** No group folds into a menu at 1280 px in the labelled ribbon in either language: split the tab by task (for example
   *Model* and *Equip*), with the keyboard access and the command search unchanged.
4. **The date for rules (F411).** A field in the project settings for `rules.date` (a date or empty), with a sentence that says what it does.
5. **The Output panel (F320).** No value cut at 1280 and 1920 px; the Offline tab shows the program's file name, its path in the tooltip.

## Acceptance criteria

1. A unit test per item above, both languages where words matter; the ribbon test at 1280 px in en and cs finds no folded group.
2. A capture with the library page (Czech items by title), the issue list and the ribbon at 1280 × 800.

## Out of scope

New items; the backend's English sentences.

## As built

**Titles.** The shipped titles are in two tables by name, not in the items: `coypu_design/placement/titles.json` (116
built-in definitions) and `coypu_design/packs/titles.json` (107, by pack). No shipped text and no hash moved, so
nothing that pins hashes was regenerated, and a better wording costs one line. A definition may still carry its own
`title` (`placement/title.py`, both `coypu/item/1` and the assembly schema), and its own wins. `catalogue.list` sends
`title` and also `pack`, for the tooltip. In the client `ItemTitle` is the one place that chooses the language.
The library does not list sections, so they have no titles.

**The issue list.** A row is one line: what is wrong and the start station. The rest is in the details pane, under a
divider or beside the rows from 560 px. Six rows did not fit under four dropdowns, so these are now behind a
**Filter** button that counts the filters in use, and the list takes 0.68 of its dock instead of 0.5. The size of the
details is kept in the user settings, one for each layout.

**The ribbon.** The tab *Equip* after *Model* holds *Cables* and *Systems*; *Model* keeps the library, the snapping and
IFC. A tab without groups is not shown. The shortcuts of the commands did not change. The tab headers took no keyboard
focus before and take none now, and the client has no command search to change.

**The date for rules.** In **Settings…**, between the settings and the limits for diagnostics, a row marked as the
project's own. It writes `rules.date` through the command stack; `rules.list` sends `rules_date`, so the field shows
the date after an undo or a new session. The sentence below it says which limits it moves. The rows below the program
paths stood one column off (the refusal, hidden, left its cell empty); they are in line again.

**The Output panel.** Long values wrap instead of ending in an ellipsis; Blender's file and the results folder show
their own names, with the path in the tooltip; on the Offline tab each list stands under its name, as on the Pictures tab. A tab
higher than the 3D view (500 px at 1280 × 800) scrolls; before, its lower controls hung below the view.

**Choices.** The names in the interface follow its locale. No Czech translation of the interface is shipped, so on a
Czech system the titles are Czech beside English buttons; the ribbon test brings its own Czech words.
