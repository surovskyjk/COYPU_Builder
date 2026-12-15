# Coordinate, station and frame conventions

| Quantity | Convention |
|---|---|
| Project CRS | any pyproj-resolvable definition; must be projected and metric for modeling |
| Domain position | float64 `(E, N, H)` in the project CRS |
| Station `s` | absolute metres along the horizontal alignment, LandXML `staStart` basis |
| Heading θ | radians from +E counter-clockwise; curvature κ > 0 = left turn (ccw) |
| LRS offset `y` | metres, positive to the **left** of travel in the track plane |
| LRS offset `z` | metres along the track-plane normal (`up`) |
| Gradient | dimensionless rise/run; pitch = atan(gradient), positive climbing |
| Cant D | |mm|; roll = −sign(κ)·asin(D / base), base = 1500 mm default (rail-head centres) |
| Rotation pivot | `LOW_RAIL` (default): profile elevation = inner rail head; plane centre raised (base/2)·sin|roll| |
| Base point | `(E0, N0, H0)` per project; local = domain − base |
| Godot axes | `x = E−E0`, `y = H−H0`, `z = −(N−N0)`; Basis columns (right, up, back), forward = −Z = tangent |
| Godot quaternion | `(x, y, z, w)` scalar-last |
| Tiles | mesh vertices relative to the tile centre; tile node positioned in world |
| Tile-local wire data | every float32 position a display payload sends is relative to a float64 origin that comes with it (its tile's south-west corner, a chunk's `tile_origin`, a group's `origin`); the frame and run tables and the ghosts are the documented exceptions, bounded by ADR 0026 §3's static error. The client places each node through `Origin.place` from that float64 anchor, minus the render origin `O` (T-233) |

Implementation: `backend/packages/kernel/src/coypu_kernel/crs.py`, `coypu_kernel/lrs.py`; client `client/addons/coypu_core/core/origin.gd`.
Golden vectors: `shared/golden/origin_mapping.json`, `shared/golden/frame_eval.json`.
The wire rule and its audit by method: `backend/tests/test_wire_tile_local.py` (`DISPLAY_PAYLOADS`).
