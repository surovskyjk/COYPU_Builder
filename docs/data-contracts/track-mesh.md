# Track mesh (T-120)

Two swept rails plus one default ballast prism for an `Alignment`, chunked and tile-local (ADR 0004). This
is the format T-121 consumes to build the client-side track scene; sleepers are not part of it (T-121 places
them itself, as a `MultiMesh` driven by the frame table — ADR 0007 puts per-instance placement in the
client). Read `docs/data-contracts/coordinate-conventions.md` first for the station/frame/Godot-axis
conventions this document builds on.

## Why this exists

`lrs.frames()` already gives a dense, oriented track-plane centre per station (`origin`, `tangent`, `left`,
`up`, `roll`) — the same table `alignment.frame_table` streams for bogie posing. This module turns that into
*surfaces*: a 2-D cross-section swept along the frame table, triangulated, with every vertex stored relative
to its own chunk's tile origin so a standard float32 Godot build never shimmers, regardless of corridor
length (ADR 0004). It never re-derives the track plane — every vertex is `origin + y·left + z·up` for some
`(y, z)` from a `Profile`, exactly `lrs.to_xyz`'s definition.

## Profiles: `coypu_io_mesh/profiles.py`

```python
@dataclass(frozen=True)
class Profile:
    name: str
    points: np.ndarray   # (k, 2) float64, (y, z), metres
    closed: bool
```

`y` is the LRS lateral offset (left-positive), `z` is the LRS normal offset along `up`. **`z = 0` is the
track plane itself** — the plane through both rail heads that `frames().origin` sits on. `closed=True` means
the polyline wraps (point `k-1` connects back to point `0`); both rail and ballast profiles are closed rings,
swept into a thin shell (a "tube"), not a solid.

### Rail — **not a UIC60 section**

`rail_profile(gauge_mm, rail_height_m=0.172)` returns two `Profile`s (`rail_left`, `rail_right`): a
10-point head/web/foot silhouette (`_rail_silhouette`), head top at `z=0`, foot bottom at `z=-rail_height_m`.
The silhouette is symmetric about its own local `y=0` before translation, so each rail's head-top-corner
pair (profile points 0, 1) averages to exactly its rail's `y`-centre — the value the acceptance test measures
directly from emitted vertices, not from the construction formula.

Each rail is translated to `y = ±(gauge + RAIL_HEAD_WIDTH_M) / 2` (`RAIL_HEAD_WIDTH_M = 0.072 m`, the
silhouette's own head width), so the two rail heads are `gauge` apart at their inner edges. `gauge` comes
from `CantProfile.gauge_mm` — **not** `superelevation_base_mm` (the rail-head-*centre* distance cant uses
for its torque arm, 1500 mm by convention even at 1435 mm gauge). Using `gauge_mm` directly is what makes the
tram fixture's 1000 mm gauge (and its own, different, `superelevation_base_mm = 1100 mm`) work with no
branch: the rail placement only ever depends on the one number every `Mode` already carries.

The dimensions (head/web/foot half-widths, head/foot depths) are fixed module constants, chosen to *look*
like a rail in a viewport at reasonable zoom — they are not sourced from any rail catalogue and must never be
read as one.

### Typed rails (T-279)

`typed_rail_profile(gauge_mm, kind, height_m, head_width_m, foot_width_m)` gives the two rails of a rail type: a
flat-bottom rail of 14 points (a bevelled head, a web and a tapered foot) or a grooved street rail of 18, its groove and
lip on the gauge side. The head's top stays at `z = 0` and the heads' inner edges stay one gauge apart, whatever the
sizes (`rail_centre_m` is each rail's centre). Points 0 and 1 are the ends of the running surface, so `u` runs over it from 0:
the client draws the bright running band on the first 5 cm of `u`.

The wire method, the glTF scene and the IFC export give the baker the track's **ranges** (below). Each rail is then swept with its
range's profile, one tube per stretch of one profile (`ProfileSpan`), the ring at a change of profile belonging to
both tubes, whose ends are open. The ballast's top lies 30 mm (`BALLAST_BELOW_SEAT_M`) below the range's rail seat. Without
ranges the baker gives the plain silhouette above, bit for bit.

### Ballast

`ballast_profile(gauge_mm, shoulder_m=0.4, depth_m=0.5, side_slope=1.5)` returns one closed 4-point trapezoid:
top half-width `gauge/2 + shoulder_m`, bottom half-width widened by `side_slope` (horizontal run per metre of
depth) over `depth_m`. **The top is pinned to `z = -DEFAULT_RAIL_HEIGHT_M`** (the rail base level), *not*
`z = 0`. This is a deliberate simplification: sleeper thickness is not modelled anywhere in this task (T-121
places sleeper meshes independently, from the frame table, with no coordination back to this baker), so
"sleeper underside" has no independent datum to pin to. Placing the ballast top at the rail base keeps the
two surfaces from overlapping (a literal `z=0` top would put the ballast prism *through* the rail heads) —
it does not claim to model an actual sleeper's thickness or footprint. One shape, no interval variation, no
cess or ditches (out of scope, per the roadmap's fidelity decision).

**With ranges the bed follows the section (T-290).** `range_ballast(gauge_mm, item)` makes a range's bed:

- Its half width at the top is `TrackRange.ballast_half_width_m`: half the sleeper's length and the shoulder. The
  shoulder is the section's `ballast_shoulder`, or what its `ballast_crown` (a half width from the axis) leaves beside
  the sleeper, never less than 0; 0.2 m where the section names neither. A track without sleepers takes the length of
  the longest type, 2.6 m.
- Its sides run `ballast_run` metres out for each metre down: the section's `ballast_run`, or 1 over its
  `ballast_slope`; 1.5 where it names neither.
- A street track, grooved rails with no sleepers, has no bed (`has_ballast`): the `ballast` surface is empty there,
  with a vertex count of 0 where a whole chunk has none.

**With a section's own bed it is the swept section's (T-320).** `beds` gives the baker `BedSpan`s: the stations of the
track, a bed and a key. The bed is `coypu_design/track/beds.py: TrackBed`, one `ballast` area of a section on its own
track or on the one a role binds to it. At each ring's station the baker asks it for the outline, which the section's
evaluator gives (`evaluate.place_sections`, without daylight, ground or a built corridor). So the drawn bed follows the
tables along the track, one bed or two, the wider and raised crown of welded rail in a curve, and the cant.

- The rings stand where they stood, with one more at each table point and each end of a ramp. A bed span also ends a
  tube.
- The section is evaluated at nodes, not at every ring (`track/bed_shapes.py`): at every place where the track, its cant,
  another track or a value along the track changes, and at most 10 m apart between them. Where the nodes do not lie on one
  line they stand 1 m apart, and a ring beside a jump is evaluated itself. Both tracks of a double section read the same
  nodes. Every ring lies within 0.5 mm of the evaluated section (`tests/test_bed_nodes.py`).
- The bed lies 3 mm (`BED_SINK_M`) below the section's outline, so it does not flicker against the corridor's surface.
- An area's outline has more points than the trapezoid. Over a double track with one bed each track draws its own half.
- Where the section gives no outline (a part left out, a section that cannot be read), the range's trapezoid is drawn.
- `TrackRangeDTO.beds_key` names what the beds along the track are made from, in every range of a reply. A client
  that finds another text draws the track again: a table changes no plain size of a range.

## Sweeping: `coypu_io_mesh/sweep.py`

```python
def sweep_profile(profile: Profile, frames: TrackFrames) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    ...  # -> (vertices, normals, uvs), float64, absolute domain (E, N, H)

def tube_indices(n_stations: int, k: int) -> np.ndarray:
    ...  # -> flat (m,) int32 triangle indices
```

`sweep_profile` is row-major with the profile point index varying fastest: row `i*k + j` is `frames` row `i`,
profile point `j`. `vertices[i*k+j] = frames.origin[i] + y_j·frames.left[i] + z_j·frames.up[i]` — this is the
one place vertex positions are computed, and it calls `lrs.frames()` for the geometry, never re-implementing
curvature/cant/gradient math.

**Normals** are the profile's own outward 2-D normal (per-vertex, averaged from its two adjacent edges, sign
picked automatically from the profile's shoelace winding, so the normals are right for either point order) rotated
into `(left, up)`, with **no tangential component**. The triangle order does not correct itself: see the
winding paragraph below. This is an accepted simplification: a
true swept-surface normal picks up a small tangential term from curvature/torsion between stations, but at
the station spacing this baker uses (`bake_stations`' chord-error refinement, ≤2 mm by default) the faces are
already near-planar, so the omitted term is negligible for shading and not worth the extra derivative math.

**Sharp corners (T-300).** A profile is `round` or not. The track's rails and ballast are `round`: one normal
per profile point, as above. In any other profile, such as a platform's section, a corner that turns by more
than `CREASE_DEG` (30°) stands twice in the ring, once with the normal of each edge, so its faces are flat.
`ring_of(profile)` gives that ring, and `profile_indices` its triangles.

**UVs**: `u` (`uvs[:, 0]`) is accumulated perimeter distance around the profile starting at point 0 —
monotone by construction, independent of `frames` entirely. `v` (`uvs[:, 1]`) is the row's **absolute
station** in metres — the same quantity for every profile point in a ring, and (because chunk boundaries
share their station value exactly, see below) identical across a chunk seam, so a repeating texture never
stretches or resets. `v` is stored float32 on the wire; at Kralupy's ~18000 m stations that resolves to
about 1 mm — fine for a texture coordinate, not a claim of positional precision (the same trade-off
`alignment.frame_table`'s `station` blob documents).

`tube_indices` triangulates each `(ring_i, ring_i+1)` quad as `(a, b, c)` + `(b, d, c)` for
`a=(i,j) b=(i,j+1) c=(i+1,j) d=(i+1,j+1)` (indices mod `k` on the profile axis). This winding is
counter-clockwise as seen from outside only for a **counter-clockwise-authored** simple (non-self-intersecting)
closed profile: it is derived once algebraically from the right-handed `(tangent, left, up)` frame, and a
clockwise profile reverses it. `profiles.py` authors every profile counter-clockwise, and the baker relies on
that. `bake_track_mesh` then swaps the last two corners of every triangle, so the chunks that leave the backend
are **clockwise as seen from outside**, Godot's front face (T-161, F76). That holds only for a
counter-clockwise-authored profile: a future clockwise profile would come out inside-out. The vertices, normals
and UVs are not changed by that swap.

## The track's ranges: `coypu_design/track/types.py` (T-279)

`TrackRange` is a stretch of a track with one sleeper type and its sizes and spacing, one fastening and one rail profile.
`track_ranges(start, end, mode, regions)` makes them from the design's section regions (`sections.md`), with the mode's
default between them, so they cover the track without a gap; `coypu_server/track_detail.py: ranges_of` is the one reader for
the wire, the glTF scene and the IFC export. An import has no sections of its own, so it is one default range.

**The second track of a double section (T-290).** Where another design's section carries this track, that is, a component
in the track's plane has the track as its target, the track takes that section's types and bed over the region. The region's
ends are read at their feet on this track. The track's own regions come first, and the carried ones fill the gaps between
them; only designs of the track's own variant count.

**One sleeper rule.** The sleepers of a range stand at `grid_start + k * spacing` in `[from, to)`, and at `to` too in the
last range (`sleepers.run_stations`). `sleepers.lay_out` sets the grid starts: a range with its neighbour's spacing goes on with
its grid; one with another spacing starts at the neighbour's next grid station at or past the boundary, so the step over the
boundary is the neighbour's own, with no double and no missing sleeper. The first range, and one after a range without sleepers,
starts at its own start. `shared/golden/sleepers.json: range_cases` pins it for both sides.

**In the client.** A chunk has one `SleeperField` for each range it reaches (`SleeperMeshes`: at most 60 triangles, the
type's body), and a corridor one `FasteningField` for the sleepers within 60 m of the camera (`FasteningMeshes`: at most
700 triangles with the sleeper's), one `MultiMesh` for each type in sight. A sleeper's frame is the track's, lowered by the rail's and the
fastening's height, so its rail seat is y = 0 and a pad's top is the rail's foot. The main corridor asks for the ranges again after a
`document.changed` that names its design, or another alignment, without a span, and is built again when they differ.

**A rail at a distance (T-290).** A running rail is drawn by `track_rail.gdshader`: the bright band on the first 5 cm of `u`,
and the two edges of the head's top (`u` under 8 cm) moved on the screen until the top is 1.6 pixels wide, the far edge up
and the near edge kept. The least width is full to 200 m and gone at 800 m, and off in shadows and in an orthogonal view.

**In the exports and quantities.** The IFC export sweeps the rails and boxes the sleepers with the range's sizes and gives both the
type's name as `ObjectType`, where the section names a type or a size; elsewhere the file is as before. A sleeper stays one box
whatever its type. The records `section.*` have the type names as the fact `track_types`, which a price item can match
(`wbs.md`, `track_type`).

## Chunking and tile origins: `coypu_io_mesh/track.py`

```python
def bake_track_mesh(
    alignment, *, chunk_length_m: float = 250.0, spacing_m: float = 1.0, max_chord_error_m: float = 0.002,
    gauge_mm: float | None = None, pivot: RotationPivot | None = None,
) -> tuple[MeshChunk, ...]: ...
```

`gauge_mm` defaults to `alignment.cant.gauge_mm`; `pivot` defaults to `alignment.cant.pivot` — same defaulting
convention as `lrs.frames`. Stations are `bake_stations(alignment, spacing_m, max_chord_error_m)` (the exact
chord-error-refined set the frame table uses) **unioned with the exact chunk-boundary stations**
(`station_start + i · chunk_length_m`, clamped, last one snapped to `station_end`) — the union guarantees
every cut lands on a station that is actually sampled, not interpolated. A remainder shorter than `spacing_m`
past the last full chunk is folded into that chunk (T-254), so no chunk is a single ring with no triangle.

**Chunk boundaries are forced bit-identical.** After splitting the unioned station set at each boundary, the
first and last station of every chunk's slice is overwritten with the boundary value itself (`chunk_stations[0]
= s_lo`, `chunk_stations[-1] = s_hi`), so chunk `i`'s last frame row and chunk `i+1`'s first frame row are
computed from the *exact same float64 station*, not two near-duplicates left over from the union/dedupe step.
Because `lrs.frames()` and `sweep_profile()` are stateless per row (no cross-row coupling, verified by
inspection of `curvature_side`'s neighbour search — it searches the *alignment*, not neighbouring rows of the
same batch), this guarantees the two chunks' shared ring is not just close but **identical** in absolute
domain space, before any float32 cast. `backend/tests/test_track_mesh.py` asserts the boundary stations
compare exactly equal (`==`, not `approx`) for this reason, and separately checks the actual wire-shaped
(float32, tile-local) vertices reconstruct to the same world position within float32's own resolution — the
two checks target different layers of the pipeline on purpose.

**Tile origin**: for each chunk, `tile_origin` is `frames(alignment, [mid_station]).origin`, rounded to the
nearest whole metre (`np.round`), where `mid_station = (station_start + station_end) / 2`. Every vertex in
that chunk is `sweep_profile`'s absolute-domain vertex minus `tile_origin`, mapped to Godot axes
(`domain.crs.vector_to_godot`) and cast to float32. A 250 m chunk therefore has vertex magnitudes under
~150 m, where float32 resolves to a fraction of a millimetre — comfortably inside ADR 0004's budget.

**Chunk-local baking (T-185).** `track_mesh_layout(alignment, ...)` takes the same arguments as
`bake_track_mesh` and returns a `TrackMeshLayout`: the boundaries, the whole station set, each chunk's run of
it (`first`, `stop`), the tile origins (all middle stations in one `frames` call) and the profiles. It sweeps
no profile, so each chunk's `vertex_count` (rings × profile points) and `index_count`
((rings − 1) × profile points × 6) come from the sample grid alone (`TrackMeshLayout.surface_counts`).
`bake_track_chunks(layout, chunk_indices)` sweeps only the chunks named, and `bake_track_mesh` is
`bake_track_chunks` over every chunk, so a chunk baked alone is bit-identical to the same chunk of the whole
bake. `backend/tests/test_track_mesh_chunks.py` proves that against a whole-corridor reference bake written
out apart from the module, for every chunk of Kralupy, the three synthetic designs of
`shared/golden/alignment_design.json` and the tram fixture.

```python
@dataclass(frozen=True)
class MeshChunk:
    chunk_index: int
    station_start: float
    station_end: float
    tile_origin: np.ndarray   # (3,) float64 (E, N, H), project CRS — NOT Godot axes
    vertices: np.ndarray      # (n, 3) float32, Godot axes, relative to tile_origin
    normals: np.ndarray       # (n, 3) float32, Godot axes, unit
    uvs: np.ndarray           # (n, 2) float32
    indices: np.ndarray       # (m,) int32, clockwise from outside (Godot's front face)
    surface: str              # "rail_left" | "rail_right" | "ballast"
```

One `MeshChunk` per `(chunk_index, surface)` pair — three per chunk. `MeshChunk.tile_origin` stays in the
project CRS (domain axes); the wire result maps it to Godot axes, relative to the project base point, exactly
like every other position that crosses the boundary (`domain.crs.points_to_godot`).

## Wire method: `alignment.track_mesh`

```python
class AlignmentTrackMeshParams(msgspec.Struct, frozen=True):
    alignment_id: str
    chunk_length_m: float = 250.0
    spacing_m: float = 1.0
    chunk_index: int | None = None     # None = all chunks
    metadata_only: bool = False        # True = every chunk's info, no blobs
    chunk_indices: list[int] | None = None  # several chunks in one reply (T-185); not with chunk_index

class TrackMeshChunkInfo(msgspec.Struct, frozen=True):
    chunk_index: int
    surface: str
    station_start: float
    station_end: float
    tile_origin: tuple[float, float, float]   # Godot axes, relative to the project base point
    vertex_count: int
    index_count: int

class AlignmentTrackMeshResult(msgspec.Struct, frozen=True):
    alignment_id: str
    chunks: tuple[TrackMeshChunkInfo, ...]
    excluded: tuple[tuple[float, float], ...] = ()   # the junctions' extents (T-188)
    ranges: tuple[TrackRangeDTO, ...] = ()           # the whole track's, in every reply (T-279)
```

A `TrackRangeDTO` has `station_from`, `station_to`, `sleeper_type`, `sleeper_length_m`, `sleeper_width_m`,
`sleeper_height_m`, `spacing_m` (0: no sleepers), `grid_start`, `fastening_type`, `fastening_height_m`, `rail_profile`,
`rail_height_m`, `rail_head_width_m`, `rail_foot_width_m`, `rail_centre_m`, `ballast_half_width_m` (0: no ballast),
`ballast_run` and `beds_key` (empty: no section's own bed, T-320).

`chunks` carries one `TrackMeshChunkInfo` per `(chunk_index, surface)` pair actually returned. `gauge_mm`,
`pivot` and `max_chord_error_m` are not exposed on the wire — the handler always uses the alignment's own
defaults; only the client-facing knobs (`chunk_length_m`, `spacing_m`, and `chunk_index` or
`chunk_indices` for paging) are params.

### Blob naming

Four blobs per `(chunk_index, surface)` pair, named `vertices_<i>_<surface>`, `normals_<i>_<surface>`,
`uvs_<i>_<surface>`, `indices_<i>_<surface>` — e.g. `vertices_3_ballast`, `indices_0_rail_left`. `<i>` is
that entry's `chunk_index` (an integer, not zero-padded); `<surface>` is one of `rail_left` | `rail_right` |
`ballast`. This is a **dynamic** blob set: the number of blobs is `4 × len(chunks)`, not fixed by the method
— T-121 must build the blob names itself from the `chunks` list in the result, not assume a static set the
way `alignment.frame_table`'s callers can.

`chunk_index` in `AlignmentTrackMeshParams` filters the response to one chunk's three surfaces (still
`4 × 3 = 12` blobs, not the whole corridor) — this is how a client pages a long alignment without a separate
streaming protocol, per the roadmap's scope decision. `chunk_indices` returns several chunks in one reply,
ascending and without repeats: an edit's span patch fetches every chunk it changed in one request (T-185). An
index the alignment does not have is refused with `E_NOT_FOUND`, naming it; `chunk_index` and `chunk_indices`
together are refused with `E_BAD_PARAMS`. Only the chunks asked for are baked.

The backend keeps the baked chunks and the layouts in a least-recently-used cache per project
(`coypu_server/track_mesh_cache.py`, at most 128 MiB of chunks and 16 layouts), keyed by the alignment's
content — the design's content hash for a design, the hash of the stored alignment for an import — and by
`chunk_length_m`, `spacing_m`, the base point and the rail profiles a chunk reaches into (T-279). An edit changes the content, so a chunk baked before it is
never served after it; an undo finds the chunks the restored design had.

### Two-step fetch (F18): ask how many chunks there are, then page

`metadata_only: true` returns `chunks` for **every** `(chunk_index, surface)` pair with **no blobs** and
bakes no geometry (only the layout) — about 36 KB for the 73-chunk, 219-entry Kralupy corridor, in a few
milliseconds, against 24.62 MB with blobs. `chunk_index` and `chunk_indices` are ignored in this mode: the
answer to "how many chunks, and where?" is always the whole list.

**This is the intended client pattern.** The backend owns how an alignment is split into chunks (today
`ceil(span / chunk_length_m)`; tomorrow possibly a vertex budget or key-station-aligned cuts). A client must
call once with `metadata_only: true`, then page `chunk_index` over the distinct `chunk_index` values it was
returned. It must never derive a chunk count itself: a client that guesses too few chunks renders a truncated
corridor that looks like the data ending early. `TrackCorridor.build` does exactly this.

## What T-121 needs to know

- Build one `MeshInstance3D` (or `ArrayMesh` surface) per `(chunk_index, surface)`, positioned at
  `tile_origin` (already Godot axes, base-point-relative — set it directly as the node's `position`), with
  vertices/normals/uvs/indices from the matching blob quadruplet.
- Do not attempt to weld chunk-boundary rings client-side — they already coincide exactly in domain space
  (see "Chunk boundaries are forced bit-identical" above); any residual gap after Godot's own float32 node
  placement is the sub-millimetre error ADR 0004 already accepts, not a bug to work around.
- Sleepers are not here. Place them separately from the frame table (`alignment.frame_table`), the same table
  this baker's `frames()` calls draw from, so sleeper spacing and rail geometry agree by construction.
- No materials, colour or LOD are emitted — geometry and UVs only (out of scope for T-120).
- Learn the chunk list with one `metadata_only: true` call (see "Two-step fetch" above) and page `chunk_index`
  over it; do not compute a chunk count client-side.
- A multi-chunk response is far larger than any other method's — the `websockets` client default frame
  limit is 1 MiB, which an all-chunks-at-once request for anything but a short alignment will exceed. Either
  raise the client's max message size for this method, or page with `chunk_index` as intended; the wire
  protocol does not invent a streaming alternative (see "Blob naming" above).
