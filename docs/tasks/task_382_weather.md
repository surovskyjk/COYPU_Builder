# T-382: Weather in the look *Presentation*

**Milestone:** M12
**Decisions this implements:** [ADR 0025](../adr/0025-rendering-and-output.md) §3.
**Preconditions:** T-380 is in `master`; this task uses its levels, its guard and its rule that the engineering look stays as it is.

## Context

With advanced graphics on, the user wants to see the design in rain, snow and fog and under clouds, live, together with the time of day.

## Contract

- `Weather` in `client/addons/coypu_viewport/view_looks/weather.gd`: `clear` (default), `cloudy`, `overcast`, `rain`, `snow`, `fog`, each with a
  strength from 0 to 100 %, and wind (direction and speed). It is a choice of the view, kept with the user's settings and not in the project.
- One panel holds weather, wind and the present time of day. Changes cross over in about 2 s.
- Clouds dim the sun, soften the shadows and drift with the wind. Rain wets the surfaces: darker, shinier, puddles on level paving. Snow lies on
  faces that look up, not under roofs, bridges and catenary, and leaves the rail heads clear. Fog shortens the view through `DrawDistance`'s haze.
- Drops and flakes fall in a box around the camera, not in the cab, a vehicle, a tunnel or under a roof, and leave no trail when the view jumps
  or the render origin moves.
- Vegetation moves in the wind within the shader; nothing is computed on the processor for each plant.
- It works at the level `HIGH` and above. At `STANDARD`, in VR, in every other look and in all drawings the weather is `clear`.
- It says nothing about engineering: no friction, drainage or visibility value follows from it, and the manual says so.

## Acceptance criteria

1. Tests: the states, the crossing over, clear weather gives exactly T-380's picture values, no effect outside *Presentation*, nothing left
   behind after a change of project.
2. Pictures of one scene with a station, a bridge and catenary in each weather, by day and in the evening, and from the cab.
3. The cost of each weather beside `clear`, measured as T-380 says.
4. The manual, in every language it has. All gates and the client's unit tests pass.

## Limits

No new dependency and no files of others. Shaders and particles are made in the repository.
