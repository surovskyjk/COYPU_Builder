# T-287 — Street and tram signs, and signs placed by rule (backend, packs)

**Milestone:** Phase 4, assets. **Depends on:** T-273; beside T-281, which makes the railway set. **ADRs:** 0016, 0021, 0022, 0030.
**Estimate:** medium, M.

## Contract

1. **A second bundled pack `cz_street`**, opened and listed as the railway pack is: a tram stop post with a name and line
   numbers, tram speed and warning signs, tram signals, switch signals, section boards; the road signs that go with a
   tram line, a stop and a level crossing (give way, stop, speed, no overtaking, tram, crossing with and without
   barriers, the three distance boards, pedestrian crossing, one way, parking, a direction board with a text). Faces from
   T-273's geometry, generic drawing, no operator's logo.
2. **Generic built-ins** for the same purposes in the main catalogue: round values, no names.
3. **The layout rule kind `signs`**: from a design's speed profile the speed boards at every change of speed for each
   direction, with warning boards at the rule's distance; gradient boards at each profile change; station name boards at
   both ends of a platform. The rule names its items, so that the generic, the railway and the tram set all work.
   Regenerated when the design changes, one undo step, `not placed` with reasons.
4. **Interface**: "Signs by rule…" where the other systems are, with today's dialog.

## Acceptance criteria

1. Every item loads, resolves, is closed, has under 2 500 triangles; pack values have a source or `typical: true`.
2. The rule on a design with three speeds in both directions: stations, sides, texts, warning distances by hand.
3. A capture `street_signs_1280`: a tram stop, a street crossing with its signs, all faces readable.

## Out of scope

The railway signs and light signals (T-281); level-crossing equipment (T-280).

## As built

- **Rule kind `signs`** (`coypu_design/systems/signs.py`, `speeds.py`; contract in `docs/data-contracts/systems.md`):
  roles `speed`, `warning`, `gradient` and `station_name`, all optional; `offset`, `warning_distance`, and optional
  `speed_step`, `warning_drop`, `shortest_section`, `name_inset`. The rule's `texts` map names the item's text parameter
  for each text, with `divide` (tens of km/h) and `signed`. `RuleSpec.roles` narrows the boards, `station_name` names them.
- **The speed profile** follows from the curves, the cant, the active pack's `cant_deficiency.max` and the design's line
  speed, not from `speeds.get`: a computed run is not refreshed by an edit. Without an active pack the rule is refused.
- **Reruns** in one command: a design edit, `rules.set_active`, `generator.set`, `design.set_line_speed`, and a platform
  generator made, changed or deleted. The signs generators run last. Not placed: `rule.sign_outside`, `rule.sign_text`,
  `rule.sign_no_name`.
- **Generic items:** 20 in the main catalogue, and the tram rule `example_signs`; T-280's crossing signs replaced seven
  doubles in the merge. The heavy-rail counterpart, `cz_line_signs` in `cz_rail`, uses T-281's items; it leaves out the
  gradient boards, since small gradients are not signed.
- **Pack `cz_street`:** 31 items, the rule `cz_tram_signs`, a README and a recipe. It has no rule pack, so
  `catalogue.bundled_packs` takes a pack's title and description from its README then. Every size is `typical: true`.
- **Tests:** the pack tests run on every bundled pack. A new check asks for closed meshes, under 2 500 triangles and an
  `ifc` class; another asks that every number of an item or a layout has a source.
- **Interface:** the Signs button shares a column with Posts, since seven full buttons do not fit 1280 px. The dialog has
  a tick per board and a station name; speeds are typed in km/h.
- **Capture:** `street_signs_1280`, on a project `tools/write_street_signs_sample.py` builds: the interface, the stop, the
  crossing, and all 31 items face on. The pictures of manual chapters 20 and 35 are two of its shots.
