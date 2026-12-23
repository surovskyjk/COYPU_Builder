# T-282 — Cables: trenches, ducts and chambers along the line, and the wiring scheme (backend, client, drafting)

**Milestone:** Phase 4, assets and systems. **Depends on:** T-197 (systems), T-226 (quantities), T-263 (sheets).
**ADRs:** 0013, 0014, 0018, 0022, 0023, 0024, 0027; a short new ADR 0031 for this feature.
**Estimate:** large, L; cut by the order of the parts.

## Context

Signals, lighting, the overhead line, track lubricators, switch heating and level crossings all need power or a control
cable. Today none is modelled. A designer wants the trench on the plan and in the section, the cable lengths in the
quantities, and a scheme that shows what feeds what.

## Contract

1. **Cable route** (`cable_route` entity): a path given as an offset range on a design (follows it), as points in the
   plan with heights from the ground, or both joined; crossings under a track or a street are pieces with their own
   type. Each piece has a **route type**: `trench` (width, depth, sand bed, cover tiles, warning tape), `duct` (pipes in a
   trench), `trough` (a concrete channel at the surface beside the track), `under_track` (a protective pipe with a least
   depth below the sleepers), `aerial` (on poles). Types are definitions (`coypu/cable_route/1`) with parameters and
   sources, generic built-ins with round values.
2. **Cables** (`cable` entity): a system (`power_lv`, `power_mv`, `traction_feeder`, `return`, `signalling`, `telecom`,
   `lighting`, `heating`, `earthing`), a type text, cores, a route and its range, from and to an **end point**: an object
   already placed (a signal, a mast, a lamp, a lubricator, a switch) or a new **cabinet** or **chamber** item. Its length
   is the route's in 3D plus a slack per end and a percentage.
3. **Rules.** `cables.for_objects`: with a chosen feeding cabinet, a route and a set of objects (all signals of a range,
   all lamps), it makes the cables, one each or as a loop, as one undoable step. Checks: least depth, least distance to
   other cables, to the track and to foundations by system, a cable with a missing end, a trench across a structure.
   Limits come from the rule pack.
4. **In 3D**: troughs, chambers and cabinets always; trenches and cables as coloured bands and lines drawn through the
   ground when the "Cables" layer is on (a colour per system), and in X-ray. New library items: a cable chamber, a feeding
   cabinet, a small signalling cabinet, a street lamp, a track lubricator with its cabinet, a switch heating cabinet, a
   warning marker post.
5. **In the cross-section view and on sheets**: the trench with its bed, tiles, tape and cables cut at the station; on
   plans a line style and a label per system, with a legend entry.
6. **The wiring scheme**: a sheet viewport kind `wiring_scheme`: the cabinets as boxes, the feeds as orthogonal lines
   with the cable's name, type, cores and length, the consumers as symbols in station order, grouped by system. Laid out by
   the backend, no crossings where it can be avoided, stable between runs.
7. **Quantities and exports**: excavation, sand, tiles, tape, pipes, cable by type, chambers; IFC cable segments and
   distribution elements for cabinets.
8. **Interface**: on the Model tab a "Cables" group (Draw route, Connect…, Scheme), the Inspector for a route and a
   cable, a table of cables.

**Order when time is short:** 1, 2, 4, 3's rule and its first three checks, 6, 5, 7, 8's table; IFC last.

## Deliverables

New modules in `coypu_design` (`cables/`), a `features` module and views in the server, `coypu_systems` or a new
addon `coypu_cables`, the drafting view, definitions, ADR 0031, a data contract `cables.md`, a manual chapter
`37-cables.md` (en, cs), tests.

## Acceptance criteria

1. Lengths: a route of a line and an arc on a grade against the closed formula within 1 mm; it follows an edited design.
2. The connect rule on a range with four signals and two lamps: the right cables, one undo step, no duplicates when repeated.
3. The trench in the section; the scheme's layout pinned by a small golden or an order test; the checks fire and do not.
4. A capture `cables_1280`: the layer on with a trench, a trough, a chamber and lamps; the section; the scheme sheet.

## Out of scope

Electrical calculations (load, voltage drop) beyond a stated current per consumer; protection design.

## As built

ADR 0031 and `docs/data-contracts/cables.md` hold the details; chapter 37 of the manual shows the use.

- **Domain** `coypu_design/cables/`: the route types (`coypu/cable_route/1`, seven built-ins), a route's pieces
  `along`, `cross` and `points` laid out on the designs and the ground, the cable's run and length, the cut of a
  section, the meshes, the checks and the measures. Nothing derived is stored, so a route follows its design.
- **Commands** `cable.add_route`, `set_route`, `add`, `set`, `connect`, `delete`, each one undo step; reads
  `cable.list` (routes, cables, types, issues, what was not checked) and `cable.scene` (meshes by 512 m tile).
- **The rule** of contract 3 is the method `cable.connect`, by an object list or by a role on a range. A pair the
  route already joins by a cable of the system is left out.
- **The checks** come with `cable.list`, not with `checks.run`. All of contract 3's are there. Their limits are the
  strictest of the active packs; a limit no pack has is named in `not_checked`.
- **Library**: seven items, each with its IFC class; an object's role as an end is read from that class.
- **Client** addon `coypu_cables`: the Model tab's Cables group, the Draw route tool with its card, the Connect
  dialog, the table with the checks' sentences, the Inspector sections, the Cables layer. The cross-section panel
  draws the trench. `coypu_sheets/wiring_sheet.gd` makes the scheme's sheet.
- **Drawings**: the section and plan views of cables, and the viewport kind `wiring_scheme`, laid out by
  `wiring_layout.py`: cabinets in columns, consumers in station order, a loop as one chain.
- **Quantities**: the family `cables`. **IFC**: a cable as a cable segment, a route's trough, pipes and poles as one
  cable carrier.

Left out, for a later task:

- The Draw route tool snaps to the nearest track, so a crossing under two tracks at once is a `points` piece.
- A route or a cable is selected in the table, not by a click in the 3D view.
- A route has no branch and a cable lies in one route. A switch is fed through its heating cabinet, an object.
- A drawing set does not make the scheme's sheet; Scheme or New viewport does.
- The IFC export has no earthworks cut for the open trench.
