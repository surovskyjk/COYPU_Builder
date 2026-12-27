# T-315: Czech to the end: messages, history and names

**Milestone:** Phase 4, interface. **Depends on:** T-307, T-184. **ADR:** 0019.
T-307 brought the interface in Czech. Still English in it: every sentence the backend sends (errors, warnings, check details, import reports, reasons why something is stale), the step names in History and Undo, units and words a report builds, and the texts of the bundled items that have a Czech title but an English description. A half-translated window looks unfinished.

## Contract, in this order (cut from the end)

1. **The backend's keyed sentences in Czech in the client.** One catalogue for all keys (`docs/data-contracts`' message table is generated from them), in the client beside `cs.po`, filled through `Messages` with the named fields formatted by `Fmt`, plural forms included. The same completeness and placeholder test as T-307's. A sentence without a key gets one.
2. **History and Undo:** step names by key and fields, not by an English text. Entries of older projects keep their stored text.
3. **Names from the user's data are never translated.** Labels that show such names turn the engine's own translation off (an alignment called "Track" stays "Track"). One helper, used everywhere such names are shown, and a test that looks for labels bound to names without it.
4. **What the backend writes in the project's language or the chosen one:** sheets, reports, estimates and the check report have a language choice already. Look at each export in Czech for English leftovers and mend them.
5. **The screen itself.** Go through the app in Czech with the capture scenarios (`"locale": "cs"` is allowed since this batch): cut texts, wrong plural forms, English leftovers, two Czech words for one thing. The terms of T-307's table hold; change one only where it is wrong, and list it.

## Acceptance criteria

1. The completeness test covers every key the backend can send. A pseudo-locale run shows no unkeyed sentence in the flows of `test_pseudolocale`.
2. Captures in Czech at 1280 × 800: start, Home, Construct, Review, checks, quantities, sheets, library, import dialog, cables, trains, Settings. Judged one by one.
3. Client unit tests in both languages for what changed.

## As built

- **One catalogue by key.** `client/locale/cs_messages.po`: the `msgid` is the key, the comment is the English, the `msgstr` is the
  Czech. It covers every table of `message_keys`, the step names (`history_steps.py`) and the sentences below. The fields may have a
  format, a plural form, the words of a value, or a sentence inside the sentence; `Messages.fill` shows them (ADR 0019, amended).
- **Adding a key is one step:** its English in the package's table, `tools/check_catalogue.py --update`, its Czech in the entry that
  adds. `test_czech_messages.py` names what is missing. When the English of a key changes, its Czech is marked `fuzzy` and the test
  is red until somebody has read it. The step is in `docs/tasks/README.md`, rule 8.
- **Sentences without a key.** The design refusals (PI, cant, parallel track) got keys. About 290 sentences that the user can meet are
  still raised as plain English; `plain_messages.py` finds the key by the text, so they are Czech on the screen. The rest are
  readers of damaged files and internal errors: they stay English.
- **History.** `history.list` gives a step's `key` and `args`, made from the command and its stored label; the file does not change. A
  label that no command writes any more is shown as it is stored.
- **Names from the data** go through `DataText`, which turns the engine's translation off. `test_data_text.gd` searches the client
  for a name shown without it. The backend's state, the layers and the columns of a table are the app's own words.
- **Exports.** A drawing set made in the Czech interface was English: there was no Czech set. `default_cs` is new, and the dialogs start
  with the set and the style of the interface's language (`TemplateDTO.language`). The Czech style names the areas of a section and the
  structure's kind. In a Czech report the values that are words (dimension, status, mode, `pcs`) and the sheets' names are Czech. The
  labels of the check report say the same as the check's name on the screen.
- **`check_strings.py`** also finds a literal joined to a translated text, a status line, and the texts of a dialog's buttons.
- **Terms changed** from T-307's table: none of its terms. The words in the interface that changed are listed in the commit's report.
- **Translated once.** The engine translates a control's text again. The Czech "Import" is also an English word of the catalogue and
  became "Importovat", so the ribbon and the import dialog's steps turn that off. `import.formats` gives a source's `description_key`.
