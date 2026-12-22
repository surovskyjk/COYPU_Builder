# ADR 0029 — Structures: families by kind and form, authoring from the app, and their outputs

Status: accepted (2026-12-22, T-257). It builds on ADRs 0001 (the client computes no geometry), 0013 (one
history entry per command), 0016 (definition files), 0018 (sections and earthworks, amended the same day for
daylight per side), 0019 (keyed messages), 0022 (follow), 0023 (drawings), 0024 (the IFC 4.3 mapping) and 0027
(quantities). The structures of T-195 (bridges, bored tunnels, culverts, retaining walls) had no ADR of their
own; this one records them with T-257's additions.

## Context

T-195 placed four kinds of structure from a family's defaults. The client could not set a parameter, so a
right-side wall could not be placed, and it could not change a placed structure, though `structure.set`
existed. Families could not be imported. The design work of Phase 4 needs noise walls, tunnel portals,
cut-and-cover tunnels and underpasses, and each must reach the quantities, the drawings and the IFC export.

## Options compared

| Option | For | Against |
|---|---|---|
| A new kind per structure (`noise_wall`, `underpass`, …) | each kind's rules stand alone | every consumer (earthworks, checks, follow, bands, IFC) switches on more kinds; a noise wall is still a wall to a user |
| **A `form` inside a kind** | the kinds keep their meaning for earthworks, follow and the profile; a form changes only the parameters, the layout and the parts | a family's parameters depend on two fields |
| Free shapes (a family draws its own solids) | any structure | no layout rules, no quantities, no IFC classes; a definition language for solids |

## Decision

1. **Kinds and forms.** A family's `kind` is `bridge`, `tunnel`, `culvert` or `wall`, as before. An optional
   `form` names how it is built: `bridge`; `bored` or `cut_and_cover`; `culvert` or `underpass`; `retaining`
   or `noise`. Without one a family takes its kind's first form, so every T-195 file means what it did. Each
   form has its required and optional parameters and its shapes; a form outside its kind's is refused with
   `structure.form`.
2. **What a kind means stays.** A tunnel clears the earthworks between its portals whatever its form, and a
   cut-and-cover box is cover-checked on the top of its roof. A culvert leaves the earthworks and crosses at
   its start station; an underpass does the same with the same checks. A retaining wall replaces its side's
   slope; a noise wall stands on the earthworks and changes none of them.
3. **Portals are parameters.** A tunnel's headwall (width, height, thickness) and wing walls (length, splay)
   are optional parameters, all three headwall values or none. They are parts of the mesh, the plan, the
   section and the IFC export, and they do not move the portal's range. *Amended 2026-12-22 (T-269):* the
   layout gives each wing wall as a footprint in plan (`Layout.wings`), a tunnel's and an underpass's, and the
   mesh builds its boxes from them. A headwall and a wing wall stand outside the tunnel's range where its
   portals are shorter than they reach, and a culvert's barrel outside a culvert's range narrower than it, so
   a cross-section is asked for a structure's parts over the stations `section_reach` gives, not only over
   its range. A bored tunnel's family may give `lining_thickness_m` (optional, > 0): its lining is then the
   profile's face and the face offset outwards by the thickness, the offset edges meeting at their mitres. The
   mesh sweeps that ring closed at both ends, the IFC lining is the same solid, the plan draws the outer
   face's extent, and the quantities give the lining's volume, `structure.tunnel.lining` (the ring's area
   times the lining's length). A family without the field means what it meant.
4. **The backend lays out, the client shows.** Every station, height, post, headwall and volume comes from the
   layout (`coypu_design.structures.layout`); the client draws the meshes and the rows it is sent (ADR 0001).
   The family's parameters reach the client as `specs` (name, default, unit, bounds, whole, choices), so the
   tool's form needs no table of its own beyond the captions.
5. **Authoring.** `structure.place` and `structure.preview` carry the values that differ from the family's.
   A wall's side, when the user leaves it, is the side of the track the first click lands on, found from the
   pointer's ray in base-relative coordinates (ADR 0026), so a shift of the render origin changes nothing.
   Editing a placed structure is `structure.set`, one history entry per Apply (ADR 0013), with the edit's ghost
   from `structure.preview`; its checks run again as for any change.
6. **Import.** `catalogue.import` recognises a `coypu/structure/1` text and stores it as a definition of kind
   `structure` (ADR 0016), checked as a catalogue family is. The project's families are listed beside the
   built-in ones and shown under "Imported". A family is known by its hash; a name shared with a built-in is
   allowed.
7. **Outputs.** The cut-and-cover backfill (outer width times the area between the roof and the ground over
   the cleared range, 1 m trapezoids) is a quantity record, `structure.tunnel.backfill`. The drawings have
   three layers, `structure.noise_wall`, `structure.portal` and `structure.box`, in both neutral styles. IFC 4.3
   has no tunnel entity and no noise-barrier or headwall wall type, so a noise wall, a headwall and a wing wall
   are `IfcWall` `USERDEFINED` with the object types `NOISEBARRIER`, `HEADWALL` and `WINGWALL`; a box's roof
   and floor are `IfcSlab` `ROOF` and `BASESLAB` and its walls `SOLIDWALL`; an underpass is an `IfcBridge` with
   its deck, walls, floor and wings.
8. **Example values.** The eleven example families hold round numbers made up for the files, each with a header
   saying so. No standard or operator's catalogue is named; national families are user data. T-269 adds a
   twelfth, `tunnel_single_track_lined`, the single-track tunnel with a lining 0.5 m thick, so a lined
   tunnel can be shown; the others are unchanged.
9. **The app's cross-section (amended 2026-12-22, T-262).** `corridor.section` gives the parts of each shown
   structure that the section cuts, one closed polygon per part with its structure, part name and material
   code (`coypu_design.structures.outline.section_parts`, laid out by the backend as everything else). The
   client fills them by material and lists them in a legend, and a click on one selects the structure as a
   3D pick does. A bored tunnel's family gives the lining's face and no thickness, so its part is that face; the
   client draws a part that holds a rail head as an outline, so the track inside shows. A thickness, when a
   family gives one, would make it a ring.

   *Amended 2026-12-22 (T-269).* The section cuts every part a structure has there, inside its range or not:
   a portal's `headwall` within its thickness, its outline with the opening (the inside's bounding box, as the
   mesh leaves it open) a notch from its foot; a `wing.L` or `wing.R` where the section's line crosses a wing
   wall's footprint, from one side of the crossing to the other; a culvert's `barrel`, cut along its centre
   line as an underpass's slabs are (a pipe at its chord). A lining with a thickness is a ring, sent as two
   `lining` parts, its halves either side of the face's middle, each a simple polygon the client fills as any
   other part, so the track inside shows through the ring's hole. On a bridge's deck, where the bridge removes
   the earthworks, `corridor.section` draws only the section's track bed (its points on the `track` plane and
   their links: the rails, the sleepers and the ballast) with the ballast's toes moved down their slopes to the
   deck's top (the rail less `formation_depth_m`), so no formation, sub-ballast or earthworks layer shows over
   the deck. That is the answer of `corridor.section` alone: the sweep, its surfaces, the volumes and the
   quantities keep the section as it is. On a sheet, a hatched part thinner on paper than the style's
   `solid_fill_below_mm` (1 mm in both neutral styles) is filled solid in its pen's colour, and the legend
   lists it as a solid with its layer's name: a 0.2 m noise wall is solid at 1:500 and hatched at 1:50.
   A cross-section sheet draws a section on a bridge's deck as `corridor.section` does, its track bed on the
   deck. `corridor.section` also cuts the bridges and bored tunnels of the variant's other designs whose axis
   runs beside the section's (within 25 m, at most 10° off parallel), each at its own station and moved by its
   axis' offset, so a twin track's deck is drawn as the section's own is, not only as an object's cut.

## Consequences

- A fifth way of building a kind is a new form: its parameters, its layout branch, its parts and its IFC row,
  with no change to the earthworks, follow or profile code.
- The section tool and the structure tool share the rule that the client sends values, never geometry.
- An underpass is not gauge-checked (as a culvert is not); a cut-and-cover box is, by its inside rectangle.
- A skewed underpass is drawn in a cross-section as cut along its centre line, its skew not applied there.
- The 3D pick of a placed structure (T-260) can open the same edit form: `StructureEditor.edit_structure` takes
  the structure's id.
