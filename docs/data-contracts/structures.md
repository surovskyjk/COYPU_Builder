# Structures: bridges, tunnels, culverts and walls over station ranges (T-195)

ADR 0022 (placement and anchoring) and ADR 0018 (sections, corridors, earthworks). The pure code is
`backend/packages/design/src/coypu_design/structures/`: `schema.py`, `family.py`, `layout.py`, `earthworks.py`,
`mesh.py` and the example catalogue in `catalogue/`. The rows are
`backend/packages/document/src/coypu_document/structure_rows.py`. The commands and reads are
`backend/packages/server/src/coypu_server/structure_*.py`. The wire methods are in
[the protocol reference](../protocol/ipc.md). The client is the addon `client/addons/coypu_structures/`.

A structure stands on one design's track over `[s_from, s_to]`, in absolute metres. It is built from a family,
named by the SHA-256 of its text, with the family's parameters, some of them overridden by the placement.

## Families: `coypu/structure/1`

A family is a definition in the restricted YAML of [the definition language](definition-language.md), with its
caps (1 MiB, 25 000 nodes, no anchors, aliases, merge keys or tags). Its identity is the SHA-256 of its UTF-8
bytes. A project keeps the text of every family one of its structures names in the `definition` table, of kind
`structure`, so a project opens without any catalogue.

| Field | Value |
|---|---|
| `schema` | `coypu/structure/1` |
| `name` | `^[a-z_][a-z0-9_]{0,63}$` |
| `description` | one sentence |
| `kind` | `bridge`, `tunnel`, `culvert` or `wall` |
| `modes` | the modes the family serves (`heavy_rail`, `light_rail_tram`, `trolleybus`, `road_service`) |
| `parameters` | the kind's parameters below, each a plain SI number: metres, degrees for the skew |

Each kind needs these parameters and shapes. A placement may override any parameter, and the same rules apply.

| Kind | Parameters | Shapes |
|---|---|---|
| `bridge` | `max_span_m` > 0; `abutment_length_m`, `foundation_depth_m` (below the ground), `formation_depth_m` (top of rail to the formation on the deck), each ≥ 0; optional `max_spans`, a whole number ≥ 1; optional `deck_left_m` and `deck_right_m` > 0, how far the placed deck reaches left and right of the axis (its points on that side scaled across, T-252) | `deck`: a closed polyline `(y, z)` relative to the formation at the axis, whose lowest point is the soffit; `pier`: `width_m` along the track, `length_m` across it |
| `tunnel` | `portal_length_m`, `cover_m` (the ground needed above the crown), each ≥ 0 | `profile`: a closed polyline `(y, z)` relative to the top of rail, whose highest point is the crown |
| `culvert` | `skew_deg` in −60…60 (the angle of its centre line from square across the track); `extension_m` ≥ 0 (beyond each embankment toe) | `opening`: `shape: box` with `width_m` and `height_m`, or `shape: pipe` with `diameter_m` |
| `wall` | `side` 1 (left) or −1 (right); `freeboard_m` ≥ 0 (above the retained ground); `thickness_m` > 0 | none |

A refused family, parameter or placement is a `StructureError` with a stable key and the raw values its
sentence names (ADR 0019): `structure.definition`, `structure.not_text`, `structure.parameter_missing`,
`structure.unknown_parameter`, `structure.parameter`, `structure.shape_missing`, `structure.shape`.

### The example catalogue

The seven families in `catalogue/` are examples. Their values are round numbers made up for the files, not
taken from any standard or rule book, and each file opens with a header that says so:
`bridge_beam_spans_max30`, `bridge_frame_single_span`, `tunnel_single_track`, `tunnel_double_track`,
`culvert_box_2x2`, `culvert_pipe_1_2` and `retaining_wall_l`. A family a project holds in its `definition`
table, under another hash, is listed beside them.

## Layout

`layout(family, params, alignment, ground, s_from, s_to, toes=, sections=)` is pure. Every position is the
backend's: the client draws it and computes none of it.

- **Bridge.** The abutments are `[s_from, s_from + abutment]` and `[s_to − abutment, s_to]`. Between them the
  spans are equal and as few as fit `max_span_m` (`span_stations`: equal to 1e-9). A pier stands at each inner
  span boundary, none at an abutment. Its top is the soffit (rail − `formation_depth_m` − the deck's depth),
  and its foot is the ground there minus `foundation_depth_m`. A pier with no ground under it has no foot and
  is reported with `structure.no_ground`. `max_spans` refuses a range that needs more spans
  (`structure.too_long`).
- **Tunnel.** The portals are `portal_length_m` at each end. Wherever the ground lies less than `cover_m` above
  the crown, the layout warns `structure.low_cover` over that run of stations, with the run's ends as its
  arguments.
- **Culvert.** Its centre line crosses the track at `s_from`, turned by the skew. It reaches the embankment's
  toes on the corridor's section there, plus `extension_m` beyond each. Its length is reported. Without a built
  corridor it warns `structure.no_corridor`.
- **Wall.** One row per corridor section in the range: the station, the offset of the formation edge, and the
  wall from the lower of the edge and the ground up to the higher plus `freeboard_m`.

A range must lie on the track (`structure.station_range`) and be longer than the two abutments or portals
(`structure.too_short`).

## Earthworks (contract 3)

- **A bridge or a tunnel** clears the corridor's earthworks over its cleared range: `[s_from + abutment,
  s_to − abutment]` for a bridge, the range minus its portals for a tunnel. A section strictly inside the
  cleared range is flagged 32 (`structure`, [sections](sections.md)): its areas are 0 and the ground stays.
  Volumes skip a pair with a flag-32 section, as they skip flag 1, and report the runs as `structure_spans`.
  The sweep puts a key station at each end of a cleared range.
- **Abutments and portals** keep their earthworks.
- **A culvert** leaves the earthworks as they are and reports its own length.
- **A wall** replaces the slope on its side by a vertical face over its range: the daylight ends at the
  formation edge's offset, at the ground's height. The volume uses that walled section.
- `alignment.ground_profile` applies the same: a station inside a cleared range is flag 32 with zero areas.

## Storage

A structure is a design row (ADR 0014 §5): an `entity` row of kind `structure` in a variant, with a lineage and
a status. Its `data` is canonical JSON (sorted keys, no NaN):

| Member | Value |
|---|---|
| `guid` | the structure's GUID |
| `name` | its name |
| `alignment_id` | the design it stands on, in the same variant |
| `s_from`, `s_to` | the range, absolute metres |
| `family` | the SHA-256 of the family's text, or null |
| `parameters` | the overrides of the family's parameters |
| `model` | the SHA-256 of an imported model (T-192), or null. It is stored and read back; until T-192 a placement with a model is refused with `structure.model_not_available` |
| `flags` | the keys of what is wrong with it: `structure.station_outside`, `structure.alignment_missing` |

The project file check refuses a structure whose family hash is not in the `definition` table.

## Follow (contract 4, ADR 0022 §6)

A design edit (`design.edit`, `design.set_spacing_rule`, a CSV import onto a design) runs these steps, in this
order, in one revision:

1. the derived tracks regenerate;
2. the section regions follow;
3. the rows are stored;
4. the placed objects follow (T-191), and the structures follow next to them;
5. the revision commits;
6. the corridor's span rebuild gets each moved structure's old and new range, so the sweep rebuilds them;
7. the live checks run.

A structure's ends are remapped through the edit's span: an end before the span stays, an end inside it moves
in proportion, and an end after it moves by the span's change of length. A range that leaves the track is
flagged `structure.station_outside` and kept; a change that puts it back on the track clears the flag. Deleting
a design flags its structures `structure.alignment_missing`, in the same change. A flagged structure is neither
drawn nor applied to the earthworks.

The junction commands (`junction.place`, `junction.set`, `junction.delete`) run the same follow after they
solve their junctions (integration 8). A regenerated leg and a carried continuation each change as one span
over their whole length, so a structure on a leg that a new family shortens moves in proportion and stays on
the leg. A leg dropped with its junction flags its structures `structure.alignment_missing`. The replies carry
`spans` and the live checks, as a design edit's do.

## Profile and bands (contract 5)

- `alignment.ground_profile` returns `structures`: for each structure on the design, its kind, name, range and
  cleared range, and the lines the profile draws: the deck `soffit` as `(station, height)` points, the `piers`
  (`station`, `top_h`, `bottom_h`, `ground_h`), the `abutments`, the tunnel's `portals` and `crown`, its
  `low_cover` runs, and the wall's `wall_top`.
- `alignment.bands` returns `structures`: `id`, `kind`, `name`, `s0`, `s1` and `flags` for each structure in its
  range. The client's bands strip draws them as the Structures row.
- The profile draws the soffit and the crown as lines, each pier as a vertical from its top to its foot (to the
  ground when it has no foot), and leaves the earthworks unshaded where a structure clears them.

## Meshes

`structure.mesh` and `structure.preview` send a mesh as three blobs: `vertices` and `normals` (`<f4`, n × 3) and
`indices` (`<i4`). The vertices are in Godot axes, relative to `mesh.origin`, a 512 m tile corner relative to
the Project Base Point, and the triangles are wound clockwise seen from outside, Godot's front face.
`structure.preview` is coalesced: one runs at a time, a newer request supersedes an older one, and a range the
family cannot take answers with its key and sentence instead of a mesh.
