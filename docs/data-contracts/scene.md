# The scene's sun and the presentation look (T-234, ADR 0025 §2 and §3)

The sun is computed once, in the backend, so the real-time presentation look and the Blender bridge (T-236) light
the scene the same way. The client only asks for it and poses its light; it computes no astronomy (ADR 0001).

The code is `backend/packages/kernel/src/coypu_kernel/sun.py` (pure: `position`, `SunPosition`, `default_utc`,
`godot_direction`), the meridian convergence in `backend/packages/kernel/src/coypu_kernel/crs.py`
(`grid_convergence_deg`), the wire DTOs in `backend/packages/protocol/src/coypu_protocol/messages_scene.py`, and the
read in `backend/packages/server/src/coypu_server/scene_views.py`.

## The algorithm

The sun's position is Meeus's low-precision solar algorithm (Jean Meeus, *Astronomical Algorithms*, 2nd edition,
chapter 25), with the sidereal time of chapter 12 and the horizontal coordinates of chapter 13. It is accurate to
0.01° between 1950 and 2100. The position is geocentric and geometric: no atmospheric refraction, and no parallax
(at most 0.0025°). The time shift between UT and TT (under 0.001°) is neglected.

The azimuth is measured from true north, clockwise, in [0, 360). The elevation is in [−90, 90].

A naive `datetime` is refused, because the time must name its zone. An aware time is converted to UTC.

## The grid

`grid_convergence_deg(crs, e, n)` is pyproj's meridian convergence at the point: the grid azimuth is the true azimuth
minus this value. It is computed numerically on the CRS's own geodetic datum: a 100 m step due north on the
ellipsoid, centred on the point, is taken into the CRS, and its grid bearing θ gives the convergence −θ. At Kralupy
(EPSG:5514) it is about −7.9°. The result agrees with pyproj's factor within 0.001°.

The direction in Godot axes is taken on the grid: `direction = (sin g · cos e, sin e, −cos g · cos e)`, where
`g` is the grid azimuth and `e` the elevation. It is the unit vector towards the sun.

## Default time

Without a time, the project setting `sun.utc` is used. Unset, the default is the June solstice of 2026 at 14:00 local
standard time, where the offset is the longitude over 15°, rounded to whole hours. At Kralupy (longitude about 14.5°)
that is 13:00 UTC. The default depends only on the project's place, so it is the same on every machine.

## `scene.sun`

A read: it changes no project, no history and no revision.

Parameters: `{utc?: str}`, an ISO 8601 date and time with its zone.

Result:

| Field | Meaning |
|---|---|
| `utc` | the time used, ISO 8601 in UTC with a trailing `Z` |
| `lat_deg`, `lon_deg` | the base point's latitude and longitude, east positive |
| `azimuth_deg` | from true north, clockwise, in [0, 360) |
| `elevation_deg` | geometric elevation, without refraction |
| `grid_azimuth_deg` | `azimuth_deg` less the grid convergence at the base point |
| `direction` | the unit vector towards the sun in Godot axes (x east, y up, z = −north) |
| `below_horizon` | true when the sun is under the horizon |

Refusals:

| Key | When |
|---|---|
| `scene.sun.no_location` | the project has no CRS or no base point (`E_CRS_REQUIRED`) |
| `scene.sun.naive_time` | the time has no zone |
| `scene.sun.bad_time` | the time is not an ISO 8601 date and time |

## The `sun.utc` setting

`sun.utc` is a project setting (`project.set_setting`, T-210). Its value is an ISO 8601 date and time with its zone;
it is stored in UTC as `YYYY-MM-DDTHH:MM:SSZ`. A value with no zone is refused with `setting.bad_value`. A null value
removes it, so the default applies again.

## The look

The client's look is `engineering` (the view as it was), `presentation` (ADR 0025 §3) or `vr` (ADR 0026, filled in by
T-237). It is kept in the `[view]` section of the user's settings and is independent of the view mode and the UI
preset. A switch changes how the scene is drawn and sends no request. The look never changes the scene's content,
except that the finished-ground layer and the editing overlays are shown or hidden.

Under the sun's horizon the presentation look is lit by the sky alone, and the status line says so.

The presentation materials map backend material names to procedural families (ballast, concrete, steel, asphalt,
grass, gravel, water, timber and rail steel). The table is `client/addons/coypu_viewport/view_looks/presentation_materials.json`:
each family is a list of name patterns, with `*` as a wildcard. A name no family matches keeps its engineering
material.
