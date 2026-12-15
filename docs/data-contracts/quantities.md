# Quantities (T-211 Part A)

The quantity engine turns a variant's design into quantity records: one record per measured quantity, with
its code, dimension, SI value, where it lies along a track, its status, stage and WBS node, and the facts the
price items of T-212 match on. The code is `coypu_design/quantities/` (pure: no I/O, no protocol). It reads
the model only through the `QuantityView` protocol (`view.py`). The server implements that protocol in Part B;
the backend tests implement it over an open project (`backend/tests/quantity_support.py`). The rules follow
ADR 0027.

## Records

`Quantity` is frozen, with these fields:

- `entity_id`, `lineage`, `code`, `dimension`, `value` (float64, SI);
- `track_id`, `s_from`, `s_to`: set for a quantity along a track, else `None`. A point quantity has
  `s_from == s_to`;
- `status`, `stage_id`, `wbs_code` (the effective WBS of T-210, `None` when unassigned), `mode`;
- `source`: the rule that made it, such as `corridor.volume`, `section:<sha256>.rail_length`, or
  `item:catenary_mast_h.steel_length`;
- `facts`: the T-210 match facts (`kind`, `item`, `ifc_class`, `mode`, `status`).

`dimension` is one of `length`, `area`, `volume`, `mass` and `count`. A count is dimensionless: the unit `pcs`
is the count dimension, so a `length / 0.6 m` is a count.

`QuantityResult` is frozen, with `variant_id`, `history_position`, `records` (sorted by `entity_id`, `code` and
station), `not_measured`, `wbs_template_hash` and `section_hashes`:

- `not_measured` lists the entities that declare no measure in the run, with their kind. Objects and generators
  are not listed, and neither is a design that is a track. A generated design (a junction's leg) is listed,
  because Part A has no measure for it;
- `section_hashes` are the SHA-256 of the sections the corridors read, sorted;
- `wbs_template_hash` is the hash of the active WBS template, or `None`.

## Measures

`compute(view, variant_id, *, measures=ALL)` runs the families `track`, `corridor` and `items`
(`ALL_MEASURES`). An unknown family is refused with `quantities.unknown_measure`.

- `track.length`: each track design over its station range.
- `earthworks.cut`, `earthworks.fill`, `earthworks.topsoil`: the corridor volumes of each section region, with
  the structure spans excluded (T-195). The records equal `corridor.volumes` of the region.
- `layer.<code>.volume`: a section's area polygon (`areas`, see `sections.md`) at every swept section,
  integrated by average end area over the pairs that the volumes use. A pair with a no-ground or a structure
  section is skipped, and no layer is bridged across a region.
- `surface.<code>.area`: the area of the corridor surface triangles of one link code, per region, from the
  same joins the surface uses.
- `section.<name>`: a section's own quantity (`quantities`), per region, with `length` the region's length.
- `item.<name>.count`: one per placed object of the item. For an assembly, one per flattened part, with the
  part's own item name.
- `item.<name>.<quantity>`: the item's `quantities` expressions, with the object's parameters in scope. For an
  assembly, each part is evaluated with its own parameters.

A record along a track carries its region's range or the object's station (`s_from == s_to`). A world-anchored
object has `track_id`, `s_from` and `s_to` all `None`. A design with no current corridor has no earthworks,
layer, surface or section records; the run lists what it measured.

Each point an area names takes its code in turn: the k-th time a code is named, it takes the k-th point of that
code in component order (ADR 0027 §3). Fewer points of a code than the area names is refused with
`section.area_points`.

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

## Errors

Every sentence is keyed in `coypu_design/message_keys.py` (ADR 0019):

- `quantities.unknown_measure`, `quantities.unknown_key`, `quantities.key_depth`, `quantities.dimension`;
- `section.area_points`, `section.quantity_unit`, `section.quantity_value`.

## Not yet in Part A

Junctions, structures, assembly sub-parts of junctions, station-range splits, and the `quantities.compute` job
and its cache are Part B. Junction legs are listed in `not_measured` until then.
