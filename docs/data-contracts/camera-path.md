# Camera paths and their baked pose tables (T-235 Part B, ADR 0025 §4)

A camera path says where a camera goes over time, for a video of the design. It is a variant entity (ADR 0014):
each variant has its own paths, and a new variant copies them. The backend keeps the path and bakes it into a
pose table, one row per video frame (ADR 0007); the client poses its camera on the rows and never evaluates the
spline.

The code is `backend/packages/design/src/coypu_design/camera_path.py` (the spec, its checks and the bake, pure),
the row mapping in `backend/packages/document/src/coypu_document/camera_path_rows.py`, the wire DTOs in
`backend/packages/protocol/src/coypu_protocol/messages_camera_path.py`, the commands in
`backend/packages/server/src/coypu_server/camera_path_commands.py` and the reads in
`backend/packages/server/src/coypu_server/camera_path_views.py`. The client side is
`client/addons/coypu_output/camera_path_editor.gd` (the list, the timeline and the preview) and
`client/addons/coypu_output/video_writer.gd` (the PNG sequence).

## The spec

Every path has these fields:

| Field | Meaning |
|---|---|
| `name` | the path's name, not empty |
| `kind` | `keyframes`, `along_track` or `follow_run` |
| `fov_deg` | the vertical field of view in degrees, 1 to 170; 60 by default. A keyframe can set its own |
| `duration_s` | the path's length in seconds. For `keyframes` it is the last keyframe's time unless a longer one is given; for the other two kinds it is derived |

### `keyframes`

`keyframes` is a list of at least two keyframes, their times strictly increasing from 0:

| Field | Meaning |
|---|---|
| `t` | seconds from the start |
| `position` | `[E, N, H]` in the project's CRS, metres |
| `heading_deg` | clockwise from grid north |
| `pitch_deg` | up from level |
| `roll_deg` | about the view direction; a positive roll lowers the right side |
| `fov_deg` | optional; the path's `fov_deg` otherwise |
| `look_at` | optional `[E, N, H]`; the camera looks at it, and it replaces the heading and the pitch |

Between keyframes the position follows a centripetal Catmull-Rom spline (α = 0.5) through the keyframes, at
their times; the first and last keyframes are duplicated as the end points. The rotation turns by spherical
linear interpolation (the shorter arc) between the keyframes' quaternions, and the field of view is linear.

### `along_track`

The camera rides along an alignment or a design:

| Field | Default | Meaning |
|---|---|---|
| `alignment_id` | — | the alignment or design |
| `s_from`, `s_to` | — | absolute stations; `s_to` below `s_from` rides backwards |
| `y`, `z` | 0, 3 | the offset from the track frame: left of the centreline, and up |
| `speed_mps` | — | the speed along the track, so `duration_s = |s_to − s_from| / speed_mps` |
| `look_ahead_m` | 50 | the camera looks at the point this far ahead, at the same offset, clamped to the alignment |
| `bank` | false | true: the offset and the view take the cant; false: they stay level |

### `follow_run`

The camera rides with a run's lead car:

| Field | Default | Meaning |
|---|---|---|
| `run_id` | — | an imported or computed run with an alignment and a trainset |
| `view` | `cab` | `cab` or `chase` |
| `t_from`, `t_to` | 0, — | the run's times; `duration_s = t_to − t_from` |
| `chase` | `{back_m: 25, up_m: 6, side_m: 0}` | the chase camera's place behind, above and to the left of the lead car, level, looking along it |
| `eye` | `{height_m: 1.6, setback_m: 0.6, side_m}` | the cab eye: above the floor, back from the car's front, and right of its centre (`side_m` is half the width less 0.3 m when not given) |

The cab view takes the lead car body's rotation, as the client's cab camera does.

## Storage

Each path is one `entity` row with `kind = "camera_path"` in its variant. Its JSON is
`{"spec": <the spec, every field written>, "track_is_design": <bool>}`, with sorted keys. `track_is_design`
says that an `along_track` path rides a design, whose id a new variant renames (`design_tables.copy_id`); a path
on an imported alignment keeps its id in the copy. Undo and redo are the generic entity-row mechanism (ADR 0013).

## Methods

| Method | Kind | Result |
|---|---|---|
| `camera_path.create {spec}` | command | `{id, revision}` |
| `camera_path.set {id, spec}` | command | `{id, revision}`; a spec equal to the stored one writes no history entry |
| `camera_path.delete {id}` | command | `{id, revision}` |
| `camera_path.list` | read | `{paths: [{id, name, kind, duration_s, spec}]}` of the active variant, by name |
| `camera_path.bake {id, fps}` | read | `{id, revision, fps, frame_count, duration_s}` and three blobs |

Each command is one history entry. A path whose alignment or run is gone is still listed, and its bake is refused
with `camera_path.missing_source {id}`. `variant.compare` leaves camera paths out.

## The baked table

`fps` is 24, 25, 30, 50 or 60. The frame count is `floor(duration_s · fps) + 1`, at most 36 000; frame `k` is at
`k / fps` seconds. The blobs:

| Blob | dtype | Shape | Meaning |
|---|---|---|---|
| `position` | `<f8` | n × 3 | Godot axes relative to the Project Base Point: `x = E − E0`, `y = H − H0`, `z = −(N − N0)` |
| `rotation` | `<f4` | n × 4 | quaternions `(x, y, z, w)` in Godot axes; the camera looks down −Z with +Y up |
| `fov_deg` | `<f4` | n | the vertical field of view |

The client places a row through `Origin.local_of`, so a path kilometres from the base point stays precise.

## The video folder

`VideoWriter` writes `frame_<k:06d>.png` for every row, each once the view has settled, into a folder with a
`manifest.json`:

```json
{"path_id": "…", "revision": 42, "fps": 30, "width": 1920, "height": 1080, "look": "presentation", "frame_count": 301}
```

A write into a folder whose manifest matches skips the frames already there. A different manifest is refused with
`output.video_resume_mismatch {folder}` unless the write says `overwrite`, which removes the old frames first. A
path that follows a run binds the run and seeks it to `t_from + k / fps` for frame `k`; another path moves a bound
run on from its time when the write began.
