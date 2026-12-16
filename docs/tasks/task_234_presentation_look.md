# T-234 — The presentation look and the sun (backend and client)

**Milestone:** P4.M4 Presentation and VR. **Depends on:** T-233 Part A (nodes added to the world are placed
through `Origin`), Phase 3 on master (T-144's `ViewState`, the context and terrain fields, the material names
of T-191, T-195 and T-197).
**ADRs:** 0025 §2 (the sun) and §3 (the presentation look), 0011 (stereo-safe looks), 0019 (texts), 0001.
**Estimate:** medium, M, 6–8 h.

## Context

D48 asks for a real-time presentation preset. ADR 0025 separates the **look** (the 3D view's render quality)
from the **UI preset** (D14's Engineering and Sandbox, which are layouts and skins):
- `engineering` is today's view, unchanged;
- `presentation` is for output and for a user who wants it;
- `vr` is the cheaper stereo look of ADR 0026 §5, filled in by T-237.

The sun comes from one backend function, so the real-time look and the Blender bridge (T-236) light the scene
the same way.

Today `main.tscn` has one `WorldEnvironment` and one `DirectionalLight3D`, both with fixed settings. The
backend's `coypu_kernel/crs.py` already converts project coordinates to geographic ones (`to_wgs84`).

## Deliverables

- **Backend:**
  - `backend/packages/kernel/src/coypu_kernel/sun.py`, new, pure: `position` and `SunPosition` (contract 1);
  - `backend/packages/kernel/src/coypu_kernel/crs.py`: `grid_convergence_deg` (contract 2);
  - `backend/packages/protocol/src/coypu_protocol/messages_scene.py` and
    `backend/packages/server/src/coypu_server/scene_views.py`, new (the server's naming; protocol feature modules follow
    T-208 D): `scene.sun`, registered in T-208 C's method map;
  - the project setting `sun.utc` with its default (contract 3), set through T-210's `project.set_setting`.
- **Client:**
  - `client/addons/coypu_core/domain_mirror/view_state.gd`: the look (contract 4), kept by `UserSettings` in
    its `view` section;
  - `client/addons/coypu_viewport/view_looks/`, new:
    - `view_look.gd` (`ViewLook`): applies a look to the environment, the sun light, the camera attributes and
      the 3D view's `SubViewport`;
    - `presentation_materials.gd` and the procedural shaders;
    - `sun_light.gd` (`SunLight`): asks `scene.sun` and poses the light;
  - the view-mode menu of the Home tab's `view` group (`CMD_VIEW_MODE`): a "Look" section with Engineering and
    Presentation as radio items, and a "Show editing overlays" check item. (Amended 2026-12-16: a Look button of its
    own made the Home row 1334 px wide at 1280 px, over the 1256 px the fit tests allow.) The `vr` look is not
    offered there; T-237 switches to it.
  - Settings: the sun's date and time, through `Fmt` and `tr()`.
- **Tests:**
  - `backend/tests/test_sun.py`;
  - `backend/tests/test_scene_sun.py`;
  - `client/tests/unit/test_view_look.gd`;
  - `client/tests/unit/test_presentation_materials.gd`.
- **Capture:** `client/tools/capture/scenarios/presentation_kralupy.json`, new: the Kralupy scene in the
  presentation look at three sun times (morning, noon, evening). `client/tools/capture/scenario.gd` and
  `capture_driver.gd` gain the new keys (the look, the sun time), since `scenario.gd` rejects unknown keys. The shadow
  check places one mast first: the Kralupy fixture has none.
- **Docs:** `docs/data-contracts/scene.md`, new.
- **Methods.** Add the feature's tuple to `FEATURE_METHODS` (T-208 D), its server modules (`scene_views.py`) to T-208 C's map, and every new error sentence to its package's `message_keys` table (ADR 0019; T-184 C's walk checks every module).

## Contract

1. **`coypu_kernel.sun`.**
   - `position(lat_deg: float, lon_deg: float, utc: datetime) -> SunPosition`. `SunPosition` is a frozen
     dataclass `(azimuth_deg, elevation_deg)`.
   - The azimuth is measured from true north, clockwise, in [0, 360). The elevation is geometric, without
     refraction, in [−90, 90].
   - Accurate to 0.01° between 1950 and 2100. A published low-precision solar algorithm meets that, for
     example the low-accuracy method of the standard astronomical-algorithms textbook.
   - A naive `datetime` is refused (`ValueError`), because the time must be UTC.
2. **Grid north.**
   - `grid_convergence_deg(crs, e, n) -> float` is the angle from true north to grid north at the point,
     computed numerically: the grid bearing of a 100 m step due north on the ellipsoid.
   - It works for every CRS the project accepts, with Křovák's sign and axis rules as `dialects.py` sets them.
   - The sun's grid azimuth is the true azimuth minus the convergence.
3. **`scene.sun {utc?: str}`** (read).
   - Returns `{utc, lat_deg, lon_deg, azimuth_deg, elevation_deg, grid_azimuth_deg, direction: [x, y, z],
     below_horizon: bool}`.
   - `direction` is the unit vector **towards the sun**, in Godot axes.
   - Without `utc`, the project setting `sun.utc` is used. Its default is the June solstice of 2026 at 14:00
     local standard time, where the offset is the longitude over 15°, rounded to whole hours. So the default is
     the same on every machine.
   - A project without a CRS or a base point is refused with the key `scene.sun.no_location`.
4. **The look (client).**
   - `ViewState.look` is one of `&"engineering"`, `&"presentation"` and `&"vr"`, with `set_look(look)`. It emits
     `changed`. It is independent of the view mode (realistic, X-ray, …) and of the UI preset.
   - `ViewLook.apply(look, env: WorldEnvironment, sun: DirectionalLight3D, viewport: SubViewport) -> void`
     sets every property a look owns. A property one look owns is owned by all three, so switching back
     restores it exactly.
   - `engineering` reproduces today's values. `vr` is a copy of `engineering` until T-237 fills it.
   - **Presentation** (ADR 0025 §3):
     - a physical sky, with the sun light's direction and energy from `scene.sun`;
     - AgX tone mapping and exposure from the sky (fixed per sun elevation from a table, or automatic,
       whichever meets criterion 5);
     - SSAO and SSIL, and SSR for water;
     - soft directional shadows with four cascades;
     - procedural materials (contract 5);
     - the finished-ground layer on;
     - editing overlays off unless "Show editing overlays" is on;
     - the far LOD distances and the context range doubled. Denser vegetation moves to T-245 (amended 2026-12-16:
       the client can only thin the trees it is sent, and a switch sends no request).
   - With the sun below the horizon, the scene is lit by the sky alone, and the status line says so
     (`look.sun_below_horizon`).
5. **Procedural materials.**
   - `PresentationMaterials.for_name(name: String) -> Material` maps each backend material name (the item
     catalogue, structures, junctions, swept sections, track and context) to one of the families ballast,
     concrete, steel, asphalt, grass, gravel, water, timber and rail steel. Each family is a shader with world-
     or triplanar noise and no texture files.
   - Unknown names keep their engineering material.
   - The table is data, `presentation_materials.json`, with the families as keys and lists of name patterns.
6. **The look never changes the scene's content.** No request is sent and no node is added or removed by
   switching looks, except that the finished-ground layer and the overlays are toggled.

## Acceptance criteria

1. **The sun.**
   - For the published worked examples of the chosen algorithm and the solar-position literature's reference
     case, the azimuth and elevation are within 0.01°.
   - At the equinoxes and solstices of 2030, at 50° N and 14° E, the noon elevation is within 0.01° of
     `90 − lat + declination`, with the declination from the same reference.
   - Five hundred seeded random times and places between 1950 and 2100 give unit `direction`s that agree with
     the angles.
2. **Grid north.** At three points of the Kralupy fixture in EPSG:5514, `grid_convergence_deg` agrees with
   pyproj's meridian convergence factor within 0.001°. At a point on a UTM zone's central meridian it is 0
   within 1e-6°.
3. **`scene.sun`.**
   - On the Kralupy project, the default time gives an elevation between 50° and 60° and a grid azimuth that is
     the true azimuth minus the convergence.
   - A naive time string and a project without a location are refused with their keys.
4. **Looks.**
   - Switching engineering → presentation → engineering restores every owned property, compared field by field.
   - No request is sent on a switch, which a backend stub records.
   - Every material name in the built-in catalogues maps to a family, or is on the test's explicit fallback
     list.
5. **Pictures** (capture scenario, on the target PC):
   - the three sun times show different shadow directions, matching `scene.sun`'s grid azimuths within 5° as
     measured on a vertical mast's shadow;
   - the mean luminance of each frame is between 0.35 and 0.65;
   - the engineering shots of the existing scenarios differ from before this task by a mean absolute
     difference of at most 0.5/255 per channel.
6. **Budget.** On the target PC, the presentation look renders the Kralupy cab shot at 1 920 × 1 080 at
   30 frames per second or more, from the capture harness's perf block.
7. **Mutants**, each killed by a named test:
   - the sun's azimuth not reduced by the convergence;
   - `direction` pointing away from the sun;
   - local time taken as UTC;
   - a property set by presentation but not by engineering, so a switch back leaves it.

## Out of scope

- Camera paths, stills, video and panoramas (T-235).
- The Blender job's sky (T-236), which uses `scene.sun` as it is.
- The VR look's values (T-237).
- Atmospheric scattering beyond Godot's physical sky; clouds; night lighting.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- The backend and client suites, ruff, `check_deps`, `gen_protocol_docs --check`, `check_strings.py`.
- The new capture scenario and the existing ones, each picture looked at.

## Report back

- Deviations first; the sun algorithm chosen and its source; the luminance and perf numbers; the mutant table.
- **Verify first** (unconfirmed for Godot 4.7): the AgX tone-mapper enum, and the property names of
  `PhysicalSkyMaterial`, SSIL and SSR. Report any that differ.
