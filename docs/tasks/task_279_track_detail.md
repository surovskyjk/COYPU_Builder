# T-279 — Track detail: sleeper types, fastenings and a real rail profile (backend, client)

**Milestone:** Phase 4, assets. **Depends on:** T-266, T-270. **ADRs:** 0006, 0018 (sections), 0022, 0024 §6.
**Estimate:** medium to large, M–L.

## Context

Every track draws the same brown box every 0.6 m, whatever its section says. The sections already name a sleeper's
length, height and spacing and the rail's height and mass, but nothing carries them to the picture.

## Contract

1. **Types.** `coypu_design.track.sleepers` gets a table of generic sleeper types: `concrete_mono` (tapered, with a
   lowered middle and inclined rail seats), `concrete_twin` (two blocks and a tie bar), `timber`, `steel_trough`,
   `steel_y` (a Y shape holding two seats on one side) and `slab_block`; and fastening types: `elastic_clip` (a clip each
   side on a shoulder), `tension_clamp` (a W-shaped clamp with a screw), `rigid_plate` (a base plate with bolts and clamps)
   and `none`; and rail profiles by height, head and foot width: a heavy, a medium and a light flat-bottom rail and a
   grooved rail for street track. Sizes are parameters with round defaults.
2. **Chosen by the section.** A section may give `sleeper_type`, `fastening_type`, `rail_profile` and the sleeper's
   sizes and spacing as plain parameters (the names the present sections already use keep working). A track without a
   section takes its mode's default. The Czech pack's sections get their types from what they already name. Embedded
   and grass tram track shows no sleepers, with grooved rails.
3. **On the wire.** One read-only method (or an addition to the table the client already asks) gives a design's
   ranges `[from, to, sleeper type, sizes, spacing, fastening, rail profile]`. The stations rule of `sleepers.py`
   stays the one rule; a range boundary leaves no double and no missing sleeper. `shared/golden/sleepers.json` gains cases
   and keeps its old ones.
4. **Drawing.** Near (up to about 60 m): the type's mesh with its rail seats, pads and fastenings; middle: the sleeper
   alone; far: as today or fused in the ballast. The rail mesh takes the section's profile with a proper head, web and foot,
   and a bright running band on the head. The gauge and heights do not move: the rail top stays the track plane.
   Turnout bearers keep their mesh and take the material and the fastening.
5. **Exports and quantities.** The IFC export's sleepers and rails and the quantity and price lines take the type and
   sizes; the default case stays bit-equal, so goldens move only where a section names a type (list each).
6. **Cost.** At most 700 triangles per sleeper with its four fastenings near, 60 in the middle; `MultiMesh`; the VR
   proxy scene's draw calls grow by at most 60.

## Deliverables

`coypu_design/track`, the server's track views, `scene/track/*` with new mesh builders, the sections' parameters, the data
contracts `track-mesh.md` and `sections.md`, tests, a manual paragraph in chapter 22 with a picture.

## Acceptance criteria

1. Tests: types and refusals; ranges against sections and junction extents; the sleeper count over a range change; the
   goldens; the client's meshes (bounds, limits, seat height equal to the rail foot within 1 mm).
2. A capture `track_detail_1280`: close-ups of the concrete, twin-block, timber and Y types and of street track, and a
   view along the track.

## Out of scope

Welds, joints, check rails, signals' cables; a track quality model.

## As built

- **Types** are in `coypu_design/track/types.py`. A type name is a numeric constant in a section's expression scope, so
  `sleeper_type: timber` is a plain parameter: the parameter form, a region's override and the text editor need nothing new. A
  name of another kind is refused at its line, or as an override, with the names it takes (`section.track_type`).
- **Ranges** (`track_ranges`) come from the section regions, with the mode's default between them. `track_detail.ranges_of` is the
  one reader for the wire, the glTF scene and the IFC export. The sleeper grid goes on over a boundary while the spacing is the same;
  another spacing starts on the neighbour's next grid station (`sleepers.lay_out`), pinned by `range_cases` in `sleepers.json`.
- **On the wire** they are the field `ranges` of `alignment.track_mesh`, in every reply, so the client asks nothing more per chunk.
  `junction.mesh` gives the main track's `sleeper_type`, which the bearers' look follows.
- **Rails** are swept with each range's profile, also for the default ranges; the exports keep the old silhouette and box
  where no section names a type or a size. The running band is a one-row texture over the profile's own `u`.
- **Client**: a chunk has one `SleeperField` for each range (`SleeperMeshes`), and a corridor one `FasteningField` within
  60 m of the camera (`FasteningMeshes`), placed again each 6 m. The main
  corridor and the designs drawn beside it follow a section change by themselves.
- **Sections**: the two heavy built-ins name concrete, tension clamps and the heavy rail; the two trams no sleepers and
  grooved rails; the Czech pack's eight the types their sources describe.
- **Section hashes**: naming the types changed the SHA-256 of the four built-in and the eight pack sections. A project keeps the text
  it was made with, so its track takes the mode's default until the section is assigned again; a recipe that names a built-in section
  by its hash needs the new one, as the two scenarios' recipes did.
- **Quantities**: `section.*` records have the fact `track_types`, and a price item's match the new key `track_type`.
- **Choices**: a section draws its ballast at the rail seat's height, so a sleeper's visible top lies 6 to 22 mm above the seat and only
  the seat itself, under the pad, is at it. The Y sleepers alternate, so that each rail rests at even steps.
- **Left out**: fastenings on turnout bearers; the types of a double-track section's second track, whose own regions rule;
  an IFC body that follows the sleeper's shape (it stays one box); the ends of the rail tubes at a change of profile are open.
