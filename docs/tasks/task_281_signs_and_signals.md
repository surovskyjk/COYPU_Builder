# T-281 — Railway signs and signals: line signs, light signals with aspects, station names (backend, client)

**Milestone:** Phase 4, assets. **Depends on:** T-264 (posts and boards), T-266 (the Czech pack), T-273 (geometry and text).
**ADRs:** 0016, 0021, 0022, 0030. **Estimate:** medium to large; the order below is the order when time is short.

## Contract

1. **Sign items** with real faces: outline, border, field, symbol and text as geometry from T-273 (`plate`, `text`,
   extrusions 2 to 4 mm proud of the board), a back in grey, a post, a footing, clamps. A face is one item part shared by
   several signs through assemblies. Text is a parameter ("80", "12.3", a station's name).
2. **Generic built-ins** (synthetic, no names of rules): speed board, speed warning board, kilometre board, gradient board,
   stop board, whistle board, power off/on boards, a two, three and five lamp main signal, a distant signal, a shunting
   signal, a platform number, a station name board, a stop post, a "no entry" board, a road sign on a post with a chosen face
   (give way, stop, speed, crossing, tram).
3. **The Czech railway set** in the Czech pack, from the research notes, with sources: speed signs and their warning
   signs, temporary restriction set, kilometre and hectometre boards, gradient sign, distant warning boards, the
   trapezoid board, the level-crossing board for the driver, whistle post, shunting limit, fouling point marker, end of
   platform, the overhead line signs, end of train control area marker; main, distant, repeating and shunting light signals
   with their lamp order, mast stripes and label plate; a station name board (present and older design), a platform and
   track number, an exit sign, a stop post.
4. *(The Czech tram and road set, and the placement of signs by rule, are T-287, by another worker at the same time.)*
5. **Lamps show an aspect**: a parameter `aspect` (a name the item declares: `stop`, `clear`, `caution`, `off`, …) sets which
   lamps glow. In playback a main signal shows stop behind the train and clear ahead (client only, a simple rule, can
   be switched off).
6. *(T-287.)*
7. **Library**: a "Signs" and a "Signals" group with thumbnails that show the face, and a search over Czech and English
   names; a sign's text is edited in the Inspector and drawn at once.

## Acceptance criteria

1. Every item loads, resolves, is closed, and has under 2 500 triangles; the faces' colours by lamp and paint names;
   every value in the packs has a source or `typical: true`.
2. *(T-287.)*
3. A name with Czech letters on a station board fits its board's width.
4. A capture `signs_signals_1280`: the railway set in a row, the signals in a row, a platform end with its name board,
   all faces readable; and the library page.

## Out of scope

Interlocking, route setting, train control data; street and tram signs, placement by rule (T-287).

## As built

Built: 17 generic signs and signals in the starter catalogue, 53 Czech ones in the Czech pack, aspects as data, the
library's groups and search words, and the signals that follow the train. `docs/data-contracts/placement.md` has the
syntax, the pack's `README.md` the sources, the typical values and the open points.

- **One item per sign.** The contract asked for a face shared through assemblies. Each sign is one self-contained item
  instead: its text and size are then parameters of the thing the user places, and one mesh is drawn. A sign has 32 to
  2 252 triangles, a signal 708 to 1 720.
- **Aspects.** `coypu/item/1` gains three optional members. A primitive may have a `part` name; `aspects` names a text
  parameter and gives, per state, the materials of the parts it changes; `keywords` holds the search words. The distance
  boards use the same member for their number of marks. An unknown aspect is refused (`placement.aspect`).
- **On the wire.** `catalogue.list` gives a parameter's `choices` and an entry's `keywords` and `group`; the group
  follows the IFC class (`IfcSign`, `IfcSignal`), so the signs of any later pack join it. A group of `object.instances`
  gives `aspect_keys`, the mesh key of each aspect.
- **While a run plays** (`playback_signals.gd`): a signal with the aspects `stop` and `clear` that faces the train on
  the run's own track is drawn with one of those two meshes. The nodes are rebuilt when an aspect changes, never per frame.
  The switch is a row of the Layers panel under Objects, *Signals follow the train*. Objects stand on designs, so the
  rule needs a run computed on the design; a run of an imported alignment has no signals of its own.
- **Three pack items were redrawn in place**, keeping their names: the kilometre post, the main signal and the dwarf
  signal. The main signal's head is 0.6 m wide, so its layout rule sets it 2.9 m from the track instead of 2.8 m.
- **Inspector.** The text parameters come first, before the sizes. A parameter with `choices` is a list to choose from.
  A selected signal shows its own aspect during a run, so that a new one is seen at once.
- **Thumbnails** look at a sign from its reader's side, framed on its face, and at a signal framed on its head.
- **Not here:** the road sign on a post (T-287). A flashing lamp is drawn lit. A station name board stands along the
  platform, so it is turned by 90 degrees when it is placed. The counts above are of the default texts: a station
  name over about 12 letters, on both faces, takes its board to 2 500 to 4 000 triangles.
- **Tests.** `test_sign_items.py`, `test_signs_signals.gd`, a case in `test_capture_scenario.gd`, and the capture
  `signs_signals_1280`, which computes a run and shows two signals behind and ahead of the train.
