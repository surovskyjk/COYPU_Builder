# T-202 — The measure tool: distances, offsets, heights and areas

**Milestone:** P2.M2 Alignment design (the "measure" tool family). **Depends on:** T-174 (handles and picking),
T-175 (the plan view and profile), T-193 (snapping in the client), T-191 (the backend's snap).
**ADRs:** 0004 (precision), 0006 (the LRS model), 0012 (addons), 0015 (alignment design).

## Context

The definition's tool table lists measuring as a P2.M2 tool: distances, offsets, heights and areas. Sheets and
dimensions are P4.M1. Nothing measures today. Engineers need it to check what they build: a platform edge
offset, a clearance under a bridge, the length of a run of wall, a cut area.

Measuring changes nothing in the document. It is a read-only tool with ghosts and snapping.

## Deliverables

- `client/addons/coypu_measure/` (new): the tool, its ghost, a results panel and `addon.cfg`.
  - The tool is on the Review tab, with the shortcut M.
  - It works in the 3D view and in the plan view.
- **Backend:** `measure.points {points, design_id?}`, read-only. It returns, in float64:
  - each point relative to the design: station, offset and height above the top of rail, through `lrs.frames`;
  - the segment lengths: 3D, horizontal and vertical, with the grade;
  - the polyline length;
  - the horizontal area of the polygon when it is closed.
- **Snapping:** the existing placement snaps (T-191, T-193) plus these targets:
  - a station on a design, rounded to the snap step;
  - a track axis;
  - the top of rail;
  - the formation;
  - the ground;
  - the end of a structure.
- Tests, `ipc.md`, and a manual page in `en` and `cs`.

## Contract

1. **Modes:**
   - **Distance:** two points.
   - **Path:** a polyline, ended by Enter or a double click.
   - **Area:** a closed polygon.
   - **Offset:** one point against a chosen design. It reads the station, the offset and the height above the
     top of rail, cant included.
2. **The ghost** follows the pointer at the frame rate with the running value. The value is the backend's
   reply for the snapped points, coalesced so that the newest wins. Any preview-style sequence number is
   `max(previous + 1, Time.get_ticks_usec())`.
3. **Typed input.** A typed length or angle constrains the next point, as in T-176's drawing tool.
4. **Precision.** Snapped points come from the backend in float64. Picked points come from the pointer
   through `Origin`. Values show with the project's number formatter (ADR 0019), with mm on lengths.
5. **Results** stay in the panel until cleared. A result can be copied as text. Measurements are not saved in
   the document; that is P4.M1's dimensions.
6. **Esc** cancels the measurement in progress. A second Esc leaves the tool.

## Acceptance criteria

1. **Exact values.** On a synthetic straight design, the backend's offset of a point 3.000 m beside the axis
   is 3.000 m within 1e-9, and its station is exact within 1e-9.
2. **Cant.** On a canted curve, the height above the top of rail of a point on the rail plane is 0 within
   1e-6. A mutant that skips cant fails this.
3. **Area and length.** A 10 m × 20 m rectangle measures 200 m² within 1e-9. A path's length is the sum of its
   segments.
4. **The client.**
   - A live test snaps to a track axis and to a structure's end, and reads the backend's values in the panel.
   - Esc cancels.
   - The tool leaves the document's revision unchanged.
5. **The ghost** keeps at least 30 updates a second on Kralupy, measured with `TimingBudget`.
6. **Mutants:**
   - no cant;
   - area not closed;
   - the coalescing removed;
   - the snap step ignored.

   Each one fails a named test.
7. **The ribbon** still fits at 1280 px within its limits. Report the Review tab's width before and after.
8. The gates, hygiene, the LF check, and both full suites, run separately, pass. A `measure` capture at
   1280 px.

## Out of scope

- Dimensions on sheets (P4.M1).
- Saved measurements, and volumes (the corridor's volumes band is T-180).
