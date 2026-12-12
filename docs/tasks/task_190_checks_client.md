# T-190 — The issue list, checks in the view and in the bands

**Milestone:** P3.M4 Checks. **Depends on:** T-189 (rule packs, checks, issues), T-175 (the bands and the plan
view), T-144 (the diagnostics overlay), T-162 (keyboard focus).
**ADRs:** 0021, 0013, 0012, 0001.

## Context

T-189 computes issues in the backend, live on each commit and fully in the background. This task shows them
where the definition asks (I5, section 3.7):
- in an issue list;
- on the object in 3D and in the plan view;
- in the bands as limit bands.

It also adds the controls that choose and import a rule pack and that run the full check. The client
evaluates no rule.

## Deliverables

- **A new addon, `client/addons/coypu_checks/`.** It depends on core and viewport, and on profile for the
  bands strip's public API only. It holds:
  - `issue_list.gd`: a dock panel;
  - `issue_overlay.gd`: markers and highlighted station ranges in 3D and plan, reusing T-144's diagnostics
    overlay where it fits;
  - `limit_bands.gd`: rows added to T-175's bands strip;
  - `checks_session.gd`: keeps the newest result, merges the live results from commit replies, and listens
    for `checks.updated`.
- **Shell:**
  - a "Checks" group on the Construct tab, holding:
    - the active pack for the selected mode;
    - "Import rule pack…";
    - "Run checks";
    - the issue count by severity, a compact button that opens the list;
  - the issue list as a dock panel in Engineering and a pop-over in Sandbox;
  - a "Checks" view mode in the existing view-mode switch (I5): it dims everything but the objects with
    issues.
- **Tests:**
  - `client/tests/unit/test_issue_list.gd`;
  - `test_issue_overlay.gd`;
  - `test_limit_bands.gd`;
  - `test_checks_session.gd`;
  - `client/tests/integration/test_checks_live.gd`.
- **Captures:** `client/tools/capture/scenarios/checks.json`.
- **Docs:**
  - the manual chapter "Checks" in en and cs;
  - `docs/architecture/client-addons.md`;
  - `coypu.pot`.

## Contract

1. **The issue list** has one row per issue, showing:
   - the severity icon;
   - the translated sentence from the key and its arguments;
   - the object's name;
   - the station range in km;
   - the value against the limit, with units.

   It sorts by severity, then object, then station, and it filters by mode, family, severity and object.
   - A row with a note shows the note. Accepted issues are greyed and sorted last.
   - The header names the pack, the first 8 hex digits of its hash, the revision, and "stale" until the
     current revision's run finishes.
   - "Not checked" items appear in a collapsible footer, as the check and the missing limit.
   - **Keyboard:** the list takes part in T-162's focus cycle. Arrows move between rows, Enter goes to the
     issue, and Esc returns to the view.
2. **Going to an issue** selects its object, moves the shared station cursor (`EventBus.station_hovered`) to
   the issue's start, and frames the station range in the active view (3D or plan).
3. **The overlay.**
   - **Markers:** each issue with a station range draws a coloured band along its object over that range (red
     for an error, amber for a warning, blue for info). Other issues draw a marker at the object's position.
   - **Hover** shows the sentence.
   - **The Checks view mode** shows only these markers, over a dimmed scene.
4. **Limit bands** (I5) are rows in the bands strip, after T-175's rows:
   - "Checks": coloured spans per issue in the visible range;
   - "Speed": the permitted speed per station, when the backend supplies it.

   T-189 does not return a speed profile. If it is needed, the band is left out and reported; it is not
   computed in the client.

   The rows can be hidden like the other bands.
5. **Live results.**
   - A design command's reply carries `checks.issues_in_span`. `checks_session` replaces that span's issues
     at once, so a PI drag that breaks a radius shows the issue on commit, without a full run.
   - `checks.updated` triggers a `checks.issues` fetch.
6. **Notes.** "Accept…" on a row asks for a note and sends `checks.note`. This is undoable, and the row
   updates from the reply.
7. **Widths.** The Checks group keeps Construct within the 1280 px limits in both presets.

## Acceptance criteria

1. **Live checks, end to end.**
   - The integration test loads a pack with `radius.min` above one of Kralupy's design radii, drags that PI
     through the alignment tool's scripted drag, and commits.
   - Within the commit's 300 ms, the issue is in the list, the overlay shows the band over the curve's range,
     and the Checks band shows it.
   - Undo removes all three.
2. **The full run.**
   - "Run checks" starts the job. The header shows progress, then the counts. "Stale" disappears when the job
     for the current revision finishes.
   - A cancel from the progress control gives E_CANCELLED and keeps the previous result.
3. **Going to an issue.** Enter on a row selects the object and moves the cursor and the view, in both 3D and
   plan. A test checks the selection, the cursor station and that the camera target lies within the range.
4. **Filters, sorting and notes**, each with unit tests driven by fake results.
5. **Not checked.** A pack without `vertical_radius.min` lists that check in the footer, and never as passed.
6. **Keyboard.** F6 reaches the list. Arrows, Enter and Esc work as in contract 1, with no stray transport keys.
7. **Ribbon width** at 1280 px in both presets, and the captures. The architect reviews them.
8. **No rule evaluated in the client.** A test asserts that the overlay and the bands draw exactly the result's
   stations and severities.
9. **Strings** through `tr()`.
10. **Mutants:**
    - live results not merged;
    - "stale" never cleared;
    - Enter not moving the cursor;
    - accepted issues counted as open;
    - the severity colours swapped.

    Each must be killed by a named test.

## Out of scope

- BCF export (P4.M3).
- Editing packs in the app.
- Earthworks, junction, gauge and clash checks (their backend tasks come first).
