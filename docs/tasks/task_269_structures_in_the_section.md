# T-269 — Structures in the cross-section: portals, wing walls and culverts cut, a tunnel lining with its thickness, the track bed on a bridge deck, and thin walls drawn solid (backend, client)

**Milestone:** Phase 4, fix round. **Depends on:** T-268 on master.
**Findings:** F354, F355, F357, F361.
**ADRs:** 0029 (structures; §9 the app's cross-section), 0023 (drawings), 0016 (the definition language),
0001 (the client is a view).
**Estimate:** medium to large, M–L, 7–10 h.

## Context

T-262 gave the app's cross-section view the parts of each structure the section cuts
(`coypu_design.structures.outline.section_parts`, ADR 0029 §9), and T-257 gave the cross-section sheets their
structure outlines (`section_outline`). The review of T-262 and T-263 left four gaps that a designer meets when
checking a structure in section:

| Finding | What the user sees |
|---|---|
| F354 | The cross-section view cuts no portal headwall, wing wall or culvert, and draws a structure only inside its own range |
| F355 | A bored tunnel's lining is drawn as its face, an outline, because the family gives no thickness |
| F357 | On a bridge the section shows the earthworks section's narrow formation above the deck |
| F361 | A 0.2 m noise wall's hatch cannot be seen on a 1:500 sheet (0.4 mm wide); its outline is right |

The backend lays out every part; the client fills the polygons it is sent (ADR 0029 §4, ADR 0001).

## Deliverables

- `backend/packages/design/src/coypu_design/structures/`: `outline.py` (`section_parts`, and
  `section_outline` where the sheets need the same parts), `family.py` and `schema.py` (contract 2), and
  `layout.py` only if a part needs a station the layout does not give yet.
- The corridor section's track bed on a bridge (contract 3): where the section is evaluated
  (`coypu_design.sections`) or where `corridor.section` assembles its answer, whichever keeps the
  earthworks sweep and the volumes unchanged.
- The drawings' fill rule for thin cut parts (contract 4): `coypu_drafting`, where a section's hatch is
  chosen.
- Tests in `backend/tests/` beside the existing structure-outline, structure-family and corridor-section
  tests; client tests only if the client changes.
- The example structure families: unchanged (their digests are pinned). A new example file is allowed only
  if contract 2 needs one to be shown; report it.
- Docs: ADR 0029 amended (§3 and §9, dated), `docs/data-contracts/` where the family schema is described,
  and the manual chapter on structures (en, cs), with its pictures captured again where they change.

## Contract

1. **Portals, wing walls and culverts in the section (F354).**
   - A section whose station lies within a tunnel portal's headwall thickness cuts the headwall: a `headwall`
     part, its outline about the tunnel's opening, the opening left out (a polygon with the opening as a
     notch from its foot, or two parts left and right of it, whichever the client's fill draws right).
   - A section whose station lies along a wing wall cuts it: a `wing.L` or `wing.R` part, its thickness
     across the section at the wing's offset there, from its foot to its top. Wing walls reach outside the
     structure's own range, so a section outside the range is asked for these parts too.
   - A culvert crossing the track cuts the section at the stations its barrel covers: a `barrel` part, the
     barrel's outline as a cut along its axis shows it, across the section from end to end, as the
     underpass's deck and floor are drawn. Its material is concrete unless the family names another.
   - A structure's other parts keep their stations: nothing is drawn where a structure does not reach.
2. **A lining with its thickness (F355).** A bored tunnel family may give `lining_thickness_m` (optional,
   positive, bounded as the other thicknesses are). With it, the `lining` part is a ring: the face and the
   face offset outwards by the thickness, one polygon with a hole or two parts, as the client's fill can
   draw; without it, the face as today. The tunnel's 3D mesh, its plan, its IFC lining and its quantities
   take the thickness when it is given, or say in the report which of them do not yet and why. A family
   file without the field means what it meant; the example families are not changed.
3. **The track bed on a bridge deck (F357).** Where a bridge removes the earthworks, the section draws the
   track bed (the rails, the sleepers and the ballast with its shoulders) on the deck: no formation,
   sub-ballast or earthworks layer of the section shows over the deck, and the ballast's base meets the
   deck's top (the rail less the family's `formation_depth_m`). Outside the bridge's cleared range, and on
   the abutments, the section is drawn as today. The sweep, the earthworks volumes and the quantities do
   not change (their tests and pins stay as they are).
4. **Thin walls drawn solid (F361).** A cut part whose thickness on paper is under a limit is filled solid in
   its pen's colour instead of hatched, as drawings usually show thin sections. The limit is a style value
   (in both neutral styles, about 1 mm of paper), not a constant in code. The 0.2 m noise wall on a 1:500
   sheet is then a solid band; at 1:50 it is hatched as today. The legend shows the solid fill with the
   part's name when a sheet holds one.
5. **The app's view** draws the new parts as it draws the others: filled by material, listed in the legend,
   and a click on one selects its structure. The client computes no geometry (ADR 0001).

## Acceptance criteria

1. Backend tests, each named in the report:
   - a section at a portal's station gives a `headwall` with the opening left out; one 0.1 m outside the
     headwall's thickness gives none;
   - a section along a wing wall, inside and outside the structure's range, gives its `wing` part at the
     offset the layout gives; one beyond the wing's end gives none;
   - a section at a culvert's station gives its `barrel`; one beyond the barrel's width gives none;
   - a bored tunnel with `lining_thickness_m` gives a ring whose area equals the face's outer offset area
     less the face's area within 1e-6 relative; without the field, the face as before;
   - on a bridge's cleared range the section's parts hold no formation or sub-ballast layer, and the
     ballast's lowest point equals the deck's top within 1e-6 m; on an abutment the section is unchanged;
   - a 0.2 m wall at 1:500 is filled solid, at 1:50 hatched.
2. The golden and pin tests pass. A changed sheet golden or pinned digest is regenerated with
   `tools/make_golden.py` only where a contract changes what a sheet draws, and each is listed.
3. Captures, run with `COYPU_CAPTURE_SCREEN=0`: `structures_authoring` and `corridor_pick_1280` pass, and
   new shots show a portal's section, a lined tunnel and a bridge's section. `sheets_standards_1280` shows
   the solid noise wall if its sheet holds one. You view every picture that changed.
4. Gates clean: ruff, the format check, `check_deps.py`, the generators' `--check`, `extract_strings.py
   --check` and `check_strings.py`. The full backend suite, the scenario suite and the client unit suite
   pass, and the live suites of the cross-section and structures.
5. **Mutants**, each killed by a named test: the headwall's opening not left out; wing walls asked for only
   inside the range; the lining's thickness applied inwards; the formation layer kept on a bridge; the solid
   fill's limit taken in model metres instead of paper millimetres.

## Out of scope

- The Czech structure gauge (F378) and any gauge check.
- A skewed culvert or underpass drawn with its skew in section (ADR 0029, consequences).
- Bridge bearings, parapets and edge beams as parts; a deck section family of its own.
- The street and crossing findings (T-270).

## As built (2026-12-22)

- **Portals, wing walls and culverts (F354).** `outline.section_parts` cuts them. A section can reach them
  outside a structure's range, so the server asks for a structure's parts over `outline.section_reach`:
  - a tunnel with headwalls: past each portal by twice the headwall's thickness, the wing length and 1 m;
  - an underpass with wing walls: every station, because its wings stand at its ends and only its layout
    places those;
  - another culvert: its barrel's half width over the cosine of its skew about its middle, plus 1 m;
  - anything else: its range, as before.

  The parts:
  - **`headwall`**: within its thickness out from its station. It is one polygon, the opening a notch from
    its foot, drawn at the rail of the headwall's own station. The opening is the bounding box of the
    tunnel's inside (the bored profile or the box's inside), which is the hole the mesh leaves.
  - **`wing.L`, `wing.R`**: the layout now gives each wing wall as a footprint in plan, `Layout.wings`
    (`WingWall`), for a tunnel's portals and an underpass's ends. `mesh.py` builds its boxes from those
    footprints, and the mesh is bit-identical to before (46 arrays compared on a curved track). The section
    cuts a footprint where its line crosses it, from one side of the crossing to the other, from the wing's
    foot to its top. So a splayed wing is `thickness / cos(splay)` wide across the section.
  - **`barrel`**: a culvert's barrel within half its opening's width of its centre line, cut along that
    line from end to end, as the underpass's slabs are. A box gives its full height, a pipe its chord at the
    section's distance from its axis. Families have no material field, so it is always `concrete`.
  - `section_outline` (the sheets' cross-sections) is unchanged for contract 1, so no sheet golden moved
    for it.
- **The lining (F355).** `lining_thickness_m` is optional and positive (`> 0`, refused with
  `structure.parameter` otherwise), for `bored` tunnels only.
  - `family.lining_rings` gives the face, turned counter-clockwise, and its outward offset. Each edge moves
    out by the thickness, and the moved edges meet at their mitres, one point per face point.
  - The section sends the ring as two `lining` parts, its halves either side of the middle of the face's
    across extent. Each half is a simple polygon that `Geometry2D.triangulate_polygon` fills. A polygon
    that does not cross that middle exactly twice falls back to the face alone.
  - Which outputs take the thickness:
    - the mesh: yes. The outer sweep, the face swept reversed, and an end cap at each end;
    - the IFC lining: yes. It is the same mesh (`tunnel_lining` takes the parameters);
    - the plan: yes. Its lines are the outer face's extent across the track (`lining_extent`);
    - the quantities: yes. A new record `structure.tunnel.lining` (a volume) is the ring's area times the
      crown's length, and the price list has a family for it.
  - The example families are unchanged. A new example, `tunnel_single_track_lined`, is
    `tunnel_single_track` with a lining 0.5 m thick, so that the capture can show a lined tunnel. It is
    the twelfth family, and the catalogue test lists it.
- **The track bed on a bridge (F357).** `outline.deck_top_at` gives the rail less `formation_depth_m`
  strictly inside a bridge's cleared range, and nothing elsewhere: on the abutments, at their faces, beyond
  them, or for another kind. `outline.track_bed_on_deck` then works on the section:
  - it keeps the points on the `track` plane (the rails, the sleepers and the ballast) and the links
    between them, re-indexed;
  - it drops the `level` plane: the formation, the cess, the subgrade and the trough;
  - in each run of linked points it moves the lowest point (the ballast's toe) along its link from its
    highest neighbour down to the deck's top, or straight down where that neighbour is not above the deck.

  It is applied only where `corridor.section` builds its reply (`structure_views.on_decks`, one call in
  `handle_corridor_section`). The sweep, the surfaces, the volumes, the quantities and the structure cuts
  still use the section as built.
- **Thin parts solid (F361).** `DrawingStyle.solid_fill_below_mm` (schema 0 to 20, default 0 when a style
  leaves it out) is 1.0 in both neutral styles.
  - `hatching.hatched(items, style, scale_n)` fills a hatched closed path solid in its pen's colour (its own
    pen, else its layer's) when its thickness on paper is under the limit, where the thickness is model
    metres × 1000 / scale.
  - The thickness is the narrower side of the rectangle with the path's area and perimeter: a band's width,
    a square's side.
  - The legend lists such a layer under `LegendEntries.solids`, as a swatch filled in the layer pen's colour
    with the layer's label.
  - The rule covers every hatched part, not only walls. In `test_drawing_structure_outlines`, at 1:2000 the
    noise wall, the piers and the portal are now solid, and the deck and the tunnel are still hatched. That
    test was updated to match.
- **Pins and goldens.**
  - Both neutral styles' SHA-256 changed (`test_drafting_point_table.BUILTIN_SHA256`).
  - `shared/golden/sheet_composition.json` was regenerated with `make_golden.py`. Only its style digest
    changed. No other golden changed.
- **The client** is unchanged. It fills the new parts as it fills the others.
- **Captures.**
  - `structures_authoring` now places `tunnel_single_track_lined` and adds two section shots at the
    portal: `structures_section_portal` at the headwall and `structures_section_wings` 4 m out from it.
    Its unit test lists them.
  - `sheets_standards_1280` adds `sheets_standards_noise_wall_solid`, the noise wall at 32 times the fitted
    zoom, where it is a solid band. At the scenario's earlier zooms a hatched and a solid 0.2 m band look
    the same.
  - The manual's two pictures (`19-parameters`, `19-edit`) show the Structure card and the Inspector's
    edit, which T-269 does not change, so they were not taken again.
- **Follow-up: the sheets over a bridge.** A cross-section sheet now draws a section on a bridge's deck as
  `corridor.section` does.
  - `SectionStructure.deck_top` is a bridge's `deck_top_at` by station, set by
    `drawing_context._section_structures`.
  - `cross_section.on_deck` applies `track_bed_on_deck` to each placed section, so the deck holds no
    formation, sub-ballast or earthworks path.
  - The sweep, its volumes and the quantities are unchanged. An abutment's cell is the one drawn without the
    bridge.
  - `test_drafting_section_on_deck` tests both.
- **Follow-up: the deck's half fill in the app.** The cause was neither the deck's polygon nor the client's
  fill.
  - In the capture's scenario, the second track has its own bridge beside the first. The section's
    `structures` held only its own design's structures, so that second deck reached the panel only as an
    object's cut, from the gauge check. The client draws an object's cut as an outline, by design.
  - The V at the soffit's middle is the gap between the two decks.
  - `corridor.section` now also cuts the shown bridges and bored tunnels of the variant's other designs whose
    axis the section's line crosses within 25 m of its own, at most 10° off parallel either way
    (`structure_views.beside`). Each is cut at its own station there and moved by its axis' offset,
    mirrored for a design that runs the other way.
  - A cut-and-cover box on another design is left out, because its backfill needs its own design's section.
  - The client is unchanged.
