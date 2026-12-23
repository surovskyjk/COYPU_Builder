# T-305 — Small truths: messages, orders and names

**Milestone:** Phase 4, interface. **Depends on:** T-289, T-291, T-293, T-294, T-298. **ADRs:** 0019, 0023.

## Contract (each item is small; do them in this order and stop at the time)

1. **Extras.** Backend and app messages that tell the user to run `uv sync --extra gis` (or another single extra) remove the other extras when followed. One helper writes the one right command with all extras; every message uses it.
2. **`serve --project`** is accepted and read by nothing: make it open that project at the start, or remove the option.
3. **Internal words in sentences.** "no project open; call project.new first" and its relatives (T-299 rewords the three it met; take the rest), "1 place_label entities have no IFC mapping", CityJSON, CityGML and INSPIRE without a label in the
   import dialog, and limit keys (`radius.at_platform.min`) as the name of a row in the check report. Find more with a test that fails on a dotted or underscored word in a user-visible English sentence, with a short list of allowed ones.
4. **Issues with the same start station** keep one order: a last sort key.
5. **Imported glTF models are too dark:** their base colour is linear, and the app shows it as sRGB. Convert at the import, for vertex colours too; models already in a project keep their look (say how in As built).
6. **Stations in one form.** Every field for a station accepts "13.306", "km 13.306", "13 306 m" and "13306", and shows km with three decimals: sheets, arrays, parallel track, track use, rules. One parser, one place, with tests; "Whole design"
   no longer fills in sixteen digits.
7. **Marks on sheets:** a chainage label has a third place farther out with a leader; a mark's text avoids another mark's line.

## Acceptance criteria

1. Unit tests per item. Manual sentences that change, en and cs.

## As built

1. **Extras.** `coypu_kernel.extras.SYNC_COMMAND` is the one command; the message tables of io-gis, io-drawings,
   io-ifc, io-reports and the server use it, and twelve io-gis readers raise one keyed `gis_extra_missing`. The MCP
   launcher and the client hold the text, which `test_sync_command.py` compares. io-reports now declares the
   kernel.
2. **`serve --project`** is removed. A backend keeps a project per connection, so none exists at its start; the app's
   own `--project` opens one.
3. **Internal words.** 34 templates, one inline sentence and the IFC export's kinds are reworded, no key changes.
   The import dialog names CityJSON, CityGML and INSPIRE. The report names a pack's entries in words
   (`check_labels.limit_name` for the files, `LimitNames` in the client); a gauge outline keeps the pack's own name.
   `test_message_words.py` reads the message tables and the client's strings, with 17 allowed words. It does not read
   sentences that are not keyed: 18 of the form "unknown alignment_id …" are left in the server and io-gis.
4. **Issue order.** The last sort keys of the backend's list are an issue's key, rule, value, limit and arguments.
   Before, two issues with one id kept the order they were found in, and so could swap ids. The client compares
   names that differ only in case as equal, and goes on to the station.
5. **glTF colours** are converted from linear to sRGB in the reader. The reader takes no vertex colours, so there are
   none to convert. A project stores the mesh with its colours, so a model that is in one keeps its look until
   its file is imported again.
6. **Stations.** `Fmt.parse_station` is the parser and `StationField` the field: metres inside, `km 13.306` shown, the
   exact value in the tooltip; the shown text of a value means that value. Without a unit a whole number is metres,
   and a number with decimals is kilometres unless four or more digits stand before them. Used by the sheet set,
   viewport, DXF, glTF, envelope and import dialogs, arrays and placed objects, parallel tracks, junctions,
   breakpoints, structures, a profile point, rules and mast offsets; track use parses its list with the same
   function. The keypad in VR stays in kilometres.
7. **Marks.** A chainage label has two more places, 8 mm beyond the tick on each side, with a leader. A note's or a
   callout's text that crosses another mark's line is drawn at the nearest free place, up to 23 mm away; the stored
   mark does not move.
