# The offline render: the Blender bridge (T-236 Part A, ADR 0025 §7 and §8)

COYPU Builder renders photoreal stills, panoramas and camera-path frames, and encodes a PNG sequence to MP4,
through **Blender**, a program the user installs (P4-D4). Nothing is bundled, and Blender is never linked: the
backend writes the scene and a job file into a job folder, starts Blender headless as a child process with the
bridge script, reads its progress, and checks what it wrote.

The code is the package `backend/packages/io-render/` (`coypu_io_render`, tier 5, above `io-mesh`):
- `discovery.py`: where Blender and FFmpeg are found, and which Blender is supported;
- `job.py`: the job file `coypu/render_job/1` and the poses file `coypu/render_poses/1`;
- `process.py`: the child process, its progress, its silence timer, its cancel and its log;
- `outputs.py`: the PNG and MP4 checks;
- `encode.py`: the encode, through Blender or FFmpeg;
- `families.py` and `materials.json`: the material families' render parameters;
- `bridge/coypu_blender_bridge.py`: the only code Blender runs for COYPU Builder (MIT licensed).

The methods are in `backend/packages/server/src/coypu_server/render_commands.py`, their DTOs in
`backend/packages/protocol/src/coypu_protocol/messages_render.py`, and their messages in
`coypu_io_render/message_keys.py`.

## Discovery

`find_blender(explicit)` looks, in this order, and stops at the first that answers:
1. the explicit path, the Blender path in the user's settings, which the client sends;
2. the environment variable `COYPU_BLENDER`;
3. `blender` on `PATH`;
4. the platform's install folders, the newest version first:
   - Windows: `%ProgramFiles%\Blender Foundation\Blender*\blender.exe`, the same under `%LOCALAPPDATA%\Programs`,
     and Steam's `%ProgramFiles(x86)%\Steam\steamapps\common\Blender\blender.exe`;
   - macOS: `/Applications/Blender*.app/Contents/MacOS/Blender`, and the same under the user's `Applications`;
   - Linux: `/usr/bin/blender`, `/usr/local/bin/blender`, `/snap/bin/blender`, Flatpak's
     `/var/lib/flatpak/exports/bin/org.blender.Blender`, `/opt/blender*/blender`.

An explicit path or a `COYPU_BLENDER` that names no file is reported as not found there
(`render.blender_not_found_at {path}`): the backend does not fall back to another Blender behind the user's back.
Only a program whose file is named `blender` (with any extension, such as `blender.exe`, or ending in `.blender`,
as Flatpak's does) is ever run, so a read cannot be steered into running another program
(`render.not_blender {path}`); for FFmpeg the name is `ffmpeg` (`render.not_ffmpeg`).

The version comes from `<blender> --version`, with a 20 s timeout, cached by path and modification time. A version
4.2 or newer is supported; an older one is found but not supported (`render.blender_too_old {version}`); a newer
one is accepted and its version recorded. A program that prints no version is `render.blender_no_version`. When
nothing is found the reason is `render.blender_missing {places}`, which names the places looked in.

`BlenderInfo` is `(found, path, version, supported, reason_key, reason_args, looked_in)`; `reason_key` is empty for
a usable Blender. `find_ffmpeg(explicit)` looks at the explicit path, then `COYPU_FFMPEG`, then `ffmpeg` on `PATH`,
and runs `-version`; its info has the same shape without `supported`.

## The job folder

A job folder is made for each run under the backend's cache: `<cache>/render-jobs/job-<random>/`. It holds:

| File | What |
|---|---|
| `scene.glb` | the scene, written by `gltf.export`'s handler (T-228's writer) with the terrain |
| `poses_<i>.bin` | the poses of output `i` when it is a camera path |
| `job.json` | the job file |
| `job.log` | every line Blender printed that is not progress or the result, with the user's home and name removed |
| `out/` | the outputs as Blender writes them, before they are checked and moved to their targets |

The folder is deleted after a success, unless `keep_job_folder` is set, and after a cancel. It is kept after a
failure, for its log.

## The job file `coypu/render_job/1`

JSON, UTF-8. A path in the job is relative to the job folder unless it is absolute, so the file need not name the
user's folders. Positions and rotations are float64 in Godot axes (= glTF axes: x east, y up, z south), relative
to the base point; a rotation is a unit quaternion `(x, y, z, w)` and a camera looks down its −Z axis.

| Field | Meaning |
|---|---|
| `schema` | `coypu/render_job/1` |
| `scene` | the GLB's file name, or null for a job without a scene (an encode) |
| `origin` | `[x, y, z]`: the centre of the bounding box of every camera the outputs use (stills, panoramas, and the frames `first` to `last` of each path), rounded to whole metres |
| `outputs` | a list of outputs, each tagged by `kind` (below) |
| `sun` | `{direction, azimuth_deg, elevation_deg, strength}`: `scene.sun`'s direction (towards the sun) and angles, and the lamp's strength in W/m² (3.0; 0 when the sun is below the horizon) |
| `sky` | `{kind: "physical"}` |
| `materials` | by material name, `{base_colour, roughness, metallic, family, noise_scale, noise_strength}` |
| `render` | `{engine: "CYCLES", samples, denoise, device: "AUTO" \| "GPU" \| "CPU", seed: 0}` |
| `silence_timeout_s` | 120 by default |

The outputs:

| `kind` | Fields |
|---|---|
| `still` | `camera {position, rotation, fov_deg}` (vertical field of view), `width`, `height`, `path` |
| `frames` | `poses` (a poses file), `first`, `last`, `fps`, `width`, `height`, `folder`; frames are `frame_%06d.png`, numbered by their index in the pose table |
| `panorama` | `position`, `heading_deg` (clockwise from grid north, the image's centre), `width`; the height is `width / 2`; `path` |
| `encode` | `frames_folder`, `pattern` (`frame_%06d.png`), `fps`, `path` (an `.mp4`) |

`origin` keeps Blender's float32 away from large numbers: the bridge subtracts it, in Python's float64, from the
translation of every root node of the GLB and from every camera before Blender sees a number. A root node is the
first node down each branch from the scene's roots that has a transform or carries a mesh, a camera or a light; a
plain group above it, without a transform, stays where it is.

### Materials

A material's `base_colour`, `roughness` and `metallic` come from `shared/materials.json` (T-228), the colour converted
from sRGB to the linear value Blender takes (T-291). A lamp's light comes with the glTF file. Its family comes
from `coypu_io_render/materials.json`, whose families and name patterns are the client's presentation look's
(`presentation_materials.json`, T-234); `test_material_families.py` keeps the two tables equal. A material name
is matched by its core word (`ObjectMaterial_steel` → `steel`, `CorridorMaterial_ballast_Current` → `ballast`) or
whole (`building_wall`). A family adds procedural noise: `noise_scale` (per metre) and `noise_strength` (the look's
variation) shade the base colour's value. A name no pattern matches has no family and no noise.

Where a material of the project stands in for a name (T-278, [materials](materials.md)), the table has its values, and its
images come with the scene's glTF: the bridge leaves a base colour that an image feeds as it is, without noise.

## The poses file `coypu/render_poses/1`

`camera_path.bake`'s arrays, as raw little-endian bytes behind a JSON header:
- bytes 0–3: the header's length `n`, a little-endian uint32;
- bytes 4 to 4 + `n`: the UTF-8 JSON header `{"schema": "coypu/render_poses/1", "fps", "frame_count", "arrays":
  [{"name", "dtype", "shape", "offset", "nbytes"}]}`;
- each array at its `offset` from the start of the file, 8-byte aligned: `position` `<f8 (frame_count, 3)`,
  `rotation` `<f4 (frame_count, 4)`, `fov_deg` `<f4 (frame_count,)`.

The arrays are the bake's blobs, byte for byte: the writer refuses another type or length
(`render.bad_poses {name, reason}`) rather than convert.

## Running Blender

The command is

```
<blender> --background --factory-startup --python-exit-code 2 --python <bridge script> -- <job folder>/job.json
```

with the job folder as the working folder. The child runs in its own process group (POSIX) or with
`CREATE_NEW_PROCESS_GROUP` (Windows), with no console window and no standard input.

### Progress

The script prints to stdout:
- `COYPU_PROGRESS {"phase": "loading" | "rendering" | "writing" | "encoding", "done": int, "total": int | null}`, at
  least once per output and once per frame;
- one last line `COYPU_RESULT {"outputs": [{"path", "kind", "width", "height", "frames"?}], "blender": "<version>"}`,
  where `kind` is `still`, `panorama`, `frames` or `video`.

Each progress line becomes the job's `job.progress` event with the same phase word, at most 10 a second
(T-163). `render.offline` also reports the scene export's own phases first. Every other line, on stdout or
stderr, goes to `job.log`.

### The end of a run

- A `job.cancel`, a closed connection or the job's deadline kills the whole process tree at once: `taskkill /T /F`
  on Windows, `SIGKILL` to the process group on POSIX. The tree is gone within 2 s; the request ends with
  `E_CANCELLED`.
- A run that prints nothing, on stdout or stderr, for `silence_timeout_s` is killed and refused with
  `render.silent {seconds}`.
- Exit code 2 is the script's own failure, `render.script_failed`; the last 40 lines of stderr are written at the
  end of `job.log`. Another non-zero code is `render.blender_failed {code}`.
- A run without a `COYPU_RESULT` line is `render.no_result`, and a result that does not parse is
  `render.bad_result {reason}`.

These failures reach the client as `E_INTERNAL` with their key: the request was valid and the program failed.

## Output checks

After a run, every output of the job is checked before anything is moved:
- each still and panorama, and each frame of a path, exists and has the requested size, read from the PNG's IHDR;
- each output is in the script's report, and a path's reported frame count is its frame count;
- an MP4 starts with an `ftyp` box, and the sample count of its video track (`stsz`) equals the frames the encode
  was given and the frames the script reported;
- every path the script reported exists.

A missing or wrong output fails the job with `render.output_invalid {path, why}`. Only then are the outputs moved
to their targets, so a failed render leaves the user's earlier files alone.

## The methods

All three are `experimental` and change no document state.

### `render.status {blender_path?, ffmpeg_path?}` (read)

Returns `{blender: BlenderInfo, ffmpeg: FfmpegInfo}` for the paths given, or for the ones discovery finds. Like
the two jobs, it runs a program (`effects` lists `process_run`), so a read-scope connection is refused it with
`E_FORBIDDEN` (`session.read_only_runs_program`).

### `render.offline {spec, blender_path?, overwrite, keep_job_folder, job_id?}` (job)

`spec` is `{outputs, variant_id?, extent?, quality: {samples, denoise, device}}`; the `variant_id` and `extent`
are `gltf.export`'s. An output is:
- `still`: `camera {position, rotation, fov_deg}` in Godot axes relative to the base point, `width`, `height`, and
  `path`, an absolute `.png` file;
- `panorama`: `position`, `heading_deg`, `width`, and `path`, an absolute `.png` file;
- `path`: `camera_path` (an id), `fps` (24, 25, 30, 50 or 60, as `camera_path.bake` takes), `first` and `last`
  (null: the whole path), `width`, `height`, and `folder`, an absolute folder.

Every target is outside the repository (`output.path_not_absolute`, `output.path_in_repository`). An existing
target is refused with `render.output_exists {path}` unless `overwrite`. A side is 16 to 8 192 pixels
(`render.bad_size`), samples 1 to 16 384 (`render.bad_quality`). The server exports the scene, takes the sun from
`scene.sun` (a project without a CRS is `E_CRS_REQUIRED`) and each path's poses from `camera_path.bake`, writes the
job and runs the bridge. It returns `{outputs: [{kind, path, width, height, frames?}], blender_version, elapsed_s,
job_folder?}`, the outputs in the spec's order. Without a usable Blender it is refused with the discovery's reason:
`E_NOT_FOUND` when none was found, `E_BAD_PARAMS` when the one found is too old.

### `render.encode {frames_dir, fps, path, overwrite, encoder?, blender_path?, ffmpeg_path?, job_id?}` (job)

Encodes the unbroken `frame_%06d.png` sequence in `frames_dir` (`render.no_frames`, `render.frames_gap {frame}`)
to the `.mp4` file `path` at `fps` (1 to 120). Without `encoder` it uses Blender when one is usable, else FFmpeg
when one is found; with neither it is refused with `render.no_encoder`. A named encoder that is missing is refused
with its discovery reason. An existing `path` is refused with `render.output_exists` unless `overwrite`.
- Blender encodes in its sequencer: H.264 in MP4, constant rate factor "high", the Standard view transform (the
  frames are already display images).
- FFmpeg runs as `ffmpeg -nostdin -y -framerate <fps> -start_number <first> -i <frames_dir>/frame_%06d.png -c:v
  libx264 -pix_fmt yuv420p -crf 18 <video>`; its `frame=` status lines become `encoding` progress, and a non-zero
  exit is `render.ffmpeg_failed {code}`.

It returns `{path, frames, encoder, elapsed_s}`.

## The bridge script

`coypu_blender_bridge.py` needs only Blender's Python; its helpers above the `Bridge` class need only the standard
library, so the backend's tests run them without Blender. It:
- starts from Blender's factory settings with an empty scene, and imports the shifted GLB with
  `bpy.ops.import_scene.gltf`;
- sets each material's Principled BSDF (base colour, roughness, metallic) and, for a family, a noise chain
  (`ShaderNodeNewGeometry`'s position → `ShaderNodeTexNoise` at `noise_scale` → `ShaderNodeMath` multiply-add to
  `1 ± noise_strength` → `ShaderNodeHueSaturation`'s value on the base colour);
- adds a sun lamp along `sun.direction` and a physical sky (`ShaderNodeTexSky`: multiple scattering on Blender 5,
  Nishita on 4.2) with its sun disc off, at a tenth of its strength, under the AgX view transform the client's
  presentation look also uses;
- renders each still with a perspective camera (vertical sensor fit, `angle_y`), each panorama with Cycles'
  equirectangular camera (`panorama_type = "EQUIRECTANGULAR"`), and each path frame by frame;
- encodes in the sequencer (`sequence_editor.strips` on Blender 5, `sequences` on 4.2).

**Axes.** Blender's glTF importer turns a location `(x, y, z)` into Blender's `(x, −z, y)` and a quaternion
`(x, y, z, w)` into Blender's `(w, x, −z, y)`; a camera or a light also turns by +90° about its own X axis, because
glTF's camera looks down −Z with +Y up. The script applies the same rule, once, in `location_to_blender`,
`quaternion_to_blender` and `camera_rotation_to_blender`. The real-Blender test checks it end to end: a red cube
10 m north of a camera about 15 km from the base point fills the centre of the still.

## Privacy

The scene and the job stay on the user's machine: Blender runs locally, and nothing is uploaded. The job log
holds no user name: the user's home folder becomes `~` and the user name as a path component `<user>`.

## Tests

- `backend/tests/fakes/fake_blender.py`: a fake Blender (and FFmpeg) driven by `FAKE_BLENDER_MODE` (`ok`, `crash`,
  `exit3`, `silent`, `bad_size`, `spawn_child`, `slow`, `no_result`).
- `test_render_discovery.py`, `test_render_job.py`, `test_render_process.py`, `test_render_methods.py`,
  `test_material_families.py`.
- `test_render_real_blender.py` runs only when `COYPU_BLENDER` names a Blender.
