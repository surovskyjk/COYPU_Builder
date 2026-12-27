# Quantities (T-211 Parts A and B)

The quantity engine turns a variant's design into quantity records: one record per measured quantity, with
its code, dimension, SI value, where it lies along a track, its status, stage and WBS node, and the facts the
price items of T-212 match on. The code is `coypu_design/quantities/` (pure: no I/O, no protocol). It reads
the model only through the `QuantityView` protocol (`view.py`). The server implements that protocol in Part B;
the backend tests implement it over an open project (`backend/tests/quantity_support.py`). The server's
implementation is `coypu_server/quantity_view.py`, a snapshot taken on the event loop; the methods are in
`coypu_server/quantity_jobs.py` and `coypu_protocol/messages_quantities.py`. The rules follow ADR 0027.

## Records

`Quantity` is frozen, with these fields:

- `entity_id`, `lineage`, `code`, `dimension`, `value` (float64, SI);
- `track_id`, `s_from`, `s_to`: set for a quantity along a track, else `None`. A point quantity has
  `s_from == s_to`;
- `status`, `stage_id`, `wbs_code` (the effective WBS of T-210, `None` when unassigned), `mode`;
- `source`: the rule that made it, such as `corridor.volume`, `section:<sha256>.rail_length`, or
  `item:catenary_mast_h.steel_length`;
- `facts`: the T-210 match facts (`kind`, `item`, `ifc_class`, `mode`, `status`), and `track_types` on the records of a section that names its
  sleepers, fastening or rails (T-279).

`dimension` is one of `length`, `area`, `volume`, `mass` and `count`. A count is dimensionless: the unit `pcs`
is the count dimension, so a `length / 0.6 m` is a count.

`QuantityResult` is frozen, with `variant_id`, `history_position`, `records` (sorted by `entity_id`, `code` and
station), `not_measured`, `wbs_template_hash` and `section_hashes`:

- `not_measured` lists what is not measured in the run, each with its `key`, its `entity_id`, its `kind` and its
  `reason`. An entity that declares no measure has its id as its key and the reason `no_measure`. Objects and
  generators are not listed, and neither is a design that is a track. A generated design (a junction's leg) is
  listed: its junction carries the measures. A bridge pier with no ground under it is listed with the key
  `<structure id>/pier/<index>`, its structure's id, the kind `structure` and the reason `no_ground`. A design with
  a section and no current corridor is listed (T-317): the key `<design id>/corridor` with the reason
  `corridor_not_built` or `corridor_stale`, or `<design id>/earthworks` with `no_terrain` while a terrain of the
  project is not available. A result held for the same history position is measured again, or marked stale, once such
  a corridor is built;
- `section_hashes` are the SHA-256 of the sections the corridors read, sorted;
- `wbs_template_hash` is the hash of the active WBS template, or `None`.

## Measures

`compute(view, variant_id, *, measures=ALL, progress=None, checkpoint=None)` runs the families `track`, `corridor`,
`items`, `junctions` and `structures` (`ALL_MEASURES`, in that order). An unknown family is refused with
`quantities.unknown_measure`. `progress(family, done, total)` is called after each family; `checkpoint()` before
each family, each track's corridor, each region and the surface areas, and raises to stop a run.

- `track.length`: each track design over its station range.
- `earthworks.cut`, `earthworks.fill`, `earthworks.topsoil`: the corridor volumes of each section region, with
  the structure spans excluded (T-195). The records equal `corridor.volumes` of the region. The cut runs from the
  ground without its topsoil down to the bottom of the sub-ballast, the fill from the ground up to it, and the
  topsoil is the strip taken off both; the layers above are `layer.*`, so no volume is in two of them (T-297).
- `layer.<code>.volume`: a section's area polygon (`areas`, see `sections.md`) at every swept section,
  integrated by average end area, along the centroid's path in a curve (T-309, `earthworks.md`), over the pairs that
  the volumes use. A pair with a no-ground or a structure
  section is skipped, and no layer is bridged across a region.
- `surface.<code>.area`: the area of the corridor surface triangles of one link code, per region, from the
  same joins the surface uses.
- `section.<name>`: a section's own quantity (`quantities`), per region, with `length` the region's length.
  Where a parameter it reads changes along the track, by a table or with the curve, the value is the mean over the
  region of what the expression gives at each section (T-320), so `mass_per_metre * length` is the mass laid.
- **Where a junction lies** (T-297). The junction counts its own rails, sleepers and fastenings, so a section
  leaves out the ranges that the track's drawing leaves out: its quantities whose name begins with `rail`,
  `sleeper`, `fastening` or `ballast`, and its layers named so (`ballast`, `ballast_2`). A section of two tracks
  loses only the share of the track the junction is on. The formation, the sub-ballast, the earthworks and the
  cable trough run through. The ballast under a turnout is not measured by the junction yet, and is in no code.
- `item.<name>.count`: one per placed object of the item. For an assembly, one per flattened part, with the
  part's own item name.
- `item.<name>.<quantity>`: the item's `quantities` expressions, with the object's parameters in scope. For an
  assembly, each part is evaluated with its own parameters.

- `junction.count`: one per junction, at its station on its main track.
- `junction.rail.<role>.length`: the length of the junction's rail lines of each role. A line's length is the
  chord sum of its (s, y) points put on the plan by the main track, which is the solver's rail length as its
  components define it. The arc differs from the chord by about 1e-8 m per 0.25 m on a 190 m radius.
- `junction.bearer.count` and `junction.bearer.length`: the solver's bearers.
- `structure.<kind>.length`: a bridge, tunnel or wall over its range; a culvert as a point at its crossing.
- `structure.bridge.deck_area`: the range's length times the deck's width.
- `structure.bridge.pier.count` (one per pier, at its station) and `structure.bridge.pier.height` (the same
  pier's height; no record where the layout has no ground under the pier, which is listed in `not_measured`
  with the reason `no_ground`).
- `structure.tunnel.portal.count`: one per portal, at the tunnel's end.
- `structure.wall.face_area`: the face, the height integrated along the wall's range.
- `cable.…`: the pieces of the cable routes and the cables, listed in [cables](cables.md#quantities) (T-282).

A record along a track carries its region's range or the object's station (`s_from == s_to`). A world-anchored
object has `track_id`, `s_from` and `s_to` all `None`. A design with no current corridor has no earthworks,
layer, surface or section records; the run lists what it measured.

Each point an area names takes its code in turn: the k-th time a code is named, it takes the k-th point of that
code in component order (ADR 0027 §3). Fewer points of a code than the area names is refused with
`section.area_points`.

## Station-range splits

`split(records, track_id, breakpoints)` cuts a track's records at the breakpoints into ranges `[b_k, b_k+1)`, the
last closed at the track's end (`coypu_design/quantities/split.py`):

- a volume by average end area is split pair by pair, with the area at a breakpoint interpolated linearly in
  station between the pair's two sections, so the parts of a pair sum to its volume. A volume keeps its per-pair
  areas in `pairs` (float64 arrays), which are not compared and never sent on the wire;
- a per-length quantity (`track.length`, `section.*`, `surface.*`, a structure's length or area) is split in
  proportion to each range's length, less the part of it a junction takes (`without`, T-297). One that changes along
  the track (T-320) carries its `course`, its rate at each section, and each range takes the rate's integral over it, so
  the parts sum to the whole;
- a point quantity goes to the range that holds its station, and a station on a breakpoint to the range that
  starts there;
- a record on another track, or with no station, is kept whole with no range (the `no station` row).

A breakpoint that is not finite is refused with `quantities.breakpoint`.

## Grouping

`group(records, keys, filters=None, *, variant_id=None) -> Grouping` partitions the selected records into groups
by an ordered tuple of keys:

- `wbs` (optionally `("wbs", depth)`, the code cut to its first `depth` parts), `track`, `range`, `variant`,
  `status`, `stage`, `mode`, `code`.

A filter maps a key to one value or a list of values. A WBS code matches itself and its descendants, a code may
end with `*`, and a range `(from, to)` keeps the records lying within it.

- Each group's sum per `(code, dimension)` is `math.fsum` over its records.
- A grouping's total is `math.fsum` over all the selected records, never over the subtotals. So any grouping's
  total equals the sum of its groups to rounding, and two groupings of the same records share their total.
- Groups are sorted by their keys. A missing value sorts last and is labelled `unassigned`, or `no station` for
  a track or a range. A range is labelled `lo to hi`.
- An unknown key is refused with `quantities.unknown_key`; a WBS depth below one with `quantities.key_depth`.

## Methods

- `quantities.compute {job_id, variant?}`: a job. It computes the active variant's records in a worker thread,
  with progress per family (`job.progress`, phases `track`, `corridor`, `items`, `junctions`, `structures`) and
  a cancel checked between the steps. A result is held by `(variant, history position, WBS template hash)`; a run
  for a held key answers `cached: true` at once. A finished run sends `quantities.updated {variant_id,
  history_position}` after its reply. Only the active variant is computed: another is refused with
  `quantities.variant_not_active`.
- `quantities.get {variant?, group_by, filters, breakpoints?, include_records?}`: a read of the named variant
  (default the active one). It answers the grouping of that variant's held result at the current history
  position, or else the newest result the variant holds, with `stale: true`. The reply carries the groups, the
  total, the record count, `not_measured` and, with `include_records`, the records (after the split). A design
  edit changes the history position, so the read is stale until a new run finishes. An undo to a held position
  answers that result again, unstale.

A quantity result is derived data: neither method changes the document or the history. The pairs of a volume
are not on the wire. `quantities.compute` computes the active variant only; a named variant that is not active is
refused. `quantities.get` reads any variant of the project: a variant that is not active answers the result it
held, and a non-active variant that holds none is refused with `quantities.no_result`. The active variant with no
held result is answered empty (`history_position` null, `stale` true).

## Comparison (T-212 Part B)

`compare(a, b, keys=(), filters=None, *, pricelist=None) -> Comparison` (`coypu_design/quantities/compare.py`,
ADR 0027 §7) sets two quantity results side by side.

- Each side's selected records are grouped by `keys`, with the keys and filters of the grouping above.
- Before grouping, each record of `a` along a track whose lineage `b` holds takes `b`'s id for that track. The two
  sides then share the track's groups, labelled with `b`'s id, and a `track` filter names `b`'s id.
- Within a group the records pair by `(lineage, code)`, never by entity id, so an object copied into a variant
  compares with its original (ADR 0014). A pair's records are summed with `math.fsum` on each side. Rows are
  sorted by code, then lineage.
- A group's sums per `(code, dimension)` and the total are `math.fsum` over each side's records, as a grouping's
  are, and the difference is `b − a`. So the total's difference is the difference of the two variants' totals.
- A pair or a group found on one side only shows zero for the other side: nothing is dropped.
- With a price list, each side is priced by `estimate` (`pricelist.md`) over the same records and groups. The
  lines pair by group and item code; a line on one side only shows zero quantity and amount for the other, and
  an amount's difference is exactly `b`'s amount less `a`'s.

`quantities.compare {variant_a, variant_b, group_by, filters, with_amounts?}` is a read. It compares the newest
result each variant holds, as `quantities.get` reads it, and computes neither.

- A variant that holds no result is refused with `E_NOT_FOUND` and `quantities.compare_missing {variant}`; an
  unknown variant with `E_NOT_FOUND`.
- `stale` is true when either side's result is not of the current history position.
- With `with_amounts` the active price list prices both sides: the reply adds `amounts` (labels, item code, name,
  unit, each side's quantity and amount, and the difference, as decimal texts), the list's hash and currency, and
  each side's estimate total with their difference. With no active list it is refused with
  `pricelist.none_active`.
- Grouping by `variant` gives each side its own group, so nothing pairs across them.

## Errors

Every sentence is keyed in `coypu_design/message_keys.py` (ADR 0019):

- `quantities.unknown_measure`, `quantities.unknown_key`, `quantities.key_depth`, `quantities.dimension`,
  `quantities.breakpoint`, `quantities.variant_not_active`, `quantities.no_result`,
  `quantities.compare_missing`;
- `section.area_points`, `section.quantity_unit`, `section.quantity_value`.

## Budgets

Measured on the Kralupy model at scenario-1 size (two tracks, sections, a catenary array, both corridors swept),
`tests/test_quantities_budget.py`: `quantities.compute` at most 3 s, `quantities.get` with two grouping keys at most
100 ms. `quantities.compare` with two grouping keys at most 1 s; `tests/test_quantities_compare.py` holds it to
100 ms, so the read runs on the event loop (ADR 0003's addendum). The surface areas are vectorised (F163); their
per-quad reference is in `tests/test_section_areas.py`.
