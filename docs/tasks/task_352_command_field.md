# T-352 The command field

Part 6 of the approved main screen (ribbon, 2026-12-31). The header has a field "Command, object or km (Ctrl K)", as in the COYPU
manual: one field finds commands, objects, stations and kilometres, and shows where a command lives.

## Contract

- **The field** (`CommandField`, `coypu_shell/ui/command_field/`) opens over the header with a click on it or with Ctrl+K, from a text field too.
  The Sandbox style has no header, so there the field opens under the command bar, and the Help menu names it.
- **Keys**: the focus is in the text. Up and Down move the choice, Enter takes it, Esc empties the text, and a second Esc closes the
  field and gives the focus back. While it is open it gets these keys before a tool that is on, so Esc does not end the tool. A click beside the field closes it. It does not open while a dialog, a menu or a file command is busy.
- **What it finds** (`CommandSearch`): without accents and upper case, every typed word has to start a word of the name or stand in it.
  Names that start with the text come first.
  - Commands: those of the ribbon, its menus and the view (`Ribbon.findable`), each with its tab and menu. A choice does what a press of
    the button does. A command that is off stays in the list and says why.
  - Objects: the rows of Layers (`LayersPanel.findable`), each with its group. A choice selects the row and shows the place.
  - Stations: the stops of the run that is played.
  - A kilometre: "km 6.363", "6,363", "6363 m". A whole number of at most three digits is kilometres here. It is shown on the selected
    track, else on the one the view shows. Outside the track the row is off and says where the track runs.
- The client calculates nothing: a place on a track is read from the baked frame table.
- No existing shortcut, setting or file format changes. Ctrl+K was free.

## Acceptance

- `test_command_search.gd`: accents, order, several words, kilometres.
- `test_command_field.gd`: opening, keys, both Escapes, the focus, commands that are off, objects, stations, kilometres, both styles.
- Pictures at 1280 × 720, light and dark, in Czech.

## Decisions

- The choices of lists (rule packs, price lists, junction families) are not in the results; the lists' own buttons are in the ribbon.
- The camera goes to a station or a kilometre; the train and the time stay where they are.
