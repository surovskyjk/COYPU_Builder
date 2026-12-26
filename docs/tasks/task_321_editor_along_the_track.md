# T-321: The section editor along the track

**Milestone:** Phase 4, interface. **Depends on:** T-180, T-264; written beside T-320, against its contract 2 to 7. **ADRs:** 0018, 0019.
The user wants to set a predefined section's parameters and change them gradually over some distance, without writing a file.

## Contract, in this order (cut from the end)

1. **Three ways for one value.** Under a region, each parameter reads *From the section*, *Same along the region* (today's override) or
   *Changes along the track*. The third opens a small table: station, value; add, delete, and *Add at the cursor*. It is sent as
   `parameter_profiles` of `section.assign` (T-320): `{name: [{station, value}]}`. One change is one history entry.
2. **Seen while edited.** Above the table a small graph shows the value over the region, with its points, the shared cursor and the curves
   as shaded ranges. A point can be dragged along the station and in value; the numbers follow. The value at the cursor is shown.
3. **Change it from here to there.** One command on a parameter asks *from*, *to*, *over how many metres* and *back again after*, and
   writes the points. The start is the cursor.
4. **Named groups, not a list of 40 names.** The parameters stand in groups with plain names: *Track*, *Ballast bed*, *Two tracks*,
   *Formation*, *Slopes and ditches*, *Other*. The group comes from one table in the client; an unknown parameter goes to *Other*.
   Each has a plain title beside its name in the file and, where the section gives one, its source. A search field finds both.
5. **The ballast bed at a glance.** In *Two tracks* and *Ballast bed*: *One bed*, *Two beds* or *By the spacing*, with *over … m* for the
   change (`bed_split`); *Welded rail* yes or no (`welded_rail`); and a line that says which shape the cursor's station has and why, from
   the values the backend gives (basic, widened, widened and raised; radius 350 m; anchors needed).
6. **The cross-section shows it.** At the cursor the panel draws the station's own shape, names each area under the pointer with its size
   in m², and says when the shape is in the middle of a change.

## Limits

The client computes no geometry (ADR 0001): linear interpolation of a table for the graph is allowed, everything else comes from the
backend. A section without the new parameters shows no empty group. A backend without `parameter_profiles` is not supported.

## Acceptance criteria

1. Unit tests per point with a stand-in backend; one live test (skipped with a clear reason until T-320 is merged) that makes two beds out
   of one over 50 m with real clicks and finds the change in the cross-section.
2. Pictures at 1280 × 800 and 1920 × 1080 in English and Czech, nothing cut off.
3. Chapter 22 (en, cs) with one worked example each: a wider crown over 30 m, and two beds that part before a station.
