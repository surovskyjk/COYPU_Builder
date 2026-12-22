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

## As built

(to be written by the worker)
